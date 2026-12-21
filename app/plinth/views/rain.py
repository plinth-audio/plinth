"""Widget "Raindrops": drops on a window pane. They land, stay stuck, dry slowly;
now and then one gets too heavy and runs down, collects smaller ones and leaves a trail.

Transparent: lies like a pane over other widgets (e.g. over the clock or a cover).
Frugal: drops are prepared small images (once per size and brightness level), per frame only blits.
"""
from __future__ import annotations

import math
import random

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext

LEVELS = 8           # brightness levels while drying
AMOUNT = {"few": 1.2, "mid": 3.0, "many": 7.0}     # new drops per second (full width 1920 px)


class _Drop:
    __slots__ = ("x", "y", "r", "life", "age", "vy", "run", "trail_t", "wob")

    def __init__(self, x, y, r, life):
        self.x, self.y, self.r, self.life, self.age = x, y, r, life, 0.0
        self.vy, self.run, self.trail_t, self.wob = 0.0, False, 0.0, random.uniform(0, 6.3)


class RainView(View):
    id = "rain"
    name = "Raindrops"
    order = 94
    category = "sonstiges"
    transparent = True
    calm = True                                   # fits the idle state
    min_size = (2, 1)
    default_size = (24, 6)
    default_palette = "ozean"
    fps = 15
    settings_schema = [
        Setting("amount", "Rain", "choice", "mid", options=[("few", "Drizzle"), ("mid", "Rain"), ("many", "Shower")]),
        Setting("size", "Drop size", "range", 100, min=50, max=200, step=10, unit="%"),
        Setting("react", "More rain with music", "bool", True),
        Setting("brightness", "Brightness", "range", 80, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.drops: list[_Drop] = []
        self._sprites: dict = {}
        self._rng = random.Random()
        self.level = 0.0
        self.kick = 0.0
        self._slow = 0.0
        self.set_palette(ctx.palette)
        for _ in range(int(self.w * self.h / 20000)):          # the pane is already wet
            self._spawn(age=self._rng.uniform(0, 20))

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._sprites.clear()

    def settings_changed(self):
        self._sprites.clear()

    # ---------- images ----------
    def _sprite(self, r: int, level: int) -> pygame.Surface:
        key = (r, level)
        s = self._sprites.get(key)
        if s is not None:
            return s
        size = 2 * r + 2
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        nx, ny = (xx - r - 0.5) / r, (yy - r - 0.5) / (r * 1.08)          # slightly elongated downwards
        d = np.sqrt(nx * nx + ny * ny)
        inside = np.clip((1.0 - d) * r, 0, 1)                             # soft edge, 1 px
        tint = np.array(self.palette.top, np.float32)
        light = np.array([255, 255, 255], np.float32) * 0.6 + tint * 0.4
        # lens: body hardly visible, a bright rim at the bottom (refraction), a highlight at the top left
        rim = np.clip((d - 0.55) / 0.45, 0, 1) * np.clip(ny + 0.2, 0, 1) ** 1.5
        spot = np.exp(-(((nx + 0.38) ** 2 + (ny + 0.42) ** 2) / 0.035))
        body = 0.10 + 0.25 * np.clip(-ny, 0, 1)
        a = inside * np.clip(body + 0.9 * rim + 1.0 * spot, 0, 1)
        f = (self.setting("brightness") / 100) * (level + 1) / LEVELS
        col = np.clip(light[None, None, :] * (0.35 + 0.65 * np.clip(rim + spot, 0, 1))[..., None], 0, 255)
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        px = pygame.surfarray.pixels3d(surf)
        px[...] = col.transpose(1, 0, 2).astype(np.uint8)
        del px
        al = pygame.surfarray.pixels_alpha(surf)
        al[...] = (a * f * 255).T.astype(np.uint8)
        del al
        if len(self._sprites) > 400:
            self._sprites.clear()
        self._sprites[key] = surf
        return surf

    # ---------- behaviour ----------
    def _spawn(self, age=0.0, small=False):
        k = self.setting("size") / 100 * min(1.0, self.h / 480) ** 0.5
        r = self._rng.uniform(1.5, 3.5) if small else self._rng.choice((3, 4, 5, 6, 7, 8, 10, 12, 15)) * k
        d = _Drop(self._rng.uniform(0, self.w), self._rng.uniform(0, self.h), max(1.5, r),
                  self._rng.uniform(25, 70))
        d.age = age
        self.drops.append(d)
        return d

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        dt = min(dt, 0.2)
        rng = self._rng
        music = 0.0 if frame is None or frame.silent else 1.0
        self.level += (music - self.level) * min(1.0, dt / 1.5)
        if frame is not None and len(frame.bands):
            bass = float(np.mean(frame.bands[: max(1, len(frame.bands) // 8)])) * music
            self._slow += (bass - self._slow) * min(1.0, dt / 1.5)
            self.kick = max(0.0, bass - self._slow - 0.08) * 4
        react = self.setting("react")
        rate = AMOUNT.get(self.setting("amount"), 3.0) * self.w / 1920 * (1 + (1.5 * self.level if react else 0))
        n_new = rate * dt + (self.kick * 3 if react else 0)
        while n_new > 0:
            if rng.random() < n_new:
                self._spawn()
            n_new -= 1

        alive = []
        runners = [d for d in self.drops if d.run]
        for d in self.drops:
            d.age += dt
            if d.run:
                d.vy = min(d.vy + 260 * dt, 90 + 14 * d.r)
                d.y += d.vy * dt
                d.x += math.sin(d.age * 3 + d.wob) * 8 * dt
                d.trail_t += dt
                if d.trail_t > 0.06 and d.r > 3:                       # trail of tiny droplets
                    d.trail_t = 0.0
                    t = _Drop(d.x + rng.uniform(-1, 1), d.y - d.r * 1.2, rng.uniform(1.5, 2.8), rng.uniform(3, 7))
                    alive.append(t)
                    d.r = max(3.0, d.r - 0.05)
                if d.y - d.r > self.h:
                    continue
            elif d.age > d.life:
                continue
            elif d.r >= 6 and rng.random() < dt * 0.02 * (d.r - 5):   # heavy drops start running
                d.run = True
            alive.append(d)
        # runners collect drops on their way
        if runners:
            keep = []
            for d in alive:
                if not d.run:
                    hit = next((q for q in runners if abs(q.x - d.x) < q.r + d.r * 0.5 and 0 < q.y - d.y < q.r * 2), None)
                    if hit is not None and d.r > 2.2:
                        hit.r = min(16.0, math.sqrt(hit.r * hit.r + d.r * d.r * 0.6))
                        continue
                keep.append(d)
            alive = keep
        self.drops = alive[-int(240 * self.w * self.h / (1920 * 480)) - 20:]   # upper limit (Pi)

        self.clear(surf)
        for d in self.drops:
            # landing: fade in briefly; drying: paler and smaller towards the end
            fade = min(1.0, d.age / 0.25)
            if not d.run:
                fade *= min(1.0, (d.life - d.age) / 6.0)
            lvl = max(0, min(LEVELS - 1, int(fade * LEVELS) - 1))
            if fade <= 0.02:
                continue
            r = max(1, int(round(d.r * (0.7 + 0.3 * min(1.0, (d.life - d.age) / 6.0)) if not d.run else d.r)))
            img = self._sprite(r, lvl)
            surf.blit(img, (int(d.x) - r - 1, int(d.y) - r - 1))
        self.fps = 15 if any(d.run for d in self.drops) else 6     # standing drops only dry slowly
