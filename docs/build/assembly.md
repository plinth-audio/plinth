# Assemble the stand

These drawings come straight from the 3D model of the enclosure.

**You need:** a small Phillips screwdriver, small pliers or a side cutter, and about an hour.

!!! danger "Power off"
    Only plug cables in or out while the stand is **unplugged**.

## The parts

![All parts: printed parts and parts to buy](assembly/parts.png)

The screws for the display clamps, the driver board and the bottom plate are self-tapping: they cut their own
thread into the plastic. Turn them in slowly and stop as soon as they are snug – too much force strips the
thread.

## 1 · Remove the break-off ribs

![Step 1](assembly/ribs.png)

Turn the base upside down. Thin ribs inside the display pocket held the front up during printing. Break them out
with the pliers, working from inside the chamber. Small leftovers do not matter: they end up behind the display.

## 2 · Buttons

![Step 2](assembly/buttons.png)

Push a button dot into each side wall **from inside**, so that its collar rests against the wall. Then slide a
KY-004 button module into the rails behind each dot, from the open bottom, with the button facing the dot.

## 3 · USB-C socket

![Step 3](assembly/usb.png)

Push the USB-C socket into its pocket in the back wall from inside and fasten it with the two screws that come
with it.

!!! note "Before the display"
    Fit the socket now: once the display is in, you can no longer reach its screws with the screwdriver.

## 4 · Display

![Step 4](assembly/display.png)

Lay the display into its pocket from behind, with the screen facing the window. The ribbon connector goes to the
**left** (seen from the front).

## 5 · Display clamps

![Step 5](assembly/clamps.png)

Put one clamp on the lower and one on the upper edge of the display, with the lip over the edge of the display.
Fasten each clamp with 3 screws M2.5.

## 6 · Sound card

![Step 6](assembly/soundcard.png)

!!! warning "Prepare the sound card first"
    The sound card only fits as a bare board:

    1. **Remove the case.** Open the plastic case and take the board out. The case is not used again.
    2. **Remove the audio output socket.** Cut off the 3.5 mm socket for the audio output at the front of the board
       with the side cutter, close to the board. The stand only listens, so the output is not needed – but with
       the socket in place, the board does not fit into the grooves.

    Do not touch the two microphones on the board.

Plug the angled OTG cable into the sound card. Slide the sound card into the two grooves under the ceiling of the
chamber, microphones facing the ceiling, until the microphones sit under the two small holes in the top.

## 7 · Pi and driver board

![Step 7](assembly/boards.png)

Screw the Raspberry Pi onto the four low posts on the right of the bottom plate (4 × M2), with the SD card on the
right and the sockets facing the back. Screw the display driver board onto the posts on the left (4 × M2.5), with
its Mini-HDMI and USB-C sockets facing the Pi.

## 8 · Cables

![Step 8: wiring](assembly/wiring.png)

- **Display:** the ribbon cable from the display to the FFC socket of the driver board (contacts facing the right
  way, latch closed).
- **Picture:** Mini-HDMI on the Pi to Mini-HDMI on the driver board, with the two Mini-HDMI adapters and the short
  ribbon cable.
- **Sound:** the OTG cable from the sound card to the **middle** micro-USB socket of the Pi (marked "USB"), not
  the one at the end ("PWR").
- **Power:** the Y cable from the USB-C socket to "PWR" on the Pi and to the USB-C socket of the driver board.
- **Buttons:** two jumper wires per button. Right button: S to pin 5, – to pin 6. Left button: S to pin 11,
  – to pin 9. The middle pin of the modules stays free.

## 9 · Close the base

![Step 9](assembly/close.png)

Put the bottom plate onto the open base – carefully, so that no cable gets caught – and fasten it with 4 screws
M3.

## 10 · Feet

![Step 10](assembly/feet.png)

With the base still upside down, push the four feet into their holes in the bottom plate. They partly cover the
screws of the bottom plate, so they go on last.

## 11 · Ledge

![Step 11](assembly/ledge.png)

Turn the stand upright. Push the three pins into the holes at the front of the top, then press the ledge onto
them.

## 12 · Acrylic panel

![Step 12](assembly/acrylic.png)

Push the edge cap onto the upper edge of the acrylic panel. Then slide the panel into the slot in the top, all the
way down.

## 13 · Done

![Step 13](assembly/done.png)

Lean a record against the panel, plug in the power supply at the back – and
[install the software](software.md) if you have not done so yet.
