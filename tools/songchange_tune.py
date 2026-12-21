"""Tune the song change detection (app/plinth/songchange.py) with real music, without a Pi.

  python songchange_tune.py song1.wav song2.wav song3.wav   join songs without gaps (like a live album)
                                                        and count: changes detected / missed / false alarms
  python songchange_tune.py --demo                          the same with made-up songs (chords, beat, verse/chorus;
                                                        neighbouring songs with the same timbre, only key/tempo differ)
  python songchange_tune.py --mic 120                       listen to the microphone for 120 s and report changes
  --device StreamCam                another microphone (list: --device ?)
  -v                                                    print distance and threshold every second

Convert other formats to WAV (Mac):  afconvert -f WAVE -d LEI16@48000 song.m4a song.wav
Songs that sound similar (same album) work best for testing – that is the hard case.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from plinth.analysis import Analyzer          # noqa: E402
from plinth.songchange import ChangeDetector  # noqa: E402

SR = 48000
FPS = 30
HIT_WINDOW = 25.0      # s after a real change, a report counts as a hit


def read_wav(path: str) -> np.ndarray:
    with wave.open(path) as w:
        sr, ch, width, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if width == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
             << 8 >> 8).astype(np.float32) / 8388608
    elif width == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    else:
        sys.exit(f"{path}: {width * 8}-bit is not supported (afconvert -d LEI16 …)")
    x = x.reshape(-1, ch)
    x = np.repeat(x, 2, axis=1) if ch == 1 else x[:, :2]
    if sr != SR:                       # simple linear resampling is enough here
        t = np.arange(int(len(x) * SR / sr)) * sr / SR
        x = np.stack([np.interp(t, np.arange(len(x)), x[:, c]) for c in range(2)], axis=1).astype(np.float32)
    return x


def demo_songs(n: int = 6, seconds: float = 150.0, seed: int = 3) -> list[np.ndarray]:
    """Made-up songs: noise with its own timbre and beat, verse/chorus with jumps in loudness and
    timbre (these must NOT count as a change). Neighbouring songs partly sound similar."""
    rng = np.random.default_rng(seed)
    nb = 2048
    freqs = np.fft.rfftfreq(2 * nb, 1 / SR)
    oct_ = np.log2(np.maximum(freqs, 20) / 1000)
    songs = []
    base = rng.normal(0, 4, 6)
    for i in range(n):
        if i % 2 == 0:
            base = rng.normal(0, 4, 6)               # new sound world
        coef = base + rng.normal(0, 2.0, 6)          # neighbouring songs: only slightly different
        env_db = sum(c * np.cos(k * np.pi * (oct_ + 5) / 9.5) for k, c in enumerate(coef)) - 3 * oct_
        bpm = rng.uniform(80, 150)
        total = int(seconds * SR)
        out = np.zeros(total, np.float32)
        pos = 0
        section_len = int(rng.uniform(14, 22) * SR)
        while pos < total:
            sec = (pos // section_len) % 2                     # 0 Strophe, 1 Refrain
            env = env_db + (rng.normal(0, 1.5, len(env_db)) * 0) + sec * (1.5 * oct_)   # Refrain heller
            gain = 10 ** ((-26 + sec * 5) / 20)                # chorus 5 dB louder
            spec = (rng.normal(size=len(freqs)) + 1j * rng.normal(size=len(freqs))) * 10 ** (env / 20)
            block = np.fft.irfft(spec)[:nb].astype(np.float32)
            t = (pos + np.arange(nb)) / SR
            beat = (t * bpm / 60) % 1
            block *= (0.45 + np.exp(-beat * 9)) * gain / (np.std(block) + 1e-9)
            out[pos:pos + nb] = block[:max(0, min(nb, total - pos))]
            pos += nb
        songs.append(np.stack([out, out], axis=1))
    return songs


NOTE = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}
MAJOR = [0, 2, 4, 5, 7, 9, 11]


def demo_tonal(n: int = 6, seconds: float = 150.0, seed: int = 3) -> list[np.ndarray]:
    """Made-up songs with chords, bass, drums. Pairs of neighbouring songs share their timbre (same
    "band") and only differ in key and tempo – the hard case. Verse/chorus: other chords,
    louder, brighter (must NOT count as a change)."""
    rng = np.random.default_rng(seed)
    sr = 16000
    songs = []
    for i in range(n):
        if i % 2 == 0:      # new "band": overtones, noise share
            harm = np.abs(rng.normal(0, 1, 8)) * (1 / np.arange(1, 9)) ** rng.uniform(0.6, 1.4)
            hat_gain = rng.uniform(0.02, 0.08)
        key = int(rng.integers(12))
        bpm = float(rng.uniform(78, 150))
        beat = 60 / bpm
        total = int(seconds * sr)
        t = np.arange(total) / sr
        out = np.zeros(total)
        section = 16 * 4 * beat                          # 16 bars per part
        sec_idx = (t // section).astype(int) % 2         # 0 Strophe, 1 Refrain
        verse, chorus = [0, 4, 5, 3], [5, 3, 0, 4]       # I V vi IV / vi IV I V (degrees)
        bar = (t // (4 * beat)).astype(int)
        degree = np.where(sec_idx == 0, np.take(verse, bar % 4), np.take(chorus, bar % 4))
        for voice in range(4):                          # bass + triad
            step = np.array([0, 0, 2, 4])[voice]
            idx = degree + step
            semis = np.take(MAJOR, idx % 7) + 12 * (idx // 7) + key
            midi = semis + (36 if voice == 0 else 60)
            f = 440 * 2 ** ((midi - 69) / 12)
            phase = 2 * np.pi * np.cumsum(f) / sr
            bright = np.where(sec_idx == 1, 1.0, 0.6)
            for h, a in enumerate(harm, start=1):
                if f.max() * h < sr / 2:
                    out += a * bright ** (h - 1) * np.sin(h * phase) * (1.4 if voice == 0 else 0.6)
        pos = (t % beat) / beat
        out *= 0.6 + 0.4 * np.exp(-pos * 6)              # attack per beat
        kick = np.sin(2 * np.pi * 55 * (t % beat)) * np.exp(-(t % beat) * 25) * 3
        hats = rng.normal(0, 1, total) * np.exp(-((t % (beat / 2)) * 60)) * hat_gain * 20
        out += kick + hats
        out *= np.where(sec_idx == 1, 10 ** (5 / 20), 1.0)
        out = out / (np.sqrt(np.mean(out ** 2)) + 1e-9) * 10 ** (-24 / 20)
        x = np.repeat(out.astype(np.float32), SR // sr)   # roughly to 48 kHz
        songs.append(np.stack([x, x], axis=1))
        print(f"  Song {i}: key {list(NOTE)[key]} major, {bpm:.0f} BPM" + (" (same band as before)" if i % 2 else ""))
    return songs


def run(stream: np.ndarray, changes: list[float], verbose: bool) -> tuple[int, int, int]:
    an, det = Analyzer(SR), ChangeDetector()
    hop, dt = SR // FPS, 1 / FPS
    found: list[tuple[float, float]] = []
    last_print = -1
    for i in range(an.n_fft, len(stream), hop):
        t = i / SR
        f = an.process(stream[i - an.n_fft:i], dt)
        began = det.update(an.band_db, f.level_db, f.silent, dt, an.power)
        if began is not None:
            found.append((t, t - began))
            print(f"  {t:7.1f} s  change reported (estimated start {t - began:.1f} s; {det.trigger_desc})")
        if verbose and int(t) != last_print:
            last_print = int(t)
            print(f"  {t:7.1f} s  sum {det.score:4.1f} (threshold {det.threshold:.1f})  {det.describe()}")
    hits = misses = 0
    used = set()
    for c in changes:
        m = [k for k, (t, _) in enumerate(found) if c <= t <= c + HIT_WINDOW and k not in used]
        if m:
            hits += 1
            used.add(m[0])
            print(f"  Change at {c:6.1f} s: detected after {found[m[0]][0] - c:.1f} s")
        else:
            misses += 1
            print(f"  Change at {c:6.1f} s: missed")
    false = len(found) - len(used)
    return hits, misses, false


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="*")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--mic", type=float, metavar="SEK")
    p.add_argument("--device", help="input device (name or part of it, e.g. StreamCam); list: --device ?")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()

    if a.mic:
        import sounddevice as sd
        if a.device == "?":
            print(sd.query_devices())
            return
        if a.device:
            sd.default.device = (a.device, None)
            print(f"Input device: {sd.query_devices(a.device, 'input')['name']}")
        print(f"Listening for {a.mic:.0f} s …")
        rec = sd.rec(int(a.mic * SR), samplerate=SR, channels=2, dtype="float32", blocking=True)
        run(rec, [], a.verbose)
        return
    songs = demo_tonal() if a.demo else [read_wav(f) for f in a.files]
    if not songs:
        p.print_help()
        return
    changes, t = [], 0.0
    for s in songs[:-1]:
        t += len(s) / SR
        changes.append(t)
    stream = np.concatenate(songs)
    print(f"{len(songs)} songs, {len(stream) / SR / 60:.1f} min, changes at "
          + ", ".join(f"{c:.0f} s" for c in changes))
    t0 = time.perf_counter()
    hits, misses, false = run(stream, changes, a.verbose)
    took = time.perf_counter() - t0
    print(f"\nDetected {hits}/{len(changes)}, missed {misses}, false alarms {false} "
          f"({false / (len(stream) / SR / 3600):.1f} per hour). Computing time {took:.1f} s.")


if __name__ == "__main__":
    main()
