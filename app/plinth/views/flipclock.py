"""Widget "Flip clock": retro clock with flip leaves (hours | minutes), optionally in a coloured case.

Frugal for the Pi: the case and leaves are only rebuilt when the minute changes. In between
draw() reports "unchanged" (False). Only while flipping (≈ 0.6 s) does the widget run at 30 fps; then
only the two half leaves are squashed (simple scale, no smoothing).
"""
from __future__ import annotations

import datetime as dt_
import math

import pygame

from .. import fonts
from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext
from .fill import rgba

FLIP = 0.6          # duration of the flip (s); in the first half the old top leaf falls, in the second the new bottom leaf

STYLES = {          # leaf top, leaf bottom, digits, window
    "dark": ((44, 44, 46), (36, 36, 38), (236, 236, 232), (14, 14, 15)),
    "light": ((236, 234, 228), (224, 222, 216), (30, 30, 32), (40, 40, 42)),
}


def _shade(c, f):
    return tuple(max(0, min(255, round(v * f))) for v in c)


class FlipClockView(View):
    id = "flipclock"
    transparent = True
    calm = True                                   # fits the idle state
    name = "Flip clock"
    order = 91
    category = "sonstiges"
    min_size = (4, 2)
    default_size = (12, 6)
    fps = 2
    settings_schema = [
        Setting("format", "Time format", "choice", "24", options=[("24", "24 hours"), ("12", "12 hours")]),
        Setting("style", "Leaves", "choice", "dark", options=[("dark", "Dark"), ("light", "Light")]),
        Setting("case", "Case", "bool", True),
        Setting("case_color", "Case colour", "color", {"color": "#E2724F", "alpha": 100},
                visible_if={"case": True}),
        Setting("dot", "Dot between hours and minutes", "bool", True),
        Setting("flip", "Flip", "bool", True),
    ]

    def __init__(self, ctx: ViewContext, now=dt_.datetime.now):
        super().__init__(ctx)
        self.now = now
        self._key = None
        self._texts = ("", "")
        self._cards: list[pygame.Surface] = []
        self._old_cards: list[pygame.Surface] | None = None
        self._flip_t = 0.0
        self._done_on = None
        self.set_palette(ctx.palette)

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._key = None

    def settings_changed(self):
        self._key = None

    def activate(self):
        self._done_on = None
        self._old_cards = None

    # ---------- building ----------
    def _geometry(self, t: dt_.datetime):
        case = self.setting("case")
        if case:
            ch = self.h * 0.92
            cw = min(self.w * 0.96, ch * 2.05)
            ch = min(ch, cw / 1.75)
            margin = ch * 0.1
            win = pygame.Rect(0, 0, round(cw - 2 * margin), round(ch - 2 * margin))
        else:
            wh = self.h * 0.92
            ww = min(self.w * 0.96, wh * 2.15)
            wh = min(wh, ww / 1.9)
            cw, ch, margin = ww, wh, 0
            win = pygame.Rect(0, 0, round(ww), round(wh))
        # burn-in protection: everything circles slowly (one round per hour, a few pixels)
        a = 2 * math.pi * t.minute / 60
        r = min(6, self.h // 60)
        cx, cy = self.w / 2 + r * math.cos(a), self.h / 2 + r * math.sin(a)
        case_rect = pygame.Rect(0, 0, round(cw), round(ch))
        case_rect.center = (round(cx), round(cy))
        win.center = case_rect.center
        pad = max(2, round(win.h * 0.035))
        gap = max(2, round(win.h * 0.03))
        card_w = (win.w - 2 * pad - gap) // 2
        card_h = win.h - 2 * pad
        cards = [pygame.Rect(win.x + pad, win.y + pad, card_w, card_h),
                 pygame.Rect(win.x + pad + card_w + gap, win.y + pad, card_w, card_h)]
        return case_rect if case else None, win, cards

    def _texts_for(self, t: dt_.datetime):
        if self.setting("format") == "12":
            return t.strftime("%I").lstrip("0") or "12", t.strftime("%M"), ("AM" if t.hour < 12 else "PM")
        return t.strftime("%H"), t.strftime("%M"), None

    def _card(self, size, text: str, style, ampm=None, dot=False) -> pygame.Surface:
        top_c, bot_c, digit_c, _ = STYLES[style]
        w, h = size
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        rad = max(2, round(h * 0.035))
        pygame.draw.rect(s, bot_c, (0, 0, w, h), border_radius=rad)
        pygame.draw.rect(s, top_c, (0, 0, w, h // 2), border_top_left_radius=rad, border_top_right_radius=rad)
        f = fonts.font(max(10, round(h * 0.8)), "Medium")
        img = f.render(text, True, digit_c)
        if img.get_width() > w * 0.92:
            f = fonts.font(max(10, round(h * 0.8 * w * 0.92 / img.get_width())), "Medium")
            img = f.render(text, True, digit_c)
        # digits optically centred: centre the visible pixels, not the line height
        bb = img.get_bounding_rect()
        s.blit(img, (w // 2 - bb.centerx, h // 2 - bb.centery))
        if ampm:
            lf = fonts.font(max(8, round(h * 0.09)), "SemiBold")
            li = lf.render(ampm, True, digit_c)
            s.blit(li, (round(w * 0.05), round(h * 0.93) - li.get_height()))
        if dot:
            r = max(2, round(h * 0.035))
            pygame.draw.circle(s, digit_c, (w - r - round(w * 0.04), round(h * 0.82)), r)
        # gap and hinges at the sides
        line = max(1, round(h * 0.008))
        gap_c = _shade(bot_c, 0.35)
        s.fill(gap_c, (0, h // 2 - line, w, 2 * line))
        hw, hh = max(2, round(w * 0.025)), max(3, round(h * 0.12))
        hinge_c = (96, 96, 98) if style == "dark" else (150, 150, 150)
        for x in (0, w - hw):
            s.fill(hinge_c, (x, h // 2 - hh // 2, hw, hh))
        return s

    def _build(self, t: dt_.datetime):
        style = self.setting("style")
        case_rect, win, cards = self._geometry(t)
        base = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        if case_rect is not None:
            r, g, b, a = rgba(self.setting("case_color"), self.palette)
            col = (round(r * 255), round(g * 255), round(b * 255))
            alpha = round(a * 255)
            rad = round(case_rect.h * 0.16)
            pygame.draw.rect(base, (*_shade(col, 0.72), alpha), case_rect, border_radius=rad)     # bottom edge
            body = case_rect.inflate(0, -max(2, case_rect.h // 40)).move(0, -max(1, case_rect.h // 80))
            pygame.draw.rect(base, (*col, alpha), body, border_radius=rad)
            hi = body.inflate(-rad, 0)
            hi.h = max(1, case_rect.h // 60)
            hi.y = body.y + max(1, case_rect.h // 70)
            pygame.draw.rect(base, (*_shade(col, 1.12), alpha), hi, border_radius=hi.h)          # highlight at the top
            # clear window: bright rim around the window
            glass = win.inflate(round(win.h * 0.06), round(win.h * 0.06))
            pygame.draw.rect(base, (*_shade(col, 1.18), alpha), glass, width=max(1, win.h // 120),
                             border_radius=round(win.h * 0.07))
        pygame.draw.rect(base, STYLES[style][3], win, border_radius=round(win.h * 0.05))
        hours, minutes, ampm = self._texts_for(t)
        dot = self.setting("dot")
        new_cards = [self._card(cards[0].size, hours, style, ampm, dot), self._card(cards[1].size, minutes, style)]
        # stops at the top (small metal tongues, like on real flip clocks)
        tri_w, tri_h = max(3, round(win.h * 0.05)), max(4, round(win.h * 0.09))
        notches = []
        for c in cards:
            x = c.x + round(c.w * 0.45)
            notches.append([(x - tri_w // 2, c.y), (x + tri_w // 2, c.y), (x, c.y + tri_h)])
        return base, cards, new_cards, notches, (hours, minutes)

    # ---------- drawing ----------
    def _draw_flip(self, surf, rect, old, new, p):
        """p 0 … 1: in the first half the old top leaf falls, in the second the new bottom leaf flips down."""
        w, h = rect.size
        half = h // 2
        surf.blit(new, rect.topleft, (0, 0, w, half))                 # the new top leaf is already behind it
        surf.blit(old, (rect.x, rect.y + half), (0, half, w, h - half))  # the old bottom leaf stays until the end
        if p < 0.5:
            k = math.cos(p * math.pi)                                  # 1 → 0
            fh = max(1, round(half * k))
            top = pygame.transform.scale(old.subsurface((0, 0, w, half)), (w, fh))
            surf.blit(top, (rect.x, rect.y + half - fh))
            shade = round(45 * (1 - k))
            if shade:
                surf.fill((shade, shade, shade, 0), (rect.x, rect.y + half - fh, w, fh), pygame.BLEND_RGBA_SUB)
        else:
            k = -math.cos(p * math.pi)                                 # 0 → 1
            fh = max(1, round((h - half) * k))
            bot = pygame.transform.scale(new.subsurface((0, half, w, h - half)), (w, fh))
            surf.blit(bot, (rect.x, rect.y + half))
            shade = round(35 * (1 - k))
            if shade:
                surf.fill((shade, shade, shade, 0), (rect.x, rect.y + half, w, fh), pygame.BLEND_RGBA_SUB)

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        t = self.now()
        key = (t.year, t.month, t.day, t.hour, t.minute)
        if key != self._key:
            old_cards, old_texts = self._cards, self._texts
            self._base, self._rects, self._cards, self._notches, self._texts = self._build(t)
            same_shape = old_cards and [c.get_size() for c in old_cards] == [c.get_size() for c in self._cards]
            # only flip on a real minute change (not after a settings or colour change)
            if self._key is not None and self.setting("flip") and same_shape and old_texts != self._texts:
                self._old_cards = [old if a != b else None
                                   for old, a, b in zip(old_cards, old_texts, self._texts)]
                self._flip_t = 0.0
            self._key = key
            self._done_on = None
        animating = self._old_cards is not None
        if not animating and self._done_on is surf:
            return False
        p = min(1.0, (self._flip_t + min(dt, 0.1)) / FLIP) if animating else 1.0
        if animating:
            self._flip_t += min(dt, 0.1)
        notch_c = (205, 205, 208)
        if self._done_on is surf:
            # the surface already has the still image: only redraw the flipping leaves (saves ≈ 2/3 on the Pi)
            for i, (rect, card) in enumerate(zip(self._rects, self._cards)):
                old = self._old_cards[i]
                if old is None:
                    continue
                surf.fill((0, 0, 0, 0), rect)
                surf.blit(self._base, rect, rect)
                if p < 1.0:
                    self._draw_flip(surf, rect, old, card, p)
                else:
                    surf.blit(card, rect.topleft)
                pygame.draw.polygon(surf, notch_c, self._notches[i])
        else:
            self.clear(surf)
            surf.blit(self._base, (0, 0))
            for i, (rect, card) in enumerate(zip(self._rects, self._cards)):
                old = self._old_cards[i] if animating else None
                if old is not None and p < 1.0:
                    self._draw_flip(surf, rect, old, card, p)
                else:
                    surf.blit(card, rect.topleft)
            for tri in self._notches:
                pygame.draw.polygon(surf, notch_c, tri)
        if animating and p >= 1.0:
            self._old_cards = None
            animating = False
        self.fps = 30 if animating else 2
        self._done_on = surf
