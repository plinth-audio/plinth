# Widgets

All widgets that come with plinth. In the editor they are grouped into **Sound**, **Song** and **Other**.
Plugins can add more.

## Sound

These react to what the microphones hear. They work without song recognition.

| Widget | What it shows |
|---|---|
| **Spectrum** | Bars from deep (left) to high (right). |
| **Waveform** | The sound wave, like an oscilloscope, with a gentle afterglow. |
| **Hi-fi display** | The spectrum as glowing segments, like the displays of hi-fi systems and car radios around 2000. Unlit segments stay faintly visible. You choose the number of bars, red segments at the top and the frequencies below. It starts in **Blue-green**, but every colour works. |
| **Glow line** | The spectrum as a glowing curve with echoes and sparks. |
| **VU meter** | Two analogue needle meters, left and right channel. |
| **Ambient light** | Soft clouds or northern lights that pulse with the bass. |
| **Song history** | The loudness over time, best as a narrow strip at the bottom. With a recognized song it spans the whole song from start to end: the part you have heard is bright, a line marks "now". Without a song you see the last 1, 2 or 5 minutes, including pauses between songs. |
| **Turntable** | A record spinning on a turntable. The tonearm sets down when music plays; with a recognized song the cover is the label and the needle moves inward with the song. |
| **Spectrogram** | The notes over time as colour – deep notes at the bottom, new sound on the right (or from top to bottom). Quiet parts are transparent, so it fits well under the cover and title. |
| **Beat and tempo** | Pulses with the beat and shows the tempo in **BPM** (beats per minute) – as a ring, four dots or a flash across the whole area. It needs a few seconds after a song starts. With calm music without a clear beat, or while people talk, it shows "–". |

<div class="displays" markdown>
<figure markdown="span">
![Blue bars](../assets/screens/widget-spectrum.webp){ loading=lazy }
<figcaption>Spectrum</figcaption>
</figure>
<figure markdown="span">
![Blue-green glowing segments with frequencies below](../assets/screens/widget-vfd.webp){ loading=lazy }
<figcaption>Hi-fi display</figcaption>
</figure>
<figure markdown="span">
![A glowing sound wave](../assets/screens/widget-waveform.webp){ loading=lazy }
<figcaption>Waveform</figcaption>
</figure>
<figure markdown="span">
![A glowing curve with echoes](../assets/screens/widget-glow.webp){ loading=lazy }
<figcaption>Glow line</figcaption>
</figure>
<figure markdown="span">
![Two needle meters on a warm yellow background](../assets/screens/widget-vu.webp){ loading=lazy }
<figcaption>VU meter</figcaption>
</figure>
<figure markdown="span">
![Soft blue northern lights](../assets/screens/widget-ambient.webp){ loading=lazy }
<figcaption>Ambient light (northern lights)</figcaption>
</figure>
<figure markdown="span">
![The loudness of the song so far, with a line for now](../assets/screens/widget-timeline.webp){ loading=lazy }
<figcaption>Song history</figcaption>
</figure>
<figure markdown="span">
![A record with tonearm, next to it the title and a spectrum](../assets/screens/widget-turntable.webp){ loading=lazy }
<figcaption>Turntable, with title and spectrum</figcaption>
</figure>
<figure markdown="span">
![The notes of the last minute as colours](../assets/screens/widget-spectrogram.webp){ loading=lazy }
<figcaption>Spectrogram</figcaption>
</figure>
<figure markdown="span">
![A ring with 120 BPM](../assets/screens/widget-beat.webp){ loading=lazy }
<figcaption>Beat and tempo</figcaption>
</figure>
</div>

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

<div class="displays" markdown>
<figure markdown="span">
![A cover, next to it title, artist, progress and a spectrum](../assets/screens/widget-cover-title.webp){ loading=lazy }
<figcaption>Cover, title, progress and spectrum</figcaption>
</figure>
<figure markdown="span">
![Two rows of covers](../assets/screens/widget-mosaic.webp){ loading=lazy }
<figcaption>Album mosaic</figcaption>
</figure>
<figure markdown="span">
![Record spines on a shelf, one record is pulled out](../assets/screens/widget-shelf.webp){ loading=lazy }
<figcaption>Record shelf</figcaption>
</figure>
<figure markdown="span">
![Listening time, one bar per day and the most played artists](../assets/screens/widget-stats.webp){ loading=lazy }
<figcaption>Listening stats</figcaption>
</figure>
<figure markdown="span">
![A cover with artist, title and year](../assets/screens/widget-discogs.webp){ loading=lazy }
<figcaption>Discogs collection</figcaption>
</figure>
</div>

As a colour you can choose **From the cover** almost everywhere: the colour then adapts to every song.

## Other

| Widget | What it shows |
|---|---|
| **Clock** | A calm clock with date. |
| **Flip clock** | A retro clock with flaps that flip over every minute. Housing on or off, in your own colour; dark or light flaps. |
| **Word clock** | The time in words: "It’s just after half past ten". The German version can say "Viertel nach zehn" or "viertel elf". |
| **LED ticker** | Your own text runs across the display like on an LED sign, always as tall as the widget. Large, medium or small dots, slow to fast, in one colour, a gradient or rainbow colours. |
| **Lava lamp** | Soft blobs rising and sinking slowly – a little faster with music. |
| **Raindrops** | Drops on a window pane that can lie on top of other widgets (template "Rain on the window": the word clock behind wet glass). |
| **Snowfall** | Flakes fall over everything below, and snow settles at the bottom. As a **snow globe** the snow mostly lies at the bottom and is stirred up by every new song (or every few minutes). |
| **Fairy lights** | Colourful or white lamps at the top of the display. Without music they twinkle calmly, with music they blink with the beat. |
| **Christmas village** | A snowy village at night with a lit Christmas tree and a snowman. Snow falls, shooting stars flash across the sky, and every few minutes Father Christmas flies by with his sleigh. You choose how often. |
| **Fireplace** | Flames with rising sparks that flare up with music. Also as a blue gas flame. |
| **Background** | A colour or a gradient. In a gradient, tap the bar to add a colour stop and drag stops to move them; each stop has a colour and an opacity, so the gradient can fade out to transparent. Direction: to the right, downwards, diagonal or round. |
| **Notification** | Appears briefly on a new song or when the microphone is switched on or off – see [Notifications](views.md#notifications). |
| **Indicator** | Small circles showing the state of the stand: microphone (muted), song recognition (searching, paused, error), update available, Wi-Fi (weak or gone), power supply (too weak) and temperature. Shown **only when something is wrong** (default) or **always**, in traffic-light colours or the colour of the view. |

<div class="displays" markdown>
<figure markdown="span">
![Time and date](../assets/screens/widget-clock.webp){ loading=lazy }
<figcaption>Clock</figcaption>
</figure>
<figure markdown="span">
![An orange flip clock](../assets/screens/widget-flipclock.webp){ loading=lazy }
<figcaption>Flip clock</figcaption>
</figure>
<figure markdown="span">
![Glowing dots forming the word VINYL](../assets/screens/widget-ledtext.webp){ loading=lazy }
<figcaption>LED ticker</figcaption>
</figure>
<figure markdown="span">
![The time in words](../assets/screens/widget-wordclock.webp){ loading=lazy }
<figcaption>Word clock</figcaption>
</figure>
<figure markdown="span">
![Soft amber blobs](../assets/screens/widget-lava.webp){ loading=lazy }
<figcaption>Lava lamp</figcaption>
</figure>
<figure markdown="span">
![Drops in front of the word clock](../assets/screens/widget-rain.webp){ loading=lazy }
<figcaption>Raindrops over the word clock</figcaption>
</figure>
<figure markdown="span">
![A clock with snow and coloured lamps](../assets/screens/widget-snow.webp){ loading=lazy }
<figcaption>Clock with snowfall and fairy lights</figcaption>
</figure>
<figure markdown="span">
![Snowy village at night, Father Christmas crosses the sky with his sleigh](../assets/screens/widget-xmas.webp){ loading=lazy }
<figcaption>Christmas village</figcaption>
</figure>
<figure markdown="span">
![Flames below a string of warm lamps](../assets/screens/widget-fire.webp){ loading=lazy }
<figcaption>Fireplace with fairy lights</figcaption>
</figure>
</div>

!!! tip "Templates for calm moments"
    Under **+ Add view** you find templates such as "Calm clock", "Flip clock", "Word clock", "LED ticker",
    "Rain on the window", "Lava lamp", "Listening stats", "Record shelf", and for the winter "Winter evening",
    "Christmas village", "Fireplace" and "Snow globe".
