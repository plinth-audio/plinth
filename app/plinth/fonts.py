"""Fonts: Inter preferred (Pi: apt package fonts-inter, Mac: brew install --cask font-inter
or files in app/fonts/), otherwise the system font.

Characters Inter does not have (Japanese, Chinese, Korean, Arabic …) are drawn with a fallback font:
Pi: Noto Sans CJK (apt fonts-noto-cjk) and DejaVu Sans, Mac: Hiragino/Arial Unicode. font() returns a
Font subclass whose render()/size() split text into runs per font and put them together on one baseline.
Anyone who only uses render()/size() (all views and plugins) gets this automatically."""
from __future__ import annotations

import glob
import os

import pygame

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DIRS = [
    os.path.join(_HERE, "fonts"),
    "/usr/share/fonts/opentype/inter",
    "/usr/share/fonts/truetype/inter",
    os.path.expanduser("~/Library/Fonts"),
    "/Library/Fonts",
]
_cache: dict[tuple[str, int], pygame.font.Font] = {}

# fallback fonts in this order, all that exist (index 0 of the .ttc = Japanese)
_FALLBACK = [
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-{w}.ttc",
     "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
     "/System/Library/Fonts/Hiragino Sans GB.ttc",
     "/Library/Fonts/Arial Unicode.ttf",
     "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans{b}.ttf",),
]
_fb_cache: dict[tuple[int, bool], list[tuple[str, pygame.font.Font]]] = {}
_glyphs: dict[str, object] = {}       # path → pygame.freetype.Font, only to check whether a character is in it


def _provides(path: str, ch: str) -> bool:
    """Does the font have this character? (pygame.font.Font.metrics also returns values for missing characters.)"""
    ft = _glyphs.get(path)
    if ft is None:
        import pygame.freetype
        if not pygame.freetype.get_init():
            pygame.freetype.init()
        ft = _glyphs[path] = pygame.freetype.Font(path, 12)
    m = ft.get_metrics(ch)
    return bool(m) and m[0] is not None


def _fallbacks(size: int, bold: bool) -> list[tuple[str, pygame.font.Font]]:
    key = (size, bold)
    if key not in _fb_cache:
        out = []
        for group in _FALLBACK:
            for pat in group:
                path = pat.format(w="Bold" if bold else "Regular", b="-Bold" if bold else "")
                if os.path.exists(path):
                    try:
                        out.append((path, pygame.font.Font(path, size)))
                    except (pygame.error, OSError):
                        continue
        _fb_cache[key] = out
    return _fb_cache[key]


class FallbackFont(pygame.font.Font):
    """Font with fallback fonts for missing characters (render/size as usual)."""

    def __init__(self, path: str, size: int, bold: bool = False):
        super().__init__(path, size)
        self._path, self._size, self._bold = path, size, bold
        self._has: dict[str, int] = {}

    def _which(self, ch: str) -> int:
        """0 = main font, 1… = fallback font that has the character (otherwise 0: boxes as before)."""
        idx = self._has.get(ch)
        if idx is None:
            idx = 0
            if not ch.isspace() and not _provides(self._path, ch):
                for i, (fb_path, _) in enumerate(_fallbacks(self._size, self._bold), 1):
                    if _provides(fb_path, ch):
                        idx = i
                        break
            self._has[ch] = idx
        return idx

    def _runs(self, text: str) -> list[tuple[int, str]]:
        runs: list[tuple[int, str]] = []
        for ch in text:
            i = self._which(ch)
            if i == 0 and ch.isspace() and runs:
                i = runs[-1][0]                     # spaces stay in the current run
            if runs and runs[-1][0] == i:
                runs[-1] = (i, runs[-1][1] + ch)
            else:
                runs.append((i, ch))
        return runs

    def _font(self, i: int) -> pygame.font.Font:
        return self if i == 0 else _fallbacks(self._size, self._bold)[i - 1][1]

    def size(self, text):
        runs = self._runs(str(text))
        if len(runs) <= 1 and (not runs or runs[0][0] == 0):
            return super().size(text)
        w = 0
        for i, part in runs:
            f = self._font(i)
            w += (pygame.font.Font.size(f, part) if i == 0 else f.size(part))[0]
        return w, pygame.font.Font.size(self, " ")[1]

    def render(self, text, antialias, color, bgcolor=None, wraplength=0):
        runs = self._runs(str(text)) if text else []
        if len(runs) <= 1 and (not runs or runs[0][0] == 0):
            return super().render(text, antialias, color, bgcolor, wraplength)
        parts = []
        for i, part in runs:
            if i == 0:
                img = pygame.font.Font.render(self, part, antialias, color, bgcolor)
                parts.append((img, self.get_ascent()))
            else:
                f = self._font(i)
                parts.append((f.render(part, antialias, color, bgcolor), f.get_ascent()))
        # keep baseline and height of the main font (layouts rely on them); CJK fonts have larger
        # ascenders/descenders in their metrics, the characters themselves fit into the line
        asc, h = self.get_ascent(), pygame.font.Font.size(self, " ")[1]
        out = pygame.Surface((sum(img.get_width() for img, _ in parts), h), pygame.SRCALPHA)
        if bgcolor is not None:
            out.fill(bgcolor)
        x = 0
        for img, a in parts:
            out.blit(img, (x, asc - a))
            x += img.get_width()
        return out


def _find(weight: str) -> str | None:
    for d in _DIRS:
        for ext in ("otf", "ttf"):
            hits = sorted(glob.glob(os.path.join(d, f"Inter-{weight}.{ext}")) +
                          glob.glob(os.path.join(d, f"Inter{weight}.{ext}")))
            if hits:
                return hits[0]
    return None


def font(size: int, weight: str = "Regular") -> pygame.font.Font:
    """weight: Thin, ExtraLight, Light, Regular, Medium, SemiBold, Bold"""
    key = (weight, size)
    if key not in _cache:
        path = _find(weight) or _find("Regular")
        bold = weight in ("SemiBold", "Bold")
        path = path or pygame.font.match_font("Helvetica Neue,Helvetica,DejaVu Sans", bold=bold)
        try:
            _cache[key] = FallbackFont(path, size, bold=bold) if path else None
        except (pygame.error, OSError):
            _cache[key] = None
        if _cache[key] is None:
            _cache[key] = pygame.font.SysFont("Helvetica Neue,Helvetica,DejaVu Sans", size,
                                              bold=weight in ("SemiBold", "Bold"))
    return _cache[key]


def source() -> str:
    return _find("Light") or _find("Regular") or "system font"
