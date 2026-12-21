"""Widget "Spectrum": simple bars with peak markers."""
from __future__ import annotations

import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext
from ..surfaces import solid


class SpectrumView(View):
    id = "spectrum"
    transparent = True
    name = "Spectrum"
    full_redraw = True
    order = 10
    min_size = (3, 2)
    default_size = (10, 6)
    settings_schema = [
        Setting("peaks", "Peak markers", "bool", True),
        Setting("gap", "Bar spacing", "range", 28, min=5, max=70, step=1, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.n = ctx.bands
        self.margin_x = min(48, max(8, self.w // 40))
        self.margin_y = min(36, max(6, self.h // 14))
        self.max_h = self.h - 2 * self.margin_y
        self.base_y = self.h - self.margin_y
        self.palette = ctx.palette
        self.settings_changed()

    def settings_changed(self):
        slot = (self.w - 2 * self.margin_x) / self.n
        self.gap = max(2, round(slot * self.setting("gap") / 100))
        self.bar_w = max(1, round(slot - self.gap))
        self.x = [round(self.margin_x + i * slot + self.gap / 2) for i in range(self.n)]
        self.set_palette(self.palette)

    def set_palette(self, palette: Palette):
        self.palette = palette
        # A gradient at bar height is precomputed; every bar is a section of it.
        self._column = solid((self.bar_w, self.max_h))
        top, bottom = palette.top, palette.bottom
        for y in range(self.max_h):
            t = y / max(1, self.max_h - 1)
            c = [round(top[k] + (bottom[k] - top[k]) * t) for k in range(3)]
            pygame.draw.line(self._column, c, (0, y), (self.bar_w - 1, y))

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        peaks = self.setting("peaks")
        for i in range(self.n):
            hgt = int(frame.bands[i] * self.max_h)
            if hgt > 0:
                area = pygame.Rect(0, self.max_h - hgt, self.bar_w, hgt)
                surf.blit(self._column, (self.x[i], self.base_y - hgt), area)
            if peaks and frame.peaks[i] > 0.01:
                py = self.base_y - int(frame.peaks[i] * self.max_h) - 6
                surf.fill(self.palette.peak, (self.x[i], py, self.bar_w, 3))
