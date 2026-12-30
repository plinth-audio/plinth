# How it works

An overview for people who want to change plinth itself. To add widgets or recognition services you do not need
any of this – see [Write a widget](widgets.md).

## Overview

One Python process on the Raspberry Pi does everything: it listens, analyses, draws the display and serves the
web interface. Two small services help it.

| Part | Where | What it does |
|---|---|---|
| Display app | `app/plinth/` | audio, analysis, widgets, layouts, song recognition, web backend |
| Web interface | `web/` | Nuxt app, built to static files and served by the display app |
| Button service | `system/button.py` | reads the two buttons (libgpiod), sends commands to the app |
| Root helper | `system/plinth-helper` | the only part with root rights: restart, switch off, network name, Wi-Fi |
| Launcher | `launcher.py` | starts the current version, handles updates, trial runs and safe mode |
| Setup | `setup.sh`, `deploy.sh` | sets up a Pi from scratch; repeatable |

**Wi-Fi setup** (`app/plinth/wifi.py`, screen in `wifi_screen.py`): without a known network the app opens the
hotspot `plinth-XXXX` through NetworkManager (helper commands `hotspot-start`, `wifi-scan`, `wifi-connect` …). In
the hotspot every name resolves to the stand (`/etc/NetworkManager/dnsmasq-shared.d/plinth-portal.conf`), so
phones open the setup page by themselves; only clients of the hotspot may use `/api/wifi/portal` without logging
in. On a computer the flow is simulated: `PLINTH_WIFI_SIM=offline` starts like a stand without Wi-Fi.

Services: `plinth-display` (launcher + app, web interface on port 80) and `plinth-button`.

## The display app

- **Audio** (`audio.py`) – `MicSource` reads the USB sound card or an I2S microphone (via `sounddevice`/ALSA),
  `TestSource` plays a test signal. A high-pass removes rumble below 20 Hz, then the gain is applied: a fixed part
  that belongs to the microphone plus the setting "Microphone gain". The app also runs without a microphone: a
  thread keeps looking for one, asks the root helper (`mic-detect`) to set it up, and reopens it when it hangs.
- **Analysis** (`analysis.py`) – FFT over 4096 samples, 64 logarithmic bands from 40 Hz to 16 kHz, automatic
  gain that ignores short noises, smoothing, peaks, silence detection. The result is a `Frame` for each picture.
- **Layouts** (`layout.py`) – a view has up to 5 layouts; the **state** decides which one is shown, in this
  order: `muted` (microphone off) > `idle` (silence or talking for longer than "Idle after") > `track` (song
  recognized) > `no_track`. A layout is a grid of 24 × 6 cells with widgets as layers (order, opacity, blending,
  hidden). `SlotRenderer` keeps one instance and one surface per widget and puts them together.
- **Widgets** (`views/`) – one module per built-in widget; `loader.py` finds widgets in the package, in
  `~/.config/plinth/views/` and in plugins.
- **Output** (`output.py`) – on the Pi, the finished picture is uploaded as a texture and the graphics unit
  rotates it onto the portrait-mode panel (the Zero 2 cannot rotate by 90° while scanning out).
- **Settings** (`settings.py`) – schema (`Setting`), storage in `~/.config/plinth/settings.json`, validation and
  migration of older formats.
- **Events** (`events.py`) – new song, microphone off/on; widgets see them in `frame.events`.
- **Languages** (`i18n.py`, `locales/`) – English source texts, catalogs per language. The web backend translates
  JSON answers on the way out.
- **Web backend** (`web.py`) – aiohttp in its own thread: JSON API, a WebSocket with a live JPEG preview of the
  display, the built web interface. The API is listed at the top of the file.
- **Access** (`auth.py`) – no default password; the first visit sets one. scrypt hash in
  `~/.config/plinth/auth.json`, session cookie, origin check, lock-out after failed attempts. Reset: an empty file
  `plinth-reset` on the boot partition.

## Song recognition

`recognition.py` runs in its own thread. The display thread reports every frame whether it is quiet and whether
the microphone is on, and hands over the spectrum.

- **When to ask:** after the start of a piece (after a pause), when the sound changes clearly without a pause
  (`songchange.py`: timbre, harmony and rhythm, each compared short-term against long-term), shortly before and
  right at the calculated end of a song, and otherwise at the chosen interval.
- **Conversation** (`speech.py`) – detects talking at the stand from the envelope in the voice range. Services
  that send audio are not asked while people talk. Voices near the stand cover quieter music, so `MusicHold`
  remembers a recognized song (10 minutes) or a stretch of sound without talking (3 minutes): until then, talking
  does not lead to idle, and the search goes on. Fingerprint services are asked when little is being said.
- **Limits** – per-service quotas (`min_interval`, `min_spacing`), growing pauses after misses and errors, and
  `retry_after` for rate limits.
- **Library** (`fingerprint.py`, `library.py`) – landmark fingerprints in SQLite
  (`~/.config/plinth/library/`). After a service has recognized a song with a known position and length, the
  stand learns the song in 10-second pieces while it keeps playing. Before every request to a service it looks in
  the library first.
- **Lights** (`lightsync.py`) – sends the spectrum, volume and beat to WLED lights by multicast (WLED's "UDP Sound
  Sync", version 2), in its own thread and only while the setting is on.
- **Title sources** (`tracksource.py`) – a plugin asks a player in the network (e.g. Sonos) what is playing, in its
  own thread. While the player reports a title, recognition by sound rests; otherwise it takes over.
- **Other sources** – `history.py` (recently recognized songs), `listening.py` (listening time per day, scrobble log),
  `discogs.py` (the user's record collection), `loudness.py` (level history).

## Plugins

`plugins.py` installs, checks and loads plugins (`~/.config/plinth/plugins/<id>/`), `plugin_deps.py` installs
their extra packages, `catalog.py` reads the catalog. After installing, switching or removing, the web thread
asks the display thread to reload the widgets – no restart needed. Plugins are imported as
`plinth_plugins.<id>`, so relative imports work.

## Updates

The stand updates itself from the GitHub releases of the repository it was installed from (file `REPO` in the
package – forks get their own updates).

```
~/plinth/
  launcher.py                 started by systemd; standard library only
  versions/<version>/         app/, web/, launcher.py, VERSION, REPO
  venvs/<hash>/               Python environment per requirements.txt, reused
  current  → versions/…       running
  previous → versions/…       for "Switch back"
  state/                      update state, crash counter, safe mode
```

An update: download the package and `SHA256SUMS`, compare the checksum, unpack safely, create a new Python
environment if `requirements.txt` changed, switch `current` and `previous`, and restart (exit code 75). The
launcher starts the new version as a **trial run**: if it does not report healthy within 180 seconds, or crashes,
the launcher switches back and the web interface reports it.

**System parts:** once the new version has passed its trial run, the app brings the parts outside its folder up to
date – root helper, sudoers rule, Wi-Fi hotspot settings, service files and boot splash – with `system/apply.sh`
(helper command `system-apply`, which always takes `~/plinth/current`; `setup.sh` runs the same script). The
applied version is kept in `/usr/local/lib/plinth/system-version`, so this happens once per version. Packages
(`apt`) and the boot partition are only changed by `setup.sh`.

**Safe mode:** the launcher counts crashes within the first 60 seconds of running. After 3 in 5 minutes it
starts the app without plugins and without user widgets, until the user chooses "Start normally".

## The Pi

`setup.sh` installs packages, the app in the layout above, the services, the root helper with a sudoers rule,
a silent boot (no console text, the Plymouth theme "plinth" from kernel start until the app runs), and the
microphone as default input. Settings live in `~/.config/plinth/`, separate from the code, and are kept during
updates.
