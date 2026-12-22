# Develop on a computer

You do not need a stand to work on plinth. The display app and the web interface run on a Mac or Linux computer:
the display appears in a window of 1920 × 480 pixels, and the computer's microphone listens.

## Set up

You need Python 3.11, [uv](https://docs.astral.sh/uv/) (or plain `venv` + `pip`), and for the web interface
Node.js 22 with pnpm.

```bash
git clone https://github.com/plinth-audio/plinth.git
cd plinth
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r app/requirements.txt
```

## Run the display app

In the `app/` folder:

```bash
../.venv/bin/python -m plinth                    # default microphone
../.venv/bin/python -m plinth --list-devices     # list audio inputs
../.venv/bin/python -m plinth --device 5         # a specific input
../.venv/bin/python -m plinth --source test      # test signal, no microphone needed
../.venv/bin/python -m plinth --scale 0.5        # half-size window
```

Keys: ++space++ next view · ++c++ next palette · ++f++ frame rate and level · ++q++ / ++esc++ quit.

!!! note "Microphone on a Mac"
    macOS asks for microphone access for your terminal app the first time. Without it, the app only receives
    zeros (empty bars, level −240 dBFS). Some apps with a built-in terminal never ask – use Terminal.app then, for
    example by double-clicking `app/start_mac.command`.

Useful options:

| Option | Meaning |
|---|---|
| `--config FILE` | use another settings file instead of `~/.config/plinth/settings.json` |
| `--recognition-config FILE` | use other recognition settings, e.g. a file containing `{"service": "demo"}`. Use this for tests, so they never send requests to a real service. |
| `--views-dir DIR`, `--plugins-dir DIR` | load widgets or plugins from other folders |
| `--view NAME` | start with this view or widget |
| `--list-views` | list all widgets that were found |
| `--screenshot FILE --frames N` | draw N frames without a window and save the last one |
| `--stats 10` | write frame rate and CPU time per frame to the log every 10 seconds |
| `--safe-mode` | start without plugins |
| `--web-host`, `--web-port`, `--no-web` | where the web interface listens (default `127.0.0.1:8080` on a computer) |
| `--no-auth` | no password – only allowed together with `--web-host 127.0.0.1` |

## Web interface

The display app serves the web interface itself, at <http://localhost:8080>. The interface is a
[Nuxt](https://nuxt.com) app in `web/`, built to static files:

```bash
cd web
pnpm install
pnpm generate     # build → web/.output/public, served by the app
pnpm dev          # development with hot reload on :3000; /api is forwarded to :8080
```

The interface has no UI library. Settings controls are built from the schemas the stand sends
(`SettingField.vue`) – that is why widgets and plugins never need web code. Texts are English in the source and
translated with `tr()` from `web/app/locales/de.json`.

## Pictures for the documentation

`tools/screenshots.py` takes the pictures of the web interface and the widgets in this documentation. It starts the
app with made-up songs and a test signal and photographs it with Chrome. Run it again when the interface changes:

```bash
.venv/bin/python tools/screenshots.py                    # everything → docs/assets/screens/
.venv/bin/python tools/screenshots.py --only web         # web interface only (or: widgets)
```

## On a real stand

From your computer, in the repository folder:

```bash
./deploy.sh                 # full setup (first time, after system changes)
./deploy.sh --quick         # only copy the app and restart it – a few seconds
```

Logs on the stand:

```bash
ssh pi@plinth.local journalctl -u plinth-display -f
```

App options on the stand go into `~/.config/plinth/stand.env`, e.g. `NP_ARGS=--stats 10`.

## Releases

1. Write the new version into `VERSION`.
2. Push a tag: `git tag v0.2.0 && git push origin v0.2.0`.
3. The workflow `release.yml` builds the web interface and the package and creates the GitHub release. Its text
   appears on the stands as "What's new?".

A tag with a hyphen (`v1.3.0-beta.1`) becomes a pre-release; only stands with "Beta versions" switched on get it.
To build a package locally: `python3 release/build.py --skip-web --version 0.2.0 --repo owner/name` → `release/dist/`.

To test updates without GitHub, point a stand to a server that answers like the GitHub API
(`/repos/<repo>/releases`) with `PLINTH_UPDATE_API=http://127.0.0.1:PORT`. In a development folder (without
`launcher.py`) updates are switched off.

## Contributing

Contributions are welcome – see
[CONTRIBUTING.md](https://github.com/plinth-audio/plinth/blob/main/CONTRIBUTING.md). Contributions need the
contributor agreement described there.
