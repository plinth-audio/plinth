"""Widget "Ambient light": soft, glowing areas of colour that slowly undulate and react to the music.

Zwei Stile:
- **Clouds:** a few soft lights wander around slowly. The bass makes them swell and light up,
  mids and highs colour and move the others.
- **Aurora:** glowing bands move across the area in waves, fraying towards the top.

In silence it gets darker and calmer, but stays in motion (so it also works as an idle view).

Frugal for the Zero 2: computed with numpy on a small grid (at most 80 × 20 points), which is then
scaled up smoothly onto the area. Frame rate at most 20 (`fps`) – something this slow doesn't need more.
"""
from __future__ import annotations

import math

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext
from ..surfaces import solid

SPEEDS = {"slow": 0.5, "mid": 1.0, "fast": 1.8}


def _smooth(cur: float, target: float, dt: float, up: float, down: float) -> float:
    """Fast up, slow down (time constants in s)."""
    tau = up if target > cur else down
    return cur + (target - cur) * (1 - math.exp(-dt / max(1e-3, tau)))


class AmbientWidget(View):
    id = "ambient"
    transparent = True                 # fills the whole area itself
    name = "Ambient light"
    order = 35
    category = "klang"
    calm = True                                   # fits the idle state
    min_size = (2, 1)
    default_size = (24, 6)
    default_palette = "cover"
    auto_add = False
    fps = 20
    settings_schema = [
        Setting("style", "Style", "choice", "clouds", options=[("clouds", "Clouds"), ("aurora", "Aurora")]),
        Setting("reaction", "Reaction to music", "range", 60, min=0, max=100, step=5, unit="%",
                help="0 = only slow undulating, 100 = pulses clearly with the bass."),
        Setting("speed", "Speed", "choice", "mid", options=[("slow", "Calm"), ("mid", "Medium"), ("fast", "Lively")]),
        Setting("lights", "Number of lights", "range", 5, min=3, max=8, step=1,
                help="Only with \"Clouds\"."),
        Setting("brightness", "Brightness", "range", 80, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.gw = int(max(8, min(80, self.w // 24)))
        self.gh = int(max(4, min(20, self.h // 24)))
        self._small = solid((self.gw, self.gh))
        self._big = solid((self.w, self.h))      # same format as _small (smoothscale requires it)
        # coordinates of the grid in "display units" (height = 1, width according to the aspect ratio)
        self.aspect = self.w / max(1, self.h)
        ys, xs = np.mgrid[0:self.gh, 0:self.gw].astype(np.float32)
        self.x = (xs + 0.5) / self.gw * self.aspect
        self.y = (ys + 0.5) / self.gh
        self.t = 0.0
        self.energy = np.zeros(3, np.float32)     # bass, mid, high (smoothed)
        self.slow = np.zeros(3, np.float32)       # slow average → detect beats
        self.kick = 0.0
        self.level = 0.0                          # overall brightness (silence → darker)
        rng = np.random.default_rng(7)
        self.seeds = rng.uniform(0, 2 * math.pi, size=(8, 4)).astype(np.float32)
        self._colors()

    # ---------- colours ----------
    def _colors(self):
        p = self.palette
        top, bottom, peak = (np.array(c, np.float32) / 255.0 for c in (p.top, p.bottom, p.peak))
        mix = lambda a, b, t: a * (1 - t) + b * t   # noqa: E731
        self.cols = np.stack([bottom, top, mix(top, peak, 0.5), mix(bottom, top, 0.5), peak,
                              mix(bottom, peak, 0.35), mix(top, bottom, 0.25), mix(peak, bottom, 0.6)])
        self.bg = np.array(p.background, np.float32) / 255.0

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._colors()

    # ---------- sound ----------
    def _listen(self, frame: Frame, dt: float):
        b = frame.bands
        n = len(b)
        if n:
            raw = np.array([b[: n // 8].mean(), b[n // 8: n // 2].mean(), b[n // 2:].mean()], np.float32)
        else:
            raw = np.zeros(3, np.float32)
        if frame.silent:
            raw[:] = 0
        for i in range(3):
            self.energy[i] = _smooth(self.energy[i], raw[i], dt, 0.05, 0.35)
            self.slow[i] = _smooth(self.slow[i], raw[i], dt, 1.5, 1.5)
        hit = max(0.0, float(self.energy[0] - self.slow[0]) * 3.0)
        self.kick = max(hit, self.kick * math.exp(-dt / 0.25))
        self.level = _smooth(self.level, 0.0 if frame.silent else 1.0, dt, 0.8, 4.0)

    # ---------- images ----------
    def _clouds(self, react: float) -> np.ndarray:
        n = int(self.setting("lights"))
        t = self.t
        img = np.zeros((self.gh, self.gw, 3), np.float32)
        for i in range(n):
            s = self.seeds[i]
            band = 0 if i < 2 else 1 if i < n - 1 else 2
            e = float(self.energy[band])
            cx = (0.5 + 0.42 * math.sin(t * (0.11 + 0.03 * i) + s[0]) * math.cos(t * 0.05 + s[1])) * self.aspect
            cy = 0.5 + 0.38 * math.sin(t * (0.17 + 0.02 * i) + s[2])
            r = 0.28 + 0.08 * math.sin(t * 0.23 + s[3]) + react * (0.15 * e + (0.12 * self.kick if band == 0 else 0))
            r = r * max(1.0, self.aspect / 3)            # wide areas: larger lights
            w = (0.22 + react * (0.5 * e + (0.4 * self.kick if band == 0 else 0.0)))
            d2 = ((self.x - cx) ** 2 + (self.y - cy) ** 2) / (r * r)
            img += np.exp(-d2)[..., None] * (self.cols[i % len(self.cols)] * w)
        return img

    def _aurora(self, react: float) -> np.ndarray:
        t = self.t
        img = np.zeros((self.gh, self.gw, 3), np.float32)
        x = self.x / self.aspect                         # 0 … 1 across the width
        for i in range(3):
            s = self.seeds[i]
            e = float(self.energy[i])
            yc = (0.74 - 0.13 * i + 0.1 * np.sin(x * (5 + 2 * i) + t * (0.35 + 0.1 * i) + s[0])
                  + 0.05 * np.sin(x * 13 + t * 0.8 + s[1]))
            thick = 0.045 + 0.015 * i + react * 0.03 * e
            dy = self.y - yc
            # long fringes towards the top (small y), a sharp edge towards the bottom
            fall = np.where(dy < 0, np.exp(-(dy / (thick * 4.0)) ** 2) * 0.8, np.exp(-(dy / thick) ** 2))
            curtain = 0.2 + 0.8 * np.sin(x * (21 + 7 * i) - t * (0.6 + 0.2 * i) + s[2]) ** 2
            w = 0.3 + react * (0.5 * e + (0.35 * self.kick if i == 0 else 0.0))
            img += (fall * curtain)[..., None] * (self.cols[(i * 2 + 1) % len(self.cols)] * w)
        return img

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        dt = min(dt, 0.2)
        self._listen(frame, dt)
        react = self.setting("reaction") / 100.0
        base = SPEEDS.get(self.setting("speed"), 1.0)
        # a bit brisker with music, leisurely in silence
        self.t += dt * base * (0.45 + 0.55 * self.level + 0.5 * react * float(self.energy.mean()))
        img = self._aurora(react) if self.setting("style") == "aurora" else self._clouds(react)
        bright = self.setting("brightness") / 100.0 * (0.55 + 0.45 * self.level)
        # saturate softly, keeping the hue (otherwise everything overlaid turns white)
        peak = np.maximum(img.max(axis=2, keepdims=True), 1e-4)
        img = img / peak * (1.0 - np.exp(-peak * 1.3 * bright))
        img = self.bg + img * (1.0 - self.bg)
        pygame.surfarray.blit_array(self._small, (np.clip(img, 0, 1) * 255).astype(np.uint8).transpose(1, 0, 2))
        pygame.transform.smoothscale(self._small, (self.w, self.h), self._big)
        surf.blit(self._big, (0, 0))
