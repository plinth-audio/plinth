# Widgets

All widgets that come with Plinth. In the editor they are grouped into **Sound**, **Song** and **Other**.
Plugins can add more.

## Sound

These react to what the microphones hear. They work without song recognition.

| Widget | What it shows |
|---|---|
| **Spectrum** | Bars from deep (left) to high (right). |
| **Waveform** | The sound wave, like an oscilloscope, with a gentle afterglow. |
| **Glow line** | The spectrum as a glowing curve with echoes and sparks. |
| **VU meter** | Two analogue needle meters, left and right channel. |
| **Ambient light** | Soft clouds or northern lights that pulse with the bass. |
| **Song history** | The loudness over time, best as a narrow strip at the bottom. With a recognized song it spans the whole song from start to end: the part you have heard is bright, a line marks "now". Without a song you see the last 1, 2 or 5 minutes, including pauses between songs. |
| **Turntable** | A record spinning on a turntable. The tonearm sets down when music plays; with a recognized song the cover is the label and the needle moves inward with the song. |
| **Spectrogram** | The notes over time as colour – deep notes at the bottom, new sound on the right (or from top to bottom). Quiet parts are transparent, so it fits well under the cover and title. |
| **Beat and tempo** | Pulses with the beat and shows the tempo in **BPM** (beats per minute) – as a ring, four dots or a flash across the whole area. It needs a few seconds after a song starts. With calm music without a clear beat, or while people talk, it shows "–". |

## Song

These need [song recognition](recognition.md).

| Widget | What it shows |
|---|---|
| **Cover** | The cover of the current song. |
| **Title** | Title, artist and, if you like, album and year. Can show "From your collection" (see [Discogs](discogs.md)). |
| **Progress** | Elapsed and remaining time. If the recognition service does not know the length of the song, the bar shimmers calmly and counts the time up – that is not an error. |
| **Cover and title** | Big cover with title, artist, album and a fine spectrum, across the whole display. |
| **Album mosaic** | Tiles with the covers of the most recently recognized songs, newest first. The list is kept when the stand is switched off. |
| **Record shelf** | Your most recently recognized records as spines on a shelf. Now and then one slides out and shows its cover. |
| **Listening stats** | How much music played this week (or in 30 days), one bar per day, and your most played artists. Listening time is counted even without song recognition. |
| **Discogs collection** | The covers of your record collection – see [Your record collection](discogs.md). |

As a colour you can choose **From the cover** almost everywhere: the colour then adapts to every song.

## Other

| Widget | What it shows |
|---|---|
| **Clock** | A calm clock with date. |
| **Flip clock** | A retro clock with flaps that flip over every minute. Housing on or off, in your own colour; dark or light flaps. |
| **Word clock** | The time in words: "It’s just after half past ten". The German version can say "Viertel nach zehn" or "viertel elf". |
| **Lava lamp** | Soft blobs rising and sinking slowly – a little faster with music. |
| **Raindrops** | Drops on a window pane that can lie on top of other widgets (template "Rain on the window": the word clock behind wet glass). |
| **Snowfall** | Flakes fall over everything below, and snow settles at the bottom. As a **snow globe** the snow mostly lies at the bottom and is stirred up by every new song (or every few minutes). |
| **Fairy lights** | Colourful or white lamps at the top of the display. Without music they twinkle calmly, with music they blink with the beat. |
| **Fireplace** | Flames with rising sparks that flare up with music. Also as a blue gas flame. |
| **Background** | A colour or a gradient. In a gradient, tap the bar to add a colour stop and drag stops to move them; each stop has a colour and an opacity, so the gradient can fade out to transparent. Direction: to the right, downwards, diagonal or round. |
| **Notification** | Appears briefly on a new song or when the microphone is switched on or off – see [Notifications](views.md#notifications). |
| **Indicator** | Small circles showing the state of the stand: microphone (muted), song recognition (searching, paused, error), update available, Wi-Fi (weak or gone), power supply (too weak) and temperature. Shown **only when something is wrong** (default) or **always**, in traffic-light colours or the colour of the view. |

!!! tip "Templates for calm moments"
    Under **+ Add view** you find templates such as "Calm clock", "Flip clock", "Word clock", "Rain on the
    window", "Lava lamp", "Listening stats", "Record shelf", and for the winter "Winter evening", "Fireplace" and
    "Snow globe".
