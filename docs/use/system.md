# System and help

## System settings

Under **System → System**:

- **Microphone** shows whether the stand is listening. When it is switched off with the left button, the stand hears
  nothing and shows the layout for **Microphone muted** (usually the clock), briefly with the notification
  "Microphone off". Older stands have a slider on the left instead of a button.
- **Network name** – the name under which you find the settings, for example `http://livingroom.local`. If you
  have several stands, give each its own name. After changing it, log in once more at the new address.
- **Wi-Fi** – the network the stand uses. **Change network** moves it to another Wi-Fi, see [Wi-Fi](wifi.md).
- **Power supply** – if it says "too weak", the power supply or the cable is too weak. The stand may then crash or
  flicker. Use a good 5 V / 3 A USB-C power supply.
- **More details** – device, system, Wi-Fi signal, IP address, temperature, memory, storage and uptime.
- **Restart display**, **Restart** and **Switch off** ask for safety first. After switching off, wait until the
  display is dark before pulling the plug. To switch on again, press the right button.

Under **System → Access** you change the password or log out on this device. Changing the password logs out all
other devices.

## Forgot your password?

1. Switch the stand off: hold the right button for about 4 seconds and wait until the display is dark.
2. Take out the SD card and put it into a computer.
3. On the card (it is called "bootfs"), create an empty file named `plinth-reset`.
4. Put the card back and switch the stand on.

The settings page then asks for a new password. Your views and settings are kept.

## Something is not right

| Problem | What to do |
|---|---|
| `http://plinth.local` does not open | Is your phone or computer on the same Wi-Fi? Wait two minutes after switching on. Some Android phones do not understand `.local` addresses – use the IP address instead (your router shows it). |
| The display shows "Set up Wi-Fi" | The stand can't reach its Wi-Fi. Follow the steps on the display, see [Wi-Fi](wifi.md). |
| The display does not react to music | Is the microphone switched on (left button)? Under **System → System**, does the microphone show a level? |
| "No signal" or "No microphone found" | The stand does not find its microphone. Switch off, check the cable to the sound card or microphone, switch on again. Everything that needs no sound (clock, titles from Sonos …) keeps working. |
| The display flickers or the stand restarts | The power supply is too weak – see **Power supply** above. |
| The display is upside down | See [Install the software](../build/software.md) (option `--rotate`). |
| A plugin causes trouble | Switch it off under **Plugins**. If the display keeps crashing, the stand starts in [safe mode](plugins.md#safe-mode). |
| Song recognition shows an error | Check the internet connection. ShazamIO limits how often it may be asked; the stand waits by itself and tries again later. |
