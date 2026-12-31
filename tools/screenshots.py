#!/usr/bin/env python3
"""Pictures for the documentation: the web interface (light and dark) and the widgets on the display.

    .venv/bin/python tools/screenshots.py                      # everything → docs/assets/screens/
    .venv/bin/python tools/screenshots.py --only web           # web interface only (or: widgets)
    .venv/bin/python tools/screenshots.py --out /tmp/shots --records DIR --fonts DIR --music FILE.wav

Starts the real app with throwaway settings, made-up songs and a test signal, so no personal data, no real cover
and no recognition service is involved, and photographs it with a headless Chrome (own temporary profile). Only the
plugin catalog is loaded from the internet. Build the web interface first: `cd web && pnpm generate`.

--records DIR   folder with records.json ([{"file", "title", "artist", "album", "year"}, …]) and the cover images;
                default: the made-up songs of the demo recognizer
--fonts DIR     folder with the Inter font (as on the stand); default: whatever the computer has
--music WAV     16-bit WAV file that moves the widgets; default: the test signal of the app
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import colorsys
import json
import math
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
PORT = int(os.environ.get("PLINTH_SHOTS_PORT", "8097"))         # different ports: several runs at the same time
CHROME = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "google-chrome", "chromium",
          "chromium-browser")

# name → (template or widget type, colour, settings, seconds until the picture)
WIDGETS = {
    "spectrum": ("spectrum", "ozean", {}, 4),
    "vfd": ("vfd", "vfd", {}, 4),
    "waveform": ("waveform", "bernstein", {}, 4),
    "glow": ("glow", "cover", {}, 5),
    "vu": ("vu", "bernstein", {}, 4),
    "ambient": ("ambient", "ozean", {"ambient": {"style": "aurora", "brightness": 100}}, 5),
    "turntable": ("tpl:turntable", "cover", {}, 6),
    "spectrogram": ("spectrogram", "bernstein", {}, 22),
    "beat": ("beat", "ozean", {}, 12),
    "timeline": ("timeline", "cover", {}, 5),
    "cover-title": ("tpl:cover_spectrum", "cover", {}, 5),
    "mosaic": ("mosaic", "weiss", {}, 5),
    "shelf": ("shelf", "weiss", {}, 25),
    "stats": ("stats", "bernstein", {"stats": {"span": "30d"}}, 5),
    "discogs": ("discogs", "weiss", {"discogs": {"style": "cover"}}, 6),
    "clock": ("clock", "weiss", {}, 4),
    "flipclock": ("flipclock", "weiss", {}, 4),
    "ledtext": ("ledtext", "weiss", {"ledtext": {"text": "VINYL", "mode": "gradient"}}, 2.5),
    "wordclock": ("wordclock", "weiss", {}, 4),
    "lava": ("lava", "bernstein", {}, 6),
    "rain": ("tpl:rainclock", "weiss", {}, 12),
    "snow": ("tpl:christmas", "weiss", {}, 12),
    "xmas": ("xmas", "weiss", {}, 21),
    "fire": ("tpl:fireplace", "weiss", {}, 8),
}

# more made-up records so that shelf, mosaic and library are not empty (abstract covers, see _demo_cover)
MORE = [line.split(" / ") for line in """\
Slow Lanterns / Mira Holt / Paper Moons / 2016
Second Floor / The Quiet Neighbours / Stairwell / 1998
Tangerine Hour / Orbit Lounge / Late Checkout / 1974
Low Tide / Saltbox / Driftwood / 2011
Static Garden / Neon Fern / Greenhouse / 1984
Half a Compass / Wander & Sons / Northbound / 1971
Sugar for the Bees / Clementine Row / Hive / 2003
Paper Aeroplane / Little Hangar / Tailwind / 1995
Velvet Elevator / Lobby Music Club / Going Up / 1979
Rain Check / Umbrella Weather / Forecast / 2020
Copper Kettle / Hearth & Home / Embers / 1968
Moonlit Bicycle / Spoke / Freewheel / 2014
Concrete Bloom / City Botany / Sidewalks / 1989
Four O'Clock Shadow / The Barbers / Close Shave / 1965
Glass Harbour / Tidal Choir / Breakwater / 2008
Postcard Blues / Otis Penny / Second Class Mail / 1962
Silent Disco Queen / Heels Off / After Hours / 2017
Maple & Rust / Autumn Union / Leaf Pile / 2001
Sleeper Train / Night Conductors / Berth 12 / 1977
Polar Picnic / The Mittens / Thermos / 1992
Echo Street / Loop & Delay / Corner Shop / 1986
Marble Staircase / Contessa / Ballroom / 1959
Kite Season / Open Fields / Updraft / 2022
Last Orders / The Tin Whistles / Closing Time / 1973""".splitlines()]


# made-up lights for the "Devices" area; nothing is searched and nothing is sent to the network
LIGHTS = [{"id": f"00000000000{i}", "title": title, "address": "", "version": "16.1.0", "cube": None, "online": True, "seen": 0,
           "on": on, "brightness": brightness, "effect": effect, "signal": signal, "power": power, "colors": None,
           "music": "receiving"} for i, (title, on, brightness, effect, signal, power) in enumerate((
               ("Record shelf", True, 70, 1, 72, 640), ("Window lamp", False, 100, 2, 55, 0)))]
EFFECTS = [[0, "Solid", False], [1, "Gravimeter", True], [2, "Ripple Peak", True]]


# ---------------------------------------------------------------- the app (own process)
def records(folder: str | None) -> list[dict]:
    """[{title, artist, album, year, bytes}] – from the folder or from the demo recognizer."""
    from plinth import recognition as rec
    if folder:
        with open(os.path.join(folder, "records.json"), encoding="utf-8") as f:
            items = json.load(f)
        for r in items:
            with open(os.path.join(folder, r["file"]), "rb") as f:
                r["bytes"] = f.read()
        return items
    return [{"title": t, "artist": a, "album": al, "year": y, "bytes": rec._demo_cover(*c, seed=i)}
            for i, (t, a, al, y, c) in enumerate(rec._DEMO)]


def prepare(tmp: str, recs: list[dict]):
    """Made-up past: recognized songs, listening log, library and Discogs collection."""
    import datetime as dt
    import io

    import pygame

    from plinth.history import TrackHistory
    from plinth.library import SongLibrary
    from plinth.recognition import Track, _demo_cover

    hist, lib = TrackHistory(), SongLibrary(os.path.join(tmp, "library"))
    hist.dir = os.path.join(tmp, "history")
    covers = os.path.join(tmp, "discogs", "covers")
    os.makedirs(covers)
    now, coll, plays, own = time.time(), [], [], len(recs)
    rng = random.Random(4)
    for k, (title, artist, album, year) in enumerate(MORE):
        hue = rng.random()
        colors = [tuple(int(255 * c) for c in colorsys.hsv_to_rgb((hue + d) % 1, sat, val))
                  for d, sat, val in ((0, 0.75, 0.35), (rng.choice((0.08, 0.45, 0.6)), 0.6, 0.95))]
        recs = recs + [{"title": title, "artist": artist, "album": album, "year": year,
                        "bytes": _demo_cover(*colors, seed=k + 10)}]
    for i, r in reversed(list(enumerate(recs))):
        img = pygame.image.load(io.BytesIO(r["bytes"]), "cover.png")
        t = Track(r["title"], r["artist"], r["album"], str(r["year"]), cover_bytes=r["bytes"], key=f"rec-{i}",
                  duration=190.0 + 23 * i)
        t.cover = pygame.transform.smoothscale(img.convert_alpha() if pygame.display.get_surface() else img, (400, 400))
        hist.add(t)
        sid = lib.song_id(t, "demo")
        blocks = int(t.duration / 5)
        learned = bytes(1 if b < blocks * (1.0, 0.55, 0.9, 0.3, 1.0)[i % 5] else 0 for b in range(blocks))
        lib.db.execute("UPDATE songs SET covered = ?, codes = ?, hits = ?, added = ? WHERE id = ?",
                       (learned, sum(learned) * 500, (7, 2, 4, 0, 1)[i % 5], now - 86400 * (3 + 6 * i), sid))
        pygame.image.save(pygame.transform.smoothscale(img, (480, 480)), os.path.join(covers, f"{i + 1}.jpg"))
        coll.append({"id": i + 1, "title": r["album"], "artist": r["artist"], "year": int(r["year"]),
                     "label": "plinth records", "format": "LP, Album", "added": now - 86400 * (30 + 40 * i),
                     "cover_url": ""})
        for k in range(9 - 2 * (i % 4) if i < own else i % 2):
            plays.append({"t": now - 3600 * (2 + 9 * k + i), "title": r["title"], "artist": r["artist"],
                          "album": r["album"]})
    lib.db.commit()
    lib.close()
    with open(os.path.join(tmp, "discogs", "records.json"), "w") as f:
        json.dump({"records": coll}, f)
    today = dt.date.today()
    minutes = (74, 41, 0, 96, 58, 132, 85)
    days = {(today - dt.timedelta(days=d)).isoformat(): minutes[d % 7] * 60 for d in range(30)}
    with open(os.path.join(tmp, "history", "listening.json"), "w") as f:
        json.dump({"days": days, "plays": sorted(plays, key=lambda p: p["t"])}, f)


def serve(tmp: str, a):
    """Run the app with made-up songs. A file `grab` in tmp containing a path → the next frame is saved there."""
    import numpy as np
    import pygame

    from plinth import audio, devices, fonts, lightsync, loudness, recognition
    from plinth import output

    if a.fonts:
        fonts._DIRS.insert(0, os.path.abspath(a.fonts))
    recs = records(a.records)
    prepare(tmp, recs)
    start = time.monotonic() - 96                     # the song has been playing for a while

    def recognize(self, _audio):
        r = recs[0]
        now = time.monotonic()
        return recognition.Track(r["title"], r["artist"], r["album"], str(r["year"]), cover_bytes=r["bytes"],
                                 key="rec-0", position=(now - start) % 252, duration=252.0,
                                 position_time=now)
    recognition.DemoRecognizer.recognize = recognize
    sample = recognition.RecognitionService.sample_track

    def sample_track(self, begin=None):               # editor example: our song instead of the long sample title
        if self._sample is None:
            t = recognize(None, None)
            t.source, t.since, t.position, t.duration = "preview", time.time(), 74.0, 214.0
            self._prepare(t)
            self._sample = t
        return sample(self, begin)
    recognition.RecognitionService.sample_track = sample_track

    if a.music:
        import wave
        with wave.open(a.music) as w:
            sr, ch = w.getframerate(), w.getnchannels()
            wav = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, ch).astype(np.float32) / 32768

        class FileSource(audio.TestSource):
            def latest(self, n):
                end = int((time.monotonic() - self._t0 + 5) * sr)
                x = wav[np.arange(end - n, end) % len(wav)]
                return 0.35 * (x[:, :2] if ch > 1 else np.repeat(x, 2, axis=1))
        audio.TestSource = FileSource

    level, r0 = -26.0, random.Random(2)                # loudness so far, for the song history
    for i in range(96 * 20):
        if i % 10 == 0:
            level = -23.0 + 5 * math.sin(i / 260) + r0.uniform(-4, 3)
        loudness.LOG.add(start + i / 20, level, 0.05)

    async def effects(self, _id):
        return EFFECTS
    devices.Devices.info = lambda self: {"searching": False, "devices": LIGHTS}
    devices.Devices.effects = effects
    lightsync.LightSync.enabled = property(lambda self: False, lambda self, on: None)

    grab, present = os.path.join(tmp, "grab"), output.Output.present

    def present_and_grab(self, surf):
        if os.path.exists(grab):
            with open(grab) as f:
                path = f.read()
            pygame.image.save(surf, path + ".part.png")
            os.replace(path + ".part.png", path)
            os.remove(grab)
        present(self, surf)
    output.Output.present = present_and_grab

    from plinth import __main__ as app
    sys.argv = ["plinth", "--source", "test", "--no-auth", "--config", os.path.join(tmp, "settings.json"),
                "--recognition-config", os.path.join(tmp, "recognition.json"),
                "--plugins-dir", os.path.join(tmp, "plugins"), "--web-host", "127.0.0.1", "--web-port", str(PORT),
                "--web-dir", os.path.join(ROOT, "web", ".output", "public"), "--scale", "0.25"]
    app.main()


class App:
    """The app as a child process + small client for its JSON API."""

    def __init__(self, a, session, **env):
        self.a, self.http, self.env = a, session, env

    async def __aenter__(self):
        self.tmp = tempfile.mkdtemp(prefix="plinth-shots-")
        for name, data in (("settings.json", {"globals": {"language": "en", "wled": True}}),
                           ("recognition.json", {"service": "demo", "interval": "60", "detect_changes": False,
                                                 "library": True, "services": {"demo": {"change": "180"}}})):
            with open(os.path.join(self.tmp, name), "w") as f:
                json.dump(data, f)
        cmd = [sys.executable, os.path.abspath(__file__), "--serve", self.tmp]
        for k in ("records", "fonts", "music"):
            if getattr(self.a, k):
                cmd += [f"--{k}", os.path.abspath(getattr(self.a, k))]
        self.log = open(os.path.join(self.tmp, "app.log"), "w")
        self.p = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT,
                                  env={**os.environ, "SDL_VIDEODRIVER": "dummy", **self.env})
        for _ in range(60):
            try:
                await self.api("GET", "/api/auth")
                return self
            except Exception:  # noqa: BLE001 – not listening yet
                if self.p.poll() is not None:
                    break
                await asyncio.sleep(0.5)
        with open(os.path.join(self.tmp, "app.log")) as f:
            raise SystemExit("The app did not start:\n" + f.read()[-3000:])

    async def __aexit__(self, *exc):
        self.p.send_signal(signal.SIGTERM)
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.log.close()
        if exc[0] is None:
            shutil.rmtree(self.tmp, ignore_errors=True)
        else:
            print(f"Log of the app: {self.tmp}/app.log")

    async def api(self, method, path, data=None):
        async with self.http.request(method, f"http://127.0.0.1:{PORT}{path}", json=data) as r:
            if r.status >= 400:
                raise RuntimeError(f"{method} {path}: {r.status} {await r.text()}")
            return await r.json()

    async def slots(self):
        return (await self.api("GET", "/api/state"))["settings"]["slots"]

    async def add(self, what: str, palette: str, settings: dict | None = None, notes: bool = True) -> str:
        before = {s["uid"] for s in await self.slots()}
        await self.api("POST", "/api/slots", {"template": what[4:]} if what.startswith("tpl:") else {"type": what})
        slot = next(s for s in await self.slots() if s["uid"] not in before)
        await self.api("PATCH", f"/api/slots/{slot['uid']}", {"palette": palette})
        for lay in slot["layouts"]:
            for w in lay["widgets"]:
                if w["type"] == "notify" and not notes:
                    await self.api("DELETE", f"/api/slots/{slot['uid']}/widgets/{w['id']}")
                elif w["type"] in (settings or {}):
                    await self.api("PATCH", f"/api/slots/{slot['uid']}/widgets/{w['id']}",
                                   {"settings": settings[w["type"]]})
        return slot["uid"]

    async def grab(self, path: str):
        with open(os.path.join(self.tmp, "grab.new"), "w") as f:
            f.write(path)
        os.replace(os.path.join(self.tmp, "grab.new"), os.path.join(self.tmp, "grab"))
        while os.path.exists(os.path.join(self.tmp, "grab")):
            await asyncio.sleep(0.05)


# ---------------------------------------------------------------- Chrome (DevTools protocol)
class Chrome:
    def __init__(self, session):
        self.http, self.n = session, 0

    async def __aenter__(self):
        exe = next((shutil.which(c) or (c if os.path.exists(c) else None) for c in CHROME
                    if shutil.which(c) or os.path.exists(c)), None)
        if exe is None:
            raise SystemExit("Chrome or Chromium not found")
        self.dir = tempfile.mkdtemp(prefix="plinth-chrome-")
        self.p = subprocess.Popen([exe, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir}",
                                   "--hide-scrollbars", "--no-first-run", "--lang=en-US", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port_file = os.path.join(self.dir, "DevToolsActivePort")
        for _ in range(100):
            if os.path.exists(port_file) and os.path.getsize(port_file):
                break
            await asyncio.sleep(0.1)
        with open(port_file) as f:
            port = f.readline().strip()
        async with self.http.get(f"http://127.0.0.1:{port}/json") as r:
            page = next(t for t in await r.json(content_type=None) if t["type"] == "page")
        self.ws = await self.http.ws_connect(page["webSocketDebuggerUrl"], max_msg_size=0)
        return self

    async def __aexit__(self, *exc):
        await self.ws.close()
        self.p.terminate()
        self.p.wait()
        shutil.rmtree(self.dir, ignore_errors=True)

    async def cmd(self, method, **params):
        self.n += 1
        await self.ws.send_json({"id": self.n, "method": method, "params": params})
        while True:
            msg = await self.ws.receive_json(timeout=60)
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg["result"]

    async def js(self, code):
        r = await self.cmd("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"{code}\n{r['exceptionDetails']}")
        return r["result"].get("value")

    async def open(self, path, w, h, dark, mobile=False):
        await self.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=2, mobile=mobile)
        await self.cmd("Emulation.setEmulatedMedia",
                       features=[{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}])
        await self.cmd("Page.navigate", url="about:blank")        # a new #area alone would not reload the page
        await self.cmd("Page.navigate", url=f"http://127.0.0.1:{PORT}/{path}")
        await self.wait("document.querySelector('main.page, .setup')")
        await asyncio.sleep(1.5)

    async def wait(self, cond, seconds=20):
        for _ in range(int(seconds * 5)):
            if await self.js(f"!!({cond})"):
                return
            await asyncio.sleep(0.2)
        raise RuntimeError(f"Never true: {cond}")

    async def click(self, text, sel="button"):
        await self.js(f"""(() => {{ const b = [...document.querySelectorAll({sel!r})]
            .find(x => x.textContent.trim().startsWith({text!r}) && x.offsetParent);
            if (!b) throw new Error('not found: ' + {text!r}); b.click() }})()""")
        await asyncio.sleep(0.8)

    async def shot(self, path, bottom: str | None = None):
        """Save the window; bottom = CSS selector whose lower edge ends the picture."""
        clip = {}
        if bottom:
            r = await self.js(f"""(() => {{ const r = document.querySelector({bottom!r}).getBoundingClientRect();
                return [innerWidth, Math.min(innerHeight, Math.round(r.bottom + 20)), Math.round(scrollY)] }})()""")
            clip = {"clip": {"x": 0, "y": r[2], "width": r[0], "height": r[1], "scale": 1}}
        data = await self.cmd("Page.captureScreenshot", format="webp", quality=86, **clip)
        with open(path, "wb") as f:
            f.write(base64.b64decode(data["data"]))
        print(f"  {os.path.basename(path)}  {os.path.getsize(path) // 1024} kB")


# ---------------------------------------------------------------- pictures
async def web_shots(a, http, chrome):
    async with App(a, http) as app:
        old = [s["uid"] for s in await app.slots()]
        main = await app.add("tpl:spectrum_fade", "cover")
        await app.api("PUT", "/api/current", {"uid": main})
        for uid in old:                                # first, so that no name gets a number ("Glow line 2")
            await app.api("DELETE", f"/api/slots/{uid}")
        for tpl, pal in (("turntable", "cover"), ("glow", "cover"), ("flipclock", "weiss"), ("rainclock", "weiss"),
                         ("shelf", "weiss")):
            await app.add("tpl:" + tpl, pal)
        await asyncio.sleep(8)                         # recognize the song
        for dark in (False, True):
            end = "dark" if dark else "light"

            def out(name):
                return os.path.join(a.out, f"{name}-{end}.webp")
            await chrome.open("#display", 900, 960, dark)
            await chrome.wait("document.querySelector('.preview img') && document.querySelector('a.track img')")
            await chrome.shot(out("web-display"))
            await chrome.open("#display", 390, 844, dark, mobile=True)
            await chrome.wait("document.querySelector('.preview img') && document.querySelector('a.track img')")
            await chrome.shot(out("web-phone"))
            await chrome.open("#display", 1280, 1100, dark)
            await chrome.js("document.querySelector('.slot-row button.name').click()")
            await asyncio.sleep(0.5)
            await chrome.click("Edit layout")
            await chrome.wait("document.querySelector('.editor-page')")
            await chrome.click("With title", ".tab")
            await chrome.js("document.querySelectorAll('.layer .pick')[0].click()")      # title
            await asyncio.sleep(3)
            await chrome.shot(out("web-editor"), ".editor-page .lib")
            await chrome.open("#library", 900, 620, dark)
            await chrome.wait("document.querySelector('#library tbody tr')")
            await asyncio.sleep(1)
            await chrome.shot(out("web-library"), "#library")
            await chrome.open("#devices", 900, 900, dark)
            await chrome.wait("document.querySelector('.device select, .device .segments, .device [role=radiogroup]')")
            await asyncio.sleep(0.5)
            await chrome.shot(out("web-devices"), "#lights + .card")
            await chrome.open("#plugins", 900, 760, dark)
            await chrome.js("[...document.querySelectorAll('#plugins summary, #plugins button, #plugins .row')]"
                            ".find(x => x.textContent.includes('Reviewed plugins')).click()")
            await asyncio.sleep(4)
            await chrome.shot(out("web-plugins"), "#plugins")


async def wifi_shots(a, http, chrome):
    async with App(a, http, PLINTH_WIFI_SIM="offline") as app:
        for _ in range(40):
            if (await app.api("GET", "/api/wifi/portal"))["portal"]:
                break
            await asyncio.sleep(0.5)
        for dark in (False, True):
            await chrome.open("", 390, 700, dark, mobile=True)
            await chrome.js("document.querySelector('.net .pick').click()")
            await asyncio.sleep(0.5)
            await chrome.shot(os.path.join(a.out, f"web-wifi-{'dark' if dark else 'light'}.webp"), ".country")


async def widget_shots(a, http, chrome):
    names = [n for n in WIDGETS if not a.widget or n in a.widget]
    async with App(a, http) as app:
        await asyncio.sleep(6)
        for name in names:
            what, palette, settings, wait = WIDGETS[name]
            uid = await app.add(what, palette, settings, notes=False)
            await app.api("PUT", "/api/current", {"uid": uid})
            await asyncio.sleep(wait)
            png = os.path.join(app.tmp, name + ".png")
            await app.grab(png)
            # Chrome scales it down and writes WebP, so no extra image library is needed
            with open(png, "rb") as f:
                src = base64.b64encode(f.read()).decode()
            url = await chrome.js(f"""(async () => {{ const i = new Image(); i.src = 'data:image/png;base64,{src}';
                await i.decode(); const c = document.createElement('canvas'); c.width = 1200; c.height = 300;
                const x = c.getContext('2d'); x.imageSmoothingQuality = 'high'; x.drawImage(i, 0, 0, 1200, 300);
                return c.toDataURL('image/webp', 0.86) }})()""")
            path = os.path.join(a.out, f"widget-{name}.webp")
            with open(path, "wb") as f:
                f.write(base64.b64decode(url.split(",")[1]))
            print(f"  widget-{name}.webp  {os.path.getsize(path) // 1024} kB")
            await app.api("DELETE", f"/api/slots/{uid}")


async def run(a):
    import aiohttp
    os.makedirs(a.out, exist_ok=True)
    async with aiohttp.ClientSession() as http, Chrome(http) as chrome:
        if a.only in (None, "web"):
            await web_shots(a, http, chrome)
            await wifi_shots(a, http, chrome)
        if a.only in (None, "widgets"):
            await widget_shots(a, http, chrome)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=os.path.join(ROOT, "docs", "assets", "screens"))
    p.add_argument("--only", choices=("web", "widgets"))
    p.add_argument("--widget", action="append", help="only this widget picture (repeatable)")
    p.add_argument("--records")
    p.add_argument("--fonts")
    p.add_argument("--music")
    p.add_argument("--serve", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.serve:
        serve(a.serve, a)
    else:
        asyncio.run(run(a))


if __name__ == "__main__":
    main()
