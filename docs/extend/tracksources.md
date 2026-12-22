# Write a title source

A [recognition service](recognizers.md) listens and guesses. A **title source** is told: something in your network
already knows what is playing – a network speaker, a music server, a media player. The stand then shows title,
cover and progress without the microphone and without asking a recognition service.

Title sources come as [plugins](plugins.md), with a class that inherits from `TrackSource`. Set `"api_version": 3`
in `plugin.json`.

## The shortest example

```python
import json
import urllib.request

from plinth.recognition import Track
from plinth.settings import Setting
from plinth.tracksource import NowPlaying, SourceError, TrackSource


class MyPlayer(TrackSource):
    id = "myplayer"                       # unique, lowercase
    name = "My player"
    description = "Reports what my music server is playing."
    poll_seconds = 2                      # pause between two polls
    settings_schema = [
        Setting("url", "Address", "text", "http://player.local/status", max=200),
    ]

    def poll(self):
        try:
            with urllib.request.urlopen(self.setting("url"), timeout=3) as r:
                data = json.load(r)
        except OSError:
            raise SourceError("The player is not reachable.")
        if not data.get("playing"):
            return NowPlaying(False)
        if not data.get("title"):
            return NowPlaying(True)       # plays, but the title is unknown → recognize by sound
        return NowPlaying(True, Track(
            data["title"], data.get("artist", ""), data.get("album", ""),
            cover_url=data.get("cover", ""),
            position=data.get("position", -1), duration=data.get("length", 0)), place="Living room")
```

A complete example is the
[Sonos plugin](https://github.com/plinth-audio/plinth-plugins/tree/main/plugins/sonos).

## What to return

| `poll()` returns | The stand |
|---|---|
| `NowPlaying(True, track)` | shows this title; recognition by sound rests |
| `NowPlaying(True)` | plays, but the title is unknown (line-in, TV): recognizes by sound, unless the user switched that off |
| `NowPlaying(False)` or `None` | keeps the last title for 12 seconds with the progress standing still, then recognizes by sound again |
| raises `SourceError("…")` | shows the message in the web interface, tries again less and less often (up to every 30 s); the title stays for 12 seconds |

- **Position:** `track.position` is the position in seconds at the moment of returning, `track.duration` the length.
  The stand counts on by itself and only corrects larger deviations, so whole seconds are fine.
- **Same song:** the same `key` (or the same title and artist) counts as the same song.
- **Cover:** `cover_url` or `cover_bytes`, as with recognition services. If a new title has no cover address yet, the
  stand waits up to 3 seconds for one.
- `place` (optional) is shown in the web interface, for example the room.

## Suggestions for a setting

If you override `choices(key)`, a setting of type `"text"` becomes a list in the web interface – for example with the
speakers found in the network:

```python
    def choices(self, key):
        return [("", "Automatic"), ("kitchen", "Kitchen")]      # (value, label)
```

## Rules

- `__init__` must be fast and must not use the network – it also runs during the check when uploading.
- `poll()` and `choices()` run in threads and may block, but should be done after about 5 seconds. Set timeouts!
- `close()` is called when the source is deselected or its settings change.
- Only read. A title source should never control the player without being asked.

## Try it

```bash
python -m plinth.plugins check my-plugin/                  # checks it like an upload does
python -m plinth --source test --plugins-dir ./plugins --recognition-config test.json
```

Then choose it under **Music → Music recognition → Title from the speaker**.
