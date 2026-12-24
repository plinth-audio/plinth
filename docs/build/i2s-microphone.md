# Use an I2S microphone

The stand is built around a USB sound card with two microphones. A small I2S microphone such as the **INMP441**,
wired straight to the Pi's pin header, is a cheap alternative without a sound card and OTG cable.

!!! warning "For tinkerers"
    A user runs plinth with an INMP441 and the driver settings below, including song recognition. We have not
    tested it ourselves, and the enclosure has no holder for it: the slot and the two holes in the top are made
    for the USB sound card.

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

The two buttons of the stand use GPIO 3 and GPIO 17, so nothing gets in the way.

## 2. Switch on the driver

Open `/boot/firmware/config.txt` on the Pi (`sudo nano /boot/firmware/config.txt`) and add these lines at the
very end, below `[all]`:

```ini
dtparam=i2s=on
dtoverlay=googlevoicehat-soundcard
```

Restart the Pi (`sudo reboot`). `arecord -l` now lists the microphone. The short name after `card 0:` (the number
can differ) is the one you need in the next step.

## 3. Make it the default input

Create `/etc/asound.conf` with the following content and replace `CARD` with that short name:

```text
pcm.!default {
  type plug
  slave.pcm "hw:CARD"
  slave.channels 2
  ttable.0.0 1
  ttable.1.0 1
}
ctl.!default {
  type hw
  card "CARD"
}
```

The two `ttable` lines copy the left channel to both sides. The driver always delivers two channels, and with a
single microphone the right one would stay silent. With two microphones (the second one with L/R on 3.3 V), leave
both lines out.

Record five seconds as a test:

```bash
arecord -c 2 -r 48000 -f S16_LE -d 5 test.wav
```

If the recording sounds right, restart the display with `sudo systemctl restart plinth-display`.

## Good to know

- `setup.sh` warns that it cannot find the USB sound card. That is fine, your settings stay as they are. Only if
  the USB sound card is plugged in as well does `setup.sh` make it the default input again.
- This driver has no volume control. If recordings are very quiet, Adafruit's guide shows how to add one in
  software.

Did you build it? [Tell us how it went](https://github.com/plinth-audio/plinth/issues), especially how well the
visualizations react.
