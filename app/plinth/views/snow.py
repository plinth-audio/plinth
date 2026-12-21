"""Widget "Snowfall": flakes at three depths fall over everything below; snow piles up at the bottom.

Two kinds:
- Snowfall: it keeps snowing calmly, strong bass makes the flakes swirl up briefly.
- Snow globe: the snow mostly lies at the bottom; on a new song (and optionally on strong bass
  or every few minutes) it is stirred up and then slowly sinks again.

Transparent. Frugal: flakes are prepared small images (3 depths × 2 sizes), positions in numpy,
per frame only blits; the snow cover is a height profile (one value every 8 px), drawn as one polygon.
"""
from __future__ import annotations

import math
import time

import numpy as np
import pygame

from .. import events
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext

AMOUNT = {"few": 70, "mid": 150, "many": 260}        # flakes at 1920 × 480
LAYER_R = (1.6, 2.6, 4.2)                            # radius per depth (back … front)
LAYER_A = (0.42, 0.68, 0.95)                         # opacity per depth
LAYER_V = (22.0, 38.0, 62.0)                         # falling speed px/s at 480 px height
BIN = 8                                              # snow cover: one value per 8 px


class SnowView(View):
    id = "snow"
    name = "Snowfall"
    order = 95
    category = "sonstiges"
    transparent = True
    calm = True                                   # fits the idle state
    min_size = (2, 1)
    default_size = (24, 6)
    default_palette = "weiss"
    uses_palette = False
    fps = 20
    settings_schema = [
        Setting("mode", "Kind", "choice", "fall", options=[("fall", "Snowfall"), ("globe", "Snow globe")]),
        Setting("amount", "Amount", "choice", "mid", options=[("few", "A few flakes"), ("mid", "Snowfall"),
                                                             ("many", "Blizzard")]),
        Setting("pile", "Snow piles up", "bool", True),
        Setting("react", "Swirls up with the bass", "bool", True),
        Setting("stir", "Shake the snow globe", "choice", "track",
                options=[("track", "On a new song"), ("5", "On a new song and every 5 min"),
                         ("1", "On a new song and every minute")], visible_if={"mode": "globe"}),
        Setting("brightness", "Brightness", "range", 90, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.rng = np.random.default_rng()
        self._sprites: list[list[pygame.Surface]] = []
        self.k = self.h / 480                              # scale the speeds with the height
        self.n = 0
        self.pile = np.zeros(self.w // BIN + 2, np.float32)
        self.t = 0.0
        self._slow = 0.0
        self._seen_ev = 0
        self._stir_t = time.monotonic()
        self._make(fill=True)
        x = np.arange(len(self.pile), dtype=np.float32)          # it has already snowed
        self.pile[:] = self.h * 0.025 * (1 + 0.35 * np.sin(x * 0.09) + 0.2 * np.sin(x * 0.23 + 1))

    # ---------- images ----------
    def _build_sprites(self):
        b = self.setting("brightness") / 100
        self._sprites = []
        for r0, a0 in zip(LAYER_R, LAYER_A):
            row = []
            for s in (0.8, 1.2):
                r = max(1.0, r0 * s * max(0.6, self.k) ** 0.5)
                n = int(math.ceil(r * 2.4)) * 2 + 1
                c = n / 2
                yy, xx = np.mgrid[0:n, 0:n].astype(np.float32) + 0.5
                d2 = (xx - c) ** 2 + (yy - c) ** 2
                a = np.exp(-d2 / (2 * (r * 0.62) ** 2))            # soft, like out of focus in the background
                img = pygame.Surface((n, n), pygame.SRCALPHA)
                img.fill((255, 255, 255, 0))
                al = pygame.surfarray.pixels_alpha(img)
                al[...] = np.clip(a * a0 * b * 255, 0, 255).astype(np.uint8).T
                del al
                row.append(img)
            self._sprites.append(row)
        self._pile_col = (255, 255, 255, round(235 * b))
        self._pile_edge = (255, 255, 255, round(255 * b))

    def settings_changed(self):
        self._sprites = []
        if self.n != self._target():
            self._make(fill=False)

    def set_palette(self, palette: Palette):
        self.palette = palette

    # ---------- flakes ----------
    def _target(self) -> int:
        return max(10, int(AMOUNT.get(self.setting("amount"), 150) * self.w * self.h / (1920 * 480)))

    def _make(self, fill: bool):
        n = self._target()
        rng = self.rng
        old = self.n
        def grow(a, new):
            return np.concatenate([a[:n], new])[:n] if old else new
        new = max(0, n - old) if old else n
        self.x = grow(getattr(self, "x", None), rng.uniform(0, self.w, new).astype(np.float32))
        self.y = grow(getattr(self, "y", None), (rng.uniform(0, self.h, new) if fill else
                                                  rng.uniform(-self.h, 0, new)).astype(np.float32))
        self.vx = grow(getattr(self, "vx", None), np.zeros(new, np.float32))
        self.vy = grow(getattr(self, "vy", None), np.zeros(new, np.float32))
        self.layer = grow(getattr(self, "layer", None), rng.choice(3, new, p=(0.45, 0.35, 0.2)).astype(np.int8))
        self.size = grow(getattr(self, "size", None), rng.integers(0, 2, new).astype(np.int8))
        self.ph = grow(getattr(self, "ph", None), rng.uniform(0, 6.28, new).astype(np.float32))
        self.rest = grow(getattr(self, "rest", None), np.zeros(new, bool))     # snow globe: lies at the bottom
        self.n = n
        self.fall_v = np.array(LAYER_V, np.float32)[self.layer] * self.k

    def _stir(self, strength: float):
        """Stir up: flakes get momentum upwards and sideways, the snow cover releases flakes."""
        rng = self.rng
        n = self.n
        self.vy += -rng.uniform(0.3, 1.0, n).astype(np.float32) * 260 * self.k * strength
        self.vx += rng.normal(0, 1, n).astype(np.float32) * 120 * self.k * strength
        if self.setting("mode") == "globe":
            low = self.rest
            self.x[low] = rng.uniform(0, self.w, int(low.sum())).astype(np.float32)
            self.y[low] = self.h - rng.uniform(0, 0.15 * self.h, int(low.sum())).astype(np.float32)
            self.rest[:] = False
            self.pile *= 1.0 - 0.75 * min(1.0, strength)

    # ---------- drawing ----------
    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        dt = min(dt, 0.15)
        self.t += dt
        if not self._sprites:
            self._build_sprites()
        globe = self.setting("mode") == "globe"
        rng = self.rng
        # bass: a short burst above the moving average
        kick = 0.0
        if frame is not None and len(frame.bands) and not frame.silent:
            bass = float(np.mean(frame.bands[: max(1, len(frame.bands) // 8)]))
            self._slow += (bass - self._slow) * min(1.0, dt / 1.2)
            kick = max(0.0, bass - self._slow - 0.12)
        if self.setting("react") and kick > 0:
            self._stir(min(1.0, kick * (2.5 if globe else 1.2)) * (0.6 if globe else 0.25))
        # shake the snow globe: new song, "Show now" in the editor, schedule
        if frame is not None:
            for ev in frame.events:
                if ev.seq > self._seen_ev and ev.kind in (events.TRACK, events.PREVIEW):
                    self._seen_ev = ev.seq
                    self._stir(1.0 if globe else 0.4)
        every = self.setting("stir")
        if globe and every in ("1", "5") and time.monotonic() - self._stir_t > int(every) * 60:
            self._stir(0.8)
            self._stir_t = time.monotonic()
        if frame is not None and frame.events:
            self._stir_t = max(self._stir_t, max(ev.at for ev in frame.events))

        # movement: the speed slowly approaches calm falling, plus swaying and a light wind
        moving = ~self.rest
        relax = min(1.0, dt * (0.9 if globe else 2.0))
        self.vx += (0 - self.vx) * relax
        self.vy += (self.fall_v * (0.55 if globe else 1.0) - self.vy) * relax
        wind = 10 * self.k * math.sin(self.t * 0.13)
        sway = np.sin(self.t * (0.7 + 0.25 * self.layer) + self.ph) * (6 + 5 * self.layer) * self.k
        self.x += np.where(moving, (self.vx + sway + wind) * dt, 0)
        self.y += np.where(moving, self.vy * dt, 0)
        self.x %= self.w
        top = self.y < -12
        self.y[top] = -12

        # reached the ground?
        pile_on = self.setting("pile")
        bins = (self.x / BIN).astype(np.int32)
        ground = self.h - (self.pile[bins] if pile_on else 0) + self.layer * 3 * self.k
        land = moving & (self.y >= ground)
        if land.any():
            if pile_on:
                np.add.at(self.pile, bins[land], (0.6 + 0.5 * self.layer[land]) * 1.6 * self.k)
            if globe:
                # in the globe the flakes stay at the bottom (invisible in the cover) until it is shaken
                keep_flying = rng.random(int(land.sum())) < 0.12          # a few always drift
                idx = np.flatnonzero(land)
                self.rest[idx[~keep_flying]] = True
                self.y[idx[keep_flying]] = -rng.uniform(0, 30, int(keep_flying.sum()))
            else:
                self.y[land] = -rng.uniform(5, 40, int(land.sum())).astype(np.float32)
                self.x[land] = rng.uniform(0, self.w, int(land.sum())).astype(np.float32)
        # snow cover: smooth, thaw, limit
        if pile_on:
            p = self.pile
            p[1:-1] = p[1:-1] * 0.94 + (p[:-2] + p[2:]) * 0.03
            p -= dt * p / (600 if globe else 240)                     # thaws slowly (≈ 4 min)
            np.clip(p, 0, self.h * (0.10 if globe else 0.07), out=p)
        else:
            self.pile[:] = 0

        self.clear(surf)
        sprites = self._sprites
        blit = surf.blit
        xs, ys = self.x.astype(np.int32), self.y.astype(np.int32)
        for i in np.flatnonzero(moving):
            img = sprites[self.layer[i]][self.size[i]]
            o = img.get_width() // 2
            blit(img, (xs[i] - o, ys[i] - o))
        if pile_on and self.pile.max() > 0.5:
            px = np.arange(len(self.pile)) * BIN
            py = self.h - self.pile
            pts = [(0, self.h)] + list(zip(px.tolist(), py.tolist())) + [(self.w, self.h)]
            pygame.draw.polygon(surf, self._pile_col, pts)
        calm = globe and moving.sum() < 0.2 * self.n and np.abs(self.vy[moving]).max(initial=0) < 80 * self.k
        self.fps = 12 if calm else 20
