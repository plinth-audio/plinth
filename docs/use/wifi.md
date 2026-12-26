# Wi-Fi

The stand needs your Wi-Fi for the web interface, music recognition and updates. The sound visualisations
work without it.

## When the stand finds no Wi-Fi

If the stand can't connect to a network it knows, it opens its **own Wi-Fi** after about a minute. You
see this on the display:

- a QR code,
- the name of the stand's Wi-Fi, for example `plinth-4F2A`,
- its password, for example `kiwi-tango-48`.

Then:

1. **Scan the QR code** with your phone's camera. The phone joins the stand's Wi-Fi without typing.
   You can also choose the network in your phone's Wi-Fi settings and type the password from the display.
2. A **setup page** opens on your phone by itself. If it doesn't, open `http://10.42.0.1` in the browser.
3. **Choose your Wi-Fi** and enter its password. A network that doesn't show its name goes under
   **Other network (hidden)**. Below the list you can change the country, if it's wrong.

    ![The setup page on a phone: a list of networks and a field for the Wi-Fi password](../assets/screens/web-wifi-light.webp#only-light){ .screen .phone }
    ![The setup page on a phone: a list of networks and a field for the Wi-Fi password](../assets/screens/web-wifi-dark.webp#only-dark){ .screen .phone }

4. Tap **Connect**. Your phone loses the connection to the stand now and goes back to your usual Wi-Fi.
5. The display shows whether it worked:
    - **Connected:** the display shows the stand's address, for example `http://plinth.local`, with a QR code.
      Open it on a phone or computer in your Wi-Fi.
    - **That did not work** (wrong password, network not found): the stand opens its own Wi-Fi again. Scan the
      code once more and try again.

!!! tip "Only you can do this"
    The stand's Wi-Fi has a password, and it's only shown on the display. So only someone standing in front
    of the stand can change its Wi-Fi.

## Moving to another network

**Hold both buttons.** After 3 seconds the display shows "Set up Wi-Fi again?" with a bar. Keep holding until
the bar is full (3 more seconds) – then the stand opens its own Wi-Fi, also when it is still connected but you can't
reach it any more (new phone, forgotten address). Let go before that and nothing changes. Then follow the steps
above.

Or in the web interface: **System → Wi-Fi → Change network** (tap twice to confirm). The stand leaves your network
and opens its own Wi-Fi. Then follow the steps above.

The stand also opens its own Wi-Fi when your usual network is gone for longer than three minutes (new router,
you moved). Before that it tries several times to connect again by itself. If nobody uses it for ten minutes, the stand tries its known networks again – after a power cut
of the router it finds its way back by itself.

!!! note "When does it happen?"
    - At startup: after about a minute without a connection.
    - While running: after three minutes without a connection.
    - A stand connected by network cable never opens its own Wi-Fi.
