"""Plugins: install (upload), check, load, switch on/off, remove.

A plugin is a folder with a manifest `plugin.json` and Python files:

    puls/
      plugin.json     {"id": "pulse", "name": "Pulse", "version": "1.0.0", "api_version": 1,
                       "author": "…", "description": "…"}
      pulse.py        contains one or more View classes (see docs/extend/widgets.md)
      helper.py       more modules; among each other: from . import helper
      requirements.txt  (optional) additional Python packages, see plugin_deps.py

Installed plugins live in ~/.config/plinth/plugins/<id>/ (separate from the program, they survive
updates). Uploading works as a .zip (folder at the top, plugin.json inside) or as a single .py file – then
the manifest is generated from the view.

Before installing, every plugin is checked in a separate process (`python -m plinth.plugins
check FOLDER`): load it, create every view and let it draw a few frames. If it crashes, hangs
or the API version does not match, it is not installed.

For tinkerers:
    python -m plinth.plugins check FOLDER     check like when uploading
    python -m plinth.plugins pack FOLDER      → FOLDER.zip for uploading
"""
from __future__ import annotations

import importlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import types
import zipfile
from dataclasses import dataclass, field

from . import i18n, plugin_deps
from .surfaces import solid
from .plugin_deps import DepsError

DEFAULT_DIR = os.environ.get("PLINTH_PLUGINS", os.path.expanduser("~/.config/plinth/plugins"))
MANIFEST = "plugin.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
MAX_UPLOAD = 2 * 1024 * 1024
MAX_UNPACKED = 10 * 1024 * 1024
MAX_FILES = 200
CHECK_TIMEOUT = 60                    # Zero 2: importing pygame + numpy alone takes a few seconds
PKG_ROOT = "plinth_plugins"


class PluginError(Exception):
    """Message users can understand; detail = technical text for tinkerers."""

    def __init__(self, msg: str, detail: str = ""):
        super().__init__(msg)
        self.detail = detail


@dataclass
class Plugin:
    id: str
    name: str
    version: str = ""
    description: str = ""
    author: str = ""
    api_version: int = 1
    path: str = ""
    enabled: bool = True
    effects: list[dict] = field(default_factory=list)   # [{"type", "name"}], after loading
    recognizers: list[dict] = field(default_factory=list)   # [{"id", "name"}] recognition services
    sources: list[dict] = field(default_factory=list)       # [{"id", "name"}] title sources (tracksource.py)
    error: str = ""
    # extra packages: state none | ok | missing | installing | error
    deps: dict = field(default_factory=lambda: {"state": "none", "message": "", "packages": [], "requirements": []})

    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in ("id", "name", "version", "description", "author", "api_version",
                                              "enabled", "effects", "recognizers", "sources", "error", "deps")}


def _clean_manifest(data: dict, fallback_id: str | None = None) -> dict:
    from .views.base import API_VERSION
    if not isinstance(data, dict):
        raise PluginError("plugin.json is not a JSON object")
    pid = str(data.get("id") or fallback_id or "").strip().lower()
    if not ID_RE.match(pid):
        raise PluginError("Invalid id in plugin.json (a–z, 0–9, - and _, at most 40 characters)")
    try:
        api = int(data.get("api_version", 1))
    except (TypeError, ValueError):
        raise PluginError("api_version must be a number")
    if api > API_VERSION:
        raise PluginError(f"This plugin needs a newer version of the stand "
                          f"(interface {api}, available {API_VERSION}). Please update first.")
    return {
        "id": pid,
        "name": str(data.get("name") or pid)[:60],
        "version": str(data.get("version") or "")[:20],
        "description": str(data.get("description") or "")[:300],
        "author": str(data.get("author") or "")[:60],
        "api_version": api,
    }


# ---------- loading (in the app process and in the check) ----------
def import_plugin(path: str, pid: str, deps: str | None = None):
    """Import all modules of the plugin as package plinth_plugins.<id> (fresh, also when reloading).
    deps: folder with its extra packages. Returns: list of the View, Recognizer and TrackSource classes.
    Errors are passed on."""
    from .recognition import recognizers_in
    from .tracksource import sources_in
    if deps:
        plugin_deps.add_to_path(deps)
    from .views.loader import _views_in
    if PKG_ROOT not in sys.modules:
        root = types.ModuleType(PKG_ROOT)
        root.__path__ = []
        sys.modules[PKG_ROOT] = root
    pkgname = f"{PKG_ROOT}.{pid.replace('-', '_')}"
    for name in [n for n in sys.modules if n == pkgname or n.startswith(pkgname + ".")]:
        del sys.modules[name]
    pkg = types.ModuleType(pkgname)
    pkg.__path__ = [path]
    pkg.__package__ = pkgname
    sys.modules[pkgname] = pkg
    importlib.invalidate_caches()
    classes = []
    for fname in sorted(os.listdir(path)):
        if fname.endswith(".py") and not fname.startswith("_"):
            module = importlib.import_module(f"{pkgname}.{fname[:-3]}")
            classes += _views_in(module) + recognizers_in(module) + sources_in(module)
    return classes


def _split(classes):
    """→ (views, recognition services, title sources)"""
    from .recognition import Recognizer
    from .tracksource import TrackSource
    rec = [c for c in classes if issubclass(c, Recognizer)]
    src = [c for c in classes if issubclass(c, TrackSource)]
    return [c for c in classes if c not in rec and c not in src], rec, src


class PluginManager:
    def __init__(self, directory: str = DEFAULT_DIR, safe_mode: bool = False):
        self.dir = directory
        self.safe_mode = safe_mode
        self.plugins: dict[str, Plugin] = {}
        self.recognizers: list = []                    # Recognizer classes from plugins (after load_views)
        self.sources: list = []                        # TrackSource classes from plugins (after load_views)
        self.reload_requested: dict | None = None     # {"added": [...], "removed": [...]} for the display thread
        self._lock = threading.Lock()
        self._pip_lock = threading.Lock()              # only one package installation at a time (RAM on the Zero)
        self.job: dict | None = None                   # running/last installation (upload)
        self._deps_state: dict[str, dict] = {}         # id → {"state": "installing"|"error", "message", "detail"}
        self._repairing = False

    # ---------- state ----------
    def _state_path(self) -> str:
        return os.path.join(self.dir, ".state.json")

    def _disabled(self) -> set[str]:
        try:
            with open(self._state_path(), encoding="utf-8") as f:
                return set(json.load(f).get("disabled", []))
        except (OSError, ValueError):
            return set()

    def _save_disabled(self, disabled: set[str]):
        os.makedirs(self.dir, exist_ok=True)
        with open(self._state_path() + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"disabled": sorted(disabled)}, f)
        os.replace(self._state_path() + ".tmp", self._state_path())

    def scan(self) -> dict[str, Plugin]:
        """Read the installed plugins from disk (without loading them)."""
        found = {}
        disabled = self._disabled()
        if os.path.isdir(self.dir):
            for name in sorted(os.listdir(self.dir)):
                path = os.path.join(self.dir, name)
                if name.startswith(".") or not os.path.isdir(path):
                    continue
                try:
                    with open(os.path.join(path, MANIFEST), encoding="utf-8") as f:
                        meta = _clean_manifest(json.load(f), name)
                    p = Plugin(**meta, path=path, enabled=meta["id"] not in disabled)
                except (OSError, ValueError, PluginError) as e:
                    p = Plugin(id=name, name=name, path=path, enabled=False, error=f"Manifest unreadable: {e}")
                old = self.plugins.get(p.id)
                if old and old.path == p.path:
                    p.effects, p.recognizers, p.sources = old.effects, old.recognizers, old.sources
                p.deps = self._deps_info(p)
                found[p.id] = p
        self.plugins = found
        return found

    def _deps_info(self, p: Plugin) -> dict:
        st = plugin_deps.status(self.dir, p.id, p.path)
        info = {"state": "none", "message": "", "detail": "", "packages": st["packages"],
                "requirements": st["requirements"]}
        if st["error"]:
            info.update(state="error", message=st["error"])
        elif st["needed"]:
            info["state"] = "ok" if st["ok"] else "missing"
        transient = self._deps_state.get(p.id)
        if transient and info["state"] != "ok":
            info.update(transient)
        return info

    def load_views(self, log=print) -> list:
        """Load the views of all enabled plugins. Errors are kept per plugin."""
        self.scan()
        self.recognizers, self.sources = [], []
        if self.safe_mode:
            log("Safe mode: plugins are not loaded")
            return []
        out = []
        for p in self.plugins.values():
            if not p.enabled or p.error.startswith("Manifest unreadable"):
                continue              # known effects of a disabled plugin stay for display
            if p.deps["state"] in ("missing", "installing", "error"):
                if p.deps["state"] == "missing":
                    log(f"Plugin \"{p.id}\": packages missing or no longer matching – installing them")
                continue              # packages missing (e.g. after an update): repair_deps() takes care of it
            p.effects, p.recognizers, p.sources = [], [], []
            try:
                deps = plugin_deps.deps_path(self.dir, p.id) if p.deps["state"] == "ok" else None
                classes, recs, srcs = _split(import_plugin(p.path, p.id, deps))
                i18n.add_catalog(os.path.join(p.path, "locales"))   # optional translations of the plugin
                p.error = ""
            except Exception:  # noqa: BLE001 – foreign code must not stop the app
                p.error = traceback.format_exc(limit=3).strip().splitlines()[-1]
                log(f"Plugin \"{p.id}\" not loaded:\n{traceback.format_exc(limit=3)}")
                continue
            p.effects = [{"type": c.id, "name": c.name or c.id} for c in classes]
            p.recognizers = [{"id": c.id, "name": c.name or c.id} for c in recs]
            p.sources = [{"id": c.id, "name": c.name or c.id} for c in srcs]
            out += classes
            self.recognizers += recs
            self.sources += srcs
            log(f"Plugin loaded: {p.name} {p.version} ({', '.join(c.id for c in classes + recs + srcs) or 'empty'})")
        if any(p.enabled and p.deps["state"] == "missing" for p in self.plugins.values()):
            self.repair_deps(log)
        return out

    # ---------- install missing packages (after an app update, after errors) ----------
    def repair_deps(self, log=print, only: str | None = None):
        """In the background, install for all enabled plugins with missing packages."""
        if only:
            self._deps_state.pop(only, None)
        if self._repairing:
            return
        self._repairing = True

        def work():
            try:
                for p in list(self.plugins.values()):
                    if not p.enabled or (only and p.id != only):
                        continue
                    if self._deps_info(p)["state"] != "missing":
                        continue
                    self._deps_state[p.id] = {"state": "installing", "message": "Installing packages …"}
                    self.scan()
                    try:
                        with self._pip_lock:
                            pins = plugin_deps.install(
                                p.path, plugin_deps.deps_path(self.dir, p.id),
                                lambda m, pid=p.id: self._deps_state.__setitem__(pid, {"state": "installing", "message": m}))
                        plugin_deps.commit(self.dir, p.id, None, p.path, pins)
                        self._deps_state.pop(p.id, None)
                        log(f"Plugin \"{p.id}\": packages installed ({', '.join(pins) or 'none needed'})")
                        with self._lock:
                            self._request_reload([], [])
                    except (DepsError, OSError) as e:
                        self._deps_state[p.id] = {"state": "error", "message": str(e),
                                                  "detail": getattr(e, "detail", "")}
                        log(f"Plugin \"{p.id}\": packages not installed: {e}")
            finally:
                self._repairing = False
                self.scan()

        threading.Thread(target=work, daemon=True, name="plugin-deps").start()

    def info(self) -> dict:
        from .views.base import API_VERSION
        return {"safe_mode": self.safe_mode, "safe_reason": os.environ.get("PLINTH_SAFE_REASON", ""),
                "api_version": API_VERSION, "job": self.job,
                "plugins": [p.to_json() for p in self.plugins.values()]}

    # ---------- installing ----------
    def start_install(self, filename: str, data: bytes) -> dict:
        """Start the installation in the background (downloading packages can take minutes). Progress in self.job."""
        with self._lock:
            if self.job and self.job["state"] == "running":
                raise PluginError("A plugin is already being installed – please wait a moment")
            self.job = {"id": secrets.token_hex(4), "state": "running", "filename": filename,
                        "step": "Checking …", "result": None, "error": "", "detail": "", "started": time.time()}
            job = self.job

        def work():
            try:
                job["result"] = self.install(filename, data, lambda m: job.__setitem__("step", m))
                job["state"] = "done"
            except PluginError as e:
                job.update(state="error", error=str(e), detail=e.detail)
            except Exception as e:  # noqa: BLE001
                job.update(state="error", error=f"Unexpected error: {e}", detail=traceback.format_exc(limit=5))
            job["step"] = ""

        threading.Thread(target=work, daemon=True, name="plugin-install").start()
        return job

    def install(self, filename: str, data: bytes, progress=lambda msg: None) -> dict:
        """Check and install an uploaded file. Returns: {"plugin": …, "replaced": bool, "added": [types]}"""
        if len(data) > MAX_UPLOAD:
            raise PluginError(f"File is too large (at most {MAX_UPLOAD // 1024 // 1024} MB)")
        os.makedirs(self.dir, exist_ok=True)
        tok = secrets.token_hex(4)
        stage = os.path.join(self.dir, f".incoming-{tok}")
        staged_deps = os.path.join(self.dir, plugin_deps.DEPS, f".incoming-{tok}")
        os.makedirs(stage)
        try:
            lower = filename.lower()
            if lower.endswith(".zip"):
                self._unzip(data, stage)
            elif lower.endswith(".py"):
                stem = re.sub(r"[^a-z0-9_]", "_", os.path.basename(lower)[:-3]).strip("_") or "view"
                with open(os.path.join(stage, f"{stem}.py"), "wb") as f:
                    f.write(data)
            else:
                raise PluginError("Please upload a .zip or .py file")

            manifest = None
            if os.path.exists(os.path.join(stage, MANIFEST)):
                try:
                    with open(os.path.join(stage, MANIFEST), encoding="utf-8") as f:
                        manifest = _clean_manifest(json.load(f))
                except ValueError as e:
                    raise PluginError(f"plugin.json is not valid JSON ({e})")

            pins = []
            try:
                if plugin_deps.read_requirements(stage):
                    with self._pip_lock:
                        pins = plugin_deps.install(stage, staged_deps, progress)
            except DepsError as e:
                raise PluginError(f"Not installed: {e}", e.detail)
            progress("Trying out the plugin …")
            report = check_in_subprocess(stage, staged_deps if pins else None)
            if not report.get("ok"):
                raise PluginError(report.get("message") or "The plugin does not work", report.get("detail", ""))
            effects, recs, srcs = report["effects"], report.get("recognizers", []), report.get("sources", [])
            if not effects and not recs and not srcs:
                raise PluginError("Nothing found: no view (subclass of View), no recognition service "
                                  "(subclass of Recognizer) and no title source (subclass of TrackSource), each with an id")

            if manifest is None:          # single .py: manifest from the first view
                first = effects[0] if effects else {"type": (recs + srcs)[0]["id"], "name": (recs + srcs)[0]["name"]}
                manifest = _clean_manifest({"id": first["type"], "name": first["name"], "version": "",
                                            "description": "Uploaded view" if effects else "Recognition service" if recs else "Title source"})
                with open(os.path.join(stage, MANIFEST), "w", encoding="utf-8") as f:
                    json.dump({**manifest, "api_version": manifest["api_version"]}, f, ensure_ascii=False, indent=2)

            with self._lock:
                target = os.path.join(self.dir, manifest["id"])
                replaced = os.path.isdir(target)
                old_types = {e["type"] for e in self.plugins[manifest["id"]].effects} if manifest["id"] in self.plugins else set()
                if replaced:
                    shutil.rmtree(target)
                os.replace(stage, target)
                plugin_deps.commit(self.dir, manifest["id"], staged_deps if pins else None, target, pins)
                self._deps_state.pop(manifest["id"], None)
                self.scan()
                self.plugins[manifest["id"]].effects = [{"type": e["type"], "name": e["name"]} for e in effects]
                self.plugins[manifest["id"]].recognizers = recs
                self.plugins[manifest["id"]].sources = srcs
                disabled = self._disabled() - {manifest["id"]}
                self._save_disabled(disabled)
                new_types = [e["type"] for e in effects]
                added = [t for t in new_types if t not in old_types]
                self._request_reload(added, [t for t in old_types if t not in new_types])
            return {"plugin": manifest, "replaced": replaced, "effects": effects, "recognizers": recs, "sources": srcs,
                    "slow": report.get("slow", []), "added": added, "packages": pins}
        finally:
            shutil.rmtree(stage, ignore_errors=True)
            shutil.rmtree(staged_deps, ignore_errors=True)

    def _unzip(self, data: bytes, dest: str):
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise PluginError("The .zip file is damaged")
        members = [m for m in zf.infolist() if not m.filename.startswith("__MACOSX/")
                   and not os.path.basename(m.filename.rstrip("/")).startswith("._")
                   and os.path.basename(m.filename) != ".DS_Store"]
        if len(members) > MAX_FILES:
            raise PluginError(f"Too many files (at most {MAX_FILES})")
        if sum(m.file_size for m in members) > MAX_UNPACKED:
            raise PluginError("Too large when unpacked (at most 10 MB)")
        for m in members:             # before anything else: nothing outside the target folder
            parts = m.filename.replace("\\", "/").split("/")
            if m.filename.startswith(("/", "\\")) or ".." in parts or (m.external_attr >> 16) & 0o170000 == 0o120000:
                raise PluginError(f"Forbidden entry in the archive: {m.filename}")
        names = [m.filename for m in members]
        # a common top folder (e.g. pulse/plugin.json) is removed
        tops = {n.split("/", 1)[0] for n in names}
        strip = len(tops) == 1 and all("/" in n for n in names) and MANIFEST not in names
        for m in members:
            parts = m.filename.replace("\\", "/").split("/")
            if strip:
                parts = parts[1:]
            parts = [p for p in parts if p]
            if not parts:
                continue
            path = os.path.join(dest, *parts)
            if m.is_dir():
                os.makedirs(path, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with zf.open(m) as src, open(path, "wb") as out:
                shutil.copyfileobj(src, out)

    # ---------- changing ----------
    def set_enabled(self, pid: str, enabled: bool):
        with self._lock:
            p = self._get(pid)
            disabled = self._disabled()
            (disabled.discard if enabled else disabled.add)(pid)
            self._save_disabled(disabled)
            p.enabled = enabled
            # views stay (greyed out) and are back when switching on again
            self._request_reload([], [])

    def remove(self, pid: str):
        with self._lock:
            p = self._get(pid)
            types_ = [e["type"] for e in p.effects]
            shutil.rmtree(p.path, ignore_errors=True)
            plugin_deps.remove(self.dir, pid)
            self._deps_state.pop(pid, None)
            self._save_disabled(self._disabled() - {pid})
            self._request_reload([], types_)

    def take_reload(self) -> dict | None:
        """For the display thread: fetch the open job (or None)."""
        with self._lock:
            change, self.reload_requested = self.reload_requested, None
            return change

    def _request_reload(self, added: list, removed: list):
        """Job for the display thread; a job not fetched yet is merged."""
        prev = self.reload_requested or {"added": [], "removed": []}
        add = [t for t in prev["added"] if t not in removed] + [t for t in added if t not in prev["added"]]
        rem = [t for t in prev["removed"] if t not in added] + [t for t in removed if t not in prev["removed"]]
        self.reload_requested = {"added": add, "removed": rem}

    def _get(self, pid: str) -> Plugin:
        if pid not in self.plugins:
            raise KeyError(f"Plugin \"{pid}\" is not installed")
        return self.plugins[pid]


# ---------- check (runs in its own process) ----------
def check_in_subprocess(path: str, deps: str | None = None) -> dict:
    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1",
               PYTHONPATH=app_dir + os.pathsep + os.environ.get("PYTHONPATH", ""))
    try:
        r = subprocess.run([sys.executable, "-m", "plinth.plugins", "check", "--json", path]
                           + (["--deps", deps] if deps else []),
                           capture_output=True, text=True, timeout=CHECK_TIMEOUT, env=env, cwd=app_dir)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": f"Not installed: the plugin hangs (no answer after {CHECK_TIMEOUT} s)."}
    for line in reversed(r.stdout.splitlines()):
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                break
    return {"ok": False, "message": "The plugin aborted the check (crash)",
            "detail": (r.stderr or r.stdout)[-2000:]}


def check(path: str, deps: str | None = None) -> dict:
    """In its own process: load, create every view and let it draw."""
    import numpy as np
    import pygame

    from .analysis import Frame
    from .palettes import PALETTES
    from .views.base import ViewContext

    try:
        pid = "check_" + secrets.token_hex(3)
        classes, recs, srcs = _split(import_plugin(path, pid, deps))
    except ModuleNotFoundError as e:
        return {"ok": False, "message": f"Not installed: the package \"{e.name}\" is missing. "
                                        f"Please add it to the plugin's requirements.txt.",
                "detail": traceback.format_exc(limit=4)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"Not installed: the file contains an error ({e.__class__.__name__}: {e}).",
                "detail": traceback.format_exc(limit=4)}
    pygame.init()
    pygame.display.set_mode((1, 1))
    surf = solid((1920, 480))
    from .recognition import Track
    effects, slow, recognizers, sources = [], [], [], []
    rng = np.random.default_rng(1)
    cover = solid((480, 480))
    cover.fill((180, 60, 90))
    demo_track = Track("Sample", "Check", "Album", cover=cover, colors=PALETTES[1], since=time.time())
    for cls in classes:
        try:
            for s in cls.settings_schema:
                s.validate(s.default)
            ctx = ViewContext((1920, 480), PALETTES[0], 64, 48000, {s.key: s.default for s in cls.settings_schema})
            view = cls(ctx)
            view.activate()
            t0 = time.perf_counter()
            for i in range(10):
                bands = rng.random(64).astype(np.float32)
                frame = Frame(bands=bands, peaks=bands, level_db=-30.0, silent=False, no_signal=False,
                              samples=rng.standard_normal(4096).astype(np.float32) * 0.1,
                              channel_db=np.array([-30.0, -32.0]), track=demo_track if i % 2 else None)
                view.draw(surf, frame, 1 / 30)
            ms = (time.perf_counter() - t0) / 10 * 1000
            if ms > 15:                  # on a Mac; the Zero 2 is about 5–10 × slower
                slow.append({"type": cls.id, "ms": round(ms, 1)})
            effects.append({"type": cls.id, "name": cls.name or cls.id})
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"Not installed: the view \"{cls.name or cls.id}\" crashes while drawing ({e.__class__.__name__}: {e}).",
                    "detail": traceback.format_exc(limit=4)}
    for cls in recs:
        try:
            for s in cls.settings_schema:
                s.validate(s.default)
            rec = cls({s.key: s.default for s in cls.settings_schema})   # must not send anything to the network
            rec.close()
            recognizers.append({"id": cls.id, "name": cls.name or cls.id, "sends_audio": bool(cls.sends_audio)})
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"Not installed: the recognition service \"{cls.name or cls.id}\" does not start ({e.__class__.__name__}: {e}).",
                    "detail": traceback.format_exc(limit=4)}
    for cls in srcs:
        try:
            for s in cls.settings_schema:
                s.validate(s.default)
            cls({s.key: s.default for s in cls.settings_schema}).close()   # must not use the network yet
            sources.append({"id": cls.id, "name": cls.name or cls.id})
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "message": f"Not installed: the title source \"{cls.name or cls.id}\" does not start ({e.__class__.__name__}: {e}).",
                    "detail": traceback.format_exc(limit=4)}
    return {"ok": True, "effects": effects, "recognizers": recognizers, "sources": sources, "slow": slow}


def pack(src: str, out: str | None = None) -> str:
    src = os.path.abspath(src.rstrip("/"))
    with open(os.path.join(src, MANIFEST), encoding="utf-8") as f:
        meta = _clean_manifest(json.load(f))
    out = out or os.path.join(os.getcwd(), f"{meta['id']}-{meta['version']}.zip" if meta["version"] else f"{meta['id']}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            for name in files:
                if name.endswith(".pyc") or name == ".DS_Store":
                    continue
                path = os.path.join(base, name)
                zf.write(path, os.path.join(meta["id"], os.path.relpath(path, src)))
    return out


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="python -m plinth.plugins")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="Check a plugin like when uploading")
    c.add_argument("path")
    c.add_argument("--json", action="store_true")
    c.add_argument("--deps", help="Folder with already installed extra packages (otherwise requirements.txt "
                                  "is installed into a temporary folder)")
    k = sub.add_parser("pack", help="Pack a folder as a .zip for uploading")
    k.add_argument("path")
    k.add_argument("out", nargs="?")
    a = p.parse_args(argv)
    if a.cmd == "pack":
        print(pack(a.path, a.out))
        return
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    path, deps, tmp = os.path.abspath(a.path), a.deps, None
    if not deps and not a.json and os.path.isdir(path):
        try:
            if plugin_deps.read_requirements(path):
                tmp = tempfile.mkdtemp(prefix="plinth-deps-")
                deps = os.path.join(tmp, "deps")
                pins = plugin_deps.install(path, deps, lambda m: print(m, flush=True))
                print("Packages: " + (", ".join(pins) or "all present already"))
        except DepsError as e:
            print(f"ERROR: {e}\n{e.detail}")
            sys.exit(1)
    try:
        result = check(path, deps)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    if a.json:
        print(json.dumps(result, ensure_ascii=False))
    elif result["ok"]:
        print("OK: " + ", ".join([f"{e['name']} ({e['type']})" for e in result["effects"]]
                                 + [f"Recognition {r['name']} ({r['id']})" for r in result["recognizers"]]
                                 + [f"Title source {r['name']} ({r['id']})" for r in result["sources"]]))
        for s in result["slow"]:
            print(f"Note: {s['type']} needs {s['ms']} ms per frame on this computer – much more on the Zero 2.")
    else:
        print(f"ERROR: {result['message']}\n{result.get('detail', '')}")
        sys.exit(1)


if __name__ == "__main__":
    main()
