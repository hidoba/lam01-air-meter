"""Decode the LAM01's D7 requests and D6 replies from nanoDLA sigrok files.

Use Python 3 with no external packages. Times are relative to each session.
"""
import argparse
import configparser
import csv
from pathlib import Path
import sys
from zipfile import ZipFile


QUERY = bytes.fromhex("42 4d 01 00 00 00 90")


def read_logic(path, channels=(6, 7)):
    with ZipFile(path) as archive:
        cfg = configparser.ConfigParser()
        cfg.read_string(archive.read("metadata").decode())
        device = cfg["device 1"]
        if device.getint("unitsize") != 1 or any(
            device.get(f"probe{i+1}") != f"D{i}" for i in channels
        ):
            raise ValueError(f"{path} requires single-byte samples with matching probes on bits {channels}")
        rate, unit = device["samplerate"].split()
        hz = float(rate) * {"Hz": 1, "kHz": 1000, "MHz": 1000000}[unit]
        prefix = device["capturefile"] + "-"
        count = sum(name.startswith(prefix) for name in archive.namelist())
        if not count:
            raise ValueError(f"No sample chunks in {path}")
        samples = bytearray()
        for i in range(1, count + 1):
            chunk = archive.read(f"{prefix}{i}")
            if not chunk:
                raise ValueError(f"Empty sample chunk in {path}")
            samples.extend(chunk)
        return hz, samples


def timed_bursts(samples, hz, bit):
    """Sample UART 9600 8N1 at bit centers. Split bursts on long idle gaps."""
    logic = samples.translate(bytes((n >> bit) & 1 for n in range(256)))
    step = hz / 9600
    pos = 0
    starts = []
    buf = bytearray()
    while (edge := logic.find(b'\x01\x00', pos)) != -1:
        start = edge + 1
        stop = start + round(9.5 * step)
        if stop >= len(logic):
            break
        if logic[start + round(0.5 * step)] or not logic[stop]:
            pos = start
            continue
        if buf and start - last > 25 * step:
            yield starts, bytes(buf)
            buf.clear()
            starts = []
        starts.append(start / hz)
        buf.append(sum(logic[start + round((1.5 + n) * step)] << n for n in range(8)))
        last = start
        pos = stop
    if buf:
        yield starts, bytes(buf)


def bursts(samples, hz, bit):
    for starts, data in timed_bursts(samples, hz, bit):
        yield starts[0], data


def decode(path):
    hz, samples = read_logic(path)
    queries = iter(bursts(samples, hz, 7))
    query = next(queries, None)
    for t, frame in bursts(samples, hz, 6):
        while query and query[0] < t - 0.1:
            query = next(queries, None)
        matched = query and query[0] < t and query[1] == QUERY
        if (len(frame) != 10 or frame[:3] != b'BM\x08'
                or sum(frame[:8]) != int.from_bytes(frame[8:], "big")):
            print(f"{path.name} {t:.6f}s skipped invalid reply {frame.hex(' ')}", file=sys.stderr)
            continue
        gas, unit, scale = frame[3:6]
        raw = int.from_bytes(frame[6:8], "big")
        value = f"{raw / 100:.2f}" if (gas, unit, scale) == (0x14, 5, 3) else ""
        yield (path.name, f"{query[0]:.6f}" if matched else "", f"{t:.6f}",
               f"{1000 * (t - query[0]):.3f}" if matched else "",
               f"0x{gas:02X}", raw, value, frame.hex(" "))
        if matched:
            query = next(queries, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessions", nargs="+", type=Path)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["session", "query_s", "reply_s", "start_to_start_ms", "gas_id",
                     "raw", "reported_hcho_mg_m3", "reply_hex"])
    for path in parser.parse_args().sessions:
        writer.writerows(decode(path))
