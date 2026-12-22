"""Run specific STM32 code offline, with a scratch SRAM, fake GPIO and UART."""
from pathlib import Path
import struct,sys,datetime,subprocess
from collections import deque
import unicorn as uni
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_R0,UC_ARM_REG_LR,UC_ARM_REG_R1,UC_ARM_REG_PC
from extract import ROOT
from protocol import status,clock,radio,pm_adjust,POLL
sys.path.insert(0,str(ROOT))
import decode_co2, decode_hcho
CAPTURES = ('co2-stock-boot.sr','co2-stock-running.sr','hcho-stock-boot.sr',
            'hcho-stock-recovery.sr','hcho-stock-running.sr','pms1003-stock-boot.sr')

def recordings(root):
    paths = [root/name for name in CAPTURES]
    return paths if all(p.is_file() for p in paths) else []

F=0x8000000
R=0x20000000
class CPU:
 def __init__(self,path):
    self.u=u=uni.Uc(uni.UC_ARCH_ARM,uni.UC_MODE_THUMB|uni.UC_MODE_MCLASS)
    u.mem_map(F,0x20000)
    u.mem_write(F,Path(path).read_bytes())
    u.mem_protect(F,0x20000,uni.UC_PROT_READ|uni.UC_PROT_EXEC)
    u.mem_map(R,0x4000)
    u.mem_map(0x40000000,0x22000)
    u.mem_map(0x48000000,0x2000)
    self.tx=[]
    def tx(cpu,addr,n,arg):
        p=cpu.reg_read(UC_ARM_REG_R0)
        l=cpu.reg_read(UC_ARM_REG_R1)
        self.tx.append(bytes(cpu.mem_read(p,l)))
        cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
    u.hook_add(uni.UC_HOOK_CODE,tx,begin=F+0x8e8,end=F+0x8e8)
    u.hook_add(uni.UC_HOOK_CODE,tx,begin=F+0x26ec,end=F+0x26ec)
 def call(self,offset,r0=0,r1=0):
    u=self.u
    u.reg_write(UC_ARM_REG_SP,R+0x3f00)
    u.reg_write(UC_ARM_REG_LR,F+0x1ffe1)
    u.reg_write(UC_ARM_REG_R0,r0)
    u.reg_write(UC_ARM_REG_R1,r1)
    u.emu_start(F+offset+1,F+0x1ffe0,count=15000)
    assert u.reg_read(UC_ARM_REG_PC)==F+0x1ffe0,hex(u.reg_read(UC_ARM_REG_PC))
    return u.reg_read(UC_ARM_REG_R0)
 def h(self,off):
    return int.from_bytes(self.u.mem_read(R+off,2),'little')
 def rx(self,proc,data):
    rdr=0x40000024+{0x2c32:0x4400,0x13be:0x4400,0x184:0x4800,0x4758:0x4c00,0x3236:0x13800}[proc]
    for b in data:
        self.u.mem_write(rdr,bytes([b]))
        self.call(proc)
 def pulse(self,low):
    self.u.mem_write(R+0xd9,b'\x80')
    self.u.mem_write(R+0xca,b'\x02')
    self.u.mem_write(R+0x82,struct.pack('<H',low))
    self.u.mem_write(0x48000010,b'\x80')
    self.call(0x27c2)
 def poll(self):
    self.tx.clear()
    self.rx(0x184,POLL)
    self.call(0x8f0)
    assert len(self.tx)==1
    return self.tx[0]
def test(path,extended=False):
    m=CPU(path)
    if extended:
        initial=status(m.poll())
        assert all(initial[k] is None for k in ('co2','pm1','pm25','pm10','hcho100'))
    m.rx(0x184,bytes.fromhex('55 aa 02 01 0f 44 bb'))
    assert m.h(0xe0)==60 and m.u.mem_read(R+0xca,1)==b'\x02'
    assert m.u.mem_read(R+0xc8,1)==b'\x02'
    # Radio serial command and wall clock payload test independent of a live network.
    pairing=CPU(path)
    pairing.rx(0x184,bytes.fromhex('55 aa 05 01 44 bb'))
    assert pairing.u.mem_read(R+0x830,1)==b'\x01'
    pairing.call(0x529c)
    assert pairing.tx==[radio(1000,b'')]
    pairing.rx(0x4758,radio(1001,b''))
    pairing.rx(0x4758,radio(1004,struct.pack('<I',3)))
    pairing.call(0x529c)
    assert pairing.tx==[radio(1000,b''),radio(1005,b'')],pairing.tx
    assert status(pairing.poll())['radio']==2
    if extended:
        pairing.tx.clear()
        for size in (12,32,64):
            pairing.call(0x4d24,R+0x624,size)
        assert not pairing.tx
        pairing.rx(0x4758,radio(2,b''))
        assert pairing.u.mem_read(R+0x831,1)==b'\x00'
        pairing.call(0x2396,R+0x624,4)
        pairing.rx(0x3236,b's5')
        assert pairing.u.mem_read(R+0x79c,1)==b'\x00'
    print('Pair request, radio state, clock request and radio policy passed')
    for n in range(1001):
        assert m.call(0x2ba2,n)==pm_adjust(n),n
    print('PM transfer curve verified 0..1000')
    pmcount=gascount=0
    events=[]
    pm_history=deque(maxlen=8)
    gas_history=deque(maxlen=30)
    sources = recordings(ROOT)
    if not sources:
        raise FileNotFoundError("Full private replay requires "+", ".join(CAPTURES))
    for src in sources:
        import zipfile
        with zipfile.ZipFile(src) as z:
            meta=z.read('metadata').decode()
        if 'probe7=D6' in meta:
            hz,samples=decode_hcho.read_logic(src)
        else:
            import configparser
            cfg=configparser.ConfigParser()
            cfg.read_string(meta)
            cfg=cfg['device 1']
            v,unit=cfg['samplerate'].split()
            hz=float(v)*{'MHz':1e6,'kHz':1e3}[unit]
            assert cfg['probe1']=='D0' and cfg['unitsize']=='1'
            with zipfile.ZipFile(src) as z:
                samples=bytearray().join(z.read(f'logic-1-{i+1}')for i in range(len([n for n in z.namelist() if n.startswith('logic-1-')])))
        for t,b in decode_hcho.bursts(samples,hz,0):
            if len(b)==32 and b[:4]==b'BM\x00\x1c' and sum(b[:-2])==int.from_bytes(b[-2:],'big'):
                m.rx(0x2c32,b)
                p,q,r=struct.unpack_from('>3H',b,4)
                assert [m.h(x)for x in (0x71a,0x71c,0x71e)]==[p,pm_adjust(q),r]
                pm_history.append(pm_adjust(q))
                assert m.h(0x724)==sum(pm_history)//len(pm_history)
                pmcount+=1
                if src.name.startswith('hcho'):events.append([src.name,t,'PM',p,pm_adjust(q),r])
        if src.name.startswith('hcho'):
            for t,b in decode_hcho.bursts(samples,hz,6):
                if len(b)==10 and b[:6]==b'BM\x08\x14\x05\x03' and sum(b[:-2])==int.from_bytes(b[-2:],'big'):
                    m.rx(0x13be,b)
                    assert m.h(0x36)==max(0,int.from_bytes(b[6:8],'big')-3)
                    gas_history.append(m.h(0x36))
                    assert m.h(0x38)==sum(gas_history)//len(gas_history)
                    gascount+=1
                    events.append([src.name,t,'HCHO',m.h(0x36)])
            for t,p,h,*_ in decode_co2.cycles(hz,samples.translate(bytes((v>>3)&1 for v in range(256)))):
                events.append([src.name,float(t)+float(p)/1000,'CO2',round(4000*float(h)/float(p))])
    print('Valid sensor frames replayed',pmcount,gascount)
    assert gascount==172 and pmcount==313
    avg=deque(maxlen=30)
    pwm=CPU(path)
    for low in [1,100,101,102,1251,1252]+list(range(200,241)):
        pwm.pulse(low)
        raw=4*low-8
        if 400<=raw<5000:avg.append(raw)
        assert pwm.h(0x110)==(sum(avg)//len(avg) if avg else 0)
    pwm.u.mem_write(R+0x88,struct.pack('<H',900))
    pwm.pulse(220)
    assert pwm.h(0x110)==400
    m.pulse(220)
    print('CO2 after 220 counts',m.h(0x110))
    current=datetime.datetime(2026,12,21,18,42,37)
    cmd=clock(current)
    clocktest=ROOT/'dashboard/build/test-clock'
    if clocktest.exists():assert subprocess.check_output([clocktest])==cmd
    m.rx(0x4758,cmd)
    assert bytes(m.u.mem_read(R+0x854,3))==bytes((18,42,37))
    assert bytes(m.u.mem_read(R+0x85c,4))==bytes((1,12,21,26))
    # Model RTC ready and direct-read flags. Run stock binary-to-BCD register
    # writes and readback. The fake clock doesn't advance on its own.
    m.u.mem_write(0x40002808,struct.pack('<II',0x20,0x40))
    m.call(0x529c)
    assert struct.unpack('<II',m.u.mem_read(0x40002800,8))==(0x184237,0x263221)
    m.call(0x4036)
    assert bytes(m.u.mem_read(R+0x128,3))==bytes((18,42,37))
    assert bytes(m.u.mem_read(R+0x138,4))==bytes((1,12,21,26))
    print('Clock packet through RTC register write and readback',cmd.hex(' '))
    pkt=m.poll()
    st=status(pkt)
    print('Emulated reply',pkt.hex(' '),st)
    assert st['co2']==872 and st['pm25']==m.h(0x724) and st['hcho100']==m.h(0x36)
    assert (st['hour'],st['minute'])==(18,42)
    if extended:assert (st['year'],st['month'],st['day'],st['second'],st['pm1'],st['pm10'])==(2026,12,21,37,m.h(0x71a),m.h(0x71e))
    return sorted(events)
if __name__=='__main__':
    import json
    if '--optional' in sys.argv:
        sys.argv.remove('--optional')
        if not recordings(ROOT):
            print("Skipping optional sensor replay. Complete private fixture set unavailable.")
            sys.exit(0)
    events=test(ROOT/'lam01-backup/stm32f071-a.bin')
    (ROOT/'re/local/capture.json').write_text(json.dumps(events))
    if len(sys.argv)>1:test(sys.argv[1],True)
