# Assemble the stand

These drawings come straight from the 3D model of the enclosure (version 3).

**You need:** a small Phillips screwdriver, small pliers or a side cutter, and about an hour.

??? note "Did you print version 2, with the two display clamps?"
    Then follow the [guide for version 2](https://github.com/plinth-audio/plinth/blob/v0.1.8/docs/build/assembly.md).
    Its print files stay available as
    [release v2.0.0](https://github.com/plinth-audio/plinth-hardware/releases/tag/v2.0.0).

!!! danger "Power off"
    Only plug cables in or out while the stand is **unplugged**.

## The parts

![All parts: printed parts and parts to buy](assembly/parts.png)

All screws are self-tapping: they cut their own thread into the plastic. Turn them in slowly and stop as soon as
they are snug – too much force strips the thread.

You need **one** microphone: either the USB sound card or the small INMP441 board. Each has its own printed holder.

## 1 · Remove the break-off ribs

![Step 1](assembly/ribs.png)

Turn the base upside down. The ribs behind the window held the front up during printing. Break them out with the
pliers, working from inside the chamber, together with the thin rail along the edge of the window. Check that nothing
is left in the pocket of the display.

## 2 · Buttons

![Step 2](assembly/buttons.png)

Push a button dot into each side wall **from inside**, so that its collar rests against the wall. Then slide a
KY-004 button module into the rails behind each dot, from the open bottom, with the button facing the dot.

## 3 · USB-C socket

![Step 3](assembly/usb.png)

Push the socket of the USB-C extension cable into its pocket in the back wall from inside and fasten it with the two
screws that come with it.

!!! note "Before the display"
    Fit the socket now: once the display is in, you can no longer reach its screws with the screwdriver.

## 4 · Microphone

The microphone sits at the back wall, behind the small holes on the left (seen from the front). Its holder slides
into two rails.

### With the USB sound card

![Step 4 with the USB sound card](assembly/microphone.png)

!!! warning "Prepare the sound card first"
    The sound card only fits as a bare board:

    1. **Remove the case.** Open the plastic case and take the board out. The case is not used again.
    2. **Remove the audio output socket.** Cut off the 3.5 mm socket for the audio output at the front of the board
       with the side cutter, close to the board. The stand only listens, so the output is not needed, and the holder
       is made for the board without it.

    Do not touch the two microphones on the board.

Plug the OTG cable into the sound card. Slide the board into the holder until it stops, with the components
facing the plate with the two holes. Then push the holder into the rails, as far as it goes.

### With an INMP441

![Step 4 with an INMP441](assembly/microphone_i2s.png)

The pins have to be soldered on first, see [Use an I2S microphone](i2s-microphone.md). Put the board into the
round rest of the holder, with the small sound hole facing the plate and the pins facing you. Two screws M2.5 × 6 hold
it at the edge with their heads. Plug on the six jumper wires, then push the holder into the rails, as far as it goes.

## 5 · Display

![Step 5](assembly/display.png)

Turn the base around, so that you look at the window from behind. Slide the display in flat along the front wall, with
the screen facing the window and the ribbon connector on the **left**. Keep it a little to the right until it drops
into its pocket.

It is still loose now: the carrier holds it in step 7.

## 6 · Boards

![Step 6](assembly/boards.png)

Lay the carrier on the table with its posts up and the narrow end on the left.

- **Raspberry Pi**, on the right: onto the four **inner, lower** posts, with the pin header towards you and the SD
  card on the right. The sockets point away from you.
- **Display driver board**, on the left: with the **components facing up**, the ribbon cable socket on the left and
  the Mini-HDMI and USB-C sockets on the right.

Fasten each board with 4 screws M2.5 × 8.

Connect the two boards now, while everything is easy to reach: one Mini-HDMI adapter into each board, with the short
ribbon cable between them.

## 7 · Carrier

![Step 7](assembly/carrier.png)

Let the free end of the display's ribbon cable hang out of the base on the left, so that it does not get trapped.
Slide the carrier in along the front wall, behind the display, with the boards facing you, until it sits under the
three hooks at the far end. The ribbon cable comes out through the notch on the left of the carrier. Fasten the
carrier with 4 screws M2.5 × 8.

Look at the front: the display should sit straight in the window and no longer move.

Now plug the display's ribbon cable into the driver board: open the black latch of the socket, push the cable in
straight with its **blue strip facing you**, and close the latch.

## 8 · Cables

![Step 8: wiring](assembly/wiring.png)

- **Display** (done in step 7): the ribbon cable from the display to the FFC socket of the driver board (blue strip
  facing you, latch closed).
- **Picture** (done in step 6): Mini-HDMI on the Pi to Mini-HDMI on the driver board.
- **Sound card:** the OTG cable to the **middle** micro-USB socket of the Pi (marked "USB"), not the one at the end
  ("PWR").
- **Power:** the plug of the extension cable (from the socket at the back) into the Y cable. Then the micro-USB plug of
  the Y cable into "PWR" on the Pi and its USB-C plug into the driver board.
- **Buttons:** two jumper wires per button. Right button: S to pin 5, – to pin 6. Left button: S to pin 11,
  – to pin 9. The middle pin of the modules stays free.

With an INMP441 there is no OTG cable. Its six wires go to the pin header, next to those of the buttons:

![Step 8: pins with an INMP441](assembly/wiring_i2s.png){ width="640" }

!!! danger "Pin 1, not pin 2"
    VDD belongs on pin 1 (3.3 V), in the corner next to the SD card. Pin 2 right beside it carries 5 V. Look twice
    before you switch on.

## 9 · Close the base

![Step 9](assembly/close.png)

Put the bottom plate onto the open base – carefully, so that no cable gets caught – and fasten it with 4 screws
M3 × 12. The plate also keeps the microphone holder in place.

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
