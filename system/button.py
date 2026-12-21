#!/usr/bin/env python3
"""Button service (plinth-button.service): power dot on the right and microphone switch on the left.

  Power dot    GPIO 3  (pin 5, against GND pin 6)   short = next view. Hold: after 2 s the display asks
               "Shut down?", after 2 s more the stand shuts down; letting go in between cancels.
               Switching on from the off state is done by the Pi itself (GPIO 3 wakes it up).
  Microphone   GPIO 17 (pin 11, against GND pin 9), two kinds, the service detects which one:
    - Slide switch (enclosure V1): pin high = microphone on
      (other wiring: --mic-on-low).
    - Dot button (KY-004 like on the right): every press toggles on/off, the state is kept across
      restarts. Detected on the first short press (< 1 s down, released again); if the pin later stays
      down for a long time (> 5 s), it was a slide switch after all. Stored in ~/.config/plinth/mic_input.json.
  State → /run/plinth/mic (on/off)
  Both dots    (only with the dot button on the left) hold both: after 3 s the display asks to keep holding,
               after 3 s more the stand opens its own setup Wi-Fi (app/plinth/wifi.py) – e.g. when it is still
               connected but nobody can reach it. Letting go in between cancels. Holding both never shuts down
               and, once the note shows, never toggles the microphone.

Waits blocking for edges (no polling loop, ~0 % CPU). Standard library + python3-libgpiod only
(version 1.x on Bookworm, 2.x on Trixie – both are supported).
Commands go through the app's control socket (/run/plinth/control.sock). If the app does not answer,
shutting down calls the helper directly – the button must also work when the app has crashed.

Testing without hardware: --simulate reads commands from the keyboard (p = press, r = release, m = switch).
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time

RUN_DIR = os.environ.get("PLINTH_RUN", "/run/plinth")
CONTROL = os.path.join(RUN_DIR, "control.sock")
MIC_FILE = os.path.join(RUN_DIR, "mic")
HELPER = "/usr/local/lib/plinth/helper"
LONG_HINT = 2.0                        # power dot: note on the display ("keep holding") …
LONG_PRESS = 4.0                       # … then shut down
COMBO_HINT = 3.0                       # both dots: note on the display ("keep holding") …
COMBO_PRESS = 6.0                      # … then Wi-Fi setup
MIN_PRESS = 0.03                       # shorter = bounce


def log(msg: str):
    print(msg, flush=True)


def send(cmd: str) -> bool:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(cmd.encode(), CONTROL)
        return True
    except OSError:
        return False


def write_mic(on: bool):
    tmp = MIC_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.write("on\n" if on else "off\n")
    os.replace(tmp, MIC_FILE)
    log(f"Microphone {'on' if on else 'off'}")


def poweroff():
    log(f"Button held for {LONG_PRESS:.0f} s → shutting down")
    if send("poweroff"):
        time.sleep(20)                 # the app shows its screen and shuts down; otherwise do it ourselves
    log("App does not respond → calling the helper directly")
    subprocess.run(["sudo", "-n", HELPER, "poweroff"], check=False)


class Logic:
    """Logic, separate from the hardware (testable)."""

    def __init__(self, on_short, on_long, on_mic, now=time.monotonic, long_ok=lambda: True,
                 on_hint=lambda: None, on_cancel=lambda: None):
        self.on_short, self.on_long, self.on_mic, self.now = on_short, on_long, on_mic, now
        self.on_hint, self.on_cancel = on_hint, on_cancel
        self.long_ok = long_ok          # False while the other dot is held too (combination, see Combo)
        self.pressed_at: float | None = None
        self.long_fired = False         # True: the release does nothing (note shown, shut down, combination)
        self.hinting = False            # "Shut down?" is on the display

    def button(self, pressed: bool):
        t = self.now()
        if pressed and self.pressed_at is None:
            self.pressed_at, self.long_fired = t, False
        elif not pressed and self.pressed_at is not None:
            held = t - self.pressed_at
            self.pressed_at = None
            if self.hinting:
                self.hinting = False
                self.on_cancel()
            elif not self.long_fired and held >= MIN_PRESS:
                self.on_short()

    def tick(self):
        """Call regularly while pressed (detects a long hold without release)."""
        if self.pressed_at is None:
            return
        if self.hinting and not self.long_ok():       # the other dot joined in: the combination takes over
            self.hinting = False
            self.on_cancel()
            return
        held = self.now() - self.pressed_at
        if not self.long_fired and held >= LONG_HINT and self.long_ok():
            self.long_fired = self.hinting = True
            self.on_hint()
        elif self.hinting and held >= LONG_PRESS:
            self.hinting = False
            self.on_long()

    def timeout(self) -> float | None:
        """How long we may wait for the next edge (None = any time)."""
        return 0.1 if self.pressed_at is not None and (not self.long_fired or self.hinting) else None


class MicInput:
    """Microphone input: slide switch (position = state) or button (a press toggles), detected automatically.
    Input: low(pressed) on every edge, tick() regularly. Output: on_mic(bool), save(dict)."""

    PULSE_MAX = 1.0                     # down this briefly and up again → button
    SWITCH_MIN = 5.0                    # down this long → slide switch
    SETTLE = 0.04                       # bounce

    def __init__(self, on_mic, saved: dict | None = None, save=lambda d: None, on_low=False, now=time.monotonic):
        saved = saved or {}
        self.on_mic, self.save, self.on_low, self.now = on_mic, save, on_low, now
        self.mode = saved.get("mode", "auto")          # auto | switch | button
        self.state = bool(saved.get("on", True))
        self.low_since: float | None = None
        self.suppressed = False                         # this press belongs to the two-dot combination

    def _set(self, on: bool):
        if on != self.state:
            self.state = on
            self.on_mic(on)
            if self.mode == "button":
                self.save({"mode": self.mode, "on": on})

    def start(self, low: bool):
        if self.mode == "button":
            self.on_mic(self.state)
            if low:                                     # pressed at startup: treat like an ongoing press
                self.low_since = self.now()
        else:
            self.state = (low == self.on_low)
            self.on_mic(self.state)
            self.low_since = self.now() if low else None

    def edge(self, low: bool):
        t = self.now()
        if self.suppressed:
            if not low:
                self.suppressed, self.low_since = False, None
            return
        if low and self.low_since is None:
            self.low_since = t
            if self.mode != "button":                   # switch/unknown: the position counts immediately
                self._set(low == self.on_low)
        elif not low and self.low_since is not None:
            held = t - self.low_since
            self.low_since = None
            if self.mode == "button":
                if held >= self.SETTLE:
                    self._set(not self.state)
            elif not self.on_low and self.SETTLE <= held < self.PULSE_MAX:
                # short press: this is a button. It was just "off" (down), now up again → as
                # a button, the press means: off.
                self.mode = "button"
                log("Microphone input: button detected")
                self.state = True
                self._set(False)
                self.save({"mode": self.mode, "on": False})
            else:
                self._set(low == self.on_low)
                if self.mode == "auto" and held >= self.SWITCH_MIN:
                    self.mode = "switch"
                    self.save({"mode": self.mode})

    def tick(self):
        if self.suppressed:
            return
        if self.low_since is not None and self.now() - self.low_since >= self.SWITCH_MIN and self.mode != "switch":
            if self.mode == "button":
                log("Microphone input: down for a long time → slide switch")
            self.mode = "switch"
            self.save({"mode": self.mode})
            self._set(self.on_low)                      # down = position "down"

    def timeout(self) -> float | None:
        return 0.5 if self.low_since is not None and self.mode != "switch" else None


class Combo:
    """Both dots held: after COMBO_HINT s on_hint() (the display asks to keep holding), after COMBO_PRESS s
    on_combo(); letting go in between → on_cancel(). Only with the dot button on the left (a slide switch may
    stay down for good). From the note on, neither release counts: no next view, no microphone toggle."""

    def __init__(self, logic: Logic, mic: MicInput, on_combo, on_hint=lambda: None, on_cancel=lambda: None,
                 now=time.monotonic):
        self.logic, self.mic, self.now = logic, mic, now
        self.on_combo, self.on_hint, self.on_cancel = on_combo, on_hint, on_cancel
        self.stage = 0                  # 0 = nothing, 1 = note shown, 2 = done

    def both(self) -> bool:
        return self.mic.mode == "button" and self.logic.pressed_at is not None and self.mic.low_since is not None

    def tick(self):
        if not self.both():
            if self.stage == 1:
                self.on_cancel()
            if self.logic.pressed_at is None and self.mic.low_since is None:
                self.stage = 0
            elif self.stage == 1:
                self.stage = 2          # one dot still held: wait until both are released
            return
        held = self.now() - max(self.logic.pressed_at, self.mic.low_since)
        if self.stage == 0 and held >= COMBO_HINT:
            self.stage = 1
            self.logic.long_fired = True            # release of the right dot: nothing
            self.mic.suppressed = True              # release of the left dot: nothing
            self.on_hint()
        elif self.stage == 1 and held >= COMBO_PRESS:
            self.stage = 2
            self.on_combo()


# ---------- Hardware: libgpiod 2.x ----------
class GpiodV2:
    def __init__(self, chip: str, power: int, mic: int):
        import gpiod
        from datetime import timedelta
        from gpiod.line import Bias, Direction, Edge, Value
        self.Value = Value
        settings = gpiod.LineSettings(direction=Direction.INPUT, edge_detection=Edge.BOTH, bias=Bias.PULL_UP,
                                      debounce_period=timedelta(milliseconds=10))
        self.req = gpiod.request_lines(chip if chip.startswith("/") else f"/dev/{chip}", consumer="plinth",
                                       config={(power, mic): settings})
        self.power, self.mic, self.td = power, mic, timedelta

    def low(self, pin: int) -> bool:
        return self.req.get_value(pin) == self.Value.INACTIVE

    def wait(self, timeout: float | None) -> list[int]:
        if not self.req.wait_edge_events(None if timeout is None else self.td(seconds=timeout)):
            return []
        return [ev.line_offset for ev in self.req.read_edge_events()]


# ---------- Hardware: libgpiod 1.x ----------
class GpiodV1:
    def __init__(self, chip: str, power: int, mic: int):
        import gpiod
        c = gpiod.Chip(chip.removeprefix("/dev/"))
        flags = getattr(gpiod, "LINE_REQ_FLAG_BIAS_PULL_UP", 0)
        self.lines = {}
        for pin in (power, mic):
            line = c.get_line(pin)
            line.request(consumer="plinth", type=gpiod.LINE_REQ_EV_BOTH_EDGES, flags=flags)
            self.lines[pin] = line
        self.bulk = gpiod.LineBulk(list(self.lines.values()))

    def low(self, pin: int) -> bool:
        return self.lines[pin].get_value() == 0

    def wait(self, timeout: float | None) -> list[int]:
        # v1 has no "forever" → wait in large steps
        sec = 3600 if timeout is None else int(timeout)
        nsec = 0 if timeout is None else int((timeout - int(timeout)) * 1e9)
        ready = self.bulk.event_wait(sec=sec, nsec=nsec)
        if not ready:
            return []
        out = []
        for line in ready:
            line.event_read()
            out.append(line.offset())
        return out


def open_gpio(chip: str, power: int, mic: int):
    import gpiod
    if hasattr(gpiod, "request_lines"):
        return GpiodV2(chip, power, mic)
    return GpiodV1(chip, power, mic)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--chip", default="gpiochip0")
    p.add_argument("--power-pin", type=int, default=3)
    p.add_argument("--mic-pin", type=int, default=17)
    p.add_argument("--mic-on-low", action="store_true",
                   help="microphone on when the switch pulls the pin to GND (default: on when the pin is open)")
    p.add_argument("--simulate", action="store_true", help="without hardware: input from the keyboard")
    a = p.parse_args()
    os.makedirs(RUN_DIR, exist_ok=True)

    def short():
        log("Button short → next view")
        if not send("next"):
            log("App does not answer (no control socket)")

    def power_hint(on: bool):
        log("Button held → \"Shut down?\" on the display" if on else "Let go – shutting down cancelled")
        send("power-hint" if on else "power-hint-off")

    combo: Combo | None = None
    logic = Logic(short, poweroff, write_mic, long_ok=lambda: combo is None or not combo.both(),
                  on_hint=lambda: power_hint(True), on_cancel=lambda: power_hint(False))
    cfg_path = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "plinth", "mic_input.json")

    def load_cfg() -> dict:
        try:
            with open(cfg_path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def save_cfg(d: dict):
        try:
            os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
            with open(cfg_path + ".tmp", "w") as f:
                json.dump(d, f)
            os.replace(cfg_path + ".tmp", cfg_path)
        except OSError as e:
            log(f"Microphone setting not saved: {e}")

    mic_in = MicInput(write_mic, load_cfg(), save_cfg, on_low=a.mic_on_low)

    def wifi_setup():
        log("Both dots held → Wi-Fi setup")
        if not send("wifi-setup"):
            log("App does not answer (no control socket)")
    def hint(on: bool):
        log("Both dots held → note on the display" if on else "Let go – Wi-Fi setup cancelled")
        send("wifi-hint" if on else "wifi-hint-off")
    combo = Combo(logic, mic_in, wifi_setup, lambda: hint(True), lambda: hint(False))

    if a.simulate:
        log("Simulation: p/r = press/release power, m/n = press/release mic, . = wait 0.5 s, q = quit")
        mic_in.start(False)
        for line in sys.stdin:
            for ch in line.strip():
                if ch in "pr":
                    combo.tick()
                    logic.tick()
                    logic.button(ch == "p")
                elif ch in "mn":
                    combo.tick()
                    mic_in.tick()
                    mic_in.edge(ch == "m")
                elif ch == "q":
                    return
                elif ch == ".":
                    time.sleep(0.5)
                    combo.tick()
                    logic.tick()
                    mic_in.tick()
        return

    try:
        gpio = open_gpio(a.chip, a.power_pin, a.mic_pin)
    except Exception as e:  # noqa: BLE001
        log(f"GPIO not available: {e}")
        sys.exit(1)
    log(f"Button service running (power GPIO {a.power_pin}, mic GPIO {a.mic_pin})")
    mic_in.start(gpio.low(a.mic_pin))
    if gpio.low(a.power_pin):
        log("Button pressed at startup – ignored until it is released")
        while gpio.low(a.power_pin):
            gpio.wait(0.2)

    while True:
        waits = [t for t in (logic.timeout(), mic_in.timeout()) if t is not None]
        pins = gpio.wait(min(waits) if waits else None)
        if a.power_pin in pins:
            logic.button(gpio.low(a.power_pin))
        if a.mic_pin in pins:
            time.sleep(0.02)               # bounces: read the position after a short pause
            mic_in.edge(gpio.low(a.mic_pin))
        combo.tick()
        logic.tick()
        mic_in.tick()


if __name__ == "__main__":
    main()
