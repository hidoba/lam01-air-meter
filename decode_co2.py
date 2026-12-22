"""Export D3 PWM cycles from LAM01 nanoVLA sessions as CSV.

Usage: python3 decode_co2.py co2-stock-boot.sr co2-stock-running.sr > co2-pwm.csv
Both ppm columns are estimates. Neither implies a calibrated instrument.
"""

import argparse
import configparser
import csv
from pathlib import Path
import re
import sys
from zipfile import ZipFile


def read_d3(path):
    """Read single-byte samples from a sigrok v2 session, in chunk order."""
    with ZipFile(path) as archive:
        config = configparser.ConfigParser()
        config.read_string(archive.read("metadata").decode())
        device = config["device 1"]
        if device.getint("unitsize") != 1 or device.get("probe4") != "D3":
            raise ValueError(f"{path} requires one-byte logic samples with D3 on bit 3")
        rate, unit = device["samplerate"].split()
        hz = float(rate) * {"Hz": 1, "kHz": 1000, "MHz": 1000000}[unit]
        prefix = device["capturefile"] + "-"
        count = sum(name.startswith(prefix) for name in archive.namelist())
        if not count:
            raise ValueError(f"No sample chunks in {path}")
        mask = bytes((value >> 3) & 1 for value in range(256))
        data = bytearray()
        for index in range(1, count + 1):
            chunk = archive.read(f"{prefix}{index}")
            if not chunk:
                raise ValueError(f"Empty sample chunk in {path}")
            data.extend(chunk.translate(mask))
        return hz, data


def cycles(hz, data):
    """Only accept complete rising-to-rising cycles within NiCeRa's 1004 ms ±5%."""
    previous = None
    for edge in re.finditer(rb"\x00\x01", data):
        rise = edge.start() + 1
        if previous is not None:
            period = (rise - previous) * 1000 / hz
            if 1004 * 0.95 <= period <= 1004 * 1.05:
                fall = data.index(0, previous, rise)
                high = (fall - previous) * 1000 / hz
                duty = high / period
                adjusted = (high - 2) / (period - 4)
                yield (f"{previous / hz:.6f}", f"{period:.3f}", f"{high:.3f}",
                       f"{100 * duty:.4f}", f"{4000 * duty:.2f}", f"{4000 * adjusted:.2f}")
        previous = rise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessions", nargs="+", type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["session", "rise_s", "period_ms", "high_ms", "duty_pct",
                     "ppm_4k_raw_duty", "ppm_4k_minus_2ms_each"])
    for path in args.sessions:
        for row in cycles(*read_d3(path)):
            writer.writerow([path.name, *row])
