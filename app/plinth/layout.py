"""Views made of layouts and widgets: states, grid, validation, templates and drawing.

A **view** (entry of the list the button cycles through) has one or more **layouts**. Which one is
visible is decided by the **state** of the stand (checked in this order):

    muted     microphone muted (switch on the housing)
    idle      idle: only silence, background noise or conversation for a while (global setting "Idle after")
    track     song recognized (title known, e.g. via ShazamIO)
    no_track  music, but no song recognized (also when recognition is off)

The first layout ("Default") shows all states no other layout claims. Every state
belongs to exactly one layout; if it is assigned to another one, it moves there.

    {"id": "l1", "name": "With cover", "states": ["track"], "widgets": [...]}

A layout is a grid of 24 × 6 cells (80 × 80 pixels each on the display) with **widgets**. A widget is
an instance of a widget class (base class `View`) with position, size, colour and its own values:

    {"id": "a1b2", "type": "spectrum", "x": 14, "y": 0, "w": 10, "h": 6, "palette": null, "settings": {...}}

- **Layers:** widgets may overlap freely. The order of the list is the order of the layers
  (first = bottom). Per widget: `opacity` (0–100 %), `blend` ("normal" or "lighten":
  the brighter one wins), `hidden` (hidden, not drawn).
- Widgets with `transparent = True` draw onto a transparent surface (layers below show through). Older
  ones fill their area black; by default they get "lighten" so that the black disappears.
- `palette`: None = colour of the view, otherwise its own.
- Widget ids are unique within a view (across all layouts).

The area of a view is usually the whole display; if the title is shown as a field next to it, the same grid is
laid into the smaller area (widgets are then created in the new size).
"""
from __future__ import annotations

import secrets
import traceback
from typing import Any, Callable

import pygame
from .surfaces import solid
from .i18n import tr

COLS, ROWS = 24, 6
MAX_WIDGETS = 12
MAX_LAYOUTS = 5
STATES = ("muted", "idle", "track", "no_track")          # order = priority
STATE_LABELS = {"muted": "Microphone muted", "idle": "Idle", "track": "Song recognized", "no_track": "Song not recognized"}
STANDARD = "Default"


def new_id() -> str:
    return secrets.token_hex(3)


def effective_states(layouts: list[dict]) -> dict[str, list[str]]:
    """Layout id → states it actually shows (the first one gets all the rest)."""
    taken: dict[str, str] = {}
    for lay in layouts[1:]:
        for s in lay.get("states", []):
            taken.setdefault(s, lay["id"])
    out = {lay["id"]: [] for lay in layouts}
    for s in STATES:
        out[taken.get(s, layouts[0]["id"])].append(s)
    return out


def resolve(layouts: list[dict], state: str) -> dict:
    """The layout that is visible in state `state`."""
    for lay in layouts[1:]:
        if state in lay.get("states", []):
            return lay
    return layouts[0]


def _overlap(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def rect_px(w: dict, size: tuple[int, int]) -> pygame.Rect:
    """Grid position → pixels in an area of size `size` (edges exactly adjacent, without gaps)."""
    W, H = size
    x0, x1 = round(w["x"] * W / COLS), round((w["x"] + w["w"]) * W / COLS)
    y0, y1 = round(w["y"] * H / ROWS), round((w["y"] + w["h"]) * H / ROWS)
    return pygame.Rect(x0, y0, x1 - x0, y1 - y0)


def check_geometry(w: dict, min_size: tuple[int, int] = (1, 1), name: str = "Widget"):
    for k in ("x", "y", "w", "h"):
        v = w.get(k)
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"\"{name}\": {k} must be a whole number")
    if w["x"] < 0 or w["y"] < 0 or w["x"] + w["w"] > COLS or w["y"] + w["h"] > ROWS:
        raise ValueError(f"\"{name}\" extends beyond the display")
    mw, mh = min_size
    if w["w"] < mw or w["h"] < mh:
        raise ValueError(f"\"{name}\" needs at least {mw} × {mh} cells")


def free_spot(widgets: list[dict], w: int, h: int, floating: set[str] = frozenset()) -> tuple[int, int] | None:
    """First free position for a new widget (from the top left, row by row); None = everything taken."""
    solid = [o for o in widgets if o["type"] not in floating and not o.get("hidden")]
    for y in range(ROWS - h + 1):
        for x in range(COLS - w + 1):
            cand = {"x": x, "y": y, "w": w, "h": h}
            if all(not _overlap(cand, o) for o in solid):
                return x, y
    return None


def main_widget(widgets: list[dict]) -> dict | None:
    """The "main widget" of a layout (the largest) – for the simple list in the web interface."""
    if not widgets:
        return None
    return max(widgets, key=lambda w: (w["w"] * w["h"], -widgets.index(w)))


# ---------- templates ----------
# Each template: name, colour and layouts (the first one is "Default"). If a widget type is missing (plugin off), it is
# left out when creating. An idle layout with a clock is added by the store itself (see settings.idle_layout).
def _w(type_: str, x: int, y: int, w: int, h: int, **settings) -> dict:
    return {"type": type_, "x": x, "y": y, "w": w, "h": h, "settings": settings}


def _l(name: str, states: list[str], *widgets: dict) -> dict:
    return {"name": name, "states": states, "widgets": list(widgets)}


TEMPLATES: dict[str, dict] = {
    "spectrum": {"name": "Spectrum only", "palette": "ozean", "layouts": [
        _l(STANDARD, [], _w("spectrum", 0, 0, 24, 6))]},
    "cover_spectrum": {"name": "Cover + spectrum", "palette": "cover", "layouts": [
        _l(STANDARD, [], _w("clock", 0, 0, 14, 6, date=True), _w("spectrum", 14, 0, 10, 6)),
        _l("With cover", ["track"], _w("cover", 0, 0, 6, 6), _w("title", 6, 0, 8, 4), _w("progress", 6, 4, 8, 2),
           _w("spectrum", 14, 0, 10, 6)),
    ]},
    "big_title": {"name": "Big title", "palette": "cover", "layouts": [
        _l(STANDARD, [], _w("spectrum", 0, 0, 24, 6)),
        _l("With title", ["track"], _w("cover", 0, 0, 6, 6), _w("title", 6, 0, 18, 5, size="l"),
           _w("progress", 6, 5, 18, 1)),
    ]},
    "turntable": {"name": "Turntable", "palette": "cover", "layouts": [
        _l(STANDARD, [], _w("turntable", 0, 0, 6, 6), _w("spectrum", 6, 0, 18, 6)),
        _l("With title", ["track"], _w("turntable", 0, 0, 6, 6), _w("title", 6, 0, 10, 4), _w("progress", 6, 4, 10, 2),
           _w("spectrum", 16, 0, 8, 6)),
    ]},
    "spectrum_fade": {"name": "Spectrum with gradient", "palette": "cover", "layouts": [
        _l(STANDARD, [], _w("spectrum", 0, 0, 24, 6)),
        _l("With title", ["track"], _w("spectrum", 0, 0, 24, 6),
           _w("fill", 0, 0, 16, 6, stops=[{"pos": 0, "color": "#000000", "alpha": 100},
                                          {"pos": 45, "color": "#000000", "alpha": 100},
                                          {"pos": 100, "color": "#000000", "alpha": 0}]),
           _w("cover", 0, 0, 6, 6), _w("title", 6, 1, 10, 4)),
    ]},
    "glow": {"name": "Glow line", "palette": "bernstein", "layouts": [
        _l(STANDARD, [], _w("glow", 0, 0, 24, 6)),
        _l("With title", ["track"], _w("glow", 0, 0, 24, 6), _w("cover", 0, 0, 5, 6), _w("title", 5, 0, 9, 4)),
    ]},
    "vfd": {"name": "Hi-fi display", "palette": "vfd", "layouts": [
        _l(STANDARD, [], _w("vfd", 0, 0, 24, 6)),
        _l("With title", ["track"], _w("cover", 0, 0, 6, 6), _w("title", 6, 0, 7, 6, valign="center"),
           _w("vfd", 13, 0, 11, 6)),
    ]},
    "clock": {"name": "Calm clock", "palette": "weiss", "layouts": [_l(STANDARD, [], _w("clock", 0, 0, 24, 6))]},
    "wordclock": {"name": "Word clock", "palette": "weiss", "layouts": [_l(STANDARD, [], _w("wordclock", 0, 0, 24, 6))]},
    "rainclock": {"name": "Rain on the window", "palette": "weiss", "layouts": [
        _l(STANDARD, [], _w("wordclock", 0, 0, 24, 6), _w("rain", 0, 0, 24, 6))]},
    "christmas": {"name": "Winter evening", "palette": "weiss", "layouts": [
        _l(STANDARD, [], _w("clock", 0, 0, 24, 6), _w("snow", 0, 0, 24, 6), _w("lights", 0, 0, 24, 2))]},
    "fireplace": {"name": "Fireplace", "palette": "weiss", "layouts": [
        _l(STANDARD, [], _w("fire", 0, 0, 24, 6), _w("lights", 0, 0, 24, 2, colors="warm"))]},
    "snowglobe": {"name": "Snow globe", "palette": "weiss", "layouts": [
        _l(STANDARD, [], _w("clock", 0, 0, 24, 6), _w("snow", 0, 0, 24, 6, mode="globe"))]},
    "lava": {"name": "Lava lamp", "palette": "bernstein", "layouts": [_l(STANDARD, [], _w("lava", 0, 0, 24, 6))]},
    "stats": {"name": "Listening stats", "palette": "bernstein", "layouts": [_l(STANDARD, [], _w("stats", 0, 0, 24, 6))]},
    "shelf": {"name": "Record shelf", "palette": "weiss", "layouts": [_l(STANDARD, [], _w("shelf", 0, 0, 24, 6))]},
    "discogs": {"name": "My collection (Discogs)", "palette": "weiss",
                "layouts": [_l(STANDARD, [], _w("discogs", 0, 0, 24, 6))]},
    "discogs_band": {"name": "Collection as a ticker", "palette": "weiss",
                     "layouts": [_l(STANDARD, [], _w("discogs", 0, 0, 24, 6, style="band"))]},
    "flipclock": {"name": "Flip clock", "palette": "weiss", "layouts": [_l(STANDARD, [], _w("flipclock", 0, 0, 24, 6))]},
    "ledtext": {"name": "LED ticker", "palette": "weiss", "layouts": [_l(STANDARD, [], _w("ledtext", 0, 0, 24, 6))]},
    "xmas": {"name": "Christmas village", "palette": "weiss", "layouts": [_l(STANDARD, [], _w("xmas", 0, 0, 24, 6))]},
}


# ---------- drawing ----------
TILE_W, TILE_H = 64, 60      # tiles for unchanged transparent layers


def alpha_tiles(surf: pygame.Surface):
    """Split a transparent surface into tiles: empty (skip), opaque (copy) or mixed.
    Returns (opaque copy without alpha, [(rect, opaque?)…]) – adjacent tiles of the same kind
    merged. On the Pi, alpha blending costs many times more than copying."""
    w, h = surf.get_size()
    a = pygame.surfarray.pixels_alpha(surf)
    blk = None
    try:
        runs = []
        for y in range(0, h, TILE_H):
            th = min(TILE_H, h - y)
            cur = None
            for x in range(0, w, TILE_W):
                blk = a[x:x + TILE_W, y:y + th]
                lo, hi = int(blk.min()), int(blk.max())
                kind = 0 if hi == 0 else (2 if lo == 255 else 1)
                if cur is not None and cur[1] == kind:
                    cur[0].width = min(x + TILE_W, w) - cur[0].x
                else:
                    cur = [pygame.Rect(x, y, min(TILE_W, w - x), th), kind]
                    runs.append(cur)
    finally:
        del a, blk                  # release the arrays, otherwise the surface stays locked
    opaque = solid((w, h))
    opaque.blit(surf, (0, 0))
    return opaque, [(r, kind == 2) for r, kind in runs if kind]


def compose(out: pygame.Surface, surf: pygame.Surface, pos, opacity: int, blend: str, alpha: bool):
    """Put a layer onto the image: opacity (0–100) and blend mode ("normal" or "lighten")."""
    if opacity <= 0:
        return
    if blend == "lighten":
        # the brighter wins; darken transparent surfaces by their alpha first (soft edges)
        src = surf.premul_alpha() if alpha else surf
        if opacity < 100:
            if src is surf:
                src = surf.copy()
            v = round(255 * opacity / 100)
            src.fill((v, v, v), special_flags=pygame.BLEND_RGB_MULT)
        out.blit(src, pos, special_flags=pygame.BLEND_RGB_MAX)
    elif opacity < 100:
        surf.set_alpha(round(255 * opacity / 100))
        out.blit(surf, pos)
        surf.set_alpha(255 if alpha else None)
    else:
        out.blit(surf, pos)


class SlotRenderer:
    """Draws one layout of a view: keeps an instance of its class and its own drawing surface per widget
    (widgets with afterglow see their own previous image that way). Invisible widgets are not drawn."""

    def __init__(self, uid: str, size: tuple[int, int], make: Callable[[dict, tuple[int, int], Any], Any],
                 log=print):
        self.uid = uid
        self.size = size
        self.make = make                # (widget entry, size, palette) → instance; raises on errors
        self.log = log
        self.items: dict[str, dict] = {}     # widget id → {"inst", "surf", "rect", "state"}
        self.broken: set[str] = set()
        self._visible: set[str] = set()

    def sync(self, widgets: list[dict], palette_for: Callable[[dict], Any], available: set[str]):
        """Adapt the instances to the list: create new ones, remove, take over position/colour/values."""
        keep = set()
        for w in widgets:
            if w["type"] not in available:
                continue
            wid = w["id"]
            keep.add(wid)
            rect = rect_px(w, self.size)
            pal = palette_for(w)
            state = (w["type"], pal, dict(w["settings"]))
            item = self.items.get(wid)
            if item is not None and (item["rect"].size != rect.size or item["state"][0] != w["type"]):
                item = None                  # new size or other type: create anew
            if item is None:
                self.broken.discard(wid)
                try:
                    inst = self.make(w, rect.size, pal)
                except Exception:  # noqa: BLE001 – a broken widget must not stop the app
                    self._fail(wid, w, "creation")
                    self.items.pop(wid, None)
                    continue
                floating = bool(getattr(inst, "floating", False))
                alpha = floating or bool(getattr(inst, "transparent", False))   # transparent surface
                surf = pygame.Surface(rect.size, pygame.SRCALPHA) if alpha else solid(rect.size)
                self.items[wid] = {"inst": inst, "surf": surf, "rect": rect, "state": state, "alpha": alpha,
                                   "want_alpha": alpha, "floating": floating}
                self._visible.discard(wid)
                continue
            item["rect"] = rect
            old = item["state"]
            if old[1] != pal:
                self._call(wid, w, lambda: item["inst"].set_palette(pal), "colour change")
            if old[2] != state[2]:
                self._call(wid, w, item["inst"].settings_changed, "settings change")
            item["state"] = state
        for wid in list(self.items):
            if wid not in keep:
                del self.items[wid]
                self._visible.discard(wid)

    def _fail(self, wid: str, w: dict, what: str):
        self.broken.add(wid)
        self.log(f"Widget \"{w['type']}\" ({self.uid}/{wid}): error during {what}:\n{traceback.format_exc(limit=5)}")

    def _call(self, wid, w, fn, what) -> bool:
        try:
            fn()
            return True
        except Exception:  # noqa: BLE001
            self._fail(wid, w, what)
            return False

    def activate(self):
        self._visible.clear()               # at the next draw every visible widget gets activate()

    def fps(self, widgets: list[dict], default: int) -> int:
        # floating widgets without a message (showing False) don't count – otherwise the calm clock would run at 30 fps
        rates = [getattr(self.items[w["id"]]["inst"], "fps", None) or default
                 for w in widgets if w["id"] in self.items and not w.get("hidden")
                 and getattr(self.items[w["id"]]["inst"], "showing", True) is not False]
        return max(rates) if rates else default

    def _bottom(self, widgets: list[dict]):
        """Bottom visible layer, if it is opaque (100 %, normal, not floating): it draws onto a
        surface without alpha – below it there is only black anyway. Saves the expensive alpha blending on the Pi."""
        for w in widgets:
            if w.get("hidden"):
                continue
            item = self.items.get(w["id"])
            # "lighten" over pure black is the same as "normal" – so it counts too
            if (item is None or w["id"] in self.broken or item["floating"] or int(w.get("opacity", 100)) < 100
                    or w.get("blend", "normal") not in ("normal", "lighten")):
                return None
            return w["id"]
        return None

    def draw(self, out: pygame.Surface, widgets: list[dict], frame, dt: float, error_font=None):
        bottom = self._bottom(widgets)
        for wid, item in self.items.items():   # surface kind matching the position (only changes when layers change)
            alpha = item["want_alpha"] and wid != bottom
            if alpha != item["alpha"]:
                size = item["surf"].get_size()
                item["surf"] = pygame.Surface(size, pygame.SRCALPHA) if alpha else solid(size)
                item["alpha"] = alpha
        full = bottom is not None and self.items[bottom]["rect"] == pygame.Rect((0, 0), self.size)
        if not full:
            out.fill((0, 0, 0))
        # Bottom layer over the whole area that redraws every frame completely (full_redraw): draw directly into the
        # output image instead of into its own surface + copying (saves ≈ 4–6 ms per frame on the Pi)
        direct = bottom if full and getattr(self.items[bottom]["inst"], "full_redraw", False) else None
        now_visible = set()
        for w in widgets:                    # order = layers, first at the bottom
            wid = w["id"]
            if w.get("hidden"):
                continue
            item = self.items.get(wid)
            if item is None or wid in self.broken:
                if error_font is not None and (item is not None or wid in self.broken):
                    r = rect_px(w, self.size)
                    msg = error_font.render(tr("Error – see log"), True, (160, 70, 60))
                    out.blit(msg, msg.get_rect(center=r.center))
                continue
            now_visible.add(wid)
            if wid not in self._visible:
                self._call(wid, w, item["inst"].activate, "activation")
            if wid == direct:
                self._call(wid, w, lambda: item["inst"].draw(out, frame, dt), "drawing")
                continue
            ret = []
            if self._call(wid, w, lambda: ret.append(item["inst"].draw(item["surf"], frame, dt)), "drawing"):
                if getattr(item["inst"], "showing", True) is False:
                    continue
                opacity = int(w.get("opacity", 100))
                blend = "normal" if wid == bottom else w.get("blend", "normal")
                if item["alpha"] and ret[0] is False and opacity >= 100 and blend == "normal":
                    # draw() reports "unchanged": split into tiles once, then only blend what is needed
                    if item.get("tiles_of") is not item["surf"]:
                        item["tiles"], item["tiles_of"] = alpha_tiles(item["surf"]), item["surf"]
                    opaque, runs = item["tiles"]
                    x0, y0 = item["rect"].topleft
                    for r, full_tile in runs:
                        out.blit(opaque if full_tile else item["surf"], (x0 + r.x, y0 + r.y), r)
                    continue
                item["tiles_of"] = None
                compose(out, item["surf"], item["rect"].topleft, opacity, blend, item["alpha"])
        self._visible = now_visible
