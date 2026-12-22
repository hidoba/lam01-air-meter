"""Synthetic UART waveforms for testing the passive analyzer decoder."""
if not __debug__:
    raise RuntimeError("Firmware verification requires assertions. Disable Python -O and PYTHONOPTIMIZE.")
from trace import records
from protocol import POLL,clock,radio
import datetime

p=bytes.fromhex('55 aa 81 03 68 40 50 a5 00 10 00 00 00 00 00 0f 00 00 18 2a 12 15 0c 9a 44 bb')
t=clock(datetime.datetime(2026,12,21,18,42,37))
samples=bytearray([255])*85000
for ch,seq in enumerate([p+p,POLL,radio(1005,b''),t[:-1]+b'\x00'+t]):
    levels=[]
    for byte in seq:
        levels.extend([0,*((byte>>b)&1 for b in range(8)),1])
    for i,high in enumerate(levels):
        if not high:
            for j in range(round(1e6*i/9600),round(1e6*(i+1)/9600)):
                samples[500+j]&=255^(1<<ch)
r=records(samples,1e6)
assert [v['opcode'] for v in r]==['0x81','0x1','0x3ed','0x3ee','0x81'],r
assert r[0]['pm10']==24 and r[-1]['hcho100']==80 and r[3]['year']==2026
print('Synthetic 1 MS/s UART capture passed, including adjacent packets and invalid radio checksum')

# Exercise the CLI and the complete CSV schema as well as the frame parser.
import csv, subprocess, sys, tempfile, zipfile
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'synthetic.sr'
    with zipfile.ZipFile(path,'w') as archive:
        archive.writestr('metadata','[device 1]\nunitsize=1\nprobe1=D0\nprobe2=D1\nprobe3=D2\nprobe4=D3\nprobe7=D6\nprobe8=D7\nsamplerate=1 MHz\ncapturefile=logic-1\n')
        archive.writestr('logic-1-1',samples)
    output=subprocess.check_output([sys.executable,Path(__file__).with_name('trace.py'),path],text=True)
    parsed=list(csv.DictReader(output.splitlines()))
    assert len(parsed)==len(r) and parsed[0]['battery']=='0' and parsed[0]['pm10']=='24'

    with zipfile.ZipFile(path) as archive:
        meta=archive.read('metadata')
    for empty in (False,True):
        with zipfile.ZipFile(path,'w') as archive:
            archive.writestr('metadata',meta)
            if empty:archive.writestr('logic-1-1',b'')
        result=subprocess.run([sys.executable,Path(__file__).with_name('trace.py'),path],capture_output=True)
        assert result.returncode and b'sample chunk' in result.stderr and not result.stdout
        from decode_co2 import read_d3
        try:read_d3(path)
        except ValueError as exc:assert 'sample chunk' in str(exc)
        else:raise AssertionError('empty capture accepted')
    for bad in (meta.replace(b'probe1=D0',b'probe1=D1').replace(b'probe2=D1',b'probe2=D0'),
                meta.replace(b'probe3=D2',b'')):
        with zipfile.ZipFile(path,'w') as archive:
            archive.writestr('metadata',bad)
            archive.writestr('logic-1-1',samples)
        result=subprocess.run([sys.executable,Path(__file__).with_name('trace.py'),path],capture_output=True)
        assert result.returncode and b'matching probes' in result.stderr and not result.stdout

# A poll on D0 starts in the idle gap between two D1 polls.
samples=bytearray([255])*23000
for ch,offset in [(1,500),(1,10500),(0,7500)]:
    for i,byte in enumerate(POLL):
        for j,level in enumerate([0,*((byte>>b)&1 for b in range(8)),1]):
            if not level:
                start=offset+i*2000+j*100
                for n in range(start,start+100):
                    samples[n]&=255^(1<<ch)
r=records(samples,960000)
assert [v['time_s'] for v in r]==[n/960000 for n in (500,7500,10500)],r
print('Gapped byte timestamps and interleaved channel order passed')
