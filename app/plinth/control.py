"""Local control channel: other programs on the stand (button service, your own scripts) send the app
short commands over a Unix datagram socket. No network, no login – reachable only for users
allowed to access the folder /run/plinth.

Commands (one word per datagram, UTF-8):
  next       next view (like a short button press)
  poweroff   show the shutdown screen, then shut down
  reboot     show the restart screen, then restart

Example from the shell:  python3 -c 'import socket; s=socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.sendto(b"next", "/run/plinth/control.sock")'
"""
from __future__ import annotations

import os
import socket
import threading
from typing import Callable

DEFAULT_PATH = os.environ.get("PLINTH_CONTROL", "/run/plinth/control.sock")


class Control(threading.Thread):
    def __init__(self, handlers: dict[str, Callable[[], object]], path: str = DEFAULT_PATH):
        super().__init__(daemon=True, name="control")
        self.handlers, self.path = handlers, path

    def run(self):
        if not os.path.isdir(os.path.dirname(self.path)):
            return                    # e.g. on a Mac: no /run/plinth → no control channel
        try:
            if os.path.exists(self.path):
                os.remove(self.path)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            sock.bind(self.path)
            os.chmod(self.path, 0o660)
        except OSError as e:
            print(f"Control channel not started: {e}")
            return
        print(f"Control channel: {self.path}")
        while True:
            data = sock.recv(64)
            cmd = data.decode("utf-8", "replace").strip()
            fn = self.handlers.get(cmd)
            if fn is None:
                print(f"Control channel: unknown command {cmd!r}")
                continue
            try:
                fn()
            except Exception as e:  # noqa: BLE001 – the control channel must not die
                print(f"Control channel: {cmd} failed: {e}")
