"""Offline-only emulation of BroadLink BLLetCoreAndroid 2.14.10 SmartConfig 2.
No guest access to host sockets, syscalls, filesystem or logs.
"""

import hashlib
import secrets
import struct

from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64, Uc
from unicorn.x86_const import (
    UC_X86_REG_FS_BASE,
    UC_X86_REG_RAX,
    UC_X86_REG_RCX,
    UC_X86_REG_RDI,
    UC_X86_REG_RDX,
    UC_X86_REG_RIP,
    UC_X86_REG_RSI,
    UC_X86_REG_RSP,
)


def config(image, ssid, password, seconds=4):
    """Run the pinned vendor encoder in memory and return its UDP schedule."""
    if (
        hashlib.sha256(image).hexdigest()
        != "1ae654273c3e6b36fe1b84799152627185e481992b37df4d0000396ac51b9cab"
    ):
        raise ValueError("Wrong BroadLink SDK version")
    if b"\0" in ssid + password or not (
        1 <= len(ssid) <= 32 and 8 <= len(password) <= 32 and 1 <= seconds <= 80
    ):
        raise ValueError("Unsupported configuration")
    u = Uc(UC_ARCH_X86, UC_MODE_64)
    u.mem_map(0x0, 0x160000)
    w, r = u.mem_write, u.mem_read
    # ELF load segments and two relocated SDK globals for the pinned x86-64 build.
    w(0, image[:0x147A88])
    w(0x1495A0, image[0x1485A0:0x155E30])

    def word(n):
        return struct.pack("<Q", n)

    w(0x14C690, word(0x156560))
    w(0x14C5B8, word(0x156570))
    u.mem_map(0x400000, 0x40000)
    u.reg_write(UC_X86_REG_FS_BASE, 0x410000)
    w(0x400000, ssid.ljust(33, b"\0") + password + b"\0")
    u.reg_write(UC_X86_REG_RDI, 0x400000)
    u.reg_write(UC_X86_REG_RSI, 0x401000)
    u.reg_write(UC_X86_REG_RDX, seconds)
    u.reg_write(UC_X86_REG_RSP, 0x43FFF8)
    w(0x43FFF8, word(0x404000))
    sent = []
    elapsed = 0

    def cstring(addr):
        return bytes(r(addr, 128)).split(b"\0", 1)[0]

    # Intercept library calls in the guest. The synthetic clock advances by
    # the requested datagram interval. No guest socket is ever opened.
    def io(c, pc, n, ctx):
        nonlocal elapsed
        a, b, d, e = [
            u.reg_read(k) for k in (UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RDX, UC_X86_REG_RCX)
        ]
        v = 0
        if pc in (0x19520, 0x19530):
            v = len(cstring(a))
        elif pc in (0x19310, 0x19650):
            if d > 4096:
                raise ValueError("SDK fill length")
            w(a, bytes([b & 255]) * d)
            v = a
        elif pc == 0x19340:
            v = 1700000000 + elapsed // 1000000
        elif pc == 0x1ACB0:
            w(a, word(1700000000 + elapsed // 1000000) + word(elapsed % 1000000))
        elif pc == 0x1B4C0:
            v = secrets.randbits(31)
        elif pc == 0x1B4D0:
            pass
        elif pc == 0x1AB50:
            v = -1
        elif pc == 0xDA4A0:
            v = 5
        elif pc in (0xDAB60, 0xDAF30):
            pass
        elif pc == 0xDB000:
            s = cstring(e)
            if s not in (b"224.0.0.251", b"255.255.255.255"):
                raise ValueError("SDK destination")
            w(a, s + b"\0")
            v = len(s)
        elif pc == 0xDA880:
            dest = cstring(a)
            if dest not in (b"224.0.0.251", b"255.255.255.255") or cstring(b) != b"15000":
                raise ValueError("SDK address")
            if not 0 < e <= 1500 or len(sent) >= 50000 or any(r(d, e)):
                raise ValueError("SDK payload")
            delay = struct.unpack("<I", r(0x156564, 4))[0]
            elapsed += delay
            sent.append((elapsed, dest.decode(), bytes(r(d, e))))
            v = e
        else:
            raise ValueError(f"Unhandled SDK import {pc:x}")
        sp = u.reg_read(UC_X86_REG_RSP)
        u.reg_write(UC_X86_REG_RAX, v & 0xFFFFFFFFFFFFFFFF)
        u.reg_write(UC_X86_REG_RSP, sp + 8)
        u.reg_write(UC_X86_REG_RIP, struct.unpack("<Q", r(sp, 8))[0])

    for p in (0xDA4A0, 0xDAB60, 0xDAF30, 0xDB000, 0xDA880):
        u.hook_add(UC_HOOK_CODE, io, begin=p, end=p)
    u.hook_add(UC_HOOK_CODE, io, begin=0x19200, end=0x1C500)
    try:
        u.emu_start(0xD7120, 0x404000, count=40000000, timeout=20000000)
    except Exception:
        print("stopped at", hex(u.reg_read(UC_X86_REG_RIP)), len(sent), "datagrams")
        raise
    if not sent or elapsed <= 0 or u.reg_read(UC_X86_REG_RIP) != 0x404000:
        raise RuntimeError(f"Incomplete SmartConfig run ({len(sent)} packets, {elapsed} us)")
    return sent
