"""Listening log for the listening statistics: how long music played per day and which songs were recognized.

Lives next to the song history: `<folder>/history/listening.json`. Listening time only counts while music plays
(not silent, no conversation, microphone on) – so also without recognition. Saved at most once
per minute (to spare the SD card) and on exit.

The played songs can be downloaded as a scrobble log (`scrobble_log`, format ".scrobbler.log" as written by
Rockbox), to check them and submit them to Last.fm or an own server with one of the usual tools.
"""
from __future__ import annotations

import collections
import datetime as dt_
import json
import os
import threading
import time

MAX_PLAYS = 5000
MAX_DAYS = 800
SAVE_EVERY = 60.0
CLOCK_OK = 1_600_000_000       # earlier times: the clock was not set yet (no network after switching on)
HEAD_START = 30.0              # s: a song recognized this early counts as heard from the beginning


class ListeningLog:
    def __init__(self):
        self.path: str | None = None
        self.days: dict[str, float] = {}           # "2026-12-18" → seconds of music
        # {"t": recognized at, "title", "artist", "album"} and since v0.1.5 also "start": the song began at,
        # "len": length (s, 0 = unknown), "heard": s, "src": recognition service or title source, "stream": bool
        self.plays: list[dict] = []
        self.exported = 0                          # start of the last song in the last downloaded scrobble log
        self._current: tuple[dict, object] | None = None        # (entry, track) of the song playing now
        self._lock = threading.Lock()
        self._dirty = False
        self._saved = time.monotonic()
        self.version = 0

    def load(self, directory: str):
        self.path = os.path.join(directory, "listening.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            days = {str(k): float(v) for k, v in data.get("days", {}).items()}
            plays = [p for p in data.get("plays", []) if isinstance(p, dict) and "t" in p][-MAX_PLAYS:]
            exported = int(data.get("exported", 0))
        except (OSError, ValueError, TypeError, AttributeError):
            return
        with self._lock:
            self.days, self.plays, self.exported = days, plays, exported
            self.version += 1

    def save(self):
        if not self.path or not self._dirty:
            return
        with self._lock:
            keep = sorted(self.days)[-MAX_DAYS:]
            data = {"days": {k: round(self.days[k]) for k in keep}, "exported": self.exported,
                    "plays": [{**p, "heard": round(p["heard"])} if "heard" in p else dict(p)
                              for p in self.plays[-MAX_PLAYS:]]}
            self._dirty = False
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"Listening log not saved: {e}")
        self._saved = time.monotonic()

    # ---------- recording ----------
    def feed(self, music: bool, dt: float, now: float | None = None):
        """Call every frame: music = music is playing right now."""
        if music and 0 < dt < 1.0:
            day = dt_.date.fromtimestamp(now or time.time()).isoformat()
            with self._lock:
                self.days[day] = self.days.get(day, 0.0) + dt
                self._dirty = True
        if self._current and 0 < dt < 5.0:
            with self._lock:
                if self._current:
                    entry, track = self._current
                    if not track.paused:
                        entry["heard"] += dt
                    if track.duration > 0:                    # sometimes only known later
                        entry["len"] = round(track.duration)
                    self._dirty = True
        if self._dirty and time.monotonic() - self._saved > SAVE_EVERY:
            self.save()
            self.version += 1

    def add(self, track, stream: bool = False):
        """Recognized song (recognition.Track) – the same song twice in a row counts once. None = no song any more.
        stream: the title comes from a title source (e.g. Sonos), not from recognition by sound."""
        if track is None or not track.title:
            with self._lock:
                self._current = None
            return
        now = time.time()
        pos = track.progress(time.monotonic())[0] if track.position >= 0 else 0.0
        entry = {"t": round(now), "title": track.title, "artist": track.artist or "",
                 "album": getattr(track, "album", "") or "", "start": round(now - pos),
                 "len": round(max(0.0, track.duration)), "heard": min(pos, HEAD_START),
                 "src": track.source, "stream": stream}
        with self._lock:
            last = self.plays[-1] if self.plays else None
            if last and last["title"] == entry["title"] and last["artist"] == entry["artist"] \
                    and entry["t"] - last["t"] < 15 * 60:
                last.setdefault("heard", 0.0)
                self._current = (last, track)
                return
            self.plays.append(entry)
            self._current = (entry, track)
            del self.plays[:-MAX_PLAYS]
            self._dirty = True
            self.version += 1

    # ---------- scrobble log ----------
    @staticmethod
    def _listened(p: dict) -> bool:
        """The rule of Last.fm: longer than 30 s, and half of the song or 4 minutes. Without a known length: 90 s."""
        if "heard" not in p:
            return True                            # recorded before v0.1.5: not known, let the user decide
        n = p.get("len", 0)
        if 0 < n <= 30:
            return False
        return p["heard"] >= (min(n / 2, 240) if n > 0 else 90)

    def _select(self, span: str, streamed: bool, until: float | None) -> list[dict]:
        since = {"all": 0, "7d": time.time() - 7 * 86400, "30d": time.time() - 30 * 86400}
        with self._lock:
            since["new"] = self.exported + 1
            playing = self._current[0] if self._current else None
            return [dict(p) for p in self.plays
                    if p is not playing and p.get("src") != "demo" and (streamed or not p.get("stream"))
                    and max(CLOCK_OK, since[span]) <= p.get("start", p["t"]) <= (until or float("inf"))]

    def scrobble_info(self, span: str = "new", streamed: bool = False) -> dict:
        """How many songs a download would contain (the song playing now comes with the next one)."""
        items = self._select(span, streamed, None)
        starts = [p.get("start", p["t"]) for p in items]
        listened = sum(map(self._listened, items))
        return {"listened": listened, "skipped": len(items) - listened, "exported": self.exported,
                "first": min(starts, default=0), "until": max(starts, default=0)}

    def scrobble_log(self, span: str = "new", streamed: bool = False, until: float | None = None,
                     client: str = "plinth") -> str:
        """Text in the format ".scrobbler.log" 1.1 (Rockbox: apps/plugins/lastfm_scrobbler.c), times in UTC.
        Track number and unknown lengths are 0 instead of empty: some upload tools drop lines with empty numbers."""
        def clean(text) -> str:
            return " ".join(str(text).split())             # no tabs or line breaks
        lines = ["#AUDIOSCROBBLER/1.1", "#TZ/UTC", f"#CLIENT/{client}"]
        for p in sorted(self._select(span, streamed, until), key=lambda p: p.get("start", p["t"])):
            lines.append("\t".join([clean(p.get("artist", "")), clean(p.get("album", "")), clean(p["title"]), "0",
                                    str(int(p.get("len", 0))), "L" if self._listened(p) else "S",
                                    str(int(p.get("start", p["t"]))), ""]))
        return "\n".join(lines) + "\n"

    def mark_exported(self, until: float):
        """The log was downloaded up to this song: "new" starts after it."""
        with self._lock:
            self.exported = max(self.exported, int(min(until, time.time())))
            self._dirty = True
        self.save()

    # ---------- evaluation ----------
    def summary(self, span: str = "week", today: dt_.date | None = None) -> dict:
        """span: "week" (this week Mon–Sun) or "30d" (last 30 days)."""
        today = today or dt_.date.today()
        if span == "week":
            start = today - dt_.timedelta(days=today.weekday())
            days = [start + dt_.timedelta(days=i) for i in range(7)]
        else:
            days = [today - dt_.timedelta(days=29 - i) for i in range(30)]
        t0 = time.mktime(days[0].timetuple())
        t1 = time.mktime((days[-1] + dt_.timedelta(days=1)).timetuple())
        with self._lock:
            per_day = [self.days.get(d.isoformat(), 0.0) for d in days]
            plays = [p for p in self.plays if t0 <= p["t"] < t1]
        albums = {(p.get("artist", ""), p.get("album") or p["title"]) for p in plays}
        artists = collections.Counter(p.get("artist", "") for p in plays if p.get("artist"))
        return {"days": days, "seconds": per_day, "total": sum(per_day), "songs": len(plays),
                "albums": len(albums), "top": artists.most_common(3), "today": today}


LOG = ListeningLog()
