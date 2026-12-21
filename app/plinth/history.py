"""Recently recognized songs (for the album mosaic), with small covers, survives restarts.

Lives next to the recognition file: `<folder>/history/history.json` + `<id>.jpg` (200 × 200).
At most 36 entries; the same song again moves to the front instead of appearing twice.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

MAX = 36
THUMB = 200


@dataclass
class Entry:
    id: str
    title: str
    artist: str = ""
    album: str = ""
    since: float = 0.0                     # time.time()
    cover: Any = field(default=None, repr=False)   # pygame.Surface (THUMB²) or None


class TrackHistory:
    def __init__(self):
        self.dir: str | None = None
        self._items: list[Entry] = []
        self._lock = threading.Lock()
        self.version = 0

    # ---------- load/save ----------
    def load(self, directory: str):
        self.dir = directory
        try:
            with open(os.path.join(directory, "history.json"), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        items = []
        for d in data.get("items", [])[:MAX]:
            try:
                e = Entry(str(d["id"]), str(d["title"]), str(d.get("artist", "")), str(d.get("album", "")),
                          float(d.get("since", 0)))
            except (KeyError, TypeError, ValueError):
                continue
            e.cover = self._load_cover(e.id)
            items.append(e)
        with self._lock:
            self._items = items
            self.version += 1

    def _load_cover(self, eid: str):
        path = os.path.join(self.dir or "", f"{eid}.jpg")
        if not os.path.exists(path):
            return None
        try:
            import pygame
            return pygame.image.load(path)
        except Exception:  # noqa: BLE001
            return None

    def _save(self, items: list[Entry]):
        if not self.dir:
            return
        try:
            os.makedirs(self.dir, exist_ok=True)
            data = {"items": [{"id": e.id, "title": e.title, "artist": e.artist, "album": e.album,
                               "since": e.since} for e in items]}
            tmp = os.path.join(self.dir, "history.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, os.path.join(self.dir, "history.json"))
            keep = {f"{e.id}.jpg" for e in items}
            for name in os.listdir(self.dir):                 # covers that dropped out
                if name.endswith(".jpg") and name not in keep:
                    os.remove(os.path.join(self.dir, name))
        except OSError as e:
            print(f"Song history not saved: {e}")

    # ---------- use ----------
    def add(self, track) -> None:
        """Put a recognized song (recognition.Track) at the front."""
        if track is None or not track.title:
            return
        ident = track.key or f"{track.title}\n{track.artist}".lower()
        eid = hashlib.sha1(ident.encode()).hexdigest()[:16]
        with self._lock:
            if self._items and self._items[0].id == eid:
                return
            items = [e for e in self._items if e.id != eid]
        cover = None
        if track.cover is not None:
            import pygame
            cover = pygame.transform.smoothscale(track.cover, (THUMB, THUMB))
            if self.dir:
                try:
                    os.makedirs(self.dir, exist_ok=True)
                    pygame.image.save(cover, os.path.join(self.dir, f"{eid}.jpg"))
                except (OSError, pygame.error) as e:
                    print(f"Cover for the song history not saved: {e}")
        entry = Entry(eid, track.title, track.artist, track.album, time.time(), cover)
        items = [entry] + items[:MAX - 1]
        with self._lock:
            self._items = items
            self.version += 1
        self._save(items)

    def items(self) -> list[Entry]:
        with self._lock:
            return list(self._items)

    def clear(self):
        with self._lock:
            self._items = []
            self.version += 1
        self._save([])


HISTORY = TrackHistory()
