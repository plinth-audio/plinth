# Build your own

plinth is built from a 3D-printed enclosure and ready-made parts. **No soldering** – everything is plugged
together.

!!! info "Print files and drawings"
    **[Download the print files](https://github.com/plinth-audio/plinth-hardware/releases/latest)** – the newest release of
    [plinth-hardware](https://github.com/plinth-audio/plinth-hardware). The [dimensions](dimensions.md) page has
    drawings of the stand and the acrylic panel.

## What you need

### Electronics

| Part | Notes |
|---|---|
| Raspberry Pi Zero 2 W (or WH) | The "2" matters: the first Zero is not supported, see [Which Raspberry Pi?](software.md). The WH version has the pin header already soldered on. Without it, use a solder-free press-fit header. |
| microSD card, 16 GB or more | A fast card (A1/A2) makes starting quicker. |
| 8.8″ bar display 1920 × 480 with HDMI driver board | Tested: Elecrow DIS88240P (HannStar HSD088IPW1 panel, driver board HDMI-HSD088-V12 with a Mini-HDMI socket, USB-C power). |
| 2 × Mini-HDMI adapter and short ribbon cable | From the Pi to the driver board – **both have a Mini-HDMI socket** (e.g. Waveshare Mini-HDMI adapters with 20 cm FFC). |
| USB sound card with two microphones | Tested: Waveshare "USB TO AUDIO". Its case and the audio output socket are removed during assembly (step 6). For tinkerers: [an I2S microphone](i2s-microphone.md) instead. |
| USB OTG cable (micro-USB to USB-A, angled) | Connects the sound card to the Pi. |
| 2 × KY-004 button module | The two buttons on the sides. |
| Jumper wires (female–female) | From the buttons to the Pi's pin header. |
| USB-C panel-mount socket | The only cable at the back. |
| Y power cable | Powers the Pi and the display driver board from the one socket (plus a micro-USB to USB-C adapter if needed). |
| USB-C power supply, 5 V / 3 A | A weaker supply makes the stand flicker or crash. |

### Enclosure

| Part | Notes |
|---|---|
| Printed parts | Base, bottom plate, edge cap, two display clamps, cover ledge with pins, two button dots, four feet. [Print files](https://github.com/plinth-audio/plinth-hardware/releases/latest). |
| Clear acrylic panel, 5 mm | About 250 mm wide; 190–240 mm high depending on what you want to lean against it. Many DIY stores cut acrylic to size. |
| Screws | M3 for the bottom plate, M2.5 self-tapping for the display clamps and the driver board, M2 for the Pi. |

### Printing

The enclosure was developed on a Bambu Lab X1C with PLA. The base is printed upside down on its top surface and
needs no supports; the print files contain all settings. Base and bottom plate together take about 12 hours,
all small parts about 3 hours.

From the [newest release](https://github.com/plinth-audio/plinth-hardware/releases/latest) you need:

| File | Contents |
|---|---|
| `print_base_and_plate.3mf` | Base and bottom plate (about 12 hours) |
| `print_installation_parts.3mf` | Display clamps, cover ledge, pins and button dots |
| `print_edge_cap.3mf` | Cap for the top edge of the acrylic panel |
| `print_feet.3mf` | Four feet – TPU grips best, PLA works too |

Open them in Bambu Studio with **Open as project**, so the print settings are kept. `print_all_parts.3mf` has
everything except the base on one plate, if you print the bottom plate separately. The release also has every part
as STL and the whole stand as STEP for other slicers and CAD programs.

## Then

[Assemble the stand](assembly.md) step by step, then [install the software](software.md).
