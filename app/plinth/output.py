"""Display output: puts the finished surface (always landscape, 1920 × 480) on the screen.

On the Pi (KMS/DRM, panel natively portrait) the GPU rotates and scales: the surface is uploaded as a texture
and drawn rotated. On the Zero 2 this costs ≈ 8 ms per frame instead of ≈ 50 ms with
pygame.transform.rotate + screen surface. On a Mac it stays a normal window.
"""
from __future__ import annotations

import os
import time

import pygame


def use_gpu() -> bool:
    """Use the GPU: always on the Pi (kmsdrm), otherwise only with NP_GPU=1 (for trying it out)."""
    if os.environ.get("NP_GPU") in ("0", "1"):
        return os.environ["NP_GPU"] == "1"
    return os.environ.get("SDL_VIDEODRIVER", "").lower() == "kmsdrm"


class Output:
    def __init__(self, size: tuple[int, int], rotate: int = 0, fullscreen: bool = False, scale: float = 1.0):
        self.size = size
        self.rotate = rotate % 360
        self.gpu = use_gpu()
        turned = self.rotate in (90, 270)
        out_w, out_h = (size[1], size[0]) if turned else size
        for attempt in range(20):           # the display may still be held by the boot splash for a moment
            if pygame.display.get_init():
                break
            try:
                pygame.display.init()
            except pygame.error:
                if attempt == 19:
                    raise
                time.sleep(0.25)
        if self.gpu:
            try:
                self._open_gpu(size, turned, out_w, out_h, fullscreen, scale)
            except Exception as e:           # no accelerated renderer → normal screen surface
                print(f"GPU not usable ({e}) – drawing via the screen surface")
                self.gpu = False
                if getattr(self, "win", None) is not None:
                    self.win.destroy()
                    self.win = None
        if not self.gpu:
            if fullscreen:
                self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            else:
                self.screen = pygame.display.set_mode((round(out_w * scale), round(out_h * scale)))

    def _open_gpu(self, size, turned, out_w, out_h, fullscreen, scale):
        from pygame._sdl2.video import Renderer, Texture, Window
        if fullscreen:
            disp = pygame.display.get_desktop_sizes()[0]
            self.win = Window("plinth", size=disp, fullscreen_desktop=True)
        else:
            disp = (round(out_w * scale), round(out_h * scale))
            self.win = Window("plinth", size=disp)
        if fullscreen:
            pygame.mouse.set_visible(False)  # otherwise KMSDRM briefly shows a mouse pointer in the corner
        self.ren = Renderer(self.win, accelerated=1, vsync=False)
        # Texture in the format of our surface (XRGB, no alpha): then update() uploads the pixels without conversion.
        # Measured on the Zero 2: ARGB streaming texture 21 ms per frame, this one 8 ms; drawing 6.8 → 3.1 ms.
        from .surfaces import solid
        self.tex = Texture.from_surface(self.ren, solid(size))
        self.tex.blend_mode = 0             # ignore alpha (XRGB has none)
        # target rectangle before the rotation: after the rotation it fills the screen
        w, h = (disp[1], disp[0]) if turned else disp
        self.dst = pygame.Rect(0, 0, w, h)
        self.dst.center = (disp[0] // 2, disp[1] // 2)
        self.angle = -self.rotate           # SDL rotates clockwise, pygame.transform.rotate counter-clockwise
        self.screen = None

    @property
    def mode(self) -> str:
        return "GPU (texture)" if self.gpu else "screen surface"

    def present(self, surf: pygame.Surface) -> None:
        if self.gpu:
            self.tex.update(surf)
            self.ren.draw_color = (0, 0, 0, 255)
            self.ren.clear()
            self.tex.draw(dstrect=self.dst, angle=self.angle)
            self.ren.present()
            return
        out = surf
        if self.rotate:
            out = pygame.transform.rotate(out, self.rotate)
        if out.get_size() != self.screen.get_size():
            out = pygame.transform.smoothscale(out, self.screen.get_size())
        self.screen.blit(out, (0, 0))
        pygame.display.flip()

    def black(self) -> None:
        if self.gpu:
            self.ren.draw_color = (0, 0, 0, 255)
            self.ren.clear()
            self.ren.present()
        else:
            self.screen.fill((0, 0, 0))
            pygame.display.flip()
