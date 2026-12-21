"""Events for widgets: new song, microphone off, microphone on, preview from the web interface.

The app collects them here; every frame gets the events of the last seconds in `frame.events`. A widget
remembers the highest `seq` it has seen and only reacts to new ones. Because the layout often changes at the same
time as the microphone switch, a widget that has just appeared still sees the events of the last RECENT seconds.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

RECENT = 2.0       # s: an event counts as "just happened" for this long

TRACK = "track"            # new song recognized; data["track"]
MIC_OFF = "mic_off"        # microphone switched off
MIC_ON = "mic_on"          # microphone switched on again
PREVIEW = "preview"        # "Show on the display now"; data["track"] = song or example


@dataclass(frozen=True)
class Event:
    kind: str
    seq: int
    at: float                                   # time.monotonic()
    data: dict[str, Any] = field(default_factory=dict)


class EventLog:
    def __init__(self, keep: int = 16):
        self._events: list[Event] = []
        self._seq = 0
        self._keep = keep

    def add(self, kind: str, **data) -> Event:
        self._seq += 1
        ev = Event(kind, self._seq, time.monotonic(), data)
        self._events = (self._events + [ev])[-self._keep:]
        return ev

    def recent(self, now: float | None = None) -> tuple[Event, ...]:
        now = time.monotonic() if now is None else now
        return tuple(e for e in self._events if now - e.at <= RECENT)
