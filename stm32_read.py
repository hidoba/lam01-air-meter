#!/usr/bin/env python3
"""Read the LAM01's unprotected STM32F071CBT6 using OpenOCD."""
import argparse
import hashlib
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / '.tools/openocd/usr'
OUT = ROOT / 'lam01-backup'
SERIAL = os.getenv('LAM01_DAP_SERIAL')
SIZE = 128 * 1024


def openocd():
    cmd = ['openocd']
    env = os.environ.copy()
    if (TOOLS / 'bin/openocd').is_file():
        cmd = [TOOLS / 'bin/openocd', '-s', TOOLS / 'share/openocd/scripts']
        env['LD_LIBRARY_PATH'] = str(TOOLS / 'lib/x86_64-linux-gnu')
    return cmd, env


def read_once(folder, backup):
    probes = []
    for path in Path('/sys/bus/usb/devices').glob('*/idVendor'):
        if path.read_text().strip() == '0d28' and path.with_name('idProduct').read_text().strip() == '0204':
            probes.append(path.with_name('serial').read_text().strip())
    if not SERIAL or probes != [SERIAL]:
        raise RuntimeError('Set LAM01_DAP_SERIAL and connect only the matching NanoDAP')
    action = 'lam01_backup' if backup else 'lam01_check'
    expected = 'LAM01_DUMP_OK' if backup else 'LAM01_CHECK_OK'
    with TemporaryDirectory(dir=folder) as temp:
        cmd, env = openocd()
        result = subprocess.run(
            [*cmd, '-f', ROOT / 'lam01-swd.cfg', '-c', f'init; {action}; shutdown'],
            cwd=temp, timeout=90, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(result.stdout, flush=True)
        if result.returncode or expected not in result.stdout.splitlines() or 'Error :' in result.stdout:
            raise RuntimeError('Incomplete SWD operation. Stopping.')
        if backup:
            data = (Path(temp) / 'stm32f071.bin').read_bytes()
            if len(data) != SIZE or len(set(data)) < 2:
                raise RuntimeError('Invalid flash data')
            print('Read SHA-256:', hashlib.sha256(data).hexdigest(), flush=True)
            return data


def publish(path, data):
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
        os.fchmod(f.fileno(), 0o400)
    if path.read_bytes() != data:
        raise RuntimeError(f'Disk verification failed for {path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup', action='store_true', help='Perform two verified reads. Default is status only.')
    args = parser.parse_args()
    os.umask(0o077)
    OUT.mkdir(exist_ok=True, mode=0o700)
    if not args.backup:
        read_once(OUT, False)
        return
    paths = [OUT / f'stm32f071-{s}.bin' for s in ('a', 'b')]
    manifest = OUT / 'STM32-SHA256SUMS'
    if any(os.path.lexists(p) for p in paths + [manifest]):
        raise FileExistsError('Refusing to overwrite an existing backup')
    a = read_once(OUT, True)
    b = read_once(OUT, True)
    if a != b:
        raise RuntimeError('Readbacks differ. No verified backup saved.')
    sp, reset = struct.unpack_from('<II', a)
    print(f'Initial SP=0x{sp:08x}, reset vector=0x{reset:08x}')
    for path, data in zip(paths, (a, b)):
        publish(path, data)
    digest = hashlib.sha256(a).hexdigest()
    publish(manifest, ''.join(f'{digest}  {p.name}\n' for p in paths).encode('ascii'))
    print(f'Verified two copies of {len(a)} bytes in {OUT}')


if __name__ == '__main__':
    main()
