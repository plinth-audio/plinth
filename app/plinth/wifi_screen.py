"""Screen of the Wi-Fi setup (wifi.py) on the display: what to do next, a QR code, nothing else.

Drawn only when something changes (state, error, language); the display app shows it instead of the views.
"""
from __future__ import annotations

import pygame

from . import fonts
from .i18n import tr

INK = (244, 241, 236)
SOFT = (161, 161, 166)
DIM = (142, 142, 147)
BAD = (232, 163, 155)
QR_SIZE = 300
WIFI_HINT_SECONDS = 3.0      # both dots: COMBO_PRESS − COMBO_HINT in system/button.py
POWER_HINT_SECONDS = 2.0     # power dot: LONG_PRESS − LONG_HINT in system/button.py

HINTS = {    # kind → title, text
    "wifi": ("Set up Wi-Fi again?", "Keep holding both buttons. Let go to cancel."),
    "power": ("Shut down?", "Keep holding the button. Let go to cancel."),
}

ERRORS = {
    "wrong-password": "The password for “{ssid}” is not right. Try again:",
    "not-found": "The stand could not find “{ssid}”. Try again:",
    "failed": "Connecting to “{ssid}” did not work. Try again:",
}


def qr_surface(text: str, size: int) -> pygame.Surface | None:
    """QR code on a light tile (with quiet zone); None if segno is missing."""
    try:
        import segno
    except ImportError:
        return None
    code = segno.make(text, error="m")
    rows = [list(r) for r in code.matrix]
    n = len(rows)
    quiet = 2
    cells = n + 2 * quiet
    small = pygame.Surface((cells, cells))
    small.fill(INK)
    dark = (17, 17, 17)
    for y, row in enumerate(rows):
        for x, v in enumerate(row):
            if v:
                small.set_at((x + quiet, y + quiet), dark)
    scale = max(1, size // cells)
    big = pygame.transform.scale(small, (cells * scale, cells * scale))
    tile = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.rect(tile, INK, tile.get_rect(), border_radius=14)
    tile.blit(big, big.get_rect(center=(size // 2, size // 2)))
    return tile


class WifiScreen:
    def __init__(self, size: tuple[int, int]):
        self.size = size
        self._key = None
        self._surf: pygame.Surface | None = None

    def draw(self, wifi, lang: str) -> pygame.Surface:
        key = (wifi.state, wifi.error, wifi.target, lang, wifi.ip())
        if key != self._key or self._surf is None:
            self._key = key
            self._surf = self._render(wifi)
        return self._surf

    def hint(self, progress: float, lang: str, kind: str = "wifi") -> pygame.Surface:
        """A dot held (kind "power") or both (kind "wifi"): ask to keep holding, the bar fills until it happens."""
        w, h = self.size
        key = (lang, kind)
        if getattr(self, "_hint_key", None) != key:
            self._hint_key = key
            base = pygame.Surface(self.size)
            base.fill((0, 0, 0))
            title, text = HINTS[kind]
            for font, s, color, y in ((fonts.font(58, "Medium"), tr(title), INK, 150),
                                      (fonts.font(32), tr(text), SOFT, 228)):
                img = font.render(s, True, color)
                base.blit(img, img.get_rect(center=(w // 2, y)))
            self._hint_base = base
        surf = self._hint_base.copy()
        bar = pygame.Rect(0, 0, 640, 10)
        bar.center = (w // 2, 320)
        pygame.draw.rect(surf, (44, 44, 46), bar, border_radius=5)
        if progress > 0:
            fill = bar.copy()
            fill.width = max(10, int(bar.width * progress))
            pygame.draw.rect(surf, INK, fill, border_radius=5)
        return surf

    def _render(self, wifi) -> pygame.Surface:
        w, h = self.size
        surf = pygame.Surface(self.size)
        surf.fill((0, 0, 0))
        title, text = fonts.font(58, "Medium"), fonts.font(32)
        big, small = fonts.font(36), fonts.font(28)

        def put(font, s, color, x, y, anchor="topleft"):
            img = font.render(s, True, color)
            r = img.get_rect(**{anchor: (x, y)})
            surf.blit(img, r)
            return r

        if wifi.state == "connecting":
            put(title, tr("Connecting to “{ssid}” …", ssid=wifi.target or ""), INK, w // 2, h // 2 - 50, "center")
            put(text, tr("This takes up to a minute."), DIM, w // 2, h // 2 + 30, "center")
            return surf

        x0 = 560
        if wifi.state == "connected":
            url = wifi.address()
            qr = qr_surface(url, QR_SIZE)
            if qr is None:
                x0 = 160
            else:
                surf.blit(qr, (150, (h - QR_SIZE) // 2))
            put(title, tr("Connected to “{ssid}”", ssid=wifi.target or ""), INK, x0, 112)
            put(text, tr("Open this address on a phone or computer in the same Wi-Fi:"), SOFT, x0, 200)
            put(fonts.font(44, "Medium"), url, INK, x0, 262)
            ip = wifi.ip()
            hint = tr("There you find all settings of the stand.")
            if ip:
                hint = tr("Or: {address}", address=f"http://{ip}") + "   ·   " + hint
            put(small, hint, DIM, x0, 352)
            return surf

        # hotspot: what to connect to
        qr = qr_surface(wifi.qr_text(), QR_SIZE)
        if qr is None:
            x0 = 160
        else:
            surf.blit(qr, (150, (h - QR_SIZE) // 2))
        if wifi.error:
            put(title, tr("That did not work"), INK, x0, 90)
            put(text, tr(ERRORS.get(wifi.error, ERRORS["failed"]), ssid=wifi.target or ""), BAD, x0, 172)
            foot = tr("Scan the code again – the page opens again.")
        else:
            put(title, tr("Set up Wi-Fi"), INK, x0, 90)
            put(text, tr("Scan the code with your phone, or connect by hand:"), SOFT, x0, 172)
            foot = tr("A page then opens on your phone. Choose your Wi-Fi there.")
        label_w = max(big.size(tr("Wi-Fi"))[0], big.size(tr("Password"))[0]) + 48
        put(big, tr("Wi-Fi"), DIM, x0, 244)
        put(big, wifi.hotspot_ssid, INK, x0 + label_w, 244)
        put(big, tr("Password"), DIM, x0, 298)
        put(big, wifi.hotspot_password, INK, x0 + label_w, 298)
        put(small, foot, DIM, x0, 370)
        return surf
