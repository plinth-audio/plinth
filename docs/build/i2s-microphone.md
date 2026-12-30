# Use an I2S microphone

The stand is built around a USB sound card with two microphones. A small I2S microphone such as the **INMP441**,
wired straight to the Pi's pin header, is a cheap alternative without a sound card and OTG cable.

!!! warning "For tinkerers"
    The published enclosure has no holder for it yet: the slot and the two holes in the top are made for the USB
    sound card. Most of these boards also come with loose pins that you have to solder on.

## 1. Connect it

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

Next to pin 1 is pin 2 with 5 V, so look twice before you switch on. The two buttons of the stand use GPIO 3 and
GPIO 17, so nothing gets in the way.

Solder the pins to the side with the metal microphone. The small hole on the other side is where the sound gets in:
keep solder, flux and cleaner away from it, and let it face the outside of the enclosure.

## 2. Switch on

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
