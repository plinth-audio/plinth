"""Widget "Indicator": small circles with status icons – microphone, music recognition, update, Wi-Fi, power, temperature.

Values from `status.STATUS` (main loop + background thread). Default: only shown when something stands out
(microphone muted, update available, weak Wi-Fi …); in the editor all enabled ones appear with sample values,
so you can see where they are.

Icons are drawn once at 4× size and scaled down smoothly (smooth edges), then cached.
Calm: 2 frames per second; only while the recognition is searching does its circle pulse (15 fps).
"""
from __future__ import annotations

import math
import time

import pygame

from .. import fonts, status
from ..analysis import Frame
from ..settings import Setting
from .base import View
from ..i18n import message

RED = (235, 77, 61)
AMBER = (245, 166, 35)
GREEN = (52, 199, 89)
BLUE = (10, 132, 255)
SS = 4            # supersampling for smooth icons

KINDS = [
    ("mic", "Microphone"),
    ("recognition", "Music recognition"),
    ("update", "Update"),
    ("wifi", "Wi-Fi"),
    ("power", "Power supply"),
    ("temperature", "Temperature"),
]


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


# ---------- icons (area S × S, centre c, colour col, line width lw) ----------
def _line(s, col, a, b, lw):
    pygame.draw.line(s, col, a, b, lw)
    for p in (a, b):                                   # round ends
        pygame.draw.circle(s, col, p, lw // 2)


def _slash(s, S, col, lw, gap_col):
    a, b = (S * 0.2, S * 0.2), (S * 0.8, S * 0.8)
    if gap_col is not None:                            # gap so that the line stands free
        _line(s, gap_col, a, b, int(lw * 1.8))
    _line(s, col, a, b, lw)


def icon_mic(s, S, col, lw, off=False, gap_col=None):
    w, h = S * 0.24, S * 0.38
    x, y = S / 2 - w / 2, S * 0.16
    pygame.draw.rect(s, col, (x, y, w, h), border_radius=int(w / 2))
    r = pygame.Rect(S * 0.28, S * 0.2, S * 0.44, S * 0.44)
    pygame.draw.arc(s, col, r, math.pi, 2 * math.pi, lw)
    _line(s, col, (S / 2, S * 0.64), (S / 2, S * 0.8), lw)
    _line(s, col, (S * 0.38, S * 0.8), (S * 0.62, S * 0.8), lw)
    if off:
        _slash(s, S, col, lw, gap_col)


def icon_note(s, S, col, lw, mark=None, gap_col=None):
    # eighth note; mark: "pause" | "!" | "check" | None (small, bottom right)
    pygame.draw.ellipse(s, col, (S * 0.2, S * 0.58, S * 0.24, S * 0.18))
    _line(s, col, (S * 0.42, S * 0.66), (S * 0.42, S * 0.2), lw)
    pygame.draw.polygon(s, col, [(S * 0.42, S * 0.2), (S * 0.62, S * 0.3), (S * 0.62, S * 0.4), (S * 0.42, S * 0.31)])
    if mark is None:
        return
    cx, cy, r = S * 0.7, S * 0.7, S * 0.17
    if gap_col is not None:
        pygame.draw.circle(s, gap_col, (cx, cy), r + lw)
    if mark == "pause":
        for dx in (-0.06, 0.06):
            _line(s, col, (cx + S * dx, cy - r * 0.7), (cx + S * dx, cy + r * 0.7), lw)
    elif mark == "!":
        _line(s, col, (cx, cy - r * 0.8), (cx, cy + r * 0.15), lw)
        pygame.draw.circle(s, col, (cx, cy + r * 0.75), lw * 0.6)
    elif mark == "check":
        pygame.draw.lines(s, col, False, [(cx - r * 0.7, cy), (cx - r * 0.15, cy + r * 0.55), (cx + r * 0.8, cy - r * 0.6)], lw)


def icon_update(s, S, col, lw, busy=False, gap_col=None):
    if busy:                                           # two arrows in a circle
        r = pygame.Rect(S * 0.24, S * 0.24, S * 0.52, S * 0.52)
        pygame.draw.arc(s, col, r, 0.3, math.pi - 0.2, lw)
        pygame.draw.arc(s, col, r, math.pi + 0.3, 2 * math.pi - 0.2, lw)
        for ang, sgn in ((0.3, 1), (math.pi + 0.3, -1)):
            px, py = S / 2 + S * 0.26 * math.cos(ang), S / 2 - S * 0.26 * math.sin(ang)
            pygame.draw.polygon(s, col, [(px - S * 0.09 * sgn, py), (px + S * 0.09 * sgn, py), (px, py + S * 0.1 * sgn)])
        return
    _line(s, col, (S / 2, S * 0.18), (S / 2, S * 0.58), lw)
    pygame.draw.lines(s, col, False, [(S * 0.34, S * 0.44), (S / 2, S * 0.6), (S * 0.66, S * 0.44)], lw)
    pygame.draw.lines(s, col, False, [(S * 0.22, S * 0.62), (S * 0.22, S * 0.8), (S * 0.78, S * 0.8), (S * 0.78, S * 0.62)], lw)


def icon_wifi(s, S, col, lw, bars=3, off=False, gap_col=None, dim_col=None):
    cx, cy = S / 2, S * 0.74
    for i, rad in enumerate((0.18, 0.34, 0.5)):
        c = col if i < bars else (dim_col or col)
        if i >= bars and dim_col is None:
            continue
        r = pygame.Rect(cx - S * rad, cy - S * rad, 2 * S * rad, 2 * S * rad)
        pygame.draw.arc(s, c, r, math.pi / 4, 3 * math.pi / 4, lw)
    pygame.draw.circle(s, col, (cx, cy), lw * 0.9)
    if off:
        _slash(s, S, col, lw, gap_col)


def icon_power(s, S, col, lw, gap_col=None):
    pts = [(0.56, 0.14), (0.3, 0.54), (0.48, 0.54), (0.42, 0.86), (0.7, 0.44), (0.52, 0.44), (0.6, 0.14)]
    pygame.draw.polygon(s, col, [(S * x, S * y) for x, y in pts])


def icon_temp(s, S, col, lw, level=0.5, gap_col=None):
    x = S / 2
    tw, thin = S * 0.24, max(2, round(S * 0.055))
    pygame.draw.rect(s, col, (x - tw / 2, S * 0.1, tw, S * 0.56), thin, border_radius=int(tw / 2))
    pygame.draw.circle(s, col, (x, S * 0.74), S * 0.16)
    top = S * (0.6 - 0.42 * max(0.0, min(1.0, level)))
    _line(s, col, (x, S * 0.7), (x, top), max(2, round(S * 0.08)))


class IndicatorWidget(View):
    id = "indicator"
    name = "Indicator"
    order = 92
    category = "sonstiges"
    transparent = True
    auto_add = False
    min_size = (1, 1)
    default_size = (3, 1)
    fps = 2
    settings_schema = [
        Setting("show", "Show", "choice", "notable",
                options=[("notable", "Only when something is up"), ("always", "Always")],
                help="\"Only when something is up\": e.g. microphone muted, update available, weak Wi-Fi, too warm."),
        *[Setting(f"k_{k}", label, "bool", k in ("mic", "update", "power")) for k, label in KINDS],
        Setting("style", "Style", "choice", "filled",
                options=[("filled", "Filled"), ("ring", "Ring"), ("plain", "Icon only")]),
        Setting("colors", "Colours", "choice", "status",
                options=[("status", "Traffic light"), ("palette", "Palette")],
                help="Traffic light: red = problem, yellow = note, otherwise the colour of the view."),
        Setting("size", "Size", "range", 80, min=30, max=100, step=5, unit="%"),
        Setting("align", "Alignment", "choice", "center",
                options=[("start", "Start"), ("center", "Middle"), ("end", "End")],
                help="Horizontal: left/middle/right. Vertical: top/middle/bottom."),
        Setting("labels", "Text next to it", "bool", False, help="Short text next to each circle if there is room."),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._cache: dict[tuple, pygame.Surface] = {}
        status.start_slow_lazy()

    # ---------- states ----------
    def _items(self) -> list[tuple[str, str, str, str]]:
        """[(kind, variant, level, text)] – level: "ok" | "info" | "warn" | "bad"."""
        st = status.STATUS
        notable = self.setting("show") == "notable" and not st.preview
        out = []

        def add(kind, var, level, text):
            if not self.setting(f"k_{kind}"):
                return
            if notable and level == "ok":
                return
            out.append((kind, var, level, message(text)))

        if st.preview:                                 # editor: sample values, show all enabled ones
            ex = {"mic": ("on", "ok", "Mic on"), "recognition": ("listening", "ok", "Recognition"),
                  "update": ("available", "info", "Update 1.4"), "wifi": ("3", "ok", "Wi-Fi 80 %"),
                  "power": ("ok", "ok", "Power ok"), "temperature": ("52", "ok", "52 °C")}
            for k, _ in KINDS:
                add(k, *ex[k])
            return out

        add("mic", "off", "bad", "Mic off") if st.mic == "off" else add("mic", "on", "ok", "Mic on")
        rec = {"listening": ("listening", "ok", "Recognition"), "searching": ("searching", "ok", "Searching …"),
               "found": ("found", "ok", "Recognized"), "paused": ("paused", "warn", "Paused"),
               "error": ("error", "bad", "Error")}.get(st.recognition)
        if rec:
            add("recognition", *rec)
        if st.updating:
            add("update", "busy", "info", "Updating")
        elif st.update:
            add("update", "available", "info", f"Update {st.update}")
        else:
            add("update", "none", "ok", "Up to date")
        if st.wifi is not None:
            if st.wifi < 0:
                add("wifi", "off", "bad", "No Wi-Fi")
            else:
                bars = 3 if st.wifi >= 60 else 2 if st.wifi >= 30 else 1
                add("wifi", str(bars), "warn" if bars == 1 else "ok", f"Wi-Fi {st.wifi} %")
        if st.undervoltage is not None:
            add("power", "low" if st.undervoltage else "ok", "bad" if st.undervoltage else "ok",
                "Undervoltage" if st.undervoltage else "Power ok")
        if st.temperature is not None:
            t = st.temperature
            add("temperature", f"{round(t)}", "bad" if t >= 80 else "warn" if t >= 70 else "ok", f"{t:.0f} °C")
        return out

    # ---------- drawing ----------
    def _color(self, level: str):
        if self.setting("colors") == "status":
            if level == "bad":
                return RED
            if level == "warn":
                return AMBER
        return self.palette.top if level != "info" or self.setting("colors") != "status" else BLUE

    def _badge(self, kind: str, var: str, level: str, d: int) -> pygame.Surface:
        style = self.setting("style")
        col = self._color(level)
        key = (kind, var, level, d, style, col, self.palette.background)
        if key in self._cache:
            return self._cache[key]
        S = d * SS
        big = pygame.Surface((S, S), pygame.SRCALPHA)
        lw = max(2, round(S * 0.075))
        dark = (12, 12, 14)
        if style == "filled":
            pygame.draw.circle(big, (*col, 235), (S / 2, S / 2), S / 2)
            fg, gap = dark, col
        elif style == "ring":
            pygame.draw.circle(big, (*_mix(col, dark, 0.82), 200), (S / 2, S / 2), S / 2)
            pygame.draw.circle(big, col, (S / 2, S / 2), S / 2, max(2, round(S * 0.06)))
            fg, gap = col, _mix(col, dark, 0.82)
        else:
            fg, gap = col, None
        # icon a bit smaller in the middle
        inner = int(S * (0.62 if style != "plain" else 0.92))
        sym = pygame.Surface((inner, inner), pygame.SRCALPHA)
        ilw = max(2, round(inner * 0.09))
        if kind == "mic":
            icon_mic(sym, inner, fg, ilw, off=var == "off", gap_col=gap)
        elif kind == "recognition":
            icon_note(sym, inner, fg, ilw, mark={"paused": "pause", "error": "!", "found": "check"}.get(var))
        elif kind == "update":
            if var == "none":
                pygame.draw.lines(sym, fg, False, [(inner * 0.24, inner * 0.52), (inner * 0.42, inner * 0.7),
                                                   (inner * 0.78, inner * 0.3)], ilw)
            else:
                icon_update(sym, inner, fg, ilw, busy=var == "busy")
        elif kind == "wifi":
            dim = _mix(fg, col if style == "filled" else (0, 0, 0), 0.6)     # missing bars hinted at
            if var == "off":
                icon_wifi(sym, inner, fg, ilw, bars=3, off=True, gap_col=gap)
            else:
                icon_wifi(sym, inner, fg, ilw, bars=int(var), dim_col=dim)
        elif kind == "power":
            icon_power(sym, inner, fg, ilw)
        elif kind == "temperature":
            icon_temp(sym, inner, fg, ilw, level=(float(var) - 30) / 55)
        big.blit(sym, ((S - inner) // 2, (S - inner) // 2))
        img = pygame.transform.smoothscale(big, (d, d))
        if len(self._cache) > 60:
            self._cache.clear()
        self._cache[key] = img
        return img

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        self.clear(surf)
        items = self._items()
        self.fps = 15 if any(k == "recognition" and v == "searching" for k, v, _, _ in items) else 2
        if not items:
            return
        row = self.w >= self.h
        long_, short = (self.w, self.h) if row else (self.h, self.w)
        d = max(8, int(short * 0.86 * self.setting("size") / 100))
        labels = self.setting("labels") and row
        font = fonts.font(max(10, int(d * 0.42)), "Medium") if labels else None
        texts = [font.render(t, True, self._color(lvl) if lvl in ("bad", "warn") else self.palette.top)
                 if font else None for _, _, lvl, t in items]
        gap = max(4, d // 3)
        widths = [d + ((tx.get_width() + d // 4) if tx else 0) for tx in texts]
        total = sum(widths) + gap * (len(items) - 1)
        if total > long_ and labels:                    # no room for text → without
            texts = [None] * len(items)
            widths = [d] * len(items)
            total = d * len(items) + gap * (len(items) - 1)
        if total > long_:                               # too many → smaller
            scale = long_ / total
            d = max(6, int(d * scale))
            gap = max(2, int(gap * scale))
            widths = [d] * len(items)
            texts = [None] * len(items)
            total = d * len(items) + gap * (len(items) - 1)
        align = self.setting("align")
        pos = {"start": 0, "center": (long_ - total) // 2, "end": long_ - total}[align]
        if align == "start":
            pos = max(0, (short - d) // 2) if long_ > short else 0       # same margin as horizontally
            pos = min(pos, long_ - total)
        elif align == "end":
            pos = max(0, long_ - total - max(0, (short - d) // 2))
        cross = (short - d) // 2
        now = time.monotonic()
        for (kind, var, level, _), tx, wdt in zip(items, texts, widths):
            img = self._badge(kind, var, level, d)
            x, y = (pos, cross) if row else (cross, pos)
            if kind == "recognition" and var == "searching":            # searching: the ring pulses
                ph = (now * 1.2) % 1.0
                r = d / 2 * (1 + 0.45 * ph)
                col = (*self._color(level), round(150 * (1 - ph)))
                ring = pygame.Surface((d * 2, d * 2), pygame.SRCALPHA)
                pygame.draw.circle(ring, col, (d, d), r, max(1, d // 14))
                surf.blit(ring, (x + d / 2 - d, y + d / 2 - d))
            surf.blit(img, (x, y))
            if tx is not None:
                surf.blit(tx, (x + d + d // 4, y + (d - tx.get_height()) // 2))
            pos += wdt + gap
