"""Detect song changes without a pause from the sound (live albums, mixes, playlists with transitions).

Idea: a song keeps its "signature" for minutes, even when verse and chorus alternate. For three
features we compare how it sounds right now (short moving average) with the song so far (long average):

- timbre     how strong which frequency ranges are (16 groups, without loudness) – instruments, mix
- harmony    how strongly the 12 notes of the scale occur (chroma) – key and typical chords
- rhythm     at which intervals onsets repeat (autocorrelation of the onsets) – tempo, groove

Each feature learns how much it usually varies *in this song*. A change is reported when the features
together are clearly and persistently above that: one feature very strongly or two noticeably. Songs that
sound alike (same band, same timbre) usually differ in key or tempo.

False alarms only cost one extra request. Missed changes are caught by the remaining time from the recognition
service or the normal interval. Cost per frame: a small matrix (12 × ~350) and a few averages,
once per second an autocorrelation over 120 values – negligible even on the Zero 2.

Check/tune the values with real music: tools/songchange_tune.py (WAV files, microphone or --demo).
"""
from __future__ import annotations

import math

import numpy as np

GROUPS = 16            # 64 bands → 16 groups (smoother, less random)
TAU_NORM = 60.0        # s, usual variation per feature in this song
WARMUP = 15.0          # s of music before comparing (after start, pause or a detected change)
TRIGGER = 2.6          # sum of the excesses (feature / usual variation − 1) from which a change is reported
HOLD = 2.0             # s it has to persist
LEVEL_WEIGHT = 0.3     # loudness counts less than the sound (the chorus is often just louder)

# rhythm
ONSET_RATE = 20.0      # Hz, onset curve
RHYTHM_WINDOW = 6.0    # s per autocorrelation
RHYTHM_EVERY = 1.0     # s
LAGS = (6, 31)         # 0,3 … 1,5 s (200 … 40 BPM)


class _Feature:
    """Short and long average of a feature, distance and usual variation."""

    def __init__(self, tau_short: float, tau_long: float, floor: float):
        self.tau_s, self.tau_l, self.floor = tau_short, tau_long, floor
        self.short: np.ndarray | None = None
        self.long: np.ndarray | None = None
        self.norm = floor
        self.dist = 0.0

    def rebaseline(self):
        if self.short is not None:
            self.long = self.short.copy()
        self.norm = max(self.norm * 0.8, self.floor)   # a new song usually varies similarly

    def update(self, vec: np.ndarray, dt: float, distance) -> None:
        if self.short is None:
            self.short, self.long = vec.copy(), vec.copy()
            return
        self.short += (vec - self.short) * (1 - math.exp(-dt / self.tau_s))
        self.long += (vec - self.long) * (1 - math.exp(-dt / self.tau_l))
        self.dist = float(distance(self.short, self.long))

    def learn(self, dt: float, tau: float):
        self.norm += (self.dist - self.norm) * (1 - math.exp(-dt / tau))
        self.norm = max(self.norm, self.floor)

    @property
    def ratio(self) -> float:
        return self.dist / max(self.norm, self.floor)


def _rms(a, b):
    return np.sqrt(np.mean((a[:-1] - b[:-1]) ** 2)) + LEVEL_WEIGHT * abs(a[-1] - b[-1])


def _cos_dist(a, b):
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return 1.0 - float(np.dot(a, b) / (na * nb))


class ChangeDetector:
    def __init__(self, samplerate: int = 48000):
        self.samplerate = samplerate
        self._chroma_m: np.ndarray | None = None
        self._chroma_bins = 0
        self.reset()

    def reset(self):
        self.timbre = _Feature(4.0, 60.0, floor=1.4)       # dB
        self.harmony = _Feature(8.0, 40.0, floor=0.02)     # cosine distance
        self.rhythm = _Feature(6.0, 30.0, floor=0.06)      # cosine distance
        self.age = 0.0          # s since restarting
        self.above = 0.0        # s the sum has already been above the threshold
        self.score = 0.0        # sum of the excesses (for tools/display)
        self.threshold = TRIGGER
        self.warmup = WARMUP
        self.trigger = (0.0, TRIGGER)   # (sum, threshold) at the last reported change
        self.trigger_desc = ""
        self._prev_bands: np.ndarray | None = None
        self._onset_acc = self._onset_t = 0.0
        self._onsets: list[float] = []
        self._rhythm_t = 0.0

    @property
    def features(self) -> dict[str, _Feature]:
        return {"timbre": self.timbre, "harmony": self.harmony, "rhythm": self.rhythm}

    def describe(self) -> str:
        return ", ".join(f"{k} {f.ratio:.1f}×" for k, f in self.features.items())

    def _rebaseline(self):
        for f in self.features.values():
            f.rebaseline()
        self.age = 0.0
        self.above = 0.0

    # ---------- features ----------
    def _chroma(self, power: np.ndarray) -> np.ndarray | None:
        if self._chroma_m is None or self._chroma_bins != len(power):
            n_fft = 2 * (len(power) - 1)
            freqs = np.fft.rfftfreq(n_fft, 1.0 / self.samplerate)
            use = (freqs >= 100) & (freqs <= 4000)
            pitch = 12 * np.log2(np.maximum(freqs, 1) / 440.0) + 69
            near = np.round(pitch)
            w = np.exp(-((pitch - near) ** 2) / (2 * 0.22 ** 2)) * use
            m = np.zeros((12, len(power)))
            m[(near.astype(int) % 12)[use], np.nonzero(use)[0]] = w[use]
            self._chroma_m, self._chroma_bins = m, len(power)
        c = self._chroma_m @ np.sqrt(power)
        s = c.sum()
        return c / s if s > 1e-12 else None

    def _rhythm(self, band_db: np.ndarray, dt: float) -> np.ndarray | None:
        """Collect the onset curve (positive change per band) at a fixed rate; autocorrelation every second."""
        if self._prev_bands is not None:
            self._onset_acc += float(np.maximum(0.0, band_db - self._prev_bands).sum()) * dt
        self._prev_bands = band_db.copy()
        self._onset_t += dt
        step = 1.0 / ONSET_RATE
        while self._onset_t >= step:
            self._onsets.append(self._onset_acc / step)
            self._onset_acc = 0.0
            self._onset_t -= step
        n = int(RHYTHM_WINDOW * ONSET_RATE)
        if len(self._onsets) > n:
            del self._onsets[:-n]
        self._rhythm_t += dt
        if self._rhythm_t < RHYTHM_EVERY or len(self._onsets) < n:
            return None
        self._rhythm_t = 0.0
        x = np.asarray(self._onsets) - np.mean(self._onsets)
        full = np.correlate(x, x, mode="full")[n - 1:]
        if full[0] <= 1e-9:
            return None
        acf = full[LAGS[0]:LAGS[1]] / full[0]
        return np.maximum(acf, 0.0)

    # ---------- je Bild ----------
    def update(self, band_db: np.ndarray, level_db: float, silent: bool, dt: float,
               power: np.ndarray | None = None) -> float | None:
        """Process one frame. Returns: None, or for a detected change: how many seconds ago it began."""
        if silent:
            self.reset()        # pause: the recognition detects that by itself
            return None
        band_db = np.asarray(band_db, dtype=np.float64)
        n = len(band_db) // GROUPS * GROUPS
        g = band_db[:n].reshape(GROUPS, -1).mean(axis=1)
        self.timbre.update(np.append(g - g.mean(), level_db), dt, _rms)
        if power is not None:
            c = self._chroma(power)
            if c is not None:
                self.harmony.update(c, dt, _cos_dist)
        r = self._rhythm(band_db, dt)
        if r is not None:
            self.rhythm.update(r, RHYTHM_EVERY, _cos_dist)
        self.age += dt

        feats = self.features.values()
        self.score = float(sum(max(0.0, f.ratio - 1.0) for f in feats))
        if self.age < WARMUP:
            for f in feats:          # already learn the usual variation, but report nothing yet
                f.learn(dt, 5.0)
            return None
        if self.score > TRIGGER:
            self.above += dt
            if self.above >= HOLD:
                self.trigger = (self.score, TRIGGER)
                self.trigger_desc = self.describe()
                began = self.above + 3.0      # the short averages lag about this much behind
                self._rebaseline()
                return began
        else:
            self.above = 0.0
            for f in feats:
                f.learn(dt, TAU_NORM)
        return None
