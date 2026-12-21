"""One-click updates from GitHub releases.

A release contains two files (built by release/build.py, uploaded by the GitHub Action):
  plinth-<version>.tar.gz   app/, web/ (prebuilt), launcher.py, VERSION, REPO
  SHA256SUMS                    checksum of the package

How it works (runs in the background, the display keeps running meanwhile):
  1. Check: ask the GitHub API for the newest matching version (beta only when switched on).
  2. Download: package + SHA256SUMS, compare the checksum.
  3. Install: unpack into ROOT/versions/<version>/; Python environment per requirements.txt in
     ROOT/venvs/<hash>/ (reused if nothing changed).
  4. Switch: previous → the old version, current → the new one, "pending" in ROOT/state/update.json,
     the app exits with code 75. The launcher (launcher.py) starts the new version as a trial run
     and goes back automatically if it fails to start.

Only active when the app runs under the launcher (environment variable PLINTH_ROOT). On a Mac in the
development folder the updater only reports its version.

Testing without GitHub: PLINTH_UPDATE_API=http://127.0.0.1:PORT (same format as the GitHub API).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # …/app
VERSION_DIR = os.path.dirname(APP_DIR)                                    # versions/<v> bzw. pi/
RESTART_CODE = 75
MAX_PACKAGE = 100 * 1024 * 1024
CHECK_EVERY = 24 * 3600
TIMEOUT = 20
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def _read(path: str, default: str = "") -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return default


VERSION = _read(os.path.join(VERSION_DIR, "VERSION"), "0.0.0")


def version_key(v: str):
    """"1.2.3" < "1.3.0-beta.1" < "1.3.0". An unknown format sorts at the very bottom."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?", v.strip())
    if not m:
        return (-1, -1, -1, 0, ())
    pre = m.group(4)
    pre_key = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")) if pre else ()
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, pre_key)


class UpdateError(Exception):
    """Message users can understand."""


class Updater:
    def __init__(self, root: str | None = None, api: str | None = None):
        self.root = root if root is not None else os.environ.get("PLINTH_ROOT")
        here = os.path.realpath(VERSION_DIR)
        self.installed = bool(self.root) and os.path.dirname(here) == os.path.realpath(
            os.path.join(self.root, "versions"))
        self.version = VERSION
        self.repo = _read(os.path.join(VERSION_DIR, "REPO"))
        self.api = (api or os.environ.get("PLINTH_UPDATE_API") or "https://api.github.com").rstrip("/")
        self.python = os.environ.get("PLINTH_PYTHON") or "python3"
        self.restart_requested = False
        self._lock = threading.Lock()
        self.job = {"state": "idle", "progress": None, "message": ""}
        self.available: dict | None = None
        self.checked_at: float | None = None
        self.settings = {"beta": False, "auto_check": True}
        if self.installed:
            self.settings.update(self._load_json(self._settings_path()))

    # ---------- files ----------
    def _path(self, *parts) -> str:
        return os.path.join(self.root, *parts)

    def _settings_path(self) -> str:
        return self._path("state", "update-settings.json")

    @staticmethod
    def _load_json(path: str) -> dict:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_json(self, path: str, data: dict):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, path)

    def _link(self, name: str, target: str):
        path = self._path(name)
        tmp = path + ".tmp"
        if os.path.lexists(tmp):
            os.remove(tmp)
        os.symlink(os.path.relpath(target, self.root), tmp)
        os.replace(tmp, path)

    def _previous_version(self) -> str | None:
        if not self.installed:
            return None
        p = self._path("previous")
        if not os.path.exists(p):
            return None
        v = _read(os.path.join(p, "VERSION"))
        return v or None

    # ---------- state for the web interface ----------
    def info(self) -> dict:
        state = self._load_json(self._path("state", "update.json")) if self.installed else {}
        return {
            "version": self.version, "installed": self.installed, "repo": self.repo,
            "previous": self._previous_version(), "settings": dict(self.settings),
            "checked_at": self.checked_at, "available": self.available,
            "job": dict(self.job), "last_result": state.get("last_result"),
            "pending": state.get("pending"),        # trial run in progress (the launcher confirms shortly)
        }

    def update_settings(self, body: dict):
        if not self.installed:
            raise UpdateError("Updates only exist on the stand (not in the development folder)")
        for key in ("beta", "auto_check"):
            if key in body:
                if not isinstance(body[key], bool):
                    raise UpdateError(f"{key}: on/off expected")
                self.settings[key] = body[key]
        self._save_json(self._settings_path(), self.settings)
        if "beta" in body:
            self.available = None

    def dismiss_result(self):
        if not self.installed:
            return
        path = self._path("state", "update.json")
        state = self._load_json(path)
        if state.get("last_result"):
            state["last_result"] = None
            self._save_json(path, state)

    # ---------- Netz ----------
    def _check_url(self, url: str):
        u = urlsplit(url)
        if u.scheme != "https" and not (u.scheme == "http" and u.hostname in LOOPBACK):
            raise UpdateError("Unsafe download address rejected")

    def _get(self, url: str, accept: str = "application/vnd.github+json") -> bytes:
        self._check_url(url)
        req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "plinth-updater"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read(MAX_PACKAGE + 1)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise UpdateError(f"No releases found for \"{self.repo}\"")
            if e.code == 403:
                raise UpdateError("GitHub does not allow any requests right now. Please try again later.")
            raise UpdateError(f"GitHub answers with error {e.code}")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise UpdateError("No connection to the internet or to GitHub")

    def _download(self, url: str, dest: str, size: int):
        self._check_url(url)
        req = urllib.request.Request(url, headers={"Accept": "application/octet-stream",
                                                   "User-Agent": "plinth-updater"})
        done = 0
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r, open(dest, "wb") as f:
                while chunk := r.read(64 * 1024):
                    done += len(chunk)
                    if done > MAX_PACKAGE:
                        raise UpdateError("Package is unexpectedly large")
                    f.write(chunk)
                    if size:
                        self.job["progress"] = min(done / size, 1.0)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise UpdateError(f"Download aborted ({e.__class__.__name__})")

    # ---------- check ----------
    def check(self) -> dict | None:
        if not self.installed:
            raise UpdateError("Updates only exist on the stand (not in the development folder)")
        if not self.repo:
            raise UpdateError("This version does not know where updates come from (REPO missing)")
        data = json.loads(self._get(f"{self.api}/repos/{self.repo}/releases?per_page=20"))
        best = None
        for rel in data if isinstance(data, list) else []:
            if rel.get("draft") or (rel.get("prerelease") and not self.settings["beta"]):
                continue
            ver = str(rel.get("tag_name", "")).lstrip("v")
            assets = {a.get("name"): a for a in rel.get("assets", [])}
            pkg = assets.get(f"plinth-{ver}.tar.gz")
            if not pkg or "SHA256SUMS" not in assets:
                continue
            if best is None or version_key(ver) > version_key(best["version"]):
                best = {"version": ver, "name": rel.get("name") or ver, "notes": rel.get("body") or "",
                        "published": rel.get("published_at"), "prerelease": bool(rel.get("prerelease")),
                        "url": pkg.get("browser_download_url"), "size": pkg.get("size") or 0,
                        "sums_url": assets["SHA256SUMS"].get("browser_download_url")}
        self.checked_at = time.time()
        last = self._load_json(self._path("state", "update.json")).get("last_result") or {}
        if best and not last.get("ok", True) and last.get("to") == best["version"]:
            best["failed_before"] = True          # don't advertise again, but another attempt is possible
        self.available = best if best and version_key(best["version"]) > version_key(self.version) else None
        return self.available

    def start_check(self):
        self._run("checking", "Looking for updates …", self.check)

    # ---------- install ----------
    def start_install(self, version: str):
        if not self.installed:
            raise UpdateError("Updates only exist on the stand (not in the development folder)")
        if not self.available or self.available["version"] != version:
            raise UpdateError("This version is not (or no longer) available. Please look for updates again.")
        self._run("downloading", f"Downloading version {version} …", self._install, dict(self.available))

    def start_rollback(self):
        prev = self._previous_version()
        if not prev:
            raise UpdateError("No previous version available")
        self._run("restarting", f"Switching back to {prev} …", self._switch, prev, True)

    def _run(self, state: str, message: str, fn, *args):
        with self._lock:
            if self.job["state"] not in ("idle", "error"):
                raise UpdateError("Another action is already running")
            self.job = {"state": state, "progress": None, "message": message}

        def work():
            try:
                fn(*args)
                if self.job["state"] != "restarting":
                    self.job = {"state": "idle", "progress": None, "message": ""}
            except UpdateError as e:
                self.job = {"state": "error", "progress": None, "message": str(e)}
            except Exception as e:  # noqa: BLE001 – errors belong in the interface, not in a crash
                self.job = {"state": "error", "progress": None, "message": f"Unexpected error: {e}"}
        threading.Thread(target=work, daemon=True, name="update").start()

    def _install(self, rel: dict):
        ver = rel["version"]
        if not re.fullmatch(r"[0-9A-Za-z.\-]+", ver):
            raise UpdateError("Invalid version number")
        os.makedirs(self._path("downloads"), exist_ok=True)
        pkg = self._path("downloads", f"plinth-{ver}.tar.gz")
        try:
            # download and check
            sums = self._get(rel["sums_url"], "application/octet-stream").decode("utf-8", "replace")
            expected = None
            for line in sums.splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1].lstrip("*") == os.path.basename(pkg):
                    expected = parts[0].lower()
            if not expected:
                raise UpdateError("Checksum missing in the release")
            self._download(rel["url"], pkg, rel.get("size") or 0)
            self.job = {"state": "installing", "progress": None, "message": "Checking the package …"}
            h = hashlib.sha256()
            with open(pkg, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            if h.hexdigest() != expected:
                raise UpdateError("Checksum does not match – package damaged. Please try again.")

            # unpack
            self.job["message"] = "Unpacking …"
            target = self._path("versions", ver)
            tmp = self._path("versions", f".new-{ver}")
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp)
            self._extract(pkg, tmp)
            if _read(os.path.join(tmp, "VERSION")) != ver:
                raise UpdateError("Package does not match the version")

            # Python environment
            self.job["message"] = "Setting up the Python environment (can take a few minutes) …"
            venv = self._ensure_venv(os.path.join(tmp, "app", "requirements.txt"))
            os.symlink(os.path.relpath(venv, tmp), os.path.join(tmp, "venv"))

            if os.path.realpath(target) == os.path.realpath(self._path("current")):
                raise UpdateError("This version is already running")
            shutil.rmtree(target, ignore_errors=True)
            os.replace(tmp, target)
        finally:
            if os.path.exists(pkg):
                os.remove(pkg)
            shutil.rmtree(self._path("versions", f".new-{ver}"), ignore_errors=True)
        self._switch(ver, False)

    def _extract(self, pkg: str, dest: str):
        """Unpack safely (Python 3.11 on the Pi does not know tarfile filters yet): only regular files and
        folders, no absolute paths, no "..", no links. The top folder in the package is removed."""
        try:
            with tarfile.open(pkg, "r:gz") as tar:
                for m in tar.getmembers():
                    parts = m.name.split("/")
                    rel = parts[1:]
                    if not rel or rel == [""]:
                        continue
                    if m.name.startswith("/") or ".." in parts or not (m.isfile() or m.isdir()):
                        raise UpdateError(f"Package contains a forbidden entry: {m.name}")
                    path = os.path.join(dest, *rel)
                    if m.isdir():
                        os.makedirs(path, exist_ok=True)
                        continue
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    src = tar.extractfile(m)
                    with open(path, "wb") as f:
                        shutil.copyfileobj(src, f)
                    os.chmod(path, 0o755 if m.mode & 0o111 else 0o644)
        except (tarfile.TarError, OSError) as e:
            raise UpdateError(f"Package not readable ({e})")

    def _ensure_venv(self, requirements: str) -> str:
        with open(requirements, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()[:16]
        venv = self._path("venvs", digest)
        if os.path.exists(os.path.join(venv, "bin", "python")):
            return venv
        tmp = self._path("venvs", f".new-{digest}")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(self._path("venvs"), exist_ok=True)
        try:
            for cmd in ([self.python, "-m", "venv", tmp],
                        [os.path.join(tmp, "bin", "python"), "-m", "pip", "install", "--disable-pip-version-check",
                         "-q", "-r", requirements]):
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
                if r.returncode != 0:
                    print(f"Update: {' '.join(cmd)} failed:\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
                    raise UpdateError("Python packages could not be installed (internet? details in the log)")
        except subprocess.TimeoutExpired:
            raise UpdateError("Installing the Python packages takes too long")
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        os.replace(tmp, venv)
        return venv

    def _switch(self, ver: str, rollback: bool):
        """current → ver, previous → the old version, register the trial run, let the app restart."""
        target = self._path("versions", ver)
        if not os.path.isdir(target):
            raise UpdateError(f"Version {ver} is not installed")
        old = os.path.realpath(self._path("current"))
        path = self._path("state", "update.json")
        state = self._load_json(path)
        prev = self._path("previous")
        prev_before = os.path.basename(os.path.realpath(prev)) if os.path.exists(prev) else None
        state["pending"] = {"from": self.version, "to": ver, "rollback": rollback, "at": time.time(),
                            "previous": prev_before}
        state["last_result"] = None
        self._save_json(path, state)
        self._link("previous", old)
        self._link("current", target)
        self.job = {"state": "restarting", "progress": None, "message": f"Starting version {ver} …"}
        print(f"Update: switching to {ver}, restarting")
        time.sleep(0.5)                       # let the answer to the interface go out first
        self.restart_requested = True

    # ---------- automatic checks ----------
    def start_background(self):
        if not self.installed:
            return

        def loop():
            time.sleep(120)                   # leave it alone for a while after starting
            while True:
                if self.settings["auto_check"] and self.job["state"] in ("idle", "error"):
                    try:
                        self.check()
                    except UpdateError as e:
                        print(f"Update check: {e}")
                time.sleep(CHECK_EVERY)
        threading.Thread(target=loop, daemon=True, name="update-check").start()


def health_ok():
    """Tell the launcher: this version runs (ends the trial run)."""
    path = os.environ.get("PLINTH_HEALTH_FILE")
    if path:
        try:
            with open(path, "w") as f:
                f.write(f"{VERSION} {time.time():.0f}\n")
        except OSError as e:
            print(f"Health report not written: {e}", file=sys.stderr)
