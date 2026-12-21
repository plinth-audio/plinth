"""Widget "Fireplace": flames above a bed of embers, sparks rise; with music it flares up.

The flames are the well-known "fire algorithm": on a small grid (width/8 × height/8) the heat moves up
one row per step, cools down randomly and shifts slightly sideways. Colour from
a table (heat → ember colour), then enlarged smoothly like the lava lamp (smoothscale to half the
size, scale2x directly into the output image). Sparks are small dots.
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

LUT_N = 128
STEPS = 3                               # fire steps per frame (flames rise one row per step)


def _fire_lut(style: str, bright: float) -> np.ndarray:
    """Heat 0 … 1 → RGB (uint8)."""
    h = np.linspace(0, 1, LUT_N, dtype=np.float32)
    if style == "blue":           # gas flame
        stops = [(0.0, (0, 0, 0)), (0.18, (8, 10, 40)), (0.4, (20, 60, 200)), (0.65, (90, 170, 255)),
                 (0.85, (200, 235, 255)), (1.0, (255, 255, 255))]
    else:
        stops = [(0.0, (0, 0, 0)), (0.16, (40, 4, 0)), (0.34, (150, 24, 0)), (0.52, (230, 80, 6)),
                 (0.7, (255, 150, 30)), (0.86, (255, 215, 110)), (1.0, (255, 248, 220))]
    xs = [s[0] for s in stops]
    out = np.stack([np.interp(h, xs, [s[1][c] for s in stops]) for c in range(3)], axis=1)
    return np.clip(out * bright, 0, 255).astype(np.uint8)


class FireView(View):
    id = "fire"
    name = "Fireplace"
    order = 97
    category = "sonstiges"
    transparent = False
    calm = True                                   # fits the idle state
    full_redraw = True
    min_size = (2, 2)
    default_size = (24, 6)
    default_palette = "weiss"
    uses_palette = False
    fps = 10
    settings_schema = [
        Setting("flame", "Flames", "choice", "wood", options=[("wood", "Wood fire"), ("blue", "Gas flame")]),
        Setting("height", "Flame height", "range", 70, min=30, max=100, step=5, unit="%"),
        Setting("react", "Flares up with music", "bool", True),
        Setting("sparks", "Sparks", "bool", True),
        Setting("brightness", "Brightness", "range", 90, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.qw, self.qh = max(4, self.w // 2), max(4, self.h // 2)
        self.gw, self.gh = max(4, self.qw // 4), max(4, self.qh // 4)
        self._small = solid((self.gw, self.gh))
        self._mid = solid((self.qw, self.qh))
        self._big = solid((self.qw * 2, self.qh * 2))
        self.heat = np.zeros((self.gh + 2, self.gw), np.float32)     # last 2 rows = bed of embers (source)
        # cooling map: soft noise that moves up with the flames → tongues of flame
        cm = np.random.default_rng(3).random((self.gh * 4, self.gw)).astype(np.float32)
        for _ in range(6):
            cm = (cm + np.roll(cm, 1, 0) + np.roll(cm, -1, 0) + np.roll(cm, 1, 1) + np.roll(cm, -1, 1)) / 5
        cm = (cm - cm.min()) / (cm.max() - cm.min() + 1e-6)
        self.cool_map = cm
        self._off = 0
        self.rng = np.random.default_rng()
        self._cols = np.arange(self.gw)
        self.t = 0.0
        self._slow = 0.0
        self.boost = 0.0
        self.sparks = np.zeros((0, 5), np.float32)                # x, y, vx, vy, life
        self._lut = None
        self._spark_img = None

    def settings_changed(self):
        self._lut = None

    def set_palette(self, palette: Palette):
        self.palette = palette

    # ---------- preparation ----------
    def _prepare(self):
        b = self.setting("brightness") / 100
        lut = _fire_lut(self.setting("flame"), b)
        self._lut = np.array([self._small.map_rgb(tuple(int(v) for v in c)) for c in lut], np.uint32)
        self._lut_key = (self.setting("flame"), self.setting("brightness"))
        # source: bed of embers in the middle (~60 % of the width), soft edges
        x = (np.arange(self.gw) + 0.5) / self.gw
        self.window = np.clip(1 - ((x - 0.5) / 0.3) ** 4, 0, 1).astype(np.float32)
        img = pygame.Surface((7, 7))                       # gets added up: black = nothing
        for r, f in ((3.5, 0.2), (2.2, 0.55), (1.2, 1.0)):
            pygame.draw.circle(img, (round(255 * f * b), round(190 * f * b), round(110 * f * b)), (3.5, 3.5), r)
        self._spark_img = img

    # ---------- Feuer ----------
    def _step(self, cool: float, src: np.ndarray):
        heat, rng = self.heat, self.rng
        heat[-2:] = src
        b1, b2 = heat[1:-1], heat[2:]
        avg = b1 * 0.3 + b2 * 0.3
        avg[:, 1:] += b1[:, :-1] * 0.2
        avg[:, :-1] += b1[:, 1:] * 0.2
        avg[:, 0] += b1[:, 0] * 0.2
        avg[:, -1] += b1[:, -1] * 0.2
        r = rng.integers(0, 3, size=self.gh)                            # rows flicker sideways
        right, left = r == 1, r == 2
        avg[right, 1:] = avg[right, :-1]
        avg[left, :-1] = avg[left, 1:]
        self._off = (self._off + 1) % self.cool_map.shape[0]
        rows = (np.arange(self.gh) + self._off) % self.cool_map.shape[0]
        decay = cool * (0.3 + 1.6 * self.cool_map[rows])
        heat[:-2] = np.maximum(0, avg - decay)

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        dt = min(dt, 0.2)
        if self._lut is None or self._lut_key != (self.setting("flame"), self.setting("brightness")):
            self._prepare()
        self.t += dt
        kick = 0.0
        if frame is not None and len(frame.bands) and not frame.silent and self.setting("react"):
            bass = float(np.mean(frame.bands[: max(1, len(frame.bands) // 8)]))
            self._slow += (bass - self._slow) * min(1.0, dt / 1.5)
            kick = max(0.0, bass - self._slow)
            self.boost = max(self.boost, min(1.0, kick * 3.5))
        self.boost *= math.exp(-dt / 0.35)
        # bed of embers: slowly moving ember spots + flicker
        x = np.arange(self.gw, dtype=np.float32)
        nests = 0.75 + 0.15 * np.sin(x * 0.21 + self.t * 0.7) + 0.15 * np.sin(x * 0.067 - self.t * 0.4 + 1.3)
        src = np.clip(nests * self.window * (0.8 + 0.4 * self.rng.random(self.gw, dtype=np.float32)), 0, 1)
        hgt = self.setting("height") / 100 * (1 + 0.45 * self.boost)
        cool = 0.95 / (self.gh * max(0.2, hgt))                    # cooling per row → flame height
        for _ in range(STEPS):
            self._step(cool, src)
        idx = np.minimum((self.heat[:-2] * (1.45 * (LUT_N - 1))).astype(np.int32), LUT_N - 1)
        pygame.surfarray.blit_array(self._small, self._lut[idx].T)          # finished pixel values
        pygame.transform.smoothscale(self._small, (self.qw, self.qh), self._mid)
        direct = surf.get_size() == self._big.get_size() and surf.get_bitsize() == 32 \
            and not surf.get_flags() & pygame.SRCALPHA and surf.get_masks() == self._big.get_masks()
        if direct:
            pygame.transform.scale2x(self._mid, surf)
        else:
            surf.fill((0, 0, 0))
            pygame.transform.scale2x(self._mid, self._big)
            surf.blit(self._big, (0, 0))
        # sparks
        if self.setting("sparks"):
            sp = self.sparks
            n_new = self.rng.poisson(dt * (2.5 + 25 * self.boost))
            if n_new:
                nx = self.rng.uniform(0.25, 0.75, n_new) * self.w
                new = np.stack([nx, np.full(n_new, self.h * 0.8), self.rng.normal(0, 25, n_new),
                                -self.rng.uniform(70, 190, n_new) * self.h / 480, self.rng.uniform(0.8, 2.2, n_new)],
                               axis=1).astype(np.float32)
                sp = np.concatenate([sp, new])[-80:]
            if len(sp):
                sp[:, 0] += (sp[:, 2] + 30 * np.sin(sp[:, 1] * 0.03)) * dt
                sp[:, 1] += sp[:, 3] * dt
                sp[:, 4] -= dt
                sp = sp[(sp[:, 4] > 0) & (sp[:, 1] > -5)]
                for x_, y_, *_ in sp:
                    surf.blit(self._spark_img, (int(x_) - 3, int(y_) - 3), special_flags=pygame.BLEND_RGB_ADD)
            self.sparks = sp
