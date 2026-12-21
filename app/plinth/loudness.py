"""Loudness history: the level of the last 30 minutes in half-second steps.

The main loop feeds it every frame – even when no widget shows it – so that the "song timeline"
already knows the whole song so far when switching views. Widgets read `LOG.window(start, end, n)`.

Frugal: one value per half second (power mean in dB), at most 3600 values.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

STEP = 0.5            # s je Wert
KEEP = 30 * 60        # s
FLOOR_DB = -90.0      # "nothing" (microphone off, gap)


class LoudnessLog:
    def __init__(self):
        self.t0: float | None = None          # monotonic time of the first value
        self.values: deque[float] = deque(maxlen=int(KEEP / STEP))
        self.first = 0                         # index (since t0) of the oldest stored value
        self._acc = 0.0
        self._acc_t = 0.0
        self._slot = 0
        self.version = 0                       # goes up with every new value (widgets redraw then)

    def add(self, now: float, level_db: float, dt: float):
        """Level (dBFS) over dt seconds up to now."""
        if self.t0 is None:
            self.t0 = now
        slot = int((now - self.t0) / STEP)
        if slot != self._slot:
            self._close(slot)
        p = 10 ** (max(FLOOR_DB, level_db) / 10)
        self._acc += p * dt
        self._acc_t += dt

    def _close(self, slot: int):
        db = 10 * math.log10(self._acc / self._acc_t) if self._acc_t > 0 and self._acc > 0 else FLOOR_DB
        self._push(db)
        # gap (app hung, computer slept): fill with "nothing"
        for _ in range(min(slot - self._slot - 1, self.values.maxlen or 0)):
            self._push(FLOOR_DB)
        self._slot = slot
        self._acc = self._acc_t = 0.0
        self.version += 1

    def _push(self, db: float):
        if len(self.values) == self.values.maxlen:
            self.first += 1
        self.values.append(db)

    def window(self, start: float, end: float, n: int) -> np.ndarray:
        """n values (dB) evenly from start to end (monotonic); NaN where nothing is known (before the start,
        in the future). Per column the power mean of the values in it."""
        out = np.full(n, np.nan, np.float32)
        if self.t0 is None or n <= 0 or end <= start or not self.values:
            return out
        vals = np.fromiter(self.values, np.float32, len(self.values))
        # index of the value that belongs to time t
        edges = (np.linspace(start, end, n + 1) - self.t0) / STEP - self.first
        lo = np.floor(edges[:-1]).astype(int)
        hi = np.maximum(lo + 1, np.floor(edges[1:]).astype(int))
        power = 10 ** (vals / 10)
        csum = np.concatenate(([0.0], np.cumsum(power)))
        avail = len(vals)
        a = np.clip(lo, 0, avail)
        b = np.clip(hi, 0, avail)
        ok = b > a
        out[ok] = 10 * np.log10(np.maximum((csum[b[ok]] - csum[a[ok]]) / (b[ok] - a[ok]), 1e-12))
        return out


LOG = LoudnessLog()
