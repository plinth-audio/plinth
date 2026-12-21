"""Widget "Background": a solid colour or a gradient, also fading out into transparency.

Typical: a spectrum across the full width, on top a gradient from black to transparent, on that cover and title –
so the layers flow into each other.

Colours are free (#rrggbb) or come from the palette ("top", "bottom", "peak"); with the palette
"From the cover" they change with the song (smoothly cross-faded).

Frugal: the image is only computed once with numpy when something changes (values, size, palette), per frame it is only
copied. Slight noise (dithering) prevents banding in the gradient.
"""
from __future__ import annotations

import time

import numpy as np
import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View

FADE = 0.8          # s, cross-fade when the cover colours change


def stop(pos: float, color: str, alpha: int = 100) -> dict:
    return {"pos": pos, "color": color, "alpha": alpha}


def rgba(value: dict, palette: Palette) -> tuple[float, float, float, float]:
    """Colour value → (r, g, b, a) 0 … 1."""
    c = value["color"]
    rgb = getattr(palette, c) if not c.startswith("#") else tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    return (rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, value.get("alpha", 100) / 100)


def ramp(t: np.ndarray, stops: list[dict], palette: Palette) -> np.ndarray:
    """Colour at the positions t (0 … 1) → array (…, 4) RGBA, blended premultiplied (no dark fringe towards
    transparency)."""
    pos = np.array([s["pos"] / 100 for s in stops], np.float32)
    cols = np.array([rgba(s, palette) for s in stops], np.float32)
    pre = cols.copy()
    pre[:, :3] *= pre[:, 3:4]
    out = np.empty(t.shape + (4,), np.float32)
    for k in range(4):
        out[..., k] = np.interp(t, pos, pre[:, k])
    a = out[..., 3:4]
    out[..., :3] = np.where(a > 1e-4, out[..., :3] / np.maximum(a, 1e-4), 0)
    return out


def render(size: tuple[int, int], mode: str, color: dict, stops: list[dict], direction: str,
           palette: Palette) -> pygame.Surface:
    w, h = size
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    if mode == "color":
        r, g, b, a = rgba(color, palette)
        surf.fill((round(r * 255), round(g * 255), round(b * 255), round(a * 255)))
        return surf
    x = (np.arange(w, dtype=np.float32) + 0.5) / w
    y = (np.arange(h, dtype=np.float32) + 0.5) / h
    if direction in ("right", "down"):        # compute only one row/column, then stretch it
        line = ramp(x if direction == "right" else y, stops, palette) * 255
        img = np.broadcast_to(line[None, :, :] if direction == "right" else line[:, None, :], (h, w, 4))
        return _to_surface(img, w, h)
    if direction == "diag":
        t = (x[None, :] * w + y[:, None] * h) / (w + h)      # evenly along the diagonal (in pixels)
    elif direction == "radial":
        # circle around the middle, 1 = half the width (on wide areas it then reaches the edge)
        dx = (x[None, :] - 0.5) * w
        dy = (y[:, None] - 0.5) * h
        t = np.minimum(1.0, np.sqrt(dx * dx + dy * dy) / (max(w, h) / 2))
    return _to_surface(ramp(t, stops, palette) * 255, w, h)


_NOISE: dict = {}


def _to_surface(img: np.ndarray, w: int, h: int) -> pygame.Surface:
    noise = _NOISE.get((w, h))
    if noise is None:                        # dithering against banding, once per size
        noise = _NOISE[(w, h)] = np.random.default_rng(7).random((h, w, 1), np.float32)
    data = np.clip(img + noise, 0, 255).astype(np.uint8)
    return pygame.image.frombytes(data.tobytes(), (w, h), "RGBA")


class FillWidget(View):
    id = "fill"
    name = "Background"
    order = 90
    category = "sonstiges"
    transparent = True
    auto_add = False
    default_palette = "cover"
    min_size = (1, 1)
    default_size = (24, 6)
    settings_schema = [
        Setting("mode", "Fill", "choice", "gradient", options=[("color", "Colour"), ("gradient", "Gradient")]),
        Setting("color", "Colour", "color", {"color": "#000000", "alpha": 100}, visible_if={"mode": "color"}),
        Setting("stops", "Gradient", "gradient",
                [stop(0, "#000000"), stop(45, "#000000"), stop(100, "#000000", 0)],
                visible_if={"mode": "gradient"},
                help="Tap the bar to add a stop, drag stops to move them."),
        Setting("direction", "Direction", "choice", "right",
                options=[("right", "→"), ("down", "↓"), ("diag", "↘"), ("radial", "◎")],
                visible_if={"mode": "gradient"}),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._key = None
        self._img: pygame.Surface | None = None
        self._old: pygame.Surface | None = None
        self._fade_start = 0.0
        self._drawn = None
        self.fps = 2

    def _uses_scheme(self) -> bool:
        vals = [self.setting("color")] if self.setting("mode") == "color" else self.setting("stops")
        return any(not v["color"].startswith("#") for v in vals)

    def _build_key(self):
        scheme = (self.palette.top, self.palette.bottom, self.palette.peak) if self._uses_scheme() else None
        return (self.setting("mode"), repr(self.setting("color")), repr(self.setting("stops")),
                self.setting("direction"), scheme)

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        key = self._build_key()
        if key != self._key:
            new = render((self.w, self.h), self.setting("mode"), self.setting("color"), self.setting("stops"),
                         self.setting("direction"), self.palette)
            # only the colours change (new cover): cross-fade, otherwise (setting changed) at once
            if self._img is not None and self._key is not None and self._key[:4] == key[:4]:
                self._old, self._fade_start = self._img, time.monotonic()
            self._img, self._key = new, key
        if self._old is None and self._drawn is self._img:
            return False                     # the surface already has the image (it is kept between frames)
        self.clear(surf)
        flags = pygame.BLEND_RGBA_ADD if surf.get_flags() & pygame.SRCALPHA else 0
        t = (time.monotonic() - self._fade_start) / FADE if self._old is not None else 1.0
        if t < 1.0:
            t = t * t * (3 - 2 * t)
            for img, k in ((self._old, 1 - t), (self._img, t)):
                part = img.copy()
                v = round(255 * k)
                part.fill((v, v, v, v), special_flags=pygame.BLEND_RGBA_MULT)
                surf.blit(part, (0, 0), special_flags=flags)
            self.fps = 30
        else:
            self._old = None
            surf.blit(self._img, (0, 0), special_flags=flags)   # ADD onto an empty surface = exact copy
            self._drawn = self._img
            self.fps = 2
