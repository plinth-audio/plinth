# Extend plinth

plinth is built to be extended without changing its code.

<div class="grid cards" markdown>

- **[Write a widget](widgets.md)**

    A Python class that draws something. It appears in the layout editor, and its settings appear in the web
    interface automatically.

- **[Write a recognition service](recognizers.md)**

    Connect song recognition to another service or your own server.

- **[Write a title source](tracksources.md)**

    Take the title straight from a player in your network, without listening.

- **[Package and share a plugin](plugins.md)**

    Turn your widget or service into a file anyone can install from the web interface – or publish it in the
    catalog.

- **[Develop on a computer](development.md)**

    Run the display app and the web interface on a Mac or Linux computer, without a stand.

- **[How it works](architecture.md)**

    An overview of the software, for changes to plinth itself.

</div>

## A first widget in five minutes

1. Set up the app on your computer as described in [Develop on a computer](development.md).
2. Copy `app/examples/views/pulse.py` to a folder of your own, e.g. `my-widgets/`, and change something.
3. Run it with a test signal:

    ```bash
    cd app
    ../.venv/bin/python -m plinth --source test --views-dir ../my-widgets --view pulse
    ```

4. When you like it, [package it as a plugin](plugins.md) and upload it to your stand under **Plugins**.

The code is written in Python 3.11 with pygame-ce and numpy. plinth is free for noncommercial use – see the
[license](https://github.com/plinth-audio/plinth/blob/main/LICENSE.md).
