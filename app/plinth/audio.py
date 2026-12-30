"""Audio sources: each returns the last n samples as stereo float32, shape (n, 2), values −1 … 1.
Mono devices are copied to both channels.

- MicSource:  real microphone via sounddevice/PortAudio (Mac: CoreAudio, Pi: ALSA)
- TestSource: synthetic music signal (kick, bass, chord, hi-hat) for testing without a microphone
"""
from __future__ import annotations

import re
import threading
import time

import numpy as np


# pauses between the attempts to open the microphone, at the start and during operation (the last one repeats)
OPEN_WAITS = (1.0, 2.0, 3.0, 4.0, 5.0, 10.0, 30.0)
DETECT_AFTER = 3           # this many failed attempts → ask the system which microphone is connected (helper mic-detect)
STALL_SECONDS = 3.0        # this long without data from the microphone → reopen the stream
SILENT_SECONDS = 10.0      # exact zeros for this long (no real microphone does that) → same question, once
HIGHPASS_HZ = 20.0         # below that there is only rumble; I2S microphones deliver a lot of it plus an offset
ASOUND_CONF = "/etc/asound.conf"


def base_gain_db(path: str = ASOUND_CONF) -> float:
    """Gain that belongs to the microphone itself. I2S microphones have no volume control of their own and are far
    quieter than a sound card; the helper (mic-detect) notes the value in the ALSA configuration it writes."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r"^# plinth: gain (\d{1,2}) dB", f.read(), re.M)
        return float(m.group(1)) if m else 0.0
    except OSError:
        return 0.0


class HighPass:
    """Two first-order high-passes in a row, block by block without a loop over the samples."""

    def __init__(self, samplerate: int, hz: float = HIGHPASS_HZ, stages: int = 2):
        self._a = float(np.exp(-2 * np.pi * hz / samplerate))
        self._low: list[np.ndarray | None] = [None] * stages     # last value of each low-pass, per channel
        self._pow = np.zeros((0, 1))

    def __call__(self, x: np.ndarray) -> np.ndarray:
        n = len(x)
        if n == 0:
            return x
        if len(self._pow) != n:
            self._pow = self._a ** np.arange(1, n + 1, dtype=np.float64)[:, None]
        x = x.astype(np.float64)
        for i, last in enumerate(self._low):
            if last is None:
                last = x.mean(axis=0)            # start at the offset: no thump at the beginning
            low = self._pow * (last + (1 - self._a) * np.cumsum(x / self._pow, axis=0))
            self._low[i] = low[-1]
            x = x - low
        return x


class MicSource:
    """Microphone. The app also runs without one (silence) and keeps looking for it in the background.

    detect: asks the system which microphone is connected and sets it up; True = something changed.
    """

    def __init__(self, device=None, samplerate: int = 48000, buffer_seconds: float = 12.0,
                 sleep=time.sleep, watchdog: bool = True, detect=None):
        self.samplerate = samplerate
        self.device = device
        self.trim_db = 0.0                 # setting "Microphone gain", on top of base_gain_db()
        self.found = False
        self.name = "Microphone"
        self._buf = np.zeros((int(samplerate * buffer_seconds), 2), dtype=np.float32)
        self._pos = 0
        self._lock = threading.Lock()
        self._sleep = sleep
        self._detect = detect
        self._last = time.monotonic()
        self._heard = False                # anything but exact zeros since the last look
        self._closed = False
        self._stream = None
        self.reopens = 0
        # Right after an app restart the USB sound card sometimes does not answer in time (ALSA −110 "Connection
        # timed out"), or there is no microphone at all. Neither may keep the display dark: one attempt here,
        # everything else in the background.
        try:
            self._start()
        except Exception as e:             # noqa: BLE001 – PortAudioError, ValueError, no PortAudio library …
            print(f"Microphone not ready: {e} – looking for it in the background")
        # The card can also hang during operation (the stream kept running, but without data –
        # the display showed the old buffer for hours). The same thread then reopens the stream.
        if watchdog:
            threading.Thread(target=self._watch, name="MicWatch", daemon=True).start()

    def _start(self):
        import sounddevice as sd
        info = sd.query_devices(self.device, "input")
        channels = min(2, int(info["max_input_channels"]))
        self._base_db = base_gain_db()
        self._highpass = HighPass(self.samplerate)
        stream = sd.InputStream(device=self.device, channels=channels, samplerate=self.samplerate,
                                dtype="float32", blocksize=1024, callback=self._callback)
        stream.start()
        self._last = time.monotonic()
        self._stream, self.name, self.found = stream, info["name"], True

    def _search(self):
        """Until a stream runs again: wait, rescan the devices, try."""
        attempt = 0
        while not self._closed:
            self._sleep(OPEN_WAITS[min(attempt, len(OPEN_WAITS) - 1)])
            attempt += 1
            if attempt == DETECT_AFTER:
                self._ask_system()
            self._rescan()
            try:
                self._start()
                self.reopens += 1
                print(f"Microphone open after {attempt} attempt(s): {self.name}, gain {self._base_db:.0f} dB")
                return
            except Exception as e:         # noqa: BLE001
                if attempt < len(OPEN_WAITS):
                    print(f"Microphone not ready (attempt {attempt}): {e}")
                elif attempt == len(OPEN_WAITS):
                    print("No microphone found – trying again every 30 s")

    def _ask_system(self) -> bool:
        if self._detect is None:
            return False
        try:
            return bool(self._detect())
        except Exception as e:             # noqa: BLE001 – only an attempt
            print(f"Microphone detection failed: {e}")
            return False

    @staticmethod
    def _rescan():
        import sounddevice as sd
        try:
            sd._terminate()
            sd._initialize()
        except Exception:                  # noqa: BLE001 – rescanning is only an attempt
            pass

    def stalled(self) -> bool:
        return time.monotonic() - self._last > STALL_SECONDS

    def _stop(self):
        with self._lock:
            self._buf[:] = 0               # stop showing the old sound
        old, self._stream, self.found = self._stream, None, False
        try:
            old.abort()
            old.close()
        except Exception as e:             # noqa: BLE001
            print(f"Old stream could not be closed: {e}")

    def _watch(self):
        asked, sound_at = False, time.monotonic()      # exact zeros: ask only once until there is sound again
        while not self._closed:
            if self._stream is None:
                self._search()
                sound_at = time.monotonic()
                continue
            self._sleep(1.0)
            if self._closed:
                return
            if self.stalled():
                print(f"Microphone has delivered no data for {time.monotonic() - self._last:.0f} s – reopening")
                self._stop()
            elif self._heard:
                self._heard, asked, sound_at = False, False, time.monotonic()
            elif not asked and time.monotonic() - sound_at > SILENT_SECONDS:
                asked = True
                print("Microphone delivers only zeros – checking what is connected")
                if self._ask_system():
                    self._stop()

    def _callback(self, indata, frames, _time, _status):
        self._last = time.monotonic()
        if indata.any():
            self._heard = True
        clean = self._highpass(indata) * 10 ** ((self._base_db + self.trim_db) / 20)
        clean = np.clip(clean, -1.0, 1.0).astype(np.float32)
        mono = clean if clean.shape[1] == 2 else np.repeat(clean[:, :1], 2, axis=1)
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
        (which reaches back 12 s, for recognition snippets). Without a working microphone silence comes back."""
        n = min(n, len(self._buf))
        if not self.found or self.stalled():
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
