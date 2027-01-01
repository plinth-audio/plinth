# Use an I2S microphone

The stand is built around a USB sound card with two microphones. A small I2S microphone such as the **INMP441**,
wired straight to the Pi's pin header, is a cheap alternative without a sound card and OTG cable.

The enclosure (version 3) has a holder for it: `print_installation_parts.3mf` contains one for the sound card and one for
the common **round** INMP441 board, about 14 mm across. If yours looks different, compare it with the holder first.

## 1. Solder the pins

Most of these boards come with two loose rows of pins. They fit from both sides, but only one way works with the
holder:

![Both sides of the board, and the pins soldered on the right and the wrong way round](assembly/solder_i2s.png)

- Put the pins in from the side with the **metal microphone**, with their long ends pointing away from the board.
- Turn the board over and solder them on the side with the **small hole**. The sound gets in through this hole, so keep
  solder, flux and cleaner away from it.
- Cut the solder joints short, to less than 2 mm: the holder has only shallow pits for them.

Then screw the board into its holder, see [step 4 of the assembly](assembly.md#4-microphone).

## 2. Connect it

**Switch the Pi off and unplug it first.** Pins as in
[Adafruit's wiring guide](https://learn.adafruit.com/adafruit-i2s-mems-microphone-breakout/raspberry-pi-wiring-test),
with the names printed on most INMP441 boards:

| INMP441 | Raspberry Pi |
|---|---|
| VDD | 3.3 V (pin 1) – **not** 5 V |
| GND | GND (for example pin 14) |
| L/R | GND (for example pin 20) |
| SCK | GPIO 18 (pin 12) |
| WS | GPIO 19 (pin 35) |
| SD | GPIO 20 (pin 38) |

![Pin header with the wires of the microphone and the buttons](assembly/wiring_i2s.png){ width="640" }

Next to pin 1 is pin 2 with 5 V, so look twice before you switch on. The two buttons of the stand use other pins, so
nothing gets in the way.

## 3. Switch on

That is all. This needs plinth **0.1.7 or newer**: if the stand finds no USB sound card, it checks the pin header for
a microphone, sets it up and amplifies it. The first time this takes about 15 seconds.

If the music shows too weakly or too strongly, change **System → Sound → Microphone gain** in the web interface.

## Good to know

- If a USB sound card is plugged in when plinth is set up, it is used instead. To switch over, switch the stand
  off, unplug the sound card and connect the I2S microphone.
- Pins 12, 35, 38 and 40 must be free. If another board uses them (a DAC, for example), plinth does not touch them.
- Did you set up your microphone by hand with an earlier version of this guide? Then your settings stay as they are.
- One microphone is enough: its sound goes to both channels. With two (the second one with L/R on 3.3 V) you have to
  write `/etc/asound.conf` yourself, `slave.pcm "hw:sndrpigooglevoi"` without the `ttable` lines.
- The driver is `googlevoicehat-soundcard`. For a test without the app:
  `sudo systemctl stop plinth-display`, then `arecord -c 2 -r 48000 -f S16_LE -d 5 test.wav`. The recording is very
  quiet, the gain is only added in the app.

Did you build it? [Tell us how it went](https://github.com/plinth-audio/plinth/issues), especially how well the
visualizations react.
