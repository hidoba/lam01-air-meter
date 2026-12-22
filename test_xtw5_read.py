"""Offline checks for xtw5_read. No USB device is opened."""

from contextlib import nullcontext
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import xtw5_read as xtw


class FakeProgrammer:
    def __init__(self, chip_id="25c84017", change=False, flat=False):
        self.chip_id = chip_id
        self.change = change
        self.flat = flat
        self.commands = []
        self.pending = b""

    def write(self, ep, packet, timeout):
        assert ep == 2 and not self.pending
        assert xtw.crc(packet[1:-2]) == int.from_bytes(packet[-2:], "big")
        op, body = packet[1], packet[6:-2]
        self.commands.append(op)
        if op == 0x31:
            chip_id = self.chip_id if 0x39 in self.commands else "25ff1616"
            self.pending = bytes.fromhex("023100010006" + chip_id + "00ff0000") if chip_id else xtw.ACK
        elif op == 0x39:
            assert body.hex() == "01000000010000800000"
            self.pending = xtw.ACK
        elif op == 0x20:
            assert body in (b"\x00\x01", b"\x00\x00")
            self.pending = xtw.ACK
        elif op == 0x34:
            socket, kind, addr, size, length = struct.unpack(">BBIIH", body)
            assert (socket, kind, size, length) == (0, 1, 8388608, 4096)
            assert addr == (self.commands.count(0x34) - 1) * length
            value = addr + int(self.change and addr == 8192)
            self.pending = bytes(length) if self.flat else value.to_bytes(4, "big") * (length // 4)
        else:
            raise AssertionError(f"Unexpected opcode {op}")
        return len(packet)

    def read(self, ep, n, timeout):
        assert ep == 0x81 and self.pending
        n = min(n, 1024)
        part, self.pending = self.pending[:n], self.pending[n:]
        return part


class TestRead(unittest.TestCase):
    def test_reference_frames(self):
        self.assertEqual(xtw.request(0x10).hex(), "02100001000003b4")
        self.assertEqual(xtw.request(0x12).hex(), "021200010000c3cd")
        for op in (0x32, 0x35, 0x3a):
            with self.assertRaises(ValueError):
                xtw.request(op)

    def test_cold_id(self):
        dev = FakeProgrammer()
        xtw.identify(dev)
        self.assertEqual(dev.commands, [0x39, 0x31, 0x31])

    def test_wrong_chip(self):
        dev = FakeProgrammer("25ffffff")
        with self.assertRaises(RuntimeError):
            xtw.read_image(dev)
        self.assertEqual(dev.commands, [0x39, 0x31])

    def test_empty_detection_ack(self):
        dev = FakeProgrammer(chip_id=None)
        with self.assertRaisesRegex(RuntimeError, "empty acknowledgement"):
            xtw.read_image(dev)
        self.assertEqual(dev.commands, [0x39, 0x31])

    def test_blank(self):
        with patch("builtins.print"), patch("time.sleep", lambda _: None), self.assertRaisesRegex(RuntimeError, "repetitive"):
            xtw.read_image(FakeProgrammer(flat=True))

    def test_backup(self):
        for changed in (False, True):
            with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"), patch(
                "time.sleep", lambda _: None
            ), patch.object(xtw, "programmer", side_effect=[
                nullcontext(FakeProgrammer()), nullcontext(FakeProgrammer(change=changed))
            ]):
                out = Path(tmp) / "backup"
                if changed:
                    with self.assertRaisesRegex(RuntimeError, "differ"):
                        xtw.backup(out)
                else:
                    xtw.backup(out)
                self.assertEqual([p.stat().st_size for p in out.glob("*.bin")], [xtw.SIZE] * 2)
                with self.assertRaises(FileExistsError):
                    xtw.backup(out)


if __name__ == "__main__":
    unittest.main()
