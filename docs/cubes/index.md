# Light cubes

![Three small cubes with black bases, glowing in orange, violet and blue (rendered)](../assets/cubes.webp)

A light cube is a small lamp, 5.5 cm wide, that glows with the music the stand is hearing. Put it on a shelf or next to the
sofa: it gets the sound from the stand over Wi-Fi and needs no microphone of its own. If you like, it takes its colors
from the cover of the record.

- **Tilt it** and it changes its look, **turn it upside down** and it is off.
- Use as many cubes as you like. Each one can have its own look.
- It stands alone, too: without music it glows softly.

You print two small parts, click in a ready-made board, and install the software from your browser. **No soldering, no
screws, no glue.**

!!! info "Runs on a cable for now"
    The cube needs a USB-C cable to a power supply. A version with a battery is planned. The board and the software stay the
    same, the base will be a new part.

## What you need

| Part | Notes |
|---|---|
| Waveshare **ESP32-S3-Matrix** | Board with 8 × 8 LEDs, Wi-Fi and a motion sensor, 25 × 25 mm. Take the one **without** soldered pins, the pins do not fit into the base. |
| USB-C cable | It must be able to carry data, for installing the software. The plug may be up to 13 × 7.5 mm thick. |
| USB power supply, 5 V / 1 A or more | One for each cube. An old phone charger is enough. |
| Two printed parts | Base and hood, see below |

You also need a [plinth stand](../build/index.md) with version **0.1.8 or newer**, and once, for the installation, a computer
with Chrome, Edge or Firefox.

## Print the housing

From the [newest release](https://github.com/plinth-audio/plinth-hardware/releases/latest) you need:

| File | Color | Time and filament |
|---|---|---|
| `print_cube_light_base.3mf` | dark, for example black | about 25 minutes, 14 g |
| `print_cube_light_hood.3mf` | **white** | about 35 minutes, 12 g |

Both print in PLA without supports. In Bambu Studio choose **Open as project**, so the print settings are kept, then pick your
filament. The release also has both parts as STL.

!!! tip "The hood makes the light"
    Its walls are only 0.84 mm thick, two lines of a 0.4 mm nozzle. We tried four thicknesses, and the thinnest glows best.
    White filaments differ: if you can see the single LEDs, try another one.

## Then

1. [Install the software](setup.md#1-install-the-software) while the board still lies open in front of you.
2. [Assemble the cube](assembly.md), which takes a minute.
3. [Connect it](setup.md#2-connect-it-to-your-wi-fi) to your Wi-Fi and to the stand.
