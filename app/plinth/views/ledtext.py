"""Widget "LED ticker": your own text runs across the display from right to left, like on an LED sign.

The text always fills the whole height. The dots stay where they are and the text moves from dot to dot, as on
the real thing. Large dots use a classic 5 × 7 dot font; finer dots are made from the normal font.

Frugal for the Pi: with every step the picture on the surface is pushed to the left and only the new columns on
the right are drawn. The frame rate follows the speed of the text, so nothing is drawn without a step.
"""
from __future__ import annotations

import colorsys
import unicodedata

import numpy as np
import pygame

from .. import fonts
from ..analysis import Frame
from ..i18n import tr
from ..palettes import Palette
from ..settings import Setting
from .base import View, ViewContext
from .fill import ramp, rgba, stop

UNLIT = (30, 30, 33)
HUES = 60               # steps of the rainbow

# 5 × 7 dot font: one byte per column, lowest bit = top row. Characters from " " to "~".
_ASCII = bytes.fromhex(
    "0000000000" "00005F0000" "0007000700" "147F147F14" "242A7F2A12" "2313086462" "3649552250" "0005030000"
    "001C224100" "0041221C00" "14083E0814" "08083E0808" "0050300000" "0808080808" "0060600000" "2010080402"
    "3E5149453E" "00427F4000" "4261514946" "2141454B31" "1814127F10" "2745454539" "3C4A494930" "0171090503"
    "3649494936" "064949291E" "0036360000" "0056360000" "0814224100" "1414141414" "0041221408" "0201510906"
    "324979413E" "7E1111117E" "7F49494936" "3E41414122" "7F4141221C" "7F49494941" "7F09090901" "3E4149497A"
    "7F0808087F" "00417F4100" "2040413F01" "7F08142241" "7F40404040" "7F020C027F" "7F0408107F" "3E4141413E"
    "7F09090906" "3E4151215E" "7F09192946" "4649494931" "01017F0101" "3F4040403F" "1F2040201F" "3F4038403F"
    "6314081463" "0708700807" "6151494543" "007F414100" "0204081020" "0041417F00" "0402010204" "4040404040"
    "0001020400" "2054545478" "7F48444438" "3844444420" "384444487F" "3854545418" "087E090102" "0C5252523E"
    "7F08040478" "00447D4000" "2040443D00" "7F10284400" "00417F4000" "7C04180478" "7C08040478" "3844444438"
    "7C14141408" "081414187C" "7C08040408" "4854545420" "043F444020" "3C4040207C" "1C2040201C" "3C4030403C"
    "4428102844" "0C5050503C" "4464544C44" "0008364100" "00007F0000" "0041360800" "1008081008")
GLYPHS = {chr(32 + i): _ASCII[i * 5:i * 5 + 5].strip(b"\0") for i in range(95)}
GLYPHS |= {c: bytes.fromhex(h) for c, h in {
    " ": "000000", "Ä": "7815141578", "Ö": "7C4544457C", "Ü": "3C4140413C", "ä": "2055545578", "ö": "3845444538",
    "ü": "3C4140217C", "ß": "7E01495620", "€": "143E555541", "°": "06090906", "–": "08080808", "—": "0808080808",
    "…": "4000400040", "•": "1C1C1C", "·": "08", "♥": "0E1F3F7E3F1F0E", "♪": "60703F0204", "×": "2214081422",
}.items()}
GLYPHS |= {a: GLYPHS[b] for a, b in zip("’‘‚“”„«»", "'',\"\"\"<>")}


def small_font(text: str) -> list[bytes] | None:
    """Text in the 5 × 7 font, None if it cannot show a character (é → e, but Japanese …)."""
    out = []
    for ch in text:
        g = GLYPHS.get(ch) or GLYPHS.get(unicodedata.normalize("NFD", ch)[0])
        if g is None:
            return None
        out.append(g)
    return out


def clean(text: str) -> str:
    """Without invisible characters (phone keyboards add some to symbols, e.g. to ❤); the font cannot draw them."""
    text = unicodedata.normalize("NFC", text).replace("\u2764", "♥")
    return "".join(" " if ch.isspace() else ch for ch in text
                   if ch.isspace() or unicodedata.category(ch) not in ("Cc", "Cf", "Mn", "Me", "Cs"))


def text_dots(text: str, rows: int) -> np.ndarray:
    """Text as dots: array (columns, rows) of True/False."""
    if rows == 7:
        glyphs = small_font(text)
        if glyphs is None:
            return text_dots(text, 16)
        cols = [c for g in glyphs for c in (*g, 0)][:-1]
        return (np.array(cols, np.uint8)[:, None] >> np.arange(7) & 1).astype(bool)
    font = fonts.font(rows * 6, "Bold")
    # every character only once: slow on the Pi. No convert(): on the stand there is no display surface for it
    alphas = {ch: pygame.surfarray.array_alpha(font.render(ch, True, (255, 255, 255)))
              for ch in dict.fromkeys("H" + text)}
    height = max(a.shape[1] for a in alphas.values())   # fallback fonts can be a little higher
    alphas = {ch: np.pad(a, ((0, 0), (0, height - a.shape[1]))) for ch, a in alphas.items()}
    # stretch what the text really uses (at least a capital letter) to the full height
    ink = np.flatnonzero(np.any([a.max(axis=0) > 100 for a in alphas.values()], axis=0))
    top, bottom = int(ink[0]), int(ink[-1]) + 1
    k = rows / (bottom - top)
    gap = np.zeros((max(1, round(rows * 0.12)), rows), bool)
    glyphs = {}
    for ch, a in alphas.items():
        used = np.flatnonzero(a.max(axis=1) > 100)
        if not len(used):                       # space
            glyphs[ch] = np.zeros((max(2, round(rows * 0.24)), rows), bool)
            continue
        a = a[used[0]:used[-1] + 1, top:bottom]
        img = pygame.surfarray.make_surface(np.repeat(a[..., None], 3, axis=2))
        img = pygame.transform.smoothscale(img, (max(1, round(a.shape[0] * k)), rows))
        dots = pygame.surfarray.array3d(img)[..., 0] > 115
        # round letters reach a little beyond the line: leave out a row with only one or two dots of it
        per_row = dots.sum(axis=0)
        lines = np.flatnonzero(per_row)
        if len(lines) > 2:
            for end, inner in ((lines[0], lines[1]), (lines[-1], lines[-2])):
                if per_row[end] <= 2 and per_row[inner] >= 5:
                    dots[:, end] = False
        glyphs[ch] = np.concatenate((dots, gap))
    return np.concatenate([glyphs[ch] for ch in text])


class LedTextView(View):
    id = "ledtext"
    name = "LED ticker"
    order = 92
    category = "sonstiges"
    transparent = True
    calm = True                                   # fits the idle state
    auto_add = False
    uses_palette = False                          # own colours below (they may still refer to the view's palette)
    min_size = (4, 1)
    default_size = (24, 6)
    settings_schema = [
        Setting("text", "Text to show", "text", "", max=200, help="Up to 200 characters"),
        Setting("speed", "Speed", "range", 5, min=1, max=10, step=1),
        Setting("dots", "Dots", "choice", "16", options=[("7", "Large"), ("16", "Medium"), ("24", "Small")]),
        Setting("mode", "Colours", "choice", "color",
                options=[("color", "One colour"), ("gradient", "Gradient"), ("rainbow", "Rainbow")]),
        Setting("color", "Colour", "color", {"color": "#ff8a00", "alpha": 100}, visible_if={"mode": "color"}),
        Setting("stops", "Gradient from top to bottom", "gradient", [stop(0, "#ffd000"), stop(100, "#ff2a00")],
                visible_if={"mode": "gradient"}),
        Setting("unlit", "Show unlit dots", "bool", True),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self._text_key = None
        self._drawn = None                        # surface that shows the current picture
        self._acc = 0.0
        self._pos = 0

    def set_palette(self, palette: Palette):
        self.palette = palette
        self._drawn = None

    def settings_changed(self):
        self._drawn = None

    def activate(self):
        self._start()

    def _start(self):
        """The text comes in from the right; its beginning is visible at once."""
        self._pos = -(getattr(self, "cols", 0) * 3 // 4)
        self._acc = 0.0
        self._drawn = None

    # ---------- building ----------
    def _prepare(self):
        text = clean(self.setting("text")).strip() or tr("Enter your text in the web interface")
        key = (text, self.setting("dots"))
        if key != self._text_key:
            rows = int(self.setting("dots"))
            while rows > 7 and self.h // rows < 5:        # small widgets: dots must stay visible as dots
                rows = 16 if rows > 16 else 7
            self.bits = text_dots(text, rows)
            self.rows = self.bits.shape[1]
            self.pitch = max(1, self.h // self.rows)
            self.cols = max(1, self.w // self.pitch)
            self.x0 = (self.w - self.cols * self.pitch) // 2
            self.y0 = (self.h - self.rows * self.pitch) // 2
            self.loop = len(self.bits) + max(self.rows, self.cols // 3)      # text and the gap until it comes again
            self._text_key = key
            self._start()
        self.rate = max(1, round(0.25 * self.setting("speed") * self.rows))  # steps per second
        self.fps = max(2, min(30, self.rate))
        self._sprites: dict = {}
        mode = self.setting("mode")
        if mode == "gradient":
            t = np.linspace(0, 1, self.rows, dtype=np.float32)
            self._row_colors = [tuple(c) for c in ramp(t, self.setting("stops"), self.palette).tolist()]
        else:
            self._row_colors = [rgba(self.setting("color"), self.palette)] * self.rows
        # as many whole rainbows as fit, so that there is no jump where the text starts again
        self._rainbow = max(1, round(self.loop / max(1, self.cols))) if mode == "rainbow" else 0

    def _dot(self, color) -> pygame.Surface:
        """One dot (r, g, b, a: 0 … 1) with a brighter middle; None = unlit."""
        img = self._sprites.get(color)
        if img is None:
            p = self.pitch
            c = np.abs(np.arange(p) - (p - 1) / 2)
            r = np.hypot(c[:, None], c[None, :]) / (p / 2)
            edge = np.clip((0.86 - r) * p / 2 + 0.5, 0, 1)                    # smooth rim
            rgb = np.array(UNLIT if color is None else [255 * v for v in color[:3]], np.float32)
            rgb = np.repeat(rgb[None, None, :], p, axis=0).repeat(p, axis=1)
            if color is not None:
                rgb += (255 - rgb) * (0.45 * np.clip(1 - r / 0.6, 0, 1) ** 1.5)[..., None]
            img = pygame.Surface((p, p), pygame.SRCALPHA)
            pygame.surfarray.pixels3d(img)[:] = rgb.astype(np.uint8)
            pygame.surfarray.pixels_alpha(img)[:] = (255 * edge * (1 if color is None else color[3])).astype(np.uint8)
            self._sprites[color] = img
        return img

    # ---------- drawing ----------
    def _draw_columns(self, surf: pygame.Surface, first: int):
        """Draw the columns from `first` to the right edge."""
        p, x = self.pitch, self.x0 + first * self.pitch
        empty = (0, 0, 0, 0) if surf.get_flags() & pygame.SRCALPHA else self.palette.background
        surf.fill(empty, (x, 0, (self.cols - first) * p, self.h))
        off = self._dot(None) if self.setting("unlit") else None
        blits = []
        for c in range(first, self.cols):
            i = self._pos + c
            k = i % self.loop
            lit = self.bits[k].tolist() if i >= 0 and k < len(self.bits) else [False] * self.rows
            hue = None
            if self._rainbow:
                hue = colorsys.hsv_to_rgb(int(k * self._rainbow * HUES / self.loop) % HUES / HUES, 1, 1) + (1.0,)
            x = self.x0 + c * p
            for r, on in enumerate(lit):
                img = self._dot(hue or self._row_colors[r]) if on else off
                if img is not None:
                    blits.append((img, (x, self.y0 + r * p)))
        surf.blits(blits, False)

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        fresh = self._drawn is not surf
        if fresh:
            self._prepare()
        self._acc += min(dt, 0.25) * self.rate
        n = max(1, round(self._acc)) if self._acc >= 0.75 else 0     # a little early is fine: even steps look calmer
        self._acc -= n
        self._pos += n
        if self._pos >= 2 * self.loop:
            self._pos -= self.loop
        if fresh or n >= self.cols:
            self.clear(surf)
            self._draw_columns(surf, 0)
            self._drawn = surf
        elif n:
            surf.set_clip((self.x0, 0, self.cols * self.pitch, self.h))
            surf.scroll(-n * self.pitch, 0)
            surf.set_clip(None)
            self._draw_columns(surf, self.cols - n)
        else:
            return False
        return None
