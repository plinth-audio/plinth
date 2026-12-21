"""Widget "Turntable": a spinning record with grooves, highlight, label and tonearm.

- When music plays, the tonearm sets down and the record spins up; in silence it slowly runs down.
- With a recognized song the cover is the label, otherwise a coloured label in the colour of the view.
- If the recognition knows the position in the song, the needle moves inwards over the course of the song.

Frugal for the Zero 2: grooves and highlight are the same all around (the light comes from outside and doesn't turn)
and are prepared once. Per frame only the small label is rotated and the tonearm drawn. When
the record stands still, the frame rate drops.

Exception to the rule "state only in self": the motion (angle, speed, tonearm) lives in `_DECK`, shared by all
turntables – after all, it is one record player. So nothing jumps when the stand switches layouts
(e.g. "song recognized") and another turntable is drawn there.
"""
from __future__ import annotations

import math
import time

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from ..trackinfo import _mix
from .base import View, ViewContext

SPIN_UP = 1.2        # s to full speed
SPIN_DOWN = 3.5      # s to run down
ARM_SPEED = 30.0     # degrees per second
ON_AFTER = 0.4       # s of music until the tonearm sets down
OFF_AFTER = 4.0      # s of silence until it returns
SIDE = 20 * 60.0     # s: the needle takes this long from outside to inside without a known song length


class _Deck:
    """Shared motion of all turntables (see the header)."""

    def __init__(self):
        self.t = 0.0                # last advanced (monotonic)
        self.angle = 0.0            # angle of the record in degrees
        self.speed = 0.0            # 0 … 1 (share of the nominal speed)
        self.arm = 0.0              # 0 = rest, 1 = on the record
        self.music_for = 0.0
        self.quiet_for = 99.0
        self.down = False           # the tonearm should be on the record
        self.side_time = 0.0        # s played since the start of the "record side"

    def step(self, now: float, music: bool, rpm: float) -> None:
        dt = now - self.t if self.t else 0.0
        self.t = now
        if dt <= 0 or dt > 1.0:      # several times in the same frame or not drawn for a long time
            dt = min(max(dt, 0.0), 0.1)
            if dt == 0:
                return
        self.music_for = self.music_for + dt if music else 0.0
        self.quiet_for = 0.0 if music else self.quiet_for + dt
        if self.music_for > ON_AFTER:
            self.down = True
        elif self.quiet_for > OFF_AFTER:
            self.down = False
        if self.quiet_for > 30:      # long pause: the next record side starts outside
            self.side_time = 0.0
        # the tonearm moves, the record only spins once it (almost) rests on it
        target = 1.0 if self.down else 0.0
        step = dt * ARM_SPEED / 25.0
        self.arm += max(-step, min(step, target - self.arm))
        spin = self.down and self.arm > 0.6
        if spin:
            self.speed = min(1.0, self.speed + dt / SPIN_UP)
            self.side_time += dt
        else:
            self.speed = max(0.0, self.speed - dt / SPIN_DOWN)
        # clockwise: pygame rotates counter-clockwise for positive angles
        self.angle = (self.angle - rpm * 6.0 * self.speed * dt) % 360.0


_DECK = _Deck()


def _circle_mask(img: pygame.Surface) -> pygame.Surface:
    w, h = img.get_size()
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(img, (0, 0))
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (w // 2, h // 2), min(w, h) // 2)
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return out


class TurntableWidget(View):
    id = "turntable"
    transparent = True
    name = "Turntable"
    order = 40
    category = "klang"
    min_size = (3, 3)
    default_size = (6, 6)
    default_palette = "cover"
    auto_add = False                     # not during first setup; there is the "Turntable" template for it
    settings_schema = [
        Setting("rpm", "Tempo", "choice", "33", options=[("33", "33 ⅓"), ("45", "45")]),
        Setting("vinyl", "Record", "choice", "black", options=[("black", "Black"), ("color", "Coloured")]),
        Setting("label", "Label", "choice", "cover",
                options=[("cover", "Cover, if known"), ("color", "Always coloured")]),
        Setting("arm", "Tonearm", "bool", True),
        Setting("sheen", "Highlight", "bool", True),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._record: pygame.Surface | None = None
        self._label: pygame.Surface | None = None
        self._label_key = None
        self.fps = 30
        self._geometry()

    # ---------- dimensions ----------
    def _geometry(self):
        arm = self.setting("arm")
        extra = 0.42 if arm else 0.0           # room on the right for the tonearm (share of the radius)
        pad = max(4, min(self.w, self.h) // 30)
        r = min((self.h - 2 * pad) / 2, (self.w - 2 * pad) / (2 + extra))
        self.r = max(10, int(r))
        total = 2 * self.r + extra * self.r
        self.cx = int((self.w - total) / 2 + self.r)
        self.cy = self.h // 2
        self.label_r = max(4, int(self.r * 0.34))

    def settings_changed(self):
        self._geometry()
        self._record = None
        self._label_key = None

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._record = None
        self._label_key = None

    # ---------- preparing ----------
    def _build_record(self) -> pygame.Surface:
        """Record with grooves, gaps between songs, edge and (fixed) highlight."""
        r = self.r
        size = 2 * r + 2
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        dx, dy = xx - size / 2 + 0.5, yy - size / 2 + 0.5
        dist = np.hypot(dx, dy)
        rel = dist / r
        ang = np.arctan2(dy, dx)
        if self.setting("vinyl") == "color":
            base = np.array(_mix(self.palette.bottom, (0, 0, 0), 0.35), np.float32)
        else:
            base = np.array((16, 16, 18), np.float32)
        light = np.zeros_like(dist)
        grooves = (rel > 0.40) & (rel < 0.965)
        # fine grooves: slight flicker of the brightness across the radius
        light += np.where(grooves, 5.0 * np.sin(dist * 2.1) + 3.0 * np.sin(dist * 0.37), 0.0)
        # gaps between the songs: somewhat smoother, darker rings
        for g in (0.52, 0.63, 0.75, 0.86):
            light -= 9.0 * np.exp(-((rel - g) / 0.006) ** 2)
        # smooth run-out inside, smooth edge outside
        light += np.where((rel >= 0.965) & (rel <= 1.0), 10.0, 0.0)
        light += np.where((rel >= 0.36) & (rel <= 0.40), 4.0, 0.0)
        if self.setting("sheen"):
            sheen = np.cos(ang - math.radians(-35)) ** 2
            sheen = sheen ** 10 * 70.0 + sheen ** 2 * 10.0
            light += np.where(grooves | (rel > 0.36), sheen * np.clip(rel * 1.1, 0, 1), 0.0)
        rgb = np.clip(base[None, None, :] + light[..., None] * np.array((1.0, 1.0, 1.05), np.float32), 0, 255)
        alpha = np.clip((r - dist + 0.5) * 255, 0, 255)
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.surfarray.pixels3d(surf)[...] = rgb.transpose(1, 0, 2).astype(np.uint8)
        pygame.surfarray.pixels_alpha(surf)[...] = alpha.T.astype(np.uint8)
        return surf

    def _build_label(self, track) -> pygame.Surface:
        d = 2 * self.label_r
        cover = getattr(track, "cover", None) if track is not None else None
        if cover is not None and self.setting("label") == "cover":
            return _circle_mask(pygame.transform.smoothscale(cover, (d, d)))
        # coloured label with a "print", so you can see it turning
        col = self.palette.top
        dark = _mix(col, (0, 0, 0), 0.45)
        s = pygame.Surface((d, d), pygame.SRCALPHA)
        c = d // 2
        pygame.draw.circle(s, col, (c, c), c)
        pygame.draw.circle(s, _mix(col, (0, 0, 0), 0.2), (c, c), int(c * 0.86), max(1, d // 90))
        lw = max(2, d // 40)
        for i, (wf, yf) in enumerate(((0.62, -0.42), (0.44, -0.27), (0.5, 0.36))):
            w = int(d * wf / 2)
            y = c + int(c * yf)
            pygame.draw.rect(s, dark, (c - w // 2, y - lw // 2, w, lw), border_radius=lw // 2)
        return s

    # ---------- drawing ----------
    def _needle_radius(self, track, now: float) -> float:
        """Where the needle is on the record (share of the radius): outside 0.9 → inside 0.44."""
        frac = None
        if track is not None and hasattr(track, "progress"):
            pos, dur = track.progress(now)
            if dur > 0:
                frac = pos / dur
        if frac is None:
            frac = _DECK.side_time / SIDE
        return 0.9 - 0.46 * max(0.0, min(1.0, frac))

    def _draw_arm(self, surf: pygame.Surface, frame: Frame, track, now: float):
        r = self.r
        px, py = self.cx + 1.2 * r, self.cy - 0.68 * r    # pivot at the top right
        length = 1.56 * r

        def needle(theta):
            return px - length * math.sin(theta), py + length * math.cos(theta)

        # angle at which the needle is at the desired radius (simple search)
        want = self._needle_radius(track, now) * r
        play = 0.0
        for i in range(1, 91):
            th = math.radians(i * 0.5)
            nx, ny = needle(th)
            if math.hypot(nx - self.cx, ny - self.cy) <= want:
                play = th
                break
        rest = math.radians(-4)
        a = _DECK.arm
        a = a * a * (3 - 2 * a)
        theta = rest + (play - rest) * a
        if _DECK.speed > 0.5:                     # slight swinging along with the bass
            bass = float(np.mean(frame.bands[:6])) if len(frame.bands) else 0.0
            theta += math.radians(0.25) * bass * math.sin(now * 13.0)
        nx, ny = needle(theta)
        bx, by = px + 0.2 * r * math.sin(theta), py - 0.2 * r * math.cos(theta)   # counterweight
        metal = (196, 196, 202)
        shade = (120, 120, 126)
        lw = max(2, int(r * 0.035))
        # base
        pygame.draw.circle(surf, (44, 44, 48), (int(px), int(py)), int(r * 0.15))
        pygame.draw.circle(surf, (70, 70, 76), (int(px), int(py)), int(r * 0.15), max(1, lw // 2))
        # counterweight
        pygame.draw.line(surf, shade, (px, py), (bx, by), lw + 1)
        cw = int(r * 0.075)
        pygame.draw.circle(surf, (80, 80, 86), (int(bx), int(by)), cw)
        # arm (slightly bent: two pieces)
        kx, ky = px - 0.72 * length * math.sin(theta + 0.07), py + 0.72 * length * math.cos(theta + 0.07)
        hx, hy = px - 0.9 * length * math.sin(theta), py + 0.9 * length * math.cos(theta)
        pygame.draw.line(surf, metal, (px, py), (kx, ky), lw)
        pygame.draw.line(surf, metal, (kx, ky), (hx, hy), lw)
        # headshell
        dirx, diry = -math.sin(theta - 0.35), math.cos(theta - 0.35)
        perx, pery = -diry, dirx
        hl, hw = r * 0.17, r * 0.055
        pts = [(hx + perx * hw, hy + pery * hw), (hx - perx * hw, hy - pery * hw),
               (hx - perx * hw + dirx * hl, hy - pery * hw + diry * hl),
               (hx + perx * hw + dirx * hl, hy + pery * hw + diry * hl)]
        pygame.draw.polygon(surf, (60, 60, 66), pts)
        pygame.draw.polygon(surf, metal, pts, max(1, lw // 2))
        # pivot
        pygame.draw.circle(surf, metal, (int(px), int(py)), max(3, int(r * 0.05)))

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        now = time.monotonic()
        track = frame.track
        _DECK.step(now, not frame.silent, 33.333 if self.setting("rpm") == "33" else 45.0)
        if self._record is None:
            self._record = self._build_record()
        key = (id(track), getattr(track, "since", None)) if track is not None else None
        if key != self._label_key or self._label is None:
            self._label_key = key
            self._label = self._build_label(track)

        self.clear(surf)
        rec = self._record
        surf.blit(rec, (self.cx - rec.get_width() // 2, self.cy - rec.get_height() // 2))
        lab = pygame.transform.rotozoom(self._label, _DECK.angle, 1.0)
        surf.blit(lab, (self.cx - lab.get_width() // 2, self.cy - lab.get_height() // 2))
        hole = max(2, int(self.r * 0.025))
        pygame.draw.circle(surf, (185, 185, 190), (self.cx, self.cy), hole)
        if self.setting("arm"):
            self._draw_arm(surf, frame, track, now)
        # if everything stands still, a low frame rate is enough
        moving = _DECK.speed > 0 or 0.0 < _DECK.arm < 1.0 or (_DECK.down and _DECK.arm < 1.0)
        self.fps = 30 if moving else 4
