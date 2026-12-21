"""Helper surfaces with a fixed format.

`pygame.Surface(size)` takes over the window's format. Depending on the system that has an alpha channel (e.g. on a
Mac: ARGB) – then text and images with transparency drawn onto it leave holes in the alpha channel, and
on transparent layers they show up as black boxes. So always use `solid()` for opaque helper surfaces
(or `pygame.SRCALPHA` for transparent ones).
"""
from __future__ import annotations

import pygame

OPAQUE_MASKS = (0xFF0000, 0x00FF00, 0x0000FF, 0)


def solid(size) -> pygame.Surface:
    """Opaque 32-bit surface without an alpha channel, independent of the window format."""
    return pygame.Surface(size, 0, 32, OPAQUE_MASKS)
