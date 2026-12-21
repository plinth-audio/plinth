"""Audio sources: each returns the last n samples as stereo float32, shape (n, 2), values −1 … 1.
Mono devices are copied to both channels.

- MicSource:  real microphone via sounddevice/PortAudio (Mac: CoreAudio, Pi: ALSA)
- TestSource: synthetic music signal (kick, bass, chord, hi-hat) for testing without a microphone
"""
from __future__ import annotations

import threading
import time

import numpy as np


RETRY_WAITS = (1.0, 2.0, 3.0, 4.0)        # pauses between the attempts to open the sound card


STALL_SECONDS = 3.0        # this long without data from the sound card → reopen the stream
REOPEN_WAITS = (2.0, 5.0, 10.0, 30.0)   # pauses when reopening during operation (the last one repeats)


class MicSource:
    def __init__(self, device=None, samplerate: int = 48000, buffer_seconds: float = 12.0,
                 retry_waits=RETRY_WAITS, sleep=time.sleep, watchdog: bool = True):
        self.samplerate = samplerate
        self.device = device
        self._buf = np.zeros((int(samplerate * buffer_seconds), 2), dtype=np.float32)
        self._pos = 0
        self._lock = threading.Lock()
        self._sleep = sleep
        self._last = time.monotonic()
        self._closed = False
        self.reopens = 0
        # Right after an app restart the USB sound card sometimes does not answer in time
        # (ALSA −110 "Connection timed out"). Instead of crashing – which counts towards safe mode –
        # wait a few seconds and try again; in between PortAudio rescans the devices.
        self._stream, info, attempt = self._open(list(retry_waits))
        self.name = info["name"]
        if attempt > 1:
            print(f"Sound card opened after {attempt} attempts")
        # The card can also hang during operation (the stream kept running, but without data –
        # the display showed the old buffer for hours). A watchdog then reopens the stream.
        if watchdog:
            threading.Thread(target=self._watch, name="MicWatch", daemon=True).start()

    def _open(self, waits, forever: bool = False):
        """Opens the stream; with forever the last pause repeats without end."""
        import sounddevice as sd
        attempt = 0
        while True:
            attempt += 1
            try:
                info = sd.query_devices(self.device, "input")
                channels = min(2, int(info["max_input_channels"]))
                stream = sd.InputStream(device=self.device, channels=channels, samplerate=self.samplerate,
                                        dtype="float32", blocksize=1024, callback=self._callback)
                stream.start()
                self._last = time.monotonic()
                return stream, info, attempt
            except (sd.PortAudioError, ValueError) as e:
                if not waits:
                    raise
                wait = waits[0] if forever and len(waits) == 1 else waits.pop(0)
                print(f"Sound card not ready (attempt {attempt}): {e} – trying again in {wait:.0f} s")
                self._sleep(wait)
                try:
                    sd._terminate()
                    sd._initialize()
                except Exception:      # noqa: BLE001 – rescanning is only an attempt
                    pass

    def stalled(self) -> bool:
        return time.monotonic() - self._last > STALL_SECONDS

    def _watch(self):
        import sounddevice as sd
        while not self._closed:
            time.sleep(1.0)
            if self._closed or not self.stalled():
                continue
            print(f"Sound card has delivered no data for {time.monotonic() - self._last:.0f} s – reopening")
            with self._lock:
                self._buf[:] = 0           # stop showing the old sound
            old, self._stream = self._stream, None
            try:
                old.abort()
                old.close()
            except Exception as e:     # noqa: BLE001
                print(f"Old stream could not be closed: {e}")
            try:
                sd._terminate()
                sd._initialize()
            except Exception:          # noqa: BLE001
                pass
            try:
                self._stream, _info, attempt = self._open(list(REOPEN_WAITS), forever=True)
                self.reopens += 1
                print(f"Sound card open again (after {attempt} attempt(s), time {self.reopens})")
            except Exception as e:     # noqa: BLE001
                print(f"Reopening the sound card failed: {e}")
                self._last = time.monotonic()   # try again in STALL_SECONDS

    def _callback(self, indata, frames, _time, _status):
        self._last = time.monotonic()
        mono = indata if indata.shape[1] == 2 else np.repeat(indata[:, :1], 2, axis=1)
        n = len(mono)
        size = len(self._buf)
        with self._lock:
            end = self._pos + n
            if end <= size:
                self._buf[self._pos:end] = mono
            else:
                first = size - self._pos
                self._buf[self._pos:] = mono[:first]
                self._buf[: n - first] = mono[first:]
            self._pos = end % size

    def latest(self, n: int) -> np.ndarray:
        """The last n samples (n ≤ buffer size). Copies only the slice, not the whole buffer
        (which reaches back 12 s, for recognition snippets). If the sound card hangs, silence comes back."""
        n = min(n, len(self._buf))
        if self.stalled():
            return np.zeros((n, 2), dtype=np.float32)
        with self._lock:
            start = self._pos - n
            if start >= 0:
                return self._buf[start:self._pos].copy()
            return np.concatenate((self._buf[start:], self._buf[:self._pos]))

    def close(self):
        self._closed = True
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()


class TestSource:
    """Deterministic test signal (120 BPM), depending only on the time."""

    name = "Test signal"

    def __init__(self, samplerate: int = 48000, level_db: float = -24.0):
        self.samplerate = samplerate
        self.gain = 10 ** (level_db / 20)
        self._t0 = time.monotonic()
        self._rng = np.random.default_rng(1)

    def latest(self, n: int) -> np.ndarray:
        sr = self.samplerate
        t_end = time.monotonic() - self._t0
        t = t_end - np.arange(n)[::-1] / sr
        beat = 0.5                                  # 120 BPM
        tb = np.mod(t, beat)                        # time since the last beat
        bar = np.floor(t / (beat * 8)) % 2          # chord change every 2 bars

        kick = np.sin(2 * np.pi * (45 + 80 * np.exp(-tb * 30)) * tb) * np.exp(-tb * 9)
        root = np.where(bar == 0, 55.0, 49.0)       # A1 / G1
        bass = 0.5 * np.sign(np.sin(2 * np.pi * root * t)) * (0.6 + 0.4 * np.exp(-tb * 4))
        chord = np.zeros(n)
        for ratio in (2, 2.52, 3, 4, 5.04, 6):      # minor chord with overtones
            chord += np.sin(2 * np.pi * root * ratio * t) / ratio
        th = np.mod(t - beat / 2, beat)             # hi-hat on the offbeats
        hat = self._rng.standard_normal(n) * np.exp(-th * 60) * 0.5
        hat = np.diff(hat, prepend=0.0)             # rough high-pass

        center = 0.9 * kick + 0.35 * bass
        left = center + 0.35 * chord + 0.15 * hat       # chord more to the left,
        right = center + 0.15 * chord + 0.55 * hat      # hi-hat more to the right
        return (np.column_stack((left, right)) * self.gain).astype(np.float32)

    def close(self):
        pass


def list_devices() -> str:
    import sounddevice as sd

    return str(sd.query_devices())
