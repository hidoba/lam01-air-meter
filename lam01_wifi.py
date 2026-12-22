"""Client and one-time private provisioning for the isolated LAM01 Wi-Fi programmer."""
import argparse
import json
from pathlib import Path
import os
import secrets
import socket
import ssl

from lam01_update import ROOT, ORDER, FULL_ORDER, SIZE, changes, sector, sha


PRIVATE = ROOT / 'wifi/.private'
KEY = PRIVATE / 'credentials.json'
ADDRESS = ('192.168.4.1', 7443)


def provision(network=None):
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if not KEY.exists():
        with KEY.open('x') as out:
            json.dump(dict(ssid='LAM01-' + secrets.token_hex(4),
                           password=secrets.token_urlsafe(21), psk=secrets.token_hex(32)), out)
    data = json.loads(KEY.read_text())
    key = bytes.fromhex(data['psk'])
    if len(key) != 32:
        raise ValueError('Expected 32-byte PSK')
    station = network is not None
    if station:
        settings = json.loads(network.read_text())
        data['ssid'],data['password'] = settings['ssid'],settings['password']
    fields = [data['ssid'], data['password']]
    if station:
        fields.append(settings.get('tz', 'UTC0'))
    if any(not isinstance(value, str) or '\0' in value for value in fields):
        raise ValueError('Wi-Fi settings must be strings without embedded NULs')
    if (not 1 <= len(data['ssid'].encode('utf-8')) <= 32 or
            not 8 <= len(data['password'].encode('utf-8')) <= 63):
        raise ValueError('Invalid Wi-Fi network or password length')
    def string(name, value):
        encoded = ''.join(f'\\x{b:02x}' for b in value.encode('utf-8'))
        return f'static const char {name}[] = "{encoded}";'
    with (PRIVATE / 'credentials.h').open('w') as header:
        print(string('SSID',data['ssid']),file=header)
        print(string('PASSWORD',data['password']),file=header)
        print('static const bool JOIN_NETWORK = '+str(station).lower()+';',file=header)
        print('static const uint8_t PSK[] = {' + ','.join(map(str, key)) + '};', file=header)
    clock=ROOT/'dashboard/clock/.private'
    if station:
        clock.mkdir(mode=0o700,exist_ok=True)
        with (clock/'clock-network.h').open('w') as header:
            print(string('CLOCK_SSID',data['ssid']),file=header)
            print(string('CLOCK_PASSWORD',data['password']),file=header)
            print(string('CLOCK_TIMEZONE',settings.get('tz','UTC0')),file=header)
    else:
        (clock/'clock-network.h').unlink(missing_ok=True)
    print('Local TLS credentials prepared for', 'station mode' if station else 'service access point')


def context(psk):
    if len(psk) != 32 or not getattr(ssl, 'HAS_PSK', False):
        raise RuntimeError('Requires Python 3.13+ with TLS-PSK and a 32-byte key')
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # Mutual PSK authentication, no certificates.
    ctx.set_ciphers('PSK-AES128-GCM-SHA256')
    ctx.set_psk_client_callback(lambda hint: ('lam01', psk))
    return ctx


class Wireless:
    label = 'wifi'

    def __init__(self, host=None):
        self.address = (host, ADDRESS[1]) if host else ADDRESS

    def __enter__(self):
        cfg = json.loads(KEY.read_text())
        ctx = context(bytes.fromhex(cfg['psk']))
        with socket.create_connection(self.address, timeout=10) as raw:
            self.link = ctx.wrap_socket(raw)
        self.link.settimeout(180)
        try:
            self.identify()
            return self
        except BaseException:
            self.link.close()
            raise

    def __exit__(self, *_):
        self.link.close()

    def receive(self, length):
        buf = bytearray()
        while len(buf) < length:
            chunk = self.link.recv(min(length-len(buf), 65536))
            if not chunk:
                raise RuntimeError('Service connection closed. If programming started, keep power on and check locally')
            buf.extend(chunk)
        return bytes(buf)

    def identify(self):
        self.link.sendall(b'I')
        reply = self.receive(9)
        if reply[:8] != b'LAM01\xc8\x40\x17' or reply[8] not in (0, 1):
            raise RuntimeError('Unexpected Wi-Fi programmer or flash ID')
        self.armed = bool(reply[8])
        print('Authenticated ESP32, GD25Q64C', 'write jumper fitted' if self.armed else 'read only', flush=True)

    def read(self, address, length):
        if address or length != SIZE:
            raise ValueError('Only full snapshots supported')
        self.link.sendall(b'R')
        return self.receive(SIZE)

    def program(self, source, target, addresses):
        if not self.armed or addresses != changes(source, target):
            raise RuntimeError('Write jumper absent or unexpected change list')
        full = any(a not in ORDER for a in addresses)
        order = FULL_ORDER if full else ORDER
        print(f'Staging {len(order)} sectors on the ESP32.', flush=True)
        self.link.sendall((b'A' if full else b'P') + bytes.fromhex(sha(source) + sha(target)))
        for a in order:
            self.link.sendall(sector(target, a))
        if self.receive(1) != b'S':
            raise RuntimeError('ESP32 rejected the staged update')
        # Separate commit. A disconnect before this byte leaves the chip intact.
        # The service replies only after erase, 16 pages per sector and
        # verification. Each flash operation may wait up to three seconds.
        timeout = self.link.gettimeout()
        self.link.settimeout(180 + 17 * 3 * len(addresses))
        print('Committing. Keep programmer power on and the LAM01 off until verified.', flush=True)
        try:
            self.link.sendall(b'C')
            result = self.receive(1)
        except (OSError, RuntimeError, KeyboardInterrupt) as exc:
            raise RuntimeError('Programming status unknown. Keep programmer power on and the LAM01 off. '
                               'Wait for completion and verify locally before retrying.') from exc
        self.link.settimeout(timeout)
        if result != b'V':
            raise RuntimeError('ESP32 failed to verify. Keep the LAM01 off and perform a fresh check')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show-wifi', action='store_true', help='display AP name and passphrase locally')
    parser.add_argument('--network', type=Path, help='ignored local JSON file with ssid and password')
    args=parser.parse_args()
    if args.show_wifi:
        settings = json.loads(KEY.read_text())
        print('Network', settings['ssid'])
        print('Passphrase', settings['password'])
    else:
        provision(args.network)
