"""Widget "Discogs collection": covers of your own record collection, meant for idle times.

Two styles:
- "Large cover": one cover, next to it artist, title, year/label/format. Changes every few seconds with
  a soft cross-fade, the background optionally blurred from the cover.
- "Ticker": covers side by side that slowly move to the left, artist and title below.

The collection is loaded by `discogs.py` in the background (connection in the web interface under Music → Discogs).
Frugal for the Pi: slides and tiles are prepared in their own thread as finished, opaque images
(only the text is made in the main thread). Cross-fading blends two opaque images (≈ 20 ms on
the Pi), 1 fps between changes. The widget is opaque; background "None" = colour of the palette.
"""
from __future__ import annotations

import functools
import math
import random
import threading
import time
from datetime import datetime

import pygame

from .. import fonts
from ..analysis import Frame
from ..discogs import COLLECTION
from ..settings import Setting
from ..surfaces import solid
from ..trackinfo import fit, fit_title
from .base import View
from ..i18n import tr

FADE_IN = 1.2                         # s cross-fade
SPEEDS = {"slow": 20, "medium": 40, "fast": 80}   # pixels per second


@functools.lru_cache(maxsize=16)
def _caption_height(fs: int) -> int:
    """Height of the two lines below a ticker cover as they are really drawn, so that descenders (g, y, p) fit."""
    lines = [fonts.font(fs, w).render("Ag", True, (255, 255, 255)) for w in ("SemiBold", "Regular")]
    return round(fs * 0.45) + sum(img.get_height() for img in lines)


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class _Loader:
    """Prepares images in its own thread (load the cover, scale it down, put the slide together).

    request(key, job) returns the finished result, otherwise None (ask again later); False = didn't work.
    key[0] is the release id (for keep()). The caller renders text beforehand in the main thread (fonts are
    not meant for several threads) and passes the finished surfaces in job.
    """

    def __init__(self):
        self._done: dict = {}
        self._want: list = []
        self._lock = threading.Lock()
        self._wake = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="discogs-cover").start()

    def request(self, key: tuple, job):
        with self._lock:
            if key in self._done:
                return self._done[key]
            if all(k != key for k, _ in self._want):
                self._want.append((key, job))
                self._wake.set()
        return None

    def keep(self, rids: set):
        """Only keep images of these records (memory)."""
        with self._lock:
            self._done = {k: v for k, v in self._done.items() if k[0] in rids}
            self._want = [w for w in self._want if w[0][0] in rids]

    def _run(self):
        while True:
            self._wake.wait()
            with self._lock:
                item = self._want.pop(0) if self._want else None
                if not self._want:
                    self._wake.clear()
            if item is None:
                continue
            key, job = item
            try:
                res = job()
            except (pygame.error, OSError, ValueError) as e:
                print(f"Discogs cover {key[0]}: {e}")
                res = False
            with self._lock:
                self._done[key] = res


_LOADER: _Loader | None = None


def _loader() -> _Loader:
    global _LOADER
    if _LOADER is None:
        _LOADER = _Loader()
    return _LOADER


def _scaled_cover(rid: int, size: int) -> pygame.Surface:
    src = pygame.image.load(COLLECTION.cover_file(rid))
    sw, sh = src.get_size()
    k = size / max(sw, sh)
    return pygame.transform.smoothscale(src, (max(1, round(sw * k)), max(1, round(sh * k)))), src


def _blurred(src: pygame.Surface, w: int, h: int) -> pygame.Surface:
    """Blurred, darkened background from the cover: scale a matching crop down tiny, then up again."""
    sw, sh = src.get_size()
    k = max(w / sw, h / sh)
    cw, ch = min(sw, round(w / k)), min(sh, round(h / k))
    crop = src.subsurface(pygame.Rect((sw - cw) // 2, (sh - ch) // 2, cw, ch))
    tiny = pygame.transform.smoothscale(crop, (max(2, w // 48), max(2, h // 48)))
    tiny = pygame.transform.smoothscale(tiny, (max(2, w // 12), max(2, h // 12)))
    img = pygame.transform.smoothscale(tiny, (w, h))
    img.fill((95, 95, 95), special_flags=pygame.BLEND_MULT)
    return img


_SHADOWS: dict = {}


def _shadow(cw: int, ch: int) -> tuple[pygame.Surface, int]:
    """Soft shadow below the cover (once per size)."""
    pad = 12
    sh = _SHADOWS.get((cw, ch))
    if sh is None:
        sh = pygame.Surface((cw + 2 * pad, ch + 2 * pad), pygame.SRCALPHA)
        box = pygame.Surface((cw, ch), pygame.SRCALPHA)
        for i, a in ((10, 18), (6, 26), (3, 40)):
            box.fill((0, 0, 0, a))
            sh.blit(pygame.transform.smoothscale(box, (cw + 2 * i, ch + 2 * i)), (pad - i, pad - i + i // 2))
        _SHADOWS[(cw, ch)] = sh
    return sh, pad


class DiscogsWidget(View):
    id = "discogs"
    name = "Discogs collection"
    order = 61
    category = "sonstiges"
    calm = True
    uses_palette = False                 # background "None" uses the background colour of the palette
    full_redraw = True                   # opaque: paints the whole area every frame
    min_size = (4, 2)
    default_size = (24, 6)
    fps = 1
    settings_schema = [
        Setting("style", "Style", "choice", "cover",
                options=[("cover", "Large cover"), ("band", "Ticker")]),
        Setting("order", "Order", "choice", "random",
                options=[("random", "Random"), ("added", "Most recently added first"),
                         ("artist", "By artist")]),
        Setting("interval", "Change every", "choice", "20",
                options=[("10", "10 seconds"), ("20", "20 seconds"), ("45", "45 seconds"),
                         ("120", "2 minutes")], visible_if={"style": "cover"}),
        Setting("background", "Background", "choice", "blur",
                options=[("blur", "Blurred from the cover"), ("none", "None")], visible_if={"style": "cover"}),
        Setting("speed", "Speed", "choice", "medium",
                options=[("slow", "Slow"), ("medium", "Medium"), ("fast", "Fast")],
                visible_if={"style": "band"}),
        Setting("text", "Show artist and title", "bool", True),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._rng = random.Random()
        self._seen = None
        self._deck: list = []            # order of the records (release ids)
        self._pos = 0
        self._recs: dict = {}
        self._reset()

    def _reset(self):
        # large cover
        self._cur = None                 # (rid, finished opaque slide)
        self._old = None
        self._t_change = 0.0             # when the current record came
        self._fading = False
        self._next_rid = None
        self._next_text = None
        # ticker
        self._tiles: list = []           # [(rid, surface)], left → right
        self._offset = 0.0               # how far the first element has already moved to the left

    def settings_changed(self):
        self._seen = None

    # ---------- order ----------
    def _refresh(self):
        recs = [r for r in COLLECTION.records() if r.has_cover]
        self._recs = {r.id: r for r in recs}
        order = self.setting("order")
        ids = [r.id for r in recs]
        if order == "added":
            ids = [r.id for r in sorted(recs, key=lambda r: -r.added)]
        elif order == "artist":
            ids = [r.id for r in sorted(recs, key=lambda r: (r.artist.casefold(), r.year, r.title.casefold()))]
        else:
            # keep the order shown so far, sprinkle new ones in randomly
            known = [i for i in self._deck if i in self._recs]
            new = [i for i in ids if i not in set(known)]
            self._rng.shuffle(new)
            for i in new:
                known.insert(self._rng.randint(self._pos if self._pos <= len(known) else 0, len(known)), i)
            ids = known
        if order != "random" and self._deck and self._pos < len(self._deck):
            # continue at the same record
            cur = self._deck[self._pos]
            self._pos = ids.index(cur) if cur in ids else 0
        self._deck = ids
        self._pos = min(self._pos, max(0, len(ids) - 1))

    def _take(self) -> int | None:
        if not self._deck:
            return None
        if self._pos >= len(self._deck):
            self._pos = 0
            if self.setting("order") == "random":       # new round, nothing twice until all have had their turn
                last = self._deck[-1]
                self._rng.shuffle(self._deck)
                if len(self._deck) > 1 and self._deck[0] == last:
                    self._deck.append(self._deck.pop(0))
        rid = self._deck[self._pos]
        self._pos += 1
        return rid

    # ---------- Text ----------
    @staticmethod
    def _meta(r) -> str:
        return " · ".join(x for x in (str(r.year) if r.year else "", r.label, r.format) if x)

    @staticmethod
    def _since(r) -> str:
        if not r.added:
            return ""
        d = datetime.fromtimestamp(r.added)
        return tr("In the collection since {month} {year}", month=tr(MONTHS[d.month - 1]), year=d.year)

    # ---------- large cover ----------
    def _cover_geom(self):
        m = max(6, round(self.h * 0.08))
        size = min(480, self.h - 2 * m)
        text = self.setting("text") and self.w - size - 2 * m >= self.h * 0.9
        return m, size, text

    def _texts(self, rid: int):
        """Text lines for the slide (rendered in the main thread)."""
        r = self._recs[rid]
        m, size, text = self._cover_geom()
        if not text:
            return [], 0
        tw = min(round(self.w * 0.45), self.w - size - 3 * m)
        af = fonts.font(max(12, round(self.h * 0.12)), "SemiBold")
        tf = fonts.font(max(11, round(self.h * 0.085)), "Regular")
        mf = fonts.font(max(9, round(self.h * 0.055)), "Regular")
        lines = [(af, r.artist, (244, 244, 240)), (tf, r.title, (206, 206, 200)),
                 (mf, self._meta(r), (150, 150, 145)), (mf, self._since(r), (118, 118, 114))]
        return [f.render((fit_title if i == 1 else fit)(t, f, tw), True, c) for i, (f, t, c) in enumerate(lines) if t], tw

    def _slide_job(self, rid: int, texts: list, tw: int):
        """Slide as an opaque image, a bit larger than the area (margin for burn-in protection). Runs in the thread."""
        m, size, _ = self._cover_geom()
        w, h, pad = self.w, self.h, self._PAD
        blur = self.setting("background") == "blur"
        bg_col = self.palette.background

        def job():
            cover, src = _scaled_cover(rid, size)
            # same format as the app's surface (32 bit without alpha) – JPEGs come as 24 bit, which would make
            # cross-fading ≈ 5× slower on the Pi
            out = solid((w + 2 * pad, h + 2 * pad))
            if blur:
                out.blit(_blurred(src, w + 2 * pad, h + 2 * pad), (0, 0))
            else:
                out.fill(bg_col)
            x = max(m, (w - size - m - tw) // 2) if texts else (w - size) // 2
            cw, ch = cover.get_size()
            cx, cy = pad + x + (size - cw) // 2, pad + (h - ch) // 2
            sh, sp = _shadow(cw, ch)
            out.blit(sh, (cx - sp, cy - sp))
            out.blit(cover, (cx, cy))
            if texts:
                gaps = [round(h * 0.012), round(h * 0.05), round(h * 0.012)]
                total = sum(i.get_height() for i in texts) + sum(gaps[:len(texts) - 1])
                y, tx = pad + (h - total) // 2, pad + x + size + m
                for k, img in enumerate(texts):
                    out.blit(img, (tx, y))
                    y += img.get_height() + (gaps[k] if k < len(gaps) else 0)
            return out
        return job

    _PAD = 12                            # margin of the slide for burn-in protection

    def _draw_cover(self, surf: pygame.Surface, now: float):
        interval = float(self.setting("interval"))
        loader = _loader()
        key_extra = (self.w, self.h, self.setting("background"), self.setting("text"))
        # prepare the next record (text here, image in the thread) – only after the cross-fade, so that the thread
        # doesn't take computing time away from the cross-fade
        if self._fading and self._cur is not None:
            pass
        elif self._next_rid is None or self._next_rid not in self._recs:
            self._next_rid = self._take()
            self._next_text = None
        nxt = self._next_rid
        ready = None
        if nxt is not None and not (self._fading and self._cur is not None):
            if self._next_text is None:
                self._next_text = self._texts(nxt)
            res = loader.request((nxt, "slide") + key_extra, self._slide_job(nxt, *self._next_text))
            if res is False:
                self._next_rid = None                # skip a broken cover
            elif res is not None:
                ready = res
        if not self._fading and ready is not None and (self._cur is None or now - self._t_change >= interval):
            self._old = self._cur
            self._cur = (nxt, ready)
            self._next_rid = None
            self._t_change = now
            self._fading = True
            loader.keep({self._cur[0]} | ({self._old[0]} if self._old else set()))
        if self._cur is None:
            surf.fill(self.palette.background)
            return self._message(surf)
        t = now - self._t_change
        p = _ease(t / FADE_IN) if self._fading else 1.0
        if self._fading and t >= FADE_IN:
            self._fading, self._old, p = False, None, 1.0
        # burn-in protection: the slide moves a little every minute (the slide's margin fills the edges)
        a = 2 * math.pi * (int(time.time() // 60) % 30) / 30
        pos = (round(-self._PAD + self._PAD * 0.8 * math.cos(a)), round(-self._PAD + 4 * math.sin(a)))
        # cross-fade: old slide opaque, new one on top with growing opacity (both without alpha → cheap)
        if p < 1.0:
            if self._old is not None:
                surf.blit(self._old[1], pos)
            else:
                surf.fill(self.palette.background)
            self._cur[1].set_alpha(round(255 * p))
            surf.blit(self._cur[1], pos)
            self._cur[1].set_alpha(None)
        else:
            surf.blit(self._cur[1], pos)
        self.fps = 20 if self._fading else 1
        return None

    # ---------- ticker ----------
    def _band_geom(self):
        m = max(4, round(self.h * 0.06))
        text = self.setting("text") and self.h >= 160
        fs = max(10, round(self.h * 0.05))
        text_h = _caption_height(fs) if text else 0
        size = min(480, self.h - 2 * m - text_h)
        gap = max(6, round(size * 0.08))
        return m, size, gap, text, fs

    def _tile_job(self, rid: int):
        """Tile (cover + text below) as an opaque image. Text here, assembly in the thread."""
        r = self._recs[rid]
        m, size, gap, text, fs = self._band_geom()
        h, bg_col = self.h - 2 * m, self.palette.background
        texts = []
        if text:
            af, tf = fonts.font(fs, "SemiBold"), fonts.font(fs, "Regular")
            texts = [f.render(fn(t, f, size), True, c)
                     for f, t, c, fn in ((af, r.artist, (236, 236, 232), fit), (tf, r.title, (160, 160, 155), fit_title)) if t]

        def job():
            cover, _ = _scaled_cover(rid, size)
            s = solid((size, h))
            s.fill(bg_col)
            cw, ch = cover.get_size()
            s.blit(cover, ((size - cw) // 2, size - ch))           # flush at the bottom, if not square
            y = size + round(fs * 0.45)
            for img in texts:
                s.blit(img, (0, y))
                y += img.get_height()
            return s
        return job

    def _draw_band(self, surf: pygame.Surface, dt: float):
        m, size, gap, _, _ = self._band_geom()
        loader = _loader()
        step = size + gap
        key_extra = (self.w, self.h, self.setting("text"))
        # as many tiles as make the band reach across the whole width (+ one for preloading);
        # small collections simply repeat
        need = self.w // step + 2
        while len(self._tiles) < need + 1:
            rid = self._take()
            if rid is None:
                break
            self._tiles.append([rid, None, None])
        for t in self._tiles:
            if t[1] is None:
                if t[2] is None:
                    t[2] = self._tile_job(t[0])
                res = loader.request((t[0], "tile") + key_extra, t[2])
                if res is not None:
                    t[1] = res
        self._tiles = [t for t in self._tiles if t[1] is not False]
        surf.fill(self.palette.background)
        if not self._tiles:
            return self._message(surf)
        # only move on when all visible tiles are ready (otherwise wait briefly instead of a gap)
        if all(t[1] is not None for t in self._tiles[:need]):
            self._offset += SPEEDS.get(self.setting("speed"), 40) * dt
        if self._offset >= step and self._tiles[0][1] is not None:
            self._offset -= step
            self._tiles.pop(0)
            loader.keep({t[0] for t in self._tiles})
        x = round(-self._offset) + (gap // 2)
        for _, tile, _ in self._tiles:
            if tile is None or x > self.w:
                break
            surf.blit(tile, (x, m))
            x += step
        self.fps = min(30, SPEEDS.get(self.setting("speed"), 40))
        return None

    # ---------- notes ----------
    def _message(self, surf: pygame.Surface):
        info = COLLECTION.info()
        if not info["connected"]:
            text = tr("Connect Discogs: web interface → Music → Discogs")
        elif info["records"] and not info["covers"]:
            text = tr("Loading covers …")
        elif info["syncing"] or not info["records"]:
            text = tr("Loading the collection …") if info["syncing"] else tr("No records in the collection")
        else:
            text = tr("Preparing covers …")
        f = fonts.font(max(12, self.h // 16), "Regular")
        msg = f.render(fit(text, f, self.w - 16), True, (130, 130, 126))
        surf.blit(msg, msg.get_rect(center=(self.w // 2, self.h // 2)))
        self.fps = 1
        return None

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        key = (COLLECTION.version, self.setting("order"), self.setting("style"), self.setting("text"),
               self.setting("background"))
        if key != self._seen:
            restyle = self._seen is None or key[1:] != self._seen[1:]
            self._seen = key
            self._refresh()
            if restyle:
                self._reset()
        if not self._deck:
            surf.fill(self.palette.background)
            return self._message(surf)
        if self.setting("style") == "band":
            return self._draw_band(surf, min(dt, 0.2))
        return self._draw_cover(surf, time.monotonic())
