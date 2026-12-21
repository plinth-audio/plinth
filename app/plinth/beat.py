"""Beat and tempo: estimates BPM and where the beats are from the sound.

Runs in its own thread, but only while a widget asks for it (`TRACKER.state()` in the last 3 s),
otherwise it sleeps. Once per second:
1. take the last 8 s of audio, downsample to 12 kHz,
2. compute the onset curve (spectral flux, ~94 values/s),
3. tempo from the autocorrelation (60–180 BPM, slight preference around 120 BPM),
4. phase: where are the beats (comb over the curve) → last beat + interval.
From that, widgets predict the next beat themselves (`pulse(now)`), so that they stay smoothly on the beat
between estimates.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import numpy as np

SECONDS = 8.0
SR = 12000
FRAME, HOP = 512, 128
FPS = SR / HOP                    # values of the onset curve per second
BPM_MIN, BPM_MAX = 60, 180


@dataclass
class BeatState:
    bpm: float = 0.0              # 0 = unknown
    confidence: float = 0.0       # 0 … 1
    period: float = 0.0           # s per beat
    last_beat: float = 0.0        # monotonic time of a beat
    count_from: float = 0.0       # monotonic: 1-2-3-4 is counted from here (since a stable tempo)

    def phase(self, now: float) -> tuple[float, int]:
        """(time since the last beat in s, number of the beat since count_from)."""
        if self.period <= 0:
            return 99.0, 0
        n = np.floor((now - self.last_beat) / self.period)
        since = now - (self.last_beat + n * self.period)
        k = int(round((self.last_beat + n * self.period - self.count_from) / self.period))
        return float(since), k

    def pulse(self, now: float, decay: float = 0.18) -> float:
        """1 right on the beat, falls off softly afterwards; 0 without a reliable tempo."""
        if self.bpm <= 0:
            return 0.0
        since, _ = self.phase(now)
        return float(np.exp(-since / decay)) * min(1.0, 0.4 + self.confidence)


_WINDOW = np.hanning(FRAME).astype(np.float32)
_LOW = int(250 / (SR / FRAME)) + 1                      # FFT bins up to 250 Hz (kick drum, bass)


def _clean(flux: np.ndarray) -> np.ndarray:
    k = int(FPS * 0.4)                                  # subtract a moving average over 0.4 s
    local = np.convolve(flux, np.ones(k) / k, mode="same")
    return np.maximum(0, flux - local)


def onset_envelope(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mono audio at SR → (onset curve all frequencies, bass only), FPS values/s each, cleaned, ≥ 0."""
    n = 1 + (len(x) - FRAME) // HOP
    if n < 8:
        return np.zeros(0), np.zeros(0)
    frames = np.lib.stride_tricks.sliding_window_view(x.astype(np.float32), FRAME)[::HOP][:n]
    spec = np.abs(np.fft.rfft(frames * _WINDOW, axis=1))
    spec = np.log1p(100 * spec / (spec.max() + 1e-9))
    rise = np.maximum(0, np.diff(spec, axis=0))
    return _clean(rise.sum(axis=1)), _clean(rise[:, 1:_LOW].sum(axis=1))


def estimate(env: np.ndarray, low: np.ndarray | None = None, prev_bpm: float = 0.0) -> tuple[float, float, float]:
    """Onset curves → (bpm, confidence, phase_frames: frames from the end of the curve back to the last beat).
    Tempo from all frequencies, position of the beats mainly from the bass (otherwise it lands on the hi-hat)."""
    if len(env) < FPS * 4 or env.std() < 1e-9:
        return 0.0, 0.0, 0.0
    if low is not None and len(low) == len(env) and low.max() > 0:      # bass counts double (beats)
        env = env / (env.max() + 1e-9) * 0.5 + low / low.max()
    e = env - env.mean()
    lag_min, lag_max = int(FPS * 60 / BPM_MAX), int(FPS * 60 / BPM_MIN) + 1
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    ac = ac / (ac[0] + 1e-9)
    lags = np.arange(lag_min, lag_max)
    bpms = 60 * FPS / lags
    prior = np.exp(-0.5 * (np.log2(bpms / 120) / 0.9) ** 2)
    if prev_bpm > 0:                                    # hold on to the previous tempo (calm display)
        prior *= 1 + 0.5 * np.exp(-0.5 * ((bpms - prev_bpm) / 2.5) ** 2)
    score = ac[lags]
    best = int(np.argmax(score * prior))
    # caught half the tempo (e.g. snare only on 2 and 4)? Then take double if it fits almost as well.
    half = int(round(lags[best] / 2))
    if half >= lag_min and ac[half] > 0.6 * ac[lags[best]] and 60 * FPS / half <= 160:
        best = half - lag_min
    lag = float(lags[best])
    if 0 < best < len(lags) - 1:                        # parabola through the neighbours → more precise than 1 frame
        a, b, c = score[best - 1], score[best], score[best + 1]
        den = a - 2 * b + c
        if den < 0:
            lag += 0.5 * (a - c) / den
    conf = float(np.clip(ac[lags[best]] * 2.5, 0, 1))   # real music: ~0.15–0.45 → 0.4–1
    # phase: comb with spacing lag over the last beats, best shift
    P = lag
    shifts = np.arange(int(np.ceil(P)))
    total = np.zeros(len(shifts))
    ph = env
    for k in range(int((len(env) - P) // P)):
        pos = (len(env) - 1 - shifts - k * P).astype(int)
        total += ph[pos] * (0.85 ** k)
    phase = float(shifts[int(np.argmax(total))])
    return 60 * FPS / lag, conf, phase


class BeatTracker:
    def __init__(self):
        self.source = None
        self.samplerate = 48000
        self._state = BeatState()
        self._wanted = 0.0
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._history: list[float] = []
        self.muted = False

    def attach(self, source, samplerate: int):
        self.source, self.samplerate = source, samplerate

    def state(self) -> BeatState:
        """Current state; starts the thread when needed."""
        self._wanted = time.monotonic()
        if self._thread is None and self.source is not None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="beat")
            self._thread.start()
        with self._lock:
            return self._state

    def _run(self):
        while True:
            if time.monotonic() - self._wanted > 3.0:
                time.sleep(0.5)
                continue
            t0 = time.monotonic()
            try:
                self.update()
            except Exception as e:  # noqa: BLE001 – never disturb the app
                print(f"Takt: {e}")
            time.sleep(max(0.2, 1.0 - (time.monotonic() - t0)))

    def update(self):
        n = int(self.samplerate * SECONDS)
        raw = self.source.latest(n)
        now = time.monotonic()
        x = raw.mean(axis=1) if raw.ndim == 2 else raw
        q = max(1, int(round(self.samplerate / SR)))
        x = x[: len(x) // q * q].reshape(-1, q).mean(axis=1)          # roughly to 12 kHz
        rms = float(np.sqrt(np.mean(x ** 2)) + 1e-12)
        if self.muted or 20 * np.log10(rms) < -60:                     # silence: no tempo
            self._history.clear()
            with self._lock:
                self._state = BeatState()
            return
        env, low = onset_envelope(x)
        prev = self._state.bpm
        bpm, conf, phase = estimate(env, low, prev)
        if bpm <= 0 or conf < 0.25:
            with self._lock:
                self._state = BeatState(confidence=conf)
            self._history.clear()
            return
        self._history = (self._history + [bpm])[-5:]
        shown = float(np.median(self._history))                        # calm display
        period = 60.0 / shown
        # end of the curve ≈ now minus half the window length
        last = now - (phase + 0.5) / FPS - FRAME / 2 / SR
        old = self._state
        stable = old.bpm > 0 and abs(old.bpm - shown) < 3
        with self._lock:
            self._state = BeatState(bpm=shown, confidence=conf, period=period, last_beat=last,
                                    count_from=old.count_from if stable else last)


TRACKER = BeatTracker()
