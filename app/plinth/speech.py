"""Detects whether people are **talking** near the stand instead of music playing (conversation, phone call, TV sound).

Removing voices from the music is not possible on the Zero 2 (only large AI models can do that).
Detecting *that* mostly talking is going on is cheap though – speech has a typical pattern:

- Gaps:       between syllables and words the level drops deeply, many times per second (music has a
               continuous carpet of sound; the end of a song is only *one* long gap)
- Variation:  the loudness in the voice range jumps strongly (speech 13–20 dB, music mostly 1–3 dB)
- Voice range: almost all energy lies between 150 Hz and 4 kHz (music has bass, drums, highs)

What for: during speech the recognition sends nothing (privacy – services other than Shazam send real
recordings), does not clear the shown song because of failures, and the sound-based recognition rests.
Talking *over* playing music is mostly not detected as speech (the carpet of sound fills the gaps) – that is
intended: Shazam recognizes music even with conversation next to it.

Tuning: tools/speech_tune.py (made-up speech/singing/music, WAV files or microphone).
"""
from __future__ import annotations

from collections import deque

import numpy as np

RATE = 20.0            # Hz, envelope in the voice range
WINDOW = 3.0           # s per evaluation
EVERY = 0.5            # s between two evaluations
VOICE_BAND = (300.0, 3400.0)     # envelope (syllables)
SHARE_BAND = (150.0, 4000.0)     # share of the total energy
MIN_PEAK_DB = -55.0    # it has to get at least this loud in the voice range (otherwise silence/noise)

# Thresholds (tuned with tools/speech_tune.py)
GAP_DB = 10.0          # this far below the loud level a moment counts as a "gap"
MIN_GAPS = 0.25        # share of gaps (real music has many too: 0.2–0.55 – not a feature on its own)
MIN_SYLLABLE = 0.0     # share in the syllable rate (3–7 Hz): hardly separates in tests, only for display
MIN_RUNS = 3           # this many separate gaps in the window (words/syllables) – an end of song/pause is only one (real speech: 2–10)
# Variation (dB) and voice share together – two rules, one has to match. Tuned on real recordings:
# speech 9–17.5 dB / 0.63–0.98; music with vocals at most 8.8 dB / 0.83.
RULES = ((9.0, 0.85),     # clearly varying and almost only the voice range
         (11.0, 0.65))    # varying very strongly (music never gets there), the room may sound along
ON_AFTER = 2.0         # s of continuous speech until it counts
OFF_AFTER = 2.5        # s without speech until it no longer counts

# Talking *over* music that is quieter than the voices looks like talking alone (MusicHold below)
HOLD_MATCH = 600.0     # s: a song was recognized → music is assumed for this long, even if only talking is heard
HOLD_CLEAN = 180.0     # s: the same after sound without any talking …
CLEAN_FOR = 8.0        # … that lasted this long
HOLD_SILENCE = 12.0    # s of silence: the music is off
BUSY_DB = 8.0          # a moment this far above the quiet moments counts as "somebody is speaking"


class MusicHold:
    """Is music probably still playing while people talk? Voices close to the stand cover the music, then the sound
    alone does not tell. So it remembers: a recognized song or a stretch of sound without talking means music, for
    a while – until it gets silent."""

    def __init__(self):
        self.left = 0.0            # s for which music is still assumed
        self._clean = self._silent = 0.0
        self._matched = False      # set by the recognition thread, picked up by update() in the display thread

    @property
    def active(self) -> bool:
        return self.left > 0

    def match(self):
        self._matched = True

    def reset(self):
        self.left = self._clean = self._silent = 0.0

    def update(self, silent: bool, talking: bool, dt: float) -> bool:
        self.left = max(0.0, self.left - dt)
        if self._matched:
            self._matched, self.left = False, HOLD_MATCH
        self._silent = self._silent + dt if silent else 0.0
        self._clean = 0.0 if silent or talking else self._clean + dt
        if self._silent > HOLD_SILENCE:
            self.left = 0.0
        elif self._clean >= CLEAN_FOR:
            self.left = max(self.left, HOLD_CLEAN)
        return self.active


class SpeechDetector:
    def __init__(self, samplerate: int = 48000):
        self.samplerate = samplerate
        self._bins: tuple | None = None
        self.reset()

    def reset(self):
        self._env: list[float] = []
        self._long: deque[float] = deque(maxlen=int(12 * RATE))     # the same envelope over 12 s, for busy()
        self._share: list[float] = []
        self._acc = self._acc_share = 0.0
        self._acc_n = 0
        self._t = self._eval_t = 0.0
        self._on_t = self._off_t = 0.0
        self.active = False
        self.features = {"gaps": 0.0, "runs": 0.0, "variation": 0.0, "syllable rate": 0.0, "voice share": 0.0}
        self.looks_like = False

    def _band_index(self, n_bins: int):
        if self._bins is None or self._bins[0] != n_bins:
            freqs = np.fft.rfftfreq(2 * (n_bins - 1), 1.0 / self.samplerate)
            voice = (freqs >= VOICE_BAND[0]) & (freqs <= VOICE_BAND[1])
            share = (freqs >= SHARE_BAND[0]) & (freqs <= SHARE_BAND[1])
            self._bins = (n_bins, voice, share, freqs >= 40)
        return self._bins[1:]

    def describe(self) -> str:
        f = self.features
        return (f"gaps {f['gaps']:.2f} ({f['runs']:.0f}×), variation {f['variation']:.1f} dB, "
                f"syllable rate {f['syllable rate']:.2f}, voice share {f['voice share']:.2f}")

    def busy(self, seconds: float) -> float:
        """How much of the last `seconds` is covered by voices (0–1)? Only meaningful while people are talking."""
        env = np.array(self._long.copy())
        if len(env) < 20:
            return 0.0
        return float(np.mean(env[-int(seconds * RATE):] > np.percentile(env, 15) + BUSY_DB))

    def _evaluate(self) -> bool:
        env = np.asarray(self._env)
        loud = np.percentile(env, 90)
        if loud < MIN_PEAK_DB:
            self.features = dict.fromkeys(self.features, 0.0)
            return False
        is_gap = env < loud - GAP_DB
        gaps = float(np.mean(is_gap))
        runs = int(np.sum(is_gap[1:] & ~is_gap[:-1]) + is_gap[0])
        depth = float(np.std(env))
        x = env - env.mean()
        spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        f = np.fft.rfftfreq(len(x), 1.0 / RATE)
        total = spec[(f >= 0.5) & (f <= 9.5)].sum()
        syll = float(spec[(f >= 3.0) & (f <= 7.0)].sum() / total) if total > 1e-9 else 0.0
        sh = np.asarray(self._share)
        share = float(np.mean(sh[env >= loud - GAP_DB])) if np.any(env >= loud - GAP_DB) else 0.0
        self.features = {"gaps": gaps, "runs": float(runs), "variation": depth, "syllable rate": syll,
                         "voice share": share}
        return (runs >= MIN_RUNS and gaps >= MIN_GAPS and syll >= MIN_SYLLABLE
                and any(depth >= d and share >= s for d, s in RULES))

    def update(self, power: np.ndarray | None, dt: float) -> bool:
        """One frame (raw spectrum from the analyzer). Returns: is mostly talking going on right now?"""
        if power is None:
            return self.active
        voice, share, all_ = self._band_index(len(power))
        pv = float(power[voice].sum())
        pall = float(power[all_].sum())
        self._acc += pv
        self._acc_share += float(power[share].sum()) / pall if pall > 1e-15 else 0.0
        self._acc_n += 1
        self._t += dt
        step = 1.0 / RATE
        while self._t >= step:
            n = max(1, self._acc_n)
            self._env.append(10 * np.log10(self._acc / n + 1e-15))
            self._long.append(self._env[-1])
            self._share.append(self._acc_share / n)
            self._t -= step
            if self._acc_n:
                self._acc = self._acc_share = 0.0
                self._acc_n = 0
        keep = int(WINDOW * RATE)
        if len(self._env) > keep:
            del self._env[:-keep]
            del self._share[:-keep]
        self._eval_t += dt
        if self._eval_t >= EVERY and len(self._env) >= keep:
            self._eval_t = 0.0
            self.looks_like = self._evaluate()
        if self.looks_like:
            self._on_t += dt
            self._off_t = 0.0
            if self._on_t >= ON_AFTER:
                self.active = True
        else:
            self._off_t += dt
            self._on_t = 0.0
            if self._off_t >= OFF_AFTER:
                self.active = False
        return self.active
