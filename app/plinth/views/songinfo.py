"""Song widgets: cover, title, progress. They need music recognition (frame.track).

Without a recognized song they show nothing (or, for the cover, a calm placeholder) – so in the layout they are
usually set to "only with a song". Everything static is prepared once per song; on a song change they
cross-fade smoothly.
"""
from __future__ import annotations

import time

import pygame

from .. import fonts
from ..analysis import Frame
from ..discogs import COLLECTION
from ..palettes import Palette
from ..settings import Setting
from ..trackinfo import FADE, MUTED, WHITE, _mix, _Progress, collection_line, fit, placeholder_cover, rounded, wrap
from .base import View, ViewContext


def _track_key(track):
    return None if track is None else (id(track), getattr(track, "since", None))


class _Prepared(View):
    transparent = True
    """Shared: prepare the image per song (_build) and cross-fade on a change."""
    category = "lied"
    needs_track = True
    order = 60

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._key = object()
        self._img: pygame.Surface | None = None
        self._old: pygame.Surface | None = None
        self._fade_start = 0.0
        self._done_on = None           # surface that already shows the finished image (then nothing to do)

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._key = object()           # rebuild, without cross-fading

    def settings_changed(self):
        self._key = object()

    def activate(self):
        self._old = None
        self._done_on = None

    def _build(self, track) -> pygame.Surface:
        raise NotImplementedError

    def _text_color(self):
        return self.palette.peak if self.setting("color") == "cover" else WHITE

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        key = (_track_key(frame.track), self.palette, COLLECTION.version)   # collection loaded → rebuild
        if key != self._key:
            changed = isinstance(self._key, tuple) and self._key[0] != key[0]
            if changed and self._img is not None and self.setting_or("transition", "fade") == "fade":
                self._old, self._fade_start = self._img, time.monotonic()
            self._key = key
            self._img = self._build(frame.track)
            self._done_on = None
        elif self._old is None and self._done_on is surf:
            return False               # unchanged: the surface keeps the image (saves ≈ 5 ms per frame on the Pi)
        self.clear(surf)
        t = (time.monotonic() - self._fade_start) / FADE if self._old is not None else 1.0
        if t < 1.0:
            t = t * t * (3 - 2 * t)
            self._old.set_alpha(int(255 * (1 - t)))
            surf.blit(self._old, (0, 0))
            self._img.set_alpha(int(255 * t))
        else:
            self._old = None
            self._img.set_alpha(255)     # not None: otherwise the alpha channel would be ignored
        surf.blit(self._img, (0, 0))
        self._done_on = surf if self._old is None else None

    def setting_or(self, key: str, default):
        try:
            return self.setting(key)
        except StopIteration:
            return default


_TRANSITION = Setting("transition", "Song change", "choice", "fade",
                      options=[("fade", "Cross-fade"), ("cut", "Instant")])
_COLOR = Setting("color", "Text", "choice", "white", options=[("white", "White"), ("cover", "From the colour")])


class CoverWidget(_Prepared):
    id = "cover"
    name = "Cover"
    order = 50
    min_size = (2, 2)
    default_size = (6, 6)
    aspect = 1.0
    default_palette = "cover"
    auto_add = False
    settings_schema = [
        Setting("corners", "Corners", "choice", "round", options=[("round", "Rounded"), ("square", "Square")]),
        _TRANSITION,
    ]

    def _build(self, track) -> pygame.Surface:
        img = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        side = min(self.w, self.h)
        pad = max(4, side // 32)
        side -= 2 * pad
        if track is None:
            cover = placeholder_cover(480)
        else:
            cover = track.cover if track.cover is not None else placeholder_cover(480, track.colors)
        cover = pygame.transform.smoothscale(cover, (side, side))
        if self.setting("corners") == "round":
            cover = rounded(cover, max(4, side // 24))
        img.blit(cover, ((self.w - side) // 2, (self.h - side) // 2))
        return img


class TitleWidget(_Prepared):
    id = "title"
    name = "Title"
    order = 52
    min_size = (3, 1)
    default_size = (8, 4)
    default_palette = "cover"
    auto_add = False
    settings_schema = [
        Setting("size", "Font size", "choice", "m", options=[("s", "Small"), ("m", "Medium"), ("l", "Large")]),
        Setting("artist", "Artist", "bool", True),
        Setting("album", "Album and year", "bool", False),
        Setting("collection", "\"From your collection\"", "bool", True,
                help="When the song is on a record from your Discogs collection."),
        Setting("long", "Long titles", "choice", "wrap", options=[("wrap", "Wrap"), ("cut", "Shorten")]),
        Setting("align", "Alignment", "choice", "left", options=[("left", "Left"), ("center", "Centre")]),
        Setting("valign", "Position", "choice", "bottom",
                options=[("top", "Top"), ("center", "Middle"), ("bottom", "Bottom")]),
        _COLOR,
        _TRANSITION,
    ]

    SIZES = {"s": (44, 30, 24), "m": (60, 38, 28), "l": (84, 50, 32)}

    def _lines(self, track, scale: float) -> list[pygame.Surface]:
        t_size, a_size, b_size = (max(14, int(v * scale)) for v in self.SIZES[self.setting("size")])
        pad = max(8, self.h // 16)
        width = self.w - 2 * pad
        color = self._text_color()
        title_f = fonts.font(t_size, "SemiBold")
        if self.setting("long") == "wrap":
            titles = wrap(track.title, title_f, width, max_lines=3)
        else:
            titles = [fit(track.title, title_f, width)]
        out = [title_f.render(t, True, color) for t in titles]
        if self.setting("artist") and track.artist:
            f = fonts.font(a_size, "Light")
            out.append(f.render(fit(track.artist, f, width), True, _mix(color, (0, 0, 0), 0.28)))
        album = " · ".join(x for x in (track.album, track.year) if x)
        if self.setting("album") and album:
            f = fonts.font(b_size)
            out.append(f.render(fit(album, f, width), True, MUTED))
        rec = COLLECTION.match_track(track) if self.setting("collection") else None
        if rec is not None:
            out.append(collection_line(rec, fonts.font(b_size), _mix(color, (0, 0, 0), 0.35), width))
        return out

    def _build(self, track) -> pygame.Surface:
        img = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        if track is None:
            return img
        pad = max(8, self.h // 16)
        scale = 1.0
        while True:                          # as large as chosen, but never higher than the area
            lines = self._lines(track, scale)
            gap = max(2, int(8 * scale))
            total = sum(s.get_height() for s in lines) + gap * (len(lines) - 1)
            if total <= self.h - 2 * pad or scale < 0.35:
                break
            scale *= 0.85
        va = self.setting("valign")
        y = pad if va == "top" else (self.h - total) // 2 if va == "center" else self.h - pad - total
        for s in lines:
            x = pad if self.setting("align") == "left" else (self.w - s.get_width()) // 2
            img.blit(s, (x, y))
            y += s.get_height() + gap
        return img


class ProgressWidget(View):
    id = "progress"
    transparent = True
    name = "Progress"
    order = 54
    category = "lied"
    needs_track = True
    min_size = (3, 1)
    default_size = (8, 2)
    default_palette = "cover"
    auto_add = False
    settings_schema = [
        Setting("times", "Times", "bool", True, help="Elapsed and remaining time below the bar."),
        _COLOR,
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._bar = _Progress()

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        track = frame.track
        if track is None:
            return
        color = self.palette.peak if self.setting("color") == "cover" else WHITE
        bg = self.palette.background
        colors = (bg, color, _mix(color, bg, 0.38), _mix(color, bg, 0.58))
        pad = max(8, self.h // 10)
        scale = max(0.85, min(1.6, self.h / 120))
        times = self.setting("times")
        block = int(5 * scale) + (int(8 * scale) + int(22 * scale) if times else 0)
        area = pygame.Rect(pad, max(0, (self.h - block) // 2), self.w - 2 * pad, block)
        if times:
            self._bar.draw(surf, area, "stack", scale, track, time.monotonic(), colors)
        else:
            self._bar._line(surf, area.x, area.y, area.w, max(3, int(5 * scale)), track, time.monotonic(), colors)
