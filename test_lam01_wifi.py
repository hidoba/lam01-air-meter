"""Client and actual service engine over a local TLS socket pair. No network or board."""
from contextlib import contextmanager, redirect_stdout
import io
import json
from unittest.mock import Mock, patch
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import unittest

import lam01_update as up
import lam01_wifi as wifi


class Provisioning(unittest.TestCase):
    def test_return_to_ap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root / 'wifi/.private'
            private.parent.mkdir()
            network = root / 'settings.json'
            network.write_text(json.dumps(dict(ssid='example', password='test-only')))
            clock = root / 'dashboard/clock/.private/clock-network.h'
            clock.parent.parent.mkdir(parents=True)
            with patch.multiple(wifi, ROOT=root, PRIVATE=private, KEY=private/'credentials.json'):
                wifi.provision(network)
                self.assertTrue(clock.exists())
                header = private/'credentials.h'
                before = header.read_bytes(), clock.read_bytes()
                for name in ('ssid','password','tz'):
                    options = dict(ssid='example', password='test-only')
                    options[name] = 'test\0extra'
                    network.write_text(json.dumps(options))
                    with self.assertRaisesRegex(ValueError, 'NUL'):
                        wifi.provision(network)
                    self.assertEqual((header.read_bytes(), clock.read_bytes()), before)
                wifi.provision()
                self.assertFalse(clock.exists())
                self.assertIn('JOIN_NETWORK = false', (private/'credentials.h').read_text())


class TestService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.exe = Path(tmp.name)/'sim'
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O2',
                        up.ROOT/'wifi/sim.cpp', '-lssl', '-lcrypto', '-o', cls.exe], check=True)
        cls.stock = up.factory()
        cls.target = up.DEFAULT.read_bytes()
        cls.packet = (b'P'+bytes.fromhex(up.sha(cls.stock)+up.sha(cls.target))
                      + b''.join(up.sector(cls.target, i) for i in up.ORDER))

    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))

    @contextmanager
    def service(self, mode='ok', key=b'B'*32):
        with self.pair() as (raw, peer):
            with subprocess.Popen([self.exe, str(peer.fileno()), up.BACKUPS/'gd25q64c-a.bin', mode],
                                  pass_fds=[peer.fileno()], stdout=subprocess.PIPE) as sim:
                peer.close()
                raw.settimeout(10)
                try:
                    with wifi.context(key).wrap_socket(raw) as link:
                        device = wifi.Wireless()
                        device.link = link
                        device.identify()
                        yield device
                finally:
                    raw.close()
                    try:
                        result, _ = sim.communicate(timeout=10)
                    except subprocess.TimeoutExpired:
                        sim.kill()
                        sim.wait()
                        raise
                    self.assertEqual(sim.returncode, 0)
                    *seq, self.digest = result.decode().split()
                    self.erased = [int(x, 16) for x in seq]

    @contextmanager
    def pair(self):
        a,b = socket.socketpair()
        with a, b:
            yield a,b

    def snapshot(self, dev):
        for _ in range(2):
            self.assertEqual(dev.read(0, up.SIZE), self.stock)

    def test_roundtrip(self):
        with self.service() as dev, tempfile.TemporaryDirectory() as tmp:
            up.update(dev, Path(tmp), self.stock, self.target)
        self.assertEqual(self.digest, up.sha(self.target))
        self.assertEqual(self.erased, list(up.ORDER))

    def test_artwork_update(self):
        target = up.V1.read_bytes()
        up.validate(target, self.stock)
        addresses=up.changes(self.stock,target)
        self.assertIn(up.ART_START,addresses)
        with self.service() as dev, tempfile.TemporaryDirectory() as tmp:
            up.update(dev, Path(tmp), self.stock, target)
        self.assertEqual(self.digest,up.sha(target))
        self.assertEqual(self.erased,addresses)

    def test_slow_commit(self):
        target = up.V1.read_bytes()
        addresses = up.changes(self.stock, target)
        for result in (TimeoutError(), ConnectionResetError(), b'', b'V'):
            dev = wifi.Wireless()
            dev.armed = True
            dev.link = Mock()
            dev.link.gettimeout.return_value = 180
            dev.link.recv.side_effect = [b'S', result]
            if result == b'V':
                dev.program(self.stock, target, addresses)
                dev.link.settimeout.assert_called_with(180)
            else:
                with self.assertRaisesRegex(RuntimeError,'Keep programmer power on'):
                    dev.program(self.stock, target, addresses)
            self.assertGreater(dev.link.settimeout.call_args_list[0].args[0], 51*len(addresses))
            dev.link.sendall.assert_called_with(b'C')

    def test_staged_corruption(self):
        target = up.V1.read_bytes()
        with self.service('staged-corrupt') as dev:
            self.snapshot(dev)
            with self.assertRaisesRegex(RuntimeError,'failed to verify'):
                dev.program(self.stock, target, up.changes(self.stock,target))
        self.assertEqual(self.digest,up.FACTORY)
        self.assertFalse(self.erased)

    def test_abort(self):
        for case in ('short', 'bad-target', 'wrong-source', 'no-commit', 'locked', 'no-reads'):
            with self.subTest(case=case), self.service(case) as dev:
                if case != 'no-reads':
                    self.snapshot(dev)
                if case in ('locked', 'no-reads'):
                    dev.link.sendall(b'P')
                    self.assertEqual(dev.link.recv(1), b'')
                elif case == 'short':
                    dev.link.sendall(self.packet[:32000])
                elif case in ('bad-target', 'wrong-source'):
                    bad = bytearray(self.packet)
                    bad[-1 if case == 'bad-target' else 1] ^= 1
                    dev.link.sendall(bad)
                    self.assertEqual(dev.receive(1), b'E')
                else:
                    dev.link.sendall(self.packet)
                    self.assertEqual(dev.receive(1), b'S')
            self.assertEqual(self.digest, up.FACTORY)
            self.assertFalse(self.erased)

    def test_disconnect_after_commit(self):
        with self.service() as dev:
            self.snapshot(dev)
            dev.link.sendall(self.packet)
            self.assertEqual(dev.receive(1), b'S')
            dev.link.sendall(b'C')
        self.assertEqual(self.digest, up.sha(self.target))

    def test_verify_failure(self):
        with self.service('corrupt') as dev:
            self.snapshot(dev)
            with self.assertRaisesRegex(RuntimeError,'failed to verify'):
                dev.program(self.stock, self.target, list(up.ORDER))
        self.assertEqual(self.erased, list(up.ORDER[:2]))

    def test_wrong_psk(self):
        with self.assertRaises(ssl.SSLError), self.service(key=b'C'*32):
            self.fail('accepted wrong PSK')
        self.assertFalse(self.erased)
