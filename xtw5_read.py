#!/usr/bin/env python3
"""Read-only XTW-5F tool for the LAM01's GD25Q64C in the primary SPI socket.

Protocol reference: https://github.com/Gm-aaa/xtw5-linux/blob/9415695/docs/protocol.md
Chip profile: https://github.com/Gm-aaa/xtw5-linux/blob/9415695/docs/windows-detection.md
Requires Python 3, PyUSB and libusb. The default action talks only to the programmer.
"""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import struct
import sys
import time

import usb.core
import usb.util

SIZE = 8 * 1024 * 1024
BLOCK = 4096
ID = bytes.fromhex("25 c8 40 17")
PROFILE = struct.pack(">BBBBHI", 1, 0, 0, 0, 256, SIZE)  # SPI NOR, 3.3 V, 3-byte addresses
ACK = bytes.fromhex("02 00 00 01 00 00 00 00")


def crc(data):
    value = 0xffff
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return value


def request(op, body=b""):
    if op not in (0x10, 0x11, 0x12, 0x13, 0x31, 0x20, 0x39, 0x34):
        raise ValueError("Unsupported command")
    frame = struct.pack(">BHH", op, 1, len(body)) + body
    return b"\x02" + frame + struct.pack(">H", crc(frame))


def receive(dev, n):
    chunk = bytes(dev.read(0x81, n, timeout=2500))
    if not chunk or len(chunk) > n:
        raise RuntimeError("Bad USB transfer size")
    return chunk


def exchange(dev, op, body=b""):
    packet = request(op, body)
    if dev.write(0x02, packet, timeout=2500) != len(packet):
        raise RuntimeError("Short USB request")
    if op == 0x34:
        time.sleep(0.000001)
        data = bytearray()
        while len(data) < BLOCK:
            data.extend(receive(dev, BLOCK - len(data)))
        return data
    time.sleep(0.010)
    data = receive(dev, 512)
    while len(data) < 6:
        data += receive(dev, 512)
    size = int.from_bytes(data[4:6], "big")
    if size > 64:
        raise RuntimeError("Unexpected response length")
    while len(data) < size + 8:
        data += receive(dev, 512)
    if op == 0x31 and data == ACK:
        raise RuntimeError(
            "XTW-5F returned an empty acknowledgement instead of a chip ID. "
            "Disconnect USB before checking the clip, socket and target power."
        )
    if op in (0x20, 0x39) and data == ACK:
        return b""
    if len(data) != size + 8 or data[:4] != bytes([2, op, 0, 1]):
        raise RuntimeError(f"Unexpected reply to {op:02x}: {data.hex(' ')}")
    trailer = int.from_bytes(data[-2:], "big")
    # Documented XTW-5F firmware sends zero trailers for info and detection.
    if trailer != crc(data[1:-2]) and not (trailer == 0 and op in (0x10,0x11,0x12,0x13,0x31)):
        raise RuntimeError("Invalid response checksum")
    if op in (0x20, 0x39) and size != 0:
        raise RuntimeError("Unexpected status acknowledgement")
    return data[6:-2]


@contextmanager
def programmer():
    found = list(usb.core.find(find_all=True, idVendor=0x1a86, idProduct=0x1001))
    if len(found) != 1:
        raise RuntimeError(f"Expected one USB XTW-5F, found {len(found)}")
    dev = found[0]
    try:
        cfg = dev.get_active_configuration()
        # Interface 0 is listed last in this device's configuration descriptor.
        spi = usb.util.find_descriptor(cfg, bInterfaceNumber=0, bAlternateSetting=0)
        if dev.product != "USB XTW-5F" or spi is None or {
            (ep.bEndpointAddress, ep.bmAttributes & 3) for ep in spi
        } != {(0x02, 2), (0x81, 2)}:
            raise RuntimeError("Unexpected programmer or USB interface")
        usb.util.claim_interface(dev, 0)
        yield dev
    finally:
        usb.util.dispose_resources(dev)


def identify(dev):
    # A cold XTW-5F can report FF 16 16 until the 3.3 V NOR profile is set.
    exchange(dev, 0x39, PROFILE)
    for _ in range(2):
        result = exchange(dev, 0x31)
        if len(result) != 6 or result[:4] != ID:
            raise RuntimeError(f"Expected 25 c8 40 17, received {result.hex(' ')}. Check power and clip.")
    print("Both ID checks match C8 40 17, consistent with GD25Q64C.", flush=True)


def read_image(dev):
    identify(dev)
    exchange(dev, 0x39, PROFILE)
    exchange(dev, 0x20, b"\x00\x01")
    image = bytearray()
    try:
        for address in range(0, SIZE, BLOCK):
            header = struct.pack(">BBIIH", 0, 1, address, SIZE, BLOCK)
            image.extend(exchange(dev, 0x34, header))
            if len(image) % (1024 * 1024) == 0:
                print(f"{len(image) // (1024 * 1024)} / 8 MiB", flush=True)
    finally:
        exchange(dev, 0x20, b"\x00\x00")
    if len(image) != SIZE or image.count(image[0]) == SIZE or image == image[:BLOCK] * (SIZE // BLOCK):
        raise RuntimeError("Invalid or repetitive image. Check power, chip orientation and contact.")
    return image


def backup(directory):
    directory.mkdir(mode=0o700, exist_ok=False)
    images = []
    for label in ("a", "b"):
        with programmer() as dev:
            data = read_image(dev)
        path = directory / f"gd25q64c-{label}.bin"
        with path.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if path.read_bytes() != data:
            raise RuntimeError("Disk readback differs")
        print(path, hashlib.sha256(data).hexdigest(), flush=True)
        images.append(data)
    if images[0] != images[1]:
        raise RuntimeError("Reads differ. Both are unverified. Keep the original flash intact.")
    print("Two matching 8 MiB images, compared byte for byte.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("info", "id", "backup"), nargs="?", default="info")
    parser.add_argument("--out", type=Path, default=Path("lam01-backup"), help="New backup directory")
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.out)
        return
    with programmer() as dev:
        if args.action == "id":
            identify(dev)
        else:
            for op in (0x10, 0x11, 0x12, 0x13):
                value = exchange(dev, op).split(b"\0")[0]
                print(f"Programmer field {op:02x} = {value!r}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, usb.core.USBError) as err:
        sys.exit(f"Stopped. {err}")
