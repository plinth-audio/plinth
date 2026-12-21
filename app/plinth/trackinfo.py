"""Building blocks for song widgets and notifications: shorten/wrap text, cover placeholder, round corners,
progress bar. (The app's former title overlay has turned into widgets: views/songinfo.py,
views/notify.py.)
"""
from __future__ import annotations

import math

import pygame

from . import fonts
from .surfaces import solid
from .i18n import tr

MUTED = (150, 150, 155)
FAINT = (95, 95, 100)
WHITE = (245, 245, 247)

FADE = 0.8             # s cross-fade on a song change


def collection_line(record, font: pygame.font.Font, color, max_w: int) -> pygame.Surface:
    """Line "From your collection · Vinyl, LP" with a small record in front (record: discogs.Record)."""
    h = font.get_linesize()
    d = max(8, round(h * 0.62))
    gap = max(4, d // 2)
    label = " · ".join(x for x in (tr("From your collection"), record.format) if x)
    txt = font.render(fit(label, font, max_w - d - gap), True, color)
    out = pygame.Surface((d + gap + txt.get_width(), max(h, txt.get_height())), pygame.SRCALPHA)
    c = (d // 2, out.get_height() // 2)
    pygame.draw.circle(out, color, c, d // 2)                                    # record
    pygame.draw.circle(out, (0, 0, 0, 0), c, max(2, round(d * 0.2)))            # label cut out
    pygame.draw.circle(out, color, c, max(1, round(d * 0.06)))                  # hole … as a dot
    out.blit(txt, (d + gap, (out.get_height() - txt.get_height()) // 2))
    return out


def fit(text: str, font: pygame.font.Font, max_w: int) -> str:
    """Shorten text to max_w pixels (with …)."""
    if font.size(text)[0] <= max_w:
        return text
    while text and font.size(text + "…")[0] > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def fit_title(text: str, font: pygame.font.Font, max_w: int) -> str:
    """Like fit(), but drop additions first: "A Charlie Brown Christmas (Original Sound Track …)"
    → "A Charlie Brown Christmas", "Title - Remastered 2011" → "Title". Only shortened if it still
    does not fit then."""
    import re
    if font.size(text)[0] <= max_w:
        return text
    short = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", text)
    short = re.sub(r"\s+[-–]\s+.*$", "", short).strip()
    return fit(short or text, font, max_w)


def wrap(text: str, font: pygame.font.Font, max_w: int, max_lines: int = 2) -> list[str]:
    """Wrap at word boundaries to at most max_lines lines, the last one shortened if needed."""
    lines: list[str] = []
    words = text.split(" ")
    while words:
        if len(lines) == max_lines - 1:
            lines.append(fit(" ".join(words), font, max_w))
            break
        line = ""
        while words and font.size((line + " " + words[0]).strip())[0] <= max_w:
            line = (line + " " + words.pop(0)).strip()
        if not line:                     # a single word is too long
            line = fit(words.pop(0), font, max_w)
        lines.append(line)
    return lines


def render_lines(track, width: int, sizes=(60, 42, 30), color=WHITE, wrap: bool = False) -> list[pygame.Surface]:
    """Title, artist, album · year as surfaces (empty lines are dropped). For the "Title" view."""
    title_f, artist_f, album_f = fonts.font(sizes[0], "SemiBold"), fonts.font(sizes[1], "Light"), fonts.font(sizes[2])
    titles = wrap(track.title, title_f, width) if wrap else [fit(track.title, title_f, width)]
    out = [title_f.render(t, True, color) for t in titles]
    if track.artist:
        out.append(artist_f.render(fit(track.artist, artist_f, width), True, MUTED))
    album = " · ".join(x for x in (track.album, track.year) if x)
    if album:
        out.append(album_f.render(fit(album, album_f, width), True, FAINT))
    return out


# ---------- images ----------
def placeholder_cover(size: int, colors=None) -> pygame.Surface:
    surf = solid((size, size))
    surf.fill((28, 28, 30))
    col = colors.top if colors else (90, 90, 95)
    pygame.draw.circle(surf, tuple(c // 2 for c in col), (size // 2, size // 2), size // 3, max(2, size // 40))
    pygame.draw.circle(surf, tuple(c // 2 for c in col), (size // 2, size // 2), size // 12)
    return surf


def rounded(img: pygame.Surface, radius: int) -> pygame.Surface:
    """Round the corners (like an album cover in Apple Music). Works without a screen."""
    w, h = img.get_size()
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(img, (0, 0))
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=radius)
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return out


def _mix(a, b, t: float):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _mmss(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


class _Progress:
    """Progress bar with time. Without a known length: a calmly moving shimmer instead of a fill (running, but
    open-ended) and only the elapsed time – should not look like an error."""

    def __init__(self):
        self._texts: dict = {}
        self._glow: dict = {}

    def _text(self, text: str, size: int, color) -> pygame.Surface:
        key = (text, size, color)
        surf = self._texts.get(key)
        if surf is None:
            if len(self._texts) > 64:
                self._texts.clear()
            surf = self._texts[key] = fonts.font(size, "Regular").render(text, True, color)
        return surf

    def _glow_surf(self, w: int, h: int, color) -> pygame.Surface:
        key = (w, h, color)
        if key not in self._glow:
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            for x in range(w):
                a = math.sin(math.pi * (x + 0.5) / w) ** 2
                pygame.draw.line(surf, (*color, int(200 * a)), (x, 0), (x, h - 1))
            self._glow = {key: surf}
        return self._glow[key]

    def _line(self, out, x, y, w, lh, track, now, colors):
        _bg, c1, c2, c3 = colors
        pos, dur = track.progress(now)
        pygame.draw.rect(out, _mix(c3, colors[0], 0.45), (x, y, w, lh), border_radius=lh // 2)
        if dur > 0:
            fw = int(w * min(1.0, pos / dur))
            if fw > 0:
                pygame.draw.rect(out, c1, (x, y, max(fw, lh), lh), border_radius=lh // 2)
        else:
            gw = max(lh * 4, w // 5)
            phase = (now % 6.0) / 6.0
            phase = phase * phase * (3 - 2 * phase)
            gx = x - gw + int((w + gw) * phase)
            clip = out.get_clip()
            out.set_clip((x, y, w, lh))
            out.blit(self._glow_surf(gw, lh, c2), (gx, y))
            out.set_clip(clip)
        return pos, dur

    def draw(self, out: pygame.Surface, area: pygame.Rect, style: str, scale: float, track, now: float, colors):
        _bg, c1, c2, c3 = colors
        lh = max(3, int(5 * scale))
        size = max(14, int(22 * scale))
        if style == "stack":            # bar, below it time on the left, remaining on the right
            pos, dur = self._line(out, area.x, area.y, area.w, lh, track, now, colors)
            ty = area.y + lh + max(4, int(8 * scale))
            out.blit(self._text(_mmss(pos), size, c2), (area.x, ty))
            if dur > 0:
                rest = self._text("-" + _mmss(dur - pos), size, c2)
                out.blit(rest, (area.right - rest.get_width(), ty))
        else:                           # bar: time on the right in the middle, thin line at the edge
            line_y = area.y if style == "inline_top" else area.bottom - lh
            pos, dur = self._line(out, area.x, line_y, area.w, lh, track, now, colors)
            text = _mmss(pos) + (f" / {_mmss(dur)}" if dur > 0 else "")
            t = self._text(text, size, c2)
            out.blit(t, (area.right - t.get_width() - 32, area.y + (area.h - t.get_height()) // 2))
