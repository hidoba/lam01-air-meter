#!/usr/bin/env python3
"""Provision a LAM01 using a Linux computer on the desired 2.4 GHz Wi-Fi."""

import argparse
import fcntl
import getpass
import hashlib
import io
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.request
import warnings
import zipfile
from pathlib import Path

SDK = (
    "https://maven.aliyun.com/repository/jcenter/com/ibroadlink/"
    "BLLetCoreAndroid/2.14.10/BLLetCoreAndroid-2.14.10.aar"
)
SHA = "f85457698d080a5e5f3917c340b4456dcfc8680155ef325d903ad17902f43eec"


def library(archive):
    if archive:
        data = archive.read_bytes()
    else:
        print("Downloading the BroadLink SDK into memory for this session...")
        with urllib.request.urlopen(SDK, timeout=30) as response:
            data = response.read(3_000_000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Unexpected BroadLink SDK archive. Nothing sent.")
    with zipfile.ZipFile(io.BytesIO(data)) as sdk:
        return sdk.read("jni/x86_64/libNetworkAPI.so")


def iw(*args):
    return subprocess.check_output(["iw", "dev", *args], timeout=4)


def link(device):
    data = iw(device, "link")
    name = re.search(rb"^\s*SSID: ([^\r\n]+)$", data, re.MULTILINE)
    freq = re.search(rb"^\s*freq: (\d+)", data, re.MULTILINE)
    if not name or not freq or not 2400 < int(freq[1]) < 2500:
        return None
    if (
        not 1 <= len(name[1]) <= 32
        or b"\\" in name[1]
        or not name[1].isascii()
        or not name[1].decode().isprintable()
    ):
        raise ValueError("This tool needs a printable ASCII SSID without escapes.")
    return name[1], data.splitlines()[0], int(freq[1])


def select(device):
    names = re.findall(r"^\s*Interface (\S+)", iw().decode(), re.MULTILINE)
    choices = [(d, x) for d in names if (not device or d == device) and (x := link(d))]
    if len(choices) != 1:
        raise ValueError(
            "Connect to the desired 2.4 GHz Wi-Fi. Select one adapter with --interface NAME."
        )
    return choices[0]


def send(device, original, schedule):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, device.encode() + b"\0")
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        addr = fcntl.ioctl(sock, 0x8915, struct.pack("256s", device.encode()))[20:24]
        sock.bind((socket.inet_ntoa(addr), 0))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, addr)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
        print("Sending for up to 60 seconds. Press Ctrl-C as soon as the meter joins.")
        start = time.monotonic()
        for us, dest, payload in schedule:
            if (
                dest not in ("224.0.0.251", "255.255.255.255")
                or not 1 <= len(payload) <= 1500
                or any(payload)
            ):
                raise ValueError("Unexpected packet. Stopping.")
            time.sleep(max(0, start + us / 1e6 - time.monotonic()))
            # Recheck after the scheduled delay and before each datagram.
            if link(device) != original:
                raise ValueError("Wi-Fi changed. Stopping.")
            if time.monotonic() - start >= 60:
                break
            sock.sendto(payload, (dest, 15000))
    print("Sending finished. Check the meter and your router for the result.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interface", help="wireless interface, for example wlan0")
    parser.add_argument(
        "--sdk", type=Path, help="local BLLetCoreAndroid 2.14.10 AAR instead of a download"
    )
    parser.add_argument(
        "--test", action="store_true", help="test the encoder with dummy data and no radio traffic"
    )
    args = parser.parse_args()
    from broadlink_encoder import config

    image = library(args.sdk)
    if args.test:
        schedule = config(image, b"LAM01-lab", b"Example-only1")
        if not schedule or schedule[-1][0] < 1_000_000:
            raise ValueError("Incomplete encoder output")
        print("Encoder passed. No Wi-Fi setup packets sent.")
        return
    if not sys.stdin.isatty():
        raise ValueError("Run interactively in a terminal.")
    device, original = select(args.interface)
    print(f"Using {original[0].decode()!r} on {device} at {original[2]} MHz.")
    print(
        "Nearby SmartConfig receivers can learn the Wi-Fi password. Use only in a trusted location."
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("Wi-Fi password (8 to 32 bytes): ").encode()
    schedule = config(image, original[0], password, 60)
    print(
        "On the meter open the Wi-Fi icon, choose Set up Wi-Fi or Change Wi-Fi, then Start listening."
    )
    print("Wait until the meter is in setup. This can replace the existing Wi-Fi settings.")
    if input("Type SEND to accept the exposure and transmit to listening devices: ") == "SEND":
        send(device, original, schedule)
    else:
        print("Cancelled without sending.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(130)
    except getpass.GetPassWarning:
        sys.exit("Cannot hide password input. Use an interactive terminal.")
    except ImportError:
        sys.exit("Install the Python dependency with python3 -m pip install unicorn==2.1.4")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, EOFError) as exc:
        sys.exit(str(exc))
