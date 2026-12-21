"""Widget "Notification": floats above the other widgets and is only visible while it reports something –
new song, microphone off, microphone on (or the preview from the web interface).

The box in the grid determines where it appears; within it, it is placed according to "Alignment" and "Entry".
The image of every message is prepared once, per frame only moved or cross-faded. Without a message the
widget draws nothing and does not slow down the layout's frame rate (`showing`).
"""
from __future__ import annotations

import time

import pygame

from .. import events, fonts
from ..analysis import Frame
from ..discogs import COLLECTION
from ..settings import Setting
from ..trackinfo import WHITE, _mix, collection_line, fit, placeholder_cover, rounded
from .base import View, ViewContext
from ..i18n import tr

IN, OUT = 0.35, 0.35        # s fade in and out
DARK = (28, 28, 30)
LIGHT = (245, 245, 247)
RED = (192, 57, 43)
GREEN = (46, 150, 84)

_MIC_TEXT = {
    events.MIC_OFF: ("Microphone off", "Button on the left"),
    events.MIC_ON: ("Microphone on", "The stand is listening again"),
}


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _mic_icon(size: int, off: bool, color=WHITE) -> pygame.Surface:
    """Microphone icon (crossed out when off)."""
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    lw = max(2, size // 14)
    cw, ch = size * 0.32, size * 0.5
    body = pygame.Rect(0, 0, int(cw), int(ch))
    body.centerx, body.top = size // 2, int(size * 0.1)
    pygame.draw.rect(s, color, body, lw, border_radius=int(cw / 2))
    arc = pygame.Rect(0, 0, int(size * 0.56), int(size * 0.56))
    arc.centerx, arc.bottom = size // 2, int(size * 0.74)
    pygame.draw.arc(s, color, arc, 3.3, 6.12, lw)
    pygame.draw.line(s, color, (size // 2, arc.bottom), (size // 2, int(size * 0.9)), lw)
    if off:
        pygame.draw.line(s, color, (int(size * 0.18), int(size * 0.12)), (int(size * 0.82), int(size * 0.88)), lw + 1)
    return s


class NotifyWidget(View):
    id = "notify"
    name = "Notification"
    order = 90
    category = "sonstiges"
    floating = True                     # may lie on top of other widgets
    uses_palette = False                # colours via "Background", not via the palette
    min_size = (4, 1)
    default_size = (24, 2)
    default_palette = "cover"
    auto_add = False
    settings_schema = [
        Setting("on_track", "On a new song", "bool", True),
        Setting("on_mic_off", "On microphone off", "bool", True),
        Setting("on_mic_on", "On microphone on", "bool", False),
        Setting("style", "Style", "choice", "pill",
                options=[("pill", "Pill"), ("card", "Card"), ("bar", "Bar")],
                help="Pill: small and round. Card: larger cover. Bar: across the whole width of the box."),
        Setting("entry", "Entry", "choice", "top",
                options=[("top", "From the top"), ("bottom", "From the bottom"), ("fade", "Fade")]),
        Setting("align", "Alignment", "choice", "center",
                options=[("left", "Left"), ("center", "Centre"), ("right", "Right")]),
        Setting("seconds", "Duration", "choice", "6",
                options=[("4", "4 s"), ("6", "6 s"), ("10", "10 s"), ("15", "15 s")]),
        Setting("show_cover", "Cover", "bool", True),
        Setting("show_artist", "Artist", "bool", True),
        Setting("show_album", "Album", "bool", False),
        Setting("show_year", "Year", "bool", False),
        Setting("show_collection", "\"From your collection\"", "bool", True,
                help="When the song is on a record from your Discogs collection."),
        Setting("background", "Background", "choice", "dark",
                options=[("dark", "Dark"), ("tint", "Cover colour"), ("light", "Light")]),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._seen = 0                   # highest event number seen
        self._img: pygame.Surface | None = None
        self._start = 0.0
        self._event: events.Event | None = None
        self.showing = False
        self.fps = None

    # ---------- events ----------
    def _wants(self, ev: events.Event) -> bool:
        return {events.TRACK: self.setting("on_track"), events.MIC_OFF: self.setting("on_mic_off"),
                events.MIC_ON: self.setting("on_mic_on"), events.PREVIEW: True}.get(ev.kind, False)

    def settings_changed(self):
        if self._event is not None:      # a running message right away in the new look
            self._img = self._build(self._event)

    def set_palette(self, palette):
        self.palette = palette

    def _content_kind(self, ev: events.Event) -> str:
        if ev.kind != events.PREVIEW:
            return ev.kind
        if self.setting("on_track"):
            return events.TRACK
        return events.MIC_ON if self.setting("on_mic_on") and not self.setting("on_mic_off") else events.MIC_OFF

    # ---------- image of a message ----------
    def _colors(self, track, kind):
        """(background, text, dimmed text, accent for the icon)."""
        bg_opt = self.setting("background")
        if bg_opt == "light":
            bg, text, sub = LIGHT, (29, 29, 31), (110, 110, 115)
        else:
            bg = DARK
            if bg_opt == "tint" and track is not None and getattr(track, "colors", None) is not None:
                bg = _mix((0, 0, 0), track.colors.bottom, 0.5)
            text, sub = WHITE, _mix(WHITE, bg, 0.35)
        accent = RED if kind == events.MIC_OFF else GREEN
        return bg, text, sub, accent

    def _lines(self, track, kind, sizes, width) -> list[pygame.Surface]:
        _, text, sub, accent = self._colors(track, kind)
        style = self.setting("style")
        if style == "bar" and kind != events.TRACK:      # coloured bar: white text
            text, sub = WHITE, _mix(WHITE, accent, 0.25)
        out: list[pygame.Surface] = []
        if kind == events.TRACK:
            title_f = fonts.font(sizes[0], "Bold" if style == "card" else "SemiBold")
            out.append(title_f.render(fit(track.title, title_f, width), True, text))
            artist = track.artist if self.setting("show_artist") else ""
            extra = " · ".join(x for x, on in ((track.album, self.setting("show_album")),
                                               (track.year, self.setting("show_year"))) if x and on)
            if style == "card":
                rows = [(artist, sizes[1], sub), (extra, sizes[2], _mix(sub, (128, 128, 128), 0.3))]
            else:
                rows = [(" · ".join(x for x in (artist, extra) if x), sizes[1], sub)]
            for txt, size, col in rows:
                if txt:
                    f = fonts.font(size)
                    out.append(f.render(fit(txt, f, width), True, col))
            rec = COLLECTION.match_track(track) if self.setting("show_collection") else None
            if rec is not None:
                out.append(collection_line(rec, fonts.font(sizes[2] if style == "card" else sizes[1]),
                                           _mix(sub, (128, 128, 128), 0.2), width))
        else:
            title, hint = (tr(x) for x in _MIC_TEXT[kind])
            title_f = fonts.font(sizes[0], "SemiBold")
            out.append(title_f.render(title, True, text))
            f = fonts.font(sizes[1])
            out.append(f.render(fit(hint, f, width), True, sub))
        return out

    def _picture(self, track, kind, side: int, radius: int, accent) -> pygame.Surface:
        if kind != events.TRACK:
            s = pygame.Surface((side, side), pygame.SRCALPHA)
            pygame.draw.rect(s, accent, (0, 0, side, side), border_radius=radius)
            icon = _mic_icon(int(side * 0.62), kind == events.MIC_OFF)
            s.blit(icon, icon.get_rect(center=(side // 2, side // 2)))
            return s
        cover = track.cover if getattr(track, "cover", None) is not None else placeholder_cover(
            256, getattr(track, "colors", None))
        return rounded(pygame.transform.smoothscale(cover, (side, side)), radius)

    def _build(self, ev: events.Event) -> pygame.Surface | None:
        kind = self._content_kind(ev)
        track = ev.data.get("track")
        if kind == events.TRACK and track is None:
            return None
        style = self.setting("style")
        bg, _, _, accent = self._colors(track, kind)
        show_pic = kind != events.TRACK or self.setting("show_cover")
        # basic dimensions for a 480 px high display, scaled down until it fits into the box
        base = {"pill": (88, 8, (32, 25, 0)), "card": (232, 16, (46, 32, 26)), "bar": (96, 0, (34, 27, 0))}[style]
        margin = 0 if style == "bar" else max(6, self.h // 24)
        scale = min(1.6, (self.h - 2 * margin) / base[0])
        scale = max(0.3, scale if style != "card" else min(1.0, scale))
        if style == "pill":
            scale = min(scale, 1.0)
        elif style == "bar":
            scale = min(scale, 1.2)
        height = int(base[0] * scale)
        pad = int(base[1] * scale) if style != "bar" else int(height * 0.18)
        sizes = tuple(max(12, int(v * scale)) for v in base[2])
        pic = height - 2 * pad if style != "bar" else int(height * 0.64)
        gap = int(14 * scale)
        max_w = self.w - 2 * margin
        text_w = max_w - 2 * pad - (pic + gap if show_pic else 0) - int(16 * scale)
        lines = self._lines(track, kind, sizes, max(40, text_w))
        text_h = sum(s.get_height() for s in lines)
        content_w = (pic + gap if show_pic else 0) + max(s.get_width() for s in lines)

        if style == "bar":
            w, h = self.w, height
            img = pygame.Surface((w, h), pygame.SRCALPHA)
            fill = accent if kind != events.TRACK else bg
            img.fill((*fill, 242))
            align = self.setting("align")
            x = int(24 * scale) if align == "left" else w - content_w - int(24 * scale) if align == "right" \
                else (w - content_w) // 2
            if kind != events.TRACK:     # in the coloured bar only the icon, without a box
                icon = _mic_icon(pic, kind == events.MIC_OFF)
                img.blit(icon, (x, (h - pic) // 2))
                x += pic + gap
            elif show_pic:
                img.blit(self._picture(track, kind, pic, max(3, pic // 10), accent), (x, (h - pic) // 2))
                x += pic + gap
            # in the bar, title and extra side by side if it fits
            if len(lines) > 1 and text_h > h - 2 * int(6 * scale):
                y = (h - lines[0].get_height()) // 2
                img.blit(lines[0], (x, y))
                x2 = x + lines[0].get_width() + gap
                if x2 + lines[1].get_width() <= w:
                    img.blit(lines[1], (x2, (h - lines[1].get_height()) // 2 + int(2 * scale)))
            else:
                y = (h - text_h) // 2
                for s in lines:
                    img.blit(s, (x, y))
                    y += s.get_height()
            return img

        w = min(max_w, content_w + 2 * pad + int(16 * scale))
        h = height
        radius = h // 2 if style == "pill" else int(22 * scale)
        img = pygame.Surface((w + 2 * margin, h + 2 * margin), pygame.SRCALPHA)
        # soft shadow
        for i, a in ((3, 26), (2, 36), (1, 50)):
            spread = int(i * 4 * scale)
            pygame.draw.rect(img, (0, 0, 0, a), (margin - spread, margin - spread + int(4 * scale),
                                                 w + 2 * spread, h + 2 * spread), border_radius=radius + spread)
        alpha = 245 if self.setting("background") == "light" else 236
        pygame.draw.rect(img, (*bg, alpha), (margin, margin, w, h), border_radius=radius)
        if self.setting("background") != "light":
            pygame.draw.rect(img, (255, 255, 255, 30), (margin, margin, w, h), 1, border_radius=radius)
        x = margin + pad
        if show_pic:
            r = pic // 2 if style == "pill" else max(4, int(10 * scale))
            img.blit(self._picture(track, kind, pic, r, accent), (x, margin + pad))
            x += pic + gap
        y = margin + (h - text_h) // 2
        for s in lines:
            img.blit(s, (x, y))
            y += s.get_height()
        return img

    # ---------- drawing ----------
    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        now = time.monotonic()
        new = [e for e in getattr(frame, "events", ()) if e.seq > self._seen]
        if new:
            self._seen = max(e.seq for e in new)
            wanted = [e for e in new if self._wants(e)]
            if wanted:
                ev = wanted[-1]
                img = self._build(ev)
                if img is not None:
                    # a message is already running: the new one without sliding in again, with the full duration
                    self._start = now - IN if self.showing and now - self._start >= IN else (
                        self._start if self.showing else now)
                    self._event, self._img = ev, img
        surf.fill((0, 0, 0, 0))
        if self._img is None:
            self._set_showing(False)
            return
        t = now - self._start
        hold = self._hold()
        if t > IN + hold + OUT:
            self._img, self._event = None, None
            self._set_showing(False)
            return
        self._set_showing(True)
        p = _ease(t / IN) if t < IN else 1.0 - _ease((t - IN - hold) / OUT) if t > IN + hold else 1.0
        img = self._img
        iw, ih = img.get_size()
        align = self.setting("align")
        x = 0 if align == "left" else self.w - iw if align == "right" else (self.w - iw) // 2
        entry = self.setting("entry")
        if entry == "top":
            y = int(-ih + ih * p)
            img.set_alpha(255)
        elif entry == "bottom":
            y = int(self.h - ih * p)
            img.set_alpha(255)
        else:
            y = (self.h - ih) // 2 if self.setting("style") != "bar" else self.h - ih
            img.set_alpha(int(255 * p))
        surf.blit(img, (x, y))

    def _hold(self) -> float:
        return float(self.setting("seconds"))

    def _set_showing(self, on: bool):
        self.showing = on
        self.fps = 30 if on else None

    def activate(self):
        pass
