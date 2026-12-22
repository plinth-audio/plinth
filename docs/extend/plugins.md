# Package and share a plugin

A **plugin** is how you hand your widget, recognition service or title source to people who never open a terminal. They
upload it in the web interface under **Plugins**, or install it from the catalog with one click. It is checked
first and starts running right away, without a restart.

## Structure

```
pulse/
  plugin.json
  pulse.py            # any number of widgets and services, also in several files
  _helpers.py         # files starting with _ are not loaded automatically: from . import _helpers
  requirements.txt    # optional: extra Python packages
  locales/de.json     # optional: translations
  README.md           # optional
```

`plugin.json`:

```json
{
  "id": "pulse",
  "name": "Pulse",
  "version": "1.0.0",
  "api_version": 1,
  "author": "Your name",
  "description": "One sentence for the list in the web interface."
}
```

| Field | Meaning |
|---|---|
| `id` | a–z, 0–9, `_` and `-`; unique. A plugin with the same `id` is an update of it. |
| `version` | like `1.2.3`. Raise it with every change. |
| `api_version` | the `plinth.views.API_VERSION` you built against. A stand with a lower version refuses the plugin and asks the user to update first. |
| `author`, `description` | shown in the web interface. |

Complete example:
[`app/examples/plugins/pulse/`](https://github.com/plinth-audio/plinth/tree/main/app/examples/plugins/pulse).

A single `.py` file can be uploaded too; the stand then creates the description from the first widget in it.

## Check and pack

```bash
python -m plinth.plugins check examples/plugins/pulse     # checks it the way an upload does
python -m plinth.plugins pack examples/plugins/pulse      # → pulse-1.0.0.zip
```

When a plugin is uploaded, the stand checks it in a separate process (at most 60 seconds): it imports it, creates
every widget and draws 10 frames with a test signal, and creates every recognition service and title source. If anything fails,
nothing is installed and the user sees the error with its traceback. A widget that needs more than 15 ms per frame
on a computer gets a warning.

Limits: the `.zip` at most 2 MB, unpacked at most 10 MB and 200 files; no paths with `..`, no symbolic links. One
common top folder inside the zip is fine; `__MACOSX` is ignored.

Installed plugins live in `~/.config/plinth/plugins/<id>/` and are kept during updates.

## Extra Python packages

Put a `requirements.txt` into the folder: package names with versions only, e.g. `humanize>=4`, at most 30 lines,
no URLs, paths or options.

- When the plugin is installed, the stand installs what is missing into `~/.config/plinth/plugins/.deps/<id>/`.
  Packages the app already has (`numpy`, `pygame`, `aiohttp` …) are not installed twice and take precedence.
- Only **ready-made packages (wheels) for Linux arm64 and Python 3.11** work. Anything that would have to be
  compiled is refused with a clear message.
- On a Pi Zero 2 this can take a few minutes; the web interface shows the progress.
- After an app update the stand reinstalls the packages by itself if needed. If that fails (no internet), the
  plugin stays off and the web interface offers "Install packages again".

## Translations

Write all texts in English: names, setting labels, help texts, option labels, descriptions, error messages. To
translate them, add `locales/de.json` that maps English to German:

```json
{
  "Pulse": "Puls",
  "Show ring": "Ring anzeigen",
  "Server not reachable ({error})": "Server nicht erreichbar ({error})"
}
```

Placeholders in `{braces}` are matched, so error messages that are put together at run time are translated too.
Missing entries simply stay English.

## Publish in the catalog

The catalog is the repository
[plinth-plugins](https://github.com/plinth-audio/plinth-plugins). Every stand reads it under
**Plugins → Catalog**.

1. Add your plugin as a folder `plugins/<id>/` (folder name = `id`) and open a pull request.
2. An automatic check runs the same test as a stand, makes sure all packages exist as wheels for the Pi, checks
   that the version was raised, and marks places worth a closer look (network, starting programs, `eval` …).
3. The maintainer reads the code. Only after that is the pull request merged, and the plugin appears in the
   catalog as **Community**.

Details and rules: [CONTRIBUTING.md](https://github.com/plinth-audio/plinth-plugins/blob/main/CONTRIBUTING.md)
in that repository.
