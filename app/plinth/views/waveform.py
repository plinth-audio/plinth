"""Widget "Waveform": oscilloscope with zero-crossing trigger and a slight afterglow."""
from __future__ import annotations

from collections import deque

import numpy as np
import pygame

from ..analysis import AutoGain, Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext

POINTS = 480        # points of the line (every 4 px)
SEARCH = 1600       # how far to search for a zero crossing


class WaveformView(View):
    id = "waveform"
    transparent = True
    full_redraw = True
    name = "Waveform"
    order = 20
    min_size = (3, 2)
    default_size = (10, 6)
    default_palette = "ozean"
    settings_schema = [
        Setting("window_ms", "Time window", "range", 20, min=10, max=50, step=1, unit="ms",
                help="More = more waves in the picture."),
        Setting("trail", "Afterglow", "range", 41, min=0, max=90, step=1, unit="%"),
        Setting("width", "Line width", "range", 3, min=1, max=8, step=1, unit="px"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.margin_x = min(48, max(8, self.w // 40))
        self.amp_px = self.h / 2 - min(40, max(6, self.h // 12))
        self.xs = np.linspace(self.margin_x, self.w - self.margin_x, POINTS)
        self._gain = AutoGain(-40.0, -50.0)   # auto gain on the peak, floor ≈ −50 dBFS
        self.set_palette(ctx.palette)
        self.settings_changed()

    def settings_changed(self):
        per_point = max(1, round(self.setting("window_ms") * self.ctx.samplerate / 1000 / POINTS))
        self.window = per_point * POINTS
        # Afterglow: remember the last lines and redraw them paler. It used to darken the whole surface
        # every frame – the most expensive spot of the app on the Pi Zero 2.
        keep = self.setting("trail") / 100
        n = 0
        while n < 8 and keep ** (n + 1) >= 0.04:
            n += 1
        self._fades = [keep ** (k + 1) for k in range(n)]
        self._old = deque(maxlen=n)
        self._fade_cols = {}

    def set_palette(self, palette: Palette):
        self.palette = palette
        self.glow = tuple(c // 3 for c in palette.bottom)
        self._fade_cols = {}

    def _trigger(self, x: np.ndarray) -> int:
        """Start of the section: last rising zero crossing (low-pass filtered)."""
        end = len(x) - self.window
        start = max(0, end - SEARCH)
        lp = np.convolve(x[start:end + 32], np.ones(32) / 32, mode="same")[: end - start]
        rising = np.flatnonzero((lp[:-1] < 0) & (lp[1:] >= 0))
        return start + int(rising[-1]) if len(rising) else end

    def _col(self, col, f: float, alpha: bool):
        key = (col, round(f, 3), alpha)
        c = self._fade_cols.get(key)
        if c is None:
            if alpha:
                c = (*col, round(255 * f))
            else:
                bg = self.palette.background
                c = tuple(round(b + (a - b) * f) for a, b in zip(col, bg))
            self._fade_cols[key] = c
        return c

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        alpha = bool(surf.get_flags() & pygame.SRCALPHA)
        x = frame.samples
        i = self._trigger(x)
        seg = x[i:i + self.window].reshape(POINTS, -1).mean(axis=1)

        amp = float(np.abs(seg).max())
        ref = 10 ** (self._gain.update(-50.0 if frame.silent else 20 * np.log10(amp + 1e-9), dt) / 20)
        if frame.silent:
            seg = seg * 0
        ys = self.h / 2 - np.clip(seg / ref, -1.1, 1.1) * self.amp_px * 0.9

        pts = np.column_stack((self.xs, ys)).tolist()
        width = self.setting("width")
        for k in range(len(self._old) - 1, -1, -1):          # oldest first, the older the paler
            f = self._fades[k]
            old = self._old[k]
            pygame.draw.lines(surf, self._col(self.glow, f, alpha), False, old, width + 8)
            pygame.draw.lines(surf, self._col(self.palette.top, f, alpha), False, old, width)
        pygame.draw.lines(surf, self.glow, False, pts, width + 8)
        pygame.draw.lines(surf, self.palette.top, False, pts, width)
        if self._old.maxlen:
            self._old.appendleft(pts)
