"""Read-only STM32 radio and clock snapshots for the LAM01. No probe I/O by default.

Run with re/env.sh sourced. A sampled last opcode can miss short-lived packets.
A state or an RTC value alone cannot identify the network or prove time sync.
"""
if not __debug__:
    raise RuntimeError("Firmware verification requires assertions. Disable Python -O and PYTHONOPTIMIZE.")
import argparse
import datetime
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Last valid USART4 opcode, reported radio state, MCU status and setup,
# time and date as copied from the RTC by the stock task.
FIELDS = ((0x676, 16), (0x678, 32), (0x82e, 8), (0x830, 8), (0x128, 32), (0x138, 32))


def describe(values):
    op, raw, state, setup, time, date = values
    hh, mm, ss, _ = time.to_bytes(4, 'little')
    _, month, day, yy = date.to_bytes(4, 'little')
    try:
        rtc = datetime.datetime(2000 + yy, month, day, hh, mm, ss).isoformat(' ')
    except ValueError:
        rtc = 'unavailable'
    name = {1001:'setup ack', 1004:'radio report', 1006:'time reply'}.get(op, 'other' if op else 'none')
    return f'last RX {op} ({name}) | radio {state} | last status word {raw} | setup {setup} | RTC {rtc}'


def script(samples):
    reads = ' '.join(f'[lindex [lam01.bus read_memory {0x20000000+off:#x} {bits} 1] 0]'
                     for off,bits in FIELDS)
    return f'''init
lam01_check
for {{set i 0}} {{$i < {samples}}} {{incr i}} {{
    echo [format "RADIO %d %d %d %d %d %d" {reads}]
    sleep 200
}}
echo RADIO_DONE
shutdown
'''


def watch(seconds):
    from lam01_uart import ROOT, require
    serial = os.environ.get('LAM01_DAP_SERIAL')
    if not serial and (ROOT/'stm32_read.py').is_file():
        from stm32_read import SERIAL
        serial = SERIAL
    probes = [p.with_name('serial').read_text().strip()
              for p in Path('/sys/bus/usb/devices').glob('*/idVendor')
              if p.read_text().strip()=='0d28' and p.with_name('idProduct').read_text().strip()=='0204']
    require(serial and probes==[serial], 'Expected only the configured NanoDAP')
    tools = ROOT/'.tools/openocd/usr'
    with tempfile.TemporaryDirectory() as d:
        cmds=Path(d)/'observe.tcl'
        cmds.write_text(script(5*seconds))
        proc=subprocess.run([tools/'bin/openocd','-s',tools/'share/openocd/scripts',
                             '-f',ROOT/'uart/swd.cfg','-f',cmds],cwd=d,
                            env={**os.environ,'LD_LIBRARY_PATH':str(tools/'lib/x86_64-linux-gnu')},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=seconds*3+15)
    lines=proc.stdout.splitlines()
    rows=[line.split()[1:] for line in lines if line.startswith('RADIO ')]
    require(proc.returncode==0 and 'LAM01_CHECK_OK' in lines and 'RADIO_DONE' in lines
            and 'Error :' not in proc.stdout and len(rows)==5*seconds, 'Incomplete read-only radio check')
    last=None
    for i, row in enumerate(rows):
        info=describe(tuple(map(int,row)))
        if info!=last:
            print(i, info)
            last=info


def self_test():
    from replay import CPU, R, radio, clock, status
    for path in [ROOT/'lam01-backup/stm32f071-a.bin',ROOT/'dashboard/build/uart/UART-stm32f071.bin']:
        cpu=CPU(path)
        def read():
            return tuple(int.from_bytes(cpu.u.mem_read(R+off,bits//8),'little') for off,bits in FIELDS)
        # Simulate radio reports from a configured module, without touching setup.
        previous=None
        for state in (0,1,2,3,3,0,3):
            cpu.tx.clear()
            cpu.rx(0x4758,radio(1004,struct.pack('<I',state)))
            cpu.call(0x529c)
            assert read()[:3]==(1004,state,state+2)
            assert cpu.tx==([radio(1005,b'')] if state==3 and previous!=3 else [])
            previous=state
        cpu.tx.clear()
        for _ in range(599):
            cpu.call(0x4d74)
        cpu.call(0x529c)
        assert not cpu.tx
        cpu.call(0x4d74)
        cpu.call(0x529c)
        assert cpu.tx==[radio(1005,b'')]
        print(path.name,'time requests on connection, reconnection and tick 600 passed')

        # The explicit phone setup command carries an empty payload.
        cpu=CPU(path)
        cpu.rx(0x184,bytes.fromhex('55 aa 05 01 44 bb'))
        cpu.call(0x529c)
        assert cpu.tx==[radio(1000,b'')]
        cpu.rx(0x4758,radio(1001,b''))
        assert read()[0]==1001
        cpu.rx(0x4758,radio(1004,struct.pack('<I',3)))
        cpu.call(0x529c)
        assert read()[:3]==(1004,3,5) and cpu.tx[-1]==radio(1005,b'')
        cpu.rx(0x4758,clock(datetime.datetime(2026,12,21,18,42,37)))
        cpu.u.mem_write(0x40002808,struct.pack('<II',0x20,0x40))
        cpu.call(0x529c)
        cpu.call(0x4036)
        snapshot=describe(read())
        assert '1006 (time reply)' in snapshot and '2026-12-21 18:42:37' in snapshot
        reply=status(cpu.poll())
        assert (reply['hour'],reply['minute'])==(18,42)
        print(path.name, 'simulated',snapshot)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--watch',type=int,metavar='SECONDS',help='Use NanoDAP for 1 to 120 seconds')
    args=parser.parse_args()
    if args.watch is None:
        self_test()
    elif 1<=args.watch<=120:
        watch(args.watch)
    else:
        parser.error('Choose 1 to 120 seconds')
