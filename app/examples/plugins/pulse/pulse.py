"""Example of a custom view: a circle that pulses with the bass.

Part of the example plugin examples/plugins/pulse/ (with plugin.json).
Check it and pack it as a .zip:
    python -m plinth.plugins check examples/plugins/pulse
    python -m plinth.plugins pack examples/plugins/pulse      → pulse-1.0.0.zip
Upload the .zip in the web interface under "Plugins".
The settings below appear automatically in the web interface.
"""
import pygame

from plinth.views import Frame, Setting, View, ViewContext


class PulseView(View):
    id = "pulse"
    name = "Pulse"
    order = 50
    settings_schema = [
        Setting("size", "Size", "range", 100, min=50, max=150, step=5, unit="%"),
        Setting("ring", "Show ring", "bool", True),
        Setting("speed", "Response", "choice", "smooth", options=[("smooth", "Smooth"), ("snappy", "Snappy")]),
    ]

    def __init__(self, ctx: ViewContext):
        super().__init__(ctx)
        self.radius = 0.0

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        surf.fill(self.palette.background)

        bass = float(frame.bands[: len(frame.bands) // 8].mean())   # lowest eighth = bass
        target = (40 + bass * (self.h / 2 - 50)) * self.setting("size") / 100
        rate = 12 if self.setting("speed") == "smooth" else 40
        self.radius += (target - self.radius) * min(1.0, dt * rate)  # follow, using dt instead of per frame

        center = (self.w // 2, self.h // 2)
        if self.setting("ring"):
            pygame.draw.circle(surf, self.palette.bottom, center, int(self.radius) + 18, 4)
        pygame.draw.circle(surf, self.palette.top, center, int(self.radius))
