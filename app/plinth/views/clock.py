"""Widget "Clock": a calm, large time with the date. Also serves as the idle view in silence.

Only re-rendered when the minute changes, and runs at a low frame rate (fps).
The position moves slightly every minute so that nothing burns into the panel.
"""
from __future__ import annotations

import datetime as dt_
import math

import pygame

from .. import fonts
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from ..trackinfo import fit
from .base import View, ViewContext
from ..i18n import tr

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def _dim(c, f):
    return tuple(int(v * f) for v in c)


class ClockView(View):
    id = "clock"                 # also used as the idle view in silence
    transparent = True
    calm = True                                   # fits the idle state
    name = "Clock"
    order = 90
    category = "sonstiges"
    min_size = (3, 2)
    default_size = (8, 6)
    fps = 2                      # calm view: the main loop may run slower
    settings_schema = [
        Setting("format", "Time format", "choice", "24", options=[("24", "24 hours"), ("12", "12 hours")]),
        Setting("date", "Show date", "bool", True),
        Setting("align", "Alignment", "choice", "center",
                options=[("left", "Left"), ("center", "Centre"), ("right", "Right")]),
        Setting("valign", "Vertical", "choice", "middle",
                options=[("top", "Top"), ("middle", "Middle"), ("bottom", "Bottom")]),
        Setting("brightness", "Brightness", "range", 80, min=20, max=100, step=5, unit="%"),
    ]

    def __init__(self, ctx: ViewContext, now=dt_.datetime.now):
        super().__init__(ctx)
        self.now = now
        self._key = None
        self._img: pygame.Surface | None = None
        self.set_palette(ctx.palette)

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._key = None

    def settings_changed(self):
        self._key = None

    def _render(self, t: dt_.datetime) -> pygame.Surface:
        surf = pygame.Surface((self.w, self.h), pygame.SRCALPHA)   # transparent: layers below show through
        light = self.setting("brightness") / 100
        text = t.strftime("%H:%M") if self.setting("format") == "24" else t.strftime("%I:%M").lstrip("0")
        # size from the area: 300 px on the whole display, correspondingly smaller in small widgets
        show_date = bool(self.setting("date"))
        size = int(min(300, self.h * (0.62 if show_date else 0.8), self.w * 0.34))
        time_img = fonts.font(size, "Light").render(text, True, _dim(self.palette.top, light))
        if time_img.get_width() > self.w * 0.92:        # 12 h format or similar wider than expected
            size = int(size * self.w * 0.92 / time_img.get_width())
            time_img = fonts.font(size, "Light").render(text, True, _dim(self.palette.top, light))
        # only the drawn digits: otherwise "Left" would be indented because of the font's spacing and the date
        # would hang far below the time (room for descenders)
        time_img = time_img.subsurface(time_img.get_bounding_rect()).copy()
        date_txt = tr("{weekday}, {day} {month}", weekday=tr(WEEKDAYS[t.weekday()]), day=t.day,
                          month=tr(MONTHS[t.month - 1]))
        date_f = fonts.font(max(11, int(size * 0.147)), "Regular")
        date_img = date_f.render(fit(date_txt, date_f, int(self.w * 0.92)), True,
                                 _dim(self.palette.bottom, min(1.0, light + 0.1)))
        if not show_date:
            date_img = pygame.Surface((1, 0))

        # burn-in protection: the position circles slowly (one round per hour, ±10 px)
        a = 2 * math.pi * t.minute / 60
        r = min(10, self.h // 40)
        ox, oy = round(r * math.cos(a)), round(r * math.sin(a))

        gap = max(3, size // 9)
        total_h = time_img.get_height() + gap + date_img.get_height()
        m = max(4, round(min(self.w, self.h) * 0.06)) + r       # margin, so that the circling doesn't cut off
        valign = self.setting("valign")
        top = m if valign == "top" else self.h - m - total_h if valign == "bottom" else (self.h - total_h) // 2
        top += oy
        align = self.setting("align")
        anchor = {"left": "topleft", "right": "topright"}.get(align, "midtop")
        x = m if align == "left" else self.w - m if align == "right" else self.w // 2
        x += ox
        for img, y in ((time_img, top), (date_img, top + time_img.get_height() + gap)):
            surf.blit(img, img.get_rect(**{anchor: (x, y)}))
        return surf

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        t = self.now()
        key = (t.year, t.month, t.day, t.hour, t.minute)
        if key != self._key or self._img is None:
            self._img = self._render(t)
            self._key = key
        self.clear(surf)
        surf.blit(self._img, (0, 0))
