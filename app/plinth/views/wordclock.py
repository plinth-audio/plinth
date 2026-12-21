"""Widget "Word clock": the time in words – "It’s just after half past ten" / "Es ist kurz nach halb elf".

Rounded to five minutes, in between "gleich …" (almost …) or "kurz nach …" (just after …). Regional choice:
"Viertel nach zehn" or "viertel elf" (both: quarter past ten). Only re-set when the minute changes (gently
cross-faded), otherwise draw() reports "unchanged". Speaks the stand's language (English or German); the German
word lists below are German on purpose.
"""
from __future__ import annotations

import datetime as dt_
import math
import time

import pygame

from .. import fonts
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext
from ..i18n import language

HOURS_EN = ["twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven"]
HOURS = ["zwölf", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf"]
FADE = 1.2


def _h(h: int, full: bool = False) -> str:
    name = HOURS[h % 12]
    return "ein" if full and name == "eins" else name


def phrase(t: dt_.datetime, quarter: str = "nach", fuzzy: bool = True) -> str:
    """The time in (German) words (without "Es ist")."""
    m = t.minute + t.second / 60 if not fuzzy else t.minute
    r = int(round(m / 5) * 5)
    diff = m - r
    h, n = t.hour, t.hour + 1
    base = {
        0: f"{_h(h, True)} Uhr",
        5: f"fünf nach {_h(h)}",
        10: f"zehn nach {_h(h)}",
        15: f"viertel {_h(n)}" if quarter == "viertel" else f"Viertel nach {_h(h)}",
        20: f"zwanzig nach {_h(h)}",
        25: f"fünf vor halb {_h(n)}",
        30: f"halb {_h(n)}",
        35: f"fünf nach halb {_h(n)}",
        40: f"zwanzig vor {_h(n)}",
        45: f"dreiviertel {_h(n)}" if quarter == "viertel" else f"Viertel vor {_h(n)}",
        50: f"zehn vor {_h(n)}",
        55: f"fünf vor {_h(n)}",
        60: f"{_h(n, True)} Uhr",
    }[r]
    if r in (0, 60) and diff:                       # "kurz nach zehn", "gleich elf" – without "Uhr"
        base = _h(h if r == 0 else n)
    if diff < 0:
        return "gleich " + base
    if diff > 0 and r in (0, 30, 60):
        return "kurz nach " + base
    return base


def phrase_en(t: dt_.datetime, fuzzy: bool = True) -> str:
    """The time in English words (without "It’s")."""
    m = t.minute + t.second / 60 if not fuzzy else t.minute
    r = int(round(m / 5) * 5)
    diff = m - r
    h, n = HOURS_EN[t.hour % 12], HOURS_EN[(t.hour + 1) % 12]
    base = {
        0: f"{h} o’clock", 5: f"five past {h}", 10: f"ten past {h}", 15: f"quarter past {h}",
        20: f"twenty past {h}", 25: f"twenty-five past {h}", 30: f"half past {h}", 35: f"twenty-five to {n}",
        40: f"twenty to {n}", 45: f"quarter to {n}", 50: f"ten to {n}", 55: f"five to {n}", 60: f"{n} o’clock",
    }[r]
    if r in (0, 60) and diff:                       # "just after ten", "almost eleven" – without "o’clock"
        base = h if r == 0 else n
    if diff < 0:
        return "almost " + base
    if diff > 0 and r in (0, 30, 60):
        return "just after " + base
    return base


class WordClockView(View):
    id = "wordclock"
    transparent = True
    calm = True                                   # fits the idle state
    name = "Word clock"
    order = 92
    category = "sonstiges"
    min_size = (4, 1)
    default_size = (16, 4)
    fps = 2
    settings_schema = [
        Setting("quarter", "Quarter hour (German)", "choice", "nach",
                options=[("nach", "Viertel nach zehn"), ("viertel", "viertel elf")]),
        Setting("prefix", "\"It’s\" in front", "bool", True),
        Setting("align", "Alignment", "choice", "center",
                options=[("left", "Left"), ("center", "Centre"), ("right", "Right")]),
        Setting("brightness", "Brightness", "range", 85, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext, now=dt_.datetime.now):
        super().__init__(ctx)
        self.now = now
        self._key = None
        self._img: pygame.Surface | None = None
        self._old: pygame.Surface | None = None
        self._fade_t0 = 0.0
        self._done_on = None
        self.set_palette(ctx.palette)

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._key = None

    def settings_changed(self):
        self._key = None

    def activate(self):
        self._done_on = None
        self._old = None

    def _render(self, t: dt_.datetime) -> pygame.Surface:
        light = self.setting("brightness") / 100
        main_c = tuple(round(c * light) for c in self.palette.top)
        pre_c = tuple(round(c * light * 0.55) for c in self.palette.top)
        german = language() == "de"
        text = phrase(t, self.setting("quarter")) if german else phrase_en(t)
        text = text[0].upper() + text[1:] if not self.setting("prefix") else text
        pre = ("Es ist" if german else "It’s") if self.setting("prefix") else ""
        surf = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        margin = round(min(self.w, self.h) * 0.08)
        avail_w = self.w - 2 * margin
        # two lines if high enough: "It’s" small, the time large
        two = pre and self.h >= 160
        size = round(self.h * (0.42 if two else 0.5))
        f = fonts.font(max(10, size), "Light")
        if f.size(text if two or not pre else f"{pre} {text}")[0] > avail_w:
            size = max(10, round(size * avail_w / f.size(text if two or not pre else f"{pre} {text}")[0]))
            f = fonts.font(size, "Light")
        lines = []
        if two:
            pf = fonts.font(max(10, round(size * 0.36)), "Regular")
            lines.append(pf.render(pre, True, pre_c))
            lines.append(f.render(text, True, main_c))
        else:
            lines.append(f.render(f"{pre} {text}" if pre else text, True, main_c))
        gap = round(size * 0.05)
        total = sum(i.get_height() for i in lines) + gap * (len(lines) - 1)
        # burn-in protection: circles slowly (one round per hour)
        a = 2 * math.pi * t.minute / 60
        r = min(8, self.h // 40)
        ox, oy = round(r * math.cos(a)), round(r * math.sin(a))
        y = (self.h - total) // 2 + oy
        align = self.setting("align")
        for img in lines:
            if align == "left":
                x = margin
            elif align == "right":
                x = self.w - margin - img.get_width()
            else:
                x = (self.w - img.get_width()) // 2
            surf.blit(img, (x + ox, y))
            y += img.get_height() + gap
        return surf

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        t = self.now()
        key = (t.hour, t.minute)
        if key != self._key:
            new = self._render(t)
            if self._img is not None and self._key is not None:
                self._old, self._fade_t0 = self._img, time.monotonic()
            self._img, self._key = new, key
            self._done_on = None
        p = 1.0
        if self._old is not None:
            p = min(1.0, (time.monotonic() - self._fade_t0) / FADE)
        if p >= 1.0 and self._old is None and self._done_on is surf:
            return False
        self.clear(surf)
        if p < 1.0:
            k = p * p * (3 - 2 * p)
            self._old.set_alpha(round(255 * (1 - k)))
            surf.blit(self._old, (0, 0))
            self._img.set_alpha(round(255 * k))
            surf.blit(self._img, (0, 0))
            self.fps = 20
        else:
            self._old = None
            self._img.set_alpha(255)
            surf.blit(self._img, (0, 0))
            self.fps = 2
        self._done_on = None if p < 1.0 else surf
        return None
