"""Translations for the display and the web interface.

The source language is **English**: code writes English texts, catalogs map them to other languages.
- `plinth/locales/<lang>.json` (built in) and `locales/<lang>.json` inside a plugin map English → translation.
- Keys may contain placeholders: `tr("{n} min ago", n=3)` translates first, then fills in the values.
- `message()` translates texts that were already put together in English (e.g. error messages such as
  `"Brightness" must be between 20 and 100`): it matches them against keys with placeholders and also
  translates the values it fills in, if the catalog knows them.
- Missing translations simply stay English, so a plugin without a catalog still works everywhere.

The stand has one language for everything (global setting "language"); the web interface follows it.
"""
from __future__ import annotations

import json
import os
import re
import threading

LANGUAGES = {"en": "English", "de": "Deutsch"}   # shown in their own language, never translated
DEFAULT = "en"

_lang = DEFAULT
_catalogs: dict[str, dict[str, str]] = {}        # lang -> {english: translation}
_patterns: dict[str, list] = {}                   # lang -> [(regex, names, translation)]
_lock = threading.Lock()
_listeners: list = []

_FIELD = re.compile(r"\{([A-Za-z_]\w*)\}")


def language() -> str:
    return _lang


def set_language(lang: str):
    """Switch the language (from the settings). Listeners (e.g. the display) are told about the change."""
    global _lang
    lang = lang if lang in LANGUAGES else DEFAULT
    if lang == _lang:
        return
    _lang = lang
    for fn in list(_listeners):
        try:
            fn(lang)
        except Exception as e:  # noqa: BLE001 – a listener must not break switching
            print(f"Language listener failed: {e}")


def on_change(fn):
    _listeners.append(fn)


def add_catalog(folder: str):
    """Load `<folder>/<lang>.json` for every language that exists there (built-in or plugin catalogs).
    Later catalogs don't override earlier entries, so a plugin cannot change the stand's own texts."""
    for lang in LANGUAGES:
        path = os.path.join(folder, f"{lang}.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as e:
            print(f"Translation {path} not readable: {e}")
            continue
        if not isinstance(data, dict):
            continue
        with _lock:
            cat = _catalogs.setdefault(lang, {})
            for k, v in data.items():
                if isinstance(k, str) and isinstance(v, str) and v and k not in cat:
                    cat[k] = v
            _patterns.pop(lang, None)        # rebuilt on demand


def catalog(lang: str | None = None) -> dict[str, str]:
    return dict(_catalogs.get(lang or _lang, {}))


def _compiled(lang: str) -> list:
    pats = _patterns.get(lang)
    if pats is None:
        pats = []
        for k, v in _catalogs.get(lang, {}).items():
            names = _FIELD.findall(k)
            if not names:
                continue
            rx, pos = "", 0
            for m in _FIELD.finditer(k):
                rx += re.escape(k[pos:m.start()]) + "(.+?)"
                pos = m.end()
            rx += re.escape(k[pos:])
            pats.append((re.compile(rx + r"\Z", re.S), names, v, len(k) - 3 * len(names)))
        pats.sort(key=lambda p: -p[3])        # the most specific (longest fixed text) first
        with _lock:
            _patterns[lang] = pats
    return pats


def tr(text: str, lang: str | None = None, **values) -> str:
    """Translate an English text, then fill in `values` ({name} placeholders)."""
    lang = lang or _lang
    out = _catalogs.get(lang, {}).get(text, text) if lang != "en" else text
    if values:
        try:
            out = out.format(**values)
        except (KeyError, IndexError, ValueError):
            out = text.format(**values)
    return out


def message(text: str, lang: str | None = None) -> str:
    """Translate a finished English text (exact match first, then keys with placeholders)."""
    lang = lang or _lang
    if lang == "en" or not isinstance(text, str) or not text:
        return text
    cat = _catalogs.get(lang, {})
    if text in cat:
        return cat[text]
    for rx, names, target, _ in _compiled(lang):
        m = rx.match(text)
        if m:
            vals = {n: cat.get(g, g) for n, g in zip(names, m.groups())}
            try:
                return target.format(**vals)
            except (KeyError, IndexError, ValueError):
                return text
    return text


# keys whose string values the web interface shows as text (translated on the way out); subtrees under
# DATA_KEYS hold songs, records and other data that must never be translated
TEXT_KEYS = {"label", "help", "description", "message", "error", "step", "name", "reason", "privacy", "progress"}
DATA_KEYS = {"track", "songs", "records", "collection", "history", "settings", "globals", "release_notes",
             "notes", "requirements", "packages", "detail", "privacy_note"}


def localize(obj, lang: str | None = None):
    """Copy of a JSON answer with the visible texts translated (see TEXT_KEYS / DATA_KEYS)."""
    lang = lang or _lang
    if lang == "en":
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in DATA_KEYS:
                out[k] = v
            elif k in TEXT_KEYS and isinstance(v, str):
                out[k] = message(v, lang)
            else:
                out[k] = localize(v, lang)
        return out
    if isinstance(obj, list):
        return [localize(v, lang) for v in obj]
    return obj


add_catalog(os.path.join(os.path.dirname(__file__), "locales"))
