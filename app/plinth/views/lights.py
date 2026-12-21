"""Widget "Fairy lights": bulbs hang on a sagging cable and blink with the beat of the music.

Without music they twinkle calmly. With music, depending on the setting: alternating with the beat, as a chaser
or all pulsing together. The beat comes from `beat.TRACKER` (own thread, only computes when needed);
as long as it has no reliable tempo yet, the bulbs react to the bass.

Transparent, meant as a strip at the top over other widgets. Frugal: every bulb is a prepared image
per colour and brightness level; if no level changes, draw() reports "unchanged".
"""
from __future__ import annotations

import math
import time

import numpy as np
import pygame

from .. import beat
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext

LEVELS = 12
COLORS = {
    "bunt": [(255, 62, 48), (52, 200, 88), (60, 130, 255), (255, 176, 40), (240, 80, 200)],
    "warm": [(255, 196, 120)],
    "kalt": [(190, 220, 255)],
    "rotgruen": [(255, 62, 48), (52, 200, 88)],     # red and green (id kept for saved settings)
}


def _sprite(color, level: float, length: int) -> pygame.Surface:
    """Bulb (drop shape, socket at the top) with a halo; level 0 … 1."""
    s = int(length * 2.8) // 2 * 2 + 2
    cx, cy = s / 2, s / 2
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32) + 0.5
    # glass: ellipse, a bit pointier at the bottom
    u = (xx - cx) / (length * 0.31)
    v = (yy - cy) / (length * 0.5)
    taper = 1.0 + 0.35 * np.clip(v, 0, 1)
    d = np.sqrt((u * taper) ** 2 + v * v)
    a_b = np.clip((1.0 - d) * length * 0.3, 0, 1)
    col = np.array(color, np.float32)
    hot = col * 0.55 + 255 * 0.45
    glass = col * (0.22 + 0.78 * level)
    core = np.exp(-((u * 1.3) ** 2 + ((v - 0.1) * 1.6) ** 2) * 2.2) * level
    rgb_b = glass[None, None, :] + (hot - glass)[None, None, :] * core[..., None]
    shine = np.exp(-(((u + 0.42) ** 2) / 0.02 + ((v + 0.35) ** 2) / 0.05)) * 0.55   # highlight stripe
    rgb_b = rgb_b + (255 - rgb_b) * shine[..., None]
    # halo
    r2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (length * 0.75) ** 2
    a_h = np.exp(-r2 * 1.6) * 0.62 * level ** 1.4
    rgb_h = np.broadcast_to(col * 0.8 + 255 * 0.2, rgb_b.shape)
    a = a_b + a_h * (1 - a_b)
    rgb = (rgb_b * a_b[..., None] + rgb_h * (a_h * (1 - a_b))[..., None]) / np.maximum(a, 1e-4)[..., None]
    img = pygame.Surface((s, s), pygame.SRCALPHA)
    px = pygame.surfarray.pixels3d(img)
    px[...] = np.clip(rgb, 0, 255).astype(np.uint8).transpose(1, 0, 2)
    del px
    al = pygame.surfarray.pixels_alpha(img)
    al[...] = np.clip(a * 255, 0, 255).astype(np.uint8).T
    del al
    # socket
    sw, sh = max(3, round(length * 0.26)), max(3, round(length * 0.22))
    pygame.draw.rect(img, (38, 46, 40, 255), (round(cx - sw / 2), round(cy - length * 0.5 - sh + 2), sw, sh),
                     border_radius=max(1, sw // 4))
    return img


class LightsView(View):
    id = "lights"
    name = "Fairy lights"
    order = 96
    category = "sonstiges"
    transparent = True
    calm = True                                   # fits the idle state
    min_size = (4, 1)
    default_size = (24, 2)
    default_palette = "weiss"
    fps = 6
    settings_schema = [
        Setting("colors", "Colours", "choice", "bunt", options=[("bunt", "Multicoloured"), ("warm", "Warm white"),
                                                              ("kalt", "Cool white"), ("rotgruen", "Red and green"),
                                                              ("palette", "Palette of the view")]),
        Setting("count", "Bulbs", "range", 28, min=8, max=60, step=1),
        Setting("swags", "Swags", "range", 3, min=1, max=6, step=1),
        Setting("music", "With music", "choice", "alternate",
                options=[("alternate", "Alternating with the beat"), ("chase", "Chaser"), ("pulse", "All pulse"),
                         ("calm", "Keep twinkling calmly")]),
        Setting("brightness", "Brightness", "range", 90, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._geo_key = None
        self._sprites: dict = {}
        self._levels: list[int] = []
        self._done_on = None
        self._slow = 0.0
        self._kick_k = 0
        self._env = 0.0
        self._was_kick = False
        self.t = 0.0
        self.music = 0.0
        rng = np.random.default_rng(5)
        self.ph = rng.uniform(0, 6.28, 64)
        self.sp = rng.uniform(0.35, 0.9, 64)

    def settings_changed(self):
        self._geo_key = None

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._geo_key = None

    def activate(self):
        self._done_on = None

    def _colors(self):
        c = self.setting("colors")
        if c == "palette":
            return [self.palette.top, self.palette.peak, self.palette.bottom]
        return COLORS.get(c, COLORS["bunt"])

    def _layout(self):
        n, swags = int(self.setting("count")), int(self.setting("swags"))
        self.length = max(8, min(round(self.h * 0.3), round(self.w / n * 0.5)))
        y0 = round(max(3, self.h * 0.08))
        sag = max(4, self.h - y0 - self.length * 1.5 - 4)
        sag = min(sag, self.w / swags * 0.22)
        seg = self.w / swags

        def wire_y(x):
            f = (x % seg) / seg
            return y0 + sag * 4 * f * (1 - f)
        xs = np.linspace(0, self.w, 240)
        self.wire = [(float(x), float(wire_y(x))) for x in xs]
        self.bulbs = []
        cols = self._colors()
        for i in range(n):
            x = (i + 0.5) / n * self.w
            self.bulbs.append((x, wire_y(x) + self.length * 0.5 + 4, i % len(cols)))
        self._cols = cols
        self._sprites = {}
        self._geo_key = (n, swags, self.setting("colors"), self.setting("brightness"), self.palette.id)
        self._levels = []

    def _sprite(self, ci: int, lv: int) -> pygame.Surface:
        key = (ci, lv)
        img = self._sprites.get(key)
        if img is None:
            lvl = (0.12 + 0.88 * lv / (LEVELS - 1)) * self.setting("brightness") / 100
            img = self._sprites[key] = _sprite(self._cols[ci], lvl, self.length)
        return img

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        if self._geo_key is None:
            self._layout()
        dt = min(dt, 0.25)
        self.t += dt
        now = time.monotonic()
        playing = frame is not None and not frame.silent
        self.music += ((1.0 if playing else 0.0) - self.music) * min(1.0, dt * 2)
        mode = self.setting("music")
        n = len(self.bulbs)
        # calm twinkling (base, also without music)
        idx = np.arange(n) % 64
        twinkle = 0.62 + 0.3 * np.sin(self.t * self.sp[idx] + self.ph[idx]) ** 3
        b = twinkle
        if playing and mode != "calm":
            st = beat.TRACKER.state()
            bass = float(np.mean(frame.bands[: max(1, len(frame.bands) // 8)])) if len(frame.bands) else 0.0
            self._slow += (bass - self._slow) * min(1.0, dt / 1.0)
            kick = bass - self._slow > 0.1
            if kick and not self._was_kick:
                self._kick_k += 1
                self._env = 1.0
            self._was_kick = kick
            self._env *= math.exp(-dt / 0.18)
            if st.bpm > 0:
                p = st.pulse(now)
                since, k = st.phase(now)
                pos = k + min(1.0, since / max(st.period, 1e-3))
            else:
                p, k, pos = self._env, self._kick_k, self._kick_k + 1 - self._env
            i = np.arange(n)
            if mode == "alternate":
                on = (i % 2) == (k % 2)
                m = np.where(on, 0.75 + 0.25 * p, 0.18)
            elif mode == "chase":
                d = (i - pos * 1.0) % 4
                m = np.clip(1.0 - np.minimum(d, 4 - d) / 1.3, 0.15, 1.0)
            else:
                m = np.full(n, 0.35 + 0.65 * p)
            b = twinkle + (m - twinkle) * self.music
        levels = np.clip(np.round(b * (LEVELS - 1)), 0, LEVELS - 1).astype(int).tolist()
        self.fps = 25 if playing and mode != "calm" else 6
        if levels == self._levels and self._done_on is surf:
            return False
        if self._done_on is surf and len(levels) == len(self._levels):
            changed = [i for i, (a, b_) in enumerate(zip(levels, self._levels)) if a != b_]
        else:
            changed = None                                     # everything anew
        self._levels = levels
        if changed is not None and len(changed) <= len(levels) // 3:
            # only changed bulbs: clear their area, redraw the cable and all touching bulbs there
            for i in changed:
                area = self._rect(i)
                surf.set_clip(area)
                surf.fill((0, 0, 0, 0), area)
                self._paint(surf, levels, [j for j in range(max(0, i - 3), min(len(levels), i + 4))])
            surf.set_clip(None)
        else:
            self.clear(surf)
            self._paint(surf, levels, range(len(levels)))
        self._done_on = surf
        return None

    def _rect(self, i: int) -> pygame.Rect:
        x, y, _ = self.bulbs[i]
        s = int(self.length * 2.8) // 2 * 2 + 2
        return pygame.Rect(round(x - s / 2), round(y - s / 2), s, s)

    def _paint(self, surf, levels, which):
        pygame.draw.lines(surf, (30, 40, 34, 255), False, self.wire, max(2, round(self.length * 0.08)))
        for i in which:
            x, y, ci = self.bulbs[i]
            img = self._sprite(ci, levels[i])
            surf.blit(img, (round(x - img.get_width() / 2), round(y - img.get_height() / 2)))
