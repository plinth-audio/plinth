"""Widget "Hi-fi display": the spectrum as glowing segments, like the vacuum fluorescent displays (VFD) of
hi-fi systems and car radios around 2000. Unlit segments stay faintly visible, like on the real thing.

Everything is drawn once in advance: one picture with all segments off and one column per height with all its
light. Every frame only puts the right column in place.
"""
from __future__ import annotations

import numpy as np
import pygame

from .. import fonts
from ..analysis import FMAX, FMIN, Frame
from ..palettes import Palette
from ..settings import Setting
from ..surfaces import solid
from .base import View, ViewContext

LABELS = ((63, "63"), (125, "125"), (250, "250"), (500, "500"), (1000, "1k"), (2000, "2k"), (4000, "4k"), (8000, "8k"))
RED, RED_PEAK = (255, 74, 48), (255, 190, 170)


def _mix(a, b, t):
    return tuple(round(a[k] + (b[k] - a[k]) * t) for k in range(3))


def _with_alpha(img: pygame.Surface) -> pygame.Surface:
    """Light on black → the same light on a transparent background (for layers below)."""
    rgb = pygame.surfarray.array3d(img).astype(np.float32)
    a = rgb.max(axis=2)
    out = pygame.Surface(img.get_size(), pygame.SRCALPHA)
    pygame.surfarray.pixels3d(out)[:] = np.minimum(255, rgb * (255.0 / np.maximum(a, 1))[..., None]).astype(np.uint8)
    pygame.surfarray.pixels_alpha(out)[:] = a.astype(np.uint8)
    out.set_alpha(None)            # copy pixels instead of blending: the columns replace what is there
    return out


class VfdView(View):
    id = "vfd"
    transparent = True
    name = "Hi-fi display"
    full_redraw = True
    order = 12
    auto_add = False
    default_palette = "vfd"
    min_size = (4, 2)
    default_size = (12, 6)
    settings_schema = [
        Setting("bars", "Bars", "choice", "32", options=[("16", "16"), ("24", "24"), ("32", "32"), ("48", "48")]),
        Setting("peaks", "Peak markers", "bool", True),
        Setting("red", "Top segments in red", "bool", False),
        Setting("labels", "Frequencies below", "bool", True),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.settings_changed()

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._sets = {}            # pictures per kind of surface (opaque/transparent), made when first needed

    def settings_changed(self):
        self.n = max(4, min(int(self.setting("bars")), self.w // 12, self.ctx.bands))
        mx = max(8, self.w // 60)
        self.slot = (self.w - 2 * mx) // self.n
        self.x0 = (self.w - self.slot * self.n) // 2
        self.font_size = max(12, min(24, self.h // 20)) if self.setting("labels") and self.h >= 200 else 0
        my = max(8, self.h // 18)
        bottom = self.h - my - (round(self.font_size * 1.7) if self.font_size else 0)
        self.rows = max(6, min(20, (bottom - my) // 16))
        self.pitch = (bottom - my) // self.rows
        self.base_y = bottom
        self.first = np.linspace(0, self.ctx.bands, self.n, endpoint=False).astype(int)
        self._make_masks()
        self.set_palette(self.palette)

    # ---------- pictures ----------
    def _segment(self, row: int) -> pygame.Rect:
        """Segment of a column (row 0 = bottom), relative to the column picture."""
        gap = max(3, round(self.slot * 0.24))
        sh = max(3, round(self.pitch * 0.62))
        return pygame.Rect(gap // 2, self.h - (self.h - self.base_y) - (row + 1) * self.pitch + (self.pitch - sh) // 2,
                           self.slot - gap, sh)

    def _color(self, row: int, peak: bool = False):
        if self.setting("red") and row >= round(self.rows * 0.8):
            return RED_PEAK if peak else RED
        if peak:
            return _mix(self.palette.top, self.palette.peak, 0.6)
        return _mix(self.palette.bottom, self.palette.top, 0.45 + 0.55 * row / max(1, self.rows - 1))

    def _make_masks(self):
        """Light of one segment in white, without a colour: rim with the light around it, and the bright core.
        Blurring is slow on the Pi, so it happens only here and not for every segment and colour."""
        seg = self._segment(0)
        m = self.pitch
        seg.y = m
        rim = solid((self.slot, seg.h + 2 * m))
        rim.fill((255, 255, 255), seg)
        glow = pygame.transform.gaussian_blur(rim, max(3, self.pitch // 2))
        glow.fill((150, 150, 150), special_flags=pygame.BLEND_RGB_MULT)
        core = solid(rim.get_size())
        inner = seg.inflate(-seg.w // 4, -seg.h // 2)
        core.fill((255, 255, 255), inner)
        rim.fill((0, 0, 0), inner)
        self._core = pygame.transform.gaussian_blur(core, 1)
        self._rim = pygame.transform.gaussian_blur(rim, 1)
        self._rim.blit(glow, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def _light(self, row: int, peak: bool = False) -> tuple[pygame.Surface, int]:
        """One lit segment with the light around it (small picture and its y in the column)."""
        color = self._color(row, peak)
        img, core = self._rim.copy(), self._core.copy()
        img.fill(color, special_flags=pygame.BLEND_RGB_MULT)
        core.fill(_mix(color, (255, 255, 255), 0.35), special_flags=pygame.BLEND_RGB_MULT)
        img.blit(core, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        return img, self._segment(row).y - self.pitch

    def _build(self, alpha: bool) -> dict:
        kind = _with_alpha if alpha else (lambda s: s)
        off = pygame.Surface((self.w, self.h), pygame.SRCALPHA) if alpha else solid((self.w, self.h))
        dark = solid((self.slot, self.h))
        for r in range(self.rows):
            dark.fill(_mix((0, 0, 0), self._color(r), 0.11), self._segment(r))
        unlit = kind(dark)
        for i in range(self.n):
            off.blit(unlit, (self.x0 + i * self.slot, 0))
        if self.font_size:
            f = fonts.font(self.font_size, "SemiBold")
            right = -99
            for hz, text in LABELS:
                pos = np.log(hz / FMIN) / np.log(FMAX / FMIN) * self.slot * self.n
                t = f.render(text, True, self.palette.top)
                t.set_alpha(153)
                x = round(self.x0 + pos - t.get_width() / 2)
                if x > right + self.font_size and x + t.get_width() < self.w:      # leave out what does not fit
                    off.blit(t, (x, self.base_y + round(self.font_size * 0.6)))
                    right = x + t.get_width()
        # columns only down to the labels, so that they do not wipe them
        size = (self.slot, min(self.h, self.base_y + self.pitch // 2))
        levels = [dark.subsurface((0, 0, *size)).copy()]
        for r in range(self.rows):                 # height r + 1 = height r and the light of one more segment
            col = levels[-1].copy()
            img, y = self._light(r)
            col.blit(img, (0, y), special_flags=pygame.BLEND_RGB_ADD)
            levels.append(col)
        off.set_alpha(None)        # copy instead of blending, like the columns
        w, end = self.slot * self.n, size[1]
        edges = [pygame.Rect(0, 0, self.x0, end), pygame.Rect(self.x0 + w, 0, self.w - self.x0 - w, end),
                 pygame.Rect(0, end, self.w, self.h - end)]           # what the columns do not cover
        return {"off": off, "edges": edges, "kind": kind, "levels": levels,
                "peaks": [self._light(r, True) for r in range(self.rows)], "cache": {}}

    def _lit(self, s: dict, level: int, peak: int) -> pygame.Surface:
        """Column with this many segments lit and a marker on segment `peak` (0 = none)."""
        img = s["cache"].get((level, peak))
        if img is None:
            img = s["levels"][level]
            if peak:
                img = img.copy()
                light, y = s["peaks"][peak - 1]
                img.blit(light, (0, y), special_flags=pygame.BLEND_RGB_MAX)
            img = s["cache"][(level, peak)] = s["kind"](img)       # at most rows² / 2 small pictures
        return img

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        alpha = bool(surf.get_flags() & pygame.SRCALPHA)
        s = self._sets.get(alpha)
        if s is None:
            s = self._sets[alpha] = self._build(alpha)
        for r in s["edges"]:
            surf.blit(s["off"], r, r)
        level = np.rint(np.maximum.reduceat(frame.bands, self.first) * self.rows).astype(int).tolist()
        peak = np.rint(np.maximum.reduceat(frame.peaks, self.first) * self.rows).astype(int).tolist()
        peaks = self.setting("peaks")
        for i in range(self.n):
            p = peak[i] if peaks and peak[i] > level[i] else 0
            surf.blit(self._lit(s, level[i], p), (self.x0 + i * self.slot, 0))
