"""Tune the speech detection (app/plinth/speech.py), without a Pi.

  python speech_tune.py --demo          made-up cases: speech alone, music, music with vocals, talking over music
  python speech_tune.py recording.wav   one recording: print every second whether speech is detected
  python speech_tune.py --mic 60        60 s from the microphone – e.g. talk first, then music
  --device StreamCam                another microphone (list: --device ?)
  --save recording.wav              also save the microphone recording (for tuning later)
  -v                                also print the features

Wanted: speech alone → almost always "speech"; music (also with vocals) → never.
Talking over loud music may count as music (Shazam still recognizes the music).
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plinth.analysis import Analyzer       # noqa: E402
from plinth.speech import SpeechDetector   # noqa: E402
from songchange_tune import SR, FPS, demo_songs, demo_tonal, read_wav   # noqa: E402

LOW = 16000
VOWELS = [(730, 1090, 2440), (270, 2290, 3010), (300, 870, 2240), (530, 1840, 2480), (570, 840, 2410),
          (440, 1020, 2240), (660, 1720, 2410)]


def _voiced(f0: np.ndarray, formants, rng) -> np.ndarray:
    """Voiced sound: overtones of f0, weighted with three formants."""
    out = np.zeros(len(f0))
    phase = 2 * np.pi * np.cumsum(f0) / LOW
    for h in range(1, 40):
        fh = f0.mean() * h
        if fh > 4500:
            break
        amp = sum(np.exp(-((fh - F) / (60 + 0.08 * F)) ** 2) * g for F, g in zip(formants, (1.0, 0.6, 0.3)))
        amp += 0.02 / h
        out += amp * np.sin(h * phase + rng.uniform(0, 6.28))
    return out


def speech(seconds: float, seed: int = 1, f0_base: float | None = None) -> np.ndarray:
    """Made-up speech: syllables (3–7/s) with vowels, sibilants, gaps between words and pauses between sentences."""
    rng = np.random.default_rng(seed)
    f0_base = f0_base or rng.choice([110, 125, 190, 215])
    n_out = int(seconds * LOW)
    out = np.zeros(n_out + 20 * LOW)                   # buffer, cut off at the end
    pos = 0
    while pos < n_out:
        words = rng.integers(3, 12)                       # one sentence
        for _ in range(words):
            for _ in range(rng.integers(1, 4)):           # syllables per word
                d = int(rng.uniform(0.11, 0.26) * LOW)
                t = np.arange(d) / LOW
                f0 = f0_base * (1 + 0.12 * np.sin(2 * np.pi * rng.uniform(0.5, 2) * t)) * rng.uniform(0.9, 1.15)
                syl = _voiced(f0, VOWELS[rng.integers(len(VOWELS))], rng)
                env = np.sin(np.pi * np.minimum(1, t / (d / LOW))) ** 0.6
                syl *= env * rng.uniform(0.5, 1.0)
                if rng.random() < 0.35:                    # sibilant / plosive before it
                    n = int(0.05 * LOW)
                    noise = np.diff(rng.normal(0, 1, n + 1)) * 0.25
                    syl[:n] += noise * np.hanning(n)
                end = min(len(out), pos + d)
                out[pos:end] += syl[:end - pos]
                pos = end + int(rng.uniform(0.0, 0.04) * LOW)
            pos += int(rng.uniform(0.04, 0.16) * LOW)     # gap between words
        pos += int(rng.uniform(0.25, 0.9) * LOW)          # pause between sentences
    return out[:n_out]


def singing(seconds: float, seed: int = 2) -> np.ndarray:
    """Made-up singing: held notes with vibrato, phrases with breathing pauses."""
    rng = np.random.default_rng(seed)
    n_out = int(seconds * LOW)
    out = np.zeros(n_out + 20 * LOW)
    pos = 0
    base = rng.choice([196, 220, 262])
    while pos < n_out:
        for _ in range(rng.integers(4, 10)):
            d = int(rng.uniform(0.25, 1.1) * LOW)
            t = np.arange(d) / LOW
            note = base * 2 ** (rng.choice([0, 2, 4, 5, 7, 9]) / 12)
            f0 = note * (1 + 0.012 * np.sin(2 * np.pi * 5.5 * t))
            s = _voiced(f0, VOWELS[rng.integers(len(VOWELS))], rng)
            s *= np.minimum(1, np.minimum(t / 0.04, (d / LOW - t) / 0.06))
            end = min(len(out), pos + d)
            out[pos:end] += s[:end - pos]
            pos = end + int(rng.uniform(0.0, 0.05) * LOW)
        pos += int(rng.uniform(0.3, 1.2) * LOW)
    return out[:n_out]


def _to48(x: np.ndarray, db: float) -> np.ndarray:
    x = x / (np.sqrt(np.mean(x ** 2)) + 1e-12) * 10 ** (db / 20)
    y = np.repeat(x.astype(np.float32), SR // LOW)
    return np.stack([y, y], axis=1)


def _room(n: int, seed: int = 9) -> np.ndarray:
    rng = np.random.default_rng(seed)
    r = rng.normal(0, 10 ** (-66 / 20), (n, 1)).astype(np.float32)
    return np.repeat(r, 2, axis=1)


def run(stream: np.ndarray, verbose: bool = False, label: str = "") -> float:
    """Share of the time in which speech is detected (after 3 s warm-up)."""
    an, det = Analyzer(SR), SpeechDetector(SR)
    hop, dt = SR // FPS, 1 / FPS
    on = n = 0
    last = -1
    for i in range(an.n_fft, len(stream), hop):
        t = i / SR
        an.process(stream[i - an.n_fft:i], dt)
        active = det.update(an.power, dt)
        if t > 3:
            n += 1
            on += active
        if verbose and int(t) != last:
            last = int(t)
            print(f"  {label}{t:6.0f} s  {'SPEECH' if active else '–     '}  {det.describe()}")
    return on / max(1, n)


def demo(verbose: bool):
    secs = 60
    tonal = demo_tonal(n=2, seconds=secs, seed=5)
    noise = demo_songs(n=1, seconds=secs, seed=5)
    cases = []
    for seed in (1, 2, 3):
        sp = _to48(speech(secs, seed)[: secs * LOW], -32)
        cases.append((f"Speech alone (voice {seed})", sp + _room(len(sp)), "high"))
    sp = _to48(speech(secs, 4)[: secs * LOW], -44)
    cases.append(("Quiet conversation", sp + _room(len(sp)), "high"))
    for k, song in enumerate(tonal):
        cases.append((f"Music {k + 1}", song, "0"))
    cases.append(("Music (noise)", noise[0], "0"))
    for k, song in enumerate(tonal):
        voc = _to48(singing(secs, seed=k + 2)[: secs * LOW], -26)
        cases.append((f"Music {k + 1} with vocals", song[: len(voc)] + voc, "0"))
    for k, song in enumerate(tonal):
        sp = _to48(speech(secs, k + 5)[: secs * LOW], -30)
        cases.append((f"Talking over music {k + 1}", song[: len(sp)] + sp, "any"))
    quiet = tonal[0] * 10 ** (-20 / 20)
    sp = _to48(speech(secs, 8)[: secs * LOW], -34)
    cases.append(("Talking over quiet music", quiet[: len(sp)] + sp, "any"))
    print(f"{'Case':34s} speech detected   (wanted)")
    for name, x, want in cases:
        share = run(x, verbose, f"{name[:16]:16s}")
        print(f"{name:34s} {share * 100:5.0f} %            ({want})")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="*")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--mic", type=float, metavar="SEK")
    p.add_argument("--save", metavar="FILE.wav", help="also save the recording (--mic) as WAV")
    p.add_argument("--device", help="input device (name or part of it, e.g. StreamCam); list: --device ?")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    if a.demo:
        demo(a.verbose)
    elif a.mic:
        import sounddevice as sd
        if a.device == "?":
            print(sd.query_devices())
            return
        if a.device:
            sd.default.device = (a.device, None)
            print(f"Input device: {sd.query_devices(a.device, 'input')['name']}")
        print(f"Listening for {a.mic:.0f} s …")
        rec = sd.rec(int(a.mic * SR), samplerate=SR, channels=2, dtype="float32", blocking=True)
        if a.save:
            import wave
            with wave.open(a.save, "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes((np.clip(rec, -1, 1) * 32767).astype("<i2").tobytes())
            print(f"Saved: {a.save}")
        print(f"Speech in {run(rec, True) * 100:.0f} % of the time")
    elif a.files:
        for f in a.files:
            print(f"{f}: speech in {run(read_wav(f), a.verbose) * 100:.0f} % of the time")
    else:
        p.print_help()


if __name__ == "__main__":
    main()
