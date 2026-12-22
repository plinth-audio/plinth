"""Colour schemes. Selectable in the web interface (setting "palette"). The ids stay as they are (stored in settings)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    id: str
    name: str
    background: tuple[int, int, int]
    top: tuple[int, int, int]       # bar colour at the top
    bottom: tuple[int, int, int]    # bar colour at the bottom
    peak: tuple[int, int, int]
    dynamic: bool = False           # colours come at runtime (from the cover); these are only fallbacks

    def to_json(self) -> dict:
        hexc = lambda c: "#%02x%02x%02x" % c   # noqa: E731
        return {"id": self.id, "name": self.name, "background": hexc(self.background),
                "top": hexc(self.top), "bottom": hexc(self.bottom), "peak": hexc(self.peak), "dynamic": self.dynamic}


PALETTES = [
    Palette("weiss", "White", (0, 0, 0), (245, 245, 247), (110, 110, 115), (255, 255, 255)),
    Palette("bernstein", "Amber", (0, 0, 0), (255, 196, 92), (150, 70, 10), (255, 230, 170)),
    Palette("ozean", "Ocean", (0, 0, 0), (120, 220, 255), (20, 70, 160), (210, 245, 255)),
    Palette("sonnenuntergang", "Sunset", (0, 0, 0), (255, 120, 150), (90, 40, 170), (255, 210, 220)),
    Palette("vfd", "Blue-green", (0, 0, 0), (96, 255, 226), (0, 190, 172), (214, 255, 246)),
    # colours of the recognized cover; without recognition/cover like "White"
    Palette("cover", "From the cover", (0, 0, 0), (245, 245, 247), (110, 110, 115), (255, 255, 255), dynamic=True),
]
BY_ID = {p.id: p for p in PALETTES}
