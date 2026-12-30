# Getting started

## The two buttons

The stand has a small round button on each side.

| Button | What it does |
|---|---|
| **Right** | Stand off: press to switch it on. Stand on: **press briefly** to show the next view, **hold it** to switch it off: after 2 seconds the display asks "Shut down?", keep holding for 2 more seconds. Let go before that and nothing happens. |
| **Left** | Microphone on or off. Each press switches. The stand remembers the setting, also after a restart. |
| **Both** | **Hold both** to set up the Wi-Fi again. After 3 seconds the display asks you to keep holding; 3 seconds later the stand opens its setup Wi-Fi. Let go in between to cancel. See [Wi-Fi](wifi.md). |

When the microphone is off, the stand hears nothing and shows a calm view, usually a clock.

!!! tip "Switching off"
    Hold the right button for about 4 seconds and wait until the display is dark before you pull the plug.

## Open the settings

All settings are in your browser – on your phone, tablet or computer. No app, no cables.

1. Make sure your device is on the same Wi-Fi as the stand.
2. Open **<http://plinth.local>** in the browser.
3. The very first time, you choose a **password**. Only people who know it can change the settings.
   Your browser or password manager can remember it.

!!! note "Several stands?"
    Each stand has a network name. If you have more than one, give each its own name under
    **System → Network name**, for example `livingroom`. Its address is then `http://livingroom.local`.

## Finding your way around

The settings have four areas at the top:

- **Display** – what the display is showing right now, and your views.
- **Music** – song recognition, the song library and your record collection.
- **Plugins** – install and manage add-ons.
- **System** – language, sound, network name, restart, updates and password.

A dot next to an area means something is waiting for you there, for example an update.

<div class="screens" markdown>
![The Display area on a computer: live picture of the display, the song playing now and the list of views](../assets/screens/web-display-light.webp#only-light){ .screen }
![The Display area on a computer: live picture of the display, the song playing now and the list of views](../assets/screens/web-display-dark.webp#only-dark){ .screen }
![The same area on a phone](../assets/screens/web-phone-light.webp#only-light){ .screen .phone }
![The same area on a phone](../assets/screens/web-phone-dark.webp#only-dark){ .screen .phone }
</div>

## Language

plinth speaks English and German. Choose the language under **System → Language**. It applies to the web
interface and to the display (dates, the word clock and so on).

## Sound

Under **System → Sound** you can fine-tune how the stand listens:

- **Microphone gain** – raise it if quiet music barely shows or is not recognized, lower it if everything is at
  full height all the time. 0 is right for most stands.
- **Dynamic range** – smaller values make the display jump more, larger values make it calmer.
- **Bass** – how strongly deep notes show in the spectrum and similar widgets. Lower it if the bass covers
  everything else, for example in a room that booms.
- **Contrast** – higher values make the loudest notes stand out while quiet ones step back. At 0 it is off.
- **Silence threshold** – anything quieter than this counts as silence. After a while of silence the stand shows
  its idle layout (see [Views and layouts](views.md)).
- **Send to WLED lights** – LED strips and panels in the same network move to the music, see
  [Lights with WLED](lights.md).
