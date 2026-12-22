#!/usr/bin/env python3
"""Query this MuseLab NanoDAP only. No target connect, SWD or reset commands.

https://arm-software.github.io/CMSIS-DAP/latest/group__DAP__Info.html
https://docs.kernel.org/hid/hidraw.html
"""
import os
from pathlib import Path
import select
import sys


def find_probe():
    matches = []
    for node in Path('/sys/class/hidraw').glob('hidraw*'):
        parents = node.resolve().parents
        if not any((d / 'interface').is_file() and
                   (d / 'interface').read_text().strip() == 'CMSIS-DAP-v1-MuseLab'
                   for d in parents):
            continue
        for parent in parents:
            if (parent / 'idVendor').is_file():
                ids = tuple((parent / field).read_text().strip()
                            for field in ('idVendor', 'idProduct'))
                if ids == ('0d28', '0204'):
                    matches.append(Path('/dev') / node.name)
                break
    if len(matches) != 1:
        raise RuntimeError(f'Expected one MuseLab CMSIS-DAP v1 probe, found {len(matches)}')
    return matches[0]


def info(fd, field):
    if field not in (0x04, 0xF0):
        raise ValueError('Only DAP_Info version and capability queries are supported')
    # Unnumbered HID report, command DAP_Info (0), field ID, zero padding.
    report = bytes((0, 0, field)) + bytes(62)
    if os.write(fd, report) != len(report):
        raise OSError('Incomplete HID request')
    if not select.select([fd], [], [], 2)[0]:
        raise TimeoutError('No DAP_Info reply')
    reply = os.read(fd, 64)
    if len(reply) < 2 or reply[0] != 0 or reply[1] > len(reply) - 2:
        raise RuntimeError('Invalid DAP_Info reply')
    return reply[2:2 + reply[1]]


def main():
    node = find_probe()
    print(f'MuseLab CMSIS-DAP v1, 0d28:0204, {node}', flush=True)
    fd = os.open(node, os.O_RDWR | os.O_NONBLOCK)
    try:
        caps = info(fd, 0xF0)
        if len(caps) not in (1, 2):
            raise RuntimeError('Invalid CMSIS-DAP capability length')
        print(f'Capabilities {caps.hex(" ")}: SWD={bool(caps[0] & 1)}, JTAG={bool(caps[0] & 2)}')
        print('DAP_Info version:', repr(info(fd, 0x04).rstrip(b'\x00')))
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
