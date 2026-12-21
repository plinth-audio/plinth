#!/usr/bin/env python3
"""Launcher of the display app with a trial run and rollback after updates.

Runs as a systemd service (ExecStart=/usr/bin/python3 ~/plinth/launcher.py -- [app options]).
Standard library only, deliberately small and rarely changed: it must keep working even when a
new version of the app is broken.

Layout on the stand (ROOT = folder of this file, usually ~/plinth):

  ROOT/launcher.py
  ROOT/versions/<version>/      app/, web/, VERSION, REPO, launcher.py, venv → ../../venvs/<hash>
  ROOT/venvs/<hash>/            Python environment per state of requirements.txt (shared between versions)
  ROOT/current  → versions/…    running
  ROOT/previous → versions/…    the version before (for "Go back")
  ROOT/state/update.json        {"pending": {...} | null, "last_result": {...} | null}

How it works: the app installs an update into its own folder, switches "current", writes "pending"
and exits with code 75. This program then starts the new version as a trial run: if it does not
report healthy within TRIAL_TIMEOUT seconds (file PLINTH_HEALTH_FILE) or crashes before that,
it automatically goes back to the previous version.

Safe mode: if the app crashes CRASH_COUNT times within CRASH_WINDOW seconds shortly after starting (usually
a broken plugin), it is started with PLINTH_SAFE_MODE=1: without plugins and custom views,
the web interface shows a notice. This stays (also across restarts of the Pi) until the app is restarted
with code 75 ("Start normally" in the web interface, update, go back).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(ROOT, "state")
STATE = os.path.join(STATE_DIR, "update.json")
HEALTH = os.path.join(STATE_DIR, "healthy")
RESTART = 75                       # exit code of the app: "please restart" (update, go back)
SAFE = os.path.join(STATE_DIR, "safe-mode")           # exists = safe mode (content: reason)
CRASHES = os.path.join(STATE_DIR, "crashes.json")
CRASH_COUNT, CRASH_WINDOW, CRASH_UPTIME = 3, 300, 60
TRIAL_TIMEOUT = float(os.environ.get("PLINTH_TRIAL_TIMEOUT", 180))   # Zero 2: starting takes ~15 s

stopping = False
child: subprocess.Popen | None = None


def log(msg: str):
    print(f"[launcher] {msg}", flush=True)


def load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state: dict):
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".update-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE)


def link(name: str, target: str | None):
    """Point ROOT/name atomically at target (relative), None = remove."""
    path = os.path.join(ROOT, name)
    if target is None:
        if os.path.islink(path):
            os.remove(path)
        return
    tmp = path + ".tmp"
    if os.path.lexists(tmp):
        os.remove(tmp)
    os.symlink(os.path.relpath(target, ROOT), tmp)
    os.replace(tmp, path)


def version_dir(version: str) -> str:
    return os.path.join(ROOT, "versions", version)


def current_dir() -> str | None:
    path = os.path.join(ROOT, "current")
    return os.path.realpath(path) if os.path.exists(path) else None


def rollback(state: dict, reason: str):
    p = state.get("pending") or {}
    good, bad = p.get("from"), p.get("to")
    log(f"Version {bad} does not start ({reason}) → back to {good}")
    if good and os.path.isdir(version_dir(good)):
        link("current", version_dir(good))
    before = p.get("previous")      # "previous" as before the update, never the broken version
    link("previous", version_dir(before) if before and before != bad and os.path.isdir(version_dir(before)) else None)
    if bad and bad != good and not p.get("rollback"):
        shutil.rmtree(version_dir(bad), ignore_errors=True)
    state["pending"] = None
    state["last_result"] = {"ok": False, "from": good, "to": bad, "reason": reason, "at": time.time(),
                            "rollback": bool(p.get("rollback"))}
    save_state(state)


def confirm(state: dict, cur: str):
    p = state["pending"]
    log(f"Version {p.get('to')} runs → accepted")
    state["pending"] = None
    state["last_result"] = {"ok": True, "from": p.get("from"), "to": p.get("to"), "at": time.time(),
                            "rollback": bool(p.get("rollback"))}
    save_state(state)
    # take over a newer launcher from the version (takes effect at the next service restart)
    new = os.path.join(cur, "launcher.py")
    mine = os.path.abspath(__file__)
    try:
        if os.path.isfile(new) and open(new, "rb").read() != open(mine, "rb").read():
            shutil.copyfile(new, mine + ".tmp")
            os.replace(mine + ".tmp", mine)
            log("Launcher updated")
    except OSError as e:
        log(f"Launcher not updated: {e}")
    cleanup()


def cleanup():
    """Keep only current and previous, delete unused Python environments."""
    keep = {os.path.realpath(os.path.join(ROOT, n)) for n in ("current", "previous")
            if os.path.exists(os.path.join(ROOT, n))}
    vdir = os.path.join(ROOT, "versions")
    for name in os.listdir(vdir) if os.path.isdir(vdir) else []:
        path = os.path.join(vdir, name)
        if os.path.realpath(path) not in keep:
            shutil.rmtree(path, ignore_errors=True)
            log(f"old version {name} deleted")
    used = {os.path.realpath(os.path.join(v, "venv")) for v in keep}
    edir = os.path.join(ROOT, "venvs")
    for name in os.listdir(edir) if os.path.isdir(edir) else []:
        path = os.path.join(edir, name)
        if os.path.realpath(path) not in used and not name.startswith("."):
            if os.path.islink(path):
                os.remove(path)
            else:
                shutil.rmtree(path, ignore_errors=True)


def on_signal(signum, _frame):
    global stopping
    stopping = True
    if child and child.poll() is None:
        child.send_signal(signum)


def note_crash(rc: int):
    """Remember a crash shortly after starting; from CRASH_COUNT within CRASH_WINDOW → safe mode."""
    now = time.time()
    try:
        with open(CRASHES, encoding="utf-8") as f:
            times = [t for t in json.load(f) if now - t < CRASH_WINDOW]
    except (OSError, ValueError, TypeError):
        times = []
    times.append(now)
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(CRASHES, "w", encoding="utf-8") as f:
        json.dump(times, f)
    if len(times) >= CRASH_COUNT and not os.path.exists(SAFE):
        log(f"{len(times)} crashes in {CRASH_WINDOW // 60} min → next start in safe mode")
        with open(SAFE, "w", encoding="utf-8") as f:
            f.write(f"{len(times)} crashes shortly after starting (last exit code {rc})\n")


def clear_safe_mode():
    for path in (SAFE, CRASHES):
        if os.path.exists(path):
            os.remove(path)


def run_once(app_args: list[str]) -> int:
    """Start the current version once. Returns: exit code of the app (or RESTART after a rollback)."""
    global child
    state = load_state()
    cur = current_dir()
    if cur is None:
        log(f"No installed version ({ROOT}/current missing)")
        return 1
    pending = state.get("pending")
    if os.path.exists(HEALTH):
        os.remove(HEALTH)
    python = os.path.join(cur, "venv", "bin", "python")
    if not os.path.exists(python):
        if pending:
            rollback(state, "Python environment missing")
            return RESTART
        log(f"{python} missing")
        return 1
    env = dict(os.environ, PLINTH_ROOT=ROOT, PLINTH_HEALTH_FILE=HEALTH,
               PLINTH_PYTHON=sys.executable, PYTHONUNBUFFERED="1")
    if os.path.exists(SAFE) and not pending:
        with open(SAFE, encoding="utf-8") as f:
            env.update(PLINTH_SAFE_MODE="1", PLINTH_SAFE_REASON=f.read().strip())
        log("Safe mode (without plugins)")
    cmd = [python, "-m", "plinth", "--web-dir", os.path.join(cur, "web"), *app_args]
    log(f"Starting {os.path.basename(cur)}" + (" (trial run)" if pending else ""))
    started = time.monotonic()
    child = subprocess.Popen(cmd, cwd=os.path.join(cur, "app"), env=env)

    if pending:
        deadline = time.monotonic() + TRIAL_TIMEOUT
        while child.poll() is None and not os.path.exists(HEALTH) and time.monotonic() < deadline and not stopping:
            time.sleep(0.5)
        if stopping:
            pass                                    # service is being stopped: trial run at the next start
        elif os.path.exists(HEALTH):
            confirm(state, cur)
        else:
            rc = child.poll()
            if rc is None:
                child.terminate()
                try:
                    child.wait(15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                reason = f"no health report after {TRIAL_TIMEOUT:.0f} s"
            else:
                reason = f"exited with code {rc}"
            rollback(state, reason)
            return RESTART
    rc = child.wait()
    if rc == RESTART:
        clear_safe_mode()                          # deliberate restart: try normally again
    elif rc != 0 and not stopping and time.monotonic() - started < CRASH_UPTIME:
        note_crash(rc)
    return rc


def main():
    app_args = sys.argv[1:]
    if app_args[:1] == ["--"]:
        app_args = app_args[1:]
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    while True:
        rc = run_once(app_args)
        if stopping:
            sys.exit(0)
        if rc != RESTART:
            sys.exit(rc)               # systemd restarts on errors (Restart=on-failure)
        time.sleep(0.5)                # never spin, in case a version reports 75 again right away


if __name__ == "__main__":
    main()
