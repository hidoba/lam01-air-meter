"""USB FEL transport for lam01_update. Requires the locally unpacked sunxi-tools."""
import fcntl
import os
import re
from pathlib import Path
import subprocess
import tempfile

from lam01_update import BACKUPS, ROOT, SECTOR, SIZE, changes, sector, sha


TOOL = ROOT / '.tools/fel/usr/bin/sunxi-fel'
TOOL_SHA = '9f0b856f056eaa9e7b5ea686718b981796e480c5a7bc1842e66a5445c2a6a15c'


def select_usb(devices=Path('/sys/bus/usb/devices')):
    candidates = []
    for path in devices.iterdir():
        try:
            if ((path / 'idVendor').read_text().strip() == '1f3a'
                    and (path / 'idProduct').read_text().strip() == 'efe8'):
                bus = int((path / 'busnum').read_text())
                number = int((path / 'devnum').read_text())
                candidates.append(f'{bus}:{number}')
        except FileNotFoundError:
            continue
    if len(candidates) != 1:
        raise RuntimeError(f'Expected exactly one 1f3a:efe8 FEL device, found {len(candidates)}')
    return candidates[0]


class Fel:
    label = 'fel'

    def __enter__(self):
        if sha(TOOL.read_bytes()) != TOOL_SHA:
            raise RuntimeError('Unexpected local sunxi-fel binary')
        self.lock = (BACKUPS / '.fel.lock').open('a')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.usb = select_usb()
            self.version = self.run('ver').strip()
            print('USB', self.usb, self.version, flush=True)
            if not re.search(r'^AWUSBFEX soc=00001663\(F1C100s\)\s', self.version):
                raise RuntimeError('Unrecognized Allwinner ROM. No SPI access attempted')
            return self
        except BaseException:
            self.lock.close()
            raise

    def __exit__(self, *_):
        self.lock.close()

    def run(self, *args):
        if select_usb() != self.usb:
            raise RuntimeError('USB address changed')
        try:
            result = subprocess.run([TOOL, '-d', self.usb, *args], capture_output=True,
                                    text=True, timeout=300, check=True)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f'{args[0]} failed. {e.stderr.strip()} {e.stdout.strip()}') from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f'{args[0]} timed out. Check the device before retrying') from e
        if result.stderr.strip():
            raise RuntimeError(result.stderr.strip())
        return result.stdout

    def identify(self):
        info = self.run('spiflash-info').strip()
        print(info, flush=True)
        if not re.fullmatch(r'Manufacturer: [^\n]+ \(C8h\), model: 40h, size: 8388608 bytes\.', info):
            raise RuntimeError('Expected C8 40 17 (8 MiB GD25Q64C)')

    def read(self, address, length):
        if not 0 <= address < address + length <= SIZE:
            raise ValueError('Invalid read range')
        with tempfile.TemporaryDirectory(dir=BACKUPS) as tmp:
            out = Path(tmp) / 'read.bin'
            self.run('spiflash-read', hex(address), hex(length), out)
            data = out.read_bytes()
        if len(data) != length:
            raise RuntimeError(f'Short read at {address:#x}')
        return data

    def program(self, source, target, addresses):
        if addresses != changes(source, target):
            raise ValueError('Unexpected sector set or order')
        if self.run('ver').strip() != self.version:
            raise RuntimeError('FEL device changed')
        self.identify()
        with tempfile.TemporaryDirectory(dir=BACKUPS) as tmp:
            files = {}
            for address in addresses:
                path = Path(tmp) / f'{address:06x}.bin'
                data = sector(target, address)
                with path.open('xb') as f:
                    if f.write(data) != SECTOR:
                        raise OSError("Short FEL staging write")
                    f.flush()
                    os.fsync(f.fileno())
                files[address] = path
            # Prove room for a full read even while every sector file is
            # present. Release that space for sunxi-fel's temporary reads.
            with tempfile.TemporaryFile(dir=tmp) as reserve:
                os.posix_fallocate(reserve.fileno(), 0, SIZE)
            for address in addresses:
                if self.read(address, SECTOR) != sector(source, address):
                    raise RuntimeError(f'Flash changed at {address:#x} before programming')
                buf = sector(target, address)
                file = files[address]
                if file.read_bytes() != buf:
                    raise RuntimeError(f'Staged sector changed at {address:#x}')
                print(f'Programming {address:#08x}', flush=True)
                self.run('spiflash-write', hex(address), file)
                if self.read(address, SECTOR) != buf:
                    raise RuntimeError(f'Sector readback failed at {address:#x}. Stop and inspect')
