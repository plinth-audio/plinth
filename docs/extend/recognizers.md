# Write a recognition service

Song recognition is interchangeable. The stand itself only brings the **Demo** service (made-up titles, no
internet). Real services – ShazamIO, a paid API, your own server – come as [plugins](plugins.md): the same
package as for widgets, with a class that inherits from `Recognizer`. A plugin may contain widgets and services
together.

## The shortest example

```python
import json
import urllib.request

from plinth.recognition import Recognizer, RecognizerError, Track, to_wav
from plinth.settings import Setting


class MyService(Recognizer):
    id = "myservice"                      # unique, lowercase
    name = "My service"
    description = "Recognizes songs through my own server."
    privacy = "Audio snippets are sent to your server (address below)."   # shown before switching on
    sends_audio = True                    # audio leaves the house → the user has to agree explicitly
    min_interval = 20                     # on average at most one request every 20 s
    snippet_seconds = 10                  # length of the snippet
    first_snippet_seconds = 5             # optional: try a new song with 5 s first (faster)
    samplerate = 16000                    # sample rate of the snippet (mono)
    settings_schema = [
        Setting("url", "Address", "text", "https://example.org/recognize", max=200),
        Setting("token", "Access key", "text", "", secret=True, max=200),
    ]

    def recognize(self, audio):           # numpy float32, mono, −1 … 1
        if not self.setting("token"):
            raise RecognizerError("Please enter an access key.")
        req = urllib.request.Request(
            self.setting("url"), data=to_wav(audio, self.samplerate),
            headers={"Authorization": f"Bearer {self.setting('token')}", "Content-Type": "audio/wav"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.load(r)
        except OSError as e:
            raise RecognizerError(f"Server not reachable ({e})")
        if not data.get("match"):
            return None                   # nothing recognized
        return Track(data["title"], data.get("artist", ""), data.get("album", ""),
                     cover_url=data.get("cover", ""), key=data.get("key", ""))
```

A complete example with extra packages is the
[ShazamIO plugin](https://github.com/plinth-audio/plinth-plugins/tree/main/plugins/shazam): a `requirements.txt`
with `shazamio`, a fingerprint calculated on the device, the answer turned into a `Track`.

## Position and length (recommended)

If your service knows where in the song the snippet is, set `track.position` to the position in seconds **at the
end of the snippet**, and `track.duration` to the length of the song. The stand then calculates when the song
ends, checks shortly before, and asks for the new song right afterwards – even when songs run into each other
without a pause. The Progress widget can then show the remaining time.

## What the stand takes care of

- **When to ask:** only while music is playing – not during silence, not while the microphone is off, and not
  while people are talking at the stand (so your service never receives conversations). Right after a new song
  starts (after a pause, or when the sound changes clearly), otherwise at the interval the user chose
  (15 s – 5 min).
- **How often:**
    - `min_interval` – on average at most one request every this many seconds. For a new song up to 3 requests
      may come closer together (short snippet, then a full one).
    - `min_spacing` – never two requests closer than this (default 3 s).
    - For all services: after misses in a row at least 10, 20, then 40 s, and at most 6 requests in 5 minutes
      (except "Recognize now" by hand).
    - If the service names a waiting time in its answer, set `self.wait_hint = <seconds>` in `recognize()`
      (respected up to 60 s).
- **`fingerprint_only = True`:** only a fingerprint leaves the device, no audible voice. Such services may also
  ask while people are talking.
- **Errors:** raise `RecognizerError("…")`; the message appears in the web interface, and the stand waits longer
  and longer (30 s, 60 s … up to 10 min). If the service rate-limits you (HTTP 429), set `retry_after` in
  seconds: `err = RecognizerError("…"); err.retry_after = 300` – the stand then waits at least that long (at most
  1 hour). Other exceptions go to the log with a traceback; the app keeps running.
- **Nothing recognized:** return `None`. After two misses in a row, the title disappears.
- **Cover:** give `cover_url` (downloaded, at most 3 MB) **or** `cover_bytes` (JPEG/PNG). The stand crops it to a
  square and calculates the "From the cover" palette.
- **Same song:** the same `key` (or the same title and artist) counts as the same song – no new notification.
- **Library:** once your service has recognized a song with a known position and length, the stand learns its
  fingerprint and recognizes it again by itself. You do not have to do anything for this.
- **Settings:** like widgets, via `settings_schema`, plus the type `"text"` (with `max` = maximum length).
  `secret=True` means the value is stored but never sent back to the web interface. Stored in
  `~/.config/plinth/recognition.json` with permissions 600.

## Rules

- `__init__` must be fast and must not use the network – it also runs during the check when uploading.
- `recognize()` runs in its own thread and may block, but should be done after about 30 seconds at most. Set
  timeouts!
- `close()` is called when the service is deselected or its settings change. Close connections there.
- Extra Python packages go into a `requirements.txt` next to `plugin.json` (see [Plugins](plugins.md)). For simple
  HTTP, `urllib.request` from the standard library is enough. Import heavy packages inside `recognize()`, so the
  app starts faster.
- Unofficial services can change or block access at any time. Choose a generous `min_interval` and write a clear
  `privacy` text.

## Try it

```bash
python -m plinth.plugins check my-plugin/                  # checks it like an upload does
python -m plinth --source test --plugins-dir ./plugins     # then choose it under Music → Music recognition
```

Use `--recognition-config some-file.json` while testing, so your tests do not touch the recognition settings of
your real stand.
