"""Sends the sound to WLED lights in the same network, so that they move to the music.

Uses WLED's own format ("UDP Sound Sync" of the AudioReactive usermod, version 2): one small multicast packet about
40 times a second. Any number of lights can listen, none of them has to be known here. In WLED: Config → Usermods →
AudioReactive → Sync → Mode "Receive".

Only 16 bar heights, the volume, the beat and the strongest frequency are sent – nothing that could be turned back
into sound. Runs in its own thread with its own small analysis: the display is often drawn only a few times a second
(clock, record shelf), lights would jerk at that rate.
"""
from __future__ import annotations

import collections
import math
import socket
import struct
import threading
import time

import numpy as np

from .analysis import AutoGain

GROUP, PORT = "239.0.0.1", 11988
RATE = 40                          # packets per second (WLED reads at most ~50)
QUIET_RATE = 5                     # while there is silence: only keeps the lights at zero
RETRY = 5.0                        # s until the next attempt when the network is away
N_FFT = 2048
# frequency ranges of WLED's 16 channels in Hz (audio_reactive.cpp)
EDGES = (43, 86, 129, 216, 301, 430, 560, 818, 1120, 1421, 1895, 2412, 3015, 3704, 4479, 7106, 9259)
FLOOR = 0.1                        # everything 40 dB below the loudest channel stays dark
BEAT_DB = 6.0
# header, volume now, volume smoothed, beat, 16 channels, magnitude and frequency of the strongest tone
PACKET = struct.Struct("<6s2xffBx16B2xff")


def _db(power: float) -> float:
    return 10 * math.log10(power + 1e-12)


class WledSound:
    """Turns audio samples into the values WLED effects expect."""

    def __init__(self, samplerate: int = 48000, silence_db: float = -60.0):
        self.silence_db = silence_db
        self.silent = True
        window = np.hanning(N_FFT)
        self._window = (window * 2.0 / window.sum()).astype(np.float32)      # full-scale sine → 0 dB
        self._freqs = np.fft.rfftfreq(N_FFT, 1.0 / samplerate)
        idx = np.searchsorted(self._freqs, EDGES)
        self._lo, self._hi = idx[:-1], np.maximum(idx[1:], idx[:-1] + 1)
        centers = np.sqrt(np.array(EDGES[:-1], float) * np.array(EDGES[1:], float))
        self._tilt = 3.0 * np.log2(centers / 1000.0)               # music falls off towards the top
        self._width = (self._hi - self._lo).astype(float)
        self._first, self._last = int(self._lo[0]), int(self._hi[-1])
        self._cuts = self._lo - self._first
        self._recent = int(samplerate / RATE * 1.5)
        self._gain = AutoGain(-40.0, -55.0)
        self._volume_gain = AutoGain(-35.0, -55.0)
        self._channels = np.zeros(16)
        self._smooth = 0.0
        self._bass: collections.deque[float] = collections.deque([-120.0] * 3, maxlen=3)
        self._since_beat = 1.0

    def packet(self, samples: np.ndarray, dt: float) -> bytes:
        # Few numpy calls and plain Python for single numbers: every millisecond here is missing for the display.
        x = samples[-N_FFT:, 0] + samples[-N_FFT:, 1]
        x *= 0.5
        level_db = _db(float(x.dot(x)) / len(x))
        self.silent = level_db < self.silence_db
        self._since_beat += dt
        if self.silent:
            self._channels[:] = 0.0
            self._smooth = 0.0
            self._bass.extend([-120.0] * 3)
            self._gain.update(-55.0, dt)
            self._volume_gain.update(-55.0, dt)
            return self._pack(0.0, False, 0.0, 1.0)

        spectrum = np.fft.rfft(x * self._window)[self._first:self._last]
        power = spectrum.real ** 2 + spectrum.imag ** 2
        db = 10 * np.log10(np.add.reduceat(power, self._cuts) / self._width + 1e-12) + self._tilt
        loudest = float(db.max())
        ref_db = self._gain.update(loudest, dt)
        # like WLED's own "square root" scale: −12 dB = half as high
        height = (10 ** ((db - ref_db) / 40) - FLOOR) / (1 - FLOOR)
        self._channels *= math.exp(-dt / 0.12)
        np.minimum(np.maximum(height, self._channels), 1.0, out=self._channels)

        # volume: 128 = as loud as the music has been in the last seconds
        now = x[-self._recent:]
        now_db = _db(float(now.dot(now)) / len(now))
        volume = min(255.0, 128.0 * 10 ** ((now_db - self._volume_gain.update(now_db, dt)) / 20))
        self._smooth += (volume - self._smooth) * (1 - math.exp(-dt / 0.15))

        # beat: the bass got clearly louder within the last three packets (75 ms)
        bass = float(max(db[0], db[1]))
        beat = bass > min(self._bass) + BEAT_DB and bass > ref_db - 12.0 and self._since_beat > 0.2
        self._bass.append(bass)
        if beat:
            self._since_beat = 0.0

        power *= self._freqs[self._first:self._last]
        top = self._first + int(power.argmax())
        magnitude = 1000.0 * min(1.0, max(0.0, (10 ** ((loudest - ref_db) / 40) - FLOOR) / (1 - FLOOR)))
        return self._pack(volume, beat, magnitude, float(self._freqs[top]))

    def _pack(self, volume: float, beat: bool, magnitude: float, hz: float) -> bytes:
        channels = (self._channels * 254).astype(int).tolist()
        return PACKET.pack(b"00002\0", volume, self._smooth, int(beat), *channels, magnitude, hz)


class LightSync:
    """Thread that sends while it is switched on; otherwise it sleeps and costs nothing."""

    def __init__(self, source, samplerate: int = 48000, address: tuple[str, int] = (GROUP, PORT)):
        self.muted = False                   # microphone off: the lights go dark, too
        self.silence_db = -60.0
        self.sent = 0
        self._source, self._samplerate, self._address = source, samplerate, address
        self._on = threading.Event()
        threading.Thread(target=self._run, name="LightSync", daemon=True).start()

    @property
    def enabled(self) -> bool:
        return self._on.is_set()

    @enabled.setter
    def enabled(self, on: bool):
        if on != self._on.is_set():
            print(f"WLED lights: {'sending' if on else 'off'}")
            (self._on.set if on else self._on.clear)()

    def _run(self):
        while True:
            self._on.wait()
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)      # stays in the home network
                    self._send(sock)
            except OSError:                  # no network: try again later
                time.sleep(RETRY)

    def _send(self, sock: socket.socket):
        sound = WledSound(self._samplerate, self.silence_db)
        nothing = np.zeros((N_FFT, 2), dtype=np.float32)
        last = due = time.monotonic()
        while self._on.is_set():
            now = time.monotonic()
            sound.silence_db = self.silence_db
            samples = nothing if self.muted else self._source.latest(N_FFT)
            sock.sendto(sound.packet(samples, now - last), self._address)
            self.sent += 1
            last = now
            due = max(due + 1.0 / (QUIET_RATE if sound.silent else RATE), now)          # late: do not catch up
            time.sleep(max(0.0, due - time.monotonic()))
        sock.sendto(sound.packet(nothing, 0.0), self._address)                          # switched off: go dark
