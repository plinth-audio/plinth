# AGENTS.md – plinth software

Notes for AI coding agents (and humans) working in this repository. Read [README.md](README.md) first.

## What this is
Software for **plinth**, a 3D-printed record stand with an 8.8″ bar display (1920 × 480) that reacts to music.
It runs on a **Raspberry Pi Zero 2 W** (Raspberry Pi OS Lite 64-bit, Debian 13). The Pi is slow: every frame counts.

| Folder | Content |
|---|---|
| `app/plinth/` | Python package: display app (pygame-ce, KMSDRM), audio analysis (numpy, sounddevice), web backend (aiohttp, same process), settings, recognition, updater |
| `app/plinth/views/` | Built-in **widgets** (plugin API, base class `View` in `base.py`) |
| `app/examples/` | Example widget and example plugin (`pulse`) |
| `web/` | Web interface: Nuxt 4, static (`ssr: false`), built into the release package |
| `system/` | Button service, root helper (`plinth-helper`, via sudoers), systemd units, Plymouth splash |
| `setup.sh`, `deploy.sh` | Set up / update a Pi (repeatable); deploy from a computer via rsync |
| `launcher.py` | Starts the current version, falls back to the previous one, safe mode |
| `release/build.py` | Builds the release package (used by `.github/workflows/release.yml`) |
| `tools/` | Measurement and tuning tools (levels, speech detection, song change); `screenshots.py` retakes the pictures in the docs |
| `docs/`, `mkdocs.yml` | Documentation website (MkDocs Material → GitHub Pages): `use/` for users, `build/` for builders, `extend/` for developers |

Related repos: `plinth-audio/plinth-hardware` (enclosure), `plinth-audio/plinth-plugins` (plugin catalog, e.g. ShazamIO).

## Run and check locally (macOS or Linux)
```bash
python3.11 -m venv .venv && .venv/bin/pip install -r app/requirements.txt
cd app && ../.venv/bin/python -m plinth --help
```
- Headless smoke test (no display, test signal, no web):
  `SDL_VIDEODRIVER=dummy ../.venv/bin/python -m plinth --source test --no-web --config /tmp/p/settings.json --recognition-config /tmp/p/recognition.json --plugins-dir /tmp/p/plugins --frames 120 --screenshot /tmp/p/shot.png`
- With web UI: add `--web-port 8099 --no-auth` (development only). Build the UI first: `cd web && pnpm install && pnpm generate`.
- **Always pass your own `--config` / `--recognition-config` paths** (e.g. `{"service": "demo"}`). Without them the app uses the real user configuration in `~/.config/plinth/` and may send real recognition requests.
- Microphone tests need a terminal with microphone permission (`app/start_mac.command` on macOS).
- Performance: `--stats 10` prints frame times. Measure on the Pi, not on the computer.
- Release package: `.venv/bin/python release/build.py --version 0.0.0-test --repo plinth-audio/plinth --out /tmp/rel`.
- There is no test suite yet. At least: everything compiles (`python -m compileall app`), the headless run works, `pnpm generate` works.

## Rules
- **Language:** English for code, comments, docstrings, log messages, UI texts and docs. Exception: the German word clock (`views/wordclock.py`) keeps its German word lists.
- **Stored ids never change:** setting keys, option values, palette ids (`weiss`, `bernstein`, …), widget category ids (`klang`, `lied`, `sonstiges`), widget ids. User settings and third-party plugins depend on them. Change labels only. If a format must change, add a migration in `settings.py` (format version) so existing settings move over automatically.
- **Plugin API is backwards compatible:** `API_VERSION` in `views/base.py` only grows; old plugins must keep working. The `import nowplaying…` alias in `plinth/__init__.py` stays.
- **Never block the render loop.** Network, disk, cover scaling and fingerprinting run in threads. Widgets prepare expensive images once, redraw only what changed, and return `False` from `draw()` when nothing changed. Check frame time on the Pi (target 25–30 fps).
- **No console on the display**, ever (boot, shutdown, errors). The app shows its own start/stop screens.
- **Users never need SSH.** Every setting must be reachable in the web interface; updates come from GitHub Releases with automatic rollback.
- **Security:** no default password, no credentials or tokens in the repo, secret config files are written with mode 600. Recognition services that send audio need explicit opt-in.
- **Docs:** when you change something users or plugin authors see (web interface labels, widgets, settings, the plugin or recognizer API), update the matching page in `docs/`. User pages are written in plain language without technical terms. Check with `mkdocs build --strict`.
- `setup.sh` must stay idempotent and migrate older installations (including the old `nowplaying` names).
- Don't add heavy dependencies; everything must install from wheels on `aarch64` (Python 3.11+).

## Licence
Source-available, **not open source**: PolyForm Noncommercial 1.0.0 (software), CC BY-NC-SA 4.0 (docs). Don't call it "open source". Contributions need the agreement in [CONTRIBUTING.md](CONTRIBUTING.md).
