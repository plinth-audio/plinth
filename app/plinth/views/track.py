"""Widget "Cover and title": large cover, title, artist, album – a fine spectrum below.
Needs music recognition; without a recognized title it shows a calm note."""
from __future__ import annotations

import numpy as np
import pygame

from .. import fonts
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from ..trackinfo import FAINT, placeholder_cover, render_lines, rounded
from .base import View, ViewContext
from ..surfaces import solid
from ..i18n import tr


class TrackView(View):
    id = "track"
    transparent = True
    name = "Cover and title"
    order = 45
    category = "lied"
    min_size = (12, 4)
    default_size = (24, 6)
    default_palette = "cover"
    max_slots = 1             # one title view is enough
    auto_add = False          # only people who use recognition add it
    settings_schema = [
        Setting("bars", "Spectrum below", "bool", True, help="Fine bars below the text."),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._key = None
        self._static: pygame.Surface | None = None
        self._text_x = 0

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._key = None

    def activate(self):
        self._key = None

    def _build(self, track):
        """Prepare everything static once per title."""
        surf = solid((self.w, self.h))
        self.clear(surf)
        pad = 32
        side = self.h - 2 * pad
        if track is None:
            msg = fonts.font(44, "Light").render(tr("No title recognized yet"), True, FAINT)
            surf.blit(msg, msg.get_rect(center=(self.w // 2, self.h // 2 - 30)))
            self._text_x = pad
        else:
            cover = track.cover if track.cover is not None else placeholder_cover(480, track.colors)
            surf.blit(rounded(pygame.transform.smoothscale(cover, (side, side)), 18), (pad, pad))
            x = pad + side + 56
            lines = render_lines(track, self.w - x - pad, sizes=(76, 52, 34), color=self.palette.peak, wrap=True)
            y = 70
            for s in lines:
                surf.blit(s, (x, y))
                y += s.get_height() + 14
            self._text_x = x
        self._static = surf

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        track = frame.track
        key = (id(track), getattr(track, "since", None), self.palette)
        if key != self._key:
            self._key = key
            self._build(track)
        surf.blit(self._static, (0, 0))
        if not self.setting("bars"):
            return
        # fine spectrum at the bottom right next to the cover
        x0, x1 = self._text_x, self.w - 32
        base, height = self.h - 40, 70
        n = len(frame.bands)
        step = (x1 - x0) / n
        vals = np.clip(frame.bands, 0, 1)
        for i in range(n):
            bh = int(4 + vals[i] * height)
            pygame.draw.rect(surf, self.palette.bottom if vals[i] < 0.6 else self.palette.top,
                             (int(x0 + i * step), base - bh, max(2, int(step) - 4), bh), border_radius=2)
