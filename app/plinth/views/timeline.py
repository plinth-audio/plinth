"""Widget "Song history": a loudness landscape, similar to a waveform overview.

- **With a recognized song** (can be switched off): from the start to the end of the song. The part heard is bright,
  a fine marker shows the position now, the rest of the song is only hinted at as a line (it hasn't been heard yet).
  Without a known length the area reaches to 4 minutes or up to now.
- **Without a song:** the last 1, 2 or 5 minutes, newest on the right; pauses between songs are easy to see.

The values come from `loudness.LOG` (the main loop always collects them, even when the widget is not visible).
Level scaled automatically (loudest spot in the picture = full height). Frugal: at most 8 frames per second,
a few hundred rectangles or one polygon.
"""
from __future__ import annotations

import time

import numpy as np
import pygame

from .. import loudness
from ..analysis import Frame
from ..settings import Setting
from .base import View

FLOOR = -62.0          # dB: below = silent
RANGE = 30.0           # dB: this far below the loudest spot is still visible (shows quiet/loud parts)


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class TimelineWidget(View):
    id = "timeline"
    name = "Song history"
    order = 40
    category = "klang"
    transparent = True
    auto_add = False
    default_palette = "cover"
    min_size = (3, 1)
    default_size = (24, 1)
    fps = 8
    settings_schema = [
        Setting("song", "With song: whole song", "bool", True,
                help="From the start to the end of the song, with the position now. Off: always the last minutes."),
        Setting("span", "Time span without song", "choice", "120",
                options=[("60", "1 min"), ("120", "2 min"), ("300", "5 min")]),
        Setting("style", "Style", "choice", "bars", options=[("bars", "Bars"), ("area", "Area")]),
        Setting("mirror", "Mirrored", "bool", True, help="From the middle up and down."),
    ]

    def _range(self, track, now: float) -> tuple[float, float, float | None]:
        """(start, end, position now or None) in monotonic time."""
        if track is not None and self.setting("song"):
            pos, dur = track.progress(now)
            start = now - pos
            end = start + (dur if dur > 0 else max(240.0, pos + 20))
            return start, end, now
        span = float(self.setting("span"))
        return now - span, now, None

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        now = time.monotonic()
        start, end, head = self._range(frame.track, now)
        bars = self.setting("style") == "bars"
        unit = max(3, min(8, round(self.h / 12))) if bars else 2       # column width in px
        n = max(2, self.w // unit)
        db = loudness.LOG.window(start, end, n)
        known = ~np.isnan(db)
        top = float(np.nanmax(db)) if known.any() else -20.0
        top = max(top, FLOOR + RANGE)                                    # don't inflate quiet rooms
        low = top - RANGE
        v = np.where(known, np.clip((np.nan_to_num(db, nan=FLOOR) - low) / RANGE, 0, 1), 0) ** 1.2

        mirror = self.setting("mirror")
        base = self.h / 2 if mirror else self.h - 1
        amp = (self.h / 2 - 1) if mirror else self.h - 2
        hot = self.palette.top
        dim = _mix(self.palette.bottom, (0, 0, 0), 0.25)
        future = _mix(self.palette.top, (0, 0, 0), 0.6)
        head_col = None if head is None else int((head - start) / (end - start) * n)

        if bars:
            bw = max(1, unit - max(1, unit // 3))
            for i in range(n):
                x = i * unit
                if head_col is not None and i > head_col:                 # not heard yet: only hinted at
                    pygame.draw.rect(surf, future, (x, round(base) - 1, bw, 2))
                    continue
                if not known[i]:
                    continue
                hh = max(1, round(v[i] * amp))
                col = hot if head_col is None or i >= head_col - 1 else dim if v[i] < 0.02 else hot
                if mirror:
                    pygame.draw.rect(surf, col, (x, round(base - hh), bw, 2 * hh))
                else:
                    pygame.draw.rect(surf, col, (x, round(base - hh) + 1, bw, hh))
        else:
            last = n if head_col is None else min(n, head_col + 1)
            xs = np.arange(last) * unit
            ys = v[:last] * amp
            if last >= 2:
                upper = list(zip(xs.tolist(), (base - ys).tolist()))
                lower = list(zip(xs[::-1].tolist(), (base + ys[::-1]).tolist())) if mirror else \
                    [(float(xs[-1]), base), (0.0, base)]
                pygame.draw.polygon(surf, hot, upper + lower)
            if head_col is not None and last < n:
                pygame.draw.line(surf, future, (last * unit, round(base)), (self.w, round(base)), 2)

        if head_col is not None:                                          # position now
            x = min(self.w - 2, head_col * unit + unit)
            pygame.draw.rect(surf, self.palette.peak, (x, 0, 2, self.h))
