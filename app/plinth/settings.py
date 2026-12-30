"""Settings: description (schema), storage (JSON file) and validation.

Terms:
- **Widget** (formerly "effect") = a class (plugin), e.g. "spectrum". Describes its settings in settings_schema.
- **View** = an entry in the list the button cycles through: name, colour and one or more layouts
  made of widgets (grid 24 × 6), depending on the state (microphone muted, idle, song recognized, not recognized; see layout.py).
  The same widget can appear several times. Older settings are migrated when loading (_migrate_v2).

- `Setting` describes a setting so that the web interface can build a control from it by itself.
- `SettingsStore` holds everything, validates, saves to settings.json and counts up a version, so that
  the display app and the web interface notice changes.

Writing happens from the web thread (under a lock), reading in the display thread. The value dicts of a
widget are changed in place, so that it always sees the current state through ctx.settings.
"""
from __future__ import annotations

import copy
import json
import os
import secrets
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from typing import Any

from . import i18n, layout

DEFAULT_PATH = os.path.expanduser("~/.config/plinth/settings.json")
MAX_SLOTS = 32
MAX_NAME = 40


MAX_STOPS = 6
SCHEME_COLORS = ("top", "bottom", "peak")     # colours from the palette (with "From the cover": from the cover)


def check_color(value: Any, label: str) -> dict:
    """Colour value {"color": "#rrggbb" or "top"/"bottom"/"peak" (palette), "alpha": 0–100}."""
    if not isinstance(value, dict):
        raise ValueError(f"\"{label}\": colour missing")
    c, a = value.get("color"), value.get("alpha", 100)
    if not (isinstance(c, str) and (c in SCHEME_COLORS or
                                    (len(c) == 7 and c[0] == "#" and all(x in "0123456789abcdefABCDEF" for x in c[1:])))):
        raise ValueError(f"\"{label}\": unknown colour {c!r}")
    if isinstance(a, bool) or not isinstance(a, (int, float)) or not 0 <= a <= 100:
        raise ValueError(f"\"{label}\": opacity 0 to 100 %")
    return {"color": c.lower(), "alpha": int(round(a))}


@dataclass
class Setting:
    key: str
    label: str
    type: str                     # "bool" | "range" | "choice" | "text" | "color" | "gradient"
    default: Any
    min: float | None = None      # range
    max: float | None = None
    step: float | None = None
    unit: str = ""
    options: list[tuple[str, str]] = field(default_factory=list)   # choice: (value, label)
    help: str = ""
    secret: bool = False          # text: the value is never returned to the web interface (password, token)
    visible_if: dict | None = None  # only show when other settings have these values, e.g. {"mode": "color"}; list = one of these values

    def to_json(self) -> dict:
        d = asdict(self)
        d["options"] = [{"value": v, "label": lab} for v, lab in self.options]
        return d

    def validate(self, value: Any) -> Any:
        if self.type == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"\"{self.label}\" must be on or off")
            return value
        if self.type == "range":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"\"{self.label}\" must be a number")
            if not (self.min <= value <= self.max):
                raise ValueError(f"\"{self.label}\" must be between {self.min} and {self.max}")
            return type(self.default)(value) if isinstance(self.default, int) and float(value).is_integer() else float(value)
        if self.type == "text":
            if not isinstance(value, str):
                raise ValueError(f"\"{self.label}\" must be text")
            value = value.strip()
            if len(value) > int(self.max or 500):
                raise ValueError(f"\"{self.label}\" is too long (at most {int(self.max or 500)} characters)")
            return value
        if self.type == "choice":
            if value not in [v for v, _ in self.options]:
                raise ValueError(f"\"{self.label}\": unknown choice {value!r}")
            return value
        if self.type == "color":
            return check_color(value, self.label)
        if self.type == "gradient":
            if not isinstance(value, list) or not 2 <= len(value) <= MAX_STOPS:
                raise ValueError(f"\"{self.label}\": 2 to {MAX_STOPS} colour stops")
            stops = []
            for st in value:
                c = check_color(st, self.label)
                pos = st.get("pos")
                if isinstance(pos, bool) or not isinstance(pos, (int, float)) or not 0 <= pos <= 100:
                    raise ValueError(f"\"{self.label}\": position of a stop 0 to 100 %")
                stops.append({"pos": round(float(pos), 1), **c})
            return sorted(stops, key=lambda st: st["pos"])
        raise ValueError(f"unknown type {self.type}")


@dataclass
class Effect:
    """What the store needs to know about a widget class (the name "effect" is historical)."""
    type: str
    name: str
    schema: list[Setting]
    default_palette: str
    max_slots: int | None = None
    auto_add: bool = True
    min_size: tuple[int, int] = (4, 2)
    default_size: tuple[int, int] = (8, 6)
    needs_track: bool = False
    floating: bool = False        # may lie on top of other widgets (e.g. notification)
    category: str = "klang"       # category id: "klang" (sound), "lied" (song: shows title/cover itself), …
    transparent: bool = False     # draws onto a transparent background (layers below show through)
    calm: bool = False            # fits the idle state: a view made only of such widgets needs no idle clock

    @classmethod
    def of(cls, view_cls) -> "Effect":
        return cls(view_cls.id, view_cls.name or view_cls.id, view_cls.settings_schema, view_cls.default_palette,
                   getattr(view_cls, "max_slots", None), getattr(view_cls, "auto_add", True),
                   tuple(getattr(view_cls, "min_size", (4, 2))), tuple(getattr(view_cls, "default_size", (8, 6))),
                   bool(getattr(view_cls, "needs_track", False)), bool(getattr(view_cls, "floating", False)),
                   str(getattr(view_cls, "category", "klang")), bool(getattr(view_cls, "transparent", False)),
                   bool(getattr(view_cls, "calm", False)))


BLENDS = ("normal", "lighten")             # blend mode of a layer: normal or "lighten" (the brighter wins)


def default_blend(view_cls_or_effect) -> str:
    """Transparent and floating widgets: normal. Older ones that fill their area black: lighten
    (otherwise they cover everything below)."""
    t = getattr(view_cls_or_effect, "transparent", False) or getattr(view_cls_or_effect, "floating", False)
    return "normal" if t else "lighten"


class SettingsStore:
    def __init__(self, path: str, global_schema: list[Setting], effects: list[Effect], palettes: list[str]):
        self.path = path
        self.global_schema = {s.key: s for s in global_schema}
        self.effects = {e.type: e for e in effects}
        self.palettes = palettes
        self._lock = threading.Lock()
        self.version = 0

        self.globals: dict[str, Any] = {k: s.default for k, s in self.global_schema.items()}
        self.loaded_format = 0            # format of the file read (0 = none); < 4 → migrate_notify()
        self.slots: list[dict] = [self._new_slot(e.type) for e in effects if e.auto_add]
        self.current: str = self.slots[0]["uid"] if self.slots else ""
        self._load()
        i18n.set_language(self.globals.get("language", i18n.DEFAULT))

    # ---------- views ----------
    def _new_widget(self, etype: str, x=0, y=0, w=layout.COLS, h=layout.ROWS, settings: dict | None = None) -> dict:
        e = self.effects[etype]
        values = {s.key: s.default for s in e.schema}
        values.update(self._validate_settings(etype, settings or {}))
        return {"id": layout.new_id(), "type": etype, "x": x, "y": y, "w": w, "h": h,
                "palette": None, "opacity": 100, "blend": default_blend(e), "hidden": False, "settings": values}

    @staticmethod
    def _layer_fields(src: dict, dst: dict):
        """Check the layer values from src and take them over into dst: opacity 0–100, blend mode, hidden."""
        if "opacity" in src:
            v = src["opacity"]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
                raise ValueError("Opacity: 0 to 100 %")
            dst["opacity"] = int(v)
        if "blend" in src:
            if src["blend"] not in BLENDS:
                raise ValueError(f"unknown blend mode \"{src['blend']}\"")
            dst["blend"] = src["blend"]
        if "hidden" in src:
            if not isinstance(src["hidden"], bool):
                raise ValueError("\"hidden\" must be true or false")
            dst["hidden"] = src["hidden"]

    @staticmethod
    def _new_layout(name: str, states: list[str], widgets: list[dict]) -> dict:
        name = i18n.tr(name)        # built-in names ("Default", "With title" …) in the stand's language
        return {"id": layout.new_id(), "name": name, "states": list(states), "widgets": widgets}

    def idle_layout(self, settings: dict | None = None, palette: str | None = None) -> dict | None:
        """Idle layout (idle and microphone muted) with a clock across the whole display – None if there is no clock."""
        if "clock" not in self.effects:
            return None
        clock = self._new_widget("clock", settings=settings)
        clock["palette"] = palette
        return self._new_layout("Idle", ["idle", "muted"], [clock])

    def _with_idle(self, layouts: list[dict]) -> list[dict]:
        """New views get an idle layout with a clock (unless they consist only of widgets that fit the
        idle state themselves: clocks, fireplace, lava lamp … – `calm`) and notifications (see add_notifications)."""
        def calm(t):
            e = self.effects.get(t)
            return t == "clock" or (e is not None and (e.calm or e.floating))
        only_calm = all(calm(w["type"]) for lay in layouts for w in lay["widgets"])
        idle = None if only_calm else self.idle_layout()
        layouts = layouts + ([idle] if idle else [])
        self.add_notifications(layouts)
        return layouts

    def add_notifications(self, layouts: list[dict], on_track: bool = True, settings: dict | None = None) -> int:
        """Notification (top, 24 × 2) in the layouts that need it:
        - "Microphone off" in the layout that is visible when the microphone is muted,
        - "New song" (if on_track) in the layout for "song recognized", unless it shows title/cover itself.
        Layouts with a notification stay unchanged. Returns the number of new widgets."""
        if "notify" not in self.effects or not layouts:
            return 0
        owner = {s: layout.resolve(layouts, s)["id"] for s in layout.STATES}
        added = 0
        for lay in layouts:
            ws = lay["widgets"]
            if any(w["type"] == "notify" for w in ws) or len(ws) >= layout.MAX_WIDGETS:
                continue
            shows_track = any(self.effects.get(w["type"]) is not None
                              and self.effects[w["type"]].category == "lied" for w in ws)
            track = on_track and owner["track"] == lay["id"] and not shows_track
            mic = owner["muted"] == lay["id"]
            if not (track or mic):
                continue
            values = dict(settings or {}) if track else {}     # own values only for song messages
            values.update(on_track=track, on_mic_off=mic)
            ws.append(self._new_widget("notify", 0, 0, layout.COLS, 2, values))
            added += 1
        return added

    def migrate_notify(self, display: str = "off", overlay: dict | None = None) -> bool:
        """Migration to format 4: the app's old track display (recognition.json "display"/"overlay") and the fixed
        note "Microphone off" become part of the layouts.
        - brief ("briefly when the song changes") → notification "New song" (card style, position like the old card)
        - side ("permanently next to it") → layout "With title" (song recognized) with cover and title next to the main widget
        - always: notification "Microphone off" in the layout for microphone muted"""
        if self.loaded_format >= 4:
            return False
        ov = overlay or {}
        with self._lock:
            for slot in self.slots:
                lays = slot["layouts"]
                if display == "side":
                    self._side_layout(slot, ov)
                settings = None
                if display == "brief":
                    pos = str(ov.get("card_position", "bottom_left"))
                    settings = {
                        "style": "card",
                        "align": "left" if pos.endswith("left") else "right" if pos.endswith("right") else "center",
                        "entry": "top" if pos.startswith("top") else "bottom" if pos.startswith("bottom") else "fade",
                        "seconds": {"5": "6", "8": "10", "15": "15", "30": "15"}.get(str(ov.get("card_seconds")), "10"),
                        "show_cover": bool(ov.get("show_cover", True)),
                        "show_artist": bool(ov.get("show_artist", True)),
                        "show_album": bool(ov.get("show_album", True)),
                        "show_year": bool(ov.get("show_year", True)),
                        "background": "tint" if ov.get("background") in ("tint", "blur") else "dark",
                    }
                    settings = self._validate_settings("notify", settings) if "notify" in self.effects else None
                self.add_notifications(lays, on_track=display == "brief", settings=settings)
                for lay in lays:              # card at the bottom: box at the bottom edge
                    for w in lay["widgets"]:
                        if (w["type"] == "notify" and settings and settings["entry"] == "bottom"
                                and w["settings"].get("on_track")):
                            w["y"] = layout.ROWS - w["h"]
            self.loaded_format = 4
            self._commit()
        return True

    def _side_layout(self, slot: dict, ov: dict):
        """For "title permanently next to it": layout "With title" (song recognized) with cover, title and main widget."""
        lays = slot["layouts"]
        if len(lays) >= layout.MAX_LAYOUTS or any("track" in l["states"] for l in lays[1:]):
            return                                    # "song recognized" already has its own layout
        std = lays[0]
        if any(self.effects.get(w["type"]) and self.effects[w["type"]].category == "lied" for w in std["widgets"]):
            return                                    # shows the title itself already
        main = layout.main_widget([w for w in std["widgets"] if w["type"] in self.effects
                                   and not self.effects[w["type"]].floating])
        if not {"cover", "title"} <= set(self.effects):
            return
        pos = str(ov.get("position", "right"))
        ws = []
        if pos in ("left", "right"):
            side_x, main_x = (0, 12) if pos == "left" else (12, 0)
            ws += [self._new_widget("cover", side_x, 0, 6, 6),
                   self._new_widget("title", side_x + 6, 0, 6, 6, {"valign": "center"})]
            box = (main_x, 0, 12, 6)
        else:
            row, main_y = (0, 2) if pos == "top" else (4, 0)
            ws += [self._new_widget("cover", 0, row, 2, 2),
                   self._new_widget("title", 2, row, 22, 2, {"size": "s", "valign": "center"})]
            box = (0, main_y, 24, 4)
        if main is not None:
            mw = dict(main, id=layout.new_id(), settings=dict(main["settings"]))
            e = self.effects[main["type"]]
            if box[2] >= e.min_size[0] and box[3] >= e.min_size[1]:
                mw.update(x=box[0], y=box[1], w=box[2], h=box[3])
                ws.append(mw)
        lay = self._new_layout("With title", ["track"], ws)
        self._assign(slot, lay, ["track"])
        lays.append(lay)

    def _new_slot(self, etype: str, name: str | None = None) -> dict:
        """View with one widget across the whole display (plus idle layout)."""
        e = self.effects[etype]
        return {
            "uid": secrets.token_hex(4),
            "name": name or self._free_name(i18n.tr(e.name)),
            "palette": e.default_palette if e.default_palette in self.palettes else self.palettes[0],
            "enabled": True,
            "layouts": self._with_idle([self._new_layout(layout.STANDARD, [], [self._new_widget(etype)])]),
        }

    def _slot_from_template(self, tid: str) -> dict:
        t = layout.TEMPLATES.get(tid)
        if t is None:
            raise KeyError(f"unknown template \"{tid}\"")
        layouts = []
        for i, lt in enumerate(t["layouts"]):
            widgets = [self._new_widget(w["type"], w["x"], w["y"], w["w"], w["h"], w["settings"])
                       for w in lt["widgets"] if w["type"] in self.effects]
            if widgets or i == 0:
                layouts.append(self._new_layout(lt["name"], lt["states"] if i else [], widgets))
        if not layouts[0]["widgets"]:
            raise ValueError(f"The widgets needed for \"{t['name']}\" are missing")
        pal = t.get("palette")
        return {"uid": secrets.token_hex(4), "name": self._free_name(i18n.tr(t["name"])),
                "palette": pal if pal in self.palettes else self.palettes[0], "enabled": True,
                "layouts": self._with_idle(layouts)}

    def _free_name(self, base: str, taken: set[str] | None = None) -> str:
        names = taken if taken is not None else {s["name"] for s in getattr(self, "slots", [])}
        if base not in names:
            return base
        n = 2
        while f"{base} {n}" in names:
            n += 1
        return f"{base} {n}"

    def slot(self, uid: str) -> dict:
        for s in self.slots:
            if s["uid"] == uid:
                return s
        raise KeyError(f"unknown view \"{uid}\"")

    def layout_of(self, slot: dict, lid: str | None = None) -> dict:
        """Layout of a view (without id: the default)."""
        if not lid:
            return slot["layouts"][0]
        for lay in slot["layouts"]:
            if lay["id"] == lid:
                return lay
        raise KeyError(f"unknown layout \"{lid}\"")

    def widget(self, slot: dict, wid: str) -> tuple[dict, dict]:
        """(layout, widget) for a widget id."""
        for lay in slot["layouts"]:
            for w in lay["widgets"]:
                if w["id"] == wid:
                    return lay, w
        raise KeyError(f"unknown widget \"{wid}\"")

    @staticmethod
    def all_widgets(slot: dict) -> list[dict]:
        return [w for lay in slot["layouts"] for w in lay["widgets"]]

    def available(self, slot: dict) -> bool:
        """At least one widget is installed (removed plugin: widgets stay, are skipped)."""
        return any(w["type"] in self.effects for w in self.all_widgets(slot))

    def has_type(self, slot: dict, etype: str) -> bool:
        return any(w["type"] == etype for w in self.all_widgets(slot))

    def _validate_settings(self, etype: str, values: dict) -> dict:
        schema = {s.key: s for s in self.effects[etype].schema}
        out = {}
        for k, v in values.items():
            if k not in schema:
                raise KeyError(f"Widget \"{etype}\" does not know the setting \"{k}\"")
            out[k] = schema[k].validate(v)
        return out

    def _names(self) -> dict[str, str]:
        return {t: e.name for t, e in self.effects.items()}

    def _floating(self) -> set[str]:
        return {t for t, e in self.effects.items() if e.floating}

    def _check_layout(self, widgets: list[dict]):
        if not widgets:
            raise ValueError("A layout needs at least one widget")
        if len(widgets) > layout.MAX_WIDGETS:
            raise ValueError(f"At most {layout.MAX_WIDGETS} widgets per layout")
        for w in widgets:
            e = self.effects.get(w["type"])
            layout.check_geometry(w, e.min_size if e else (1, 1), e.name if e else w["type"])

    # ---------- loading / saving ----------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError) as e:
            print(f"Settings {self.path} not readable ({e}), using defaults.")
            return
        for k, v in data.get("globals", {}).items():
            try:
                if k in self.global_schema:
                    self.globals[k] = self.global_schema[k].validate(v)
            except ValueError:
                pass
        if "language" not in data.get("globals", {}):
            self.globals["language"] = "de"     # installed before there was a language setting: that was German
        i18n.set_language(self.globals.get("language", i18n.DEFAULT))   # migrations below name things in it
        self.loaded_format = int(data.get("format", 1))
        if isinstance(data.get("slots"), list) and data["slots"]:
            raw_slots = data["slots"]
            if int(data.get("format", 1)) < 3:
                raw_slots = self._migrate_v2(raw_slots)
            slots = []
            for raw in raw_slots:
                try:
                    slots.append(self._load_slot(raw))
                except (KeyError, TypeError, ValueError):
                    continue
            if slots:
                self.slots = slots
        uids = [s["uid"] for s in self.slots]
        self.current = data.get("current") if data.get("current") in uids else uids[0]

    def _migrate_v2(self, raw_slots: list) -> list:
        """Migration from format 1/2 (one layout per view, widgets with "show"/"alt", global clock on silence)
        to layouts per state:
        - default: widgets "always" (with their position without a song) and "without song"
        - "With song" (song recognized): widgets "always" and "with song" – only if it differs from the default
        - "Idle" (idle, microphone muted): the clock that used to come on silence – only if "clock on silence after" was on"""
        def norm(raw):
            if "widgets" in raw:
                return [dict(w) for w in raw["widgets"] or [] if isinstance(w, dict) and "type" in w]
            return [{"type": raw["type"], "settings": raw.get("settings")}]     # format 1: one effect
        def geo(w, alt=False):
            g = (w.get("alt") if alt else None) or w
            return {k: g.get(k, d) for k, d in (("x", 0), ("y", 0), ("w", layout.COLS), ("h", layout.ROWS))}
        def clean(w, alt=False, fresh=False):
            out = {k: v for k, v in w.items() if k not in ("show", "alt")}
            out.update(geo(w, alt))
            if fresh:
                out["id"] = layout.new_id()
                out["settings"] = copy.deepcopy(w.get("settings"))
            return out

        # the view that used to come on silence: first one with only a clock, otherwise the first one with a clock
        idle_src = None
        if self.globals.get("idle_after"):
            clocks = [r for r in raw_slots if isinstance(r, dict) and "uid" in r
                      and any(w["type"] == "clock" for w in norm(r))]
            idle_src = next((r for r in clocks if len(norm(r)) == 1), clocks[0] if clocks else None)
        out = []
        for raw in raw_slots:
            if not isinstance(raw, dict) or "uid" not in raw:
                continue
            ws = norm(raw)
            show = {id(w): w.get("show") if w.get("show") in ("always", "track", "no_track") else "always" for w in ws}
            std = [clean(w, alt=True) for w in ws if show[id(w)] in ("always", "no_track")]
            with_track = [w for w in ws if show[id(w)] in ("always", "track")]
            layouts = [{"id": layout.new_id(), "name": i18n.tr(layout.STANDARD), "states": [], "widgets": std or
                        [clean(w) for w in with_track]}]
            if std and (any(show[id(w)] != "always" for w in ws) or any(w.get("alt") for w in ws)):
                layouts.append({"id": layout.new_id(), "name": i18n.tr("With song"), "states": ["track"],
                                "widgets": [clean(w, fresh=True) for w in with_track]})
            if idle_src is not None and idle_src is not raw:
                src_ws = [w for w in norm(idle_src) if w.get("show", "always") != "track"]
                pal = idle_src.get("palette")
                widgets = [clean(w, alt=True, fresh=True) for w in src_ws]
                for w in widgets:
                    if not w.get("palette") and pal != raw.get("palette"):
                        w["palette"] = pal
                layouts.append({"id": layout.new_id(), "name": i18n.tr("Idle"), "states": ["idle", "muted"], "widgets": widgets})
            out.append({**{k: v for k, v in raw.items() if k not in ("widgets", "type", "settings")},
                        "layouts": layouts})
        return out

    def _load_widget(self, raw: dict) -> dict:
        etype = str(raw["type"])
        w = {"id": str(raw.get("id") or layout.new_id()), "type": etype,
             "x": int(raw.get("x", 0)), "y": int(raw.get("y", 0)),
             "w": int(raw.get("w", layout.COLS)), "h": int(raw.get("h", layout.ROWS)),
             "palette": raw.get("palette") if raw.get("palette") in self.palettes else None,
             "opacity": 100, "blend": default_blend(self.effects[etype]) if etype in self.effects else "lighten",
             "hidden": False, "settings": {}}
        layout.check_geometry(w)
        legacy = raw.get("background")         # briefly: "as background" with brightness → bottom layer
        if isinstance(legacy, int) and not isinstance(legacy, bool):
            w["opacity"], w["_bottom"] = max(0, min(100, legacy)), True
        for k in ("opacity", "blend", "hidden"):
            try:
                self._layer_fields({k: raw[k]}, w)
            except (KeyError, ValueError):
                pass
        if etype in self.effects:            # add defaults, drop invalid values
            w["settings"] = {s.key: s.default for s in self.effects[etype].schema}
            for k, v in (raw.get("settings") or {}).items():
                try:
                    w["settings"].update(self._validate_settings(etype, {k: v}))
                except (KeyError, ValueError):
                    pass
        else:                                # plugin missing: keep the values unchanged
            w["settings"] = dict(raw.get("settings") or {})
        return w

    def _load_slot(self, raw: dict) -> dict:
        layouts, seen_states, seen_ids = [], set(), set()
        for i, rl in enumerate(raw.get("layouts") or []):
            if not isinstance(rl, dict):
                continue
            widgets = []
            for rw in rl.get("widgets") or []:
                try:
                    w = self._load_widget(rw)
                except (KeyError, TypeError, ValueError):
                    continue
                if w["id"] in seen_ids:
                    w["id"] = layout.new_id()
                seen_ids.add(w["id"])
                widgets.append(w)
            states = [] if not layouts else [s for s in rl.get("states") or []
                                             if s in layout.STATES and s not in seen_states]
            seen_states.update(states)
            if self.loaded_format < 5:         # layer order: former background at the bottom, floating on top
                rank = lambda w: (0 if w.pop("_bottom", False) else   # noqa: E731
                                  2 if w["type"] in self.effects and self.effects[w["type"]].floating else 1)
                widgets.sort(key=rank)
            for w in widgets:
                w.pop("_bottom", None)
            if not widgets and layouts and rl.get("widgets"):
                continue                       # only missing widgets (plugin gone): drop it, states go to the default
                                               # (layouts deliberately created empty stay)
            layouts.append({"id": str(rl.get("id") or layout.new_id()),
                            "name": str(rl.get("name") or i18n.tr(layout.STANDARD if not layouts else "Layout"))[:MAX_NAME],
                            "states": states, "widgets": widgets})
        if not layouts or not any(lay["widgets"] for lay in layouts):
            raise ValueError("View without widgets")
        name = str(raw.get("name") or layouts[0]["widgets"][0]["type"])[:MAX_NAME]
        return {
            "uid": str(raw["uid"]), "name": name,
            "palette": raw.get("palette") if raw.get("palette") in self.palettes else self.palettes[0],
            "enabled": bool(raw.get("enabled", True)), "layouts": layouts[:layout.MAX_LAYOUTS],
        }

    def save(self):
        data = {"format": 5, "globals": self.globals, "slots": self.slots, "current": self.current}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".settings-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)          # atomic: never a half-written file

    def _commit(self, persist: bool = True):
        self.version += 1
        if persist:
            self.save()

    # ---------- changing (validates, saves, increases the version) ----------
    def update_globals(self, values: dict[str, Any], persist: bool = True):
        with self._lock:
            checked = {}
            for k, v in values.items():
                if k not in self.global_schema:
                    raise KeyError(f"unknown setting \"{k}\"")
                checked[k] = self.global_schema[k].validate(v)
            old_lang = self.globals.get("language")
            self.globals.update(checked)
            if checked.get("language", old_lang) != old_lang:
                self._rename_builtin(old_lang, checked["language"])
                i18n.set_language(checked["language"])
            self._commit(persist)

    def _rename_builtin(self, old: str, new: str):
        """After switching the language: views and layouts that still carry a built-in name ("Spectrum",
        "Default" …) get it in the new language. Names the user typed stay as they are."""
        back = {v: k for k, v in i18n.catalog(old).items()} if old != "en" else {}
        known = set(i18n.catalog("de"))
        def conv(name: str) -> str:
            en = back.get(name, name)
            return i18n.tr(en, new) if en in known else name
        for slot in self.slots:
            slot["name"] = conv(slot["name"])
            for lt in slot["layouts"]:
                lt["name"] = conv(lt["name"])

    def update_slot(self, uid: str, changes: dict):
        """Name, colour, on/off. "settings" applies to the main widget of the default layout (simple list)."""
        with self._lock:
            slot = self.slot(uid)
            new = {}
            if "name" in changes:
                name = str(changes["name"]).strip()
                if not name:
                    raise ValueError("The name must not be empty")
                new["name"] = name[:MAX_NAME]
            if "palette" in changes:
                if changes["palette"] not in self.palettes:
                    raise ValueError(f"unknown palette \"{changes['palette']}\"")
                new["palette"] = changes["palette"]
            if "enabled" in changes:
                if not isinstance(changes["enabled"], bool):
                    raise ValueError("\"enabled\" must be true or false")
                if not changes["enabled"] and not any(
                        s["enabled"] and self.available(s) for s in self.slots if s is not slot):
                    raise ValueError("At least one view must stay switched on")
                new["enabled"] = changes["enabled"]
            settings, main = {}, None
            if "settings" in changes:
                main = layout.main_widget(slot["layouts"][0]["widgets"])
                if main is None or main["type"] not in self.effects:
                    raise ValueError("The widget of this view is not installed")
                settings = self._validate_settings(main["type"], dict(changes["settings"]))
            unknown = set(changes) - {"name", "palette", "enabled", "settings"}
            if unknown:
                raise KeyError(f"unknown field \"{sorted(unknown)[0]}\"")
            slot.update(new)
            if main is not None:
                main["settings"].update(settings)       # in place: the widget sees it immediately
            self._commit()

    def add_slot(self, etype: str = "", template: str = "") -> dict:
        """New view: from a template or with a single widget across the whole display."""
        with self._lock:
            if len(self.slots) >= MAX_SLOTS:
                raise ValueError(f"At most {MAX_SLOTS} views")
            if template:
                slot = self._slot_from_template(template)
            else:
                if etype not in self.effects:
                    raise KeyError(f"unknown widget \"{etype}\"")
                self._check_max(etype)
                slot = self._new_slot(etype)
            self.slots.append(slot)
            self._commit()
            return slot

    def _check_max(self, etype: str, extra: int = 1, skip: dict | None = None):
        e = self.effects.get(etype)
        if e and e.max_slots is not None and sum(
                self.has_type(s, etype) for s in self.slots if s is not skip) + extra > e.max_slots:
            raise ValueError(f"\"{e.name}\" can exist at most {e.max_slots} times")

    @staticmethod
    def _fresh_ids(lay: dict):
        lay["id"] = layout.new_id()
        for w in lay["widgets"]:
            w["id"] = layout.new_id()

    def duplicate_slot(self, uid: str) -> dict:
        with self._lock:
            src = self.slot(uid)
            if len(self.slots) >= MAX_SLOTS:
                raise ValueError(f"At most {MAX_SLOTS} views")
            for t in {w["type"] for w in self.all_widgets(src)}:
                self._check_max(t)
            dup = copy.deepcopy(src)
            dup["uid"] = secrets.token_hex(4)
            for lay in dup["layouts"]:
                self._fresh_ids(lay)
            base = src["name"].rsplit(" ", 1)[0] if src["name"].rsplit(" ", 1)[-1].isdigit() else src["name"]
            dup["name"] = self._free_name(base)
            self.slots.insert(self.slots.index(src) + 1, dup)
            self._commit()
            return dup

    def delete_slot(self, uid: str):
        with self._lock:
            slot = self.slot(uid)
            rest = [s for s in self.slots if s is not slot]
            if not any(s["enabled"] and self.available(s) for s in rest):
                raise ValueError("The last switched-on view cannot be deleted")
            idx = self.slots.index(slot)
            self.slots = rest
            if self.current == uid:
                after = [s for s in rest[idx:] + rest[:idx] if s["enabled"] and self.available(s)]
                self.current = after[0]["uid"]
            self._commit()

    # ---------- layouts of a view ----------
    def add_layout(self, uid: str, from_lid: str | None = None, states: list[str] | None = None,
                   blank: bool = False, template: str | None = None, template_layout: int = 0) -> dict:
        """New layout: empty (blank), from a layout of a template (template + template_layout = index)
        or as a copy (from_lid; without: the default). Optionally assign states right away."""
        with self._lock:
            slot = self.slot(uid)
            if len(slot["layouts"]) >= layout.MAX_LAYOUTS:
                raise ValueError(f"At most {layout.MAX_LAYOUTS} layouts per view")
            taken = {lay["name"] for lay in slot["layouts"]}
            if template:
                t = layout.TEMPLATES.get(template)
                if t is None:
                    raise KeyError(f"unknown template \"{template}\"")
                if not isinstance(template_layout, int) or not 0 <= template_layout < len(t["layouts"]):
                    raise ValueError("\"template_layout\" does not match the template")
                lt = t["layouts"][template_layout]
                widgets = [self._new_widget(w["type"], w["x"], w["y"], w["w"], w["h"], w["settings"])
                           for w in lt["widgets"] if w["type"] in self.effects]
                if not widgets:
                    raise ValueError(f"The widgets needed for \"{t['name']}\" are missing")
                base = t["name"] if lt["name"] == layout.STANDARD else lt["name"]
                dup = self._new_layout(self._free_name(i18n.tr(base), taken), [], widgets)
            elif blank:
                dup = self._new_layout(self._free_name(i18n.tr("Layout"), taken), [], [])
            else:
                src = self.layout_of(slot, from_lid)
                dup = copy.deepcopy(src)
                self._fresh_ids(dup)
                dup["name"] = self._free_name(src["name"] if src is not slot["layouts"][0] else "Layout", taken)
            dup["states"] = []
            slot["layouts"].append(dup)
            if states:
                self._assign(slot, dup, states)
            self._commit()
            return dup

    def _assign(self, slot: dict, lay: dict, states: list) -> None:
        if not isinstance(states, list) or any(s not in layout.STATES for s in states):
            raise ValueError("\"states\" must be a list of " + ", ".join(layout.STATES))
        if lay is slot["layouts"][0]:
            raise ValueError("The default shows all states that no other layout has")
        for other in slot["layouts"][1:]:
            if other is not lay:
                other["states"] = [s for s in other["states"] if s not in states]
        lay["states"] = [s for s in layout.STATES if s in states]

    def update_layout(self, uid: str, lid: str, changes: dict) -> dict:
        """Name and states (states: exactly these; any missing here fall back to the default)."""
        with self._lock:
            slot = self.slot(uid)
            lay = self.layout_of(slot, lid)
            unknown = set(changes) - {"name", "states"}
            if unknown:
                raise KeyError(f"unknown field \"{sorted(unknown)[0]}\"")
            if "name" in changes:
                name = str(changes["name"]).strip()
                if not name:
                    raise ValueError("The name must not be empty")
                lay["name"] = name[:MAX_NAME]
            if "states" in changes:
                self._assign(slot, lay, changes["states"])
            self._commit()
            return lay

    def delete_layout(self, uid: str, lid: str):
        with self._lock:
            slot = self.slot(uid)
            lay = self.layout_of(slot, lid)
            if lay is slot["layouts"][0]:
                raise ValueError("The default layout cannot be deleted")
            slot["layouts"] = [x for x in slot["layouts"] if x is not lay]
            self._commit()

    def set_layout_order(self, uid: str, order: list[str]):
        """Order of the extra layouts (the default stays first)."""
        with self._lock:
            slot = self.slot(uid)
            rest = slot["layouts"][1:]
            if sorted(order) != sorted(x["id"] for x in rest):
                raise ValueError("The order must contain every extra layout exactly once")
            by_id = {x["id"]: x for x in rest}
            slot["layouts"] = slot["layouts"][:1] + [by_id[i] for i in order]
            self._commit()

    # ---------- widgets of a layout ----------
    def add_widget(self, uid: str, etype: str, x: int | None = None, y: int | None = None,
                   w: int | None = None, h: int | None = None, layout_id: str | None = None) -> dict:
        """Add a widget. Without a position: default size at the first free spot."""
        with self._lock:
            slot = self.slot(uid)
            lay = self.layout_of(slot, layout_id)
            e = self.effects.get(etype)
            if e is None:
                raise KeyError(f"unknown widget \"{etype}\"")
            if not self.has_type(slot, etype):
                self._check_max(etype)
            if w is None or h is None:
                w, h = max(e.default_size[0], e.min_size[0]), max(e.default_size[1], e.min_size[1])
            if x is None or y is None:
                floating = self._floating()
                if etype in floating:
                    x, y = 0, 0
                else:
                    # largest fitting size between default and minimum size at the first free spot
                    sizes = sorted(((ww, hh) for ww in range(e.min_size[0], w + 1)
                                    for hh in range(e.min_size[1], h + 1)), key=lambda s: (-s[0] * s[1], -s[1]))
                    for ww, hh in sizes:
                        spot = layout.free_spot(lay["widgets"], ww, hh, floating)
                        if spot is not None:
                            (x, y), w, h = spot, ww, hh
                            break
                    else:
                        x, y = 0, 0                      # no free space: on top as the topmost layer
            widget = self._new_widget(etype, x, y, w, h)
            self._check_layout(lay["widgets"] + [widget])
            # new layer on top, but below floating ones (the notification stays in front)
            pos = len(lay["widgets"])
            if not self.effects[etype].floating:
                while pos and self.effects.get(lay["widgets"][pos - 1]["type"], None) is not None \
                        and self.effects[lay["widgets"][pos - 1]["type"]].floating:
                    pos -= 1
            lay["widgets"].insert(pos, widget)
            self._commit()
            return widget

    def update_widget(self, uid: str, wid: str, changes: dict) -> dict:
        """Position/size (x, y, w, h), own colour (palette, None = the view's), values."""
        with self._lock:
            slot = self.slot(uid)
            lay, widget = self.widget(slot, wid)
            unknown = set(changes) - {"x", "y", "w", "h", "palette", "opacity", "blend", "hidden", "settings"}
            if unknown:
                raise KeyError(f"unknown field \"{sorted(unknown)[0]}\"")
            cand = {**widget, **{k: changes[k] for k in ("x", "y", "w", "h") if k in changes}}
            self._layer_fields(changes, cand)
            if "palette" in changes and changes["palette"] is not None and changes["palette"] not in self.palettes:
                raise ValueError(f"unknown palette \"{changes['palette']}\"")
            settings = {}
            if "settings" in changes:
                if widget["type"] not in self.effects:
                    raise ValueError("This widget is not installed")
                settings = self._validate_settings(widget["type"], dict(changes["settings"]))
            self._check_layout([cand if w is widget else w for w in lay["widgets"]])
            for k in ("x", "y", "w", "h"):
                widget[k] = cand[k]
            if "palette" in changes:
                widget["palette"] = changes["palette"]
            for k in ("opacity", "blend", "hidden"):
                widget[k] = cand[k]
            widget["settings"].update(settings)
            self._commit()
            return widget

    def delete_widget(self, uid: str, wid: str):
        with self._lock:
            slot = self.slot(uid)
            lay, widget = self.widget(slot, wid)
            if len(lay["widgets"]) == 1:
                raise ValueError("A layout needs at least one widget")
            lay["widgets"] = [w for w in lay["widgets"] if w is not widget]
            self._commit()

    def set_widgets(self, uid: str, items: list[dict], layout_id: str | None = None):
        """Whole layout at once (editor "Done"). Known ids keep their values, new ones are created."""
        with self._lock:
            slot = self.slot(uid)
            lay = self.layout_of(slot, layout_id)
            old = {w["id"]: w for w in lay["widgets"]}
            elsewhere = {w["id"] for x in slot["layouts"] if x is not lay for w in x["widgets"]}
            new_list = []
            for it in items:
                if not isinstance(it, dict):
                    raise ValueError("A widget must be an object")
                prev = old.get(str(it.get("id", "")))
                etype = prev["type"] if prev else str(it.get("type", ""))
                if prev is None and etype not in self.effects:
                    raise KeyError(f"unknown widget \"{etype}\"")
                w = dict(prev) if prev else self._new_widget(etype)
                for k in ("x", "y", "w", "h"):
                    if k in it:
                        w[k] = it[k]
                if "palette" in it:
                    if it["palette"] is not None and it["palette"] not in self.palettes:
                        raise ValueError(f"unknown palette \"{it['palette']}\"")
                    w["palette"] = it["palette"]
                self._layer_fields(it, w)
                settings = self._validate_settings(etype, dict(it.get("settings") or {})) if etype in self.effects else {}
                w["_settings"] = settings
                new_list.append(w)
            for t in {w["type"] for w in new_list} - {w["type"] for w in self.all_widgets(slot)}:
                self._check_max(t)
            self._check_layout(new_list)
            for w in new_list:
                prev = old.get(w["id"])
                if prev is not None:
                    w["settings"] = prev["settings"]     # the same dict: the running widget sees the values
                elif w["id"] in elsewhere:
                    w["id"] = layout.new_id()
                w["settings"].update(w.pop("_settings"))
            lay["widgets"] = new_list
            self._commit()

    # ---------- order, selection ----------
    def set_order(self, order: list[str]):
        with self._lock:
            if sorted(order) != sorted(s["uid"] for s in self.slots):
                raise ValueError("The order must contain every view exactly once")
            by_uid = {s["uid"]: s for s in self.slots}
            self.slots = [by_uid[u] for u in order]
            self._commit()

    def set_current(self, uid: str):
        with self._lock:
            slot = self.slot(uid)
            if not self.available(slot):
                raise ValueError("The widgets of this view are not installed")
            self.current = uid
            self._commit()

    def next_view(self) -> str:
        """Next switched-on view (button / space bar)."""
        usable = [s["uid"] for s in self.slots if s["enabled"] and self.available(s)]
        if not usable:
            return self.current
        i = usable.index(self.current) if self.current in usable else -1
        self.set_current(usable[(i + 1) % len(usable)])
        return self.current

    def set_effects(self, effects: list[Effect], added: list[str] = (), removed: list[str] = ()):
        """Set the widget classes anew (plugin installed/removed). Create a view for each new one,
        delete widgets of removed classes (empty layouts and views too). If no usable view is left
        afterwards, a built-in one stays."""
        with self._lock:
            old = self.effects
            self.effects = {e.type: e for e in effects}
            if removed:
                for s in self.slots:
                    for lay in s["layouts"]:
                        lay["widgets"] = [w for w in lay["widgets"] if w["type"] not in removed]
                    s["layouts"] = s["layouts"][:1] + [lay for lay in s["layouts"][1:] if lay["widgets"]]
                self.slots = [s for s in self.slots if self.all_widgets(s)]
            for s in self.slots:
                for lay in s["layouts"]:
                    for i, w in enumerate(lay["widgets"]):
                        # newly available or settings changed → check/complete the values. Otherwise keep the
                        # dict: running widgets read it through ctx.settings.
                        e, o = self.effects.get(w["type"]), old.get(w["type"])
                        if e and (o is None or [x.key for x in e.schema] != [x.key for x in o.schema]):
                            lay["widgets"][i] = self._load_widget(w)
            for t in added:               # only if this widget does not exist anywhere yet
                if (t in self.effects and self.effects[t].auto_add and len(self.slots) < MAX_SLOTS
                        and not any(self.has_type(s, t) for s in self.slots)):
                    self.slots.append(self._new_slot(t))
            if not any(s["enabled"] and self.available(s) for s in self.slots) and self.effects:
                self.slots.append(self._new_slot(next(iter(self.effects))))
            if self.current not in [s["uid"] for s in self.slots if self.available(s)]:
                usable = [s for s in self.slots if s["enabled"] and self.available(s)]
                self.current = (usable[-1] if added and usable else usable[0])["uid"] if usable else ""
            elif added:                                  # show the new view right away
                new = [s for s in self.slots if any(self.has_type(s, t) for t in added)]
                if new:
                    self.current = new[-1]["uid"]
            self._commit()

    def snapshot(self) -> dict:
        """For the web interface. Per layout the states actually shown; per view additionally
        "type"/"settings" of the main widget in the default layout (simple list)."""
        with self._lock:
            slots = []
            for s in self.slots:
                main = layout.main_widget(s["layouts"][0]["widgets"])
                eff = layout.effective_states(s["layouts"])
                slots.append({
                    **s,
                    "layouts": [{**lay, "states": eff[lay["id"]],
                                 "widgets": [{**w, "settings": dict(w["settings"]),
                                              "available": w["type"] in self.effects} for w in lay["widgets"]]}
                                for lay in s["layouts"]],
                    "type": main["type"] if main else "",
                    "settings": dict(main["settings"]) if main else {},
                    "available": self.available(s),
                })
            return {"version": self.version, "globals": dict(self.globals), "slots": slots, "current": self.current}


def global_schema() -> list[Setting]:
    """Settings that apply to the whole stand."""
    return [
        Setting("language", "Language", "choice", i18n.DEFAULT, options=list(i18n.LANGUAGES.items()),
                help="Language of the web interface and the display."),
        Setting("mic_gain", "Microphone gain", "range", 0, min=-20, max=20, step=1, unit="dB",
                help="Raise it if quiet music barely shows or is not recognized. 0 = normal."),
        Setting("range_db", "Dynamic range", "range", 45, min=20, max=70, step=1, unit="dB",
                help="Smaller = the display jumps more, larger = calmer."),
        Setting("bass_db", "Bass", "range", -6, min=-18, max=6, step=1, unit="dB",
                help="How strongly deep notes show in the spectrum. Lower it if the bass covers everything else."),
        Setting("contrast", "Contrast", "range", 0, min=0, max=100, step=5, unit="%",
                help="Higher = the loudest notes stand out, quiet ones step back. 0 = off."),
        Setting("silence_db", "Silence threshold", "range", -60, min=-90, max=-20, step=1, unit="dBFS",
                help="Anything quieter than this level counts as silence."),
        Setting("wled", "Send to WLED lights", "bool", False,
                help="Lights with WLED in the same network move to the music. In WLED, set AudioReactive to receive. "
                     "Only the spectrum is sent, never a recording."),
        Setting("idle_after", "Idle after", "range", 30, min=0, max=600, step=5, unit="s",
                help="How long silence, background noise or conversation lasts until the \"idle\" state applies. 0 = never."),
    ]
