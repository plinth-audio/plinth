# Write a widget

Everything the display shows comes from small Python classes called **widgets**: spectrum, waveform, VU meter,
clock, cover, title and so on. To make your own, you need one `.py` file with one class.

## Widgets, views and layouts

- A **widget** is the class you write.
- A **view** is an entry in the list that the button on the stand cycles through. It has a name, a colour and
  one or more **layouts**.
- A **layout** places widgets on a grid of **24 × 6 cells** (80 × 80 pixels each on the display). Which layout is
  shown depends on the state of the stand: microphone muted, idle, song recognized, song not recognized.

Your widget does not need to know about any of this. It is created when its layout is needed, and `activate()`
tells it when it becomes visible again. Users can place the same widget **several times** – in different views
or twice in one layout. Every placement is its own instance, so keep state in `self`, never in class or module
variables.

## The shortest example

```python
import pygame
from plinth.views import Frame, View


class PulseView(View):
    id = "pulse"          # unique, lowercase, no spaces (stored in the settings)
    name = "Pulse"        # shown in the editor
    order = 50            # position in the widget bar

    def draw(self, surf: pygame.Surface, frame: Frame, dt: float):
        surf.fill(self.palette.background)
        r = 40 + frame.bands[:8].mean() * 180
        pygame.draw.circle(surf, self.palette.top, (self.w // 2, self.h // 2), int(r))
```

A complete version with settings is in
[`app/examples/views/pulse.py`](https://github.com/plinth-audio/plinth/blob/main/app/examples/views/pulse.py).

## Try it

On your computer (see [Develop on a computer](development.md)), in the `app/` folder:

```bash
python -m plinth --source test --views-dir examples/views --view pulse
```

- `--source test` plays a test signal, so you do not need a microphone.
- `python -m plinth --list-views` lists every widget that was found.
- `--screenshot image.png --frames 60` saves a picture without opening a window.
- A new widget gets a view of its own on the first start; more can be added in the web interface.

To install it on a stand permanently, copy the file to `~/.config/plinth/views/` – or, better, package it as a
[plugin](plugins.md) so that people can install it from the web interface.

A widget with the `id` of a built-in one (for example `spectrum`) replaces it. If a widget disappears (file
deleted, plugin switched off, safe mode), its views and settings are kept and simply skipped.

## What your widget gets

### The drawing surface

`surf` is as large as the widget in the layout – anything from a few cells up to the whole display
(1920 × 480). Use `self.w` and `self.h`; never assume a fixed size, and derive font sizes and spacing from them
(see `views/clock.py`). If the user resizes the widget, a new instance is created. Rotating and scaling for the
real panel is done by the app.

`surf` still contains the previous frame. If you do not clear it, you get an afterglow (see `views/waveform.py`).

### `frame` – the audio analysis, about 30 times per second

| Field | Content |
|---|---|
| `bands` | numpy array: spectrum in logarithmic bands from 40 Hz to 16 kHz, values 0 … 1, smoothed, with automatic gain and the user's **Bass** and **Contrast** settings |
| `bass` | level of the bass, 0 … 1, independent of the **Bass** setting – use this for anything that pulses with the bass. On stands older than v0.1.3 it does not exist: `getattr(frame, "bass", 0.0)` |
| `peaks` | peak marks per band, 0 … 1 |
| `samples` | the last 4096 raw samples, mono, −1 … 1 |
| `channel_db` | RMS level left/right in dBFS (about 43 ms) |
| `level_db` | overall level in dBFS |
| `silent` | `True` when it is quiet |
| `no_signal` | `True` when the microphone delivers nothing at all |
| `track` | the recognized song, or `None` (see below) |
| `events` | events of the last 2 seconds (see below) |

### Everything else

- **`dt`** – seconds since the last frame. Always compute movement with `dt`, not per frame: the frame rate
  varies.
- **`self.palette`** – the colours chosen for this widget: `background`, `top`, `bottom`, `peak` (RGB tuples).
- **`self.ctx`** – `size`, `palette`, `bands` (number of bands), `samplerate`, `settings`.
- **`self.setting(key)`** – the current value of one of your settings.

### The recognized song

When song recognition is on and knows the song, `frame.track` is a `Track` – otherwise `None`. A widget must
always work without it.

| Field | Content |
|---|---|
| `title`, `artist`, `album`, `year` | text, empty if unknown |
| `cover` | `pygame.Surface`, square, or `None` |
| `colors` | `Palette` from the cover, or `None` |
| `since` | time of recognition (`time.time()`); changes with every new song |
| `progress(now)` | `(position, length)` in seconds; length 0 if unknown |

Do not render text every frame – it is slow on the Pi. Prepare it once per song, for example when
`(id(track), track.since)` changes. Helpers: `plinth.trackinfo` (`fit`, `render_lines`, `rounded`). Example:
`views/songinfo.py`.

The palette **"From the cover"** works in every widget: on each new song, `set_palette()` is called with the cover
colours.

### Events

`frame.events` is a tuple of `plinth.events.Event` with `kind`, `seq` (running number), `at`
(`time.monotonic()`) and `data`:

| `kind` | When | `data` |
|---|---|---|
| `"track"` | a new song was recognized | `{"track": Track}` |
| `"mic_off"`, `"mic_on"` | the microphone button was pressed | – |
| `"preview"` | "Show on the display now" in the editor | `{"track": Track}` |

An event stays in the list for 2 seconds, so that a widget whose layout has only just appeared still sees it.
Remember the highest `seq` you have seen and react only to newer ones:

```python
new = [e for e in getattr(frame, "events", ()) if e.seq > self._seen]
if new:
    self._seen = max(e.seq for e in new)
```

Example: `views/notify.py`.

## Settings

Describe your settings in `settings_schema`. The web interface builds the controls from it – no web code needed.
Values are checked, saved and applied immediately.

```python
from plinth.views import Setting, View

class PulseView(View):
    settings_schema = [
        Setting("size", "Size", "range", 100, min=50, max=150, step=5, unit="%"),
        Setting("ring", "Show ring", "bool", True),
        Setting("shape", "Shape", "choice", "circle", options=[("circle", "Circle"), ("square", "Square")]),
    ]

    def draw(self, surf, frame, dt):
        size = self.setting("size")      # always the current value
```

| Type | Control | Fields |
|---|---|---|
| `bool` | switch | – |
| `range` | slider | `min`, `max`, `step`, `unit` |
| `choice` | segments (up to 4 options), otherwise a drop-down | `options` = list of (value, label) |
| `color` | colour field with picker | value `{"color": "#rrggbb", "alpha": 0–100}`; instead of a hex value also `"top"`, `"bottom"`, `"peak"` = palette colour |
| `gradient` | gradient bar with 2–6 stops | value = list of `{"pos": 0–100, "color": …, "alpha": …}` |

All types also accept `help` (a short text under the label) and `visible_if` (only show it when other values
match, e.g. `visible_if={"mode": "color"}`; a list means "one of these", e.g. `{"style": ["ring", "dots"]}`).
If something has to be recalculated after a change, override `settings_changed(self)`.

To turn colour values into pixels: `from plinth.views.fill import rgba, ramp`.

Labels are written in English. To translate them, a plugin can bring a `locales/de.json` (see
[Plugins](plugins.md#translations)).

## Class attributes

All optional, with sensible defaults.

| Attribute | Meaning |
|---|---|
| `min_size = (4, 2)` | smallest size in cells (width, height) |
| `default_size = (8, 6)` | size when added; if it does not fit, the largest free gap is used |
| `aspect = None` | fixed aspect ratio as a hint for the editor (cover: `1.0`) |
| `category = "klang"` | group in the widget bar: `"klang"` (Sound), `"lied"` (Song) or `"sonstiges"` (Other) |
| `needs_track = False` | only shows something with a recognized song |
| `transparent = False` | `True`: the widget gets a transparent surface; clear it with `self.clear(surf)` instead of `surf.fill(...)`, and layers below show through. All built-in widgets do this. |
| `floating = False` | floats above the other widgets and may cover them (like the notification); its surface is transparent |
| `showing` (instance) | for floating widgets: `False` while nothing is visible – then nothing is blended, which saves time |
| `calm = False` | `True`: fits quiet moments (clock, fireplace …); a view made only of calm widgets gets no extra idle layout |
| `uses_palette = True` | `False`: the widget ignores the palette, so the web interface shows no colour choice |
| `full_redraw = False` | `True`: `draw()` paints the whole surface every frame (allows a faster path) |
| `fps = None` | maximum frame rate; calm widgets e.g. `2` – saves power on the Pi |
| `default_palette = "weiss"` | palette for new views: `weiss` (white), `bernstein` (amber), `ozean` (ocean), `sonnenuntergang` (sunset), `vfd` (blue-green), `cover` |
| `max_slots = None` | at most this many views of this widget |
| `auto_add = True` | create a view automatically during first setup |

Layers (order, opacity, blending, hiding) are set by the user in the editor. Your widget does not need to do
anything for them.

## Methods

| Method | When |
|---|---|
| `__init__(self, ctx)` | preparation. Call `super().__init__(ctx)` first. |
| `draw(self, surf, frame, dt)` | every frame. May return `False` when nothing has changed – the surface is then kept and the app saves work. |
| `set_palette(self, palette)` | the palette changed: rebuild prepared surfaces. Call `super().set_palette(palette)`. |
| `settings_changed(self)` | a setting changed. |
| `activate(self)` | the widget is becoming visible. |

## Keep it fast

The stand runs on a Raspberry Pi Zero 2 W. To stay smooth (25–30 frames per second):

- Prepare expensive things **once** (in `__init__` or `set_palette`): gradients, rendered text, dials. In
  `draw()`, only `blit`.
- No Python loops over pixels or samples – use numpy.
- Fonts: `from plinth import fonts; fonts.font(48, "Light")`, created once, not in `draw()`. These fonts also
  draw Japanese, Chinese, Korean and other scripts through a fallback font.
- For your own opaque surfaces, use `from plinth.surfaces import solid; solid((w, h))` instead of
  `pygame.Surface((w, h))`. For transparent ones, `pygame.Surface((w, h), pygame.SRCALPHA)`.
- No network access and no file access in `draw()`.
- Expensive on the Pi: clearing or darkening a whole surface (≈ 3 ms at 1920 × 480), anti-aliased lines, anything
  with an alpha channel. Cheap: simple lines, copying prepared images.
- Measure with `--stats 10`: frame rate and CPU time per frame go to the log.

## Errors

If a widget raises an exception, the app shows a short note in its place and writes the error to the log; the
other widgets keep running. A file that cannot be loaded at all is skipped.

If the whole app crashes three times within 5 minutes shortly after starting, it starts in **safe mode**: without
plugins and without `~/.config/plinth/views/`. The web interface then offers "Start normally". On a computer:
`--safe-mode`.

!!! warning
    Widgets are normal Python code with full access to the Pi. Only install files from sources you trust.

## Versions

`plinth.views.API_VERSION` (currently 3) goes up only when `View`, `ViewContext` or `Frame` change in an
incompatible way. New fields in `Frame` do not count. Older widgets keep working: attributes added later
(`floating`, `showing`, `uses_palette`, `transparent`, `calm`, `frame.events`) simply do not exist on older
stands – read them with `getattr(…)`.
