"""Python packages for plugins (requirements.txt in the plugin's folder).

How it works:
1. pip resolves the requirements **against the app's environment** (`pip install --dry-run --report`). What the app
   already has (numpy, aiohttp, pygame …) is not installed again – only what is missing.
2. Exactly these packages (pinned versions) go with `--target` into a separate folder per plugin:
   ~/.config/plinth/plugins/.deps/<id>/  (+ <id>.json with a fingerprint)
3. When loading, the folder is appended to the **end** of sys.path: the app's packages always take precedence.

Ready-made packages only (wheels, `--only-binary=:all:`): nothing is compiled on the Pi and no setup script
runs. If there is no aarch64 wheel for a package, the plugin is rejected with a clear message.
requirements.txt may only contain package names with version specifiers – no options, URLs or paths.

Fingerprint = content of requirements.txt + the app's environment (path of sys.prefix, Python version). After an
app update with a new environment it no longer matches → the packages are reinstalled in the background.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REQ_FILE = "requirements.txt"
DEPS = ".deps"
PIP_TIMEOUT = 1200                  # Zero 2 with slow Wi-Fi: a few minutes are normal
MAX_BYTES = 300 * 1024 * 1024       # installs at most this much
MIN_FREE = 500 * 1024 * 1024        # this much must stay free on the card
MAX_LINES = 30
_LINE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?\s*([<>=!~]=?\s*[A-Za-z0-9.*+!_-]+\s*,?\s*)*"
                      r"(;\s*[A-Za-z0-9_ .<>=!'\"()-]+)?$")


class DepsError(Exception):
    def __init__(self, msg: str, detail: str = ""):
        super().__init__(msg)
        self.detail = detail


def read_requirements(plugin_path: str) -> list[str]:
    """Lines of requirements.txt (without comments). Raises DepsError for anything not allowed."""
    path = os.path.join(plugin_path, REQ_FILE)
    if not os.path.isfile(path):
        return []
    lines = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if not _LINE_RE.match(line):
                raise DepsError(f"requirements.txt: only package names with versions allowed, not \"{line[:60]}\"")
            lines.append(line)
    if len(lines) > MAX_LINES:
        raise DepsError(f"requirements.txt: at most {MAX_LINES} packages")
    return lines


def env_key() -> str:
    return f"{os.path.realpath(sys.prefix)}|{sys.version_info[0]}.{sys.version_info[1]}"


def fingerprint(lines: list[str]) -> str:
    return hashlib.sha256(("\n".join(lines) + "\n" + env_key()).encode()).hexdigest()[:16]


def deps_path(plugins_dir: str, pid: str) -> str:
    return os.path.join(plugins_dir, DEPS, pid)


def _meta_path(plugins_dir: str, pid: str) -> str:
    return os.path.join(plugins_dir, DEPS, f"{pid}.json")


def status(plugins_dir: str, pid: str, plugin_path: str) -> dict:
    """{"needed": bool, "ok": bool, "packages": [...], "requirements": [...], "error": str}"""
    try:
        lines = read_requirements(plugin_path)
    except (DepsError, OSError) as e:
        return {"needed": True, "ok": False, "packages": [], "requirements": [], "error": str(e)}
    if not lines:
        return {"needed": False, "ok": True, "packages": [], "requirements": [], "error": ""}
    try:
        with open(_meta_path(plugins_dir, pid), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        meta = {}
    ok = meta.get("fingerprint") == fingerprint(lines) and os.path.isdir(deps_path(plugins_dir, pid))
    return {"needed": True, "ok": ok, "packages": meta.get("packages", []) if ok else [],
            "requirements": lines, "error": ""}


def _pip(args: list[str], timeout: int = PIP_TIMEOUT) -> subprocess.CompletedProcess:
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
    return subprocess.run([sys.executable, "-m", "pip", *args], capture_output=True, text=True,
                          timeout=timeout, env=env)


def _online() -> bool:
    """Is the package server reachable? (pip also reports "not found" without internet)"""
    import urllib.request
    url = os.environ.get("PIP_INDEX_URL", "https://pypi.org/simple/").rstrip("/") + "/pip/"
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=6)
        return True
    except OSError:
        return False


def _explain(stderr: str) -> str:
    low = stderr.lower()
    if any(s in low for s in ("connection", "network", "temporary failure", "name resolution", "timed out")) \
            or ("no matching distribution" in low and not _online()):
        return "Packages could not be downloaded – is the stand connected to the internet?"
    m = re.search(r"no matching distribution found for ([^\s]+)", low)
    if m:
        return (f"There is no ready-made package of \"{m.group(1)}\" for this device "
                f"(Python {sys.version_info[0]}.{sys.version_info[1]}, {os.uname().machine}).")
    if "conflict" in low or "resolutionimpossible" in low:
        return "The plugin's packages do not fit the stand's packages (version conflict)."
    return "Packages could not be installed."


def _size(path: str) -> int:
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    return total


def install(plugin_path: str, target: str, progress=lambda msg: None) -> list[str]:
    """Install the packages for the plugin in plugin_path into target (replaces target atomically).
    Returns: installed packages as "name==version". Raises DepsError."""
    lines = read_requirements(plugin_path)
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    if not lines:
        shutil.rmtree(target, ignore_errors=True)
        return []
    r = _pip(["--version"], timeout=60)
    if r.returncode != 0:
        raise DepsError("pip is missing on this device – packages for plugins do not work.", r.stderr)
    if shutil.disk_usage(parent).free < MIN_FREE:
        raise DepsError("Not enough space on the card for the plugin's packages.")

    with tempfile.TemporaryDirectory(dir=parent, prefix=".pip-") as tmp:
        req = os.path.join(tmp, "requirements.txt")
        with open(req, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        progress("Checking which packages are missing …")
        report = os.path.join(tmp, "report.json")
        try:
            r = _pip(["install", "--dry-run", "--quiet", "--only-binary=:all:", "--report", report, "-r", req])
        except subprocess.TimeoutExpired:
            raise DepsError("Packages could not be downloaded (timeout).")
        if r.returncode != 0:
            raise DepsError(_explain(r.stderr), r.stderr[-4000:])
        with open(report, encoding="utf-8") as f:
            items = json.load(f).get("install", [])
        pins = [f"{i['metadata']['name']}=={i['metadata']['version']}" for i in items]
        new = target + ".new"
        shutil.rmtree(new, ignore_errors=True)
        os.makedirs(new)
        if pins:
            progress(f"Downloading {len(pins)} package{'s' if len(pins) != 1 else ''} from the internet "
                     f"({', '.join(p.split('==')[0] for p in pins[:4])}{' …' if len(pins) > 4 else ''}). "
                     f"This can take a few minutes.")
            pinfile = os.path.join(tmp, "pins.txt")
            with open(pinfile, "w", encoding="utf-8") as f:
                f.write("\n".join(pins) + "\n")
            try:
                r = _pip(["install", "--quiet", "--only-binary=:all:", "--no-deps", "--no-compile",
                          "--target", new, "-r", pinfile])
            except subprocess.TimeoutExpired:
                shutil.rmtree(new, ignore_errors=True)
                raise DepsError("Packages could not be downloaded (timeout).")
            if r.returncode != 0:
                shutil.rmtree(new, ignore_errors=True)
                raise DepsError(_explain(r.stderr), r.stderr[-4000:])
            if _size(new) > MAX_BYTES:
                shutil.rmtree(new, ignore_errors=True)
                raise DepsError(f"The packages are too large (at most {MAX_BYTES // 1024 // 1024} MB).")
        shutil.rmtree(target, ignore_errors=True)
        os.replace(new, target)
    return pins


def commit(plugins_dir: str, pid: str, staged: str | None, plugin_path: str, packages: list[str]):
    """Move the prepared (staged) packages into place and write the fingerprint."""
    target = deps_path(plugins_dir, pid)
    lines = read_requirements(plugin_path)
    if not lines:
        remove(plugins_dir, pid)
        return
    if staged and staged != target:
        shutil.rmtree(target, ignore_errors=True)
        os.replace(staged, target)
    with open(_meta_path(plugins_dir, pid), "w", encoding="utf-8") as f:
        json.dump({"fingerprint": fingerprint(lines), "packages": packages, "installed": time.time()}, f)


def remove(plugins_dir: str, pid: str):
    shutil.rmtree(deps_path(plugins_dir, pid), ignore_errors=True)
    try:
        os.remove(_meta_path(plugins_dir, pid))
    except FileNotFoundError:
        pass


def add_to_path(path: str):
    """Append at the end: the app's packages take precedence."""
    if os.path.isdir(path) and path not in sys.path:
        sys.path.append(path)
