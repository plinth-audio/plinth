"""Widget "Beat and tempo": pulses with the beat and shows the BPM.

The estimate comes from `beat.TRACKER` (own thread, only computes while this widget is visible).
Between two estimates the next beat is predicted, so it stays smoothly in time.
Without a reliable tempo (silence, conversation, free-form music) it calms down and shows "–".

Stile:
- **Ring:** a ring that lights up and grows on every beat, the number in the middle.
- **Dots:** four dots that light up in turn (1-2-3-4 from the moment of detection; not necessarily the "1"
  of the bar), the number next to them.
- **Flash:** the whole area brightens with the beat, without text – good as a layer with "lighten".
"""
from __future__ import annotations

import time

import pygame

from .. import beat
from ..analysis import Frame
from .. import fonts
from ..settings import Setting
from .base import View


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class BeatWidget(View):
    id = "beat"
    name = "Beat and tempo"
    order = 47
    category = "klang"
    transparent = True
    auto_add = False
    default_palette = "cover"
    min_size = (1, 1)
    default_size = (4, 2)
    settings_schema = [
        Setting("style", "Style", "choice", "ring",
                options=[("ring", "Ring"), ("dots", "Dots"), ("flash", "Flash")]),
        Setting("bpm", "Show BPM", "bool", True, visible_if={"style": ["ring", "dots"]}),
        Setting("strength", "Strength", "range", 70, min=10, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._text: tuple | None = None
        self._shown = 0.0           # smoothly followed visibility (0 = no tempo)

    def _font(self, size: int) -> pygame.font.Font:
        return fonts.font(size, "SemiBold")

    def _label(self, text: str, size: int, color) -> pygame.Surface:
        key = (text, size, color)
        if self._text is None or self._text[0] != key:
            self._text = (key, self._font(size).render(text, True, color))
        return self._text[1]

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        st = beat.TRACKER.state()
        now = time.monotonic()
        sure = st.bpm > 0 and not frame.silent
        self._shown += ((1.0 if sure else 0.0) - self._shown) * min(1.0, dt * 3)
        strength = self.setting("strength") / 100
        p = st.pulse(now) * strength if sure else 0.0
        style = self.setting("style")
        hot, base = self.palette.peak, self.palette.top
        dim = _mix(self.palette.bottom, (0, 0, 0), 0.5)

        if style == "flash":
            a = round(255 * p * 0.85)
            if a > 2:
                surf.fill((*base, a))
            return

        show_bpm = self.setting("bpm")
        text = f"{st.bpm:.0f}" if sure else "–"
        if style == "ring":
            cx, cy = self.w // 2, self.h // 2
            r0 = min(self.w, self.h) * 0.42
            r = r0 * (0.86 + 0.14 * p)
            width = max(2, round(r0 * (0.06 + 0.06 * p)))
            col = _mix(dim, _mix(base, hot, p), max(p, 0.35 * self._shown))
            pygame.draw.circle(surf, col, (cx, cy), round(r), width)
            if show_bpm:
                size = max(10, round(r0 * 0.62))
                num = self._label(text, size, base if sure else dim)
                surf.blit(num, num.get_rect(center=(cx, cy - size * 0.12)))
                small = self._font(max(8, size // 3)).render("BPM", True, dim)
                surf.blit(small, small.get_rect(center=(cx, cy + size * 0.55)))
            return

        # dots
        _, k = st.phase(now)
        n = 4
        text_w = 0
        size = max(10, round(self.h * 0.42))
        if show_bpm:
            num = self._label(text, size, base if sure else dim)
            text_w = max(num.get_width(), self._font(size).size("000")[0]) + size // 2
        area_w = self.w - text_w
        dot = min(self.h * 0.32, area_w / (n * 2.2))
        gap = (area_w - n * 2 * dot) / (n + 1)
        for i in range(n):
            x = gap + dot + i * (2 * dot + gap)
            on = sure and (k % n) == i
            v = p if on else 0.0
            col = _mix(dim, hot if i == 0 else base, max(v, 0.18 * self._shown))
            pygame.draw.circle(surf, col, (round(x), self.h // 2), round(dot * (0.8 + 0.2 * v)))
        if show_bpm:
            surf.blit(num, num.get_rect(midleft=(area_w + size // 6, self.h // 2 - size * 0.08)))
