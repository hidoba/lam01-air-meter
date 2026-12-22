"""Replay a live offline-radio result through the actual shared USART interrupt."""
import datetime
import struct
import subprocess
import os
import tempfile
from zoneinfo import ZoneInfo
from extract import ROOT
from protocol import clock, radio
from replay import CPU, R


def deliver(cpu, packet):
    for byte in packet:
        cpu.u.mem_write(0x40004c1c, struct.pack('<I', 32))  # USART4 RXNE
        cpu.u.mem_write(0x40004c24, bytes([byte]))
        cpu.call(0x62aa)
    return cpu.u.mem_read(R + 0x831, 1)[0]


def check():
    offline = radio(1006, bytes([255]) * 8)
    stock = CPU(ROOT / 'lam01-backup/stm32f071-a.bin')
    assert deliver(stock, offline) == 3  # Stock queues a bogus calendar.
    for image in ['TEST-stm32f071.bin', 'uart/UART-stm32f071.bin']:
        cpu = CPU(ROOT / 'dashboard/build' / image)
        cpu.u.mem_write(0x40002808, struct.pack('<II', 0x20, 0x40))
        assert deliver(cpu, clock(datetime.datetime(2026, 12, 21, 18, 42, 37))) == 3
        cpu.call(0x529c)
        cet = image.startswith('uart/') and os.environ.get('WT1_CET') == '1'
        before = struct.pack('<II', 0x114237 if cet else 0x184237, 0x263221)
        assert cpu.u.mem_read(0x40002800, 8) == before, "RTC mismatch. Check WT1_CET against the intended bridge build."
        assert deliver(cpu, offline) == 0
        cpu.call(0x529c)
        assert cpu.u.mem_read(0x40002800, 8) == before, "RTC mismatch. Check WT1_CET against the intended bridge build."
        leap = clock(datetime.datetime(2028, 2, 29, 23, 59, 59))
        for index, value in [(0, 0), (1, 0), (2, 60), (3, 60), (4, 24),
                             (5, 0), (6, 0), (6, 30), (7, 0), (7, 13), (0, 0xeb)]:
            bad = bytearray(leap[12:])
            bad[index] = value
            assert deliver(cpu, radio(1006, bad)) == 0, (index, value)
        assert deliver(cpu, radio(1006, leap[12:-1])) == 0
        assert deliver(cpu, leap) == 3
        cpu.call(0x529c)
        assert cpu.u.mem_read(0x40002800, 8) == struct.pack('<II', 0x165959 if cet else 0x235959, 0x284229)
        print(image, 'valid time, offline sentinel, leap-day recovery passed')
        if cet:
            with tempfile.TemporaryDirectory() as tmp:
                exe = tmp+'/packet'
                subprocess.run(['g++','-std=c++17',ROOT/'dashboard/clock/test.cpp','-o',exe],check=True)
                packets = subprocess.check_output([exe,'seasons'],env=dict(os.environ,TZ='UTC-8'))
                for i, month in enumerate((1,7)):
                    packet = packets[i*20:i*20+20]
                    assert packet == clock(datetime.datetime(2026,month,1,20))
                    assert deliver(cpu, packet) == 3
                    assert cpu.u.mem_read(R+0x854,3) == bytes([13+i,0,0])
                    cpu.call(0x529c)
                print('ESP32 encoder through CET bridge passed in winter and summer')
            for base in [(2026,1,1), (2028,3,1), (2026,3,29), (2026,10,25),
                         (2029,3,25), (2029,10,28), (2029,3,31), (2026,7,1)]:
                for hour in range(24):
                    source = datetime.datetime(*base, hour, 15, 20, tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
                    local = source.astimezone(ZoneInfo('Europe/Berlin'))
                    assert deliver(cpu, clock(source)) == 3
                    assert cpu.u.mem_read(R+0x854, 3) == bytes([local.hour,15,20]), source
                    assert cpu.u.mem_read(R+0x85c, 4) == bytes([local.isoweekday(),local.month,local.day,local.year-2000]), source
                    cpu.call(0x529c)
            for month,day in [(3,29),(10,25)]:
                for hour in (8,9,10):
                    source=datetime.datetime(2026,month,day,hour,tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
                    local=source.astimezone(ZoneInfo('Europe/Berlin'))
                    payload=bytearray(clock(source)[12:])
                    payload[5]=6
                    assert deliver(cpu,radio(1006,payload))==3
                    assert cpu.u.mem_read(R+0x854,1)==bytes([local.hour])
                    assert cpu.u.mem_read(R+0x85c,1)==bytes([local.isoweekday()])
                    cpu.call(0x529c)
            print('192 WT1 UTC+8 to CET/CEST samples passed')


if __name__ == '__main__':
    check()
