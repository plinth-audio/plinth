#!/usr/bin/env python3
"""Render the images for the boot splash (Plymouth) in the app's style:  make_splash.py TARGET_FOLDER

Runs with the app's Python environment (pygame, font from plinth.fonts). The images are landscape
and transparent; Plymouth rotates them to match the panel (video=…:panel_orientation in cmdline.txt).
  bar00–24.png  loading animation at startup (no text)
  reboot-<lang>.png  on restart     off-<lang>.png  on shutdown   (one per language of the stand)
  reboot.png, off.png  English copies; the root helper (splash-language) replaces them with the stand's language
The app shows the same text on shutdown/restart (__main__.py, draw_overlay) → seamless transition.
"""
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((1, 1))
from plinth import fonts, i18n  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out, exist_ok=True)


def render(name: str, lines: list[tuple[str, int, int, str]], gap: int = 12):
    surfs = [fonts.font(size, weight).render(text, True, (grey, grey, grey)) for text, size, grey, weight in lines]
    w = max(s.get_width() for s in surfs)
    h = sum(s.get_height() for s in surfs) + gap * (len(surfs) - 1)
    img = pygame.Surface((w, h), pygame.SRCALPHA)
    y = 0
    for s in surfs:
        img.blit(s, ((w - s.get_width()) // 2, y))
        y += s.get_height() + gap
    pygame.image.save(img, os.path.join(out, name))



for lang in i18n.LANGUAGES:
    t = lambda text: i18n.tr(text, lang)  # noqa: E731
    for suffix in ([f"-{lang}", ""] if lang == "en" else [f"-{lang}"]):
        render(f"reboot{suffix}.png", [(t("Restarting …"), 44, 170, "Light")])
        render(f"off{suffix}.png", [(t("Switched off"), 44, 90, "Light"),
                                    (t("Press the button on the right to switch on"), 24, 55, "Regular")])
# Loading animation at startup: five narrow level bars that breathe like quiet music. The bars as ready-made
# images in LEVELS heights (rounded ends stay round), the Plymouth script picks the height per frame.
BAR_W, BAR_MIN, BAR_MAX, LEVELS = 8, 8, 56, 25
for k in range(LEVELS):
    h = round(BAR_MIN + (BAR_MAX - BAR_MIN) * k / (LEVELS - 1))
    big = pygame.Surface((BAR_W * 4, h * 4), pygame.SRCALPHA)
    pygame.draw.rect(big, (205, 205, 205, 255), big.get_rect(), border_radius=BAR_W * 2)
    pygame.image.save(pygame.transform.smoothscale(big, (BAR_W, h)), os.path.join(out, f"bar{k:02d}.png"))
print(f"Splash images in {out}")
