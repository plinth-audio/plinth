"""Catalog: install plugins from the internet with one click.

The catalog is built in its own repo plinth-plugins from plugins/<id>/ (tools/catalog.py, workflow "Catalog")
and published as the release "catalog":
    https://github.com/<catalog-repo>/releases/download/catalog/catalog.json
    https://github.com/<catalog-repo>/releases/download/catalog/<id>-<version>.zip
<catalog-repo> is in the file CATALOG of the installed package (release/build.py; default: same
owner as the software + "/plinth-plugins"), otherwise DEFAULT_CATALOG_REPO.
For testing: PLINTH_CATALOG_URL=http://127.0.0.1:PORT/catalog.json.

Installing works exactly like an upload (PluginManager.start_install: check, load packages, trial run).
Before that, the zip file is checked against the checksum in the catalog. Plugins are only added
after a review in the repo (pull request); "official" = by the project itself, otherwise "community".
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .plugins import ID_RE, MAX_UPLOAD, PluginError, PluginManager
from .updater import LOOPBACK, VERSION_DIR, _read, version_key
from .views.base import API_VERSION

TAG = "catalog"
DEFAULT_CATALOG_REPO = "plinth-audio/plinth-plugins"
TIMEOUT = 20
MAX_CATALOG = 1024 * 1024
CACHE_SECONDS = 3600


class CatalogError(Exception):
    """Message users can understand."""


def _safe_url(url: str) -> bool:
    u = urlsplit(url)
    return u.scheme == "https" or (u.scheme == "http" and u.hostname in LOOPBACK)


def default_url() -> str:
    env = os.environ.get("PLINTH_CATALOG_URL")
    if env:
        return env
    repo = _read(os.path.join(VERSION_DIR, "CATALOG")) or DEFAULT_CATALOG_REPO
    return f"https://github.com/{repo}/releases/download/{TAG}/catalog.json"


def _clean_entry(e: dict) -> dict | None:
    """Check one entry. Unusable entries are silently skipped (not the whole catalog)."""
    try:
        pid = str(e["id"])
        url, sha = str(e["url"]), str(e["sha256"]).lower()
        if not ID_RE.match(pid) or not _safe_url(url) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            return None
        size = int(e.get("size") or 0)
        if size <= 0 or size > MAX_UPLOAD:
            return None
        recs = [{"name": str(r.get("name", ""))[:60], "sends_audio": bool(r.get("sends_audio", True))}
                for r in e.get("recognizers") or [] if isinstance(r, dict)]
        return {
            "id": pid,
            "name": str(e.get("name") or pid)[:60],
            "version": str(e.get("version") or "")[:20],
            "description": str(e.get("description") or "")[:300],
            "author": str(e.get("author") or "")[:60],
            "api_version": int(e.get("api_version", 1)),
            "official": bool(e.get("official")),
            "url": url, "sha256": sha, "size": size,
            "views": [str(v)[:60] for v in e.get("views") or []][:20],
            "recognizers": recs[:10],
            "sources": [str(v)[:60] for v in e.get("sources") or []][:10],
            "requirements": [str(r)[:80] for r in e.get("requirements") or []][:30],
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


class Catalog:
    def __init__(self, plugins: PluginManager, url: str | None = None):
        self.plugins = plugins
        self.url = default_url() if url is None else url
        self._lock = threading.Lock()
        self._entries: list[dict] = []
        self._fetched = 0.0
        self.error = ""

    def _get(self, url: str, limit: int) -> bytes:
        if not _safe_url(url):
            raise CatalogError("Unsafe address rejected")
        req = urllib.request.Request(url, headers={"User-Agent": "plinth-catalog"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                data = r.read(limit + 1)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise CatalogError("The catalog is still empty or not published.")
            raise CatalogError(f"GitHub answers with error {e.code}. Please try again later.")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise CatalogError("No connection to the internet or to GitHub.")
        if len(data) > limit:
            raise CatalogError("File is unexpectedly large")
        return data

    def refresh(self, force: bool = False):
        with self._lock:
            if not self.url:
                self.error = "The catalog is only available on the stand (development folder without REPO)."
                return
            if not force and time.time() - self._fetched < CACHE_SECONDS and not self.error:
                return
            try:
                data = json.loads(self._get(self.url, MAX_CATALOG))
                if not isinstance(data, dict) or data.get("format") != 1:
                    raise CatalogError("The catalog has an unknown format – please update the stand.")
                self._entries = [c for c in (_clean_entry(e) for e in data.get("plugins") or []
                                             if isinstance(e, dict)) if c]
                self._fetched, self.error = time.time(), ""
            except (CatalogError, ValueError) as e:
                self.error = str(e) if isinstance(e, CatalogError) else "The catalog is damaged."

    def _status(self, e: dict, installed: dict) -> str:
        if e["api_version"] > API_VERSION:
            return "needs_update"            # stand too old
        have = installed.get(e["id"])
        if have is None:
            return "available"
        if version_key(e["version"]) > version_key(have["version"] or "0.0.0"):
            return "update"
        return "installed"

    def info(self, force: bool = False) -> dict:
        self.refresh(force)
        self.plugins.scan()
        installed = {p["id"]: p for p in self.plugins.info()["plugins"]}
        entries = [{**{k: v for k, v in e.items() if k not in ("url", "sha256")},
                    "status": self._status(e, installed)} for e in self._entries]
        entries.sort(key=lambda e: (not e["official"], e["name"].casefold()))
        return {"available": bool(self.url), "error": self.error, "checked": self._fetched,
                "updates": sum(e["status"] == "update" for e in entries), "plugins": entries}

    def install(self, pid: str) -> dict:
        """Download, compare the checksum, start the installation (then runs in the background like an upload)."""
        self.refresh()
        entry = next((e for e in self._entries if e["id"] == pid), None)
        if entry is None:
            raise CatalogError("This plugin is not (or no longer) in the catalog.")
        if entry["api_version"] > API_VERSION:
            raise CatalogError("This plugin needs a newer version of the stand. Please update first.")
        if self.plugins.job and self.plugins.job["state"] == "running":
            raise CatalogError("A plugin is already being installed – please wait a moment.")
        data = self._get(entry["url"], MAX_UPLOAD)
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise CatalogError("The downloaded file does not match the checksum in the catalog – not installed.")
        try:
            return self.plugins.start_install(f"{entry['id']}-{entry['version']}.zip", data)
        except PluginError as e:
            raise CatalogError(str(e))
