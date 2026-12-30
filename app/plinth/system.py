"""System: state of the stand (name, temperature, power, Wi-Fi, microphone switch …) and actions
(restart, shut down, change the device name, restart the display).

Permissions: the app runs as a normal user. Whatever needs root goes through exactly one helper
(system/plinth-helper → /usr/local/lib/plinth/helper), which sudoers allows without a password
and which checks its inputs itself. If it is missing (on a Mac, in the development folder), actions are only
simulated: the display shows the screen briefly and then keeps running.

All values are "best effort": whatever cannot be read on a system comes back as None.
"""
from __future__ import annotations

import os
import platform
import pwd
import re
import shutil
import socket
import subprocess
import threading
import time
from . import i18n
from .i18n import tr

HELPER = os.environ.get("PLINTH_HELPER", "/usr/local/lib/plinth/helper")
MIC_FILE = os.environ.get("PLINTH_MIC_FILE", "/run/plinth/mic")
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class SystemError_(Exception):
    """Message users can understand."""


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip().strip("\x00")
    except OSError:
        return None


def _run(cmd: list[str], timeout: float = 2.0) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def mic_switch() -> str | None:
    """Position of the microphone switch: "on", "off" or None (no switch service, e.g. on a Mac)."""
    v = _read(MIC_FILE)
    return v if v in ("on", "off") else None


def detect_mic() -> bool:
    """Ask the root helper which microphone is connected (USB sound card or I2S) and set it up. True = changed."""
    if not (os.path.exists(HELPER) and shutil.which("sudo")):
        return False
    r = subprocess.run(["sudo", "-n", HELPER, "mic-detect"], capture_output=True, text=True, timeout=60)
    found = r.stdout.strip()
    print(f"System: microphone: {found or r.stderr.strip()[-200:]}")
    return r.returncode == 0 and found in ("usb", "i2s")


class System:
    def __init__(self, can_restart_app: bool):
        self.can_restart_app = can_restart_app       # only makes sense under the launcher
        self.simulated = not (os.path.exists(HELPER) and shutil.which("sudo"))
        self.overlay: dict | None = None             # {"kind": "reboot"|"poweroff"|"restart", "text": …}
        self.restart_requested = False
        self._busy = False
        if not self.simulated:     # the splash's shutdown/restart text follows the stand's language
            i18n.on_change(self._splash_language)
            self._splash_language(i18n.language())

    def _splash_language(self, lang: str):
        def go():
            try:
                self._helper("splash-language", lang)
            except SystemError_:
                pass                                  # older setup without these images: keeps English
        threading.Thread(target=go, daemon=True, name="splash-language").start()

    # ---------- state ----------
    def info(self) -> dict:
        return {
            "name": socket.gethostname().split(".")[0],
            "model": _read("/proc/device-tree/model") or platform.machine(),
            "os": self._os_name(),
            "uptime": self._uptime(),
            "temperature": self._temperature(),
            "power": self._power(),
            "memory": self._memory(),
            "disk": self._disk(),
            "wifi": self._wifi(),
            "ip": self._ip(),
            "mic_switch": mic_switch(),
            "simulated": self.simulated,
            "can_restart_app": self.can_restart_app,
        }

    @staticmethod
    def _os_name() -> str:
        rel = _read("/etc/os-release") or ""
        m = re.search(r'^PRETTY_NAME="?([^"\n]+)', rel, re.M)
        return m.group(1) if m else f"{platform.system()} {platform.release()}"

    @staticmethod
    def _uptime() -> float | None:
        v = _read("/proc/uptime")
        return float(v.split()[0]) if v else None

    @staticmethod
    def _temperature() -> float | None:
        v = _read("/sys/class/thermal/thermal_zone0/temp")
        return round(int(v) / 1000, 1) if v and v.lstrip("-").isdigit() else None

    @staticmethod
    def _power() -> dict | None:
        """Undervoltage (power supply/cable too weak) from vcgencmd get_throttled."""
        out = _run(["vcgencmd", "get_throttled"])
        m = re.search(r"0x([0-9a-fA-F]+)", out or "")
        if not m:
            return None
        bits = int(m.group(1), 16)
        return {"undervoltage_now": bool(bits & 0x1), "undervoltage_seen": bool(bits & 0x10000),
                "throttled_now": bool(bits & 0x6), "throttled_seen": bool(bits & 0x60000)}

    @staticmethod
    def _memory() -> dict | None:
        v = _read("/proc/meminfo")
        if not v:
            return None
        kb = {k: int(n) for k, n in re.findall(r"^(\w+):\s+(\d+)", v, re.M)}
        if "MemTotal" not in kb:
            return None
        return {"total": kb["MemTotal"] * 1024, "available": kb.get("MemAvailable", 0) * 1024}

    @staticmethod
    def _disk() -> dict:
        d = shutil.disk_usage(os.path.expanduser("~"))
        return {"total": d.total, "free": d.free}

    @staticmethod
    def _wifi() -> dict | None:
        ssid = _run(["iwgetid", "-r"])
        if not ssid:
            return None
        signal = None
        for line in (_read("/proc/net/wireless") or "").splitlines()[2:]:
            parts = line.split()
            if len(parts) > 3:
                try:
                    dbm = float(parts[3].rstrip("."))
                    signal = max(0, min(100, round(2 * (dbm + 100))))   # −50 dBm = 100 %, −100 dBm = 0 %
                except ValueError:
                    pass
        return {"ssid": ssid, "signal": signal}

    @staticmethod
    def _ip() -> str | None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))          # sends nothing, only picks the interface
                return s.getsockname()[0]
        except OSError:
            return None

    # ---------- actions ----------
    def _helper(self, *args: str):
        r = subprocess.run(["sudo", "-n", HELPER, *args], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            print(f"System: helper {' '.join(args)} failed: {r.stderr.strip()}")
            raise SystemError_("That did not work (missing permissions? Details in the log)")

    def _act(self, kind: str, text: str, fn, simulated: bool) -> bool:
        """Show the screen first, then act (shortly after). Returns: only simulated?"""
        if self._busy:
            raise SystemError_("Another action is already running")
        self._busy = True
        self.overlay = {"kind": kind, "text": tr(text), "simulated": simulated}

        def work():
            time.sleep(1.5)                          # the display draws the screen, the answer goes out
            try:
                if simulated:
                    print(f"System (simulated): {kind}")
                    time.sleep(3)
                    self.overlay = None
                else:
                    fn()
            except Exception as e:  # noqa: BLE001
                print(f"System: {kind} failed: {e}")
                self.overlay = None
            finally:
                self._busy = False
        threading.Thread(target=work, daemon=True, name=f"system-{kind}").start()
        return simulated

    # ---------- system parts after an update ----------
    SYSTEM_VERSION = "/usr/local/lib/plinth/system-version"

    def apply_system_parts(self, version: str, root: str):
        """Bring helper, splash, services … (system/apply.sh) to the running version, once per version.

        Runs in the background after a successful start (trial run passed). Older helpers don't know
        "system-apply" yet; then the version's apply.sh runs through sudo directly (the default user of
        Raspberry Pi OS may do that without a password). If neither works, setup.sh has to be run by hand.
        """
        if self.simulated or (_read(self.SYSTEM_VERSION) or "") == version:
            return

        def go():
            print(f"System: applying the system parts of version {version} …")
            r = subprocess.run(["sudo", "-n", HELPER, "system-apply"], capture_output=True, text=True, timeout=900)
            if r.returncode == 2 and "Usage" in r.stderr:           # helper from before system-apply
                script = os.path.join(root, "current", "system", "apply.sh")
                r = subprocess.run(["sudo", "-n", "bash", script, pwd.getpwuid(os.getuid()).pw_name],
                                   capture_output=True, text=True, timeout=900)
            if r.returncode == 0:
                print(f"System: system parts of version {version} applied")
                self._splash_language(i18n.language())          # apply.sh installs the English texts
            else:
                print(f"System: system parts not applied (run setup.sh once): {(r.stderr or r.stdout).strip()[-300:]}")
        threading.Thread(target=go, daemon=True, name="system-apply").start()

    def reboot(self) -> bool:
        return self._act("reboot", "Restarting …", lambda: self._helper("reboot"), self.simulated)

    def poweroff(self) -> bool:
        return self._act("poweroff", "Switched off", lambda: self._helper("poweroff"), self.simulated)

    def restart_app(self) -> bool:
        if not self.can_restart_app:
            raise SystemError_("Only possible on the stand (app runs without the launcher)")

        def go():
            self.restart_requested = True             # needs no root: the app exits, the launcher restarts it
        return self._act("restart", "Display restarting …", go, False)

    def set_name(self, name) -> str:
        if not isinstance(name, str):
            raise SystemError_("Name missing")
        name = name.strip().lower()
        if not NAME_RE.match(name):
            raise SystemError_("Only lowercase letters a–z, digits and hyphens, at most 63 characters, "
                               "not starting or ending with a hyphen")
        if self.simulated:
            print(f"System (simulated): name → {name}")
            return name
        self._helper("hostname", name)
        return name
