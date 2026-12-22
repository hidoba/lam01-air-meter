"""Offline-only decoder for a future interprocessor nanoDLA recording.

Run from the project root with python3 re/trace.py file.sr
D0 STM32 TX to display, D1 STM32 RX from display, D2 STM32 TX to radio,
D3 STM32 RX from radio. Keep all eight channels enabled in sigrok.
"""
import argparse
import csv
import struct
import sys
from pathlib import Path
from protocol import status,radio
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from decode_hcho import read_logic,timed_bursts

def frames(data,bit):
    pos=0
    sig=b'\x55\xaa' if bit<2 else bytes.fromhex('a5 a5 5a 5a')
    while (i:=data.find(sig,pos))!=-1:
        pos=i+1
        if bit<2:
            if len(data)-i<5:break
            op=data[i+2]
            size={0x81:26,0x84:6,0x85:6,0x87:6,1:5,2:7,3:7,4:6,5:6,6:6,10:5}.get(op)
            if not size:continue
            p=data[i:i+size]
            if len(p)!=size or p[-2:]!=b'\x44\xbb':continue
            reading=status(p) if op==0x81 else {}
            if op!=0x81:reading['detail']=p[3:-2].hex(' ')
        else:
            if len(data)-i<12:break
            op,n=struct.unpack_from('<HI',data,i+6)
            if n>68:continue
            size=12+n
            p=data[i:i+size]
            if len(p)!=size or radio(op,p[12:])!=p:continue
            reading={'detail':f'{n} payload bytes'}
            if op==1006 and n==8:
                y,s,m,h,wd,d,mo=struct.unpack_from('<H6B',p,12)
                reading.update(year=y,month=mo,day=d,hour=h,minute=m,second=s)
            if op==1004 and n==4:reading['radio']=int.from_bytes(p[12:],'little')
        yield i,op,reading
        pos=i+size

def records(samples,hz):
    rows=[]
    for bit,label in enumerate(['MCU to LCD','LCD to MCU','MCU to Wi-Fi','Wi-Fi to MCU']):
        for starts,b in timed_bursts(samples,hz,bit):
            for i,op,vals in frames(b,bit):
                rows.append(dict(time_s=starts[i],direction=label,opcode=hex(op),**vals))
    return sorted(rows,key=lambda r:r['time_s'])

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture',type=Path)
    args=parser.parse_args()
    hz,samples=read_logic(args.capture, (0,1,2,3))
    fields='time_s direction opcode pm1 pm25 pm10 co2 hcho100 radio battery year month day hour minute second detail'.split()
    out=csv.DictWriter(sys.stdout,fields)
    out.writeheader()
    for rec in records(samples,hz):
        rec['time_s']=f"{rec['time_s']:.6f}"
        out.writerow(rec)
