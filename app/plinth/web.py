"""Web backend: JSON API and live channel (WebSocket) for the web interface; also serves the built
interface (web → .output/public).

Runs in its own thread with its own asyncio loop next to the display app. It only changes the
SettingsStore; the display app applies changes in its own thread (it checks store.version).

Terms: effect = view plugin (type), view = entry of the list (uid) with name, colour, values.

API (answers are JSON; errors as {"error": "..."} with status 400/404):
  GET    /api/state                    everything for the interface: effects, palettes, settings, status
  PATCH  /api/settings                 {"range_db": 40, ...}                       global settings
  POST   /api/slots                    {"type": "spectrum"} | {"template": "cover_spectrum"}  add a view
  POST   /api/slots/{uid}/layouts      {"from"?: lid, "states"?: [...]}             duplicate a layout (without from: default)
                                        {"blank": true} | {"template": id, "template_layout": i}   new: empty / from a template
  PATCH  /api/slots/{uid}/layouts/{lid} {"name"?, "states"?: ["track", ...]}       states: exactly these (they move here)
  DELETE /api/slots/{uid}/layouts/{lid}                                            (not the default)
  PUT    /api/slots/{uid}/layouts/order {"order": [lid, ...]}                     extra layouts (the default stays first)
  PUT    /api/slots/{uid}/widgets      {"layout"?: lid, "widgets": [{id?, type?, x, y, w, h, palette?, settings?}]}
                                       whole layout (without layout: default)
  POST   /api/slots/{uid}/widgets      {"type", "layout"?, "x"?, "y"?, "w"?, "h"?}   add a widget (otherwise at a free spot)
  PATCH  /api/slots/{uid}/widgets/{wid} {"x"?, "y"?, "w"?, "h"?, "palette"?, "settings"?}
  DELETE /api/slots/{uid}/widgets/{wid}
  States: muted (microphone muted), idle, track (song recognized), no_track (song not recognized).
  PATCH  /api/slots/{uid}              {"name"?, "palette"?, "enabled"?, "settings"?: {...}}
  POST   /api/slots/{uid}/duplicate                                               duplicate a view
  DELETE /api/slots/{uid}                                                         delete a view
  PUT    /api/slots/order              {"order": [uid, ...]}
  PUT    /api/current                  {"uid": "..."}                              show a view
  POST   /api/next                                                                next view (like the button)
  POST   /api/editor/notify            trigger the notifications in the shown layout once (preview)
  POST   /api/editor                   {"uid": "…"|null, "layout"?: lid, "state"?: state}  editor open: the display shows
                                       this layout (without layout: the one for the state) in the state (track: with a sample song),
                                       renew every 5 s, otherwise back after 15 s
  WS     /api/live                     Text: {"type": "status", ...} ~10×/s, {"type": "changed", "version": n}
                                       binary: JPEG preview of the display (480 × 120), ~5×/s
All changing calls answer with the new settings state (like "settings" in /api/state).

Access (auth.py): everything under /api/ except the following needs a login (cookie "np_session"),
otherwise 401. Changing calls and the live channel are only accepted from our own page (origin check).
  GET    /api/auth                     {"setup_required": bool, "logged_in": bool, "instance": "…", "language": "en"}
  GET    /api/i18n                     {"language": "de", "languages": {...}, "messages": {english: translation}}
                                       instance changes with every program start (to detect restarts)
  POST   /api/setup                    {"password": "..."}   only while no password is set
  POST   /api/login                    {"password": "..."}   failed attempts lead to a short lock (429)
  POST   /api/logout
  POST   /api/password                 {"old": "...", "new": "..."}   logs out all other devices

System (system.py), all with login:
  GET    /api/system                   name, model, temperature, power (undervoltage), Wi-Fi, IP, microphone switch …
  POST   /api/system/reboot            the display shows "Restarting …", then restarts
  POST   /api/system/poweroff          the display shows "Switched off", then shuts down
  POST   /api/system/restart-app       only restart the display app (under the launcher)
  GET    /api/wifi/portal              setup page in the hotspot: networks, last error (no login, hotspot only)
  POST   /api/wifi/portal/connect      {"ssid", "password", "hidden", "country"}  (no login, hotspot only)
  GET    /api/wifi                     state of the Wi-Fi setup, known networks
  POST   /api/wifi/setup               open the setup hotspot now (the stand leaves its network)
  PUT    /api/system/name              {"name": "livingroom"}  → reachable as livingroom.local
Without the helper (Mac), reboot/poweroff/name are only simulated ("simulated": true).

Updates (updater.py), all with login:
  GET    /api/update                   version, previous version, available update, running action (job),
                                       result of the last update (last_result), settings
  POST   /api/update/check             look for updates (runs in the background, progress via GET)
  POST   /api/update/install           {"version": "1.2.0"}   download, check, install, restart
  POST   /api/update/rollback          back to the previous version
  PATCH  /api/update/settings          {"beta"?: bool, "auto_check"?: bool}
  DELETE /api/update/result            hide the note about the last update
Plugins (plugins.py), all with login:
  GET    /api/plugins                  {"safe_mode", "api_version", "plugins": [{id, name, version, enabled,
                                       effects: [{type, name}], error, …}]}
  POST   /api/plugins                  multipart/form-data, field "file": .zip (with plugin.json) or a single .py,
                                       at most 2 MB. → 202; runs in the background (download packages, check in a
                                       separate process). Progress via GET: "job": {id, state: running|done|error,
                                       step, result, error (for users), detail (for tinkerers)}
  POST   /api/plugins/{id}/deps        reinstall extra packages (after an error, e.g. without internet)
  GET    /api/catalog[?refresh=1]      catalog: {available, error, checked, updates, plugins: [{…, status:
                                       available|installed|update|needs_update}]} (cached for 1 h)
  POST   /api/catalog/{id}             install/update from the catalog → 202 like an upload (checksum!)
  PATCH  /api/plugins/{id}             {"enabled": bool}   off = views stay, are skipped
  DELETE /api/plugins/{id}             delete the plugin and its views
Changes take effect immediately, without a restart (the display reloads the effects).

Music recognition (recognition.py), all with login. Off until someone picks a service:
  GET    /api/recognition              {"service": "off"|id, "interval": "60",
                                       "services": [{id, name, description, privacy, sends_audio, settings_schema,
                                       settings (secrets empty), secrets_set}], "state", "message", "track"}
  PATCH  /api/recognition              {"service"?, "interval"?, "detect_changes"?, "settings"?: {...}, "for"?: id}
         title sources (tracksource.py): {"source"?, "source_fallback"?, "source_settings"?: {...}}
  GET    /api/recognition/source/choices   ?for=id&key=setting → [{value, label}] (e.g. rooms in the network)
  POST   /api/recognition/now          recognize now (if music is playing)
  GET    /api/recognition/cover        cover of the current track (?id=cover_id only for the cache)

Listening log (listening.py), all with login:
  GET    /api/listening                ?span=new|7d|30d|all&streamed=0|1 → {listened, skipped, exported, first, until}
  GET    /api/listening/log            the same query and &until= → file in the format ".scrobbler.log"
  POST   /api/listening/exported       {"until": time}   downloaded up to this song ("new" starts after it)
Devices (devices.py: lights with WLED in the home network), all with login:
  GET    /api/devices                  {"searching", "devices": [{id, title, address, online, on, brightness, effect, …}]}
                                       asking keeps the search and the devices' state fresh – only call it while someone looks
  POST   /api/devices/search           look for devices now
  GET    /api/devices/{id}/effects     {"effects": [[number, name, moves to the music], …]}
  PATCH  /api/devices/{id}             {"on"?: bool, "brightness"?: 1–100, "effect"?: number, "colors"?: "own" | "view" | "cover"}
                                       colors: where the light takes them from (only plinth cubes, null = cannot)
  DELETE /api/devices/{id}             forget a device (it comes back when it is found again)
The live channel carries the current state under status.recognition ({"state", "message", "track", "track_version"}).

A live channel whose session becomes invalid (logged out, password changed) is closed within 2 s with code 4401.
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import Callable
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

from . import i18n, layout
from .auth import SESSION_DAYS, Auth, AuthError
from .catalog import Catalog, CatalogError
from .devices import DeviceError, Devices
from .plugins import MAX_UPLOAD, PluginError, PluginManager
from .settings import SettingsStore
from .system import System, SystemError_
from .updater import Updater, UpdateError
from .wifi import HOTSPOT_IP

LIVE_HZ = 10
EDITOR_HOLD = 15.0        # s the display shows the editor preview without renewal
COOKIE = "np_session"
PUBLIC = {"/api/auth", "/api/setup", "/api/login", "/api/logout", "/api/i18n", "/api/wifi/portal",
          "/api/wifi/portal/connect"}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
INSTANCE = os.urandom(6).hex()     # new per program start: the interface detects a restart reliably


class WebServer(threading.Thread):
    def __init__(self, store: SettingsStore, meta: Callable[[], dict], status: Callable[[], dict],
                 preview: Callable[[], bytes], static_dir: str | None, auth: Auth | None,
                 host: str = "127.0.0.1", port: int = 8080, updater: Updater | None = None,
                 system: System | None = None, plugins: PluginManager | None = None, recognition=None,
                 editor: dict | None = None, wifi=None):
        """auth=None switches off access protection – only for development and only on your own computer."""
        super().__init__(daemon=True, name="web")
        if auth is None and host not in LOOPBACK:
            raise ValueError("Without password protection the web interface may only run on 127.0.0.1")
        self.store, self.meta, self.status, self.preview, self.auth = store, meta, status, preview, auth
        self.static_dir = static_dir if static_dir and os.path.isdir(static_dir) else None
        self.host, self.port = host, port
        self.updater = updater or Updater(root="")
        self.system = system or System(can_restart_app=False)
        self.plugins = plugins
        self.catalog = Catalog(plugins) if plugins is not None else None
        self.recognition = recognition    # recognition.RecognitionService or None
        self.editor = editor if editor is not None else {}   # editor preview, read by the display app
        self.wifi = wifi              # wifi.WifiManager or None
        self.devices = Devices(os.path.join(os.path.dirname(store.path), "devices.json") if store.path else None)
        self.view_colors: tuple | None = None      # colours of the current view for lamps, set by the display app
        self.ready = False            # True as soon as the server listens (for the health report)
        self.clients = 0              # open live connections (a preview is only generated then)

    # ---------- helpers ----------
    @staticmethod
    def _error(msg: str, status: int = 400):
        return web.json_response({"error": msg}, status=status)

    async def _json(self, request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text='{"error": "Invalid JSON"}', content_type="application/json")
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text='{"error": "JSON object expected"}', content_type="application/json")
        return body

    def _apply(self, fn):
        try:
            fn()
        except KeyError as e:
            return self._error(str(e.args[0]) if e.args else "unknown", 404)
        except (ValueError, TypeError) as e:
            return self._error(str(e))
        return web.json_response(self.store.snapshot())

    # ---------- access protection ----------
    @staticmethod
    def _same_origin(request) -> bool:
        """Browsers send "Origin" with changing calls and WebSockets. Foreign pages are rejected."""
        origin = request.headers.get("Origin")
        if origin is None:
            return True               # no browser (curl, script) – the login protects anyway
        o, h = urlsplit(origin).netloc, request.host
        if o == h:
            return True
        oh, hh = urlsplit("//" + o).hostname, urlsplit("//" + h).hostname
        return oh in LOOPBACK and hh in LOOPBACK   # development: pnpm dev (:3000) → backend (:8080)

    def _logged_in(self, request) -> bool:
        return self.auth is None or self.auth.check(request.cookies.get(COOKIE))

    @web.middleware
    async def translate(self, request, handler):
        """Translates the visible texts of JSON answers into the stand's language (see i18n.localize)."""
        if not request.path.startswith("/api/") or i18n.language() == "en" or request.path == "/api/i18n":
            return await handler(request)
        try:
            resp = await handler(request)
        except web.HTTPException as e:
            if e.content_type == "application/json" and e.text:
                try:
                    e.text = json.dumps(i18n.localize(json.loads(e.text)), ensure_ascii=False)
                except ValueError:
                    pass
            raise
        if isinstance(resp, web.Response) and resp.content_type == "application/json" and resp.body:
            try:
                resp.body = json.dumps(i18n.localize(json.loads(resp.body)), ensure_ascii=False).encode()
            except (ValueError, TypeError):
                pass
        return resp

    @web.middleware
    async def guard(self, request, handler):
        path = request.path
        wifi = self.wifi
        if wifi is not None and wifi.state != "online":
            if wifi.from_hotspot(request.remote):
                wifi.touch()
                # Phones check for a captive portal on foreign addresses (captive.apple.com, …/generate_204):
                # answer with the setup page, then they open it by themselves.
                host = (request.host or "").split(":")[0]
                if not wifi.simulated and host != HOTSPOT_IP and not path.startswith("/api/"):
                    raise web.HTTPFound(f"http://{HOTSPOT_IP}/")
            elif wifi.state == "connected" and path in ("/api/auth", "/api/state"):
                wifi.seen_at_home()           # someone opened the web interface: the address screen did its job
        if path.startswith("/api/"):
            if (request.method not in ("GET", "HEAD") or path == "/api/live") and not self._same_origin(request):
                return self._error("Request from a foreign page rejected", 403)
            if path not in PUBLIC and not self._logged_in(request):
                return self._error("Please log in", 401)
        return await handler(request)

    def _with_session(self, token: str):
        resp = web.json_response({"ok": True})
        resp.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="Strict", path="/")
        return resp

    async def _auth_call(self, fn, *args):
        """Password checks are slow on purpose (scrypt) → don't compute them in the event loop."""
        try:
            token = await asyncio.get_running_loop().run_in_executor(None, fn, *args)
        except AuthError as e:
            status = 429 if "Too many" in str(e) else 400
            return self._error(str(e), status)
        return self._with_session(token)

    async def get_auth(self, request):
        if self.auth is None:
            return web.json_response({"setup_required": False, "logged_in": True, "protected": False,
                                      "instance": INSTANCE, "language": i18n.language()})
        return web.json_response({"setup_required": self.auth.setup_required,
                                  "logged_in": self._logged_in(request), "protected": True, "instance": INSTANCE,
                                  "language": i18n.language()})

    async def get_i18n(self, request):
        """The stand's language and its catalog (English → translation), also before logging in."""
        lang = i18n.language()
        return web.json_response({"language": lang, "languages": i18n.LANGUAGES,
                                  "messages": i18n.catalog(lang) if lang != "en" else {}})

    async def post_setup(self, request):
        if self.auth is None:
            return self._error("Access protection is switched off")
        body = await self._json(request)
        resp = await self._auth_call(self.auth.setup, body.get("password"))
        if resp.status == 200 and body.get("language") in i18n.LANGUAGES:
            try:     # first setup: take over the browser's language
                self.store.update_globals({"language": body["language"]})
            except ValueError:
                pass
        return resp

    async def post_login(self, request):
        if self.auth is None:
            return self._error("Access protection is switched off")
        body = await self._json(request)
        return await self._auth_call(self.auth.login, body.get("password"), request.remote or "?")

    async def post_logout(self, request):
        if self.auth is not None:
            self.auth.logout(request.cookies.get(COOKIE))
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    async def post_password(self, request):
        if self.auth is None:
            return self._error("Access protection is switched off")
        body = await self._json(request)
        return await self._auth_call(self.auth.change_password, body.get("old"), body.get("new"),
                                     request.remote or "?")

    # ---------- routes ----------
    async def get_state(self, request):
        return web.json_response({**self.meta(), "settings": self.store.snapshot(), "status": self.status()})

    async def patch_settings(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.update_globals(body))

    async def add_slot(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.add_slot(str(body.get("type", "")), str(body.get("template", ""))))

    async def put_widgets(self, request):
        body = await self._json(request)
        items = body.get("widgets")
        if not isinstance(items, list):
            return self._error("\"widgets\" must be a list")
        return self._apply(lambda: self.store.set_widgets(request.match_info["uid"], items, body.get("layout")))

    async def add_widget(self, request):
        body = await self._json(request)
        args = {k: body[k] for k in ("x", "y", "w", "h") if k in body}
        return self._apply(lambda: self.store.add_widget(request.match_info["uid"], str(body.get("type", "")),
                                                         layout_id=body.get("layout"), **args))

    async def add_layout(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.add_layout(
            request.match_info["uid"], body.get("from"), body.get("states"), blank=bool(body.get("blank")),
            template=body.get("template") or None, template_layout=body.get("template_layout", 0)))

    async def patch_layout(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.update_layout(request.match_info["uid"], request.match_info["lid"], body))

    async def delete_layout(self, request):
        return self._apply(lambda: self.store.delete_layout(request.match_info["uid"], request.match_info["lid"]))

    async def put_layout_order(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.set_layout_order(request.match_info["uid"],
                                                               [str(i) for i in body.get("order", [])]))

    async def patch_widget(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.update_widget(request.match_info["uid"], request.match_info["wid"], body))

    async def delete_widget(self, request):
        return self._apply(lambda: self.store.delete_widget(request.match_info["uid"], request.match_info["wid"]))

    async def patch_slot(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.update_slot(request.match_info["uid"], body))

    async def duplicate_slot(self, request):
        return self._apply(lambda: self.store.duplicate_slot(request.match_info["uid"]))

    async def delete_slot(self, request):
        return self._apply(lambda: self.store.delete_slot(request.match_info["uid"]))

    async def put_order(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.set_order([str(u) for u in body.get("order", [])]))

    async def put_current(self, request):
        body = await self._json(request)
        return self._apply(lambda: self.store.set_current(str(body.get("uid", ""))))

    async def post_next(self, request):
        return self._apply(self.store.next_view)

    async def post_editor(self, request):
        """Editor open: the display shows the view in the chosen state. The editor renews this every few seconds;
        if that stops (page closed, phone locked), the display returns by itself after EDITOR_HOLD seconds."""
        body = await self._json(request)
        uid = body.get("uid")
        if uid is None:
            notify = self.editor.get("notify", 0)
            self.editor.clear()
            self.editor["notify"] = notify        # the counter stays, otherwise the app would take it for a new preview
            return web.json_response({"ok": True})
        lid = body.get("layout")
        try:
            slot = self.store.slot(str(uid))
            if lid is not None:
                lid = self.store.layout_of(slot, str(lid))["id"]
        except KeyError:
            return self._error("unknown view or unknown layout", 404)
        state = body.get("state")
        if state is None:          # without a state: the first one the layout shows
            states = layout.effective_states(slot["layouts"]).get(lid or slot["layouts"][0]["id"]) or ["no_track"]
            state = next((s for s in ("track", "no_track", "idle", "muted") if s in states), "no_track")
        if state not in layout.STATES:
            return self._error("\"state\" must be " + ", ".join(layout.STATES))
        since = self.editor.get("since") if self.editor.get("uid") == uid else None
        self.editor.update({"uid": str(uid), "layout": lid, "state": state, "until": time.monotonic() + EDITOR_HOLD,
                            "since": since or time.monotonic()})
        return web.json_response({"ok": True})

    async def post_editor_notify(self, request):
        """"Show on the display now": notifications in the layout shown right now trigger once
        (with the recognized song, otherwise a sample)."""
        self.editor["notify"] = self.editor.get("notify", 0) + 1
        return web.json_response({"ok": True})

    async def live(self, request):
        ws = web.WebSocketResponse(heartbeat=20, compress=False)   # JPEG can't be compressed, zlib cost CPU
        await ws.prepare(request)
        self.clients += 1
        version, last_jpeg, tick = -1, b"", 0

        async def reader():          # only to detect closing
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break

        task = asyncio.create_task(reader())
        try:
            while not ws.closed and not task.done():
                if self.store.version != version:
                    version = self.store.version
                    await ws.send_json({"type": "changed", "version": version})
                await ws.send_json(i18n.localize({"type": "status", **self.status()}))
                jpeg = self.preview()
                if tick % (2 * LIVE_HZ) == 0 and not self._logged_in(request):
                    await ws.close(code=4401, message=b"logged out")   # password changed / logged out
                    break
                fast = time.monotonic() < self.editor.get("until", 0)    # editor open: send every frame
                if (fast or tick % 2 == 0) and jpeg and jpeg is not last_jpeg:
                    last_jpeg = jpeg
                    await ws.send_bytes(jpeg)
                tick += 1
                await asyncio.sleep(1 / LIVE_HZ)
        except (ConnectionResetError, RuntimeError):
            pass
        finally:
            self.clients -= 1
            task.cancel()
        return ws

    # ---------- Updates ----------
    def _update_call(self, fn, *args):
        try:
            fn(*args)
        except UpdateError as e:
            return self._error(str(e), 409)
        return web.json_response(self.updater.info())

    async def get_update(self, request):
        return web.json_response(self.updater.info())

    async def post_update_check(self, request):
        return self._update_call(self.updater.start_check)

    async def post_update_install(self, request):
        body = await self._json(request)
        return self._update_call(self.updater.start_install, str(body.get("version", "")))

    async def post_update_rollback(self, request):
        return self._update_call(self.updater.start_rollback)

    async def patch_update_settings(self, request):
        body = await self._json(request)
        return self._update_call(self.updater.update_settings, body)

    async def delete_update_result(self, request):
        return self._update_call(self.updater.dismiss_result)

    # ---------- System ----------
    async def get_system(self, request):
        loop = asyncio.get_running_loop()      # reads files and calls vcgencmd → not in the loop
        return web.json_response(await loop.run_in_executor(None, self.system.info))

    def _system_call(self, fn, *args):
        try:
            result = fn(*args)
        except SystemError_ as e:
            return self._error(str(e), 409)
        return web.json_response({"ok": True, "simulated": bool(result)})

    async def post_reboot(self, request):
        return self._system_call(self.system.reboot)

    async def post_poweroff(self, request):
        return self._system_call(self.system.poweroff)

    async def post_restart_app(self, request):
        return self._system_call(self.system.restart_app)

    async def put_name(self, request):
        body = await self._json(request)
        loop = asyncio.get_running_loop()
        try:
            name = await loop.run_in_executor(None, self.system.set_name, body.get("name"))
        except SystemError_ as e:
            return self._error(str(e))
        return web.json_response({"ok": True, "name": name, "simulated": self.system.simulated})

    # ---------- plugins ----------
    def _plugins_info(self) -> dict:
        if self.plugins is None:
            return {"available": False, "plugins": []}
        self.plugins.scan()
        return {"available": True, **self.plugins.info()}

    async def get_plugins(self, request):
        loop = asyncio.get_running_loop()
        return web.json_response(await loop.run_in_executor(None, self._plugins_info))

    async def post_plugin(self, request):
        """Multipart upload, field "file" (.zip or .py). Read as a stream so that the general
        size limit (64 KB) for JSON stays and its own 2 MB apply here."""
        if self.plugins is None:
            return self._error("Plugins are not available", 409)
        if self.plugins.job and self.plugins.job["state"] == "running":
            return self._error("A plugin is already being installed – please wait a moment", 409)
        try:
            reader = await request.multipart()
        except (AssertionError, ValueError):
            return self._error("Please upload a file (multipart/form-data, field \"file\")")
        filename, data = "", b""
        async for part in reader:
            if part.name != "file":
                continue
            filename = part.filename or ""
            buf = bytearray()
            while chunk := await part.read_chunk(64 * 1024):
                buf += chunk
                if len(buf) > MAX_UPLOAD:
                    return self._error(f"File is too large (at most {MAX_UPLOAD // 1024 // 1024} MB)", 413)
            data = bytes(buf)
            break
        if not filename or not data:
            return self._error("No file received")
        try:
            self.plugins.start_install(filename, data)
        except PluginError as e:
            return self._error(str(e), 409)
        return web.json_response(self._plugins_info(), status=202)

    async def get_catalog(self, request):
        force = request.query.get("refresh") == "1"
        loop = asyncio.get_running_loop()
        return web.json_response(await loop.run_in_executor(None, self.catalog.info, force))

    async def post_catalog_install(self, request):
        """Download a plugin from the catalog and install it like an upload → 202, progress in /api/plugins."""
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, self.catalog.install, request.match_info["pid"])
        except CatalogError as e:
            return self._error(str(e), 409)
        return web.json_response(self._plugins_info(), status=202)

    async def post_plugin_deps(self, request):
        pid = request.match_info["pid"]
        if pid not in self.plugins.plugins:
            return self._error(f"Plugin \"{pid}\" is not installed", 404)
        self.plugins.repair_deps(only=pid)
        return web.json_response(self._plugins_info())

    async def patch_plugin(self, request):
        body = await self._json(request)
        if not isinstance(body.get("enabled"), bool):
            return self._error("\"enabled\" (true/false) expected")
        try:
            self.plugins.set_enabled(request.match_info["pid"], body["enabled"])
        except KeyError as e:
            return self._error(str(e.args[0]), 404)
        return web.json_response(self._plugins_info())

    async def delete_plugin(self, request):
        try:
            self.plugins.remove(request.match_info["pid"])
        except KeyError as e:
            return self._error(str(e.args[0]), 404)
        return web.json_response(self._plugins_info())

    # ---------- music recognition ----------
    async def get_recognition(self, request):
        return web.json_response(self.recognition.info())

    async def patch_recognition(self, request):
        body = await self._json(request)
        try:
            self.recognition.update(body)
        except KeyError as e:
            return self._error(str(e.args[0]))
        except (ValueError, TypeError) as e:
            return self._error(str(e))
        return web.json_response(self.recognition.info())

    async def post_recognition_now(self, request):
        self.recognition.request_now()
        return web.json_response(self.recognition.info())

    async def get_source_choices(self, request):
        try:
            out = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(
                None, self.recognition.source_choices, request.query.get("for", ""), request.query.get("key", "")), 20)
        except KeyError as e:
            return self._error(str(e.args[0]), 404)
        except Exception as e:  # noqa: BLE001 – foreign code
            return self._error(str(e) or "The search did not work", 502)
        return web.json_response(out)

    async def get_cover(self, request):
        t = self.recognition.track
        if t is None or not t.cover_bytes:
            return self._error("No cover", 404)
        data = t.cover_bytes
        ctype = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else \
            "image/webp" if data[8:12] == b"WEBP" else "image/jpeg"
        return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "private, max-age=86400"})

    # ---------- devices ----------
    def _cover_colors(self) -> tuple:
        track = self.recognition.track
        return track.light_colors if track is not None else ()

    async def get_devices(self, request):
        return web.json_response(self.devices.info())

    async def post_devices_search(self, request):
        self.devices.search()
        return web.json_response(self.devices.info())

    async def _device(self, call):
        try:
            return web.json_response(await call)
        except KeyError as e:
            return self._error(str(e.args[0]), 404)
        except DeviceError as e:
            return self._error(str(e))

    async def get_device_effects(self, request):
        async def effects():
            return {"effects": await self.devices.effects(request.match_info["did"])}
        return await self._device(effects())

    async def patch_device(self, request):
        return await self._device(self.devices.change(request.match_info["did"], await self._json(request)))

    async def delete_device(self, request):
        try:
            self.devices.forget(request.match_info["did"])
        except KeyError as e:
            return self._error(str(e.args[0]), 404)
        return web.json_response(self.devices.info())

    # ---------- Discogs ----------
    async def get_discogs(self, request):
        from .discogs import COLLECTION
        return web.json_response(COLLECTION.info())

    async def put_discogs(self, request):
        from .discogs import COLLECTION, DiscogsError
        body = await self._json(request)
        try:
            info = await asyncio.get_running_loop().run_in_executor(None, COLLECTION.connect,
                                                                    str(body.get("token", "")))
        except (ValueError, DiscogsError) as e:
            return self._error(str(e))
        return web.json_response(info)

    async def delete_discogs(self, request):
        from .discogs import COLLECTION
        await asyncio.get_running_loop().run_in_executor(None, COLLECTION.disconnect)
        return web.json_response(COLLECTION.info())

    async def post_discogs_sync(self, request):
        from .discogs import COLLECTION
        COLLECTION.sync_now()
        return web.json_response(COLLECTION.info())

    # ---------- scrobble log ----------
    def _log_query(self, request) -> dict:
        span = request.query.get("span", "new")
        return {"span": span if span in ("new", "7d", "30d", "all") else "new",
                "streamed": request.query.get("streamed", "0") == "1"}

    async def get_listening(self, request):
        """?span=new|7d|30d|all&streamed=0|1 – what the download would contain"""
        from .listening import LOG
        return web.json_response(LOG.scrobble_info(**self._log_query(request)))

    async def get_listening_log(self, request):
        """The log as a file, same query plus &until= (from get_listening)"""
        from .listening import LOG
        try:
            until = float(request.query["until"]) if "until" in request.query else None
        except ValueError:
            return self._error("Invalid query")
        text = LOG.scrobble_log(**self._log_query(request), until=until)
        return web.Response(body=text.encode(), content_type="text/plain", charset="utf-8",
                            headers={"Content-Disposition": 'attachment; filename="plinth.scrobbler.log"',
                                     "Cache-Control": "no-store"})

    async def post_listening_exported(self, request):
        from .listening import LOG
        body = await self._json(request)
        until = body.get("until") if isinstance(body, dict) else None
        if not isinstance(until, (int, float)) or isinstance(until, bool) or not 0 <= until < 1e11:
            return self._error("until: time expected")
        await asyncio.get_running_loop().run_in_executor(None, LOG.mark_exported, until)
        return web.json_response({"exported": LOG.exported})

    # ---------- library ----------
    async def get_library(self, request):
        """?q=&filter=all|complete|partial|never|recognized&sort=added|title|artist|album|learned|hits|last_hit
        &desc=1&offset=0&limit=50"""
        p = request.query
        try:
            query = {"q": p.get("q", "")[:200], "filter": p.get("filter", "all"), "sort": p.get("sort", "added"),
                     "desc": p.get("desc", "1") != "0", "offset": int(p.get("offset", 0)),
                     "limit": int(p.get("limit", 50))}
        except ValueError:
            return self._error("Invalid query")
        info = await asyncio.get_running_loop().run_in_executor(None, self.recognition.library_info, query)
        return web.json_response(info)

    async def post_library_delete(self, request):
        body = await self._json(request)
        ids = body.get("ids") if isinstance(body, dict) else None
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or len(ids) > 5000:
            return self._error("ids: list of numbers expected")
        n = await asyncio.get_running_loop().run_in_executor(None, self.recognition.library_delete_many, ids)
        return web.json_response({"deleted": n})

    def _sid(self, request) -> int:
        try:
            return int(request.match_info["sid"])
        except ValueError:
            raise web.HTTPNotFound()

    async def delete_library_song(self, request):
        sid = self._sid(request)
        ok = await asyncio.get_running_loop().run_in_executor(None, self.recognition.library_delete, sid)
        if not ok:
            return self._error("Song not found", 404)
        return web.json_response({"deleted": 1})

    async def delete_library(self, request):
        await asyncio.get_running_loop().run_in_executor(None, self.recognition.library_delete, None)
        return web.json_response({"deleted": "all"})

    async def get_library_cover(self, request):
        path = self.recognition.library.cover_file(self._sid(request))
        if not path or not os.path.exists(path):
            return self._error("No cover", 404)
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

    # ---------- Wi-Fi ----------
    async def get_wifi_portal(self, request):
        """For the setup page in the hotspot (no login: only reachable in the hotspot, its password is on
        the display)."""
        w = self.wifi
        if w is None or not w.from_hotspot(request.remote):
            return web.json_response({"portal": False})
        setup = self.auth.setup_required if self.auth is not None else False
        return web.json_response({"portal": True, **w.portal(), "language": i18n.language(),
                                  "setup_required": setup})

    async def post_wifi_portal_connect(self, request):
        w = self.wifi
        if w is None or not w.from_hotspot(request.remote):
            return self._error("Only possible in the setup Wi-Fi of the stand", 403)
        body = await self._json(request)
        try:
            w.connect(body.get("ssid"), body.get("password") or "", bool(body.get("hidden")), body.get("country"))
        except ValueError as e:
            return self._error(str(e))
        return web.json_response({"ok": True})

    async def get_wifi(self, request):
        if self.wifi is None:
            return self._error("Not available", 404)
        return web.json_response(self.wifi.info())

    async def post_wifi_setup(self, request):
        if self.wifi is None:
            return self._error("Not available", 404)
        self.wifi.start_setup()
        return web.json_response({"ok": True})

    async def index(self, request):
        if not self.static_dir:
            return web.Response(
                text="Web interface not built yet: run \"pnpm install && pnpm generate\" in web/.",
                content_type="text/plain", charset="utf-8")
        return web.FileResponse(os.path.join(self.static_dir, "index.html"))

    # ---------- Start ----------
    def build_app(self) -> web.Application:
        app = web.Application(middlewares=[self.translate, self.guard], client_max_size=64 * 1024)
        r = app.router
        r.add_get("/api/auth", self.get_auth)
        r.add_get("/api/i18n", self.get_i18n)
        r.add_post("/api/setup", self.post_setup)
        r.add_post("/api/login", self.post_login)
        r.add_post("/api/logout", self.post_logout)
        r.add_post("/api/password", self.post_password)
        r.add_get("/api/state", self.get_state)
        r.add_patch("/api/settings", self.patch_settings)
        r.add_post("/api/slots", self.add_slot)
        r.add_put("/api/slots/order", self.put_order)
        r.add_patch("/api/slots/{uid}", self.patch_slot)
        r.add_post("/api/slots/{uid}/duplicate", self.duplicate_slot)
        r.add_delete("/api/slots/{uid}", self.delete_slot)
        r.add_post("/api/slots/{uid}/layouts", self.add_layout)
        r.add_put("/api/slots/{uid}/layouts/order", self.put_layout_order)
        r.add_patch("/api/slots/{uid}/layouts/{lid}", self.patch_layout)
        r.add_delete("/api/slots/{uid}/layouts/{lid}", self.delete_layout)
        r.add_put("/api/slots/{uid}/widgets", self.put_widgets)
        r.add_post("/api/slots/{uid}/widgets", self.add_widget)
        r.add_patch("/api/slots/{uid}/widgets/{wid}", self.patch_widget)
        r.add_delete("/api/slots/{uid}/widgets/{wid}", self.delete_widget)
        r.add_put("/api/current", self.put_current)
        r.add_post("/api/next", self.post_next)
        r.add_get("/api/live", self.live)
        r.add_post("/api/editor", self.post_editor)
        r.add_post("/api/editor/notify", self.post_editor_notify)
        r.add_get("/api/system", self.get_system)
        r.add_post("/api/system/reboot", self.post_reboot)
        r.add_post("/api/system/poweroff", self.post_poweroff)
        r.add_post("/api/system/restart-app", self.post_restart_app)
        r.add_put("/api/system/name", self.put_name)
        r.add_get("/api/wifi/portal", self.get_wifi_portal)
        r.add_post("/api/wifi/portal/connect", self.post_wifi_portal_connect)
        r.add_get("/api/wifi", self.get_wifi)
        r.add_post("/api/wifi/setup", self.post_wifi_setup)
        r.add_get("/api/update", self.get_update)
        r.add_post("/api/update/check", self.post_update_check)
        r.add_post("/api/update/install", self.post_update_install)
        r.add_post("/api/update/rollback", self.post_update_rollback)
        r.add_patch("/api/update/settings", self.patch_update_settings)
        r.add_delete("/api/update/result", self.delete_update_result)
        if self.plugins is not None:
            r.add_get("/api/plugins", self.get_plugins)
            r.add_post("/api/plugins", self.post_plugin)
            r.add_patch("/api/plugins/{pid}", self.patch_plugin)
            r.add_delete("/api/plugins/{pid}", self.delete_plugin)
            r.add_post("/api/plugins/{pid}/deps", self.post_plugin_deps)
            r.add_get("/api/catalog", self.get_catalog)
            r.add_post("/api/catalog/{pid}", self.post_catalog_install)
        if self.recognition is not None:
            r.add_get("/api/recognition", self.get_recognition)
            r.add_patch("/api/recognition", self.patch_recognition)
            r.add_get("/api/recognition/source/choices", self.get_source_choices)
            r.add_post("/api/recognition/now", self.post_recognition_now)
            r.add_get("/api/recognition/cover", self.get_cover)
            r.add_get("/api/listening", self.get_listening)
            r.add_get("/api/listening/log", self.get_listening_log)
            r.add_post("/api/listening/exported", self.post_listening_exported)
            r.add_get("/api/library", self.get_library)
            r.add_delete("/api/library", self.delete_library)
            r.add_delete("/api/library/{sid}", self.delete_library_song)
            r.add_post("/api/library/delete", self.post_library_delete)
            r.add_get("/api/library/{sid}/cover", self.get_library_cover)
        r.add_get("/api/devices", self.get_devices)
        r.add_post("/api/devices/search", self.post_devices_search)
        r.add_get("/api/devices/{did}/effects", self.get_device_effects)
        r.add_patch("/api/devices/{did}", self.patch_device)
        r.add_delete("/api/devices/{did}", self.delete_device)
        r.add_get("/api/discogs", self.get_discogs)
        r.add_put("/api/discogs", self.put_discogs)
        r.add_delete("/api/discogs", self.delete_discogs)
        r.add_post("/api/discogs/sync", self.post_discogs_sync)
        r.add_get("/", self.index)
        if self.static_dir:
            r.add_static("/", self.static_dir, show_index=False)
        return app

    def run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        runner = web.AppRunner(self.build_app(), access_log=None)
        loop.run_until_complete(runner.setup())
        try:
            loop.run_until_complete(web.TCPSite(runner, self.host, self.port).start())
        except OSError as e:
            print(f"Web interface not started: port {self.port} in use? ({e})")
            return
        self.ready = True
        if self.recognition is not None:
            follow = loop.create_task(self.devices.follow_colors(lambda: self.view_colors, self._cover_colors))      # noqa: F841 – keeps the reference
        print(f"Web interface: http://{'localhost' if self.host in ('127.0.0.1', '0.0.0.0') else self.host}:{self.port}")
        loop.run_forever()
