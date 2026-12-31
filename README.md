<h1>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo/logo-dark.svg">
  <img src="docs/assets/logo/logo-light.svg" alt="plinth" width="280">
</picture>
</h1>

**A record stand that listens.** Lean an album cover against the clear acrylic panel, and the 8.8″ bar display in
the base comes alive with the music playing in the room: spectrum, waveform, VU meters, a glowing line, and calm
clocks when it is quiet. If you like, it also recognizes the song and shows title, artist and cover.

<p align="center">
  <img src="docs/assets/plinth.webp" alt="The stand with changing album covers: the display shows the song and moves with the music, and turns into a clock at night (rendered animation)" width="800">
</p>

[![Release](https://img.shields.io/github/v/release/plinth-audio/plinth?sort=semver)](https://github.com/plinth-audio/plinth/releases/latest)
[![Docs](https://img.shields.io/github/actions/workflow/status/plinth-audio/plinth/docs.yml?branch=main&label=docs)](https://plinth-audio.github.io/plinth/)
[![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial-blue)](LICENSE.md)

You set everything up in the browser, on a phone or a computer. In the layout editor you arrange widgets on the
display and see the result live:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screens/web-editor-dark.webp">
    <img src="docs/assets/screens/web-editor-light.webp" alt="The layout editor in the browser: layouts at the top, the live display in the middle, widgets below, layers and settings on the right" width="800">
  </picture>
</p>

This repository contains the **software** that runs on the stand (a Raspberry Pi Zero 2 W):

| Folder | What it is |
|---|---|
| `app/` | The display app (Python, pygame). Visualizations are plugins ("views"). |
| `web/` | The web interface (Nuxt, built to static files) for all settings and one-click updates. |
| `system/` | Button service, boot splash, systemd units. |
| `setup.sh`, `deploy.sh` | Set up a Pi from scratch, or deploy from a Mac during development. |
| `release/` | Builds the release package that stands download as updates. |
| `docs/` | The documentation website (build, use, extend). |

Related repositories:

- [plinth-hardware](https://github.com/plinth-audio/plinth-hardware): the 3D-printed enclosure, print files,
  drawings and the shopping list.
- [plinth-plugins](https://github.com/plinth-audio/plinth-plugins): the plugin catalog (for example song
  recognition).
- [plinth-cubes](https://github.com/plinth-audio/plinth-cubes): software of the
  [light cubes](https://plinth-audio.github.io/plinth/cubes/), small lamps that glow with the music.

## License

Free for **personal and other noncommercial use**: use it, change it, extend it, share it.
Commercial use (selling stands, kits or the software, or using it in a business) needs permission – see
[COMMERCIAL.md](COMMERCIAL.md).

- Software: [PolyForm Noncommercial 1.0.0](LICENSE.md)
- Documentation in `docs/`: [CC BY-NC-SA 4.0](docs/LICENSE.txt)

This is *source-available* software, not "open source" in the OSI sense, because commercial use is not included.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).
