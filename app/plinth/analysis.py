"""FFT analysis: turns audio samples into bands (0 … 1), peaks and levels."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Frame:
    bands: np.ndarray      # smoothed bar heights 0 … 1
    peaks: np.ndarray      # peak marks 0 … 1
    level_db: float        # RMS level in dBFS
    silent: bool           # below the silence threshold
    no_signal: bool        # exact zeros only: the device delivers nothing (access denied, muted)
    samples: np.ndarray    # the last n_fft raw samples, mono (for the waveform)
    channel_db: np.ndarray # RMS left/right in dBFS over ~43 ms (for the VU meter)
    track: object = None   # recognized song (recognition.Track) or None – see the views documentation
    events: tuple = ()     # events of the last seconds (events.Event: new song, microphone off/on …)


class AutoGain:
    """Automatic gain that ignores short outliers (coughing, clapping, a door).

    Reference level = a high percentile of the values of the last `window` seconds, smoothly followed (up fast,
    down at `down_db_s`). A noise shorter than (100 − pct) % of the window hardly moves it:
    with 3 s and 85 % that is up to ≈ 0.4 s. Before, the gain jumped up with every cough and
    took up to 10 s until the music was shown large again.
    """

    def __init__(self, init_db: float, floor_db: float, window: float = 3.0, pct: float = 85.0,
                 up_db_s: float = 40.0, down_db_s: float = 6.0):
        self.ref_db = init_db
        self.floor_db, self.window, self.pct = floor_db, window, pct
        self.up, self.down = up_db_s, down_db_s
        self._vals: list[float] = []
        self._dts: list[float] = []
        self._span = 0.0

    def update(self, value_db: float, dt: float) -> float:
        dt = max(dt, 1e-3)
        self._vals.append(value_db)
        self._dts.append(dt)
        self._span += dt
        while self._span > self.window and len(self._vals) > 1:
            self._span -= self._dts.pop(0)
            self._vals.pop(0)
        target = max(float(np.percentile(self._vals, self.pct)), self.floor_db)
        if target > self.ref_db:
            self.ref_db = min(target, self.ref_db + self.up * dt)
        else:
            self.ref_db = max(target, self.ref_db - self.down * dt)
        return self.ref_db


class Analyzer:
    def __init__(
        self,
        samplerate: int = 48000,
        n_fft: int = 4096,
        bands: int = 64,
        fmin: float = 40.0,
        fmax: float = 16000.0,
        range_db: float = 45.0,        # dynamic range of the bars
        tilt_db_per_oct: float = 3.0,  # lifts the highs (music falls off towards the top)
        silence_db: float = -60.0,     # below this counts as silence
    ):
        self.n_fft = n_fft
        self.range_db = range_db
        self.silence_db = silence_db
        self.window = np.hanning(n_fft).astype(np.float32)
        self._norm = 4.0 / float(self.window.sum()) ** 2   # full-scale sine → 0 dB

        freqs = np.fft.rfftfreq(n_fft, 1.0 / samplerate)
        edges = np.geomspace(fmin, fmax, bands + 1)
        idx = np.searchsorted(freqs, edges)
        self._lo = idx[:-1]
        self._hi = np.maximum(idx[1:], self._lo + 1)       # at least one FFT bin per band
        centers = np.sqrt(edges[:-1] * edges[1:])
        self._tilt = tilt_db_per_oct * np.log2(centers / 1000.0)

        self.bands = np.zeros(bands)
        self.peaks = np.zeros(bands)
        self._peak_hold = np.zeros(bands)
        self._gain = AutoGain(-40.0, -55.0)   # automatic gain: loudest band level
        self.band_db = np.full(bands, -120.0)
        self.power: np.ndarray | None = None

    def process(self, samples: np.ndarray, dt: float) -> Frame:
        """samples: Form (n, 2), Stereo."""
        stereo = samples[-self.n_fft:]
        short = stereo[-2048:].astype(np.float64)
        channel_db = 20 * np.log10(np.sqrt(np.mean(short ** 2, axis=0)) + 1e-12)
        x = stereo.mean(axis=1)
        rms =float(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)
        level_db = 20 * np.log10(rms)
        silent = level_db < self.silence_db

        power = np.abs(np.fft.rfft(x * self.window)) ** 2 * self._norm
        self.power = power             # raw spectrum (for song change detection: harmony)
        csum = np.concatenate(([0.0], np.cumsum(power)))
        band_pow = (csum[self._hi] - csum[self._lo]) / (self._hi - self._lo)
        band_db = 10 * np.log10(band_pow + 1e-12) + self._tilt
        self.band_db = band_db         # raw, without auto gain (for song change detection)

        # auto gain (AutoGain): short loud noises hardly move it, never below −55 dB; silence pulls it down
        top = -55.0 if silent else float(band_db.max())
        ref_db = self._gain.update(top, dt)
        target = np.clip((band_db - (ref_db - self.range_db)) / self.range_db, 0.0, 1.0)
        if silent:
            target[:] = 0.0

        rising = target > self.bands
        self.bands = np.where(
            rising,
            self.bands + (target - self.bands) * 0.65,
            np.maximum(target, self.bands - 2.2 * dt),        # falls off completely in ~0.45 s
        )

        new_peak = self.bands >= self.peaks
        self.peaks = np.where(new_peak, self.bands, self.peaks)
        self._peak_hold = np.where(new_peak, 0.5, self._peak_hold - dt)
        falling = (self._peak_hold <= 0) & ~new_peak
        self.peaks = np.where(falling, np.maximum(self.bands, self.peaks - 0.9 * dt), self.peaks)

        return Frame(self.bands.copy(), self.peaks.copy(), level_db, silent, not np.any(x), x, channel_db)
