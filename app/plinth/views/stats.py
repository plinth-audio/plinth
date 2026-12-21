"""Widget "Listening stats": how much music played this week (or in the last 30 days).

On the left the listening time in large type, below it records and songs; in the middle one bar per day (today
highlighted); on the right the most played artists with covers. Listening time counts even without music
recognition, records/songs/artists only with it. Redrawn once per minute; in between draw() reports "unchanged".
Depending on the width, first the artists and then the bars are dropped.
"""
from __future__ import annotations

import time

import pygame

from .. import fonts
from ..analysis import Frame
from ..history import HISTORY
from ..listening import LOG
from ..palettes import Palette
from ..settings import Setting
from ..trackinfo import fit
from .base import View
from ..i18n import tr

WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]   # translated when drawn


def _dur(s: float) -> str:
    m = int(s // 60)
    h, m = divmod(m, 60)
    if h and m:
        return tr("{h} hr {m} min", h=h, m=m)
    if h:
        return tr("{h} hr", h=h)
    return tr("{m} min", m=m)


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class StatsWidget(View):
    id = "stats"
    name = "Listening stats"
    order = 60
    category = "lied"
    transparent = True
    calm = True                                   # fits the idle state
    min_size = (4, 2)
    default_size = (24, 6)
    fps = 2
    settings_schema = [
        Setting("span", "Period", "choice", "week", options=[("week", "This week"), ("30d", "Last 30 days")]),
        Setting("chart", "Bar per day", "bool", True),
        Setting("top", "Most played artists", "bool", True),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._key = None
        self._img = None
        self._done_on = None

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._key = None

    def settings_changed(self):
        self._key = None

    def activate(self):
        self._done_on = None

    def _cover_for(self, artist: str, size: int):
        for e in HISTORY.items():
            if e.cover is not None and e.artist == artist:
                return pygame.transform.smoothscale(e.cover, (size, size))
        return None

    def _render(self) -> pygame.Surface:
        span = self.setting("span")
        s = LOG.summary(span)
        surf = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        pal = self.palette
        text_c, dim_c, faint_c = (236, 236, 232), (150, 150, 146), (92, 92, 90)
        m = round(min(self.w, self.h) * 0.08)
        h = self.h - 2 * m
        show_top = self.setting("top") and self.w >= 1400 and s["top"]
        show_chart = self.setting("chart") and self.w >= 800
        left_w = round(self.w * (0.3 if show_chart else 1.0)) - m
        # ---- left: listening time ----
        label = tr("Music this week") if span == "week" else tr("Music in 30 days")
        lf = fonts.font(max(10, round(h * 0.085)), "Regular")
        big = fonts.font(max(14, round(h * 0.26)), "Light")
        total = _dur(s["total"])
        if big.size(total)[0] > left_w:
            big = fonts.font(max(14, round(h * 0.26 * left_w / big.size(total)[0])), "Light")
        y = m + round(h * 0.08)
        img = lf.render(label, True, dim_c)
        surf.blit(img, (m, y))
        y += img.get_height() + round(h * 0.02)
        img = big.render(total, True, text_c)
        surf.blit(img, (m, y))
        y += img.get_height() + round(h * 0.04)
        sub = (f"{s['albums']} {'record' if s['albums'] == 1 else 'records'} · "
               f"{s['songs']} {'song' if s['songs'] == 1 else 'songs'}") if s["songs"] else \
            ("Nothing heard yet" if not s["total"] else "Without music recognition: listening time only")
        img = lf.render(fit(sub, lf, left_w), True, dim_c)
        surf.blit(img, (m, y))
        # ---- middle: bar per day ----
        if show_chart:
            cx0 = m + left_w + m
            cx1 = self.w - m - (round(self.w * 0.27) if show_top else 0)
            n = len(s["seconds"])
            label_h = round(h * 0.12)
            top_y, base_y = m + round(h * 0.12), self.h - m - label_h
            slot = (cx1 - cx0) / n
            bw = max(2, round(slot * (0.56 if n <= 7 else 0.7)))
            mx = max(max(s["seconds"]), 1800.0)                     # scale at least 30 min
            df = fonts.font(max(9, round(h * 0.07)), "Regular")
            for i, (day, sec) in enumerate(zip(s["days"], s["seconds"])):
                x = round(cx0 + slot * i + (slot - bw) / 2)
                is_today = day == s["today"]
                future = day > s["today"]
                bh = round((base_y - top_y) * sec / mx)
                col = pal.peak if is_today else _mix(pal.top, (0, 0, 0), 0.35)
                track_c = _mix(pal.top, (0, 0, 0), 0.86)
                pygame.draw.rect(surf, track_c, (x, top_y, bw, base_y - top_y), border_radius=bw // 2)
                if bh > 0 and not future:
                    bh = max(bh, bw)
                    pygame.draw.rect(surf, col, (x, base_y - bh, bw, bh), border_radius=bw // 2)
                if n <= 7 or i % 5 == 0 or is_today:
                    lab = tr(WD[day.weekday()]) if n <= 7 else tr("{month}/{day}", day=day.day, month=day.month)
                    li = df.render(lab, True, text_c if is_today else faint_c)
                    surf.blit(li, li.get_rect(midtop=(x + bw // 2, base_y + round(h * 0.03))))
        # ---- right: most played ----
        if show_top:
            rx = self.w - m - round(self.w * 0.24)
            tf = fonts.font(max(9, round(h * 0.07)), "Regular")
            nf = fonts.font(max(10, round(h * 0.085)), "SemiBold")
            y = m + round(h * 0.08)
            img = tf.render(tr("Most played"), True, dim_c)
            surf.blit(img, (rx, y))
            y += img.get_height() + round(h * 0.05)
            row = round((self.h - m - y) / 3)
            cs = max(16, round(row * 0.78))
            for artist, count in s["top"]:
                cov = self._cover_for(artist, cs)
                if cov is not None:
                    surf.blit(cov, (rx, y))
                else:
                    pygame.draw.rect(surf, _mix(pal.top, (0, 0, 0), 0.8), (rx, y, cs, cs), border_radius=4)
                tx = rx + cs + round(cs * 0.25)
                maxw = self.w - m - tx
                a = nf.render(fit(artist, nf, maxw), True, text_c)
                c = tf.render(tr("1 song") if count == 1 else tr("{n} songs", n=count), True, dim_c)
                ty = y + (cs - a.get_height() - c.get_height()) // 2
                surf.blit(a, (tx, ty))
                surf.blit(c, (tx, ty + a.get_height()))
                y += row
        return surf

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        key = (int(time.time() // 60), LOG.version, HISTORY.version)
        if key != self._key or self._img is None:
            self._img, self._key = self._render(), key
            self._done_on = None
        if self._done_on is surf:
            return False
        self.clear(surf)
        surf.blit(self._img, (0, 0))
        self._done_on = surf
        return None
