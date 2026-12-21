"""Run compiled ARM9 app code including original UART parser and new scene.
Mock OS/window callbacks only. No peripherals or device access."""
import struct
from pathlib import Path
import unicorn as uni
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_R0,UC_ARM_REG_LR,UC_ARM_REG_R1,UC_ARM_REG_PC,UC_ARM_REG_R2,UC_ARM_REG_R3
from extract import ROOT, OUT
from replay import CPU,R
import argparse
B=ROOT/'dashboard/build'
class Melis:
 def __init__(self,assets):
    u=self.u=uni.Uc(uni.UC_ARCH_ARM,uni.UC_MODE_ARM)
    u.ctl_set_cpu_model(uni.arm_const.UC_CPU_ARM_926)
    u.mem_map(0,0x60000)
    u.mem_write(0,(B/'app_root.patched.text').read_bytes())
    u.mem_write(0x38694,(OUT/'root/apps/app_root.axf.1').read_bytes())
    assert self.word(0x20948)==0xe59f0000 or self.word(0x20948)>>20==0xe59
    u.mem_map(0x100000,0x10000)
    u.mem_map(0x200000,0x600000)
    u.mem_map(0xe1700000,0x1000)
    u.mem_map(0xe1800000,0x50000)
    u.mem_map(0xe1f00000,0x1000)
    orange=(OUT/'root/mod/orange.mod.0').read_bytes()
    u.mem_write(0xe1800000,orange)
    u.mem_write(0x38a78,struct.pack('<I',0x102000))
    u.mem_write(0x38a74,struct.pack('<I',0x104000))
    u.mem_write(0x103000,struct.pack('<III',0x4321,0,0))
    self.ctx=0
    self.sent=[]
    self.capture=None
    self.screens=0
    self.strips=0
    self.reject_strip=False
    self.presented=bytearray(1152054)
    self.layers=[]
    self.windows=[]
    def intercept(addr,cb):
        def trap(cpu,at,length,arg):
            v=cb(*[cpu.reg_read(i) for i in [UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]])
            cpu.reg_write(UC_ARM_REG_R0,v or 0)
            cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
        u.hook_add(uni.UC_HOOK_CODE,trap,begin=addr,end=addr)
    def gui(off,cb):intercept(self.word(0xe1800000+off),cb)
    def alloc(size,*_):
        if size==12:return 0x103000
        if size==40:return 0x103100
        if size==len(assets):return 0x500000
        assert 2000000<size<0x300000
        return 0x200000
    def bmp(ptr,x,y,_):
        w,h=self.word(ptr+18),self.word(ptr+22)
        self.screens+=1
        if (w,h)==(800,480):
            assert (x,y)==(0,0)
            self.presented[:]=u.mem_read(ptr,1152054)
            self.capture=ptr
            return 0
        assert (x,y,w,h)==(500,47,300,426)
        self.strips+=1
        if self.reject_strip:return 1
        strip=u.mem_read(ptr,54+3*w*h)
        for j in range(h):
            dst=54+3*((480-y-h+j)*800+x)
            self.presented[dst:dst+3*w]=strip[54+j*3*w:54+(j+1)*3*w]
        return 0
    # Execute both stock command wrappers. Only intercept the real write,
    # slib memset and the one-tick OS delay after the send.
    def uart(ptr,size,n,_):
        assert size==1
        self.sent.append(bytes(u.mem_read(ptr,n)))
        return n
    def clear(ptr,value,n,_):
        u.mem_write(ptr,bytes([value])*n)
        return ptr
    u.hook_add(uni.UC_HOOK_INTR,lambda cpu,num,_:None)
    intercept(0x21950,clear)
    intercept(0x59c4,alloc)
    intercept(0x59f4,lambda *_:0)
    intercept(0xeb50,lambda *_:0)
    intercept(0xebbc,lambda *_:0)
    intercept(0xbab0,uart)
    def display_size(x,y,*_):
        u.mem_write(x,struct.pack('<I',800))
        u.mem_write(y,struct.pack('<I',480))
    def layer(desc,*_):
        geom=self.word(desc+4)
        self.layers.append(struct.unpack('<4I',u.mem_read(geom+8,16)))
        return 0x4320+len(self.layers)
    def layer_size(layer,buf,*_):
        w,h=self.layers[layer-0x4321][2:]
        u.mem_write(buf,struct.pack('<II',w,h))
    def new_window(desc,*_):
        self.windows.append((self.word(desc+0x1c),self.word(desc+0x18),self.word(desc+0x38)))
        return 41+len(self.windows)
    u.mem_write(0xe1f00084,struct.pack('<I',0xe1f00100))
    intercept(0xe1f00100,display_size)
    gui(0,layer)
    gui(0x104,layer_size)
    gui(0x59c,new_window)
    gui(0xc,lambda *_:0)
    gui(0x68,lambda win,*_:0x105000 if win==41 else 0x103000)
    gui(0x70,lambda *_:self.ctx)
    gui(0x74,lambda a,b,*_:setattr(self,'ctx',b))
    for off in [0x10c,0x13c,0x114,0x1f0,0x5a4,0xac,0xa8]:gui(off,lambda *_:0)
    art_path=b'd:\\res\\boot_ui\\airmeter.dat\0'
    self.art_cursor=0
    self.art_open=False
    def fopen(ptr, *_):
        assert bytes(u.mem_read(ptr,len(art_path)))==art_path
        assert not self.art_open
        self.art_open=True
        self.art_cursor=0
        return 0x102004
    def fseek(handle,offset,origin,_):
        assert self.art_open and handle==0x102004
        assert offset==0 and origin in (0,2)
        self.art_cursor=len(assets) if origin==2 else 0
        return 0
    def ftell(handle,*_):
        assert self.art_open and handle==0x102004
        return self.art_cursor
    def fread(ptr,size,count,handle):
        assert self.art_open and size==1 and handle==0x102004
        data=assets[self.art_cursor:self.art_cursor+count]
        u.mem_write(ptr,data)
        self.art_cursor+=len(data)
        return len(data)
    def fclose(handle,*_):
        assert self.art_open and handle==0x102004
        self.art_open=False
        return 0
    intercept(0x20bd0,fopen)
    intercept(0x20c18,fseek)
    intercept(0x20c24,ftell)
    intercept(0x20bf4,fread)
    intercept(0x20bdc,fclose)
    u.mem_write(0xe1700004,struct.pack('<I',0xe1700100))
    self.power=[]
    intercept(0xe1700100,lambda event,*_:self.power.append(event))
    gui(0x240,bmp)
 def word(self,ptr):return struct.unpack('<I',self.u.mem_read(ptr,4))[0]
 def run(self,pc,r0=0,r1=0):
    u=self.u
    stop=0x5fff0
    u.reg_write(UC_ARM_REG_LR,stop)
    u.reg_write(UC_ARM_REG_SP,0x10fff0)
    u.reg_write(UC_ARM_REG_R0,r0)
    u.reg_write(UC_ARM_REG_R1,r1)
    u.emu_start(pc,stop,timeout=5000000)
    assert u.reg_read(UC_ARM_REG_PC)==stop and u.reg_read(UC_ARM_REG_SP)==0x10fff0
 def rx(self,p):
    self.u.mem_write(0x101000,p)
    branch=self.word(0xc8ac)
    assert branch>>24==0xeb
    self.run(0xc8b4+4*(branch&0xffffff),0x101000,len(p))
 def msg(self,mid,k=0,v=0):
    self.u.mem_write(0x100000,struct.pack('<7I',mid,0,42,k,v,0,0))
    self.run(0x1fae8,0x100000)
 def tap(self,x,y):
    for k in (0x80,0x81):self.msg(6,k,(y<<16)|x)
 def save(self,name):
    frm=self.presented
    assert frm[:2]==b'BM'
    (B/name).write_bytes(frm)
 def check_splash(self,assets,shutdown=False):
    font_bytes,frame_bytes=struct.unpack_from('<2I',assets,8)
    base=20+font_bytes+(frame_bytes if shutdown else 0)
    for x,y in ((0,0),(50,56),(400,150),(150,250),(640,326),(780,467)):
        pixel,=struct.unpack_from('<H',assets,base+2*(y*800+x))
        red,green,blue=pixel>>11,(pixel>>5)&63,pixel&31
        expected=bytes(((blue<<3)|(blue>>2),(green<<2)|(green>>4),(red<<3)|(red>>2)))
        pos=54+3*((479-y)*800+x)
        assert self.presented[pos:pos+3]==expected, 'splash bitmap was not rendered'
def test(extended,assets):
    arm=Melis(assets)
    m=CPU(B/'TEST-stm32f071.bin' if extended else ROOT/'lam01-backup/stm32f071-a.bin')
    m.u.mem_write(R+0x128,bytes((18,42,37)))
    m.u.mem_write(R+0x138,bytes((1,12,21,26)))
    m.u.mem_write(R+0x714,b'\x08')
    m.u.mem_write(R+0x18,b'\x01')
    m.u.mem_write(R+0x82e,b'\x05')
    arm.u.mem_write(0x100000,struct.pack('<7I',0,0,41,0,0,0,0))
    arm.run(0xdd30,0x100000)
    assert arm.layers[0]==(0,0,800,480),arm.layers
    assert arm.windows[0]==(0x1fae8,0x4321,0x103000),arm.windows
    assert arm.sent==[bytes.fromhex('55 aa 0a 44 bb'),bytes.fromhex('55 aa 01 44 bb')],arm.sent
    arm.sent.clear()
    arm.msg(0)
    poll=bytes.fromhex('55 aa 01 44 bb')
    assert arm.sent==[poll]
    for _ in range(5):arm.msg(0x13,0x13)
    arm.check_splash(assets)
    arm.save('emulated-startup.bmp')
    # Finish the boot hold and align the timer to the first status poll.
    for _ in range(15):arm.msg(0x13,0x13)
    # Clear the initialization read before the controlled sample sequence.
    arm.u.mem_write(0x200008,b'\0'*20)
    arm.sent.clear()
    for i in range(3):
        m.u.mem_write(R+0x724,struct.pack('<H',15+i))
        m.u.mem_write(R+0x36,struct.pack('<H',32-i))
        m.u.mem_write(R+0x12a,bytes([37+i]))
        m.u.mem_write(R+0x71a,struct.pack('<HHH',10,18,24))
        m.pulse(220+i)
        pkt=m.poll()
        arm.rx(pkt)
        assert arm.word(0x10201c)==15+i and arm.word(0x10200c)==32-i
        for _ in range(21):
            if arm.word(0x200008)>=i+1:break
            arm.msg(0x13,0x13)
        assert arm.word(0x200008)==i+1
    assert arm.word(0x200008)==3
    assert arm.sent.count(bytes.fromhex('55 aa 02 01 0f 44 bb'))==1
    before=arm.strips
    arm.msg(0x13,0x13)
    assert arm.strips==before+1
    arm.save('emulated.bmp' if extended else 'stock-stm.bmp')
    # A rejected partial blit switches to a full bitmap.
    arm.reject_strip=True
    arm.msg(0x13,0x13)
    assert arm.strips==before+2
    arm.msg(0x13,0x13)
    assert arm.strips==before+2
    arm.tap(250,110)
    assert arm.word(0x200018)==1
    arm.tap(227,22)
    assert arm.word(0x200018)==0
    arm.tap(34,22)
    arm.tap(460,318)
    arm.tap(460,318)
    for _ in range(20):arm.msg(0x13,0x13)
    assert bytes.fromhex('55 aa 05 01 44 bb') in arm.sent
    arm.tap(201,318)
    arm.msg(0x2130,1)
    assert arm.sent[-1]==bytes.fromhex('55 aa 02 01 15 44 bb')
    arm.check_splash(assets,shutdown=True)
    arm.save('emulated-shutdown.bmp')
    arm.msg(0x2130,0)
    for _ in range(8):arm.msg(0x13,0x13)
    assert arm.power==[1] and arm.sent[-1]==bytes.fromhex('55 aa 02 01 14 44 bb')
    arm.msg(1)
    assert arm.ctx==0
    print('ARM926 lifecycle and dashboard passed. Extended:',extended,'render calls:',arm.screens)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets',type=Path,default=B/'artwork-public.dat')
    args=parser.parse_args()
    assets=args.assets.read_bytes()
    test(False,assets)
    test(True,assets)
