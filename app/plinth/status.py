"""Device state for widgets (e.g. "Indicator"): microphone, update, recognition, Wi-Fi, power, temperature.

The main loop sets the fast values once per second (`update_fast`); Wi-Fi, power supply and
temperature are polled by a separate thread every 15 s (programs like `iwgetid` must not hold up the frame).
Widgets only read `STATUS`. Unknown values (on a Mac: Wi-Fi, power, temperature) stay None.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class DeviceStatus:
    mic: str = "on"                     # "on" | "off" (switch)
    update: str | None = None           # available version or None
    updating: bool = False              # being installed right now
    recognition: str = "off"            # "off" | "listening" | "searching" | "found" | "paused" | "error"
    wifi: int | None = None             # signal 0–100 %, -1 = not connected, None = unknown
    undervoltage: bool | None = None    # power supply/cable too weak (now)
    temperature: float | None = None    # °C
    preview: bool = False               # editor open: show indicators with example values
    version: int = 0                    # goes up with every change (widgets redraw then)


STATUS = DeviceStatus()
_slow_started = False


def _set(**kw):
    changed = any(getattr(STATUS, k) != v for k, v in kw.items())
    if changed:
        for k, v in kw.items():
            setattr(STATUS, k, v)
        STATUS.version += 1


def update_fast(mic_state: str, updater, recognition, in_editor: bool):
    rec = "off"
    if recognition is not None and recognition.streaming:
        rec = "found"                                       # the title comes from a title source
    elif recognition is not None and recognition.config.get("service", "off") != "off":
        st = recognition.state
        if st == "error":
            rec = "error"
        elif time.monotonic() < getattr(recognition, "backoff_until", 0.0):
            rec = "paused"                                  # the service is throttling right now
        elif st == "searching":
            rec = "searching"
        elif recognition.track is not None:
            rec = "found"
        else:
            rec = "listening"
    avail = getattr(updater, "available", None) if updater is not None else None
    job = (getattr(updater, "job", None) or {}).get("state", "idle") if updater is not None else "idle"
    _set(mic="off" if mic_state == "off" else "on",
         update=str(avail["version"]) if avail else None,
         updating=job in ("downloading", "installing", "restarting"),
         recognition=rec, preview=in_editor)


def start_slow(system_cls):
    """Thread for Wi-Fi/power/temperature (every 15 s). system_cls: system.System (static queries)."""
    global _slow_started
    if _slow_started:
        return
    _slow_started = True

    def loop():
        while True:
            try:
                wifi = system_cls._wifi()
                ip = system_cls._ip()
                power = system_cls._power()
                signal = None
                if wifi is not None:
                    signal = wifi.get("signal")
                    signal = 100 if signal is None else int(signal)
                elif power is not None and not ip:          # on the Pi (vcgencmd available), but no network
                    signal = -1
                _set(wifi=signal,
                     undervoltage=None if power is None else bool(power.get("undervoltage_now")),
                     temperature=system_cls._temperature())
            except Exception as e:  # noqa: BLE001 – the display must never be disturbed
                print(f"Status: {e}")
            time.sleep(15)

    threading.Thread(target=loop, daemon=True, name="status").start()


def start_slow_lazy():
    """Called by the widget: only start polling once an indicator needs it."""
    if not _slow_started:
        from .system import System
        start_slow(System)
