"""Widget "VU meter": two analogue needle meters (left/right) in retro style.

- Scale like a real VU meter: −20 … +3 VU, needle travel linear in voltage (0 VU at ~71 %).
- Needle as a damped spring: ~300 ms rise, slight overshoot.
- 0 VU calibrates itself to the average loudness of the last few seconds.
"""
from __future__ import annotations

import math

import numpy as np
import pygame

from .. import fonts
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext
from ..surfaces import solid

VU_MIN, VU_MAX = -20.0, 3.0
SWING = math.radians(47)            # half the swing angle
TICKS = [(-20, "20"), (-10, "10"), (-7, "7"), (-5, "5"), (-3, "3"), (-2, "2"),
         (-1, "1"), (0, "0"), (1, "1"), (2, "2"), (3, "3")]
INK = (28, 24, 20)
RED = (196, 38, 28)


def vu_to_pos(vu: float) -> float:
    """VU value → needle position 0 … 1 (linear in voltage like the original)."""
    lo = 10 ** (VU_MIN / 20)
    return (10 ** (vu / 20) - lo) / (10 ** (VU_MAX / 20) - lo)


class _Needle:
    """Spring-mass model: ω and ζ give ~300 ms to 99 % with ~1–2 % overshoot."""

    def __init__(self, omega=14.0, zeta=0.78):
        self.pos = 0.0
        self.vel = 0.0
        self.omega, self.zeta = omega, zeta

    def update(self, target: float, dt: float) -> float:
        steps = max(1, int(dt / 0.004))
        h = dt / steps
        for _ in range(steps):
            acc = self.omega ** 2 * (target - self.pos) - 2 * self.zeta * self.omega * self.vel
            self.vel += acc * h
            self.pos += self.vel * h
        self.pos = min(max(self.pos, -0.02), 1.06)     # end stops
        return self.pos


class VUView(View):
    id = "vu"
    transparent = True
    full_redraw = True
    name = "VU meter"
    order = 30
    min_size = (10, 4)
    default_size = (12, 6)
    default_palette = "bernstein"
    settings_schema = [
        Setting("ballistics", "Needle", "choice", "vu",
                options=[("vu", "Classic (slow)"), ("fast", "Fast")]),
        Setting("headroom", "Deflection", "range", 3, min=0, max=10, step=1, unit="dB",
                help="Larger = the needle stays below 0 VU more often."),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        gap = 40
        mw = (self.w - 3 * gap) // 2
        mh = self.h - 2 * 36
        self.rects = [pygame.Rect(gap, 36, mw, mh), pygame.Rect(2 * gap + mw, 36, mw, mh)]
        self.needles = [_Needle(), _Needle()]
        self.ref_db = -30.0
        self.set_palette(ctx.palette)
        self.settings_changed()

    def settings_changed(self):
        omega = 14.0 if self.setting("ballistics") == "vu" else 40.0
        for n in self.needles:
            n.omega = omega

    # geometry: the pivot lies below the dial (like on real meters)
    def _pivot(self, r: pygame.Rect):
        return r.centerx, r.bottom + 70

    def _radius(self, r: pygame.Rect):
        return r.height - 40

    def _point(self, r, angle, radius):
        px, py = self._pivot(r)
        return px + radius * math.sin(angle), py - radius * math.cos(angle)

    def set_palette(self, palette: Palette):
        self.palette = palette
        self.faces = [self._make_face(r, label) for r, label in zip(self.rects, ("L", "R"))]

    def _make_face(self, r: pygame.Rect, label: str) -> pygame.Surface:
        face = solid(r.size)
        light = tuple(min(255, int(c * 1.0)) for c in self.palette.top)
        dark = tuple(int(c * 0.55) for c in self.palette.top)
        # backlight: bright at the top, warmer/darker towards the bottom
        for y in range(r.height):
            t = (y / r.height) ** 1.6
            c = [round(light[k] + (dark[k] - light[k]) * t) for k in range(3)]
            pygame.draw.line(face, c, (0, y), (r.width, y))
        # rounded corners
        mask = solid(r.size)
        pygame.draw.rect(mask, (255, 255, 255), mask.get_rect(), border_radius=22)
        face.blit(mask, (0, 0), special_flags=pygame.BLEND_MULT)

        local = pygame.Rect(0, 0, r.width, r.height)
        R = self._radius(local)
        big = fonts.font(34)
        title = fonts.font(64, "Bold")
        small = fonts.font(26)

        def ang(vu):
            return -SWING + 2 * SWING * vu_to_pos(vu)

        # red area above 0 VU
        steps = 40
        pts_out, pts_in = [], []
        for i in range(steps + 1):
            a = ang(0 + 3 * i / steps)
            pts_out.append(self._point(local, a, R + 8))
            pts_in.append(self._point(local, a, R - 6))
        pygame.draw.polygon(face, RED, pts_out + pts_in[::-1])
        # base line
        arc = [self._point(local, ang(VU_MIN + (VU_MAX - VU_MIN) * i / 80), R) for i in range(81)]
        pygame.draw.lines(face, INK, False, arc, 3)
        # fine graduation
        for vu in np.arange(-20, 3.01, 0.5):
            if vu < -10 and vu % 2:
                continue
            a = ang(float(vu))
            pygame.draw.line(face, INK, self._point(local, a, R), self._point(local, a, R + 12), 2)
        # major ticks and numbers
        for vu, text in TICKS:
            a = ang(vu)
            col = RED if vu > 0 else INK
            pygame.draw.line(face, col, self._point(local, a, R - 6), self._point(local, a, R + 26), 4)
            img = big.render(text, True, col)
            face.blit(img, img.get_rect(center=self._point(local, a, R + 52)))
        # label
        vu_img = title.render("VU", True, INK)
        face.blit(vu_img, vu_img.get_rect(center=(local.centerx, local.bottom - 92)))
        for x, txt, col in ((48, "−", INK), (local.width - 48, "+", RED)):
            img = big.render(txt, True, col)
            face.blit(img, img.get_rect(center=(x, local.bottom - 130)))
        lab = small.render(label, True, INK)
        face.blit(lab, lab.get_rect(bottomright=(local.width - 24, local.bottom - 18)))
        return face

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)

        # 0 VU slowly follows (~8 s) the loudest channel level, so that the needle swings around −3 … 0
        loud = float(frame.channel_db.max())
        if not frame.silent:
            k = min(1.0, dt / 8.0)
            self.ref_db += (loud - self.ref_db) * k
        zero_db = self.ref_db + self.setting("headroom")

        for r, face, needle, ch_db in zip(self.rects, self.faces, self.needles, frame.channel_db):
            surf.blit(face, r.topleft)
            vu = VU_MIN - 5 if frame.silent else float(ch_db) - zero_db
            target = vu_to_pos(min(vu, VU_MAX + 1))
            pos = needle.update(target, dt)
            a = -SWING + 2 * SWING * pos

            surf.set_clip(r.inflate(-6, -6))
            R = self._radius(r)
            tip = self._point(r, a, R + 30)
            base = self._point(r, a, 60)
            # needle: thin triangle, wider at the bottom
            nx, ny = math.cos(a), math.sin(a)
            pygame.draw.polygon(surf, INK, [
                (base[0] - nx * 4, base[1] - ny * 4),
                (base[0] + nx * 4, base[1] + ny * 4),
                (tip[0] + nx * 1, tip[1] + ny * 1),
                (tip[0] - nx * 1, tip[1] - ny * 1),
            ])
            surf.set_clip(None)
