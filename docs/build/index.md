# Build your own

plinth is built from a 3D-printed enclosure and ready-made parts. **No soldering** – everything is plugged
together. (Only the small INMP441 microphone, an alternative to the sound card, usually needs six soldered pins.)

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
| 2 × Mini-HDMI adapter, horizontal | One plugs into the Pi, one into the driver board. Both boards have a socket, so **both adapters need a plug** (male). Tested: [Waveshare 15027](https://www.waveshare.com/hdmi-adapter-vertical.htm?sku=15027). |
| Ribbon cable for the two adapters, 20 cm | 20 pins, 0.5 mm pitch. Tested: [Waveshare 14721](https://www.waveshare.com/ffc-20pin-0.5pitch-0.2m-opposite-side-contact.htm). |
| **Microphone, one of these two:** | |
| – USB sound card with two microphones | No soldering. Tested: [Waveshare "USB TO AUDIO"](https://www.waveshare.com/usb-to-audio.htm) (18833). Its case and the audio output socket are removed during assembly (step 4). Also needs a **USB OTG cable, about 30 cm long**: micro-USB plug to USB-A socket, straight plugs. The common ones of 10–15 cm are too short, because the sound card and the Pi sit at opposite ends. One of 50 cm should fit too, coiled up (e.g. [Delock 83183](https://www.delock.com/produkt/83183/merkmale.html), not tested). |
| – INMP441 I2S microphone | Smaller and cheaper, but the pins usually have to be soldered on. For the common round board, about 14 mm. See [Use an I2S microphone](i2s-microphone.md). |
| 2 × KY-004 button module | The two buttons on the sides. The common version with 3 pins, board about 18.5 × 15 mm. |
| Jumper wires (female–female) | 4 from the buttons to the Pi's pin header, 6 more for an INMP441. About 30 cm long: the microphone and the Pi sit at opposite ends. |
| USB-C extension cable with a panel-mount socket | The power socket at the back. Shops sell it as a short **extension cable**: at one end a socket in an **oval flange with two screw holes**, at the other end a normal USB-C plug. The pocket fits a flange of about 25.4 × 10.5 mm, round sockets do not fit. Tested: [HuaLiSiJi, 0.3 m, 90° plug](https://www.amazon.de/dp/B0FSQ8WNML), screws included. |
| Y power cable | Powers the Pi and the display driver board from the one socket: **USB-C socket** to **USB-C plug** (driver board) and **micro-USB plug** (Pi). Tested: [CY, 30 cm](https://www.amazon.de/dp/B0DWKGBGYF). With two micro-USB plugs you also need a micro-USB to USB-C adapter for the driver board. |
| USB-C power supply, 5 V / 3 A | Tested: the official Raspberry Pi supply (5.1 V / 3 A). A weaker supply makes the stand flicker or crash, and some USB-C supplies do not switch on at all with a simple Y cable. |

### Enclosure

| Part | Notes |
|---|---|
| Printed parts | Base, bottom plate, carrier for the boards, microphone holder, edge cap, cover ledge with pins, two button dots, four feet. [Print files](https://github.com/plinth-audio/plinth-hardware/releases/latest). |
| Clear acrylic panel, 5 mm | About 250 mm wide; 190–240 mm high depending on what you want to lean against it. Many DIY stores cut acrylic to size. |
| Screws, self-tapping | 12 × M2.5 × 8 mm (carrier and boards), 4 × M3 × 12 mm (bottom plate). For an INMP441 also 2 × M2.5 × 6 mm – longer ones would poke through the holder. |

### Printing

The enclosure was developed on a Bambu Lab X1C with PLA. The base is printed upside down on its top surface and
needs no supports from the slicer: ribs that are part of the model hold the front up and are broken out later. The print
files contain all settings. Everything together takes about 16 hours and just under 500 g of filament.

From the [newest release](https://github.com/plinth-audio/plinth-hardware/releases/latest) you need:

| File | Contents | Time |
|---|---|---|
| `print_base_and_plate.3mf` | Base and bottom plate | about 13.5 hours, 420 g |
| `print_installation_parts.3mf` | Carrier, both microphone holders, cover ledge, pins and button dots | about 1 h 45 min, 57 g |
| `print_edge_cap.3mf` | Cap for the top edge of the acrylic panel | about 15 min, 11 g |
| `print_feet.3mf` | Four feet – TPU grips best, PLA works too | about 10 min, 4 g |

Open them in Bambu Studio with **Open as project**, so the print settings are kept. `print_all_parts.3mf` has
everything except the base and the microphone holders (`print_mic_holders.3mf`) on one plate. The release also has every part
as STL and the whole stand as STEP for other slicers and CAD programs.

### For tinkerers

The enclosure is prepared for two things that we have **not** built ourselves yet:

- **A full-size Raspberry Pi.** The higher posts on the carrier fit the holes of the Pi 3, 4 and 5; a Pi 3 has been test
  fitted. There are only about 17 mm below its sockets, so all plugs have to be angled. The software is
  [not tested](software.md) on these models.
- **A 60 mm fan.** A Noctua NF-A6x25 can hang from the two bosses at the back wall (2 screws M3 × 30), above the round
  field of slots in the bottom plate. A Zero 2 W does not need one, and plinth has no fan control.

## Then

[Assemble the stand](assembly.md) step by step, then [install the software](software.md).
