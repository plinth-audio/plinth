"""Measure input levels.

  python levels.py              measure all inputs one after another, 2 s each
  python levels.py -d 5         only input 5, shown continuously (Ctrl+C quits)

Output in dBFS (0 = full scale). "only zeros" means: the device delivers nothing at all,
on a Mac usually missing microphone access (System Settings → Privacy → Microphone).
"""
import argparse
import time

import numpy as np
import sounddevice as sd


def db(x):
    return 20 * np.log10(x + 1e-12)


def measure(device, seconds=2.0, samplerate=48000):
    info = sd.query_devices(device, "input")
    ch = min(2, int(info["max_input_channels"]))
    rec = sd.rec(int(seconds * samplerate), samplerate=samplerate, channels=ch,
                 device=device, dtype="float32", blocking=True)
    return info["name"], rec


def report(name, rec):
    if not np.any(rec):
        return f"{name:40s}  only zeros (no access / muted?)"
    parts = []
    for c in range(rec.shape[1]):
        x = rec[:, c]
        parts.append(f"C{c + 1}: RMS {db(np.sqrt(np.mean(x ** 2))):6.1f}  peak {db(np.abs(x).max()):6.1f}")
    return f"{name:40s}  " + "   ".join(parts)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("-d", "--device", default=None)
    p.add_argument("-r", "--samplerate", type=int, default=48000)
    a = p.parse_args()
    dev = int(a.device) if a.device and a.device.isdigit() else a.device

    if dev is None:
        for i, info in enumerate(sd.query_devices()):
            if info["max_input_channels"] > 0:
                try:
                    print(f"[{i}] " + report(*measure(i, samplerate=a.samplerate)))
                except Exception as e:  # noqa: BLE001
                    print(f"[{i}] {info['name']:40s}  error: {e}")
        return

    print("Measuring continuously, Ctrl+C quits.")
    try:
        while True:
            print(report(*measure(dev, 0.5, a.samplerate)))
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
