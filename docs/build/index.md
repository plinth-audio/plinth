# Build your own

Plinth is built from a 3D-printed enclosure and ready-made parts. **No soldering** – everything is plugged
together.

!!! info "Print files and drawings"
    The enclosure and its print files live in the
    [plinth-hardware](https://github.com/plinth-audio/plinth-hardware) repository; the [dimensions](dimensions.md)
    page has drawings of the stand and the acrylic panel.

## What you need

### Electronics

| Part | Notes |
|---|---|
| Raspberry Pi Zero 2 W (or WH) | The WH version has the pin header already soldered on. Without it, use a solder-free press-fit header. |
| microSD card, 16 GB or more | A fast card (A1/A2) makes starting quicker. |
| 8.8″ bar display 1920 × 480 with HDMI driver board | Tested: Elecrow DIS88240P (HannStar HSD088IPW1 panel, driver board HDMI-HSD088-V12, USB-C power). |
| Mini-HDMI adapter and short ribbon cable | From the Pi to the driver board (e.g. Waveshare Mini-HDMI adapter with 20 cm FFC). |
| USB sound card with two microphones | Tested: Waveshare "USB TO AUDIO". Its case and the audio output socket are removed during assembly (step 5). |
| USB OTG cable (micro-USB to USB-A, angled) | Connects the sound card to the Pi. |
| 2 × KY-004 button module | The two buttons on the sides. |
| Jumper wires (female–female) | From the buttons to the Pi's pin header. |
| USB-C panel-mount socket | The only cable at the back. |
| Y power cable | Powers the Pi and the display driver board from the one socket (plus a micro-USB to USB-C adapter if needed). |
| USB-C power supply, 5 V / 3 A | A weaker supply makes the stand flicker or crash. |

### Enclosure

| Part | Notes |
|---|---|
| Printed parts | Base, bottom plate, edge cap, two display clamps, cover ledge with pins, two button dots, four feet. Print files: [plinth-hardware](https://github.com/plinth-audio/plinth-hardware). |
| Clear acrylic panel, 5 mm | About 250 mm wide; 190–240 mm high depending on what you want to lean against it. Many DIY stores cut acrylic to size. |
| Screws | M3 for the bottom plate, M2.5 self-tapping for the display clamps and the driver board, M2 for the Pi. |

### Printing

The enclosure was developed on a Bambu Lab X1C with PLA. The base is printed upside down on its top surface and
needs no supports; the print files contain all settings. Base and bottom plate together take about 12 hours,
all small parts about 3 hours.

## Then

[Assemble the stand](assembly.md) step by step, then [install the software](software.md).
