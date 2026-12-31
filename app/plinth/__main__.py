"""Start the display app:  python -m plinth [options]

Starts the display and (unless --no-web) the web interface in the same process.
Keys (on a Mac): space = next view, C = colour, F = FPS/level, Q/Esc = quit
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time

from . import HEIGHT, WIDTH
from .output import Output
from .surfaces import solid

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUTED_SHOW = 8.0       # s: this long the "muted" layout is shown before a title from a title source comes back
DEFAULT_WEB_DIR = os.path.join(APP_DIR, "..", "web", ".output", "public")


def parse_args():
    from .settings import DEFAULT_PATH

    p = argparse.ArgumentParser(prog="plinth")
    p.add_argument("--source", choices=["mic", "test", "quiet"], default="mic",
                   help="audio source (quiet = test signal at −80 dB, for checking the idle view)")
    p.add_argument("--device", default=None, help="input device (name or number, see --list-devices)")
    p.add_argument("--list-devices", action="store_true")
    p.add_argument("--samplerate", type=int, default=48000)
    p.add_argument("--bands", type=int, default=64)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--config", default=DEFAULT_PATH, help="settings file (JSON)")
    p.add_argument("--recognition-config", default=None,
                   help="music recognition file (default ~/.config/plinth/recognition.json; for testing use your "
                        "own, so that no real service is asked)")
    p.add_argument("--view", default=None, help="start view: name or effect (e.g. vu), overrides the saved one")
    p.add_argument("--views-dir", action="append", default=[],
                   help="additional folder with your own views (can be given several times)")
    p.add_argument("--list-views", action="store_true", help="list the views found")
    p.add_argument("--plugins-dir", default=None, help="plugins folder (default ~/.config/plinth/plugins)")
    p.add_argument("--safe-mode", action="store_true",
                   help="built-in views only (set by the launcher itself after repeated crashes)")
    p.add_argument("--idle-after", type=float, default=None, help="overrides \"Idle after\" (s)")
    p.add_argument("--silence-db", type=float, default=None, help="overrides the silence threshold (dBFS)")
    p.add_argument("--no-web", action="store_true", help="without the web interface")
    p.add_argument("--web-host", default="127.0.0.1", help="0.0.0.0 = reachable on the whole network")
    p.add_argument("--web-port", type=int, default=8080)
    p.add_argument("--web-dir", default=DEFAULT_WEB_DIR, help="built web interface")
    p.add_argument("--auth-file", default=None, help="password file (default ~/.config/plinth/auth.json)")
    p.add_argument("--reset-flag", default=None,
                   help="reset file for a forgotten password (default /boot/firmware/plinth-reset)")
    p.add_argument("--no-auth", action="store_true",
                   help="without a password (development only, only together with --web-host 127.0.0.1)")
    p.add_argument("--scale", type=float, default=1.0, help="window size on a Mac (0.5 = half)")
    p.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0,
                   help="rotate the output (the panel is natively portrait: 90 or 270 on the Pi)")
    p.add_argument("--fullscreen", action="store_true")
    p.add_argument("--stats", type=float, default=0, metavar="SEC",
                   help="every SEC seconds write the frame rate and computing time per frame to the log")
    p.add_argument("--screenshot", metavar="PNG", help="save after --frames frames and quit")
    p.add_argument("--frames", type=int, default=90)
    return p.parse_args()


NO_MIC_NOTE_SECONDS = 30.0      # this long the display says that there is no microphone


class _Timestamps:
    """Puts the time in front of every output line (for tests on a Mac in the terminal).
    Not needed on the Pi (systemd): journald adds the time there itself."""

    def __init__(self, stream):
        self._s, self._bol = stream, True

    def write(self, text: str) -> int:
        out = []
        for part in text.splitlines(keepends=True):
            if self._bol and part.strip():
                t = time.time()
                out.append(time.strftime("%H:%M:%S", time.localtime(t)) + f".{int(t % 1 * 10)}  ")
            out.append(part)
            self._bol = part.endswith("\n")
        return self._s.write("".join(out)) and len(text)

    def __getattr__(self, name):
        return getattr(self._s, name)


def main():
    args = parse_args()
    if sys.stdout.isatty() or os.environ.get("PLINTH_TIMESTAMPS"):
        sys.stdout = _Timestamps(sys.stdout)
        sys.stderr = _Timestamps(sys.stderr)
    if args.list_devices:
        from .audio import list_devices
        print(list_devices())
        return
    from .plugins import DEFAULT_DIR as PLUGINS_DIR, PluginManager
    safe_mode = args.safe_mode or os.environ.get("PLINTH_SAFE_MODE") == "1"
    plugins = PluginManager(args.plugins_dir or PLUGINS_DIR, safe_mode)
    if args.list_views:
        from .views.loader import discover
        for cls in discover(args.views_dir, plugins=plugins, safe_mode=safe_mode):
            print(f"{cls.id:12s} {cls.name:16s} (order {cls.order}, {cls.__module__})")
        return
    if args.screenshot:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

    import io

    import pygame

    from . import fonts
    from .analysis import Analyzer
    from .audio import MicSource, TestSource
    from . import beat, i18n, listening, loudness, status as status_mod
    from .palettes import BY_ID, PALETTES
    from .settings import Effect, SettingsStore, default_blend, global_schema
    from .views import API_VERSION, ViewContext
    from .views.loader import discover

    # ---------- effects and settings ----------
    effects = {c.id: c for c in discover(args.views_dir, plugins=plugins, safe_mode=safe_mode)}
    store = SettingsStore(
        args.config, global_schema(),
        [Effect.of(c) for c in effects.values()],
        [p.id for p in PALETTES])
    overrides = {k: v for k, v in (("idle_after", args.idle_after), ("silence_db", args.silence_db)) if v is not None}
    if overrides:
        store.update_globals(overrides, persist=False)
    if args.view:
        match = [s for s in store.slots if args.view in (s["uid"], s["name"]) or store.has_type(s, args.view)]
        if match:
            store.current = match[0]["uid"]

    # ---------- audio and display ----------
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    if args.source == "test":
        source = TestSource(args.samplerate)
    elif args.source == "quiet":
        source = TestSource(args.samplerate, level_db=-80.0)
    else:
        from .system import detect_mic
        source = MicSource(device, args.samplerate, detect=detect_mic)
    source.trim_db = store.globals["mic_gain"]
    print(f"Audio source: {source.name}")
    beat.TRACKER.attach(source, args.samplerate)
    status_at = 0.0   # beat: only computes while a widget asks for it

    # ---------- music recognition (off until someone switches it on in the web interface) ----------
    from .recognition import RecognitionService
    recognition = RecognitionService(source, **({"path": args.recognition_config} if args.recognition_config else {}))
    recognition.set_sources(plugins.sources)
    recognition.set_recognizers(plugins.recognizers)
    from .discogs import COLLECTION as DISCOGS          # own collection (widget "Discogs collection")
    DISCOGS.configure(os.path.join(os.path.dirname(os.path.abspath(recognition.path)), "discogs"))
    # migration: old track display of the app and fixed note "Microphone off" → notifications/layouts
    legacy = recognition.legacy_display or {}
    if store.migrate_notify(legacy.get("display", "off"), legacy.get("overlay")):
        print(f"Settings migrated: track display \"{legacy.get('display', 'off')}\" → layouts")
    if recognition.legacy_display is not None:
        recognition.drop_legacy_display()
    recognition.start()
    view_w, view_h = WIDTH, HEIGHT      # area for views

    if os.environ.get("SDL_VIDEODRIVER", "").lower() == "kmsdrm":
        # On the Pi (KMS/DRM without a window system): output the image via OpenGL ES. Without it SDL creates a
        # framebuffer with an alpha channel that stays invisible – the display stays black.
        os.environ.setdefault("SDL_FRAMEBUFFER_ACCELERATION", "opengles2")
        # Renderer for the rotated texture (output.py): otherwise SDL picks "opengl" (desktop GL via Mesa/vc4) –
        # there every texture stays invisible, only clear() shows up (checked on the display).
        os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
        # The boot splash with its loading animation runs until here (setup.sh holds back plymouth-quit); end it now,
        # the last image stays until the app shows its first frame.
        # Must happen before pygame.init(): while Plymouth holds the display, SDL starts without video.
        try:
            import subprocess
            subprocess.run(["sudo", "-n", "/usr/local/lib/plinth/helper", "splash-quit"], timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    pygame.init()
    pygame.display.set_caption("plinth")
    canvas = solid((WIDTH, HEIGHT))
    output = Output((WIDTH, HEIGHT), args.rotate, args.fullscreen, args.scale)
    if args.fullscreen:
        pygame.mouse.set_visible(False)
    print(f"Output: {output.mode}")

    # after an update: show at once what is happening (the views need a few more seconds)
    from . import update_screen as upd
    upd_screen = upd.UpdateScreen((WIDTH, HEIGHT))
    upd_state: dict = {}
    if os.environ.get("PLINTH_ROOT"):
        try:
            with open(os.path.join(os.environ["PLINTH_ROOT"], "state", "update.json"), encoding="utf-8") as f:
                upd_state = json.load(f)
        except (OSError, ValueError):
            upd_state = {}
    upd_trial = upd_state.get("pending") or None           # this start is the trial run of a new version
    upd_result = None                                       # {"screen", "until"}: result shown after the start
    last = upd_state.get("last_result") or {}
    if not upd_trial and last and not last.get("ok") and time.time() - float(last.get("at") or 0) < 120:
        upd_result = {"screen": upd.result_screen(last), "until": None}     # rolled back just now
    if upd_trial:
        output.present(upd_screen.draw(upd.start_screen(upd_trial.get("to") or "", bool(upd_trial.get("rollback"))),
                                       time.monotonic()))
    print(f"Font: {fonts.source()}")

    analyzer = Analyzer(args.samplerate, bands=args.bands,
                        range_db=store.globals["range_db"], silence_db=store.globals["silence_db"],
                        bass_db=store.globals["bass_db"], contrast=store.globals["contrast"])

    from .lightsync import LightSync
    lights = LightSync(source, args.samplerate)
    lights.silence_db = store.globals["silence_db"]
    lights.enabled = store.globals["wled"]

    # ---------- views (each list entry is a layout made of widgets) ----------
    from .layout import STATES, SlotRenderer, TEMPLATES, resolve
    renderers: dict[tuple[str, str], SlotRenderer] = {}     # (uid, layout id) → renderer with the widget instances

    def make_widget(w: dict, size: tuple[int, int], pal):
        ctx = ViewContext(size, pal, args.bands, args.samplerate, w["settings"])
        return effects[w["type"]](ctx)

    editor: dict = {}       # editor open in the web interface: {"uid", "layout", "state", "until", "since"}

    def editor_on() -> bool:
        return (bool(editor) and time.monotonic() < editor.get("until", 0)
                and any(k[0] == editor.get("uid") for k in renderers))

    def shown_track():
        """Song for widgets: the recognized one; in the editor only in state "song recognized", falling back to the sample title."""
        if editor_on():
            if editor.get("state") != "track":
                return None
            return recognition.track or recognition.sample_track(editor.get("since", 0))
        return recognition.track

    def palette_for(pid: str):
        if pid == "cover":            # colours of the recognized cover, otherwise a substitute
            t = shown_track()
            return t.colors if t is not None and t.colors is not None else BY_ID["cover"]
        return BY_ID[pid]

    def view_colors(slot: dict, layout: dict) -> tuple | None:
        """Colours of a view for lamps: the scheme of its largest widget that has one. None: no scheme (fire, snow …),
        empty: from the cover, but there is none at the moment."""
        own = [w for w in layout["widgets"] if not w.get("hidden") and w["type"] in effects
               and getattr(effects[w["type"]], "uses_palette", True) and not getattr(effects[w["type"]], "floating", False)]
        if not own:
            return None
        pid = max(own, key=lambda w: w["w"] * w["h"])["palette"] or slot["palette"]
        if pid == "cover":
            t = shown_track()
            return t.light_colors if t is not None else ()
        return BY_ID[pid].top, BY_ID[pid].bottom

    def sync_views():
        """Adapt the renderers to the list (one per layout): create/remove widgets, position, colour, values."""
        keys = set()
        for slot in store.slots:
            if not store.available(slot):
                continue
            for lay in slot["layouts"]:
                key = (slot["uid"], lay["id"])
                keys.add(key)
                r = renderers.get(key)
                if r is None:
                    r = renderers[key] = SlotRenderer(f"{slot['uid']}/{lay['name']}", (view_w, view_h), make_widget)
                r.sync(lay["widgets"], lambda w, slot=slot: palette_for(w["palette"] or slot["palette"]), set(effects))
        for key in list(renderers):
            if key not in keys:
                del renderers[key]

    def reload_effects(change: dict):
        """Plugin installed/changed/removed: reload the effects without restarting the app."""
        classes = discover(args.views_dir, plugins=plugins, safe_mode=safe_mode)
        old = dict(effects)
        effects.clear()
        effects.update({c.id: c for c in classes})
        recognition.set_recognizers(plugins.recognizers)
        recognition.set_sources(plugins.sources)
        store.set_effects([Effect.of(c) for c in classes],
                          change.get("added", []), change.get("removed", []))
        if any(effects.get(t) is not c for t, c in old.items()) or set(effects) != set(old):
            renderers.clear()           # classes reloaded: create all widgets anew (rare, short)
        sync_views()

    sync_views()
    print("Views: " + ", ".join(f"{s['name']} ({' | '.join('+'.join(w['type'] for w in lay['widgets']) for lay in s['layouts'])})"
                                    for s in store.slots))

    # ---------- web interface ----------
    status: dict = {}
    preview = {"jpeg": b""}             # scaled-down display image for the web interface
    web = None
    from .updater import RESTART_CODE, Updater, health_ok
    updater = Updater()
    from .system import System, mic_switch
    system = System(can_restart_app=updater.installed)
    if system.simulated:
        print("System: restart/shut down/name are only simulated (helper missing)")
    from .control import Control
    from .wifi import WifiManager
    from .wifi_screen import POWER_HINT_SECONDS, WIFI_HINT_SECONDS, WifiScreen
    wifi = WifiManager(os.path.dirname(os.path.abspath(args.config)))
    wifi.start()
    if wifi.simulated:
        print("Wi-Fi: setup hotspot only simulated (no NetworkManager/helper)")
    wifi_screen = WifiScreen((WIDTH, HEIGHT))

    def press_next():                 # short button press: next in the list, ends the idle view
        store.next_view()
    # both dots held (button service): first a note "keep holding", 3 s later the Wi-Fi setup
    wifi_hint = {"at": None, "kind": "wifi"}       # note "keep holding" from the button service
    hint_seconds = {"wifi": WIFI_HINT_SECONDS, "power": POWER_HINT_SECONDS}

    def hint_on(kind: str):
        wifi_hint.update(at=time.monotonic(), kind=kind)

    def hint_off():
        wifi_hint["at"] = None

    def wifi_setup():
        hint_off()
        wifi.start_setup()

    def poweroff():
        hint_off()
        system.poweroff()
    Control({"next": press_next, "poweroff": poweroff, "reboot": system.reboot,
             "wifi-setup": wifi_setup, "wifi-hint": lambda: hint_on("wifi"), "wifi-hint-off": hint_off,
             "power-hint": lambda: hint_on("power"), "power-hint-off": hint_off}).start()
    print(f"Version {updater.version}" + ("" if updater.installed else " (development folder, no updates)"))

    def meta() -> dict:
        return {
            "api_version": API_VERSION,
            "source": source.name,
            "global_schema": [s.to_json() for s in store.global_schema.values()],
            "effects": [{"type": c.id, "name": c.name or c.id, "order": c.order,
                         "max_slots": getattr(c, "max_slots", None),
                         "builtin": c.__module__.startswith("plinth.views."),
                         "category": getattr(c, "category", "klang"),
                         "min_size": list(getattr(c, "min_size", (4, 2))),
                         "default_size": list(getattr(c, "default_size", (8, 6))),
                         "aspect": getattr(c, "aspect", None),
                         "needs_track": bool(getattr(c, "needs_track", False)),
                         "floating": bool(getattr(c, "floating", False)),
                         "uses_palette": bool(getattr(c, "uses_palette", True)),
                         "transparent": bool(getattr(c, "transparent", False)),
                         "default_blend": default_blend(c),
                         "settings_schema": [s.to_json() for s in c.settings_schema]}
                        for c in sorted(effects.values(), key=lambda c: (c.order, c.name))],
            "grid": {"cols": 24, "rows": 6},
            "states": list(STATES),
            "templates": [{"id": k, "name": t["name"], "palette": t.get("palette"),
                           "layouts": [{"name": lay["name"], "states": lay["states"],
                                        "widgets": [{kk: w[kk] for kk in ("type", "x", "y", "w", "h")}
                                                    for w in lay["widgets"]]} for lay in t["layouts"]],
                           "available": any(w["type"] in effects for w in t["layouts"][0]["widgets"])}
                          for k, t in TEMPLATES.items()],
            "palettes": [p.to_json() for p in PALETTES],
            "safe_mode": safe_mode,
        }

    if not args.no_web and not args.screenshot:
        from .auth import DEFAULT_PATH as AUTH_PATH, DEFAULT_RESET_FLAG, Auth
        from .web import WebServer
        auth = None if args.no_auth else Auth(args.auth_file or AUTH_PATH, args.reset_flag or DEFAULT_RESET_FLAG)
        web = WebServer(store, meta, lambda: status, lambda: preview["jpeg"],
                        os.path.abspath(args.web_dir), auth, args.web_host, args.web_port, updater, system,
                        plugins, recognition, editor, wifi)
        web.start()
        updater.start_background()

    def make_preview(surf, big: bool = False):
        div = 2 if big else 4           # sharper in the editor: the grid lies directly on top
        if big:
            small = pygame.transform.smoothscale(surf, (WIDTH // div, HEIGHT // div))
        else:   # halve roughly first, then smooth: ≈ 4× cheaper on the Pi, hardly visible in the small image
            half = pygame.transform.scale(surf, (WIDTH // 2, HEIGHT // 2))
            small = pygame.transform.smoothscale(half, (WIDTH // div, HEIGHT // div))
        buf = io.BytesIO()
        try:
            pygame.image.save(small, buf, "preview.jpg")
        except (pygame.error, ValueError):
            buf = io.BytesIO()
            pygame.image.save(small, buf, "preview.png")
        preview["jpeg"] = buf.getvalue()

    # ---------- main loop ----------
    seen_version = store.version
    seen_lang = i18n.language()
    seen_track = recognition.track_version
    seen_editor = seen_look = None
    idle = False                      # state "idle": only silence, noise or conversation for a while
    quiet_for = loud_for = no_signal_for = muted_for = 0.0
    from .speech import MusicHold, SpeechDetector
    own_speech = SpeechDetector(args.samplerate)   # detect speech when the music recognition doesn't
    own_hold = MusicHold()                         # … and whether music is probably still playing under it
    talking = False
    state = "no_track"
    show_info = False
    font = fonts.font(22)
    clock = pygame.time.Clock()
    last = time.monotonic()
    last_preview = 0.0
    frame_no = 0
    shown = None

    import numpy as np
    from . import events as ev_mod
    event_log = ev_mod.EventLog()        # new song, mic off/on, preview → frame.events for widgets
    seen_notify = editor.get("notify", 0)
    mic_state, mic_checked = mic_switch(), 0.0
    lights.muted = mic_state == "off"
    big_font, small_font = fonts.font(44, "Light"), fonts.font(24)
    terminating = False

    def on_term(_sig, _frame):        # systemd stops the service (shutdown, restart, update)
        nonlocal running, terminating
        terminating, running = True, False
    signal.signal(signal.SIGTERM, on_term)

    def draw_overlay(ov) -> pygame.Surface:
        """Own screen instead of a console: calm, black, one line."""
        surf = solid((WIDTH, HEIGHT))
        surf.fill((0, 0, 0))
        dim = ov["kind"] == "poweroff"
        t = big_font.render(ov["text"], True, (90, 90, 90) if dim else (170, 170, 170))
        surf.blit(t, t.get_rect(center=(WIDTH // 2, HEIGHT // 2 - (18 if dim else 0))))
        if dim:
            h = small_font.render(i18n.tr("Press the button on the right to switch on"), True, (55, 55, 55))
            surf.blit(h, h.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 36)))
        if ov.get("simulated"):
            h = small_font.render(i18n.tr("simulated"), True, (70, 70, 70))
            surf.blit(h, (16, 10))
        return surf

    healthy = False                   # health report to the launcher (trial run after an update)
    running = True
    st_t0, st_cpu, st_n = time.monotonic(), time.process_time(), 0     # for --stats
    while running:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_q, pygame.K_ESCAPE):
                    running = False
                elif ev.key == pygame.K_SPACE:
                    store.next_view()
                elif ev.key == pygame.K_c:       # next colour for the current view
                    ids = [p.id for p in PALETTES]
                    cur = store.slot(store.current)["palette"]
                    store.update_slot(store.current, {"palette": ids[(ids.index(cur) + 1) % len(ids)]})
                elif ev.key == pygame.K_f:
                    show_info = not show_info

        # plugin installed/removed (triggered from the web thread, executed here)
        if plugins.reload_requested is not None:
            change = plugins.take_reload()
            if change is not None:
                reload_effects(change)

        # apply changes from the web or keyboard (here in the display thread, never in the web thread)
        if store.version != seen_version:
            seen_version = store.version
            if i18n.language() != seen_lang:  # other language: build all widgets anew (their texts are prepared)
                seen_lang = i18n.language()
                renderers.clear()
            sync_views()
            source.trim_db = store.globals["mic_gain"]
            analyzer.range_db = store.globals["range_db"]
            analyzer.silence_db = store.globals["silence_db"]
            analyzer.bass_db = store.globals["bass_db"]
            analyzer.contrast = store.globals["contrast"]
            lights.silence_db = store.globals["silence_db"]
            lights.enabled = store.globals["wled"]
            idle = False              # deliberate operation ends idle …
            quiet_for = 0.0           # … and restarts the waiting time

        now = time.monotonic()
        dt, last = now - last, now
        if now - mic_checked > 1.0:   # microphone switch (file from the button service), once per second
            mic_checked, new_mic = now, mic_switch()
            if new_mic != mic_state and "off" in (new_mic, mic_state):
                event_log.add(ev_mod.MIC_OFF if new_mic == "off" else ev_mod.MIC_ON)
            mic_state = new_mic
            lights.muted = mic_state == "off"
        samples = source.latest(analyzer.n_fft)
        if mic_state == "off":        # switch off: hear nothing
            samples = np.zeros_like(samples)
        frame = analyzer.process(samples, dt)
        recognition.feed(frame.silent, mic_state != "off", dt, analyzer.band_db, frame.level_db, analyzer.power)
        in_editor = editor_on()
        if now - status_at > 1.0:     # device state for indicators, once per second
            status_at = now
            status_mod.update_fast(mic_state, updater, recognition, in_editor)
        if (in_editor, editor.get("state")) != seen_editor:   # editor opened/closed or state changed
            seen_editor = (in_editor, editor.get("state"))
            idle = False
            sync_views()
        track = shown_track()
        frame.track = track
        if recognition.track_version != seen_track:     # new title: take over cover colours, report it
            seen_track = recognition.track_version
            sync_views()                # widgets with "From the cover" get the new colours
            if recognition.track is not None:
                event_log.add(ev_mod.TRACK, track=recognition.track)
        if editor.get("notify", 0) != seen_notify:     # "Show on the display now" in the editor
            seen_notify = editor.get("notify", 0)
            event_log.add(ev_mod.PREVIEW, track=recognition.track or recognition.sample_track(now))
        frame.events = event_log.recent(now)
        beat.TRACKER.muted = mic_state == "off"
        loudness.LOG.add(now, frame.level_db if mic_state != "off" else loudness.FLOOR_DB, dt)   # song history

        # idle: after a while of only silence, background noise or conversation without music; music (> 1 s) ends it
        if recognition.config["service"] != "off" and mic_state != "off":
            talking = recognition.speech          # the recognition evaluates speech anyway
            over_music = recognition.music_likely
        else:
            talking = mic_state != "off" and own_speech.update(analyzer.power, dt)
            over_music = own_hold.update(frame.silent or mic_state == "off", talking or own_speech.looks_like, dt)
        quiet = frame.silent or (talking and not over_music)      # talking over music is not idle
        # listening time for the listening stats: during conversation only when the song is known
        listening.LOG.feed(mic_state != "off" and not frame.silent
                           and (not talking or recognition.track is not None), dt)
        quiet_for = quiet_for + dt if quiet else 0.0
        loud_for = 0.0 if quiet else loud_for + dt
        idle_after = store.globals["idle_after"]
        if idle_after and not idle and quiet_for > idle_after:
            idle = True
        elif idle and (loud_for > 1.0 or not idle_after):
            idle = False
        muted_for = muted_for + dt if mic_state == "off" else 0.0
        # A title source (e.g. Sonos) knows the song without the microphone: show it even when the microphone is
        # muted (after a moment, so that the "muted" layout is seen) or when it is quiet at the stand.
        streaming = recognition.streaming and (mic_state != "off" or muted_for > MUTED_SHOW)
        state = ("track" if streaming else "muted" if mic_state == "off" else "idle" if idle else
                 "track" if recognition.track is not None else "no_track")

        selected = store.current if any(k[0] == store.current for k in renderers) else next(
            (k[0] for k in renderers), None)
        uid, shown_state = selected, state
        if in_editor:                   # editor open: exactly this layout, without overlays
            uid, shown_state = editor["uid"], editor.get("state") or "no_track"
        slot_now = next((s for s in store.slots if s["uid"] == uid), None)
        lay_now = None
        if slot_now is not None:
            lay_now = resolve(slot_now["layouts"], shown_state)
            if in_editor and editor.get("layout"):
                lay_now = next((x for x in slot_now["layouts"] if x["id"] == editor["layout"]), lay_now)
        widgets_now = lay_now["widgets"] if lay_now else []
        look = (uid, lay_now and lay_now["id"], store.version, recognition.track_version, seen_editor)
        if web is not None and look != seen_look:       # another view, colour or song: lights may follow (devices.py)
            colors_now = view_colors(slot_now, lay_now) if lay_now else None
            # no song: lights keep the last cover's colours for a moment, but not those of another view
            web.view_colors = colors_now or (() if colors_now is not None and seen_look and seen_look[0] == uid else None)
            seen_look = look
        view = renderers.get((uid, lay_now["id"])) if lay_now else None
        if view is not None and view is not shown:
            shown = view
            view.activate()

        if view is not None:
            view.draw(canvas, widgets_now, frame, dt, font)
        else:
            canvas.fill((0, 0, 0))
            name = slot_now["name"] if slot_now else "–"
            msg = font.render(i18n.tr("View \"{name}\" is not available – details in the log", name=name), True, (160, 70, 60))
            canvas.blit(msg, msg.get_rect(center=(view_w // 2, view_h // 2)))

        # notes on a copy, so that they don't smear in views with afterglow
        out = canvas
        no_signal_for = 0.0 if mic_state == "off" else (no_signal_for + dt if frame.no_signal else 0.0)
        no_mic = no_signal_for > 1.5 and not getattr(source, "found", True)
        # without a microphone only for a while: clock, records or titles from Sonos work without one
        note = 1.5 < no_signal_for and not (no_mic and no_signal_for > NO_MIC_NOTE_SECONDS)
        if note or show_info:
            out = canvas.copy()
        if note:
            msg = font.render(i18n.tr("No microphone found") if no_mic else
                              i18n.tr("No signal from \"{name}\" – microphone access allowed?", name=source.name), True, (140, 140, 140))
            out.blit(msg, msg.get_rect(center=(WIDTH // 2, HEIGHT // 2)))
        if wifi.screen and not in_editor:       # Wi-Fi setup: what to do next instead of the views
            out = wifi_screen.draw(wifi, i18n.language())
        hint_at = wifi_hint["at"]
        hint_len = hint_seconds[wifi_hint["kind"]]
        if hint_at is not None and now - hint_at > hint_len + 2:
            wifi_hint["at"] = hint_at = None        # button service gone quiet: don't keep the note
        if hint_at is not None:
            out = wifi_screen.hint(min(1.0, (now - hint_at) / hint_len), i18n.language(), wifi_hint["kind"])
        upd_now = upd.job_screen(updater.job, (updater.available or {}).get("version"))
        if upd_now is None and upd_result is not None:
            if upd_result["until"] is None:
                upd_result["until"] = now + upd.RESULT_SECONDS[not upd_result["screen"].get("bad")]
            if now < upd_result["until"]:
                upd_now = upd_result["screen"]
            else:
                upd_result = None
        if upd_now is not None and not in_editor:
            out = upd_screen.draw(upd_now, now)
        if system.overlay:
            out = draw_overlay(system.overlay)
        if show_info:
            name = store.slot(uid)["name"] if uid else "–"
            txt = f"{clock.get_fps():4.1f} fps   {frame.level_db:6.1f} dBFS   {name}"
            if frame.silent:
                txt += "   silence"
            out.blit(font.render(txt, True, (160, 160, 160)), (16, 10))

        # preview for the web interface: only when someone is watching, at most 5 × per second
        if web is not None and web.clients and now - last_preview > (0.12 if in_editor else 0.2):
            last_preview = now
            make_preview(out, big=in_editor)

        output.present(out)

        # status for the live channel of the web interface (swapping a dict is thread-safe)
        status = {
            "shown": uid, "selected": selected, "idle": idle, "state": state,
            "layout": lay_now["id"] if lay_now else None,
            "level_db": round(max(float(frame.level_db), -120.0), 1),
            "silent": bool(frame.silent), "no_signal": no_signal_for > 1.5,
            "fps": round(clock.get_fps(), 1),
            "broken": sorted({k[0] for k, r in renderers.items() if r.broken}),
            "mic": mic_state,
            "wifi": wifi.state,
            "overlay": system.overlay["kind"] if system.overlay else None,
            "recognition": recognition.status(),
        }

        frame_no += 1
        if not healthy and frame_no >= 10 * args.fps and (web is None or web.ready):
            healthy = True
            health_ok()
            if upd_trial and upd_result is None:          # the launcher accepts this version now
                upd_result = {"screen": upd.result_screen({"ok": True, "to": upd_trial.get("to"),
                                                           "rollback": upd_trial.get("rollback")}), "until": None}
            if updater.installed:       # one-click update: bring helper, splash, services … along (system/apply.sh)
                system.apply_system_parts(updater.version, updater.root)
        if updater.restart_requested or system.restart_requested:
            running = False
        if args.screenshot and frame_no >= args.frames:
            pygame.image.save(out, args.screenshot)
            print(f"Saved: {args.screenshot} (state {state}, layout \"{lay_now['name'] if lay_now else '–'}\")")
            running = False
        if args.stats:
            st_n += 1
            if now - st_t0 >= args.stats:
                cpu = time.process_time() - st_cpu
                name = store.slot(uid)["name"] if uid else "–"
                print(f"Performance: {st_n / (now - st_t0):4.1f} fps, CPU {1000 * cpu / st_n:5.1f} ms/frame "
                      f"({100 * cpu / (now - st_t0):3.0f} % of a core), view \"{name}\", state {state}")
                st_t0, st_cpu, st_n = now, time.process_time(), 0
        clock.tick(args.fps if wifi_hint["at"] is not None or upd_now is not None
                   else min(args.fps, view.fps(widgets_now, args.fps) if view is not None else args.fps))

    if terminating and not system.overlay:   # dark when stopping instead of a frozen image
        output.black()
    source.close()
    listening.LOG.save()                     # don't lose the listening time since the last save
    pygame.quit()
    if updater.restart_requested or system.restart_requested:
        sys.exit(RESTART_CODE)


if __name__ == "__main__":
    main()
