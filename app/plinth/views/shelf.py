"""Widget "Record shelf": the most recently recognized records as spines on a shelf.

Newest on the left. Every spine gets the colour of its cover and artist/album as its label (reading from bottom
to top, as usual for records). Every few minutes a record pulls out: the spine opens up into the cover,
next to it title, artist and when it played; after a few seconds it is back on the shelf.

Frugal for the Pi: spines and board are only redrawn for a new record (and once per minute for the
burn-in protection); in between draw() reports "unchanged". 30 fps only while opening/closing.
"""
from __future__ import annotations

import hashlib
import math
import random
import time

import pygame

from .. import fonts
from ..analysis import Frame
from ..history import HISTORY
from ..settings import Setting
from ..trackinfo import fit
from .base import View
from ..i18n import tr

OPEN = 0.8          # s opening or closing
HOLD = 12.0         # s the record stays out this long
WOOD = {"wood": ((150, 104, 64), (112, 74, 42)), "dark": ((58, 58, 60), (34, 34, 36))}


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _shade(c, f):
    return tuple(max(0, min(255, round(v * f))) for v in c)


def _ago(since: float) -> str:
    s = max(0, time.time() - since)
    if s < 90:
        return tr("just now")
    if s < 3600:
        return tr("{n} min ago", n=round(s / 60))
    if s < 2 * 3600:
        return tr("1 hr ago")
    if s < 24 * 3600:
        return tr("{n} hrs ago", n=round(s / 3600))
    if s < 2 * 86400:
        return tr("yesterday")
    return tr("{n} days ago", n=round(s / 86400))


class ShelfWidget(View):
    id = "shelf"
    name = "Record shelf"
    order = 59
    category = "lied"
    transparent = True
    calm = True                                   # fits the idle state
    uses_palette = False
    min_size = (4, 2)
    default_size = (24, 6)
    fps = 2
    settings_schema = [
        Setting("pull", "Pull out a record", "choice", "3",
                options=[("0", "Never"), ("1", "Every minute"), ("3", "Every 3 minutes"), ("10", "Every 10 minutes")]),
        Setting("text", "Title next to the cover", "bool", True),
        Setting("board", "Shelf board", "choice", "wood",
                options=[("wood", "Wood"), ("dark", "Dark"), ("none", "None")]),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._seen = None
        self._spines: list[pygame.Surface] = []
        self._entries = []
        self._open_i = None          # index of the pulled-out record
        self._open_t0 = 0.0
        self._next_pull = time.monotonic() + 20
        self._last_pick = None
        self._cover_cache: dict = {}
        self._done_on = None
        self._rng = random.Random()

    def settings_changed(self):
        self._seen = None

    def activate(self):
        self._done_on = None

    # ---------- building ----------
    def _geometry(self):
        mx = max(6, round(self.w * 0.03))
        top = max(4, round(self.h * 0.07))
        board_h = 0 if self.setting("board") == "none" else max(3, round(self.h * 0.04))
        base = self.h - max(2, round(self.h * 0.05)) - board_h          # top edge of the board
        spine_h = base - top
        spine_w = max(5, round(spine_h * 0.05))
        return mx, top, base, board_h, spine_h, spine_w

    def _spine(self, entry, w: int, h: int) -> pygame.Surface:
        cover = entry.cover
        if cover is not None:
            col = tuple(pygame.transform.average_color(cover)[:3])
        else:
            hsh = int(hashlib.sha1(entry.id.encode()).hexdigest()[:6], 16)
            col = ((hsh >> 16) % 120 + 60, (hsh >> 8) % 120 + 60, hsh % 120 + 60)
        col = _shade(col, 0.85)
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        # looks slightly round: edges darker, middle brighter
        for x in range(w):
            k = 0.78 + 0.3 * math.sin(math.pi * (x + 0.5) / w)
            s.fill((*_shade(col, k), 255), (x, 0, 1, h))
        s.fill((*_shade(col, 1.35), 255), (max(0, w // 4), 0, 1, h))           # highlight edge
        lum = 0.299 * col[0] + 0.587 * col[1] + 0.114 * col[2]
        ink = (24, 24, 24) if lum > 150 else (236, 236, 232)
        size = max(7, round(w * 0.55))
        if size >= 8:
            f = fonts.font(size, "SemiBold")
            label = " · ".join(x for x in (entry.artist, entry.album or entry.title) if x)
            txt = f.render(fit(label, f, round(h * 0.88)), True, ink)
            txt = pygame.transform.rotate(txt, 90)                              # read from bottom to top
            s.blit(txt, txt.get_rect(center=(w // 2, h // 2)))
        return s

    def _rebuild(self):
        items = HISTORY.items()
        mx, top, base, board_h, spine_h, spine_w = self._geometry()
        cap = max(0, (self.w - 2 * mx) // (spine_w + 1))
        self._entries = items[:cap]
        self._spines = []
        for e in self._entries:
            # records are the same height, small deviations look more natural
            jitter = int(hashlib.sha1(e.id.encode()).hexdigest()[:2], 16) % 4
            self._spines.append(self._spine(e, spine_w, spine_h - jitter))
        self._cover_cache.clear()
        if self._open_i is not None and self._open_i >= len(self._entries):
            self._open_i = None

    def _cover(self, entry, size: int):
        key = (entry.id, size)
        img = self._cover_cache.get(key)
        if img is None:
            if entry.cover is not None:
                img = pygame.transform.smoothscale(entry.cover, (size, size))
            else:
                img = pygame.Surface((size, size))
                img.fill(_shade(self._spines[self._entries.index(entry)].get_at((0, 0))[:3], 1.0))
            self._cover_cache[key] = img
        return img

    def _panel(self, entry, h: int, max_w: int) -> pygame.Surface | None:
        if not self.setting("text") or max_w < 120:
            return None
        tf = fonts.font(max(12, round(h * 0.075)), "SemiBold")
        af = fonts.font(max(10, round(h * 0.055)), "Regular")
        gf = fonts.font(max(9, round(h * 0.042)), "Regular")
        lines = [(tf, entry.title, (240, 240, 236)), (af, entry.artist, (190, 190, 186))]
        if entry.album and entry.album != entry.title:
            lines.append((af, entry.album, (150, 150, 146)))
        lines.append((gf, _ago(entry.since), (120, 120, 116)))
        imgs = [f.render(fit(t, f, max_w), True, c) for f, t, c in lines if t]
        w = max(i.get_width() for i in imgs)
        hh = sum(i.get_height() for i in imgs) + 6 * (len(imgs) - 1)
        p = pygame.Surface((w, hh), pygame.SRCALPHA)
        y = 0
        for i in imgs:
            p.blit(i, (0, y))
            y += i.get_height() + 6
        return p

    # ---------- drawing ----------
    def _pick(self):
        n = len(self._entries)
        if n == 0:
            return None
        # prefers the newer records, never the same one twice in a row
        choices = [i for i in range(min(n, 14)) if i != self._last_pick] or [0]
        weights = [1.0 / (1 + 0.25 * i) for i in choices]
        return self._rng.choices(choices, weights)[0]

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        now = time.monotonic()
        minute = int(time.time() // 60)
        key = (HISTORY.version, self.setting("board"), self.setting("text"))
        if key != self._seen:
            self._seen = key
            self._rebuild()
            self._done_on = None
        # pull out a record?
        pull = int(self.setting("pull"))
        if self._open_i is None:
            if pull and now >= self._next_pull and self._entries:
                self._open_i = self._pick()
                self._last_pick = self._open_i
                entry = self._entries[self._open_i]
                self._open_panel = self._panel(entry, self.h, round(self.w * 0.24))
                self._cover(entry, self._geometry()[4])      # enlarge the cover beforehand (≈ 50 ms on the Pi)
                self._open_t0 = now = time.monotonic()       # opening only starts afterwards: no jerk
        p = 0.0
        if self._open_i is not None:
            t = now - self._open_t0
            if t < OPEN:
                p = _ease(t / OPEN)
            elif t < OPEN + HOLD:
                p = 1.0
            elif t < 2 * OPEN + HOLD:
                p = _ease(1 - (t - OPEN - HOLD) / OPEN)
            else:
                self._open_i = None
                self._next_pull = now + max(1, pull) * 60
                self._done_on = None
        moving = self._open_i is not None and 0.0 < p < 1.0 or (
            self._open_i is not None and now - self._open_t0 < 0.05)
        still_key = (minute, self._open_i, p == 1.0)
        if not moving and self._done_on is surf and getattr(self, "_still", None) == still_key:
            return False
        self._still = still_key

        self.clear(surf)
        mx, top, base, board_h, spine_h, spine_w = self._geometry()
        # burn-in protection: everything moves a little every minute (one round per hour)
        a = 2 * math.pi * (minute % 60) / 60
        ox = round(min(8, self.w // 200) * math.cos(a))
        if board_h:
            light, dark = WOOD[self.setting("board")]
            r = pygame.Rect(mx // 2 + ox, base, self.w - mx + 0, board_h)
            pygame.draw.rect(surf, dark, r.move(0, 1), border_radius=2)
            pygame.draw.rect(surf, light, r.inflate(0, -1).move(0, -1), border_radius=2)
        if not self._entries:
            f = fonts.font(max(12, self.h // 16), "Regular")
            msg = f.render(tr("Your recently played records will soon stand here"), True, (120, 120, 116))
            if msg.get_width() < self.w - 20:
                surf.blit(msg, msg.get_rect(center=(self.w // 2, (top + base) // 2)))
            self._done_on = surf
            return None

        gap = 1
        panel = getattr(self, "_open_panel", None) if self._open_i is not None else None
        cover_w = round(spine_w + (spine_h - spine_w) * p) if self._open_i is not None else spine_w
        extra = cover_w - spine_w
        if panel is not None:
            extra += round((panel.get_width() + spine_h * 0.08) * p)
        total = len(self._spines) * (spine_w + gap) + extra
        x = max(mx, (self.w - total) // 2 if total < self.w - 2 * mx else mx) + ox
        for i, sp in enumerate(self._spines):
            if i == self._open_i and p > 0:
                if p < 0.12:                                   # first the spine turning …
                    img = pygame.transform.scale(sp, (cover_w, sp.get_height()))
                    surf.blit(img, (x, base - sp.get_height()))
                else:                                          # … then the cover opening
                    cov = self._cover(self._entries[i], spine_h)
                    img = pygame.transform.scale(cov, (cover_w, spine_h))
                    surf.blit(img, (x, base - spine_h))
                    shade = round(120 * (1 - p))
                    if shade:
                        surf.fill((shade, shade, shade, 0), (x, base - spine_h, cover_w, spine_h),
                                  special_flags=pygame.BLEND_RGBA_SUB)
                x += cover_w + gap
                if panel is not None:
                    pad = round(spine_h * 0.04)
                    if p > 0.6:
                        pi = panel.copy() if p < 1 else panel
                        if p < 1:
                            pi.set_alpha(round(255 * (p - 0.6) / 0.4))
                        surf.blit(pi, (x + pad, base - spine_h + round(spine_h * 0.04)))
                    x += round((panel.get_width() + spine_h * 0.08) * p)
            else:
                surf.blit(sp, (x, base - sp.get_height()))
                x += spine_w + gap
            if x > self.w:
                break
        self.fps = 30 if moving else 2
        self._done_on = surf
        return None
