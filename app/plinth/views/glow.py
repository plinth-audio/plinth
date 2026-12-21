"""Widget "Glow line": the spectrum as a soft, glowing curve across the whole width. Behind it pale
echoes of the last moments, above it sparks rise from strong peaks and burn out.

Frugal for the Pi Zero 2 (there clearing the whole surface alone costs ≈ 3 ms, every anti-aliased line
≈ 1.4 ms, transparency many times that): an opaque surface, a precomputed gradient instead of clearing, on top
a polygon in the background colour above the curve; the glow from a few dark, non-anti-aliased lines,
only the core and its direct neighbours anti-aliased. Target ≈ 15 ms per frame on the Pi.
"""
from __future__ import annotations

import random
from collections import deque

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext

POINTS = 160          # points of the curve


def _mix(a, b, t: float):
    return tuple(round(a[k] + (b[k] - a[k]) * t) for k in range(3))


class GlowLineView(View):
    id = "glow"
    transparent = False      # opaque: much cheaper on the Pi (gradient as background, see above)
    full_redraw = True
    name = "Glow line"
    order = 25
    category = "klang"
    min_size = (4, 2)
    default_size = (24, 6)
    default_palette = "bernstein"
    settings_schema = [
        Setting("echoes", "Echoes", "range", 5, min=0, max=8, step=1,
                help="Pale curves of the last moments behind the line."),
        Setting("sparks", "Sparks", "range", 60, min=0, max=100, step=5, unit="%",
                help="How many points of light rise from peaks."),
        Setting("smooth", "Softness", "range", 50, min=0, max=100, step=5, unit="%"),
        Setting("fill", "Area below the line", "bool", True),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.n = ctx.bands
        self.margin_x = min(48, max(8, self.w // 40))
        self.base_y = self.h - min(24, max(4, self.h // 18))
        self.max_h = (self.base_y - min(30, max(6, self.h // 12))) * 0.92
        self.xs = np.linspace(self.margin_x, self.w - self.margin_x, POINTS)
        self._src = np.linspace(0, self.n - 1, POINTS)
        self._curve = np.zeros(POINTS)
        self._echoes: deque[np.ndarray] = deque(maxlen=8)
        self._echo_t = 0.0
        self._sparks: list[list[float]] = []     # x, y, vx, vy, life (1 → 0)
        self._prev = np.zeros(POINTS)
        self._rng = random.Random(7)
        self.set_palette(ctx.palette)
        self.settings_changed()

    def settings_changed(self):
        s = self.setting("smooth") / 100
        k = 1 + int(s * 10) * 2                      # odd kernel width 1 … 21
        g = np.exp(-np.linspace(-2, 2, k) ** 2) if k > 1 else np.ones(1)
        self._kernel = g / g.sum()

    def set_palette(self, palette: Palette):
        self.palette = palette
        top, bottom, peak = palette.top, palette.bottom, palette.peak
        self.c_core = _mix(top, (255, 255, 255), 0.35)
        self.c_mid = top
        # glow: non-anti-aliased lines getting darker next to the curve; anti-aliased close to it (in draw)
        glow = _mix(bottom, top, 0.55)
        self.glow_far = [(d, _mix(palette.background, glow, 0.5 * (1 - d / 9) ** 1.5)) for d in (8, 6, 4, 3)]
        self.c_near = _mix(palette.background, glow, 0.75)
        self.c_echo = [_mix(bottom, palette.background, 0.25 + 0.09 * i) for i in range(8)]
        # area below the line: a fixed vertical gradient across the whole area (bright at the top, dark at the bottom) –
        # high, loud parts glow brighter than quiet ones that way. Above the curve a polygon covers it.
        fillc = _mix(bottom, top, 0.35)
        y_top = self.base_y - self.max_h
        g = pygame.Surface((self.w, self.h))
        g.fill(palette.background)
        for y in range(int(y_top), int(self.base_y) + 1):
            t = (y - y_top) / max(1.0, self.max_h)          # 0 at the top … 1 at the bottom
            g.fill(_mix(palette.background, fillc, 0.55 * (1 - t) ** 1.5 + 0.06), (0, y, self.w, 1))
        self._grad_fill = g
        self.c_base = _mix(bottom, (0, 0, 0), 0.6)
        self.c_spark = peak

    def _shape(self, bands: np.ndarray) -> np.ndarray:
        v = np.interp(self._src, np.arange(self.n), bands)
        if len(self._kernel) > 1:
            pad = len(self._kernel) // 2
            v = np.convolve(np.pad(v, pad, mode="edge"), self._kernel, mode="valid")
        # let the edges fade out softly
        edge = max(4, POINTS // 10)
        ramp = np.ones(POINTS)
        fade = np.sin(np.linspace(0, np.pi / 2, edge)) ** 2
        ramp[:edge] = fade
        ramp[-edge:] = fade[::-1]
        return v * ramp

    def _pts(self, curve: np.ndarray) -> list:
        ys = self.base_y - curve * self.max_h
        return np.column_stack((self.xs, ys)).tolist()

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        target = np.zeros(POINTS) if frame.silent else self._shape(frame.bands)
        # the curve follows smoothly: faster up than down
        k_up, k_down = min(1.0, dt * 18), min(1.0, dt * 6)
        self._curve += (target - self._curve) * np.where(target > self._curve, k_up, k_down)
        curve = self._curve

        # echoes: remember a copy every ~0.12 s
        self._echo_t += dt
        if self._echo_t >= 0.12:
            self._echo_t = 0.0
            self._echoes.appendleft(curve.copy())

        pts = self._pts(curve)
        bg = self.palette.background
        if self.setting("fill"):
            surf.blit(self._grad_fill, (0, 0))
            pygame.draw.polygon(surf, bg, [(0, 0), (0, pts[0][1]), (self.xs[0], pts[0][1])] + pts
                                + [(self.w, pts[-1][1]), (self.w, 0)])
            # edges left/right next to the curve
            surf.fill(bg, (0, 0, int(self.xs[0]), self.h))
            surf.fill(bg, (int(self.xs[-1]) + 1, 0, self.w, self.h))
        else:
            surf.fill(bg)
        pygame.draw.line(surf, self.c_base, (self.xs[0], self.base_y), (self.xs[-1], self.base_y), 1)

        n_echo = min(self.setting("echoes"), len(self._echoes))
        for i in range(n_echo - 1, -1, -1):
            pygame.draw.lines(surf, self.c_echo[i], False, self._pts(self._echoes[i] * (1 - 0.04 * (i + 1))))

        # glow: dark non-anti-aliased lines outside, anti-aliased inside, then the bright core line
        arr = np.asarray(pts)
        for d, col in self.glow_far:
            pygame.draw.lines(surf, col, False, (arr - (0, d)).tolist())
            pygame.draw.lines(surf, col, False, (arr + (0, d)).tolist())
        pygame.draw.lines(surf, self.c_near, False, pts, 5)
        pygame.draw.lines(surf, self.c_mid, False, pts, 3)
        pygame.draw.aalines(surf, self.c_core, False, pts)      # only the core line anti-aliased (≈ 2 ms on the Pi)

        self._update_sparks(curve, dt)
        for x, y, _, _, life in self._sparks:
            col = _mix(bg, self.c_spark, life)
            r = 1 if life < 0.5 else 2
            pygame.draw.circle(surf, col, (int(x), int(y)), r)
        self._prev = curve.copy()

    def _update_sparks(self, curve: np.ndarray, dt: float):
        amount = self.setting("sparks") / 100
        if amount > 0:
            rise = curve - self._prev
            cand = np.flatnonzero((rise > 0.02) & (curve > 0.35))
            for i in cand[:: max(1, len(cand) // 6 or 1)]:
                if self._rng.random() < amount * 0.6 and len(self._sparks) < 80:
                    y = self.base_y - curve[i] * self.max_h - 4
                    self._sparks.append([self.xs[i] + self._rng.uniform(-6, 6), y,
                                         self._rng.uniform(-8, 8), -self._rng.uniform(25, 70) * (self.h / 480),
                                         1.0])
        alive = []
        for s in self._sparks:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            s[3] *= 1 - 0.6 * dt
            s[4] -= dt / 1.6
            if s[4] > 0 and s[1] > 0:
                alive.append(s)
        self._sparks = alive
