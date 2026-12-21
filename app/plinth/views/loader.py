"""Finds all views: the built-in ones in this package, your own from view folders (for tinkerers)
and those from installed plugins (plugins.py, upload in the web interface).
Order when the same id is overridden: built-in < view folders < plugins.

Your own views are plain .py files in a folder (default ~/.config/plinth/views,
more via --views-dir or the environment variable PLINTH_VIEWS, several separated by ":").
Your own view with the same id as a built-in one replaces it.
Broken files are skipped and reported, the app keeps running.
"""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import os
import pkgutil
import sys
import traceback

from .base import View

_SKIP = {"base", "loader"}
DEFAULT_USER_DIR = os.path.expanduser("~/.config/plinth/views")


def _views_in(module) -> list[type[View]]:
    return [
        obj for _, obj in inspect.getmembers(module, inspect.isclass)
        if issubclass(obj, View) and obj is not View and obj.__module__ == module.__name__ and obj.id
    ]


def user_dirs(extra: list[str] | None = None) -> list[str]:
    dirs = [DEFAULT_USER_DIR]
    dirs += [d for d in os.environ.get("PLINTH_VIEWS", "").split(":") if d]
    dirs += extra or []
    return [os.path.abspath(os.path.expanduser(d)) for d in dirs]


def discover(extra_dirs: list[str] | None = None, log=print, plugins=None,
             safe_mode: bool = False) -> list[type[View]]:
    """plugins: PluginManager (optional). safe_mode: built-in views only."""
    found: dict[str, type[View]] = {}

    pkg_dir = os.path.dirname(__file__)
    for info in pkgutil.iter_modules([pkg_dir]):
        if info.name in _SKIP:
            continue
        module = importlib.import_module(f"{__package__}.{info.name}")
        for cls in _views_in(module):
            found[cls.id] = cls

    for d in ([] if safe_mode else user_dirs(extra_dirs)):
        if not os.path.isdir(d):
            continue
        for fname in sorted(os.listdir(d)):
            if not fname.endswith(".py") or fname.startswith("_"):
                continue
            path = os.path.join(d, fname)
            mod_name = f"plinth_user_views.{fname[:-3]}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, path)
                module = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = module
                spec.loader.exec_module(module)
            except Exception:  # noqa: BLE001 – foreign code must not stop the app
                log(f"View {path} skipped:\n{traceback.format_exc(limit=3)}")
                continue
            for cls in _views_in(module):
                if cls.id in found:
                    log(f"View \"{cls.id}\" from {path} replaces the built-in one.")
                else:
                    log(f"Own view loaded: {cls.id} ({cls.name}) from {path}")
                found[cls.id] = cls

    if plugins is not None:
        for cls in plugins.load_views(log):
            if cls.id in found:
                log(f"View \"{cls.id}\" from a plugin replaces the existing one.")
            found[cls.id] = cls

    return sorted(found.values(), key=lambda c: (c.order, c.name or c.id))
