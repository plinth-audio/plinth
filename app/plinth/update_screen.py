"""Screen for software updates on the display: what is happening, a bar, nothing else.

Shown instead of the views while an update downloads, installs and switches over (updater.job), when the new
version starts (trial run, set by launcher.py) and briefly afterwards with the result (success or rollback).
Same calm style as the Wi-Fi screens (wifi_screen.py).
"""
from __future__ import annotations

import math

import pygame

from . import fonts
from .i18n import message, tr

INK = (244, 241, 236)
SOFT = (161, 161, 166)
DIM = (110, 110, 115)
TRACK = (44, 44, 46)
BAD = (232, 163, 155)

BUSY = ("downloading", "installing", "restarting")
RESULT_SECONDS = {True: 4.0, False: 10.0}     # how long the result stays after the start (success, rollback)


def job_screen(job: dict, target: str | None) -> dict | None:
    """Screen description for the updater job, None if nothing is running."""
    state = job.get("state")
    if state not in BUSY:
        return None
    if state == "restarting":
        title = tr("Restarting …")
    elif target:
        title = tr("Updating to version {version}", version=target)
    else:
        title = tr("Updating …")
    p = job.get("progress")
    if state == "downloading":
        detail = tr("Downloading … {percent} %", percent=round(100 * p)) if p is not None else tr("Downloading …")
    else:
        detail = message(job.get("message") or "")
    return {"title": title, "detail": detail, "progress": p, "busy": True}


def start_screen(version: str, rollback: bool) -> dict:
    """First image of a new version (trial run): bridges the time until the views appear."""
    title = (tr("Switching back to version {version} …", version=version) if rollback
             else tr("Starting version {version} …", version=version))
    return {"title": title, "detail": tr("This takes a few seconds."), "progress": None, "busy": True}


def result_screen(result: dict) -> dict:
    if result.get("ok"):
        if result.get("rollback"):
            title = tr("Back on version {version}", version=result.get("to") or "")
        else:
            title = tr("Updated to version {version}", version=result.get("to") or "")
        return {"title": title, "detail": "", "progress": None, "busy": False}
    return {"title": tr("Version {version} did not start", version=result.get("to") or ""),
            "detail": tr("The stand went back to version {version}. Nothing was lost.",
                         version=result.get("from") or ""),
            "progress": None, "busy": False, "bad": True}


class UpdateScreen:
    def __init__(self, size: tuple[int, int]):
        self.size = size
        self._key = None
        self._base: pygame.Surface | None = None

    def draw(self, scr: dict, now: float) -> pygame.Surface:
        w, h = self.size
        key = (scr["title"], scr.get("detail"), scr.get("bad"), scr.get("busy"))
        if key != self._key or self._base is None:
            self._key = key
            base = pygame.Surface(self.size)
            base.fill((0, 0, 0))
            title_y = 150 if scr.get("busy") else h // 2 - (30 if scr.get("detail") else 0)
            img = fonts.font(58, "Medium").render(scr["title"], True, BAD if scr.get("bad") else INK)
            base.blit(img, img.get_rect(center=(w // 2, title_y)))
            if scr.get("detail"):
                img = fonts.font(32).render(scr["detail"], True, SOFT)
                base.blit(img, img.get_rect(center=(w // 2, title_y + 78)))
            if scr.get("busy"):
                img = fonts.font(24).render(tr("Please leave the stand plugged in."), True, DIM)
                base.blit(img, img.get_rect(center=(w // 2, h - 50)))
            self._base = base
        surf = self._base.copy()
        if scr.get("busy"):
            bar = pygame.Rect(0, 0, 640, 10)
            bar.center = (w // 2, 320)
            pygame.draw.rect(surf, TRACK, bar, border_radius=5)
            p = scr.get("progress")
            if p is not None:
                fill = bar.copy()
                fill.width = max(10, int(bar.width * min(1.0, max(0.0, p))))
                pygame.draw.rect(surf, INK, fill, border_radius=5)
            else:                              # unknown duration: a segment glides back and forth
                seg = 160
                x = (math.sin(now * 2.2) + 1) / 2 * (bar.width - seg)
                pygame.draw.rect(surf, INK, pygame.Rect(bar.x + int(x), bar.y, seg, bar.height), border_radius=5)
        return surf
