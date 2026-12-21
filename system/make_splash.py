#!/usr/bin/env python3
"""Render the images for the boot splash (Plymouth) in the app's style:  make_splash.py TARGET_FOLDER

Runs with the app's Python environment (pygame, font from plinth.fonts). The images are landscape
and transparent; Plymouth rotates them to match the panel (video=…:panel_orientation in cmdline.txt).
  logo-text.png, wave00–39.png  logo at startup, the wave animated (from plymouth/logo.json + wordmark.svg)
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
# Startup: the logo, its wave moving gently through the swell (loading animation).
# logo.json / wordmark.svg come from tools/make_logo.py; the wave is drawn here in FRAMES phases.
import json  # noqa: E402
import math  # noqa: E402

here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plymouth")
geo = json.load(open(os.path.join(here, "logo.json")))
LOGO_W, FRAMES, SS = 640, 40, 4                 # width on the display, animation frames, supersampling
k = LOGO_W / geo["size"][0]
logo_h = round(geo["size"][1] * k)
text = pygame.image.load_sized_svg(os.path.join(here, "wordmark.svg"), (LOGO_W, logo_h))
pygame.image.save(text, os.path.join(out, "logo-text.png"))

wv = geo["wave"]
e0, e1, ep = wv["envelope"]
ink = pygame.Color(geo["ink"])
r = wv["stroke"] / 2 * k * SS
frame_w = math.ceil((wv["x0"] + wv["width"] + wv["stroke"]) * k)      # from the logo's left edge to the wave's end
n = int(wv["width"] * k * SS / 0.5)                                    # a dot every half pixel (supersampled)
for f in range(FRAMES):
    phase = 2 * math.pi * f / FRAMES
    big = pygame.Surface((frame_w * SS, logo_h * SS), pygame.SRCALPHA)
    for i in range(n + 1):
        t = i / n
        env = e0 + e1 * math.sin(math.pi * t) ** ep
        y = -math.sin(4 * math.pi * t - phase) * env                      # phase 0 = the wave of the logo
        x = (wv["x0"] + wv["width"] * t) * k * SS
        yy = (wv["y_mid"] + wv["half_height"] * y) * k * SS
        pygame.draw.circle(big, ink, (x, yy), r)
    pygame.image.save(pygame.transform.smoothscale(big, (frame_w, logo_h)), os.path.join(out, f"wave{f:02d}.png"))
print(f"Splash images in {out}")
