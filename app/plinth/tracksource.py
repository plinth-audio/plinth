"""Title sources: something in the network already knows what is playing (e.g. a Sonos speaker).

A recognition service (recognition.py) listens and guesses. A title source is told: title, cover, length and
position come straight from the player, without the microphone and without a request to a recognition service.
While the source knows the title, recognition by sound rests. If the source only knows *that* something plays
(a turntable on the line-in, TV) or nothing at all, recognition by sound takes over – unless the user switched
that off ("source_fallback").

- `TrackSource`  base class. Sources come as plugins, like recognition services. Guide: docs/extend/tracksources.md
- `NowPlaying`   what poll() returns.
- `SourceWorker` thread that asks the chosen source regularly. Its own thread, because a recognition service
                 may block for up to 30 s – a title from the source must not wait for that.
"""
from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .settings import Setting

if TYPE_CHECKING:
    from .recognition import Track

HOLD = 12.0            # s: keep the title this long when paused, stopped or not reachable (like silence)
COVER_WAIT = 3.0       # s: a new title without a cover address waits this long for one (some players send it later)
POSITION_TOLERANCE = 2.0   # s: only correct the position when it is off by more (players report whole seconds)
MAX_WAIT = 30.0        # s: longest pause between two tries after errors


@dataclass
class NowPlaying:
    """playing: something is playing right now. track: what – or None if the source does not know (line-in, TV).
    place: where, for the web interface (e.g. the room)."""
    playing: bool
    track: Track | None = None
    place: str = ""


class SourceError(Exception):
    """Message users can understand (e.g. "Speaker not found")."""


class TrackSource:
    """Base for title sources. A subclass with id, name and poll() is enough.

    poll() and choices() run in threads and may block, but should be done after about 5 s. __init__ must be fast
    and must not use the network (it also runs during the check when uploading).
    """
    id: str = ""
    name: str = ""
    description: str = ""          # one sentence for the web interface
    poll_seconds: float = 2.0      # pause between two polls
    settings_schema: list[Setting] = []

    def __init__(self, settings: dict[str, Any]):
        self.settings = settings

    def setting(self, key: str) -> Any:
        if key in self.settings:
            return self.settings[key]
        return next(s.default for s in self.settings_schema if s.key == key)

    def poll(self) -> NowPlaying | None:
        """What is playing? None = nothing. For the track set position and duration (s) if known; the position is
        the one at the moment of returning. Raise SourceError with an understandable message on problems."""
        raise NotImplementedError

    def choices(self, key: str) -> list[tuple[str, str]]:
        """Suggestions (value, label) for a setting of type "text", e.g. the rooms found in the network.
        The web interface then shows a list instead of a text field."""
        return []

    def close(self) -> None:
        """The source is no longer needed (deselected, settings changed)."""


def sources_in(module) -> list[type[TrackSource]]:
    import inspect
    return [obj for _, obj in inspect.getmembers(module, inspect.isclass)
            if issubclass(obj, TrackSource) and obj is not TrackSource and obj.__module__ == module.__name__ and obj.id]


class SourceWorker(threading.Thread):
    """Asks the chosen source and passes titles on to the recognition service object (`service`)."""

    def __init__(self, service, log=print):
        super().__init__(daemon=True, name="track-source")
        self.service, self.log = service, log
        self.active = False            # the source knows the title: recognition by sound rests
        self.playing = False           # … and it is playing (not just paused)
        self.state = "off"             # off | waiting | playing | unknown (plays, but no title) | paused | error
        self.message = ""
        self.place = ""
        self._source: TrackSource | None = None
        self._key = None
        self._wake = threading.Event()

    def wake(self):
        self._wake.set()

    def status(self) -> dict:
        return {"state": self.state, "message": self.message, "place": self.place, "active": self.active}

    # ---------- thread ----------
    def run(self):
        last_good = 0.0                # monotonic: last time the source reported a playing title
        errors = blank = 0
        waiting_since, waiting_for = 0.0, None        # new title without a cover address
        wait = 0.0
        while True:
            self._wake.wait(wait)
            self._wake.clear()
            try:
                src = self._get_source()
            except Exception as e:  # noqa: BLE001 – foreign code
                self._release()
                self.state, self.message = "error", f"The source cannot be started: {e}"
                self.log(f"Title source: {traceback.format_exc(limit=3)}")
                wait = MAX_WAIT
                continue
            if src is None:
                self._release()
                self.state, self.message, self.place = "off", "", ""
                errors, wait = 0, 3600.0          # a new choice wakes the thread
                continue
            wait = max(0.5, float(src.poll_seconds))
            try:
                now_playing = src.poll()
                errors, error = 0, ""
            except Exception as e:  # noqa: BLE001 – foreign code must not stop the thread
                errors += 1
                error = str(e) if isinstance(e, SourceError) else f"Error in the title source: {e.__class__.__name__}: {e}"
                if error != self.message:
                    self.log(f"Title source: {error}" if isinstance(e, SourceError)
                             else f"Title source:\n{traceback.format_exc(limit=5)}")
                wait = min(MAX_WAIT, wait * 2 ** min(errors, 5))
                now_playing = None
            if src is not self._source or self._key != self.service.source_key():
                wait = 0.0                        # the choice changed while waiting for the answer: throw it away
                continue
            now = time.monotonic()
            self.message = error
            self.place = now_playing.place if now_playing else ""
            track = now_playing.track if now_playing else None

            if now_playing and now_playing.playing and track is not None and track.title:
                last_good, blank = now, 0
                self.state, self.playing = "playing", True
                if self.active and track.same_song(self.service.track):
                    self._refresh(track, now)
                    continue
                self.active = True                # from now on recognition by sound rests
                ident = (track.key, track.title, track.artist)
                if not (track.cover_url or track.cover_bytes):
                    if waiting_for != ident:
                        waiting_since, waiting_for = now, ident
                    if now - waiting_since < COVER_WAIT:
                        wait = 0.7
                        continue
                waiting_for = None
                track.source = src.id
                track.since = time.time()
                track.position_time = now
                self.service.prepare(track)       # cover and colours; may take a moment
                if self._key == self.service.source_key():
                    self.service.take_from_source(track)
                    where = f" ({self.place})" if self.place else ""
                    self.log(f"Title from {src.name}{where}: {track.artist} – {track.title}")
            elif now_playing and now_playing.playing:      # plays, but nobody knows what: listen right away
                blank += 1
                if self.active and blank < 2:     # details can be missing for a moment when the song changes
                    wait = 1.0
                    continue
                self.state, self.playing = "unknown", False
                self._release()
            else:
                self.state = "error" if error else "paused" if self.active else "waiting"
                if self.active:
                    self._pause(now)
                    if now - last_good > HOLD:
                        self._release()
                        self.state = "error" if error else "waiting"

    def _get_source(self) -> TrackSource | None:
        key = self.service.source_key()
        if key != self._key:
            if self._source is not None:
                try:
                    self._source.close()
                except Exception:  # noqa: BLE001
                    pass
            self._source, self._key = None, key
            self._release()                       # other source or room: the old title no longer counts
            if key is not None:
                self._source = key[0](self.service.source_values(key[0]))
        return self._source

    def _refresh(self, track: Track, now: float):
        """Same song: keep length and position up to date (skipped forwards, paused)."""
        cur = self.service.track
        if cur is None:
            return
        if track.duration > 0:
            cur.duration = track.duration
        if track.position >= 0:
            expected = cur.progress(now)[0]
            if cur.position < 0 or cur.paused or abs(track.position - expected) > POSITION_TOLERANCE:
                cur.position, cur.position_time = track.position, now
        cur.paused = False

    def _pause(self, now: float):
        self.playing = False
        cur = self.service.track
        if cur is not None and not cur.paused:    # the progress stands still
            cur.position, cur.position_time, cur.paused = cur.progress(now)[0], now, True

    def _release(self):
        self.playing = False
        if self.active:
            self.active = False
            self.service.source_released()
