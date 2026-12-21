"""Plan and verify display-only updates for this LAM01. Default is offline."""
import argparse
import hashlib
import lzma
import os
from pathlib import Path
import struct
import tempfile
from lam01_layout import ART_ENTRY, ART_START, ART_LIMIT, install_artwork

ROOT = Path(__file__).resolve().parent
BACKUPS = ROOT / 'lam01-backup'
DEFAULT = ROOT / 'dashboard/build/TEST-gd25q64c.bin'
V1 = ROOT / 'dashboard/build/AIR-METER-gd25q64c.bin'
FACTORY = '51b261688f317d71ceeb80621cfab8dc68c5476a7cda6cd817098c79b3ec3631'
SIZE = 0x800000
SECTOR = 0x1000
LENGTH = 0x24794
START, END = 0x1331A8, 0x143ADC
HEADER = 0x24000
PAYLOAD = 0x133000
LIMIT = 0x144000
ORDER = (*range(PAYLOAD, LIMIT, SECTOR), HEADER)
FULL_ORDER = (*range(ART_START, ART_LIMIT, SECTOR), 0x27000, *ORDER)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def factory():
    a, b = [(BACKUPS / f'gd25q64c-{suffix}.bin').read_bytes() for suffix in 'ab']
    if len(a) != SIZE or a != b or sha(a) != FACTORY:
        raise ValueError('Factory backup pair failed verification')
    return a


def validate(data, stock, *, damaged=False):
    if len(data) != SIZE:
        raise ValueError('Expected exactly 8 MiB')
    if data == stock:
        return
    if damaged:
        last = 0
        for address in sorted(FULL_ORDER):
            if data[last:address] != stock[last:address]:
                raise ValueError('Changes outside the dashboard sectors')
            last = address + SECTOR
        if data[last:] != stock[last:]:
            raise ValueError('Changes outside the dashboard sectors')
        return
    baseline = stock
    artwork_type = data[ART_START:ART_START+8]
    if artwork_type in (b'LAM01V1\0', b'LAM01V2\0'):
        n, = struct.unpack_from('<I',data,ART_ENTRY+4)
        fonts, frame = struct.unpack_from('<2I',data,ART_START+8)
        header, tiles = 16, 0
        if artwork_type == b'LAM01V2\0':
            header = 20
            tiles, = struct.unpack_from('<I',data,ART_START+16)
            if tiles != 100*142*2:
                raise ValueError('Invalid dashboard tile dimensions')
        if not header < n <= ART_LIMIT-ART_START or frame!=800*480*2 or n!=header+fonts+2*frame+tiles:
            raise ValueError('Invalid firmware resource length')
        baseline = bytearray(stock)
        install_artwork(baseline,data[ART_START:ART_START+n])
    if (data[:LENGTH] != baseline[:LENGTH] or data[LENGTH+4:START] != baseline[LENGTH+4:START]
            or data[END:] != baseline[END:]):
        raise ValueError('Changes outside the dashboard section or its validated resource')
    length, = struct.unpack_from('<I', data, LENGTH)
    if not 5 < length <= END - START or data[START:START+5] != bytes.fromhex('5d00800000'):
        raise ValueError('Invalid section length or LZMA header')
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        dict(id=lzma.FILTER_LZMA1, dict_size=32768, lc=3, lp=0, pb=2)])
    raw = decoder.decompress(data[START+5:START+length], max_length=0x38695)
    if len(raw) != 0x38694 or not decoder.eof or decoder.unused_data or any(data[START+length:END]):
        raise ValueError('Invalid LZMA size, end marker or padding')


def sector(data, address):
    if address not in FULL_ORDER or len(data) != SIZE:
        raise ValueError('Refusing access outside the dashboard sectors')
    return data[address:address+SECTOR]


def changes(source, target):
    return [a for a in FULL_ORDER if sector(source, a) != sector(target, a)]


def plan(args, stock):
    source = stock if args.source == 'factory' else Path(args.source).read_bytes()
    target = stock if args.target == 'factory' else Path(args.target).read_bytes()
    validate(source, stock, damaged=args.repair)
    validate(target, stock)
    if args.repair and (args.source == 'factory' or target != stock):
        raise ValueError('Repair requires an explicit damaged source and --target factory')
    if args.target != 'factory' and Path(args.target).resolve() in (DEFAULT,V1):
        output = Path(args.target).resolve()
        name = 'AIR-METER-SHA256SUMS' if output == V1 else 'TEST-SHA256SUMS'
        manifest = output.with_name(name).read_text().splitlines()
        if sha(target) + '  ' + output.name not in manifest:
            raise ValueError('Dashboard build failed its SHA256SUMS check')
    diff = changes(source, target)
    print('Expected current NOR', sha(source))
    print('Target SHA-256      ', sha(target))
    print(f'{len(diff)} sectors, {len(diff)*SECTOR:,} bytes in programming order')
    print(' '.join(f'{a:#08x}' for a in diff) or 'Already identical')
    if args.command == 'apply' and args.confirm != sha(target):
        raise ValueError('First run plan, inspect it and supply --confirm with the full target SHA-256')
    return source, target


def snapshot(device, directory):
    print('Saving two full reads in', directory, flush=True)
    for letter in 'ab':
        buf = device.read(0, SIZE)
        if len(buf) != SIZE:
            raise RuntimeError('Incomplete 8 MiB read')
        with (directory / f'current-{letter}.bin').open('xb') as f:
            f.write(buf)
            f.flush()
            os.fsync(f.fileno())
        if letter == 'a':
            first = buf
        elif first != buf:
            raise RuntimeError('The two NOR reads differ. No programming started')
    if any((directory / f'current-{s}.bin').read_bytes() != first for s in 'ab'):
        raise RuntimeError('Backup verification failed')
    print('Current NOR SHA-256 ', sha(first), flush=True)
    return first


def update(device, directory, source, target, *, repair=False):
    stock = factory()
    validate(source, stock, damaged=repair)
    validate(target, stock)
    if repair and target != stock:
        raise ValueError('Repair can only restore factory data')
    before = snapshot(device, directory)
    if before != source:
        raise RuntimeError('Current NOR differs from expected source. Inspect the new backup before proceeding')
    addresses = changes(before, target)
    if not addresses:
        print('Already installed. Nothing written.')
        return
    device.program(before, target, addresses)
    if device.read(0, SIZE) != target:
        raise RuntimeError('Full readback differs. Keep the backup and investigate before booting')
    print('Verified all 8 MiB against', sha(target))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['plan', 'probe', 'check', 'apply'], nargs='?', default='plan')
    parser.add_argument('--wifi', action='store_true', help='use the isolated ESP32 service adapter')
    parser.add_argument('--wifi-host', help='ESP32-S3 network address printed over USB')
    parser.add_argument('--source', default='factory', help='factory or exact previously installed 8 MiB image')
    parser.add_argument('--target', default=str(V1 if V1.exists() else DEFAULT), help='factory or a trusted 8 MiB dashboard build')
    parser.add_argument('--repair', action='store_true', help='accept partially erased UI sectors for factory restore')
    parser.add_argument('--confirm', help='exact target SHA-256 required by apply')
    args = parser.parse_args()
    if args.command in ('plan', 'apply'):
        source, target = plan(args, factory())
        if args.command == 'plan':
            return
    if args.wifi:
        from lam01_wifi import Wireless as Transport
    else:
        from lam01_fel import Fel as Transport
    if args.wifi_host and not args.wifi:
        parser.error("--wifi-host requires --wifi")
    with (Transport(args.wifi_host) if args.wifi else Transport()) as device:
        if args.command == 'probe':
            return
        if not args.wifi:
            device.identify()
        folder = Path(tempfile.mkdtemp(prefix=device.label+'-', dir=BACKUPS))
        if args.command == 'check':
            current = snapshot(device, folder)
            validate(current, factory())
            print('Recognized factory image' if sha(current) == FACTORY else 'Valid dashboard layout')
        else:
            update(device, folder, source, target, repair=args.repair)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (OSError, RuntimeError, ValueError, lzma.LZMAError) as exc:
        raise SystemExit(f'Stopped. {exc}')
