"""Base for all widgets – also for your own. Guide: docs/extend/widgets.md

A widget is a class that inherits from `View` (same thing: `Widget`), has a unique `id` and
implements `draw()`. Users put views together from widgets (grid 24 × 6, see layout.py); every widget
draws onto its own surface – from 1920 × 480 (the whole display) down to a few cells of 80 × 80 pixels.
Always use self.w/self.h. The app takes care of rotation and scaling for the real panel.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pygame

from ..analysis import Frame
from ..palettes import Palette
from ..settings import Setting

API_VERSION = 3   # 2: widgets (min_size, aspect, category, needs_track). 3: title sources (tracksource.py). Older plugins keep working.


@dataclass
class ViewContext:
    size: tuple[int, int]          # drawing area (width, height), usually 1920 × 480, also smaller
    palette: Palette               # current palette
    bands: int                     # number of spectrum bands in Frame.bands
    samplerate: int                # sample rate of the audio source
    settings: dict[str, Any] = field(default_factory=dict)   # settings of this widget (from the web interface)


class View:
    id: str = ""          # unique, lowercase, without spaces, e.g. "spectrum"
    name: str = ""        # display name, e.g. "Spectrum"
    order: int = 100      # order when cycling through (smaller = earlier)
    fps: int | None = None  # maximum frame rate; None = default (30). Calm views e.g. 2 → saves power
    default_palette: str = "weiss"   # palette for newly created views of this effect ("cover" = from the cover; "weiss" = white)
    max_slots: int | None = None     # at most this many views of this effect (None = any number)
    auto_add: bool = True            # create a view automatically during first setup
    # Settings of this widget. The web interface builds controls from them automatically.
    settings_schema: list[Setting] = []
    # --- as a widget in the layout (grid 24 × 6, one cell = 80 × 80 pixels) ---
    min_size: tuple[int, int] = (4, 2)   # smallest size in cells (width, height)
    default_size: tuple[int, int] = (8, 6)  # size when adding
    aspect: float | None = None          # fixed aspect ratio width/height (e.g. 1.0 for the cover), otherwise free
    category: str = "klang"              # group in the widget bar: "klang" (sound), "lied" (song) or "sonstiges" (other)
    needs_track: bool = False            # only shows something with a recognized song (song widget)
    floating: bool = False               # floats above other widgets (may cover them), e.g. notification
    uses_palette: bool = True            # False: palette doesn't matter → the web interface shows no colour choice
    calm: bool = False                   # True: fits the idle state (clock, fireplace …) → no idle clock layout needed
    transparent: bool = False            # True: gets a transparent surface, layers below show through
    # draw() may return False = "surface unchanged since the last frame" (nothing drawn). Then the app splits
    # a transparent surface into tiles once and afterwards only blends the semi-transparent ones.
    full_redraw: bool = False            # True: draw() paints the whole surface every frame (nothing of the last frame
                                         # stays). Then the app may draw it directly into the output image as the bottom layer.
                                         # (then clear with self.clear(surf) instead of surf.fill(...))

    def __init__(self, ctx: ViewContext):
        self.ctx = ctx
        self.w, self.h = ctx.size
        self.palette = ctx.palette

    def clear(self, surf: pygame.Surface) -> None:
        """Clear the surface: transparent (if transparent) or in the background colour of the palette."""
        if surf.get_flags() & pygame.SRCALPHA:
            surf.fill((0, 0, 0, 0))
        else:
            surf.fill(self.palette.background)

    def setting(self, key: str) -> Any:
        """Current value of one of its own settings (always up to date, also after a change in the web interface)."""
        if key in self.ctx.settings:
            return self.ctx.settings[key]
        return next(s.default for s in self.settings_schema if s.key == key)

    def settings_changed(self) -> None:
        """A setting of this widget was changed. Recreate precomputed things here."""

    def set_palette(self, palette: Palette) -> None:
        """The palette changed. Recreate precomputed things here."""
        self.palette = palette

    def activate(self) -> None:
        """The widget is becoming visible (e.g. reset its state)."""

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float) -> None:
        """Draw one frame. surf: drawing surface (still contains the previous frame),
        frame: audio analysis, dt: seconds since the last frame."""
        raise NotImplementedError
