"""Simulated sunxi-fel commands and real LAM01 files. No USB or serial I/O."""
import io
import errno
import lzma
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import lam01_update as up
import lam01_fel as fel
import fel_trigger


class FakeFEL(fel.Fel):
    version = 'AWUSBFEX soc=00001663(F1C100s) 00000001 ver=0001'
    id_line = 'Manufacturer: Unknown (C8h), model: 40h, size: 8388608 bytes.'

    def __init__(self, flash):
        self.flash = bytearray(flash)
        self.writes = []
        self.reads = 0
        self.fail_read = self.fail_write = 0

    def run(self, cmd, *args):
        if cmd == 'ver':
            return self.version
        if cmd == 'spiflash-info':
            return self.id_line
        addr = int(args[0], 16)
        file = Path(args[-1])
        if cmd == 'spiflash-read':
            self.reads += 1
            buf = self.flash[addr:addr+int(args[1], 16)]
            if self.reads == self.fail_read:
                buf[-1] ^= 1
            file.write_bytes(buf)
        elif cmd == 'spiflash-write':
            self.writes.append(addr)
            self.flash[addr:addr+up.SECTOR] = file.read_bytes()
            if len(self.writes) == self.fail_write:
                self.flash[addr] ^= 1
        else:
            raise AssertionError(cmd)


class Updates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = up.factory()
        cls.target = up.DEFAULT.read_bytes()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.enterContext(patch('lam01_fel.BACKUPS', self.folder))
        self.enterContext(patch('sys.stdout', new=io.StringIO()))
        self.dev = FakeFEL(self.stock)

    def test_no_fixture_fallback(self):
        missing = self.folder / "AIR-METER-gd25q64c.bin"
        for command in ("plan", "apply"):
            with (patch.object(up, "V1", missing),
                  patch("sys.argv", ["lam01_update", command]),
                  self.assertRaises(FileNotFoundError) as caught):
                up.main()
            self.assertEqual(caught.exception.filename, str(missing))

    def test_low_disk_before_write(self):
        full = OSError(errno.ENOSPC, "Disk full")
        for operation, outcomes in (("fsync", [None]*(len(up.ORDER)-1)+[full]),
                                    ("posix_fallocate", [full])):
            with (self.subTest(operation=operation),
                  patch.object(fel.os, operation, side_effect=outcomes),
                  self.assertRaises(OSError) as exc):
                self.dev.program(self.stock, self.target, list(up.ORDER))
            self.assertEqual(exc.exception.errno, errno.ENOSPC)
            self.assertFalse(self.dev.writes)

    def test_round_trip(self):
        self.assertEqual(up.changes(self.stock, self.target), list(up.ORDER))
        up.update(self.dev, self.folder, self.stock, self.target)
        self.assertEqual(self.dev.writes, list(up.ORDER))
        self.assertEqual(self.dev.flash, self.target)
        for letter in 'ab':
            self.assertEqual((self.folder/f'current-{letter}.bin').read_bytes(), self.stock)
        folder = self.folder/'restore'
        folder.mkdir()
        up.update(self.dev, folder, self.target, self.stock)
        self.assertEqual(self.dev.flash, self.stock)

    def test_bad_image(self):
        for offset in (0x6000, up.HEADER, up.LENGTH+3, up.START, up.START+6, up.END-1, up.LIMIT-1):
            with self.subTest(offset=offset):
                bad = bytearray(self.target)
                bad[offset] ^= 255
                with self.assertRaises((ValueError, lzma.LZMAError)):
                    up.validate(bad, self.stock)

    def test_wrong_chip(self):
        self.dev.id_line = self.dev.id_line.replace('C8h', 'EFh')
        with self.assertRaisesRegex(RuntimeError, 'C8 40 17'):
            up.update(self.dev, self.folder, self.stock, self.target)
        self.assertFalse(self.dev.writes)

    def test_usb_selection_and_soc(self):
        with self.assertRaises(RuntimeError):
            fel.select_usb(self.folder)
        for n in (1, 2):
            port = self.folder/str(n)
            port.mkdir()
            for item, value in dict(idVendor='1f3a', idProduct='efe8', busnum='2', devnum=str(n)).items():
                (port/item).write_text(value+'\n')
            if n == 1:
                self.assertEqual(fel.select_usb(self.folder), '2:1')
        with self.assertRaises(RuntimeError):
            fel.select_usb(self.folder)
        self.dev.version = 'AWUSBFEX soc=00001680(H3) '
        with (patch.object(fel, 'TOOL', Path(__file__)),
              patch.object(fel, 'TOOL_SHA', up.sha(Path(__file__).read_bytes())),
              patch.object(fel, 'BACKUPS', self.folder),
              patch.object(fel, 'select_usb', return_value='2:1'),
              self.assertRaisesRegex(RuntimeError, 'ROM')):
            with self.dev:
                self.fail('accepted different chip')

    def test_unstable(self):
        self.dev.fail_read = 2
        with self.assertRaisesRegex(RuntimeError, 'reads differ'):
            up.update(self.dev, self.folder, self.stock, self.target)
        self.assertFalse(self.dev.writes)

    def test_source_mismatch(self):
        self.dev.flash[0] ^= 1
        with self.assertRaisesRegex(RuntimeError, 'expected source'):
            up.update(self.dev, self.folder, self.stock, self.target)
        self.assertFalse(self.dev.writes)

    def test_readback_and_repair(self):
        self.dev.fail_write = 3
        with self.assertRaisesRegex(RuntimeError, 'Sector readback'):
            up.update(self.dev, self.folder, self.stock, self.target)
        self.assertEqual(self.dev.writes, list(up.ORDER[:3]))
        folder = self.folder/'repair'
        folder.mkdir()
        up.update(self.dev, folder, bytes(self.dev.flash), self.stock, repair=True)
        self.assertEqual(self.dev.flash, self.stock)
        bad = bytearray(self.stock)
        bad[up.HEADER-1] ^= 1
        with self.assertRaises(ValueError):
            up.validate(bad, self.stock, damaged=True)

    def test_whole_readback(self):
        self.dev.fail_read = 2 + 2 * len(up.ORDER) + 1
        with self.assertRaisesRegex(RuntimeError, 'Full readback'):
            up.update(self.dev, self.folder, self.stock, self.target)

    def test_fail_closed(self):
        with patch('sys.argv', ['lam01_update.py', 'apply']), patch.object(fel, 'Fel') as dev:
            with self.assertRaisesRegex(ValueError, 'confirm'):
                up.main()
            dev.assert_not_called()

    def test_trigger(self):
        port = Mock()
        port.write.return_value = 1
        with patch.object(fel_trigger.time, 'sleep'):
            fel_trigger.send(port)
        self.assertEqual([c.args for c in port.write.call_args_list], [(b'2',)] * 200)
