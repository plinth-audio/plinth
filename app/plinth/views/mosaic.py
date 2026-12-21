"""Widget "Album mosaic": tiles made from the covers of the most recently recognized songs.

Newest first (left or top left). When a song is added, the tiles slide one place on.
The list comes from `history.HISTORY` (survives restarts). Without recognition the tiles stay empty.
Calm: 2 frames per second, 30 only while sliding.
"""
from __future__ import annotations

import time

import pygame

from .. import fonts
from ..analysis import Frame
from ..history import HISTORY
from ..settings import Setting
from .base import View
from ..i18n import tr

SLIDE = 0.7       # s


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


class MosaicWidget(View):
    id = "mosaic"
    name = "Album mosaic"
    order = 58
    category = "lied"
    transparent = True
    auto_add = False
    default_palette = "cover"
    min_size = (1, 1)
    default_size = (24, 2)
    fps = 2
    settings_schema = [
        Setting("rows", "Rows", "choice", "auto",
                options=[("auto", "Automatic"), ("1", "1"), ("2", "2"), ("3", "3")],
                help="Automatic: as many as make the tiles as large as possible while filling everything."),
        Setting("gap", "Spacing", "bool", True),
        Setting("current", "Show current song", "bool", True,
                help="Off: only the songs before it (e.g. next to a large cover)."),
        Setting("fade", "Darken older ones", "bool", True),
        Setting("rounded", "Corners", "choice", "round", options=[("round", "Rounded"), ("square", "Square")]),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._seen = -1
        self._ids: list[str] = []
        self._slide_from = 0.0
        self._cache: dict[tuple, pygame.Surface] = {}

    def activate(self):
        self._slide_from = 0.0

    def _grid(self) -> tuple[int, int, int, int]:
        """(rows, columns, tile size, spacing) – square tiles that fill the area well."""
        gap = max(2, min(self.w, self.h) // 30) if self.setting("gap") else 0
        def fit(rows: int) -> tuple[int, int, int, int]:
            tile = max(8, (self.h - gap * (rows - 1)) // rows)
            return rows, max(1, (self.w + gap) // (tile + gap)), tile, gap

        rows = self.setting("rows")
        if rows != "auto":
            return fit(int(rows))
        # automatic: the number of rows at which the tiles cover the most area (larger ones on a tie)
        options = [fit(r) for r in range(1, 9) if (self.h - gap * (r - 1)) // r >= 40] or [fit(1)]
        return max(options, key=lambda o: (o[0] * o[1] * o[2] ** 2 // 1000, o[2]))

    def _tile(self, entry, tile: int, age: int, cols_total: int) -> pygame.Surface | None:
        if entry is None or entry.cover is None:
            return None
        fade = self.setting("fade")
        level = 0 if not fade else min(3, age * 4 // max(4, cols_total))
        key = (entry.id, tile, level, self.setting("rounded"))
        if key not in self._cache:
            img = pygame.transform.smoothscale(entry.cover, (tile, tile)).convert_alpha() \
                if pygame.display.get_surface() else pygame.transform.smoothscale(entry.cover, (tile, tile))
            if level:
                dark = pygame.Surface((tile, tile), pygame.SRCALPHA)
                dark.fill((0, 0, 0, 40 * level))
                img.blit(dark, (0, 0))
            if self.setting("rounded") == "round":
                mask = pygame.Surface((tile, tile), pygame.SRCALPHA)
                pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=max(3, tile // 14))
                out = pygame.Surface((tile, tile), pygame.SRCALPHA)
                out.blit(img, (0, 0))
                out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                img = out
            if len(self._cache) > 120:
                self._cache.clear()
            self._cache[key] = img
        return self._cache[key]

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        now = time.monotonic()
        items = HISTORY.items()
        if not self.setting("current") and items and frame.track is not None and \
                items[0].title == frame.track.title:
            items = items[1:]
        ids = [e.id for e in items]
        if HISTORY.version != self._seen:
            if self._seen >= 0 and ids and self._ids and ids[0] != self._ids[0]:
                self._slide_from = now           # new song in front → everything slides one place on
            self._seen, self._ids = HISTORY.version, ids
        rows, cols, tile, gap = self._grid()
        n = rows * cols
        t = _ease((now - self._slide_from) / SLIDE) if self._slide_from else 1.0
        self.fps = 30 if t < 1 else 2
        empty = _mix(self.palette.bottom, (0, 0, 0), 0.82)
        radius = max(3, tile // 14) if self.setting("rounded") == "round" else 0
        # Row by row, newest at the top left. When sliding, every tile comes from the left; the first one of a
        # row slides out at the end of the row above at the same time (clipped to the grid).
        step = tile + gap
        grid_w = cols * tile + (cols - 1) * gap
        ox = (self.w - grid_w) // 2
        off = (1 - t) * step
        surf.set_clip(pygame.Rect(ox, 0, grid_w, self.h))
        for i in range(n + 1):
            r, c = divmod(i, cols)
            entry = items[i] if i < len(items) else None
            img = self._tile(entry, tile, i, n)
            spots = []
            if i < n:
                spots.append((ox + c * step - off, r * step))
            if c == 0 and i > 0 and off > 0:
                spots.append((ox + cols * step - off, (r - 1) * step))
            for x, y in spots:
                if img is None:
                    pygame.draw.rect(surf, empty, (round(x), y, tile, tile), border_radius=radius)
                elif i == 0 and off > 0:            # the new song fades in
                    faded = img.copy()
                    faded.set_alpha(round(255 * t))
                    surf.blit(faded, (round(x), y))
                else:
                    surf.blit(img, (round(x), y))
        surf.set_clip(None)
        if not items and tile >= 60 and self.w >= 3 * tile:
            f = fonts.font(max(12, tile // 6), "Regular")
            msg = f.render(tr("Recognized songs appear here"), True, _mix(self.palette.top, (0, 0, 0), 0.5))
            if msg.get_width() < self.w - 20:
                surf.blit(msg, msg.get_rect(center=(self.w // 2, min(self.h, tile) // 2)))
