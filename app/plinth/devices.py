"""Devices in the home network that belong to the stand: for now lights with WLED (plinth cubes, LED strips, …).

Finds them by itself (one mDNS question for "_wled._tcp", answered directly to us – no extra package, no permanent
listening), remembers them in `devices.json` and passes a few settings on: on/off, brightness, effect. Everything
else stays in the device's own web page.

Costs nothing while nobody looks: devices are only asked while the page "Devices" is open. The one exception: a plinth
cube that is to show the colours of the current view or cover gets them whenever they change (follow_colors) and is
looked after once a minute. Runs in the loop of the web server (web.py), never in the display's thread.

Only addresses that answered the question themselves are contacted, only in the private network and only on port 80.
What a device says about itself is treated as foreign data: checked, cut to length, never passed on unread.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import socket
import struct
import time

import aiohttp

SERVICE = b"\x05_wled\x04_tcp\x05local\x00"
MDNS = ("224.0.0.251", 5353)
SEARCH_TIME = 2.5          # s to wait for answers
SEARCH_EVERY = 30.0        # s between searches while the page is open
REFRESH = 2.0              # s: ask a device at most this often
RETRY = 10.0               # s between attempts when a device does not answer
SAVE_EVERY = 3600.0        # s: "last seen" alone is written this rarely (SD card)
MAX_DEVICES = 32
MAX_ANSWER = 64 * 1024
EFFECT_PREFIX = "plinth "  # the cubes' own effects; a cube only offers these

# where a cube takes its colours from: its own | the colour scheme of the current view | the cover of the current song
COLOR_MODES = ("own", "view", "cover")
COLOR_CUBE = 4             # since this version the cubes' effects take colours from outside
COLOR_HOLD = 45.0          # s without a song until the cubes go back to their own colours
COLOR_CHECK = 60.0         # s: look again whether the cube still has the colours (restarted, changed by hand)
COLOR_RETRY = (3.0, 10.0, 30.0, 60.0)      # s until the next attempt when a cube does not answer
COLOR_SEARCH = 600.0       # s between searches for a cube that does not answer (maybe it has a new address)
UNKNOWN = object()


class DeviceError(Exception):
    """Message for the user."""


def _allowed(ip: str) -> bool:
    try:
        a = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return a.is_private and not (a.is_loopback or a.is_unspecified or a.is_multicast or a.is_reserved)


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _text(v, length: int = 48) -> str:
    return "".join(c for c in v if c.isprintable()).strip()[:length] if isinstance(v, str) else ""


def _int(v, low: int, high: int, default: int = 0) -> int:
    return min(high, max(low, int(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def _words(v) -> str:
    return " ".join(x for x in v if isinstance(x, str)) if isinstance(v, list) else ""


def _cube_version(data: dict) -> int:
    v = data.get("cube")
    return int(v) if isinstance(v, str) and v.isascii() and v.isdigit() else 0


def _shown_colors(segment: dict) -> tuple | None:
    """The colours a cube uses instead of its own, None = its own."""
    col = segment.get("col")
    if segment.get("o1") is not True or not isinstance(col, list):
        return None
    return tuple(tuple(_int(v, 0, 255) for v in c[:3]) for c in col[:3] if isinstance(c, list))


def read_wled(data: dict) -> dict | None:
    """The part of WLED's /json/si that the page shows; None if this is no WLED device."""
    info, state = _dict(data.get("info")), _dict(data.get("state"))
    mac = info.get("mac")
    if info.get("brand") != "WLED" or not isinstance(mac, str) or not re.fullmatch(r"[0-9a-fA-F]{12}", mac):
        return None
    leds, wifi, more = _dict(info.get("leds")), _dict(info.get("wifi")), _dict(info.get("u"))
    segments = state.get("seg") if isinstance(state.get("seg"), list) else []
    main = _int(state.get("mainseg"), 0, 255)
    segment = next((s for s in segments if isinstance(s, dict) and s.get("id") == main), _dict(segments[0] if segments else None))
    # does it take the music from the stand? None = this WLED has no sound effects
    music = None
    if "AudioReactive" in more:
        if not _words(more.get("UDP Sound Sync")).startswith("receive"):
            music = "off"
        else:
            music = "receiving" if "receiving" in _words(more.get("Audio Source")) else "waiting"
    cube = more.get("plinth cube")
    return {
        "id": mac.lower(),
        "title": _text(info.get("name")) or "WLED",
        "version": _text(info.get("ver"), 20),
        "cube": _text(cube[0], 12) if isinstance(cube, list) and cube else None,       # version of the cube's own effects
        "on": state.get("on") is True,
        "brightness": max(1, round(_int(state.get("bri"), 1, 255, 255) / 2.55)),
        "effect": _int(segment.get("fx"), 0, 65535),
        "segment": main,
        "shown": _shown_colors(segment),
        "signal": _int(wifi.get("signal"), 0, 100),
        "power": _int(leds.get("pwr"), 0, 100000),        # mA, estimated by WLED; 0 = unknown
        "music": music,
    }


class Devices:
    """All methods belong into the web server's event loop."""

    def __init__(self, path: str | None):
        self.path = path
        self.searching = False
        # id -> {"ip", "seen", "online" (None: not asked yet), "asked", "fails", "data",
        #        "colors": one of COLOR_MODES, "sent": colours the cube has, "next": when to look again, "tries"}
        self._known: dict[str, dict] = {}
        self._effects: dict[tuple, list] = {}
        self._session: aiohttp.ClientSession | None = None
        self._tasks: set[asyncio.Task] = set()
        self._refreshing = False
        self._searched = self._saved = -1e9
        self._load()

    # ---------- what the page shows ----------
    def info(self) -> dict:
        """Current picture, right away; looks for news in the background."""
        now = time.monotonic()
        if not self.searching and now - self._searched > SEARCH_EVERY:
            self.search()
        if not self._refreshing:
            self._refreshing = True
            self._start(self._refresh())
        out = []
        for d in self._known.values():
            data = d["data"]
            out.append({**{k: v for k, v in data.items() if k not in ("segment", "shown")}, "online": d["online"],
                        "seen": int(d["seen"]), "address": d["ip"],
                        "colors": d["colors"] if _cube_version(data) >= COLOR_CUBE else None})    # None: cannot do it
        out.sort(key=lambda d: re.sub(r"\d+", lambda m: m[0].zfill(6), d["title"].lower()))       # cube 2 before cube 10
        return {"searching": self.searching, "devices": out}

    def search(self):
        if not self.searching:
            self.searching = True
            self._start(self._search())

    async def effects(self, did: str) -> list:
        """[[number, name, moves to the music], …]; a plinth cube only offers its own."""
        d = self._get(did)
        key = (did, d["data"].get("version"), d["data"].get("cube"))
        if key not in self._effects:
            names, details = await self._ask(d, "/json/eff"), await self._ask(d, "/json/fxdata")
            if not isinstance(names, list):
                raise DeviceError("The device gave no understandable answer.")
            details = details if isinstance(details, list) else []
            out = []
            for i, name in enumerate(names[:1024]):
                name = _text(name)
                if not name or name in ("RSVD", "-"):
                    continue
                parts = details[i].split(";") if i < len(details) and isinstance(details[i], str) else []
                out.append([i, name, len(parts) > 3 and any(c in parts[3] for c in "vf")])
            own = [e for e in out if e[1].startswith(EFFECT_PREFIX)]
            self._effects[key] = own or out
        return self._effects[key]

    async def change(self, did: str, body: dict) -> dict:
        d = self._get(did)
        send: dict = {}
        if "on" in body:
            if not isinstance(body["on"], bool):
                raise DeviceError("\"on\" must be true or false")
            send["on"] = body["on"]
        if "brightness" in body:
            v = body["brightness"]
            if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 100:
                raise DeviceError("The brightness must be between 1 and 100.")
            send["bri"] = max(1, round(v * 2.55))
        if "effect" in body:
            v = body["effect"]
            if isinstance(v, bool) or not isinstance(v, int) or v not in [e[0] for e in await self.effects(did)]:
                raise DeviceError("The device does not know this effect.")
            send["seg"] = [{"id": d["data"].get("segment", 0), "fx": v}]
        if "colors" in body:
            if body["colors"] not in COLOR_MODES:
                raise DeviceError("\"colors\" must be own, view or cover")
            if _cube_version(d["data"]) < COLOR_CUBE:
                raise DeviceError("The device cannot take colors from the stand.")
            d.update(colors=body["colors"], sent=UNKNOWN, next=0.0, tries=0)    # follow_colors does the rest
            self._save()
            if not send:
                return self.info()
        if not send:
            raise DeviceError("Nothing to change")
        await self._ask(d, "/json/state", send)
        await self._update(d)
        return self.info()

    def forget(self, did: str):
        self._get(did)
        del self._known[did]
        self._save()

    # ---------- colours from the stand ----------
    async def follow_colors(self, view, cover):
        """Runs for ever. view(), cover(): up to three colours of the current view and of the current song's cover;
        empty = none at the moment (no song), None = there are none (the view has no colour scheme)."""
        source, want, last = {"view": view, "cover": cover}, {"view": None, "cover": None}, {"view": 0.0, "cover": 0.0}
        while True:
            await asyncio.sleep(0.5)
            try:
                now = time.monotonic()
                for mode, get in source.items():
                    new = get()
                    if new:                                  # always three, so that they can be compared with the cube's
                        want[mode], last[mode] = (tuple(new) + (new[0],) * 2)[:3], now
                    elif new is None or now - last[mode] > COLOR_HOLD:       # a short gap between two songs changes nothing
                        want[mode] = None
                for d in list(self._known.values()):
                    target = want.get(d["colors"])
                    if d["colors"] == "own" and d["sent"] is None or d["busy"]:
                        continue
                    if now >= d["next"] or (d["sent"] is not UNKNOWN and d["sent"] != target and not d["tries"]):
                        d["busy"] = True
                        self._start(self._paint(d, target))
            except Exception as e:  # noqa: BLE001 – must not end: the lights would stand still until the next start
                print(f"Colors for the lights: {type(e).__name__}: {e}")
                await asyncio.sleep(10)

    async def _paint(self, d: dict, target: tuple | None):
        """Gives the cube these colours (None: its own again), if it does not have them yet."""
        try:
            if not await self._update(d):                    # also makes sure that it is still the same device
                raise DeviceError
            if _cube_version(d["data"]) >= COLOR_CUBE and d["data"]["shown"] != target:
                segment = {"id": d["data"]["segment"], "o1": target is not None}
                if target:
                    segment["col"] = [list(c) for c in target]
                # no fade by WLED (the effect does its own), and not passed on to other lights
                await self._ask(d, "/json/state", {"tt": 0, "udpn": {"nn": True}, "seg": [segment]})
            d.update(sent=target, tries=0, next=time.monotonic() + COLOR_CHECK)
        except DeviceError:
            d["next"] = time.monotonic() + COLOR_RETRY[min(d["tries"], len(COLOR_RETRY) - 1)]
            d["tries"] += 1
            if d["tries"] > 3 and time.monotonic() - self._searched > COLOR_SEARCH:
                self.search()
        finally:
            d["busy"] = False

    # ---------- network ----------
    @staticmethod
    def _entry(colors: str = "own", **more) -> dict:
        return {"colors": colors, "sent": None if colors == "own" else UNKNOWN, "next": 0.0, "tries": 0, "busy": False, **more}

    def _get(self, did: str) -> dict:
        if did not in self._known:
            raise KeyError("Unknown device")
        return self._known[did]

    def _start(self, coro):
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)                      # asyncio itself only keeps weak references
        task.add_done_callback(self._tasks.discard)

    async def _ask(self, d: dict, path: str, body: dict | None = None):
        """One request to the device. Raises DeviceError when it does not answer."""
        if self._session is None:
            # small web servers on microcontrollers: no lasting connections, one at a time
            self._session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True, limit_per_host=1),
                                                  timeout=aiohttp.ClientTimeout(total=5, sock_connect=2))
        for attempt in (0, 1):
            try:
                async with self._session.request("POST" if body is not None else "GET", f"http://{d['ip']}{path}",
                                                 json=body, allow_redirects=False) as r:
                    if r.status == 503 and attempt == 0:      # WLED is busy with another request
                        await asyncio.sleep(0.3)
                        continue
                    if r.status != 200:
                        raise DeviceError("The device rejected the request.")
                    data = b""
                    async for part in r.content.iter_chunked(8192):
                        data += part
                        if len(data) > MAX_ANSWER:
                            raise DeviceError("The device gave no understandable answer.")
                    return json.loads(data)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
                raise DeviceError("The device does not answer.") from None
            except ValueError:
                raise DeviceError("The device gave no understandable answer.") from None
        raise DeviceError("The device does not answer.")

    async def _update(self, d: dict) -> bool:
        d["asked"] = time.monotonic()
        try:
            answer = await self._ask(d, "/json/si")
            data = read_wled(answer) if isinstance(answer, dict) else None
            if data is None or data["id"] != d["data"]["id"]:      # another device has this address now
                raise DeviceError("The device does not answer.")
        except DeviceError:
            d["fails"] += 1
            if d["fails"] >= 2:                                   # a single lost answer is nothing special in Wi-Fi
                d["online"] = False
            return False
        renamed = data["title"] != d["data"].get("title")
        d.update(data=data, fails=0, online=True, seen=time.time())
        if renamed or time.monotonic() - self._saved > SAVE_EVERY:
            self._save()
        return True

    async def _refresh(self):
        try:
            now = time.monotonic()
            due = [d for d in self._known.values() if now - d["asked"] > (REFRESH if d["online"] else RETRY)]
            await asyncio.gather(*(self._update(d) for d in due))
        finally:
            self._refreshing = False

    async def _search(self):
        try:
            found = await self._answers()
            await asyncio.gather(*(self._meet(ip) for ip in found))
        except OSError:                          # no network: the page simply shows the known ones
            pass
        finally:
            self._searched = time.monotonic()
            self.searching = False

    async def _answers(self) -> set[str]:
        """Asks who offers WLED. The answers come directly to us because we do not ask from port 5353."""
        loop = asyncio.get_running_loop()
        found: set[str] = set()

        class Listener(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                if addr[1] == MDNS[1] and len(data) > 12 and data[2] & 0x80 and SERVICE in data and _allowed(addr[0]) \
                        and len(found) < MAX_DEVICES:
                    found.add(addr[0])

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            sock.setblocking(False)
            sock.bind(("", 0))
            transport, _ = await loop.create_datagram_endpoint(Listener, sock=sock)
        except OSError:
            sock.close()
            raise
        try:
            question = struct.pack(">6H", int.from_bytes(os.urandom(2), "big"), 0, 1, 0, 0, 0) + SERVICE + struct.pack(">2H", 12, 1)
            transport.sendto(question, MDNS)
            await asyncio.sleep(SEARCH_TIME / 3)
            transport.sendto(question, MDNS)     # packets to everyone get lost easily in Wi-Fi
            await asyncio.sleep(SEARCH_TIME * 2 / 3)
        finally:
            transport.close()
        return found

    async def _meet(self, ip: str):
        """Something answered at this address: a new device, or a known one that may have moved."""
        if any(d["ip"] == ip and d["online"] for d in self._known.values()):
            return
        fresh = {"ip": ip, "seen": time.time(), "online": True, "asked": time.monotonic(), "fails": 0}
        try:
            answer = await self._ask(fresh, "/json/si")
        except DeviceError:
            return
        data = read_wled(answer) if isinstance(answer, dict) else None
        if data and (data["id"] in self._known or len(self._known) < MAX_DEVICES):
            colors = self._known[data["id"]]["colors"] if data["id"] in self._known else "own"
            self._known[data["id"]] = self._entry(colors, **fresh, data=data)
            self._save()

    # ---------- memory ----------
    def _load(self):
        try:
            with open(self.path or "", encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        for d in saved if isinstance(saved, list) else []:
            did, ip = _dict(d).get("id"), _dict(d).get("ip")
            if isinstance(did, str) and re.fullmatch(r"[0-9a-f]{12}", did) and isinstance(ip, str) and _allowed(ip):
                data = {"id": did, "title": _text(d.get("title")) or "WLED", "version": _text(d.get("version"), 20),
                        "cube": _text(d.get("cube"), 12) or None, "on": False, "brightness": 100, "effect": 0,
                        "segment": 0, "shown": None, "signal": 0, "power": 0, "music": None}
                colors = d.get("colors") if d.get("colors") in COLOR_MODES else "own"
                self._known[did] = self._entry(colors, ip=ip, seen=_int(d.get("seen"), 0, 1 << 40), online=None,
                                               asked=-1e9, fails=1, data=data)

    def _save(self):
        self._saved = time.monotonic()
        if not self.path:
            return
        out = [{"id": k, "ip": d["ip"], "seen": int(d["seen"]), "colors": d["colors"],
                **{x: d["data"].get(x) for x in ("title", "version", "cube")}}
               for k, d in self._known.items()]
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            print(f"Devices could not be saved: {e}")
