# Set up a light cube

The software of the cube is [WLED](https://kno.wled.ge), a popular software for LED lights, with looks made for this lamp.
All settings for the board are already in it.

## 1. Install the software

A new board stays dark. That is normal, it has no software for its LEDs yet.

1. Open the **[install page](https://plinth-audio.github.io/plinth-cubes/)** on a computer, in Chrome, Edge or Firefox.
2. Hold the button marked **BOOT** on the back of the board, plug the board into the computer, then let go.
3. Press **Install**, pick the entry with *USB JTAG* in its name and confirm. It takes about a minute.
4. When it says *Installation complete*, close the window. Unplug the board and plug it in again, this time without the
   button. The LEDs light up.

??? note "The cube is already assembled?"
    You reach the button from below with a paper clip:

    ![The base from below: BOOT is the left hole when the opening for the cable points towards you](assembly/boot.png){ width="520" }

## 2. Connect it to your Wi-Fi

With a phone:

1. Join the Wi-Fi **plinth-cube-…** with the password `wled1234`. The four characters at the end are different for every cube.
2. A page opens by itself. If it does not, open `http://4.3.2.1` in the browser.
3. Choose **WiFi settings**, press **Scan**, pick your home Wi-Fi and enter its password. Then **Save & Connect**.

??? note "No phone at hand?"
    It also works on the computer, through the cable. On the install page, press **Install** once more and pick the same entry.
    Nothing is installed again: choose **Connect to Wi-Fi** in the window that opens.

The cube only knows Wi-Fi with **2.4 GHz**. Most routers have it switched on next to 5 GHz, under the same name.

## 3. Connect it to the stand

In plinth, open **Devices** and switch on **Send to WLED lights**. The cube appears in the list by itself. Play a record, and it
moves with the music.

## Looks and colors

| Look | What it does |
|---|---|
| **Pulse** | Jumps with the bass. A new cube starts with this one. |
| **Glow** | Swells calmly with the loudness of the music. |
| **Tone** | Changes its color with the pitch: warm for low, cool for high notes. |

- **Next look:** tilt the cube on its side and put it back.
- **Off and on:** turn it upside down, and upright again.
- Or do both in plinth under **Devices**, where you also set the brightness and the
  [colors](../use/lights.md#control-your-lights-from-plinth): its own, those of the view, or those of the cover.

**Open** takes you to the cube's own page. There you can change how fast the colors wander, how strongly the cube reacts and how
bright it is without music.

## Good to know

- **Its name:** give it one in its own page under **Config → User Interface → Device Name**.
- **Everyone in your home network can control the cube**, as with any WLED light. When it cannot find your Wi-Fi, it opens its own
  network again. Set a password of your own for it under **Config → WiFi & Network → Configure Access Point**.
- **Keep it out of direct sun and away from heat.** The light is limited to about a quarter of what the LEDs could do, because the
  maker warns that the board gets too hot at full brightness.

## Updates

1. Download `plinth-cube.bin` from the [newest release](https://github.com/plinth-audio/plinth-cubes/releases/latest).
2. Open the cube's own page, then **Config → Security & Updates → Update WLED**.
3. Choose the file under **Manual upload** and press **Upload**. Your settings stay.

The button *Auto update* on that page does not work for cubes. They also refuse files of the original WLED, because those do not
contain the looks.

## If something does not work

- **The install page finds no device:** use a cable that can carry data, not only power, and hold **BOOT** while you plug it in.
- **The cube glows but ignores the music:** is **Send to WLED lights** switched on, and is the microphone of the stand on? More help
  is under [If the light does not react](../use/lights.md#if-the-light-does-not-react).
- **Tilting does nothing:** right after switching on, the cube has to stand still for a second. The switch for it is under
  **Config → Usermods → plinth cube**.
- **It does not find your Wi-Fi:** check that 2.4 GHz is switched on in your router.
- **Start over:** just install the software again. This erases everything, including the Wi-Fi.
