"""Widget "Spectrogram": waterfall – the frequencies run through over time as colour.

A small grid is stored (columns = time, rows = spectrum bands, 2 pixels per column). Per frame
the finished image is only shifted and the few new columns are coloured through a colour table and scaled up. Quiet parts are transparent, so the spectrogram sits well on other layers.
"""
from __future__ import annotations

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext


class SpectrogramWidget(View):
    id = "spectrogram"
    name = "Spectrogram"
    order = 45
    category = "klang"
    transparent = True
    auto_add = False
    default_palette = "cover"
    min_size = (2, 1)
    default_size = (12, 6)
    fps = 15
    settings_schema = [
        Setting("span", "Time span", "choice", "20",
                options=[("10", "10 s"), ("20", "20 s"), ("60", "1 min")]),
        Setting("direction", "Direction", "choice", "left",
                options=[("left", "To the left"), ("down", "Downwards")],
                help="To the left: new on the right, low notes at the bottom. Downwards: new at the top, low notes on the left."),
        Setting("smooth", "Smooth", "bool", True, help="Off: visible blocks."),
        Setting("contrast", "Contrast", "range", 50, min=0, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.n = ctx.bands
        self._acc = np.zeros(self.n, np.float32)
        self._acc_t = 0.0
        self._dirty = True
        self._img: pygame.Surface | None = None
        self.settings_changed()

    def settings_changed(self):
        self.down = self.setting("direction") == "down"
        length = self.h if self.down else self.w                  # pixels along the time axis
        self.px = 2 if length >= 480 else 1                       # pixels per column
        self.cols = length // self.px
        self.step = float(self.setting("span")) / self.cols       # s per column
        self.buf = np.zeros((self.cols, self.n), np.float32)
        self._new = 0                                             # new columns since the last frame
        self._dirty = True
        self.set_palette(self.palette)

    def set_palette(self, palette: Palette):
        self.palette = palette
        # colour table 0 … 1 → RGBA: transparent → bottom colour → top colour → peak colour
        t = np.linspace(0, 1, 256)[:, None]
        stops = np.array([0.0, 0.35, 0.75, 1.0])
        cols = np.array([palette.bottom, palette.bottom, palette.top, palette.peak], np.float32)
        rgb = np.stack([np.interp(t[:, 0], stops, cols[:, k]) for k in range(3)], axis=1)
        alpha = np.clip(t[:, 0] / 0.35, 0, 1) * 255
        self.lut = np.concatenate([rgb, alpha[:, None]], axis=1).astype(np.uint8)
        self._dirty = True

    def activate(self):
        self._dirty = True

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        np.maximum(self._acc, frame.bands, out=self._acc)
        self._acc_t += dt
        k = int(self._acc_t / self.step)                         # new columns
        if k:
            self._acc_t -= k * self.step
            k = min(k, self.cols)
            self.buf[:-k] = self.buf[k:].copy()
            self.buf[-k:] = self._acc         # short time span: one frame fills several columns, none stays empty
            self._acc[:] = 0
            self._new += k
        if self._dirty or self._img is None or self._new >= self.cols:
            self._dirty, self._new = False, 0
            self._img = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
            self._paint(self.cols)
        elif self._new:
            k, self._new = self._new, 0
            d = k * self.px
            if self.down:
                self._img.scroll(0, d)
            else:
                self._img.scroll(-d, 0)
            self._paint(k)
        self.clear(surf)
        surf.blit(self._img, (0, 0))

    def _paint(self, k: int):
        """Colour the newest k columns, scale them and put them at the edge (everything else was shifted)."""
        c = self.setting("contrast") / 100
        v = np.clip(self.buf[-k:], 0, 1) ** (0.6 + 1.4 * c)
        idx = (v * 255).astype(np.uint8)                          # (k, bands)
        if self.down:
            img = idx[::-1, :]                    # rows = time (new at the top), columns = bands (low on the left)
            size, pos = (self.w, k * self.px), (0, 0)
        else:
            img = idx.T[::-1, :]                  # rows = bands (low at the bottom), columns = time (new on the right)
            size, pos = (k * self.px, self.h), (self.w - k * self.px, 0)
        rgba = np.ascontiguousarray(self.lut[img])
        small = pygame.image.frombytes(rgba.tobytes(), (img.shape[1], img.shape[0]), "RGBA")
        if self.setting("smooth"):
            strip = pygame.transform.smoothscale(small, size)
        else:
            strip = pygame.transform.scale(small, size)
        self._img.fill((0, 0, 0, 0), (*pos, *size))
        self._img.blit(strip, pos, special_flags=pygame.BLEND_RGBA_ADD)
