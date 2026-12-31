# Install the software

You do this once. Afterwards everything – settings and updates – happens in the browser.

!!! info "Good to know"
    Right now the first installation needs a computer and a few commands in a terminal. A ready-made SD card
    image that needs no terminal at all is planned.

!!! warning "Which Raspberry Pi?"
    plinth is built for and tested on the **Raspberry Pi Zero 2 W**. It needs a 64-bit model:

    - **Raspberry Pi 3, 4 and 5** are 64-bit too, but not tested by us. The enclosure has posts for them, see
      [For tinkerers](index.md#for-tinkerers).
    - **Raspberry Pi 2 and the first Zero / Zero W** are not supported. Most Pi 2 boards and all first-generation
      Zeros are 32-bit only, so the 64-bit system does not start on them. On a 32-bit system the Shazam plugin
      cannot be installed, and the rest is untested.

## 1. Prepare the SD card

Use the [Raspberry Pi Imager](https://www.raspberrypi.com/software/) on your computer:

- **Device:** Raspberry Pi Zero 2 W
- **Operating system:** Raspberry Pi OS Lite (64-bit)
- **Settings** (the imager asks before writing):
    - Hostname: `plinth`
    - User name `pi` and a password
    - Your Wi-Fi name, password and country (needed for the installation; later the stand changes its
      Wi-Fi by itself, see [Wi-Fi](../use/wifi.md))
    - Under "Services": enable SSH (with your public key, or with the password)

Put the card into the Pi. Connect the microphone and the display – **only plug cables in or out while the power
is off**. Then switch on and wait 2–3 minutes.

## 2. Set it up

=== "From a Mac or Linux computer"

    Download or clone this repository, then in its folder:

    ```bash
    ssh pi@plinth.local true
    ```

    (confirm the fingerprint once), then:

    ```bash
    ./deploy.sh
    ```

    This builds the web interface, copies everything to the Pi and runs `setup.sh` there. It asks once for the
    Pi's password.

=== "From a release package"

    Log in to the Pi (`ssh pi@plinth.local`), download the latest `plinth-<version>.tar.gz` from the
    [releases page](https://github.com/plinth-audio/plinth/releases), unpack it and run:

    ```bash
    bash plinth-*/setup.sh
    ```

`setup.sh` installs everything the stand needs: the app, the web interface, the button service, a silent boot
with the plinth start screen (no console text on the display), the microphone as default input and the
services that start it all. It can be run again at any time; every step checks whether it is already done.

When it is finished, restart the Pi:

```bash
sudo reboot
```

## 3. Open the settings

Open **<http://plinth.local>** in your browser and choose a password. That's it – continue with
[Getting started](../use/index.md).

## Options

`setup.sh` and `deploy.sh` understand these options:

| Option | Meaning |
|---|---|
| `--rotate 90` or `--rotate 270` | Display rotation. If the picture is upside down, use the other value. |
| `--name NAME` | Network name of the stand (default `plinth`). |
| `--repo OWNER/NAME` | GitHub repository the stand gets its updates from (for forks). |
| `--quick` | Only reinstall and restart the app – for development. |

Example: `./deploy.sh pi@livingroom.local --rotate 270`
