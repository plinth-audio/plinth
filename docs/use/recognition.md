# Music recognition

The stand can recognize which song is playing and show its title, artist and cover. This is **off** until you
switch it on. Everything else works just the same without it.

## Switch it on

1. Go to **Music → Music recognition**.
2. Choose a service. **Demo** shows made-up titles and is just for trying things out. Real services come as
   [plugins](plugins.md) – for example ShazamIO (below).
3. For real services the stand asks first. While music is playing, it then now and then sends a short recording
   (a few seconds) or a fingerprint calculated from it over the internet. This never happens during silence and
   never when the microphone is off.

Services that send real audio also wait while people are talking at the stand – the title shown stays until then.
Shazam only sends a fingerprint from which no voice can be heard, so it can recognize a new song even during a
conversation. The stand waits for a moment in which little is being said. If the voices are much louder than the
music, it can still take a while or fail – then turn the music up a little or move the stand closer to the speaker.

### ShazamIO

1. Under **Plugins → Catalog**, tap **Install** next to "ShazamIO". The stand downloads a few extra programs from
   the internet; this takes a few minutes, and the progress is shown.
2. Under **Music → Music recognition**, choose "ShazamIO" and confirm.

!!! warning "Unofficial"
    ShazamIO is not an official Shazam product. It may stop working at some point. Everything else on the stand
    keeps working as usual.

## Sonos: the speaker tells the title

If you stream music on a Sonos speaker, it already knows what is playing. With the **Sonos** plugin the stand simply
asks it: title, cover and progress appear right away. This needs no account and no recognition service, and it only
uses your home network.

1. Under **Plugins → Catalog**, tap **Install** next to "Sonos".
2. Under **Music → Music recognition → Title from the speaker**, choose "Sonos".
3. Choose the **Room**. "Automatic" takes the speaker that is playing something.

| What is playing | Where the title comes from |
|---|---|
| Streaming, for example Spotify or Apple Music (AirPlay) | the speaker |
| A record on the line-in, or TV sound | recognized by sound, as described above |
| Radio | the speaker, if the station sends the title – otherwise recognized by sound |

The visualizations still use the microphone. If it is muted, title and cover keep working while you stream.

If you never want songs to be recognized by sound, switch off **Otherwise recognize by sound**.

!!! note "No speaker found?"
    The stand and the speaker must be in the same network (not in a guest network). Sonos can also switch this
    access off: in the Sonos app, look for **UPnP** in the security settings. Sonos does not officially document
    this access, so it may stop working at some point.

## When does it recognize a new song?

- After the short pause between two songs, usually within about 5 seconds.
- When one song runs straight into the next (live albums, mixes), usually from the changed sound. You can switch
  this off under **Detect song changes without a pause**.
- To be safe it also checks at the interval you set under **Check whether a new song is playing**. Shorter means
  faster, but more requests over the internet. Some services do not allow frequent requests (ShazamIO at most every
  30 seconds) – that is noted there.
- ShazamIO also knows where in the song you are. The stand then asks again exactly when the song ends.

If a song has ended and the next one is not recognized, the title disappears from the display after a few seconds.

## Where the title appears

You decide that in your [views](views.md):

- With the widgets **Cover**, **Title** and **Progress** you place them exactly where you want – best in a separate
  layout for **Song recognized**. The widget **Cover and title** shows both together.
- The **Notification** shows a new song briefly for a few seconds.
- As a colour you can choose **From the cover** almost everywhere.

## Library: recognizing songs by itself

When the service recognizes a song, the stand keeps listening and remembers a **fingerprint** of the song – no
music, just numbers. When the song plays again later, the stand recognizes it by itself: faster, without the
internet and without asking the service. This way you run into Shazam's limits less often.

You find it under **Music → Library**.

![The library: a table of songs with cover, artist, how much is learned and how often each was recognized](../assets/screens/web-library-light.webp#only-light){ .screen }
![The library: a table of songs with cover, artist, how much is learned and how often each was recognized](../assets/screens/web-library-dark.webp#only-dark){ .screen }

- A song gets **more complete every time it plays**. It only learns what it has heard, and only parts without
  talking and without pauses. The blue bar under each song shows which parts it already knows.
- The table shows how much of each song is learned, how often it was recognized again and when it was added.
  Search by title, artist or album, filter (for example "Never recognized again" or "Partly learned"), and click a
  column header to sort. The library needs about 1 MB per minute of music.
- **Remove** a song if something was learned wrongly: select rows (also several), then "Remove". It is learned
  again the next time it is recognized. "Delete all" empties the library.
- If the stand only knows part of a song, it checks the position in the song once with the service – choruses
  repeat, and the progress would be wrong otherwise.
- The switch at the top turns learning and recognizing off. It only works while a recognition service is chosen.

## Listening log: scrobble your records

The stand writes down which songs it recognized. You can download this list as a file and submit it to
[Last.fm](https://www.last.fm) or your own server. The stand itself sends nothing and needs no account for this.

1. Under **Music → Listening log**, choose the **Period**. "Since the last download" only contains what is new.
2. Tap **Download**. You get a file ending in `.scrobbler.log`, the same format that music players with Rockbox write.
3. If a song was recognized wrongly, open the file in a text editor and delete its line.
4. Submit the file with a tool that reads this format, for example
   [rb-scrobbler](https://github.com/jeselnik/rb-scrobbler) on your computer. The times in the file are in UTC, so
   if the tool asks for a time offset, use 0.

- A song counts as **listened** (`L`) when at least half of it or 4 minutes played. Otherwise, or if the song is
  no longer than 30 seconds, it is marked as skipped (`S`), and the tools leave it out.
- The song playing right now is not included yet. It comes with the next download.
- **Include streamed songs** adds songs whose title came from the speaker. Leave it off if your streaming service
  already scrobbles them, otherwise they count twice.
- Last.fm does not accept songs that were played too long ago, so it is best to submit every week or two.
- The stand keeps the last 5000 songs.
