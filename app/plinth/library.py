"""Own library: songs as fingerprints (fingerprint.py), recognized locally – without internet and without limits.

Stored in `<folder>/library/library.sqlite` (next to recognition.json), covers as files next to it. Only codes
are stored, no music.

Tables:
- songs: id, key, title, artist, album, year, duration, cover (file name), added, covered (one byte per 5 s: 1 =
  learned), source ("shazam", "file", "manual" …)
- h: code, song, t (column in the song) – primary key (code, song, t), without rowid → ordered by code, small
  queries, duplicate entries drop out.

Learning: `learn(track, audio, sr, start_s)` – a piece of audio that starts at `start_s` seconds into the song.
Recognizing: `lookup(audio, sr)` → (Track, position at the end of the snippet, points) or None.
The recognition learns and searches, the web interface reads and deletes: all access goes through one lock.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time

import numpy as np

from . import fingerprint as fp

BLOCK = 5.0                 # s per coverage field
MIN_SCORE = 18              # at least this many matching codes (12 allowed false hits)
MIN_RATIO = 2.0             # and this much more than the second-best song
CHUNK = 900                 # codes per SQL query (SQLite limit for parameters)


def _blocks(start_s: float, end_s: float) -> tuple[int, int]:
    """5 s blocks [a, b) that the section covers by more than half."""
    return int(np.floor(start_s / BLOCK + 0.5)), int(np.floor(end_s / BLOCK + 0.5))


class SongLibrary:
    def __init__(self, directory: str):
        self.dir = directory
        self.path = os.path.join(directory, "library.sqlite")
        self._db: sqlite3.Connection | None = None
        self._lock = threading.RLock()
        self.changed = 0                        # counts up with every change (for the web interface)
        self.last_best: tuple | None = None     # (title, points, second-best points) of the last search
        self.last_near: tuple | None = None     # (song id, position, points, second-best points) of the last search

    # ---------- database ----------
    @property
    def db(self) -> sqlite3.Connection:
        if self._db is None:
            os.makedirs(os.path.join(self.dir, "covers"), exist_ok=True)
            self._db = sqlite3.connect(self.path, check_same_thread=False)
            self._db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS songs (
                    id INTEGER PRIMARY KEY, key TEXT, title TEXT, artist TEXT, album TEXT, year TEXT,
                    duration REAL, cover TEXT, added REAL, covered BLOB, source TEXT);
                CREATE INDEX IF NOT EXISTS songs_key ON songs(key);
                CREATE TABLE IF NOT EXISTS h (code INTEGER, song INTEGER, t INTEGER,
                    PRIMARY KEY (code, song, t)) WITHOUT ROWID;
            """)
            cols = {r[1] for r in self._db.execute("PRAGMA table_info(songs)")}
            for name, decl in (("codes", "INTEGER DEFAULT 0"), ("hits", "INTEGER DEFAULT 0"), ("last_hit", "REAL")):
                if name not in cols:
                    self._db.execute(f"ALTER TABLE songs ADD COLUMN {name} {decl}")
                    if name == "codes":     # count once
                        self._db.execute("UPDATE songs SET codes = (SELECT count(*) FROM h WHERE h.song = songs.id)")
            self._db.commit()
        return self._db

    def close(self):
        if self._db is not None:
            self._db.close()
            self._db = None

    # ---------- Lieder ----------
    def _song_id(self, track, source: str = "") -> int:
        """Find a song (id, otherwise title + artist) or create it. The cover is saved once."""
        db = self.db
        row = None
        if track.key:
            row = db.execute("SELECT id FROM songs WHERE key = ?", (track.key,)).fetchone()
        if row is None:
            row = db.execute("SELECT id FROM songs WHERE lower(title) = lower(?) AND lower(artist) = lower(?)",
                             (track.title, track.artist)).fetchone()
        if row is not None:
            sid = row[0]
            if track.duration > 0:
                db.execute("UPDATE songs SET duration = ? WHERE id = ? AND (duration IS NULL OR duration <= 0)",
                           (track.duration, sid))
            return sid
        cur = db.execute("INSERT INTO songs (key, title, artist, album, year, duration, added, covered, source) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (track.key, track.title, track.artist, track.album, track.year, track.duration or 0.0,
                          time.time(), b"", source))
        sid = cur.lastrowid
        if track.cover_bytes:
            ext = ".png" if track.cover_bytes[:4] == b"\x89PNG" else ".jpg"
            name = f"{sid}{ext}"
            with open(os.path.join(self.dir, "covers", name), "wb") as f:
                f.write(track.cover_bytes)
            db.execute("UPDATE songs SET cover = ? WHERE id = ?", (name, sid))
        db.commit()
        return sid

    def _covered(self, sid: int, start_s: float, end_s: float) -> bool:
        """Is the section already learned? Blocks it mostly covers (as when marking)."""
        row = self.db.execute("SELECT covered FROM songs WHERE id = ?", (sid,)).fetchone()
        cov = bytes(row[0] or b"") if row else b""
        a, b = _blocks(start_s, end_s)
        return b > a and all(i < len(cov) and cov[i] for i in range(a, b))

    def _learn(self, track, audio: np.ndarray, sr: int, start_s: float, source: str = "", pre=None) -> int:
        """Learn audio that starts at start_s seconds into the song. Returns the number of new codes."""
        if start_s < 0:
            return 0
        sid = self._song_id(track, source)
        length = len(audio) / sr
        if self._covered(sid, start_s, start_s + length):
            return 0
        codes, ts = pre if pre is not None else fp.fingerprint(audio, sr)
        if len(codes) == 0:
            return 0
        t0 = int(round(start_s * fp.FPS))
        db = self.db
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO h (code, song, t) VALUES (?, ?, ?)",
                       zip(codes.tolist(), [sid] * len(codes), (ts + t0).tolist()))
        # coverage: mark blocks that the section mostly covers (edge at most 2.5 s off)
        row = db.execute("SELECT covered FROM songs WHERE id = ?", (sid,)).fetchone()
        cov = bytearray(row[0] or b"")
        a, b = _blocks(start_s, start_s + length)
        if b > len(cov):
            cov.extend(b"\0" * (b - len(cov)))
        for i in range(a, b):
            cov[i] = 1
        added = db.total_changes - before
        db.execute("UPDATE songs SET covered = ?, codes = codes + ? WHERE id = ?", (bytes(cov), added, sid))
        db.commit()
        self.changed += 1
        return added

    # ---------- recognizing ----------
    def _lookup(self, audio: np.ndarray, sr: int, pre=None):
        """→ (Track, position in s at the end of the snippet, points, second-best points) or None."""
        self.last_best = self.last_near = None
        codes, ts = pre if pre is not None else fp.fingerprint(audio, sr)
        if len(codes) == 0:
            return None
        uniq = np.unique(codes).tolist()
        rows = []
        db = self.db
        for i in range(0, len(uniq), CHUNK):
            part = uniq[i:i + CHUNK]
            rows += db.execute(f"SELECT code, song, t FROM h WHERE code IN ({','.join('?' * len(part))})",
                               part).fetchall()
        if not rows:
            return None
        arr = np.array(rows, np.int64)
        res = fp.match(codes, ts, arr[:, 0].astype(np.uint32), arr[:, 1], arr[:, 2].astype(np.int32))
        if not res:
            return None
        score, sid, off = res[0]
        second = res[1][0] if len(res) > 1 else 0
        title = self.db.execute("SELECT title FROM songs WHERE id = ?", (sid,)).fetchone()
        self.last_best = (title[0] if title else "?", score, second)
        n_cols = (len(fp.to_sr(audio, sr)) - fp.N_FFT) // fp.HOP + 1
        position = (off + n_cols) / fp.FPS
        self.last_near = (sid, position, score, second)
        if score < MIN_SCORE or score < MIN_RATIO * second:
            return None
        return self._hit(sid, position), position, score, second

    def _hit(self, sid: int, position: float):
        self.db.execute("UPDATE songs SET hits = hits + 1, last_hit = ? WHERE id = ?", (time.time(), sid))
        self.db.commit()
        self.changed += 1
        return self._track(sid, position)

    # ---------- from outside (with lock) ----------
    def song_id(self, track, source: str = "") -> int:
        with self._lock:
            return self._song_id(track, source)

    def covered(self, sid: int, start_s: float, end_s: float) -> bool:
        with self._lock:
            return self._covered(sid, start_s, end_s)

    def learn(self, track, audio, sr, start_s, source=""):
        pre = fp.fingerprint(audio, sr)          # compute without the lock, only lock the database
        with self._lock:
            return self._learn(track, audio, sr, start_s, source, pre)

    def lookup(self, audio, sr):
        pre = fp.fingerprint(audio, sr)
        with self._lock:
            return self._lookup(audio, sr, pre)

    def confirm(self, sid: int, position: float):
        """Several close misses in a row add up to a match (recognition.py) → Track, or None if deleted meanwhile."""
        with self._lock:
            if self.db.execute("SELECT 1 FROM songs WHERE id = ?", (sid,)).fetchone() is None:
                return None
            return self._hit(sid, position)

    def stats(self) -> dict:
        with self._lock:
            return self._stats()

    def songs(self) -> list[dict]:
        """All songs for the web interface, most recently learned first."""
        with self._lock:
            rows = self.db.execute("SELECT id, title, artist, album, year, duration, cover, added, covered, source, "
                                   "codes, hits, last_hit FROM songs ORDER BY added DESC").fetchall()
        out = []
        for (sid, title, artist, album, year, dur, cover, added, cov, source, codes, hits, last_hit) in rows:
            cov = bytes(cov or b"")
            parts, start = [], None                    # learned sections as [from, to] in seconds
            for i, b in enumerate(cov + b"\0"):
                if b and start is None:
                    start = i
                elif not b and start is not None:
                    parts.append([start * BLOCK, i * BLOCK])
                    start = None
            out.append({"id": sid, "title": title or "", "artist": artist or "", "album": album or "",
                        "year": year or "", "duration": float(dur or 0), "cover": bool(cover), "added": added,
                        "learned": sum(cov) * BLOCK, "parts": parts, "source": source or "",
                        "codes": int(codes or 0), "hits": int(hits or 0), "last_hit": last_hit})
        return out

    SORTS = {
        "added": lambda x: x["added"] or 0,
        "title": lambda x: x["title"].casefold(),
        "artist": lambda x: (x["artist"].casefold(), x["album"].casefold(), x["title"].casefold()),
        "album": lambda x: (x["album"].casefold(), x["artist"].casefold()),
        "learned": lambda x: x["share"],
        "hits": lambda x: (x["hits"], x["last_hit"] or 0),
        "last_hit": lambda x: x["last_hit"] or 0,
    }
    FILTERS = {
        "all": lambda x: True,
        "complete": lambda x: x["share"] >= 0.9,
        "partial": lambda x: x["share"] < 0.9,
        "never": lambda x: x["hits"] == 0,
        "recognized": lambda x: x["hits"] > 0,
    }

    def query(self, q: str = "", filter: str = "all", sort: str = "added", desc: bool = True,
              offset: int = 0, limit: int = 50) -> dict:
        """Search (title/artist/album), filter, sort and one page of it. With a few thousand songs
        doing it all in Python is enough (a few ms)."""
        rows = self.songs()
        for r in rows:
            r["share"] = min(1.0, r["learned"] / r["duration"]) if r["duration"] > 0 else 0.0
        words = q.casefold().split()
        if words:
            rows = [r for r in rows if all(w in f"{r['title']} {r['artist']} {r['album']}".casefold() for w in words)]
        rows = [r for r in rows if self.FILTERS.get(filter, self.FILTERS["all"])(r)]
        rows.sort(key=self.SORTS.get(sort, self.SORTS["added"]), reverse=desc)
        offset = max(0, int(offset))
        limit = max(1, min(500, int(limit)))
        return {"total": len(rows), "offset": offset, "limit": limit, "songs": rows[offset:offset + limit]}

    def cover_file(self, sid: int) -> str | None:
        with self._lock:
            r = self.db.execute("SELECT cover FROM songs WHERE id = ?", (sid,)).fetchone()
        return os.path.join(self.dir, "covers", r[0]) if r and r[0] else None

    def delete_many(self, ids: list[int]) -> int:
        """Delete several songs at once (one pass through the codes instead of one per song)."""
        ids = sorted(set(int(i) for i in ids))
        if not ids:
            return 0
        with self._lock:
            db = self.db
            files, gone = [], 0
            for i in range(0, len(ids), CHUNK):
                part = ids[i:i + CHUNK]
                marks = ",".join("?" * len(part))
                files += [r[0] for r in db.execute(f"SELECT cover FROM songs WHERE id IN ({marks})", part) if r[0]]
                gone += db.execute(f"DELETE FROM songs WHERE id IN ({marks})", part).rowcount
                db.execute(f"DELETE FROM h WHERE song IN ({marks})", part)
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.changed += 1
        for name in files:
            try:
                os.remove(os.path.join(self.dir, "covers", name))
            except OSError:
                pass
        return gone

    def delete(self, sid: int) -> bool:
        with self._lock:
            path = self.cover_file(sid)
            db = self.db
            gone = db.execute("DELETE FROM songs WHERE id = ?", (sid,)).rowcount
            # h is ordered by code → deleting per song has to look through everything (~1 s on the Pi with 1 million codes)
            db.execute("DELETE FROM h WHERE song = ?", (sid,))
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.changed += 1
        if path:
            try:
                os.remove(path)
            except OSError:
                pass
        return bool(gone)

    def clear(self):
        with self._lock:
            db = self.db
            db.execute("DELETE FROM h")
            db.execute("DELETE FROM songs")
            db.commit()
            db.execute("VACUUM")
            self.changed += 1
        cdir = os.path.join(self.dir, "covers")
        for name in os.listdir(cdir) if os.path.isdir(cdir) else []:
            try:
                os.remove(os.path.join(cdir, name))
            except OSError:
                pass

    def _track(self, sid: int, position: float):
        from .recognition import Track
        r = self.db.execute("SELECT key, title, artist, album, year, duration, cover, covered FROM songs WHERE id = ?",
                            (sid,)).fetchone()
        cover = None
        if r[6]:
            try:
                with open(os.path.join(self.dir, "covers", r[6]), "rb") as f:
                    cover = f.read()
            except OSError:
                pass
        t = Track(r[1], r[2] or "", r[3] or "", r[4] or "", cover_bytes=cover, key=r[0] or f"lib-{sid}",
                  position=position, duration=float(r[5] or 0.0))
        # share of the song that is learned: parts that repeat (chorus) may otherwise only be known once
        # → the position can then be wrong
        t.lib_coverage = min(1.0, sum(bytes(r[7] or b"")) * BLOCK / t.duration) if t.duration > 0 else 0.0
        return t

    def _stats(self) -> dict:
        db = self.db
        n_songs = db.execute("SELECT count(*) FROM songs").fetchone()[0]
        n_codes = db.execute("SELECT coalesce(sum(codes), 0) FROM songs").fetchone()[0]
        learned = sum(sum(bytes(r[0] or b"")) for r in db.execute("SELECT covered FROM songs"))
        size = sum(os.path.getsize(p) for p in (self.path, self.path + "-wal") if os.path.exists(p))
        return {"songs": n_songs, "codes": int(n_codes), "bytes": size, "learned": float(learned) * BLOCK}
