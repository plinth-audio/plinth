"""Your own record collection from Discogs (for the widget "Discogs collection").

Discogs requires a personal access token for every request (on discogs.com under
Settings → Developers). With it, the stand first asks who the token belongs to (/oauth/identity),
then loads the list of records (100 per request) and after that slowly the covers (at most 1 per second,
Discogs allows 60 requests per minute). Everything is stored and keeps working without a network afterwards;
every 6 hours it syncs again (new records added, removed ones dropped).

Folder (next to recognition.json): `discogs/discogs.json` (token, permissions 600), `discogs/records.json`,
`discogs/covers/<release>.jpg` (at most 480 × 480).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime

API = os.environ.get("PLINTH_DISCOGS_API", "https://api.discogs.com")
AGENT = "Plinth/1.0"
COVER = 480                 # edge length of the stored covers (the display is 480 high)
SYNC_EVERY = 6 * 3600       # s
COVER_SPACING = 1.1         # s between two cover downloads
PAGE = 100


class DiscogsError(Exception):
    pass


@dataclass
class Record:
    id: int                  # Release-ID
    title: str
    artist: str = ""
    year: int = 0
    label: str = ""
    format: str = ""         # e.g. "LP, Album"
    added: float = 0.0       # time.time() when it was added to the collection
    cover_url: str = ""
    has_cover: bool = False  # the cover is in the folder


def _artist(artists: list) -> str:
    out = ""
    for a in artists or []:
        name = re.sub(r"\s\(\d+\)$", "", str(a.get("anv") or a.get("name") or ""))   # "Prince (2)" → "Prince"
        join = str(a.get("join") or "").strip()
        out += name + (f" {join} " if join and join != "," else (", " if join == "," else ""))
    return out.strip().rstrip(",")


def _format(formats: list) -> str:
    if not formats:
        return ""
    f = formats[0]
    parts = [str(f.get("name") or "")] + [str(d) for d in (f.get("descriptions") or [])[:2]]
    return ", ".join(p for p in parts if p)


def _added(s: str) -> float:
    try:
        return datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError):
        return 0.0


def parse_release(item: dict) -> Record | None:
    b = item.get("basic_information") or {}
    try:
        rid = int(b.get("id") or item.get("id"))
    except (TypeError, ValueError):
        return None
    labels = b.get("labels") or []
    cover = str(b.get("cover_image") or "")
    if cover.endswith("spacer.gif"):
        cover = ""
    return Record(rid, str(b.get("title") or ""), _artist(b.get("artists")), int(b.get("year") or 0),
                  re.sub(r"\s\(\d+\)$", "", str(labels[0].get("name") or "")) if labels else "",
                  _format(b.get("formats")), _added(item.get("date_added", "")), cover)


_EDITION = re.compile(r"\b(deluxe|remaster(ed)?|expanded|anniversary|edition|version|bonus|reissue|mono|stereo|"
                      r"special|super|collector'?s?|\d{2,4}(th)?)\b")


def norm(s: str) -> str:
    """For comparing: lowercase, without bracketed additions, " - Single/EP", edition words, punctuation, "the"."""
    import unicodedata
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = re.sub(r"\s[-–]\s(single|ep)$", "", s)
    s = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", s)                 # (Deluxe Edition), [Remastered]
    s = re.sub(r"\s[-–]\s.*(remaster|edition|version|deluxe).*$", "", s)
    s = s.replace("&", " and ")
    s = re.sub(r"[^\w\s]", " ", s)
    s = _EDITION.sub(" ", s)
    s = re.sub(r"\bthe\b", " ", s)
    return " ".join(s.split())


def _artists(s: str) -> set[str]:
    """All names in an artist credit ("A feat. B & C" → {a, b, c, a b c})."""
    whole = norm(s)
    parts = re.split(r"\s(?:feat\.?|ft\.?|featuring|with|x|and|&|,|vs\.?)\s|,\s*|\s&\s",
                     unicodedata_casefold(s))
    out = {whole} | {norm(p) for p in parts}
    out.discard("")
    return out


_VARIOUS = ("various", "various artists", "")


def _from_album(s: str) -> list[str]:
    """"Song (from GTAVI: The Album) - Single" → ["GTAVI: The Album"]. ("aus" is German for "from".)"""
    return re.findall(r"[\(\[]\s*(?:from|aus|taken from)\s+[\"“”']?([^\)\]\"“”]+)", s or "", re.I)


def _squash(s: str) -> str:
    return s.replace(" ", "")


def _same_album(al: str, rt: str, strict: bool = False) -> bool:
    """Same album (both already norm()): equal, one starts with the other, or an abbreviation from
    initial letters ("gtavi album" ↔ "grand theft auto vi album")."""
    if al == rt:
        return True
    if not strict and len(rt) >= 4 and len(al) >= 4 and (al.startswith(rt + " ") or rt.startswith(al + " ")):
        return True
    a, w = _squash(al), rt.split()
    if len(a) < 4 or len(w) < 3:
        return False
    for i in range(len(w)):
        for j in range(i + 2, min(len(w), i + 6) + 1):
            if _squash(" ".join(w[:i] + ["".join(x[0] for x in w[i:j])] + w[j:])) == a:
                return True
    return False


def unicodedata_casefold(s: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKC", s or "").casefold()


class DiscogsCollection(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="discogs")
        self.dir: str | None = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._gen = 0                          # counts up on connect/disconnect → a running sync stops
        self.cfg: dict = {}
        self._records: list[Record] = []
        self.version = 0                       # counts up with every change of the list/covers (for the widget)
        self.syncing = False
        self.progress = ""
        self.error = ""
        self._force = False
        self._index = None                     # (version, {artist: [(album_norm, Record)]})
        self._match_cache: dict = {}

    # ---------- is the song from the collection? ----------
    def match(self, title: str, artist: str, album: str = "") -> Record | None:
        """Record from the collection that has the recognized song: same artist and same album
        (without additions like "Deluxe"/"Remastered"), a single with the song title as record title, a compilation
        ("Various") with the same album title – or, if no album is known, the artist's only
        record. Singles like "Only One (from GTAVI: The Album) - Single" also count for the album."""
        if not self._records or not artist:
            return None
        key = (self.version, title, artist, album)
        if key in self._match_cache:
            return self._match_cache[key]
        if self._index is None or self._index[0] != self.version:
            idx: dict = {}
            various = []
            for r in self.records():
                rt = norm(r.title)
                if norm(r.artist) in _VARIOUS:
                    various.append((rt, r))
                    continue
                for a in _artists(r.artist):
                    idx.setdefault(a, []).append((rt, r))
            self._index = (self.version, idx, various)
            self._match_cache.clear()
        _v, idx, various = self._index
        albums = [a for a in {norm(album)} | {norm(x) for x in _from_album(album) + _from_album(title)} if a]
        ti = norm(title)
        found = None
        cands = [rr for a in _artists(artist) for rr in idx.get(a, [])]
        for rt, r in cands:
            if rt and any(_same_album(al, rt) for al in albums):
                found = r                                       # Album: bester Fall
                break
        if found is None:
            for rt, r in various:          # strict for compilations: "Christmas" ≠ "Christmas Songs"
                if rt and any(_same_album(al, rt, strict=True) for al in albums):
                    found = r                                   # compilation/soundtrack with the same title
                    break
        if found is None and ti:
            found = next((r for rt, r in cands if rt == ti), None)   # single/7″ with the song as its title
        if found is None and not norm(album):
            own = {r.id: r for _rt, r in cands}
            if len(own) == 1:
                found = next(iter(own.values()))                # no album known, only one record by them
        if len(self._match_cache) > 200:
            self._match_cache.clear()
        self._match_cache[key] = found
        return found

    def match_track(self, track) -> Record | None:
        if track is None:
            return None
        return self.match(track.title, track.artist, track.album)

    # ---------- files ----------
    def configure(self, directory: str):
        self.dir = directory
        try:
            with open(os.path.join(directory, "discogs.json"), encoding="utf-8") as f:
                self.cfg = json.load(f)
        except (OSError, ValueError):
            self.cfg = {}
        try:
            with open(os.path.join(directory, "records.json"), encoding="utf-8") as f:
                data = json.load(f)
            fields = set(Record.__dataclass_fields__)
            recs = [Record(**{k: v for k, v in d.items() if k in fields}) for d in data.get("records", [])]
        except (OSError, ValueError, TypeError):
            recs = []
        for r in recs:
            r.has_cover = os.path.exists(self.cover_file(r.id))
        with self._lock:
            self._records = recs
            self.version += 1
        if not self.is_alive():
            self.start()

    def _save_cfg(self):
        os.makedirs(self.dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".discogs-")
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, os.path.join(self.dir, "discogs.json"))

    def _save_records(self, recs: list[Record]):
        os.makedirs(self.dir, exist_ok=True)
        tmp = os.path.join(self.dir, "records.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"records": [{k: v for k, v in asdict(r).items() if k != "has_cover"} for r in recs]},
                      f, ensure_ascii=False)
        os.replace(tmp, os.path.join(self.dir, "records.json"))

    def cover_file(self, rid: int) -> str:
        return os.path.join(self.dir or "", "covers", f"{int(rid)}.jpg")

    # ---------- Netz ----------
    def _get(self, path: str, token: str, raw: bool = False):
        url = path if path.startswith("http") else API + path
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Authorization": f"Discogs token={token}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise DiscogsError("Discogs does not know this token") from e
            if e.code == 403:
                raise DiscogsError("This collection is not public") from e
            if e.code == 404:
                raise DiscogsError("Not found") from e
            if e.code == 429:
                raise DiscogsError("429") from e
            raise DiscogsError(f"Discogs answers with error {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise DiscogsError("Discogs not reachable (internet?)") from e
        return data if raw else json.loads(data)

    # ---------- operation (web) ----------
    def connect(self, token: str) -> dict:
        token = token.strip()
        if not re.fullmatch(r"[A-Za-z0-9]{20,80}", token):
            raise ValueError("That does not look like a Discogs token")
        ident = self._get("/oauth/identity", token)
        user = str(ident.get("username") or "")
        if not user:
            raise DiscogsError("Discogs did not return a user name")
        with self._lock:
            changed = user != self.cfg.get("username")
            self._gen += 1
            self.cfg = {"token": token, "username": user, "last_sync": 0}
        if changed:
            self._wipe()
        self._save_cfg()
        self.error = ""
        self.sync_now()
        return self.info()

    def disconnect(self):
        with self._lock:
            self._gen += 1
            self.cfg = {}
        self._wipe()
        try:
            os.remove(os.path.join(self.dir, "discogs.json"))
        except OSError:
            pass
        self.error, self.progress = "", ""

    def _wipe(self):
        with self._lock:
            self._records = []
            self.version += 1
        if self.dir:
            shutil.rmtree(os.path.join(self.dir, "covers"), ignore_errors=True)
            try:
                os.remove(os.path.join(self.dir, "records.json"))
            except OSError:
                pass

    def sync_now(self):
        self._force = True
        if self.cfg.get("token"):
            self.syncing = True              # the web interface shows "running" right away and polls
        self._wake.set()

    def records(self) -> list[Record]:
        with self._lock:
            return list(self._records)

    def info(self) -> dict:
        recs = self.records()
        return {"connected": bool(self.cfg.get("token")), "username": self.cfg.get("username", ""),
                "records": len(recs), "covers": sum(r.has_cover for r in recs),
                "last_sync": self.cfg.get("last_sync", 0), "syncing": self.syncing, "progress": self.progress,
                "error": self.error}

    # ---------- sync ----------
    def run(self):
        time.sleep(5)                       # let the app start in peace first
        while True:
            token = self.cfg.get("token")
            due = token and (self._force or time.time() - float(self.cfg.get("last_sync") or 0) > SYNC_EVERY)
            missing = token and any(r.cover_url and not r.has_cover for r in self.records())
            if due or missing:
                self._force = False
                gen = self._gen
                self.syncing = True
                try:
                    if due:
                        self._sync_list(token, gen)
                    self._sync_covers(token, gen)
                    self.error = ""
                except DiscogsError as e:
                    if str(e) == "429":
                        self.error = "Discogs is slowing down requests – continuing shortly"
                        self._wake.wait(60)
                    else:
                        self.error = str(e)
                        self._wake.wait(600)         # e.g. no internet: again in 10 min
                    self._wake.clear()
                except Exception as e:  # noqa: BLE001 – the sync must never disturb the app
                    self.error = f"Sync failed: {e}"
                    print(f"Discogs: {e}")
                    self._wake.wait(600)
                    self._wake.clear()
                finally:
                    self.syncing = False
                    self.progress = ""
                continue
            self._wake.wait(600)
            self._wake.clear()

    def _sync_list(self, token: str, gen: int):
        user = urllib.parse.quote(self.cfg["username"])
        recs: dict[int, Record] = {}
        page, pages = 1, 1
        while page <= pages:
            if gen != self._gen:
                return
            self.progress = f"Reading the list (page {page} of {pages})"
            data = self._get(f"/users/{user}/collection/folders/0/releases?per_page={PAGE}&page={page}"
                             f"&sort=added&sort_order=desc", token)
            pages = int((data.get("pagination") or {}).get("pages") or 1)
            for item in data.get("releases") or []:
                r = parse_release(item)
                if r and r.id not in recs:
                    recs[r.id] = r
            page += 1
            time.sleep(1.0)
        if gen != self._gen:
            return
        new = list(recs.values())
        for r in new:
            r.has_cover = os.path.exists(self.cover_file(r.id))
        keep = {f"{r.id}.jpg" for r in new}
        cdir = os.path.join(self.dir, "covers")
        if os.path.isdir(cdir):
            for name in os.listdir(cdir):             # records that are no longer in the collection
                if name not in keep:
                    os.remove(os.path.join(cdir, name))
        with self._lock:
            self._records = new
            self.version += 1
            self.cfg["last_sync"] = time.time()
        self._save_records(new)
        self._save_cfg()
        print(f"Discogs: {len(new)} records in the collection of {self.cfg.get('username')}")

    def _sync_covers(self, token: str, gen: int):
        import pygame
        todo = [r for r in self.records() if r.cover_url and not r.has_cover]
        os.makedirs(os.path.join(self.dir, "covers"), exist_ok=True)
        for i, r in enumerate(todo):
            if gen != self._gen:
                return
            self.progress = f"Loading covers ({i + 1} of {len(todo)})"
            t0 = time.monotonic()
            data = self._get(r.cover_url, token, raw=True)
            try:
                img = pygame.image.load(io.BytesIO(data))
                w, h = img.get_size()
                k = COVER / max(w, h)
                if k < 1:
                    img = pygame.transform.smoothscale(img, (max(1, round(w * k)), max(1, round(h * k))))
                path = self.cover_file(r.id)
                pygame.image.save(img, path + ".tmp.jpg")
                os.replace(path + ".tmp.jpg", path)
            except (pygame.error, OSError, ValueError) as e:
                print(f"Discogs: cover for {r.artist} – {r.title} unusable: {e}")
                r.cover_url = ""
                continue
            r.has_cover = True
            if i % 5 == 4 or i == len(todo) - 1:
                with self._lock:
                    self.version += 1
            time.sleep(max(0.0, COVER_SPACING - (time.monotonic() - t0)))
        with self._lock:
            self.version += 1


COLLECTION = DiscogsCollection()
