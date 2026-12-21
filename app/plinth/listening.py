"""Listening log for the listening statistics: how long music played per day and which songs were recognized.

Lives next to the song history: `<folder>/history/listening.json`. Listening time only counts while music plays
(not silent, no conversation, microphone on) – so also without recognition. Saved at most once
per minute (to spare the SD card) and on exit.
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


class ListeningLog:
    def __init__(self):
        self.path: str | None = None
        self.days: dict[str, float] = {}           # "2026-12-18" → seconds of music
        self.plays: list[dict] = []                # {"t", "title", "artist", "album"}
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
        except (OSError, ValueError, TypeError, AttributeError):
            return
        with self._lock:
            self.days, self.plays = days, plays
            self.version += 1

    def save(self):
        if not self.path or not self._dirty:
            return
        with self._lock:
            keep = sorted(self.days)[-MAX_DAYS:]
            data = {"days": {k: round(self.days[k]) for k in keep}, "plays": self.plays[-MAX_PLAYS:]}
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
        if self._dirty and time.monotonic() - self._saved > SAVE_EVERY:
            self.save()
            self.version += 1

    def add(self, track):
        """Recognized song (recognition.Track) – the same song twice in a row counts once."""
        if track is None or not track.title:
            return
        entry = {"t": round(time.time()), "title": track.title, "artist": track.artist or "",
                 "album": getattr(track, "album", "") or ""}
        with self._lock:
            last = self.plays[-1] if self.plays else None
            if last and last["title"] == entry["title"] and last["artist"] == entry["artist"] \
                    and entry["t"] - last["t"] < 15 * 60:
                return
            self.plays.append(entry)
            del self.plays[:-MAX_PLAYS]
            self._dirty = True
            self.version += 1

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
