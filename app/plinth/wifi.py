"""Wi-Fi setup without a computer: when the stand finds no known network, it opens its own hotspot.

Flow (see docs/use/wifi.md):
  online      connected (Wi-Fi or cable) – nothing to show
  waiting     not connected yet; after GRACE_BOOT s (at startup) or GRACE_LOST s (connection lost) → hotspot.
              Before that the stand connects by itself (RECONNECT_AT): after a hiccup of the Wi-Fi chip
              NetworkManager may believe the password is wrong and never try again
  hotspot     own network "plinth-XXXX" with a fixed password; the display shows name, password and a QR code,
              phones open the setup page by themselves (every name resolves to the stand, setup.sh)
  connecting  the person chose a network on the setup page; the hotspot closes (one radio only)
  connected   worked: the display shows the address of the web interface for a while
After a failed attempt the hotspot opens again with the reason. If the stand knows networks and nobody uses the
hotspot for HOTSPOT_RETRY s, it closes the hotspot and tries the known networks again (router was off, the stand
was moved back …).

Everything that needs root goes through the helper (system/plinth-helper: wifi-scan, wifi-connect, wifi-reconnect,
hotspot-start, hotspot-stop, wifi-country). Without NetworkManager (Mac, development) the flow is simulated:
PLINTH_WIFI_SIM=offline starts like a stand without Wi-Fi, a password starting with "wrong" fails.
"""
from __future__ import annotations

import ipaddress
import json
import os
import random
import shutil
import socket
import subprocess
import threading
import time

from .system import HELPER, _read, _run

GRACE_BOOT = 60.0          # s without a connection after startup before the hotspot opens
GRACE_LOST = 180.0         # s after losing an existing connection (router restart …)
RECONNECT_AT = (15.0, 50.0, 100.0, 150.0)    # s offline at which the stand connects to a known network itself
HOTSPOT_RETRY = 600.0      # s of an unused hotspot before known networks are tried again
SHOW_CONNECTED = 600.0     # s the display shows the address after a successful setup
HOTSPOT_NET = ipaddress.ip_network("10.42.0.0/24")
HOTSPOT_IP = "10.42.0.1"

# short, unambiguous words for the hotspot password (easy to type from the display)
WORDS = ("amber apple atlas bamboo basil berry birch bison cedar cherry cloud cobalt comet coral cosmo daisy delta "
         "ember fable fern fig flint forest frost gecko ginger harbor hazel honey indigo iris jade jasper juniper "
         "kiwi lemon lilac lotus mango maple meadow mint nectar nova olive onyx opal orbit otter panda pebble "
         "pepper pine plum polar quartz raven river robin ruby saffron sage sierra solar sunny tango tiger topaz "
         "tulip velvet violet walnut willow zebra").split()


def _wifi_qr_escape(s: str) -> str:
    return "".join("\\" + c if c in '\\;,:"' else c for c in s)


class WifiManager(threading.Thread):
    def __init__(self, config_dir: str):
        super().__init__(daemon=True, name="wifi")
        self.path = os.path.join(config_dir, "wifi.json")
        sim = os.environ.get("PLINTH_WIFI_SIM")
        self.simulated = bool(sim) or not (shutil.which("nmcli") and os.path.exists(HELPER))
        self._sim_online = sim != "offline"
        self.lock = threading.Lock()
        self.state = "waiting"
        self.error: str | None = None          # reason of the last failed attempt (English, translated on display)
        self.target: str | None = None         # network of the current/last attempt
        self.networks: list[dict] = []          # seen before the hotspot opened: {"ssid", "signal", "secure"}
        self.forced = False                     # setup started by hand (web interface, later: buttons)
        self._since = time.monotonic()          # start of the current state
        self._offline_since: float | None = time.monotonic()
        self._reconnects = 0                    # attempts since the connection was lost
        self._was_online = False
        self._used_at = 0.0                     # last request of a phone in the hotspot
        self._request: dict | None = None
        self._wake = threading.Event()
        cfg = self._load()
        self.hotspot_ssid = cfg["ssid"]
        self.hotspot_password = cfg["password"]

    # ---------- stored hotspot name/password (one per stand, never changes) ----------
    def _load(self) -> dict:
        try:
            with open(self.path) as f:
                cfg = json.load(f)
            if cfg.get("ssid") and cfg.get("password"):
                return cfg
        except (OSError, ValueError):
            pass
        serial = (_read("/proc/device-tree/serial-number") or "").strip()
        tag = serial[-4:].upper() if len(serial) >= 4 else "%04X" % random.SystemRandom().randrange(0x10000)
        rnd = random.SystemRandom()
        cfg = {"ssid": f"plinth-{tag}",
               "password": f"{rnd.choice(WORDS)}-{rnd.choice(WORDS)}-{rnd.randrange(10, 100)}"}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(cfg, f)
        except OSError as e:
            print(f"Wi-Fi: hotspot settings not saved ({e})")
        return cfg

    # ---------- for the display and the web interface ----------
    @property
    def screen(self) -> str | None:
        """What the display should show instead of the views: None or the state."""
        return self.state if self.state in ("hotspot", "connecting", "connected") else None

    def qr_text(self) -> str:
        return (f"WIFI:T:WPA;S:{_wifi_qr_escape(self.hotspot_ssid)};"
                f"P:{_wifi_qr_escape(self.hotspot_password)};;")

    @staticmethod
    def address() -> str:
        return f"http://{socket.gethostname().split('.')[0]}.local"

    @staticmethod
    def ip() -> str | None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))
                ip = s.getsockname()[0]
                return None if ip.startswith("127.") or ip == HOTSPOT_IP else ip
        except OSError:
            return None

    def from_hotspot(self, remote: str | None) -> bool:
        """Request of a phone in the hotspot (only those may use the setup page without logging in)."""
        if self.state not in ("hotspot", "connecting"):
            return False
        if self.simulated:
            return True
        try:
            return ipaddress.ip_address(remote or "") in HOTSPOT_NET
        except ValueError:
            return False

    def touch(self):
        self._used_at = time.monotonic()

    def seen_at_home(self):
        """Someone uses the web interface over the normal network: the address screen has done its job."""
        if self.state == "connected":
            self._set("online")

    def portal(self) -> dict:
        return {"state": self.state, "hotspot": self.hotspot_ssid, "networks": self.networks,
                "error": self.error, "target": self.target}

    def info(self) -> dict:
        return {"state": self.state, "simulated": self.simulated, "hotspot": self.hotspot_ssid,
                "known": self._known()}

    def start_setup(self):
        """Open the hotspot now (web interface "Change Wi-Fi network", later the buttons)."""
        with self.lock:
            self.forced = True
            self._request = {"setup": True}
        self._wake.set()

    def connect(self, ssid: str, password: str, hidden: bool = False, country: str | None = None):
        if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32:
            raise ValueError("Choose a network")
        password = password if isinstance(password, str) else ""
        if password and not 8 <= len(password) <= 64:
            raise ValueError("Wi-Fi passwords have 8 to 63 characters")
        if country is not None and not (isinstance(country, str) and len(country) == 2 and country.isalpha()):
            country = None
        with self.lock:
            if self.state != "hotspot":
                raise ValueError("The stand is not in setup mode")
            self._request = {"ssid": ssid, "password": password, "hidden": bool(hidden),
                             "country": country.upper() if country else None}
            self.target = ssid
            self.error = None
        self._wake.set()

    # ---------- internals ----------
    def _set(self, state: str):
        if state != self.state:
            print(f"Wi-Fi: {self.state} → {state}" + (f" ({self.error})" if state == "hotspot" and self.error else ""))
        self.state, self._since = state, time.monotonic()

    def _helper(self, *args: str, stdin: str | None = None, timeout: float = 90) -> tuple[int, str]:
        try:
            r = subprocess.run(["sudo", "-n", HELPER, *args], input=stdin, capture_output=True, text=True,
                               timeout=timeout)
            return r.returncode, (r.stdout if r.returncode == 0 else r.stderr).strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, str(e)

    def _online(self) -> bool:
        if self.simulated:
            return self._sim_online
        out = _run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "dev"], timeout=5) or ""
        for line in out.splitlines():
            typ, _, rest = line.partition(":")
            st, _, con = rest.partition(":")
            if typ in ("wifi", "ethernet") and st == "connected" and con != "plinth-hotspot":
                return True
        return False

    def _reconnect(self, offline: float):
        """Connect to a known network when NetworkManager has given up (it is left alone while it is trying)."""
        due = sum(offline >= t for t in RECONNECT_AT)
        if self.simulated or due <= self._reconnects:
            return
        self._reconnects = due
        out = _run(["nmcli", "-t", "-f", "TYPE,STATE", "dev"], timeout=5) or ""
        if "wifi:disconnected" not in out.splitlines() or not self._known():
            return
        code, msg = self._helper("wifi-reconnect", timeout=45)
        print("Wi-Fi: connection lost – " + ("connected again" if code == 0 else f"reconnecting failed: {msg}"))

    def _known(self) -> list[str]:
        if self.simulated:
            return ["Home Wi-Fi"] if self._sim_online or self._was_online else []
        out = _run(["nmcli", "-t", "-f", "NAME,TYPE", "con", "show"], timeout=5) or ""
        return [n for n, _, t in (l.rpartition(":") for l in out.splitlines())
                if t == "802-11-wireless" and n != "plinth-hotspot"]

    def _scan(self) -> list[dict]:
        if self.simulated:
            return [{"ssid": "Home Wi-Fi", "signal": 82, "secure": True},
                    {"ssid": "FRITZ!Box 7590 XY", "signal": 54, "secure": True},
                    {"ssid": "Café Gast", "signal": 31, "secure": False}]
        code, out = self._helper("wifi-scan", timeout=40)
        best: dict[str, dict] = {}
        for line in out.splitlines() if code == 0 else []:
            parts = line.split("\t", 2)
            if len(parts) != 3 or not parts[2] or parts[2] == self.hotspot_ssid:
                continue
            try:
                sig = int(parts[0])
            except ValueError:
                continue
            ssid, secure = parts[2], parts[1] not in ("", "--")
            if ssid not in best or best[ssid]["signal"] < sig:
                best[ssid] = {"ssid": ssid, "signal": sig, "secure": secure}
        return sorted(best.values(), key=lambda n: -n["signal"])

    def _open_hotspot(self):
        self.networks = self._scan() or self.networks
        if not self.simulated:
            code, msg = self._helper("hotspot-start", stdin=f"{self.hotspot_ssid}\n{self.hotspot_password}\n")
            if code != 0:
                print(f"Wi-Fi: hotspot did not start: {msg}")
                self._offline_since = time.monotonic()    # try again after the grace time
                self._set("waiting")
                return
        self._used_at = 0.0
        self._set("hotspot")

    def _close_hotspot(self):
        if not self.simulated:
            self._helper("hotspot-stop", timeout=30)

    def _attempt(self, req: dict):
        self._set("connecting")
        time.sleep(2.0)                     # the setup page gets its answer before the hotspot closes
        self._close_hotspot()
        if req.get("country") and not self.simulated:
            self._helper("wifi-country", req["country"], timeout=20)
        if self.simulated:
            time.sleep(3.0)
            code, msg = (3, "wrong-password") if req["password"].startswith("wrong") else (0, "")
        else:
            code, msg = self._helper("wifi-connect", stdin=f"{req['ssid']}\n{req['password']}\n"
                                     f"{'1' if req['hidden'] else '0'}\n", timeout=90)
        if code == 0:
            print(f"Wi-Fi: connected to {req['ssid']}")
            self._sim_online = True
            self._was_online, self.forced, self.error = True, False, None
            self._offline_since = None
            self._set("connected")
            return
        print(f"Wi-Fi: connecting to {req['ssid']} failed: {msg}")
        self.error = {3: "wrong-password", 4: "not-found"}.get(code, "failed")
        self._open_hotspot()

    def run(self):
        while True:
            self._wake.wait(3.0)
            self._wake.clear()
            with self.lock:
                req, self._request = self._request, None
            now = time.monotonic()
            try:
                if req and req.get("setup"):
                    if self.state not in ("hotspot", "connecting"):
                        self.error = None
                        if self.simulated:
                            self._sim_online = False
                        self._open_hotspot()
                    continue
                if req:
                    self._attempt(req)
                    continue
                if self.state == "hotspot":
                    idle = now - max(self._since, self._used_at)
                    if self._known() and idle > HOTSPOT_RETRY:
                        print("Wi-Fi: hotspot unused – trying the known networks again")
                        self._close_hotspot()
                        self.forced = False
                        if self.simulated:
                            self._sim_online = self._was_online
                        self._offline_since = now
                        self._reconnects = 0
                        self._set("waiting")
                    continue
                online = self._online()
                if online:
                    self._offline_since = None
                    self._was_online = True
                    if self.state == "connected" and now - self._since < SHOW_CONNECTED:
                        continue
                    self._set("online")
                    continue
                if self._offline_since is None:
                    self._offline_since = now
                    self._reconnects = 0
                if self.state in ("online", "connected"):
                    self._set("waiting")
                grace = GRACE_LOST if self._was_online else GRACE_BOOT
                if os.environ.get("PLINTH_WIFI_SIM") == "offline":
                    grace = 5.0
                self._reconnect(now - self._offline_since)
                if self._online():
                    continue
                if now - self._offline_since > grace:
                    print(f"Wi-Fi: no connection for {grace:.0f} s – opening the setup hotspot")
                    self._open_hotspot()
            except Exception as e:  # noqa: BLE001 – the stand must keep running
                print(f"Wi-Fi: {e}")
