# Lights that move to the music

plinth can send the music to lights with [WLED](https://kno.wled.ge), a free and very popular software for LED
strips and LED panels. The lights then dance to your record while the stand shows its own picture.

## What you need

- A light with **WLED 0.15 or newer**, in the same network as the stand. Its sound effects ("AudioReactive") are
  included since that version. An ESP32 is the better choice, an ESP8266 can receive, too.

The light does not need a microphone of its own.

## Switch it on

1. **In plinth:** open **Devices** and switch on **Send to WLED lights** at the bottom.
2. **In WLED:** open **Config → Usermods**. Under **AudioReactive**, tick **enabled** and set **Sync → Mode** to
   **Receive**. Save, then restart the light once.
3. **In WLED:** choose an effect that reacts to sound. They are marked with a ♪ or ♫ in the list. Good ones to start
   with are *Gravimeter*, *Freqwave* and *Ripple Peak*, and on panels *GEQ*, *Swirl* and *Waverly*.

You can use as many lights as you like. Each one can show a different effect.

## Control your lights from plinth

![The Devices area: two lights with effect and brightness, below them the switch that sends the music](../assets/screens/web-devices-light.webp#only-light){ .screen }
![The Devices area: two lights with effect and brightness, below them the switch that sends the music](../assets/screens/web-devices-dark.webp#only-dark){ .screen }

Under **Devices**, plinth lists all lights with WLED in your network. They appear by themselves, you don't have to
enter an address. For each light you can

- switch it on and off,
- choose the **effect** – effects marked with ♪ react to music – and
- set the **brightness**.

The [light cube](../cubes/index.md), our own small lamp to build yourself, can also take its **colors** from the stand:

- **Its own** – the colors of the effect.
- **View** – the colors you chose for the view on the display. Switch to another view and the cube follows. If
  the view takes its colors from the cover, so does the cube. Views without a color choice, such as the fireplace,
  leave the cube its own colors.
- **Cover** – up to three colors of the cover, new with every song, whatever the display shows. A black and
  white cover becomes warm white light.

The cube fades over within two seconds. When no song is known for a while, it returns to its own colors.

For every light you see how good its Wi-Fi is, roughly how much current it draws and which version it runs. **Open** takes you to
the light's own page with all its other settings.

A light without power stays in the list as *Not reachable*. **Remove** takes it off the list; it comes back as soon as
plinth finds it again. Is a light missing? Check that it is in the same network and choose **Search again**.

## Good to know

- When the microphone of the stand is off, or while it is quiet, the sound effects go dark.
- Only a few numbers are sent: how loud 16 parts of the spectrum are, the volume and the beat. Nobody can turn that
  back into sound, and it stays in your home network.
- The effects follow the setting **Silence threshold**. The settings for bass and contrast only change the display.

## If the light does not react

- In WLED under **Info**, the line **UDP Sound Sync** should say *v2* and **Audio Source** should say *receiving*.
- Says *idle*? Check that both are in the same network. Guest networks and some routers with "client isolation" keep
  devices apart.
- The light reacts, but jerkily: look for "IGMP snooping" or "multicast" in the settings of your router and switch it on.

## Example: Waveshare ESP32-S3-Matrix

A small board with 8 × 8 LEDs, the one inside our [light cube](../cubes/index.md). These are the settings if you want to use it
with the original WLED. Tested with WLED 16.1.0, file `ESP32-S3_4M_qspi`.

| Where in WLED | Setting |
|---|---|
| Config → Usermods → AudioReactive | Type **None - network receive only**, all pins **-1**. Do this first: one of the preset microphone pins is the pin of the LEDs. |
| Config → LED Preferences | WS281x, **64** LEDs, GPIO **14**, color order **RGB** |
| Config → LED Preferences | Maximum current **400 mA**. The maker warns that the board gets too hot at full brightness. |
| Config → 2D Configuration | One panel, 8 × 8, not serpentine |
