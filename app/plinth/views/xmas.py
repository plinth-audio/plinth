"""Widget "Christmas village": a snowy village at night, with falling snow, shooting stars and Father Christmas,
who crosses the sky with his sleigh every now and then.

Everything is drawn by this file, there are no picture files. Frugal for the Pi: the landscape is painted once, in
its own thread (it takes a moment there). After that every frame only repairs the places where something was moving
and draws the moving things again as small prepared images.
"""
from __future__ import annotations

import math
import random
import threading

import numpy as np
import pygame

from ..analysis import Frame
from ..settings import Setting
from ..surfaces import solid
from .base import View, ViewContext

SS = 3                                         # small things are drawn this much larger and then scaled down
PRE = pygame.BLEND_PREMULTIPLIED
ADD = pygame.BLEND_RGB_ADD

FLAKES = {"none": 0, "few": 60, "mid": 120, "many": 210}      # at 1920 × 480
WARM = (255, 196, 96)
BULBS = ((255, 70, 60), (255, 205, 80), (90, 190, 255), (120, 235, 120))


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


# ---------------------------------------------------------------- small pictures
class _Pen:
    """Draws in units of a 480 pixel high display onto an enlarged transparent surface."""

    def __init__(self, w: float, h: float, k: float):
        self.s = k * SS
        self.size = (max(1, math.ceil(w * k)), max(1, math.ceil(h * k)))
        self.img = pygame.Surface((self.size[0] * SS, self.size[1] * SS), pygame.SRCALPHA)

    def poly(self, color, pts):
        pygame.draw.polygon(self.img, color, [(x * self.s, y * self.s) for x, y in pts])

    def ellipse(self, color, cx, cy, rx, ry):
        s = self.s
        pygame.draw.ellipse(self.img, color, ((cx - rx) * s, (cy - ry) * s, max(1, 2 * rx * s), max(1, 2 * ry * s)))

    def rect(self, color, x, y, w, h, r=0.0):
        s = self.s
        pygame.draw.rect(self.img, color, (x * s, y * s, max(1, w * s), max(1, h * s)), border_radius=round(r * s))

    def line(self, color, pts, width):
        """Line with round ends and corners."""
        r = max(0.5, width * self.s / 2)
        p = [(x * self.s, y * self.s) for x, y in pts]
        for a, b in zip(p, p[1:]):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            nx, ny = -(b[1] - a[1]) / d * r, (b[0] - a[0]) / d * r
            pygame.draw.polygon(self.img, color, [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny),
                                                  (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)])
        for q in p:
            pygame.draw.circle(self.img, color, q, r)

    def done(self) -> pygame.Surface:
        """Finished picture in the right size; blit it with BLEND_PREMULTIPLIED (no dark fringes)."""
        return pygame.transform.smoothscale(self.img.premul_alpha(), self.size)


def _spot(r: float, color, strength: float = 1.0, power: float = 2.0) -> pygame.Surface:
    """Round soft light on black, to be added to the picture."""
    n = max(3, math.ceil(r) * 2 + 1)
    c = np.arange(n) - n // 2
    f = np.clip(1 - np.hypot(c[:, None], c[None, :]) / max(1.0, r), 0, 1) ** power * strength
    img = solid((n, n))
    pygame.surfarray.pixels3d(img)[:] = np.clip(f[..., None] * np.array(color), 0, 255).astype(np.uint8)
    return img


def _soft(r: float, color, alpha: float) -> pygame.Surface:
    """Round soft dot (flake, smoke) with premultiplied alpha."""
    n = max(3, math.ceil(r * 1.5) * 2 + 1)
    c = np.arange(n) - n // 2
    f = np.exp(-(c[:, None] ** 2 + c[None, :] ** 2) / (2 * (r * 0.62) ** 2)) * alpha
    img = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.surfarray.pixels3d(img)[:] = (f[..., None] * np.array(color)).astype(np.uint8)
    pygame.surfarray.pixels_alpha(img)[:] = (f * 255).astype(np.uint8)
    return img


def _pine(k: float, h: float, rng: random.Random, near: float) -> pygame.Surface:
    """Snow-covered fir tree; near: 0 = far away and bluish, 1 = close and dark."""
    w = h * 0.56
    p = _Pen(w, h, k)
    cx = w / 2
    dark, green = _mix((52, 74, 116), (9, 22, 36), near), _mix((66, 92, 134), (24, 52, 62), near)
    snow, shade = _mix((128, 152, 198), (196, 214, 242), near), _mix((98, 122, 172), (120, 146, 194), near)
    p.rect((*_mix(dark, (40, 26, 24), near), 255), cx - h * 0.02, h * 0.88, h * 0.04, h * 0.12)
    tiers = 8 if h > 90 else 6
    for i in range(tiers):
        f = i / tiers
        half = (w / 2 - 2) * (1 - f) ** 0.85
        bottom = h * (0.94 - 0.84 * f)
        top = max(2, bottom - h * (0.27 - 0.09 * f))
        teeth = max(3, round(half / (h * 0.035)))
        edge = []
        for j in range(teeth * 2 + 1):
            x = half - 2 * half * j / (teeth * 2)
            y = bottom - h * 0.035 * (abs(x) / max(1, half)) ** 2 + (h * 0.022 if j % 2 == 0 else -h * 0.012)
            edge.append((cx + x, y + rng.uniform(-0.006, 0.006) * h))
        p.poly((*dark, 255), [(cx, top)] + edge)
        p.poly((*green, 255), [(cx, top)] + [(cx + (x - cx) * 0.8 - half * 0.08, y - h * 0.022) for x, y in edge])
        # snow lies on the branches: more towards the tips
        for side in (-1, 1):
            for t in (0.3, 0.52, 0.74, 0.93):
                t += rng.uniform(-0.05, 0.05)
                x = cx + side * half * t
                y = top + (bottom - top) * t - h * 0.012
                rx, ry = half * rng.uniform(0.13, 0.2) + h * 0.008, h * rng.uniform(0.012, 0.018)
                p.ellipse((*shade, 255), x, y + ry * 0.7, rx, ry)
                p.ellipse((*snow, 255), x - rx * 0.1, y, rx * 0.92, ry)
    p.ellipse((*snow, 255), cx, h * 0.035, h * 0.012, h * 0.03)
    return p.done()


def _window(p: _Pen, x, y, w, h):
    p.rect((74, 44, 34, 255), x - 1.2, y - 1.2, w + 2.4, h + 2.4)
    p.rect((255, 206, 112, 255), x, y, w, h)
    p.rect((255, 236, 172, 255), x + w * 0.15, y + h * 0.35, w * 0.7, h * 0.65)
    p.line((96, 56, 36, 255), [(x + w / 2, y), (x + w / 2, y + h)], 0.9)
    p.line((96, 56, 36, 255), [(x, y + h * 0.45), (x + w, y + h * 0.45)], 0.9)
    p.rect((214, 226, 246, 255), x - 1.6, y + h + 0.6, w + 3.2, 1.6, 0.8)


SNOW, SNOW_SHADE = (206, 220, 245), (128, 150, 198)


def _house(k: float, w: float, h: float, wall, gable: bool) -> tuple[pygame.Surface, list]:
    """Little house and its windows (x, y, width) for the light around them."""
    pw, ph = w + 16, h + 14
    p = _Pen(pw, ph, k)
    x0, y1 = 8, ph
    side = _mix(wall, (10, 12, 34), 0.45)
    lights = []
    eave = ph - h * 0.5
    if gable:
        p.rect((78, 52, 50, 255), x0 + w * 0.68, 7, 8, h * 0.4)                      # chimney
        p.rect((*SNOW, 255), x0 + w * 0.68 - 1, 4.5, 10, 4.5, 2)
        p.poly((*wall, 255), [(x0, y1), (x0, eave), (x0 + w / 2, 12), (x0 + w, eave), (x0 + w, y1)])
        for i in range(1, 6):                                                          # boards
            yy = eave + (y1 - eave) * i / 6
            p.line((*side, 255), [(x0, yy), (x0 + w, yy)], 0.6)
        for d, c in ((3.0, SNOW_SHADE), (0.0, SNOW)):
            p.line((*c, 255), [(x0 - 5, eave + 5 + d), (x0 + w / 2, 9 + d), (x0 + w + 5, eave + 5 + d)], 7)
        ww = w * 0.17
        for fx in (0.17, 0.66):
            _window(p, x0 + w * fx, eave + h * 0.12, ww, h * 0.2)
            lights.append((x0 + w * fx + ww / 2, eave + h * 0.22, ww))
        _window(p, x0 + w * 0.5 - ww * 0.4, eave - h * 0.2, ww * 0.8, h * 0.14)
        lights.append((x0 + w / 2, eave - h * 0.13, ww * 0.8))
        p.rect((58, 32, 30, 255), x0 + w * 0.43, y1 - h * 0.27, w * 0.14, h * 0.27, 1.5)
        p.ellipse((44, 110, 66, 255), x0 + w * 0.5, y1 - h * 0.18, 2.6, 2.6)            # wreath
        p.ellipse((58, 32, 30, 255), x0 + w * 0.5, y1 - h * 0.18, 1.2, 1.2)
    else:
        p.rect((78, 52, 50, 255), x0 + w * 0.2, 5, 9, h * 0.4)
        p.rect((*SNOW, 255), x0 + w * 0.2 - 1, 2.5, 11, 4.5, 2)
        p.rect((*wall, 255), x0, eave, w, y1 - eave)
        for i in range(1, 6):
            yy = eave + (y1 - eave) * i / 6
            p.line((*side, 255), [(x0, yy), (x0 + w, yy)], 0.6)
        p.poly((*SNOW_SHADE, 255), [(x0 - 6, eave + 5), (x0 + w * 0.09, 15), (x0 + w * 0.91, 15), (x0 + w + 6, eave + 5)])
        p.poly((*SNOW, 255), [(x0 - 5, eave), (x0 + w * 0.09, 12), (x0 + w * 0.91, 12), (x0 + w + 5, eave)])
        p.line((*SNOW, 255), [(x0 - 4, eave + 1), (x0 + w + 4, eave + 1)], 5)
        p.line((*SNOW, 255), [(x0 + w * 0.1, 13), (x0 + w * 0.9, 13)], 4)
        n = max(2, round(w / 24))
        ww = min(12, w / n * 0.42)
        door = n // 2
        for i in range(n):
            cx = x0 + w * (i + 0.5) / n
            if i == door:
                p.rect((58, 32, 30, 255), cx - ww * 0.45, y1 - h * 0.31, ww * 0.9, h * 0.31, 1.5)
                continue
            _window(p, cx - ww / 2, eave + h * 0.15, ww, h * 0.2)
            lights.append((cx, eave + h * 0.25, ww))
    return p.done(), lights


def _church(k: float) -> tuple[pygame.Surface, list]:
    p = _Pen(120, 150, k)
    wall, side = (120, 112, 132), (84, 80, 108)
    p.rect((*wall, 255), 40, 96, 74, 54)
    p.poly((*SNOW_SHADE, 255), [(34, 101), (46, 66), (106, 66), (118, 101)])
    p.poly((*SNOW, 255), [(35, 97), (46, 64), (106, 64), (117, 97)])
    p.rect((*side, 255), 14, 62, 30, 88)
    p.rect((*wall, 255), 14, 62, 21, 88)
    p.poly((*SNOW_SHADE, 255), [(9, 65), (29, 10), (49, 65)])
    p.poly((*SNOW, 255), [(9, 64), (28, 12), (36, 64)])
    p.line((236, 200, 110, 255), [(29, 2), (29, 12)], 1.4)
    p.line((236, 200, 110, 255), [(26, 5), (32, 5)], 1.4)
    lights = []
    for x in (56, 76, 96):
        p.rect((255, 206, 112, 255), x, 112, 8, 22, 4)
        p.line((96, 70, 60, 255), [(x + 4, 113), (x + 4, 134)], 0.8)
        lights.append((x + 4, 122, 9))
    p.ellipse((255, 214, 130, 255), 25, 78, 5, 5)                                       # clock
    p.line((70, 50, 50, 255), [(25, 78), (25, 74.5)], 0.9)
    p.line((70, 50, 50, 255), [(25, 78), (27.6, 79)], 0.9)
    lights.append((25, 78, 8))
    p.rect((74, 44, 40, 255), 19, 126, 13, 24, 6)
    return p.done(), lights


def _snowman(k: float) -> pygame.Surface:
    p = _Pen(64, 84, k)
    for cy, r in ((63, 19), (38, 14), (19, 10)):
        p.ellipse((134, 156, 204, 255), 32, cy, r, r * 0.97)
        p.ellipse((222, 232, 250, 255), 33.5, cy - 1.2, r * 0.86, r * 0.85)
    p.line((62, 42, 38, 255), [(19, 38), (6, 28), (3, 21)], 1.8)
    p.line((62, 42, 38, 255), [(6, 28), (1, 29)], 1.4)
    p.line((62, 42, 38, 255), [(45, 38), (58, 30), (62, 32)], 1.8)
    p.line((62, 42, 38, 255), [(58, 30), (59, 22)], 1.4)
    p.line((198, 44, 48, 255), [(23, 27.5), (32, 30.5), (41, 27.5)], 4.6)                  # scarf
    p.line((172, 34, 42, 255), [(38, 29), (41, 43)], 4.4)
    p.rect((26, 26, 40, 255), 24.5, 0.5, 15, 11, 1)                                     # hat
    p.rect((26, 26, 40, 255), 20, 10, 24, 2.8, 1.2)
    p.rect((198, 44, 48, 255), 24.5, 7.4, 15, 2.6)
    for x in (29, 36):
        p.ellipse((24, 24, 36, 255), x, 17, 1.3, 1.5)
    p.poly((244, 142, 48, 255), [(33, 19.2), (43, 21.5), (33, 22.4)])
    for y in (36, 42):
        p.ellipse((40, 40, 56, 255), 33, y, 1.4, 1.4)
    return p.done()


def _lantern(k: float) -> pygame.Surface:
    p = _Pen(30, 120, k)
    p.line((24, 28, 46, 255), [(15, 34), (15, 119)], 3)
    p.rect((24, 28, 46, 255), 10, 32, 10, 4, 1)
    p.poly((255, 216, 128, 255), [(9, 14), (21, 14), (19, 32), (11, 32)])
    p.line((24, 28, 46, 255), [(9, 14), (11, 32)], 1.2)
    p.line((24, 28, 46, 255), [(21, 14), (19, 32)], 1.2)
    p.line((24, 28, 46, 255), [(15, 14), (15, 32)], 0.9)
    p.poly((24, 28, 46, 255), [(6, 14), (15, 5), (24, 14)])
    p.line((*SNOW, 255), [(8, 11), (15, 4.5), (22, 11)], 3.2)
    return p.done()


# ---------------------------------------------------------------- the sleigh
SLEIGH = (372, 96)          # size in units, flying to the right
NOSE = (361, 35)


def _reindeer(p: _Pen, x: float, y: float, phase: float, lead: bool):
    """Reindeer in gallop; x, y: middle of the body."""
    coat, dark, light = (150, 98, 62, 255), (104, 66, 46, 255), (214, 180, 140, 255)
    sw = math.sin(phase)
    for far, off in ((True, 0.9), (False, 0.0)):                 # legs: far pair a little darker and earlier
        c = dark if far else coat
        a = math.sin(phase + off)
        hx, hy = x + 11, y + 4
        p.line(c, [(hx, hy), (hx + 8 + 4 * a, hy + 7 - 3 * a), (hx + 6 + 11 * a, hy + 14 - 5 * a)], 2.6)
        hx = x - 11
        p.line(c, [(hx, hy), (hx - 6 - 4 * a, hy + 7 - 2 * a), (hx - 9 - 9 * a, hy + 14 - 4 * a)], 2.8)
    p.ellipse(coat, x, y, 17, 7.6)
    p.ellipse(light, x - 1, y + 4.2, 11, 2.8)
    p.ellipse(light, x - 17.5, y - 3.4, 3, 2.2)                                          # tail
    p.line(coat, [(x + 12, y - 2), (x + 20, y - 12 + sw)], 7)                              # neck
    p.line(light, [(x + 15.5, y + 1), (x + 21.5, y - 7 + sw)], 2.6)
    hx, hy = x + 23, y - 14 + sw
    p.line(coat, [(hx, hy), (hx + 8.5, hy + 3)], 5.4)
    p.ellipse(coat, hx - 3.6, hy - 2.6, 3.2, 1.5)                                         # ear
    horn = (226, 196, 150, 255)
    p.line(horn, [(hx - 0.5, hy - 2), (hx - 4, hy - 9), (hx - 1.5, hy - 16)], 1.5)
    p.line(horn, [(hx - 4, hy - 9), (hx - 9, hy - 13)], 1.3)
    p.line(horn, [(hx - 3.2, hy - 12), (hx + 2.5, hy - 13.5)], 1.2)
    p.line(horn, [(hx + 1, hy - 2), (hx + 2.5, hy - 8), (hx + 7, hy - 13)], 1.4)
    p.ellipse((26, 20, 24, 255), hx + 2.6, hy - 0.2, 0.9, 1.0)
    if lead:
        p.ellipse((255, 60, 50, 255), hx + 12, hy + 3.6, 2.7, 2.7)
    else:
        p.ellipse((46, 32, 32, 255), hx + 11.4, hy + 3.4, 1.5, 1.5)
    p.line((206, 46, 50, 255), [(x + 6, y - 7), (x + 5, y + 7)], 2.2)                       # harness
    p.line((206, 46, 50, 255), [(x + 14.5, y - 8), (x + 19.5, y - 4.5)], 2.2)
    p.ellipse((250, 208, 96, 255), x + 17.5, y - 4.4, 1.6, 1.6)                            # bell


def _sleigh(k: float, phase: float) -> pygame.Surface:
    p = _Pen(*SLEIGH, k)
    red, deep, gold, white = (206, 38, 44, 255), (146, 22, 36, 255), (248, 204, 92, 255), (246, 246, 252, 255)
    deer = [(150, 53), (206, 51), (262, 49), (318, 47)]
    bob = [1.6 * math.sin(phase + i * 1.3) for i in range(4)]
    for (x, y), b in zip(deer, bob):                                                     # reins
        p.line((190, 120, 70, 255), [(86, 45), (x + 5, y + b - 5)], 0.9)
    for i, ((x, y), b) in enumerate(zip(deer, bob)):
        _reindeer(p, x, y + b, phase + i * 1.1, i == 3)
    p.line(gold, [(10, 80), (24, 87), (92, 87), (106, 80), (108, 72)], 2.4)                # runner
    for x in (34, 78):
        p.line(gold, [(x, 74), (x - 2, 87)], 2)
    p.ellipse((150, 104, 60, 255), 24, 38, 16, 17)                                       # sack with presents
    p.ellipse((176, 126, 76, 255), 21, 35, 10, 11)
    p.rect((70, 160, 96, 255), 21, 13, 12, 12)
    p.rect(gold, 25.8, 13, 2.4, 12)
    p.rect((74, 128, 214, 255), 9, 18, 10, 10)
    p.rect(white, 13, 18, 2, 10)
    p.line(red, [(56, 52), (57, 36)], 21)                                              # Father Christmas
    p.line(deep, [(50, 54), (64, 54)], 9)
    p.line(red, [(60, 36), (72, 42), (84, 43)], 7.5)
    p.line(white, [(80.5, 40.5), (80.5, 45.8)], 3)
    p.ellipse((40, 34, 46, 255), 86, 43.4, 3.6, 3.2)
    p.ellipse((244, 196, 164, 255), 61, 23, 7.4, 7.6)
    p.ellipse(white, 62, 30.5, 8.4, 8.2)                                                # beard
    p.ellipse(white, 66, 26.2, 4.2, 2)
    p.ellipse((238, 160, 138, 255), 68.6, 23.4, 1.8, 1.7)
    p.ellipse((34, 26, 30, 255), 65, 20.6, 1, 1.2)
    p.poly(red, [(51, 18), (68, 15), (60, 6), (48, 7), (41, 14)])                          # cap
    p.line(white, [(52, 18.5), (68, 15.8)], 4.2)
    p.ellipse(white, 41.5, 15, 3.4, 3.4)
    p.poly(deep, [(6, 42), (14, 46), (46, 52), (92, 50), (106, 34), (111, 38), (108, 62), (94, 76), (24, 76), (10, 62)])
    p.poly(red, [(8, 45), (16, 50), (46, 56), (92, 54), (106, 39), (106, 58), (92, 70), (26, 70), (14, 60)])
    p.line(gold, [(5, 40), (14, 46), (46, 52.5), (92, 50.5), (104, 37), (111, 33), (113, 38)], 2.8)
    p.line(gold, [(30, 63), (50, 66), (72, 66), (90, 62)], 1.4)
    p.ellipse(gold, 60, 61, 2.4, 2.4)
    return p.done()


# ---------------------------------------------------------------- the landscape
def _ridge(xs, base, parts, seed):
    """Height line: base + waves (amplitude, wave length)."""
    r = random.Random(seed)
    y = np.full(xs.shape, base, np.float32)
    for amp, length in parts:
        y += amp * np.sin(xs * 2 * math.pi / length + r.uniform(0, 6.28))
    return y


class _Scene:
    """The still picture and the places where something moves. Coordinates of the lists: pixels."""

    def __init__(self, w: int, h: int):
        self.w, self.h, self.k = w, h, h / 480
        self.W = w / self.k                                 # width in units (height = 480)
        self.rng = random.Random(24)
        self.bulbs: list[tuple] = []                        # (x, y, colour)
        self.chimneys: list[tuple] = []
        self.img = solid((w, h))
        self._sky()
        self._mountains()
        self._hills()
        self._village()
        self._foreground()

    # --- helpers
    def put(self, img, x, y, target=None):
        """Picture with its bottom centre at x, y (units)."""
        pos = (round(x * self.k - img.get_width() / 2), round(y * self.k - img.get_height()))
        (target or self.img).blit(img, pos, special_flags=PRE)
        return pos

    def glow(self, x, y, r, color, strength, power=2.0):
        img = _spot(r * self.k, color, strength, power)
        self.img.blit(img, (round(x * self.k) - img.get_width() // 2, round(y * self.k) - img.get_height() // 2),
                      special_flags=ADD)

    def ground(self, line, light, dark, depth, grain=2.5):
        """Fill everything below the height line (units per pixel column): bright at the edge, darker further down."""
        a = pygame.surfarray.pixels3d(self.img)
        top = max(0, int(line.min() * self.k) - 1)
        yy = np.arange(top, self.h, dtype=np.float32)[None, :] / self.k
        d = yy - line[:, None]
        cover = np.clip(d * self.k + 0.5, 0, 1)
        slope = np.gradient(line)[:, None] * self.k                    # the moon shines from the right
        t = np.clip(d / depth, 0, 1) ** 0.7 + np.clip(slope * 0.5, -0.3, 0.3) * np.exp(-d / (depth * 0.6))
        t = np.clip(t, 0, 1)
        noise = np.random.default_rng(5).normal(0, grain, d.shape).astype(np.float32)
        for c in range(3):
            col = light[c] + (dark[c] - light[c]) * t + noise
            a[:, top:, c] = np.clip(a[:, top:, c] * (1 - cover) + col * cover, 0, 255).astype(np.uint8)

    @property
    def xs(self):
        return np.arange(self.w, dtype=np.float32) / self.k

    # --- parts
    def _sky(self):
        stops = [(0, (6, 10, 34)), (150, (16, 28, 74)), (260, (44, 58, 118)), (330, (112, 98, 146)), (480, (150, 120, 150))]
        y = np.arange(self.h) / self.k
        noise = np.random.default_rng(1).uniform(-0.8, 0.8, (self.w, self.h)).astype(np.float32)   # no visible steps
        a = pygame.surfarray.pixels3d(self.img)
        for c in range(3):
            a[..., c] = np.clip(np.interp(y, [s[0] for s in stops], [s[1][c] for s in stops])[None, :] + noise + 0.5,
                                0, 255).astype(np.uint8)
        del a
        r = self.rng
        self.stars = []
        self.moon = (self.W * 0.735, 104)
        for i in range(round(self.W * 0.14)):
            x, y = r.uniform(0, self.W), 250 * r.random() ** 1.4
            if math.hypot(x - self.moon[0], y - self.moon[1]) < 80:
                continue
            b = r.random() ** 2.2 * (1 - y / 330)
            self.glow(x, y, 1.6 + 2.2 * b, (225, 232, 255), 0.35 + 0.65 * b, 1.2)
            if b > 0.35 and len(self.stars) < 26:
                self.stars.append((round(x * self.k), round(y * self.k)))
        mx, my = self.moon
        self.glow(mx, my, 230, (120, 140, 190), 0.42, 2.4)
        self.glow(mx, my, 90, (180, 180, 170), 0.5, 1.6)
        p = _Pen(100, 100, self.k)
        p.ellipse((250, 243, 218, 255), 50, 50, 43, 43)
        for x, y, rx, ry in ((36, 38, 11, 9), (56, 30, 7, 5), (62, 52, 12, 10), (42, 64, 8, 7), (70, 70, 5, 4), (27, 55, 4, 5)):
            p.ellipse((228, 219, 194, 255), x, y, rx, ry)
            p.ellipse((235, 227, 203, 255), x + 1, y + 1, rx * 0.8, ry * 0.8)
        self.put(p.done(), mx, my + 50)

    def _mountains(self):
        for base, height, seed, light, dark in ((300, 118, 3, (118, 134, 188), (72, 82, 138)),
                                                (318, 74, 8, (100, 118, 176), (58, 70, 126))):
            r = random.Random(seed)
            pts, x, up = [], -60.0, True
            while x < self.W + 160:
                pts.append((x, base - (height * r.uniform(0.55, 1.0) if up else height * r.uniform(0.0, 0.3))))
                x += r.uniform(55, 120)
                up = not up
            px, py = [q[0] for q in pts], [q[1] for q in pts]
            xs = self.xs
            line = np.interp(xs, px, py).astype(np.float32)
            line += 3.5 * np.sin(xs * 0.21 + seed) + 2 * np.sin(xs * 0.47) + 1.2 * np.sin(xs * 0.93 + 2)
            # sides facing the moon are bright, the others lie in the shade
            a = pygame.surfarray.pixels3d(self.img)
            top = max(0, int(line.min() * self.k) - 1)
            yy = np.arange(top, self.h, dtype=np.float32)[None, :] / self.k
            d = yy - line[:, None]
            cover = np.clip(d * self.k + 0.5, 0, 1)
            wob = 9 * np.sin(yy * 0.16 + xs[:, None] * 0.05) + 5 * np.sin(yy * 0.37 + xs[:, None] * 0.11)
            face = np.sign(np.gradient(np.interp(xs[:, None] + wob, px, py), axis=0))
            t = np.where(face > 0, 0.12, 0.85)
            snow = np.clip(1 - d / (height * 0.8), 0, 1)
            haze = np.clip((yy - (base - height * 0.5)) / (height * 0.9), 0, 1)
            for c in range(3):
                col = light[c] + (dark[c] - light[c]) * t + 38 * snow * (1 - t)
                col = col + ((112, 106, 156)[c] - col) * haze * 0.75
                a[:, top:, c] = np.clip(a[:, top:, c] * (1 - cover) + col * cover, 0, 255).astype(np.uint8)
            del a

    def _hills(self):
        r = self.rng
        # far woods on the first hill
        line = _ridge(self.xs, 322, ((9, 900), (5, 370)), 2)
        self.ground(line, (120, 134, 190), (84, 98, 156), 60)
        small = [_pine(self.k, h, r, 0.12) for h in (24, 30, 36, 42)]
        x = -10.0
        while x < self.W + 10:
            gap = abs(x - self.W * 0.47) < 150
            y = float(np.interp(x, self.xs, line))
            if not gap or r.random() < 0.25:
                self.put(r.choice(small), x, y + r.uniform(4, 12))
            x += r.uniform(9, 20)
        line = _ridge(self.xs, 352, ((10, 1300), (6, 520), (2, 170)), 6)
        self.ground(line, (150, 168, 216), (98, 116, 172), 70)
        mid = [_pine(self.k, h, r, 0.45) for h in (52, 64, 76)]
        for _ in range(round(self.W / 34)):
            x = r.uniform(-10, self.W + 10)
            if abs(x - self.W * 0.47) > 330:
                self.put(r.choice(mid), x, float(np.interp(x, self.xs, line)) + r.uniform(4, 16))
        self.mid_line = line

    def _village(self):
        c, k = self.W * 0.47, self.k
        red, brown, blue, green, ochre = (138, 58, 54), (112, 76, 60), (72, 88, 126), (70, 96, 88), (150, 112, 70)
        fit = min(1.0, self.W / 900)                                       # narrow widget: houses closer together
        plan = [(-285, 372, 70, 58, brown, True), (-205, 366, 92, 54, blue, False), (205, 366, 72, 60, red, True),
                (292, 372, 96, 52, ochre, False),
                (-118, 384, 78, 66, red, True), (120, 386, 104, 60, green, False), (-232, 398, 100, 62, ochre, False),
                (226, 402, 80, 70, brown, True)]
        img, lights = _church(k)
        self._place(img, lights, c - 40 * fit, 372)
        for i, (dx, y, w, h, wall, gable) in enumerate(plan):
            img, lights = _house(k, w, h, wall, gable)
            x, top = self._place(img, lights, c + dx * fit, y)
            if i in (0, 4, 5, 7):
                self.chimneys.append((round((x + 8 + (w * 0.68 + 4 if gable else w * 0.2 + 4)) * k), round((top + 3) * k)))
        # the tree in the middle of the village
        h = 118
        tx, ty = c + 34 * fit, 412
        tree = _pine(k, h, random.Random(3), 0.85)
        self.glow(tx, ty - 10, 120, (120, 84, 40), 0.55)
        self.put(tree, tx, ty)
        r = random.Random(7)
        for row in range(7):
            half = 27 * (1 - row / 7.6)
            n = max(1, round(half / 5.2))
            for j in range(n):
                f = (j + 0.5) / n * 2 - 1
                x, y = tx + f * half, ty - 16 - row * 13.2 + 5 * (1 - f * f) + r.uniform(-1, 1)
                self.bulbs.append((round(x * k), round(y * k), len(self.bulbs) % len(BULBS)))
        star = _Pen(24, 24, k)
        pts = [(12 + (11 if i % 2 == 0 else 4.4) * math.sin(i * math.pi / 5),
                12 - (11 if i % 2 == 0 else 4.4) * math.cos(i * math.pi / 5)) for i in range(10)]
        star.poly((255, 222, 120, 255), pts)
        self.glow(tx, ty - h, 46, (190, 140, 60), 0.8)
        self.put(star.done(), tx, ty - h + 13)

    def _place(self, img, lights, x, y):
        """House with the light of its windows on the snow. Returns its top left corner in units."""
        px, py = self.put(img, x, y)
        left, top = px / self.k, py / self.k
        for lx, ly, lw in lights:
            self.glow(left + lx, top + ly, 9 + lw * 1.6, WARM, 0.34)
            self.glow(left + lx, y + 7, 13 + lw, (150, 96, 40), 0.34)
        return left, top

    def _foreground(self):
        r, k = self.rng, self.k
        line = _ridge(self.xs, 424, ((9, 1700), (5, 610), (1.5, 160)), 11)
        # higher towards both sides, so that the village lies in a hollow
        xs = self.xs
        line -= 34 * np.clip(np.abs(xs - self.W * 0.47) / (self.W * 0.5) - 0.45, 0, 1) ** 1.3 * 2
        self.ground(line, (196, 210, 240), (112, 134, 190), 95, 2.0)
        at = lambda x: float(np.interp(x, xs, line))                      # noqa: E731
        self.glow(self.W * 0.47, 440, 260, (70, 44, 22), 0.55)             # light of the village on the snow
        # footprints from the village to the snowman
        for i in range(26):
            t = i / 25
            x = self.W * (0.505 + 0.145 * t) + 12 * math.sin(t * 5)
            y = 430 + 22 * t + (2.2 if i % 2 else -2.2)
            p = _Pen(8, 5, k)
            p.ellipse((104, 126, 182, 210), 4, 2.5, 2.2 + t, 1.2 + 0.5 * t)
            self.put(p.done(), x, y)
        man, lamp = _snowman(k), _lantern(k)
        sx = self.W * 0.672
        shadow = _Pen(90, 14, k)
        shadow.ellipse((96, 118, 176, 170), 45, 7, 40, 5.5)
        self.put(shadow.done(), sx - 14, 469)
        self.put(man, sx, 464)
        lx = self.W * 0.262
        self.put(shadow.done(), lx - 8, at(lx) + 38)
        self.put(lamp, lx, at(lx) + 30)
        self.glow(lx, at(lx) + 30 - 97, 70, WARM, 0.55, 2.6)
        self.glow(lx, at(lx) + 34, 80, (130, 86, 40), 0.5)
        # large trees at both sides stand in front of the sky: also kept separately, the sleigh passes behind them
        self.front = []
        trees = [(8, 300, 34), (74, 226, 48), (138, 164, 40), (self.W - 4, 316, 34), (self.W - 78, 214, 50),
                 (self.W - 150, 150, 42)]
        if self.W < 1100:
            trees = [t for t in trees if t[1] > 200]
        for x, h, dy in sorted(trees, key=lambda t: t[2]):
            img = _pine(k, h, r, 1.0)
            y = min(476, at(min(max(x, 0), self.W)) + dy)
            self.put(shadow.done(), x - 6, y + 6)
            pos = self.put(img, x, y)
            self.front.append((img, pygame.Rect(pos, img.get_size())))


# ---------------------------------------------------------------- widget
class ChristmasView(View):
    id = "xmas"
    name = "Christmas village"
    order = 96
    category = "sonstiges"
    transparent = True                            # (it is opaque, but may be faded in as a layer)
    calm = True                                   # fits the idle state
    auto_add = False
    uses_palette = False
    min_size = (8, 3)
    default_size = (24, 6)
    fps = 20
    settings_schema = [
        Setting("santa", "Father Christmas flies by", "choice", "3",
                options=[("1", "Every minute"), ("3", "Every 3 minutes"), ("10", "Every 10 minutes"), ("never", "Never")]),
        Setting("stars", "Shooting stars", "bool", True),
        Setting("snow", "Snowfall", "choice", "mid",
                options=[("none", "None"), ("few", "A few flakes"), ("mid", "Medium"), ("many", "A lot")]),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.k = self.h / 480
        self.rng = random.Random()
        self.t = 0.0
        self._pics: dict | None = None             # finished pictures, set by the thread
        self._drawn = None                         # surface that already has the landscape
        self._dirty: list[pygame.Rect] = []
        self._n = -1
        self._star = None                          # flying shooting star
        self._santa = None                         # flying sleigh
        self._sparks: list[list] = []
        self._turned: dict = {}
        self._next_star, self._next_santa = 5.0, 9.0
        threading.Thread(target=self._prepare, daemon=True, name="xmas-scene").start()

    def _prepare(self):
        try:
            k = self.k
            pics = {"scene": _Scene(self.w, self.h),
                    "flakes": [[_soft(max(1.0, r * s * max(0.6, k) ** 0.5), (255, 255, 255), a) for s in (0.8, 1.2)]
                               for r, a in ((1.5, 0.5), (2.4, 0.72), (3.8, 0.92))],
                    "smoke": [_soft((3 + 9 * i / 7) * k, (196, 200, 222), 0.42 * (1 - i / 7.5)) for i in range(8)],
                    "twinkle": [_spot(max(2, 5 * k), (225, 232, 255), 0.2 + 0.2 * i) for i in range(5)],
                    "bulbs": [[_spot(max(2, 7.5 * k), c, 0.25 + 0.35 * i, 1.7) for i in range(4)] for c in BULBS],
                    "sparks": [_spot(max(1.5, (2 + i) * k), (255, 214, 130), 0.3 + 0.2 * i, 1.5) for i in range(4)],
                    "nose": _spot(13 * k, (255, 60, 40), 0.9),
                    "sleigh": [_sleigh(k, i * math.pi / 3) for i in range(6)],
                    "tail": self._make_tail()}
            self._pics = pics
        except Exception as e:  # noqa: BLE001 – the display stays dark instead of the app stopping
            print(f"Christmas village could not be drawn: {type(e).__name__}: {e}")

    def _make_tail(self) -> list[pygame.Surface]:
        """Shooting star with its tail, flying to the lower left, in several brightnesses."""
        n = max(8, math.ceil(170 * self.k))
        ang = math.radians(24)
        w, h = math.ceil(n * math.cos(ang)) + 12, math.ceil(n * math.sin(ang)) + 12
        x, y = np.arange(w)[:, None] - 6, h - 6 - np.arange(h)[None, :]            # head at the lower left
        along = x * math.cos(ang) + y * math.sin(ang)
        across = np.abs(-x * math.sin(ang) + y * math.cos(ang))
        f = np.clip(1 - along / n, 0, 1) ** 1.8 * np.clip(1.6 * max(0.7, self.k) * np.clip(1 - along / n, 0.2, 1) + 0.6 - across, 0, 1)
        f = np.where(along < 0, 0, f)
        f = np.maximum(f, np.clip(1 - np.hypot(x, y) / 5, 0, 1))
        out = []
        for b in (0.25, 0.5, 0.75, 1.0):
            img = solid((w, h))
            pygame.surfarray.pixels3d(img)[:] = (f[..., None] * np.array((235, 242, 255)) * b).astype(np.uint8)
            out.append(img)
        return out

    def activate(self):
        self._drawn = None
        self._next_santa = min(self._next_santa, self.t + 9)         # soon after appearing

    def settings_changed(self):
        self._next_santa = min(self._next_santa, self.t + 6)

    # ---------- moving things ----------
    def _make_flakes(self, n: int):
        r = np.random.default_rng()
        self._n = n
        self.x, self.y = r.uniform(0, self.w, n), r.uniform(0, self.h, n)
        self.layer = r.choice(3, n, p=(0.45, 0.35, 0.2))
        self.size = r.integers(0, 2, n)
        self.phase = r.uniform(0, 6.28, n)
        self.v = np.array((24.0, 40.0, 64.0))[self.layer] * r.uniform(0.85, 1.15, n) * self.k
        # far flakes already land further back
        self.floor = np.array((360, 430, 490))[self.layer] * self.k + r.uniform(0, 45, n) * self.k

    def _draw_flakes(self, put, dt: float):
        n = round(FLAKES[self.setting("snow")] * self.w * self.h / (1920 * 480) / max(0.5, self.k))
        if n != self._n:
            self._make_flakes(n)
        if not n:
            return
        sway = np.sin(self.t * (0.7 + 0.25 * self.layer) + self.phase) * (6 + 5 * self.layer)
        self.x = (self.x + (sway + 9 * math.sin(self.t * 0.13)) * self.k * dt) % self.w
        self.y += self.v * dt
        self.y[self.y > self.floor] = -8
        flakes = self._pics["flakes"]
        for x, y, la, s in zip(self.x.astype(int).tolist(), self.y.astype(int).tolist(), self.layer.tolist(),
                               self.size.tolist()):
            img = flakes[la][s]
            o = img.get_width() // 2
            put(img, x - o, y - o, PRE)

    def _draw_star(self, put, dt: float):
        s = self._star
        if s is None:
            if self.setting("stars") and self.t >= self._next_star and self._santa is None:
                self._star = [self.rng.uniform(0.25, 0.98) * self.w, self.rng.uniform(5, 45) * self.k, 0.0,
                              self.rng.uniform(0.5, 0.72)]
                self._next_star = self.t + self.rng.uniform(8, 28)
            return
        s[2] += dt
        if s[2] >= s[3]:
            self._star = None
            return
        v = 620 * self.k
        s[0] -= v * math.cos(math.radians(24)) * dt
        s[1] += v * math.sin(math.radians(24)) * dt
        p = s[2] / s[3]
        img = self._pics["tail"][min(3, int(4 * min(1.0, 3.2 * math.sin(math.pi * p) * 0.6)))]
        put(img, round(s[0]) - 6, round(s[1]) - img.get_height() + 6, ADD)

    def _sleigh_pic(self, step: int, angle: int, left: bool):
        key = (step, angle, left)
        if key not in self._turned:
            img = self._pics["sleigh"][step]
            if left:
                img = pygame.transform.flip(img, True, False)
            self._turned[key] = pygame.transform.rotozoom(img, angle, 1.0) if angle else img
        return self._turned[key]

    def _draw_santa(self, put, dt: float):
        every, k = self.setting("santa"), self.k
        s = self._santa
        if s is None:
            if every != "never" and self.t >= self._next_santa:
                self._santa = {"p": 0.0, "left": self.rng.random() < 0.4, "y": self.rng.uniform(95, 135),
                               "arc": self.rng.uniform(25, 55)}
                self._next_santa = self.t + int(every) * 60 * self.rng.uniform(0.8, 1.2)
        else:
            lw = SLEIGH[0] * k
            track = self.w + 2 * lw
            s["p"] += 165 * k * dt / track
            if s["p"] >= 1:
                self._santa = None
                self._turned.clear()
            else:
                p = s["p"]
                cx = -lw + track * p
                cy = (s["y"] - s["arc"] * math.sin(math.pi * p) + 5 * math.sin(self.t * 1.7)) * k
                slope = math.degrees(math.atan(s["arc"] * k * math.pi * math.cos(math.pi * p) / track * 1.6))
                angle = 2 * round(slope / 2)
                if s["left"]:
                    cx, angle = self.w - cx, -angle
                img = self._sleigh_pic(int(self.t * 9) % 6, angle, s["left"])
                x, y = round(cx - img.get_width() / 2), round(cy - img.get_height() / 2)
                put(img, x, y, PRE)
                d = -1 if s["left"] else 1
                a = math.radians(angle)
                dx, dy = (NOSE[0] - SLEIGH[0] / 2) * d * k, (NOSE[1] - SLEIGH[1] / 2) * k
                nose = self._pics["nose"]
                put(nose, round(cx + dx * math.cos(a) + dy * math.sin(a)) - nose.get_width() // 2,
                    round(cy - dx * math.sin(a) + dy * math.cos(a)) - nose.get_height() // 2, ADD)
                for _ in range(2):                       # stardust behind the runners
                    self._sparks.append([cx - d * (SLEIGH[0] / 2 - 6) * k, cy + self.rng.uniform(10, 42) * k,
                                         self.rng.uniform(-14, 14) * k - d * 12 * k, self.rng.uniform(4, 26) * k,
                                         self.rng.uniform(0.8, 2.2), 0.0])
        alive = []
        for q in self._sparks:
            q[5] += dt
            if q[5] >= q[4]:
                continue
            alive.append(q)
            q[0] += q[2] * dt
            q[1] += q[3] * dt
            f = (1 - q[5] / q[4]) * (0.65 + 0.35 * math.sin(self.t * 11 + q[4] * 40))
            img = self._pics["sparks"][min(3, max(0, int(4 * f)))]
            put(img, round(q[0]) - img.get_width() // 2, round(q[1]) - img.get_height() // 2, ADD)
        self._sparks = alive

    # ---------- drawing ----------
    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        if self._pics is None:                            # still being painted
            surf.fill((8, 12, 36))
            self._drawn = None
            return
        scene: _Scene = self._pics["scene"]
        dt = min(dt, 0.15)
        self.t += dt
        if self._drawn is not surf:
            surf.blit(scene.img, (0, 0))
            self._drawn = surf
        else:
            surf.blits([(scene.img, r, r) for r in self._dirty], False)
        self._dirty = dirty = []

        def put(img, x, y, flags):
            r = surf.blit(img, (x, y), special_flags=flags)
            if r.w and r.h:
                dirty.append(r)

        pics = self._pics
        for i, (x, y) in enumerate(scene.stars):                     # twinkling
            f = math.sin(self.t * (0.9 + 0.13 * (i % 7)) + i * 2.1)
            if f > 0.1:
                img = pics["twinkle"][min(4, int(f * 5))]
                put(img, x - img.get_width() // 2, y - img.get_height() // 2, ADD)
        self._draw_star(put, dt)
        self._draw_santa(put, dt)
        moved = list(dirty)
        for img, box in scene.front:                               # the trees stand in front of everything in the sky
            for r in moved:
                c = r.clip(box)
                if c.w and c.h:
                    surf.blit(img, c, c.move(-box.x, -box.y), special_flags=PRE)
        for i, (x, y) in enumerate(scene.chimneys):                  # smoke
            for j in range(6):
                p = (self.t * 0.13 + j / 6 + i * 0.37) % 1
                img = pics["smoke"][int(p * 7.99)]
                o = img.get_width() // 2
                put(img, round(x + (14 * p + 5 * math.sin(p * 7 + self.t * 0.6 + i)) * self.k) - o,
                    round(y - 52 * p * self.k) - o, PRE)
        for i, (x, y, c) in enumerate(scene.bulbs):                  # lights on the tree
            f = 0.5 + 0.5 * math.sin(self.t * 1.6 + c * math.pi / 2)
            img = pics["bulbs"][c][min(3, int(4 * f))]
            put(img, x - img.get_width() // 2, y - img.get_height() // 2, ADD)
        self._draw_flakes(put, dt)
