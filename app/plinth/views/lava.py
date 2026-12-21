"""Widget "Lava lamp": soft blobs slowly rise, merge and sink again.

Classic "metaballs": every blob contributes a field; where the sum is above a threshold, there is wax.
Frugal for the Pi: the field is computed on a small grid (width / 8), then enlarged smoothly
(smoothscale to half the size, scale2x directly into the output image) and runs at 10 frames per second.
Colours from a table (row × field strength). Pi Zero 2: ≈ 14 ms per frame.
"""
from __future__ import annotations

import math

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from ..surfaces import solid
from .base import View, ViewContext

SPEEDS = {"slow": 0.5, "mid": 1.0, "fast": 1.8}
LUT_N = 96


class LavaLampView(View):
    id = "lava"
    name = "Lava lamp"
    order = 93
    category = "sonstiges"
    transparent = False
    calm = True                                   # fits the idle state
    full_redraw = True
    min_size = (2, 2)
    default_size = (24, 6)
    default_palette = "bernstein"
    fps = 10
    settings_schema = [
        Setting("blobs", "Number of blobs", "range", 7, min=3, max=12, step=1),
        Setting("speed", "Speed", "choice", "mid", options=[("slow", "Calm"), ("mid", "Medium"), ("fast", "Lively")]),
        Setting("react", "Moves with the music", "bool", True,
                help="With music the blobs rise a bit faster."),
        Setting("brightness", "Brightness", "range", 85, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        # grid: 1/8 of the area; enlarged via 1/2 (smoothscale) and then ×2 (scale2x)
        self.qw, self.qh = max(4, self.w // 2), max(4, self.h // 2)
        self.gw, self.gh = max(4, self.qw // 4), max(4, self.qh // 4)
        self._small = solid((self.gw, self.gh))
        self._mid = solid((self.qw, self.qh))
        self._big = solid((self.qw * 2, self.qh * 2))
        ys, xs = np.mgrid[0:self.gh, 0:self.gw].astype(np.float32)
        self.aspect = self.w / max(1, self.h)
        self.x = (xs + 0.5) / self.gw * self.aspect       # height = 1
        self.y = (ys + 0.5) / self.gh
        self.x1 = self.x[0]                                # columns (1D)
        self.y1 = self.y[:, 0]                             # rows (1D)
        self.pool = (0.55 * np.exp((self.y1 - 1.0) / 0.07)).astype(np.float32)[:, None]
        self._rows = np.arange(self.gh)[:, None]
        rng = np.random.default_rng(11)
        self.seed = rng.uniform(0, 1, size=(12, 5)).astype(np.float32)
        self.t = rng.uniform(0, 100)
        self.level = 0.0
        self.set_palette(ctx.palette)

    def set_palette(self, palette: Palette):
        self.palette = palette
        bg = np.array(palette.background, np.float32) / 255
        bottom = np.array(palette.bottom, np.float32) / 255
        top = np.array(palette.top, np.float32) / 255
        peak = np.array(palette.peak, np.float32) / 255
        yy = self.y[:, :1]                                         # 0 at the top … 1 at the bottom
        # liquid: dark, warmer at the bottom (at the "lamp")
        self.liquid = bg + (bottom * 0.4 - bg * 0.3) * (0.15 + 0.85 * yy ** 1.6)[..., None]
        # wax: hot at the bottom (peak), cooler at the top (main colour)
        self.wax_hot = np.broadcast_to(top + (peak - top) * yy[..., None], (self.gh, self.gw, 3)).copy()
        self._lut = None                                                 # rebuild the colour table

    def _build_lut(self):
        """Colour per row and field strength (LUT_N levels from 0 to 4) – saves the colour computation per frame."""
        f = np.linspace(0, 4, LUT_N, dtype=np.float32)
        edge = np.clip((f - 0.85) / 0.3, 0, 1)
        edge = edge * edge * (3 - 2 * edge)
        glow = np.clip((f - 1.0) / 3.0, 0, 1)
        bright = self.setting("brightness") / 100
        liquid = self.liquid[:, 0, :][:, None, :]                       # (gh, 1, 3)
        wax = self.wax_hot[:, 0, :][:, None, :] * (0.72 + 0.28 * glow)[None, :, None] * bright
        lut = liquid + (wax - liquid) * edge[None, :, None]
        self._lut = (np.clip(lut, 0, 1) * 255).astype(np.uint8)          # (gh, LUT_N, 3)
        self._lut_b = self.setting("brightness")

    def settings_changed(self):
        self._lut = None

    def _field(self) -> np.ndarray:
        n = int(self.setting("blobs"))
        t = self.t
        f = np.zeros((self.gh, self.gw), np.float32)
        for i in range(n):
            a, b, c, d, e = self.seed[i]
            period = 26 + 30 * a                                    # s for once up and down
            yc = 0.55 - 0.62 * math.sin(2 * math.pi * (t / period + b))   # beyond the edge = "gone"
            xc = (0.06 + 0.88 * ((i + 0.5) / n + 0.08 * math.sin(t / (17 + 9 * c) + 6 * d))) * self.aspect
            r = 0.13 + 0.1 * e + 0.03 * math.sin(t / 5 + 3 * c)    # blobs breathe slightly
            # stretched in height: wax gets elongated while rising
            stretch = 1.0 + 0.5 * abs(math.cos(2 * math.pi * (t / period + b)))
            dx = self.x1 - xc
            dy = (self.y1 - yc) / stretch
            f += (r * r) / ((dx * dx)[None, :] + (dy * dy + 1e-3)[:, None])
        f += self.pool                                              # wax supply at the bottom
        return f

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        dt = min(dt, 0.25)
        music = 0.0 if frame is None or frame.silent else 1.0
        self.level += (music - self.level) * min(1.0, dt / 2.0)
        boost = 1.0 + (0.8 * self.level if self.setting("react") else 0.0)
        self.t += dt * SPEEDS.get(self.setting("speed"), 1.0) * boost
        if self._lut is None or self._lut_b != self.setting("brightness"):
            self._build_lut()
        f = self._field()
        idx = np.minimum((f * ((LUT_N - 1) / 4)).astype(np.int32), LUT_N - 1)
        img = self._lut[self._rows, idx]                                     # (gh, gw, 3) uint8
        pygame.surfarray.blit_array(self._small, img.transpose(1, 0, 2))
        pygame.transform.smoothscale(self._small, (self.qw, self.qh), self._mid)
        if surf.get_size() == self._big.get_size() and surf.get_bitsize() == 32 \
                and not surf.get_flags() & pygame.SRCALPHA and surf.get_masks() == self._big.get_masks():
            pygame.transform.scale2x(self._mid, surf)                        # straight in (saves a copy)
            return
        pygame.transform.scale2x(self._mid, self._big)
        surf.blit(self._big, (0, 0))
        if self._big.get_width() < self.w or self._big.get_height() < self.h:    # odd sizes: fill the edge
            surf.fill(self._big.get_at((self._big.get_width() - 1, self._big.get_height() - 1)),
                      (self._big.get_width(), 0, self.w, self.h))
            surf.fill(self._big.get_at((0, self._big.get_height() - 1)), (0, self._big.get_height(), self.w, self.h))
