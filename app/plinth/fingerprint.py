"""Audio fingerprint (same principle as Shazam, "landmarks"), numpy only.

1. Audio at 8 kHz, spectrogram (512-point FFT, hop 256 → 31.25 columns/s, 15.6 Hz per row).
2. Peaks: points that are the loudest in their neighbourhood (± 8 rows, ± 6 columns) and clearly above the
   floor; at most the ~25 most prominent per second.
3. For each peak (anchor) up to FAN partners shortly after → code from (anchor frequency, frequency gap, time gap),
   21 bits. The code comes with the anchor's column.
When recognizing, a hit has many codes with **the same time offset** (song column −
snippet column); room reverb, conversation and noise only give scattered random hits.
"""
from __future__ import annotations

import numpy as np

SR = 8000
N_FFT = 512
HOP = 256
FPS = SR / HOP                  # columns per second (31.25)
F_NEI, T_NEI = 8, 6             # neighbourhood for peaks (rows, columns)
PEAKS_PER_S = 25
FAN = 5                         # Partner je Anker
DT_MAX = 63                     # columns (≈ 2 s)
DF_MAX = 63                     # rows
F_MIN, F_MAX = 4, 255           # rows used (≈ 60 Hz … 4 kHz)

_WIN = np.hanning(N_FFT).astype(np.float32)


def to_sr(audio: np.ndarray, sr: int) -> np.ndarray:
    """Mono float → 8 kHz (roughly low-passed, good enough for the fingerprint)."""
    audio = np.asarray(audio, np.float32)
    if audio.ndim == 2:
        audio = audio.mean(axis=1)
    if sr == SR:
        return audio
    k = max(1, int(round(sr / SR)))
    if k > 1:
        c = np.cumsum(np.concatenate([[0.0], audio.astype(np.float64)]))
        audio = ((c[k:] - c[:-k]) / k).astype(np.float32)          # moving average as a low-pass
    n = int(len(audio) * SR / sr)
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)


def spectrogram(x: np.ndarray) -> np.ndarray:
    """(columns, 257) log magnitude."""
    if len(x) < N_FFT:
        return np.zeros((0, N_FFT // 2 + 1), np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, N_FFT)[::HOP]
    spec = np.abs(np.fft.rfft(frames * _WIN, axis=1)).astype(np.float32)
    return np.log(spec + 1e-6)


def _maxfilter(s: np.ndarray, r: int, axis: int) -> np.ndarray:
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, r)
    p = np.pad(s, pad, constant_values=-np.inf)
    return np.lib.stride_tricks.sliding_window_view(p, 2 * r + 1, axis=axis).max(axis=-1)


def peaks(s: np.ndarray) -> np.ndarray:
    """Peaks as an array (n, 2): column, row – sorted by column."""
    if len(s) == 0:
        return np.zeros((0, 2), np.int32)
    s = s[:, : F_MAX + 1].copy()
    s[:, :F_MIN] = -np.inf
    # subtract the floor per row (compensates room sound/EQ), then local maxima
    base = np.median(s[:, F_MIN:], axis=0)
    rel = s.copy()
    rel[:, F_MIN:] -= base
    m = _maxfilter(_maxfilter(rel, F_NEI, 1), T_NEI, 0)
    cand = (rel == m) & (rel > 1.0)
    t, f = np.nonzero(cand)
    if len(t) == 0:
        return np.zeros((0, 2), np.int32)
    val = rel[t, f]
    # limit density: the most prominent per second
    block = (t / FPS).astype(np.int32)
    order = np.lexsort((-val, block))
    t, f, block = t[order], f[order], block[order]
    first = np.searchsorted(block, block, side="left")
    rank = np.arange(len(block)) - first
    keep = rank < PEAKS_PER_S
    p = np.stack([t[keep], f[keep]], axis=1).astype(np.int32)
    return p[np.argsort(p[:, 0], kind="stable")]


def hashes(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Peaks → (codes uint32, anchor columns int32)."""
    n = len(p)
    if n < 2:
        return np.zeros(0, np.uint32), np.zeros(0, np.int32)
    t, f = p[:, 0], p[:, 1]
    hs, ts = [], []
    # vectorized over the distance k to the partner (1 … K), then per anchor the FAN nearest valid ones
    K = 3 * FAN
    taken = np.zeros(n, np.int32)
    for k in range(1, K + 1):
        if k >= n:
            break
        a, b = np.arange(n - k), np.arange(k, n)
        dt = t[b] - t[a]
        df = f[b] - f[a]
        ok = (dt >= 1) & (dt <= DT_MAX) & (np.abs(df) <= DF_MAX) & (taken[a] < FAN)
        a, dt, df = a[ok], dt[ok], df[ok]
        taken[a] += 1
        hs.append((f[a].astype(np.uint32) << 13) | ((df + 64).astype(np.uint32) << 6) | dt.astype(np.uint32))
        ts.append(t[a])
    if not hs:
        return np.zeros(0, np.uint32), np.zeros(0, np.int32)
    return np.concatenate(hs), np.concatenate(ts).astype(np.int32)


def fingerprint(audio: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """Audio (mono/stereo, any rate) → (codes, columns from the start of the snippet)."""
    return hashes(peaks(spectrogram(to_sr(audio, sr))))


def match(q_hash: np.ndarray, q_t: np.ndarray, db_hash: np.ndarray, db_song: np.ndarray, db_t: np.ndarray):
    """Count hits. db_*: entries whose code occurs in q_hash.
    Returns: list of (points, song, offset in columns), descending, the best offset per song."""
    if len(db_hash) == 0 or len(q_hash) == 0:
        return []
    order = np.argsort(q_hash, kind="stable")
    qh, qt = q_hash[order], q_t[order]
    lo = np.searchsorted(qh, db_hash, side="left")
    hi = np.searchsorted(qh, db_hash, side="right")
    cnt = hi - lo
    if cnt.sum() == 0:
        return []
    # pair every DB element with every matching snippet element
    rep = np.repeat(np.arange(len(db_hash)), cnt)
    idx = np.concatenate([np.arange(a, b) for a, b in zip(lo[cnt > 0], hi[cnt > 0])])
    off = db_t[rep] - qt[idx]
    song = db_song[rep]
    key = song.astype(np.int64) * 1_000_000 + (off.astype(np.int64) + 500_000)
    uk, uc = np.unique(key, return_counts=True)
    # count neighbouring offsets (± 1 column) too
    pos = {int(k): int(c) for k, c in zip(uk, uc)}
    best: dict[int, tuple[int, int]] = {}
    for k, c in pos.items():
        score = c + pos.get(k - 1, 0) + pos.get(k + 1, 0)
        s = k // 1_000_000
        if s not in best or score > best[s][0]:
            best[s] = (score, k % 1_000_000 - 500_000)
    return sorted(((sc, s, o) for s, (sc, o) in best.items()), reverse=True)
