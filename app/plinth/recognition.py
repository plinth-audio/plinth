"""Music recognition: who is playing right now? Exchangeable through recognition services (Recognizer).

The stand works fully without recognition. If it is switched on (only deliberately, in the
web interface), the chosen service occasionally sends a short audio snippet for recognition.

Bausteine
- `Track`        recognized title (title, artist, album, cover …). Views get it as `frame.track`.
- `Recognizer`   base class for recognition services. Only `DemoRecognizer` (without internet) is built in.
                 Real services (e.g. ShazamIO) come as plugins: a class that inherits from Recognizer,
                 in a .py file of the plugin. Guide: docs/extend/recognizers.md
- `RecognitionService`  background thread: decides when to listen, calls the service, loads the cover,
                 computes colours from the cover. Configuration in ~/.config/plinth/recognition.json
                 (separate file with permissions 600, because services may need credentials).

When does it recognize? Only with music (not in silence), microphone on, recognition on:
- as soon as there are SNIPPET seconds of music after silence (new song / record put on),
- after a short pause between two songs,
- when the sound changes clearly and persistently (song change without a pause, songchange.py),
- otherwise at most every `interval` seconds (catches what the sound check misses),
- never more often than the service allows (`min_interval`), with a growing pause after errors.

Fast for a new song: the first attempt already runs with a short snippet (`first_snippet_seconds`);
if that fails, one with the full snippet follows. `min_interval` counts as an average (a budget of
BURST requests): the regular check needs a full budget, a new song may use it up –
so a routine request that just ran does not block the song change.
Longer silence or the microphone off clears the title.

Title sources (tracksource.py): a player in the network (e.g. Sonos) can report the title itself. While it does,
everything above rests.
"""
from __future__ import annotations

import io
import json
from collections import deque
import os
import struct
import tempfile
import threading
import time
import traceback
import urllib.request
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .palettes import Palette
from .songchange import ChangeDetector
from .library import MIN_RATIO, MIN_SCORE
from .speech import MusicHold, SpeechDetector
from .settings import Setting
from .tracksource import NowPlaying, SourceError, SourceWorker, TrackSource  # noqa: F401 – also for plugins

DEFAULT_PATH = os.path.expanduser("~/.config/plinth/recognition.json")
GAP_SECONDS = 1.5          # this long silent = pause between two songs
CLEAR_AFTER = 12.0         # this long silent = music off, title gone
MISSES_TO_CLEAR = 2        # so oft hintereinander nichts erkannt = Titel weg
MAX_COVER = 3 * 1024 * 1024
BURST = 3                  # this many requests may come in quick succession (the average stays min_interval)
MIN_SPACING = 3.0          # s, nie zwei Anfragen dichter
# Against rate limiting (Shazam blocked after 4 requests in 35 s, 3 of them without a match):
MISS_WAITS = (10.0, 20.0, 40.0)   # s minimum spacing after 1, 2, ≥ 3 misses in a row
WINDOW, WINDOW_MAX = 300.0, 6     # at most 6 requests in 5 min, whatever the reason (except "manual")
# own library (library.py): learns along with recognized songs, is asked before the service
LEARN_SECONDS = 10.0       # chunk size when learning
LIB_SPACING = 2.0          # s between two library lookups
LIB_SEARCH_EVERY = 8.0     # s: while music plays without a recognized title, search the library this often (costs nothing)
LIB_SURE_COVERAGE = 0.9   # only when this much of the song is learned is the position from the library considered certain
LIB_POS_TOLERANCE = 6.0    # s: if the position for the same song differs more, it is probably a repeat within the song
# close misses add up: the same song at the same place in searches of different sound
NEAR_SCORE = 8             # points that count as a close miss
NEAR_APART = 7.0           # s between two of them (otherwise it is mostly the same sound twice)
NEAR_WITHIN = 45.0         # s: older ones no longer count
NEAR_OFFSET = 0.3          # s: the computed start of the song may differ by this much
LEARN_FROM_LOCAL = 25      # only keep learning from own matches with this many points (otherwise errors grow)
DEBUG_CHANGE = bool(os.environ.get("PLINTH_DEBUG_SONGCHANGE"))   # print the sound distance every 2 s
CHANGE_TRIES = 2
SPEECH_CLEAR = 45.0        # s of conversation only → then counts as "no music" after all (title goes after CLEAR_AFTER),
                           # unless music was playing shortly before (speech.MusicHold)
TALK_EVERY = 120.0         # s: conversation only, no sign of music: fingerprint services still listen this often
# Conversation in the snippet: the chance of a match depends strongly on how much of it the voices cover (mixed
# recordings, voices 14–23 dB louder: the calmest quarter of the moments matches 2–3 times as often as the average)
TALK_BUSY = 0.35           # calm enough at this share of voices …
TALK_CALM = 20             # … or when it is among the calmest … % of the last minute
TALK_PATIENCE = 40.0       # wait at most this many s for it
LIB_TALK_EVERY = 3.0       # s: during conversation search the library more often, to catch the calm moments
TALK_TITLE = 360.0         # s: title without a known end, not confirmed for this long during conversation → gone
END_HIDE = 12.0            # s after the computed end of the song without a new match → hide the title
VERIFY_BEFORE = 20.0       # s before the computed end of the song, check once more (other version/skipping)

INTERVALS = [("15", "15 seconds"), ("30", "30 seconds"), ("60", "1 minute"), ("120", "2 minutes"), ("300", "5 minutes")]


def _mmss(sec: float) -> str:
    sec = max(0, int(round(sec)))
    return f"{sec // 60}:{sec % 60:02d}"


# ---------- data types ----------
@dataclass
class Track:
    title: str
    artist: str = ""
    album: str = ""
    year: str = ""
    cover_url: str = ""            # the service delivers either an address …
    cover_bytes: bytes | None = field(default=None, repr=False)   # … or the image itself (JPEG/PNG)
    key: str = ""                  # unique id at the service (same id = same song)
    link: str = ""                 # page about the song (optional)
    position: float = -1.0         # optional: position in the song (s) at the end of the snippet, -1 = unknown
    duration: float = 0.0          # optional: length of the song (s), 0 = unknown
    position_time: float = 0.0     # from the service: time.monotonic() for `position` (end of the snippet)
    paused: bool = False           # the player is paused (only title sources know this): the position stands still

    def progress(self, now: float) -> tuple[float, float]:
        """(position now in s, length in s or 0). Without a position from the service: time since recognition."""
        if self.position >= 0 and self.position_time:
            pos = self.position + (0.0 if self.paused else now - self.position_time)
        else:
            pos = max(0.0, time.time() - self.since) if self.since else 0.0
        if self.duration > 0:
            pos = min(pos, self.duration)
        return pos, self.duration
    # filled in by the service:
    source: str = ""               # id of the recognition service
    since: float = 0.0             # recognized at (time.time())
    cover: Any = field(default=None, repr=False)        # pygame.Surface (square) or None
    colors: Palette | None = field(default=None, repr=False)   # palette from the cover
    light_colors: tuple = field(default=(), repr=False)        # 2–3 colours from the cover for lamps (devices.py)

    def same_song(self, other: Track | None) -> bool:
        if other is None:
            return False
        if self.key and other.key:
            return self.key == other.key
        return (self.title.casefold(), self.artist.casefold()) == (other.title.casefold(), other.artist.casefold())

    @property
    def cover_id(self) -> str:
        return f"{abs(hash((self.key, self.title, self.artist, self.since))):x}" if self.cover_bytes else ""

    def to_json(self) -> dict:
        return {"title": self.title, "artist": self.artist, "album": self.album, "year": self.year,
                "link": self.link, "source": self.source, "since": self.since, "cover_id": self.cover_id,
                "colors": self.colors.to_json() if self.colors else None, "collection": self._collection()}

    def _collection(self) -> dict | None:
        from .discogs import COLLECTION                 # record from your own Discogs collection?
        r = COLLECTION.match_track(self)
        return {"title": r.title, "artist": r.artist, "year": r.year, "format": r.format} if r else None


class RecognizerError(Exception):
    """Message users can understand (e.g. "Service not reachable").

    retry_after: seconds the stand should wait at least (e.g. when the service rate-limits). Without it
    it waits 30 s, 1 min, 2 min … up to 10 min after errors. Can also be set as an attribute (older stands ignore it)."""

    def __init__(self, message: str = "", retry_after: float = 0.0):
        super().__init__(message)
        self.retry_after = retry_after


class Recognizer:
    """Base for recognition services. A subclass with id, name and recognize() is enough.

    Runs in its own thread: recognize() may block (network), but should be done after at most
    ~30 s. __init__ must be fast and must not send anything to the network.
    """
    id: str = ""
    name: str = ""
    description: str = ""          # one sentence for the web interface
    privacy: str = ""              # what goes where? Shown before switching on
    sends_audio: bool = True       # sends audio out of the house → clear note in the web interface
    fingerprint_only: bool = False # only sends a fingerprint (no audible sound) → may also ask while
                                   # people are talking at the stand; otherwise recognition waits until the conversation is over
    min_interval: float = 20.0     # on average at most one request every this many seconds (briefly up to 3 closer together)
    min_spacing: float = 3.0       # s, never two requests closer together (not even on a song change)
    wait_hint: float = 0.0         # s, recognize() may set it when the service names a waiting time (e.g. Shazam "retryms")
    snippet_seconds: float = 10.0  # length of the snippet
    first_snippet_seconds: float = 0.0  # shorter snippet for the first attempt on a new song (0 = as above)
    samplerate: int = 16000        # sample rate of the snippet (mono)
    settings_schema: list[Setting] = []

    def __init__(self, settings: dict[str, Any]):
        self.settings = settings

    def setting(self, key: str) -> Any:
        if key in self.settings:
            return self.settings[key]
        return next(s.default for s in self.settings_schema if s.key == key)

    def recognize(self, audio: np.ndarray) -> Track | None:
        """audio: mono float32 (−1 … 1) at self.samplerate. Returns: Track or None (nothing recognized).
        On problems (network, access) raise RecognizerError with an understandable message."""
        raise NotImplementedError

    def close(self) -> None:
        """The service is no longer needed (deselected, settings changed)."""


def to_wav(audio: np.ndarray, samplerate: int) -> bytes:
    """Mono float32 → WAV (16 bit PCM). For services that want a file."""
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, samplerate, samplerate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


def resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Simple sample rate conversion (good enough for recognition)."""
    if src == dst:
        return audio.astype(np.float32)
    if dst < src:                                   # rough low-pass against aliasing
        k = max(1, int(round(src / dst)))
        audio = np.convolve(audio, np.ones(k) / k, mode="same")
    n = int(len(audio) * dst / src)
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)


def recognizers_in(module) -> list[type[Recognizer]]:
    import inspect
    return [obj for _, obj in inspect.getmembers(module, inspect.isclass)
            if issubclass(obj, Recognizer) and obj is not Recognizer and obj.__module__ == module.__name__ and obj.id]


# ---------- colours from the cover ----------
def palette_from_cover(surface) -> Palette:
    """Strongest colour of the cover as the bar colour, a second (or darker) one for the bottom."""
    import pygame
    small = pygame.transform.smoothscale(surface, (24, 24))
    px = pygame.surfarray.array3d(small).reshape(-1, 3).astype(np.float32)
    mx, mn = px.max(axis=1), px.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
    score = sat * (mx / 255)
    # hue roughly into 12 bins
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    hue = (np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) + 360) % 360
    bins = (hue // 30).astype(int)
    weight = np.bincount(bins, weights=score ** 2, minlength=12)

    def lift(c, value):              # bring up to a minimum brightness, keep the hue
        c = np.asarray(c, dtype=np.float32)
        m = max(float(c.max()), 1.0)
        return tuple(int(v) for v in np.clip(c * (value / m), 0, 255))

    if weight.max() < 0.5:           # almost grey: stay neutral
        top = (240, 240, 242)
        bottom = (110, 110, 115)
    else:
        order = np.argsort(weight)[::-1]
        first = order[0]
        sel = bins == first
        top = lift(np.average(px[sel], axis=0, weights=score[sel] + 1e-3), 245)
        second = next((o for o in order[1:] if weight[o] > weight[first] * 0.25 and abs(int(o) - int(first)) % 12 not in (0, 1, 11)), None)
        if second is not None:
            sel2 = bins == second
            bottom = lift(np.average(px[sel2], axis=0, weights=score[sel2] + 1e-3), 150)
        else:
            bottom = tuple(int(c * 0.4) for c in top)
    peak = tuple(int(c + (255 - c) * 0.6) for c in top)
    return Palette("cover", "From the cover", (0, 0, 0), top, bottom, peak)


def light_colors_from_cover(surface) -> tuple[tuple[int, int, int], ...]:
    """2–3 colours of the cover for lamps, the strongest one first. A lamp cannot show dark or greyish colours:
    only the hue comes from the cover, the colours themselves are always strong and bright."""
    import colorsys

    import pygame
    px = pygame.surfarray.array3d(pygame.transform.smoothscale(surface, (48, 48))).reshape(-1, 3).astype(np.float32) / 255
    chroma = px.max(axis=1) - px.min(axis=1)
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    hue = np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) % 360
    weight = np.where(chroma > 0.12, chroma ** 2, 0)
    total = float(weight.sum())
    if total < 0.004 * len(px):                    # black and white: warm light like a bulb
        return (255, 170, 84), (255, 206, 150)
    out: list[tuple[int, int, int]] = []
    first = 0.0
    while len(out) < 3:
        bins = np.bincount((hue // 10).astype(int) % 36, weights=weight, minlength=36)
        around = bins + np.roll(bins, 1) + np.roll(bins, -1)       # 30° wide
        best = float(around.max())
        if best < (0.03 * total if not out else 0.10 * first):
            break
        first = first or best
        away = (hue - (float(around.argmax()) * 10 + 5) + 180) % 360 - 180
        near = weight * (np.abs(away) <= 20)
        center = float(around.argmax()) * 10 + 5 + float((away * near).sum() / near.sum())
        saturation = float((chroma / np.maximum(px.max(axis=1), 1e-3) * near).sum() / near.sum())
        c = colorsys.hsv_to_rgb(center % 360 / 360, min(1.0, max(0.72, saturation * 1.15)), 1.0)
        out.append(tuple(round(v * 255) for v in c))
        weight = weight * (np.abs((hue - center + 180) % 360 - 180) > 35)      # the next one must look different
    if len(out) == 1:                              # one hue: a neighbour of it, so that something still moves
        h, s, _ = colorsys.rgb_to_hsv(*(v / 255 for v in out[0]))
        out.append(tuple(round(v * 255) for v in colorsys.hsv_to_rgb((h + 0.06) % 1, s, 1.0)))
    return tuple(out)


# ---------- demo (without internet) ----------
_DEMO = [
    ("Night Drive", "The Examples", "City Lights", "2021", ((20, 30, 90), (240, 90, 120))),
    ("Copper", "Ana Testa", "Workshop", "2019", ((120, 50, 10), (255, 190, 90))),
    ("Deep Sea", "Sonar Club", "Blue", "2023", ((5, 40, 60), (80, 220, 230))),
    ("Meadow in May", "The Rehearsal Orchestra", "Spring", "2018", ((30, 80, 20), (220, 240, 120))),
]


def _demo_cover(c1, c2, seed: int) -> bytes:
    import pygame
    size = 600
    from .surfaces import solid
    surf = solid((size, size))
    y = np.linspace(0, 1, size)[None, :, None]
    x = np.linspace(0, 1, size)[:, None, None]
    t = np.clip(0.65 * y + 0.35 * x, 0, 1)
    arr = (np.array(c1) * (1 - t) + np.array(c2) * t).astype(np.uint8)
    pygame.surfarray.blit_array(surf, arr)
    rng = np.random.default_rng(seed)
    for _ in range(5):
        r = int(rng.integers(40, 160))
        pos = (int(rng.integers(0, size)), int(rng.integers(0, size)))
        col = tuple(int(v) for v in np.clip(np.array(c2) * 0.5 + 120, 0, 255))
        pygame.draw.circle(surf, col, pos, r, 6)
    buf = io.BytesIO()
    pygame.image.save(surf, buf, "cover.png")
    return buf.getvalue()


class DemoRecognizer(Recognizer):
    id = "demo"
    name = "Demo"
    description = "Made-up titles with covers – for trying things out, without any internet."
    privacy = "Nothing leaves the stand."
    sends_audio = False
    min_interval = 3.0
    snippet_seconds = 3.0
    settings_schema = [
        Setting("change", "New title every", "choice", "60",
                options=[("20", "20 seconds"), ("60", "1 minute"), ("180", "3 minutes")],
                help="The demo pretends that a new song starts regularly."),
    ]

    def __init__(self, settings):
        super().__init__(settings)
        self._covers: dict[int, bytes] = {}

    def recognize(self, audio):
        if float(np.sqrt(np.mean(audio.astype(np.float64) ** 2))) < 1e-4:
            return None                 # nothing to hear → nothing recognized
        i = int(time.time() // int(self.setting("change"))) % len(_DEMO)
        title, artist, album, year, colors = _DEMO[i]
        if i not in self._covers:
            self._covers[i] = _demo_cover(*colors, seed=i)
        time.sleep(0.5)                 # pretends to ask a service
        return Track(title, artist, album, year, cover_bytes=self._covers[i], key=f"demo-{i}")


BUILTIN = [DemoRecognizer]


# ---------- service ----------
class RecognitionService(threading.Thread):
    def __init__(self, source, path: str = DEFAULT_PATH, log=print):
        super().__init__(daemon=True, name="recognition")
        self.source, self.path, self.log = source, path, log
        self.classes: dict[str, type[Recognizer]] = {c.id: c for c in BUILTIN}
        self.config = {"service": "off", "interval": "60", "detect_changes": True, "library": True, "services": {},
                       "source": "off", "source_fallback": True, "sources": {}}
        # the app's old track display (up to 0.x: "display", "overlay") – moves into the layouts at startup
        self.legacy_display: dict | None = None
        self._lock = threading.Lock()
        self._track_lock = threading.RLock()     # titles come from this thread and from the title source
        self._wake = threading.Event()
        self.source_classes: dict[str, type[TrackSource]] = {}
        self.worker = SourceWorker(self, log)
        self._resting = False                    # recognition by sound rests (the title source knows the title)
        self._load()
        from .history import HISTORY                      # recently recognized songs, next to this file
        HISTORY.load(os.path.join(os.path.dirname(os.path.abspath(self.path)), "history"))
        from .listening import LOG as LISTENING                # listening log for the listening stats
        LISTENING.load(os.path.join(os.path.dirname(os.path.abspath(self.path)), "history"))

        self.track: Track | None = None      # read by the display and web threads
        self.track_version = 0                # counts up with every title change
        self.state, self.message = "off", ""
        self.last_try = 0.0
        self._recognizer: Recognizer | None = None
        self._rec_key = None
        self._force = False
        self.backoff_until = 0.0
        # set by the display thread through feed()
        self.music_for = 0.0
        self.quiet_for = 999.0
        self.mic_on = True
        self._gap = True                      # pause seen → recognize at the next piece of music
        self._detector = ChangeDetector(int(getattr(source, "samplerate", 48000) or 48000))
        self._change_at = 0.0                 # monotonic: a new song probably started here (0 = no)
        self._song_start = 0.0                # monotonic: start of the new song being recognized
        self._tries = 0                       # attempts for this new song
        self._tokens = float(BURST)
        self._debug_t = 0.0
        self._speech = SpeechDetector(int(getattr(source, "samplerate", 48000) or 48000))
        self.speech = False                   # is mostly talking going on right now? (speech.py)
        self._speech_for = 0.0
        self._hold = MusicHold()              # music probably still playing under the conversation?
        self._confirmed = 0.0                 # monotonic: last match for the shown title
        self._calm_wait = self._calm_seen = 0.0   # monotonic: waiting for a calm moment since / last checked
        self._busy: deque[tuple] = deque(maxlen=240)  # (time, share of voices in the last 10 s) during conversation
        self._near: deque[tuple] = deque(maxlen=12)   # close misses of the library: (time, song, start, points)
        self._after_speech = False            # conversation just over → treat the music after it like a new piece
        self._last_speech = -1e9              # monotonic: last heard speech (or something speech-like)
        self._song_end = 0.0                  # monotonic: the song ends here according to the service (0 = unknown)
        self._ended_at = 0.0                  # monotonic: the shown song is over (according to the computation)
        self._speech_found = False            # already recognized something during the conversation?
        self._verify_at = 0.0                 # monotonic: check shortly before the end
        self._sample: Track | None = None
        from .library import SongLibrary                     # own library, next to this file
        self.library = SongLibrary(os.path.join(os.path.dirname(os.path.abspath(self.path)), "library"))
        self._learning: dict | None = None    # song being learned: track, next, seconds, source
        self._lib_last = 0.0
        self._check_position = False          # position from the library uncertain → ask the service once

    # ---------- configuration ----------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            self.log(f"Recognition: {self.path} not readable ({e})")
            return
        if isinstance(data, dict):
            for k in ("service", "interval", "source"):
                if isinstance(data.get(k), str):
                    self.config[k] = data[k]
            if "display" in data or "overlay" in data:
                self.legacy_display = {"display": str(data.get("display", "brief")),
                                       "overlay": data["overlay"] if isinstance(data.get("overlay"), dict) else {}}
            if isinstance(data.get("detect_changes"), bool):
                self.config["detect_changes"] = data["detect_changes"]
            if isinstance(data.get("library"), bool):
                self.config["library"] = data["library"]
            if isinstance(data.get("source_fallback"), bool):
                self.config["source_fallback"] = data["source_fallback"]
            for k in ("services", "sources"):
                if isinstance(data.get(k), dict):
                    self.config[k] = {i: v for i, v in data[k].items() if isinstance(v, dict)}
        if self.config["interval"] not in dict(INTERVALS):
            self.config["interval"] = "60"

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".recognition-")
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.config, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def set_recognizers(self, extra: list[type[Recognizer]]):
        """Services from plugins (after loading/reloading)."""
        with self._lock:
            self.classes = {c.id: c for c in BUILTIN}
            for c in extra:
                self.classes[c.id] = c
            self._rec_key = None           # create anew (the class may have changed)
        self._wake.set()

    # ---------- title sources (tracksource.py) ----------
    def set_sources(self, classes: list[type[TrackSource]]):
        """Title sources from plugins (after loading/reloading)."""
        with self._lock:
            self.source_classes = {c.id: c for c in classes}
        self.worker.wake()

    def source_key(self):
        """(class, settings) of the chosen source, None = off or not installed. Changes when something changes."""
        cls = self.source_classes.get(self.config["source"])
        return (cls, json.dumps(self.source_values(cls), sort_keys=True)) if cls else None

    def source_values(self, cls) -> dict:
        return self._values(cls, "sources")

    def source_choices(self, sid: str, key: str) -> list[dict]:
        """Suggestions for a setting (e.g. rooms). May block (network) – not in the web or display thread."""
        cls = self.source_classes.get(sid)
        if cls is None or key not in [s.key for s in cls.settings_schema]:
            raise KeyError("Unknown title source")
        src = cls(self.source_values(cls))
        try:
            return [{"value": str(v), "label": str(lab)} for v, lab in src.choices(key)]
        finally:
            src.close()

    @property
    def streaming(self) -> bool:
        """A title source reports a title that is playing right now."""
        return self.worker.playing and self.track is not None

    def prepare(self, track: Track):
        self._prepare(track)

    def take_from_source(self, track: Track):
        with self._track_lock:
            if self.worker.active:
                self._set_track(track)
                self.state, self.message = "found", ""

    def source_released(self):
        """The source no longer knows the title: remove its title, recognition by sound starts anew."""
        with self._track_lock:
            if self.track is not None and self.track.source == getattr(self.worker._source, "id", self.track.source):
                self._set_track(None)
        self._wake.set()

    def drop_legacy_display(self):
        """The old track display moved into the layouts: remove it from recognition.json."""
        with self._lock:
            if self.legacy_display is not None:
                self.legacy_display = None
                self._save()

    def sample_track(self, start: float | None = None) -> Track:
        """Sample title for the editor and preview (also without music); progress runs from 1:14 since start."""
        if self._sample is None:
            title, artist, album, year, colors = _DEMO[1]
            t = Track("A rather long sample title, so you can see how it is displayed",
                      artist, album, year, cover_bytes=_demo_cover(*colors, seed=1), key="preview")
            t.source, t.since = "preview", time.time()
            t.position, t.duration = 74.0, 214.0
            self._prepare(t)
            self._sample = t
        if start is None:
            start = time.monotonic()
        if abs(self._sample.position_time - start) > 0.5:
            self._sample.position_time = start
        return self._sample

    @property
    def enabled(self) -> bool:
        return self.config["service"] in self.classes

    def _values(self, cls, group: str = "services") -> dict:
        stored = self.config[group].get(cls.id, {})
        out = {}
        for s in cls.settings_schema:
            try:
                out[s.key] = s.validate(stored[s.key]) if s.key in stored else s.default
            except ValueError:
                out[s.key] = s.default
        return out

    def info(self) -> dict:
        with self._lock:
            services = []
            for c in sorted(self.classes.values(), key=lambda c: (c.id != "demo", c.name)):
                values = self._values(c)
                services.append({
                    "id": c.id, "name": c.name or c.id, "description": c.description, "privacy": c.privacy,
                    "sends_audio": c.sends_audio, "builtin": c in BUILTIN, "snippet_seconds": c.snippet_seconds,
                    "min_interval": c.min_interval,
                    "settings_schema": [s.to_json() for s in c.settings_schema],
                    # never return secrets, only whether something is set
                    "settings": {k: ("" if s.secret else values[k]) for s in c.settings_schema for k in [s.key]},
                    "secrets_set": [s.key for s in c.settings_schema if s.secret and values[s.key]],
                })
            missing = self.config["service"] not in ("off", *self.classes)
            sources = []
            for c in sorted(self.source_classes.values(), key=lambda c: c.name):
                values = self._values(c, "sources")
                sources.append({
                    "id": c.id, "name": c.name or c.id, "description": c.description,
                    "settings_schema": [s.to_json() for s in c.settings_schema],
                    "settings": {s.key: ("" if s.secret else values[s.key]) for s in c.settings_schema},
                    "secrets_set": [s.key for s in c.settings_schema if s.secret and values[s.key]],
                })
            return {"source": self.config["source"], "sources": sources,
                    "source_missing": self.config["source"] not in ("off", *self.source_classes),
                    "source_fallback": self.config["source_fallback"],
                    "service": self.config["service"], "service_missing": missing,
                    "interval": self.config["interval"],
                    "detect_changes": self.config["detect_changes"],
                    "library": self.config.get("library", True),
                    "intervals": [{"value": v, "label": lab} for v, lab in INTERVALS],
                    "services": services, **self.status()}

    def status(self) -> dict:
        t = self.track
        return {"state": self.state, "message": self.message, "last_try": self.last_try,
                "track": t.to_json() if t else None, "track_version": self.track_version,
                "source_status": self.worker.status()}

    def update(self, changes: dict):
        """From the web interface: {"service"?, "interval"?, "detect_changes"?, "settings"?: {...} (for service)}"""
        with self._lock:
            new = json.loads(json.dumps(self.config))
            if "service" in changes:
                if changes["service"] != "off" and changes["service"] not in self.classes:
                    raise ValueError("Unknown recognition service")
                new["service"] = changes["service"]
            if "interval" in changes:
                if str(changes["interval"]) not in dict(INTERVALS):
                    raise ValueError("Unknown interval")
                new["interval"] = str(changes["interval"])
            if "library" in changes:
                if not isinstance(changes["library"], bool):
                    raise ValueError("\"Library\" must be on or off")
                new["library"] = changes["library"]
            if "detect_changes" in changes:
                if not isinstance(changes["detect_changes"], bool):
                    raise ValueError("\"Song change without a pause\" must be on or off")
                new["detect_changes"] = changes["detect_changes"]
            if "source" in changes:
                if changes["source"] != "off" and changes["source"] not in self.source_classes:
                    raise ValueError("Unknown title source")
                new["source"] = changes["source"]
            if "source_fallback" in changes:
                if not isinstance(changes["source_fallback"], bool):
                    raise ValueError("\"Recognize by sound\" must be on or off")
                new["source_fallback"] = changes["source_fallback"]
            for field_, group, classes, sid in (
                    ("settings", "services", self.classes, changes.get("for") or new["service"]),
                    ("source_settings", "sources", self.source_classes, new["source"])):
                if field_ not in changes:
                    continue
                cls = classes.get(sid)
                if cls is None or not isinstance(changes[field_], dict):
                    raise ValueError("Settings for an unknown service")
                schema = {s.key: s for s in cls.settings_schema}
                vals = new[group].setdefault(sid, {})
                for k, v in changes[field_].items():
                    if k not in schema:
                        raise KeyError(f"unknown setting \"{k}\"")
                    vals[k] = schema[k].validate(v)
            unknown = set(changes) - {"service", "interval", "detect_changes", "library", "settings", "for",
                                      "source", "source_fallback", "source_settings"}
            if unknown:
                raise KeyError(f"unknown field \"{sorted(unknown)[0]}\"")
            self.config = new
            self._save()
            self._rec_key = None
            if set(changes) - {"source", "source_fallback", "source_settings"}:
                self._gap = True               # try again right away
                self.backoff_until = 0.0
        self._wake.set()
        self.worker.wake()

    @property
    def music_likely(self) -> bool:
        """Music is probably playing, even if only conversation can be made out right now (for the idle state)."""
        return self._hold.active

    def request_now(self):
        self._force = True
        self._wake.set()

    # ---------- from the display thread, every frame ----------
    def feed(self, silent: bool, mic_on: bool, dt: float, band_db=None, level_db: float = -120.0, power=None):
        """band_db/level_db (raw from the analyzer) for detecting song changes without a pause."""
        self.mic_on = mic_on
        active = self.config["service"] != "off" and mic_on
        if active and power is not None:
            speech = self._speech.update(power, dt)
            if speech or self._speech.looks_like:
                self._last_speech = time.monotonic()
            if speech != self.speech:
                self.speech = speech
                self._speech_for = 0.0
                self.log(f"Recognition: conversation detected ({self._speech.describe()})" if speech
                         else "Recognition: conversation over")
                if speech:
                    self._speech_found = False
                else:
                    self._after_speech = True
                self._wake.set()
        elif self.speech:
            self.speech = False
            self._speech.reset()
        if active:
            self._hold.update(silent, self.speech or self._speech.looks_like, dt)
        else:
            self._hold.reset()
        if self.speech:
            # Conversation counts as sound (no pause, the title stays), the sound-based detection rests. Very long
            # conversation only means: no more music → then counts as silence (the title goes).
            self._speech_for += dt
            if self._speech_for > SPEECH_CLEAR and not self._hold.active:
                self.quiet_for += dt
                self.music_for = 0.0
            else:
                self.quiet_for = 0.0
                self.music_for += dt
            return
        if band_db is not None and self.config["detect_changes"] and self.config["service"] != "off":
            began = self._detector.update(band_db, level_db, silent or not mic_on, dt, power)
            if began is not None:
                score, limit = self._detector.trigger
                self.log(f"Recognition: song change suspected (sound {score:.1f} > {limit:.1f}: {self._detector.trigger_desc}, "
                         f"began ~{began:.0f} s ago)")
                self._change_at = time.monotonic() - began
                self._wake.set()
            if DEBUG_CHANGE and not (silent or not mic_on):
                self._debug_t += dt
                if self._debug_t >= 2.0:
                    self._debug_t = 0.0
                    d = self._detector
                    self.log(f"Sound: {d.score:4.1f} (limit {d.threshold:.1f}) – {d.describe()}"
                             + (" (still learning)" if d.age < d.warmup else ""))
        if silent or not mic_on:
            if self.quiet_for <= GAP_SECONDS < self.quiet_for + dt and self.music_for > 0:
                self.log(f"Recognition: pause detected ({GAP_SECONDS:.1f} s silent)")
            self.quiet_for += dt
            self.music_for = 0.0 if self.quiet_for > GAP_SECONDS else self.music_for
            if self.quiet_for > GAP_SECONDS:
                self._gap = True
        else:
            self.quiet_for = 0.0
            self.music_for += dt

    # ---------- Thread ----------
    def _forget_end(self):
        self._song_end = self._verify_at = 0.0
        self._check_position = False

    def _predict_end(self, track: Track, captured: float):
        """Compute the end of the song from the position in the song + length (monotonic)."""
        if track.position < 0 or track.duration <= 0:
            self._forget_end()
            return
        left = track.duration - track.position
        if left < -10:                      # other version or similar: better predict nothing
            self._forget_end()
            self.log(f"Recognition: position {track.position:.0f} s lies beyond the length {track.duration:.0f} s – "
                     "no prediction")
            return
        left = max(0.0, left)
        self._song_end = captured + left
        self._verify_at = self._song_end - VERIFY_BEFORE if left > VERIFY_BEFORE + 15 else 0.0
        at = time.strftime("%H:%M:%S", time.localtime(time.time() - (time.monotonic() - self._song_end)))
        self.log(f"Recognition: position {_mmss(track.position)} of {_mmss(track.duration)} – "
                 f"song is expected to end at {at}")

    def _set_track(self, track: Track | None):
        with self._track_lock:
            self._set_track_locked(track)

    def _sound_result(self, track: Track | None) -> bool:
        """Set a title from recognition by sound – unless the title source took over in the meantime."""
        with self._track_lock:
            if self.worker.active:
                return False
            self._set_track_locked(track)
            return True

    def _set_track_locked(self, track: Track | None):
        if track is None:
            self._forget_end()
        if track is None and self.track is None:
            return
        self.track = track
        self.track_version += 1
        from .listening import LOG as LISTENING
        if track is None:
            LISTENING.add(None)
        elif track.source != "preview":
            from .history import HISTORY
            HISTORY.add(track)                    # for the album mosaic
            LISTENING.add(track, stream=track.source in self.source_classes)     # listening stats, scrobble log

    def _get_recognizer(self) -> Recognizer | None:
        cls = self.classes.get(self.config["service"])
        if cls is None:
            return None
        key = (cls, json.dumps(self._values(cls), sort_keys=True))
        if self._rec_key != key:
            if self._recognizer is not None:
                try:
                    self._recognizer.close()
                except Exception:  # noqa: BLE001
                    pass
            self._recognizer = cls(self._values(cls))
            self._rec_key = key
        return self._recognizer

    def run(self):
        last_request = last_refill = 0.0
        errors = misses = 0
        streak = 0                         # misses in a row (nothing recognized), for MISS_WAITS
        sent: deque[float] = deque()       # times of the requests in the last WINDOW s
        capped_logged = 0.0
        self.worker.start()
        while True:
            self._wake.wait(0.25)
            self._wake.clear()
            now = time.monotonic()
            fallback = self.config["source_fallback"] or self.source_key() is None
            if self.worker.active or not fallback:       # the title comes from the source, or only from there
                if not self._resting:
                    self._resting = True
                    self._stop_learning("title comes from the source")
                    self._forget_end()
                    self._song_start = self._ended_at = 0.0
                if not self.worker.active:
                    self._sound_result(None)
                    self.state, self.message = "waiting", ""
                self._change_at, self._gap, self._force = 0.0, False, False
                misses = 0
                continue
            if self._resting:                            # listen again, but only to what plays from now on
                self._resting = False
                self._change_at, self._gap = now, False
                self._after_speech = False
                self.state, self.message = "waiting", ""
            with self._lock:
                try:
                    rec = self._get_recognizer()
                except Exception as e:  # noqa: BLE001 – fremder Code
                    rec = None
                    self.state, self.message = "error", f"The service cannot be started: {e}"
                    self.log(f"Recognition: {traceback.format_exc(limit=3)}")
                    self._force = False
                    continue
                interval = float(self.config["interval"])
                change_at, self._change_at = self._change_at, 0.0
            if rec is None:
                if self.config["service"] == "off":
                    self.state, self.message = "off", ""
                self._sound_result(None)
                self._force = False
                continue
            if not self.mic_on:
                self.state, self.message = "mic_off", ""
                self._sound_result(None)
                self._force = False
                continue
            if self.quiet_for > CLEAR_AFTER:
                self._sound_result(None)
                misses = 0
            if self.state in ("off", "mic_off") or (self.state != "error" and self.music_for == 0 and not self._force):
                self.state, self.message = "waiting", ""
            if self.speech and not getattr(rec, "fingerprint_only", False):
                self.state, self.message = "speech", ""
            elif self.state == "speech" and now - self._last_speech >= 2.0:
                self.state, self.message = ("found" if self.track else "waiting"), ""

            # refill the budget (min_interval on average)
            self._tokens = min(float(BURST), self._tokens + (now - last_refill) / max(1.0, rec.min_interval))
            last_refill = now

            # New song? After a pause, or the sound has changed
            if self._gap and self.music_for > 0 and self.quiet_for == 0:
                self._gap = False
                self._song_start, self._tries = now - self.music_for, 0
                self.log("Recognition: music after a pause – new song")
            elif self.quiet_for > GAP_SECONDS:
                self._song_start = 0.0
                if self._song_end and self._song_end - now < 20 and self.track is not None and not self._ended_at:
                    self._ended_at = now          # pause shortly before the computed end: the song is over
                self._forget_end()
            if change_at and not self._song_start:
                self._song_start, self._tries = change_at, 0
                self._forget_end()
            fp_only = bool(getattr(rec, "fingerprint_only", False))
            if self.speech and not fp_only:      # audio services: only after the conversation, then like a new piece
                self._song_start = 0.0
            if self._after_speech and not self.speech:
                self._after_speech = False
                known = self.track is not None and self._song_end > now      # still the same song: no hurry
                if not (fp_only and self._speech_found) and not known and not self._song_start:
                    self._song_start, self._tries = max(now, self._last_speech), 0
            if self._song_end and now >= self._song_end and not self._song_start:
                self.log("Recognition: the song should be over now – new song")
                self._song_start, self._tries = self._song_end, 0
                self._ended_at = self._song_end
                self._forget_end()
            if self._ended_at and self.track is not None and now - self._ended_at > END_HIDE:
                self.log("Recognition: the song is over, the next one not recognized yet – title hidden")
                self._sound_result(None)
            if self.speech and fp_only and self.track is not None and not self._song_end and now - self._confirmed > TALK_TITLE:
                self._sound_result(None)
            if self.track is None:
                self._ended_at = 0.0
            if self._learning is not None:
                self._learn_step(now)
            verify = bool(self._verify_at) and now >= self._verify_at and not self._song_start

            full = rec.snippet_seconds
            first = rec.first_snippet_seconds if 0 < rec.first_snippet_seconds < full else full
            heard = now - self._song_start if self._song_start else 0.0
            lib_on = bool(self.config.get("library", True))
            local_only = False
            talk = now - self._last_speech < full        # conversation in a full snippet
            if talk:
                self._busy.append((now, self._speech.busy(full)))
            if self._force:
                length, need = full, 1.0
            elif self._song_start:
                # 1st attempt with a short snippet, 2nd with the full one; then the normal interval.
                # Conversation in it: a short one would hardly contain any music
                length = min(full, heard)
                if heard < (first if self._tries == 0 and not (talk and fp_only) else full):
                    continue
                need = 1.0
            elif verify and self.music_for >= full:
                length, need = full, 1.0
            elif self.music_for >= full and now - last_request >= interval:
                length, need = full, BURST - 0.01          # routine: only with a full budget
            elif lib_on and self.track is None and self.music_for >= first \
                    and now - self._lib_last >= (LIB_TALK_EVERY if talk else LIB_SEARCH_EVERY):
                length, need, local_only = min(full, self.music_for), 0.0, True   # library only
            elif self.speech and fp_only and self.music_for == 0 and self._speech_for >= full \
                    and now - last_request >= max(interval, TALK_EVERY):
                length, need = full, BURST - 0.01          # conversation for a long time: is there music under it?
            else:
                continue
            clean = now - self._last_speech        # no conversation for this long
            if not self._force and clean < length and not fp_only:
                # Conversation in the snippet: send nothing (privacy) and collect no misses. If the part without
                # conversation is enough for a short attempt, only use that.
                if clean >= first and not self.speech:
                    length = clean
                else:
                    if self.state != "speech":
                        self.state, self.message = "speech", ""
                    continue
            talk = clean < length                  # conversation in the snippet (only with fingerprint services)
            local = None
            check_pos = verify and self._check_position
            if lib_on and not self._force and not check_pos:
                if now - self._lib_last < LIB_SPACING:
                    continue
                self._lib_last = now
                local = self._ask_library(length)
            if local is None and local_only:
                continue
            if local is None:
                spacing = max(MIN_SPACING, float(getattr(rec, "min_spacing", 0) or 0),
                              min(60.0, float(getattr(rec, "wait_hint", 0) or 0)))
                if streak and now - last_request < WINDOW:       # after misses: growing spacing
                    spacing = max(spacing, MISS_WAITS[min(streak, len(MISS_WAITS)) - 1])
                if self._tokens < need or now - last_request < spacing \
                        or (now < self.backoff_until and not self._force):
                    continue
                while sent and now - sent[0] >= WINDOW:
                    sent.popleft()
                if len(sent) >= WINDOW_MAX and not self._force:
                    if now - capped_logged > 60:
                        capped_logged = now
                        self.log(f"Recognition: already {len(sent)} requests in 5 min – next one at the earliest in "
                                 f"{WINDOW - (now - sent[0]):.0f} s")
                    continue
                # Voices cover the music: use the few requests for moments in which little is said
                if talk and not self._force:
                    if now - self._calm_seen > 5.0:      # not the same wait any more
                        self._calm_wait = now
                    self._calm_seen = now
                    if not self._calm() and now - self._calm_wait < TALK_PATIENCE:
                        continue
            self._calm_seen = 0.0

            forced, self._force = self._force, False
            event = bool(self._song_start)
            if event:
                why = f"{heard:.0f} s after the song started, attempt {self._tries + 1}"
            elif forced:
                why = "von Hand"
            elif check_pos:
                why = "check position (the library only knows part of the song)"
                self._verify_at = 0.0
                self._check_position = False
            elif verify:
                why = "check shortly before the end of the song"
                self._verify_at = 0.0
            elif local_only:
                why = "search in the library"
            else:
                why = "Routine"
            if event:
                self._tries += 1
                if self._tries >= CHANGE_TRIES or length >= full:
                    self._song_start = 0.0
            last_request = now
            if local is not None:
                track, took = local
                self.log(f"Recognition: from the own library ({why}) – without asking the service")
            else:
                self.log(f"Recognition: asking with a {length:.0f} s snippet ({why})")
                self.state, self.message = "searching", ""
                sent.append(now)
                self._tokens -= 1
                self.last_try = time.time()
                sr = int(getattr(self.source, "samplerate", 48000))
                raw = self.source.latest(int(sr * length))
                audio = resample(raw.mean(axis=1), sr, rec.samplerate)
                t0 = time.monotonic()
                try:
                    track = rec.recognize(audio)
                    errors = 0
                except RecognizerError as e:
                    errors += 1
                    wait = max(min(600, 30 * 2 ** (errors - 1)), float(getattr(e, "retry_after", 0) or 0))
                    self.backoff_until = time.monotonic() + min(wait, 3600)
                    self.state, self.message = "error", str(e)
                    self.log(f"Recognition: error after {time.monotonic() - t0:.1f} s: {e}")
                    continue
                except Exception as e:  # noqa: BLE001 – foreign code must not stop the thread
                    errors += 1
                    self.backoff_until = time.monotonic() + min(600, 30 * 2 ** (errors - 1))
                    self.state, self.message = "error", f"Error in the recognition service: {e.__class__.__name__}: {e}"
                    self.log(f"Recognition:\n{traceback.format_exc(limit=5)}")
                    continue
                took = time.monotonic() - t0
            if self.worker.active:             # the title source was faster: its title counts
                continue
            streak = streak + 1 if track is None else 0
            if track is None:
                rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)))) if len(audio) else 0.0
                self.log(f"Recognition: nothing recognized (answer after {took:.1f} s, "
                         f"snippet {len(audio) / rec.samplerate:.1f} s, level {20 * np.log10(max(rms, 1e-9)):.0f} dBFS)")
                if self._ended_at and self.track is not None:
                    self.log("Recognition: the song is over, the next one not recognized – title hidden")
                    self._sound_result(None)
                if event and self._song_start:
                    self.state, self.message = "searching", ""   # again right away with a longer snippet
                    continue
                if talk and not forced:
                    self.state, self.message = "no_match", ""   # conversation in the snippet: doesn't count
                    continue
                misses += 1
                self.state, self.message = "no_match", ""
                if misses >= MISSES_TO_CLEAR or forced:
                    self._sound_result(None)
                continue
            misses = 0
            self._song_start = 0.0
            self._ended_at = 0.0
            self._confirmed = now
            self._hold.match()                 # music is playing, even if only voices can be made out
            self.quiet_for = 0.0
            self._near.clear()
            if self.speech:
                self._speech_found = True
            self.state, self.message = "found", ""
            if track.same_song(self.track):
                self.log(f"Recognition: still {track.artist} – {track.title} ({took:.1f} s)")
                if self._song_end and track.position >= 0:
                    expected = track.duration - (self._song_end - now)
                    self.log(f"Recognition: position according to the service {track.position:.1f} s, expected {expected:.1f} s "
                             f"(deviation {track.position - expected:+.1f} s)")
                    if track.source == "library" and abs(track.position - expected) > LIB_POS_TOLERANCE:
                        # chorus or similar learned at another position: song correct, position not → stick with the expectation
                        self.log("Library: position does not match (part repeats within the song?) – sticking with the "
                                 "expected position")
                        continue
                if track.source == "library" and self._check_position:
                    continue                  # position not checked yet: otherwise the library only confirms itself
                if track.position >= 0 and self.track is not None:   # refresh the timing of the shown title
                    if track.duration <= 0:
                        track.duration = self.track.duration
                    self.track.position, self.track.position_time = track.position, now
                    self.track.duration = track.duration
                self._predict_end(track, now)
                self._start_learning(now, track)
                continue
            track.source = track.source or rec.id
            track.since = time.time()
            track.position_time = now
            self._prepare(track)
            if not self._sound_result(track):
                continue
            self.log(f"Recognized: {track.artist} – {track.title} (answer after {took:.1f} s)")
            self._predict_end(track, now)
            self._check_position = False
            if track.source == "library" and getattr(track, "lib_coverage", 1.0) < LIB_SURE_COVERAGE:
                # song certain, position not: ask the service once shortly after, don't learn until then
                self._check_position = True
                self._verify_at = now + 20.0
                self.log(f"Library: only {100 * track.lib_coverage:.0f} % of the song learned – the position will be checked "
                         "with the service shortly")
                continue
            self._start_learning(now, track)

    # ---------- own library ----------
    def _ask_library(self, length: float):
        """Search the last `length` s in the own library → (Track, duration) or None."""
        sr = int(getattr(self.source, "samplerate", 48000))
        raw = self.source.latest(int(sr * length))
        t0 = time.monotonic()
        try:
            r = self.library.lookup(raw.mean(axis=1), sr)
        except Exception:  # noqa: BLE001 – the library must never stop the recognition
            self.log(f"Library:\n{traceback.format_exc(limit=4)}")
            return None
        took = time.monotonic() - t0
        if r is None:
            r = self._add_up(t0)
        if r is None:
            best = self.library.last_best
            if best and best[1] >= 8:                 # close miss: record it for debugging
                self.log(f"Library: no certain match (best song \"{best[0]}\" {best[1]} points, "
                         f"next best {best[2]}, {1000 * took:.0f} ms)")
            return None
        track, pos, score, second = r
        track.source = "library"
        track.lib_score = score
        self.log(f"Library: {track.artist} – {track.title} at {_mmss(pos)} "
                 f"({score} points, next best song {second}, {1000 * took:.0f} ms)")
        return track, took

    def _calm(self) -> bool:
        """Is little being said right now, compared with the last minute?"""
        t, busy = self._busy[-1]
        last = [b for s, b in self._busy if t - s <= 60.0]
        return busy <= TALK_BUSY or (len(last) >= 20 and busy <= np.percentile(last, TALK_CALM))

    def _add_up(self, heard_at: float):
        """Close misses (voices over the music): one alone proves nothing, but the same song at the matching place in
        different sound does. → like library.lookup, or None."""
        near = self.library.last_near
        if near is None or near[2] < NEAR_SCORE or near[2] < MIN_RATIO * near[3]:
            return None
        sid, pos, score, second = near
        start = heard_at - pos
        total, last = score, heard_at
        for t, s, st, sc in reversed(self._near):
            if heard_at - t > NEAR_WITHIN:
                break
            if s == sid and abs(st - start) <= NEAR_OFFSET and last - t >= NEAR_APART:
                total, last = total + sc, t
        self._near.append((heard_at, sid, start, score))
        if last == heard_at or total < MIN_SCORE:
            return None
        track = self.library.confirm(sid, pos)
        return None if track is None else (track, pos, score, second)

    def _start_learning(self, now: float, found: Track):
        """After a match with a known position, learn the song along (while it plays)."""
        tr = self.track
        if tr is None or tr.position < 0 or not tr.position_time or not self.config.get("library", True):
            return
        if tr.duration <= 0:      # without a length it would not know when the song ends → could learn the next one along
            return
        if found.source == "library" and (getattr(found, "lib_score", 0) < LEARN_FROM_LOCAL or self._check_position):
            return
        if self._learning is not None and self._learning["track"].same_song(tr):
            return
        self._stop_learning("other song")
        self._learning = {"track": tr, "next": now, "seconds": 0.0, "codes": 0,
                          "source": found.source if found.source != "library" else tr.source}

    def library_info(self, query: dict | None = None) -> dict:
        """For the web interface: switch, numbers, what is being learned right now, and one page of the song list
        (search, filter, sorting – see library.query)."""
        L = self._learning
        learning = None
        if L is not None and self.track is not None:
            t = L["track"]
            learning = {"title": t.title, "artist": t.artist, "seconds": L["seconds"]}
        return {"enabled": bool(self.config.get("library", True)), "service": self.config["service"],
                "stats": self.library.stats(), "learning": learning, **self.library.query(**(query or {}))}

    def library_delete_many(self, ids: list[int]) -> int:
        self._learning = None
        return self.library.delete_many(ids)

    def library_delete(self, sid: int | None) -> bool:
        """Delete a song (or everything with None) from the library – and stop the running learning,
        otherwise it would create the song again right away."""
        self._learning = None
        if sid is None:
            self.library.clear()
            return True
        return self.library.delete(sid)

    def _stop_learning(self, why: str):
        L, self._learning = self._learning, None
        if L is not None and L["seconds"] > 0:
            st = self.library.stats()
            self.log(f"Library: learned {L['seconds']:.0f} s of {L['track'].artist} – {L['track'].title} "
                     f"({L['codes']} codes; {why}). Library: {st['songs']} songs, {st['codes']} codes, "
                     f"{st['bytes'] / 1e6:.1f} MB")

    def _learn_step(self, now: float):
        L = self._learning
        tr = self.track
        if tr is None or not tr.same_song(L["track"]):
            return self._stop_learning("song changed")
        if self._song_start or self._ended_at:
            return self._stop_learning("song over or change suspected")
        if now < L["next"]:
            return
        n = LEARN_SECONDS
        if self.music_for < n or now - self._last_speech < n or self.quiet_for > 0 or not self.mic_on:
            L["next"] = now + 2.0                       # only clean pieces: music without pause and conversation
            return
        pos_end = tr.position + (now - tr.position_time)
        if tr.duration > 0 and pos_end > tr.duration - 1.0:
            return self._stop_learning("end of song")
        if pos_end - n < 0:
            L["next"] = now + 2.0
            return
        sr = int(getattr(self.source, "samplerate", 48000))
        raw = self.source.latest(int(sr * n))
        try:
            added = self.library.learn(tr, raw.mean(axis=1), sr, pos_end - n, L["source"])
        except Exception:  # noqa: BLE001
            self.log(f"Library:\n{traceback.format_exc(limit=4)}")
            self._learning = None
            return
        L["next"] = now + n
        if added > 0:
            L["seconds"] += n
            L["codes"] += added

    def _prepare(self, track: Track):
        """Load the cover (if only an address is given), open it as an image and compute the colours."""
        if track.cover_bytes is None and track.cover_url.startswith(("https://", "http://")):
            try:
                req = urllib.request.Request(track.cover_url, headers={"User-Agent": "plinth"})
                with urllib.request.urlopen(req, timeout=8) as r:
                    data = r.read(MAX_COVER + 1)
                if len(data) <= MAX_COVER:
                    track.cover_bytes = data
            except OSError as e:
                self.log(f"Cover not loaded: {e}")
        if not track.cover_bytes:
            return
        try:
            import pygame
            img = pygame.image.load(io.BytesIO(track.cover_bytes), "cover")
            w, h = img.get_size()
            side = min(w, h)
            img = img.subsurface(((w - side) // 2, (h - side) // 2, side, side)).copy()
            track.cover = pygame.transform.smoothscale(img, (480, 480)) if side != 480 else img
            track.colors = palette_from_cover(track.cover)
            track.light_colors = light_colors_from_cover(track.cover)
        except Exception as e:  # noqa: BLE001 – broken image: continue without a cover
            self.log(f"Cover unreadable: {e}")
            track.cover = None
