"""Offline audit and off-board installation for the LAM01's GD25Q64C.

Default is a disk audit. The original xtw5_read.py stays read-only.
XTW-5F reference for erase, write and acknowledgments:
https://github.com/Gm-aaa/xtw5-linux/blob/941569505ab149d0fb694c8e56e3ffc39953ec2f/src/programmer.cpp
"""
import argparse
import lzma
import os
from pathlib import Path
import struct
import sys
import time

import xtw5_read as xtw
from lam01_update import V1, factory, sha as digest, validate
from lam01_uart import NOR, secret, seed

CHUNK = 1024


def images(candidate=None, source=None, uart=False):
    stock = factory()
    before = source.read_bytes() if source else stock
    validate(before, stock)
    path = candidate or (NOR if uart else V1)
    target = path.read_bytes()
    manifest = path.with_name("SHA256SUMS" if uart else "AIR-METER-SHA256SUMS")
    if digest(target) + "  " + path.name not in manifest.read_text().splitlines():
        raise ValueError("Candidate manifest mismatch")
    if uart:
        # Validate the ordinary base and reproduce the exact BT1 patch, key
        # and early splash from local build products before allowing USB I/O.
        if target != seed(path.with_name("base.bin").read_bytes(), secret()):
            raise ValueError("UART candidate differs from the local rebuild")
    else:
        validate(target, stock)
    if before == target or target == stock:
        raise ValueError("Expected distinct source and dashboard images")
    return before, target


def check_device(dev):
    serial = os.environ.get("LAM01_XTW_SERIAL")
    if not serial or dev.serial_number != serial:
        raise RuntimeError("Programmer serial mismatch. Check LAM01_XTW_SERIAL.")
    fw = xtw.exchange(dev, 0x10).split(b"\0")[0]
    if fw != b"XTW5F-1.1.5.R1":
        raise RuntimeError(f"Unexpected programmer firmware field 10: {fw!r}")


def status_command(dev, op, payload):
    if op == 0x32:
        if payload not in (b"\x00\x01\xff", b"\x00\x01\x00", b"\x00\x01\x01"):
            raise ValueError("Invalid erase phase")
    elif op == 0x35:
        if len(payload) != 12 + CHUNK:
            raise ValueError("Wrong block size")
        socket, kind, addr, size, count = struct.unpack_from(">BBIIH", payload)
        if (socket, kind, size, count) != (0, 1, xtw.SIZE, CHUNK) or addr % CHUNK or addr + count > size:
            raise ValueError("Invalid transfer header")
    else:
        raise ValueError("Unsupported operation")
    frame = struct.pack(">BHH", op, 1, len(payload)) + payload
    tx = b"\x02" + frame + struct.pack(">H", xtw.crc(frame))
    if dev.write(0x02, tx, timeout=2500) != len(tx):
        raise RuntimeError("Short USB send")
    time.sleep(0.010)
    rx = xtw.receive(dev, 512)
    while len(rx) < 8:
        rx += xtw.receive(dev, 512)
    if op == 0x35 and rx == xtw.ACK:
        return 0
    if rx[:6] != bytes([2, op, 0, 1, 0, 1]):
        raise RuntimeError(f"Unexpected {op:02x} acknowledgment: {rx.hex()}")
    if len(rx) == 8:
        rx += xtw.receive(dev, 512)
    if len(rx) != 9 or int.from_bytes(rx[-2:], "big") not in (0, xtw.crc(rx[1:-2])) or rx[6] not in (0, 0x55):
        raise RuntimeError(f"Unexpected {op:02x} status: {rx.hex()}")
    return rx[6]


def erase_and_check(dev):
    xtw.exchange(dev, 0x20, b"\x00\x01")
    try:
        status_command(dev, 0x32, b"\x00\x01\xff")
        time.sleep(0.1)
        status_command(dev, 0x32, b"\x00\x01\x00")
        deadline = time.monotonic() + 180
        while status_command(dev, 0x32, b"\x00\x01\x01") != 0x55:
            if time.monotonic() >= deadline:
                raise RuntimeError("Erase timed out. No second erase attempted.")
            time.sleep(0.1)
    finally:
        xtw.exchange(dev, 0x20, b"\x00\x00")
    print("Erase reported complete. Checking every byte for FF.", flush=True)
    xtw.exchange(dev, 0x20, b"\x00\x01")
    blank = b"\xff" * xtw.BLOCK
    try:
        for i in range(0, xtw.SIZE, xtw.BLOCK):
            hdr = struct.pack(">BBIIH", 0, 1, i, xtw.SIZE, xtw.BLOCK)
            if xtw.exchange(dev, 0x34, hdr) != blank:
                raise RuntimeError(f"Blank check failed in block at {i:#x}. No write started.")
    finally:
        xtw.exchange(dev, 0x20, b"\x00\x00")


def program(dev, image, expected):
    if len(image) != xtw.SIZE or digest(image) != expected:
        raise ValueError("Image differs from the verified install or restore target")
    xtw.identify(dev)
    xtw.exchange(dev, 0x39, xtw.PROFILE)
    xtw.exchange(dev, 0x20, b"\x00\x01")
    try:
        for addr in range(0, xtw.SIZE, CHUNK):
            hdr = struct.pack(">BBIIH", 0, 1, addr, xtw.SIZE, CHUNK)
            status_command(dev, 0x35, hdr + image[addr:addr+CHUNK])
            if (addr + CHUNK) % 1048576 == 0:
                print(f"Wrote {(addr+CHUNK)//1048576}/8 MiB", flush=True)
    finally:
        xtw.exchange(dev, 0x20, b"\x00\x00")


def compare(actual, expected, phase):
    if actual != expected:
        first = next((i for i,(a,b) in enumerate(zip(actual,expected)) if a!=b),len(actual))
        raise RuntimeError(f"{phase} mismatch at {first:#08x}. No automatic retry.")


def read_checked(dev):
    check_device(dev)
    # This programmer sometimes returned FF 16 16 until the profile was set.
    xtw.exchange(dev, 0x39, xtw.PROFILE)
    data = xtw.read_image(dev)
    print("Read SHA-256", digest(data), flush=True)
    return data


def run(action, *, candidate=None, source=None, uart=False, confirm=None):
    before, after = images(candidate, source, uart)
    print("Source SHA-256   ", digest(before), flush=True)
    print("Candidate SHA-256", digest(after), flush=True)
    if action == "audit":
        return
    if action not in ("check", "install", "restore"):
        raise ValueError("Unknown action")
    if action == "restore":
        before, after = after, before
    target_digest = digest(after)
    if action != "check" and confirm != target_digest:
        raise ValueError("Supply the full target SHA-256 with --confirm")
    with xtw.programmer() as dev:
        chip = read_checked(dev)
        if chip == after:
            print("Already matches the requested image. No changes.")
        else:
            compare(chip, before, "Preflight")
            if action == "check":
                print("Verified source. No changes.")
                return
            xtw.exchange(dev, 0x39, xtw.PROFILE)
            xtw.identify(dev)
            xtw.exchange(dev, 0x39, xtw.PROFILE)
            print("Preflight passed. Starting whole-chip erase.", flush=True)
            erase_and_check(dev)
            print("Full blank check passed. Starting programming.", flush=True)
            xtw.exchange(dev, 0x39, xtw.PROFILE)
            program(dev, after, target_digest)
            compare(read_checked(dev), after, "Post-write")
    with xtw.programmer() as dev:
        compare(read_checked(dev), after, "Independent readback")
    print("Verified twice, byte for byte. SHA-256", target_digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("audit","check","install","restore"), nargs="?", default="audit")
    parser.add_argument("--candidate", type=Path, help="image beside its original build manifest")
    parser.add_argument("--source", type=Path, help="previous ordinary dashboard image, defaults to stock")
    parser.add_argument("--uart", action="store_true", help="use the UART build and verify it against base.bin")
    parser.add_argument("--confirm", help="full target SHA-256 for writing an explicit candidate")
    parser.add_argument("--erase-offboard-original", action="store_true")
    args = parser.parse_args()
    if args.erase_offboard_original != (args.action in ("install","restore")):
        parser.error("An explicit erase selection is required only for install or restore.")
    try:
        run(args.action, candidate=args.candidate, source=args.source, uart=args.uart, confirm=args.confirm)
    except (OSError,ValueError,RuntimeError,lzma.LZMAError,xtw.usb.core.USBError) as e:
        sys.exit(f"Stopped. {e}")
