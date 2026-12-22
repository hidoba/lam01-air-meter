"""LAM01 wire formats, with offsets in RE.md. No device I/O."""
import struct
POLL=bytes.fromhex('55 aa 01 44 bb')
def status(packet):
    if len(packet)!=26 or not packet.startswith(b'\x55\xaa\x81') or not packet.endswith(b'\x44\xbb'):
        raise ValueError('expected one complete LAM01 status')
    co2,hcho,_,pm=struct.unpack_from('>HHBH',packet,3)
    v=dict(co2=co2&8191,hcho100=hcho&16383,pm25=pm,hour=packet[20]&31,minute=packet[19]&63,radio=packet[16]>>4)
    level=packet[20]>>5
    v['battery']=level if level<=5 else None
    if packet[23]&128 and packet[7]&128:
        v.update(day=packet[21]&127,month=packet[22]&127,year=2000+(packet[23]&127),second=packet[7]&63,
                 pm1=int.from_bytes(packet[14:16],'big'),pm10=int.from_bytes(packet[17:19],'big'))
        if packet[7]&64:v['co2']=None
        if packet[21]&128:v['pm1']=v['pm25']=v['pm10']=None
        if packet[22]&128:v['hcho100']=None
    return v
def pm_adjust(n):
    if n<10:return n
    if n<40:return n*(100-(n-10)//2)//100
    if n<135:return n*85//100
    if n<240:return n*(70+(n-30)//7)//100
    if n<300:return n
    return n*(100+(n-300)//11)//100 & 65535
def radio(op,payload):
    body=struct.pack('<HI',op,len(payload))+bytes(payload)
    return bytes.fromhex('a5 a5 5a 5a')+struct.pack('<H',(0xbeaf+0x1fe+sum(body))&65535)+body
def clock(t):
    return radio(1006,struct.pack('<H6B',t.year,t.second,t.minute,t.hour,t.isoweekday(),t.day,t.month))
