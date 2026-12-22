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
    for base,size,name in [(0xe1f00000,0x30000,'mod/desktop.mod.0'),
                           (0xe0a00000,0x5000,'ramdisk/drv/key.drv.0'),
                           (0xe0300000,0x20000,'drv/display.drv.0')]:
        u.mem_map(base,size)
        u.mem_write(base,(OUT/'root'/name).read_bytes())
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
    # Execute the original MATRIX_KEY and DISPLAY ioctls, including the
    # desktop wrappers. Supply filtered input, an active LCD and mock PWM.
    self.key_ok=True
    self.levels=[]
    self.key_queries=[]
    self.light=0xe0a03ea0
    u.mem_write(self.light,struct.pack('<III',0,50,1))
    u.mem_write(self.light+0xd4,struct.pack('<I',50)) # key.drv at 0x4b4
    self.als_sample=0
    # Keep the original timer and rolling average. Mock the sensor bus only.
    intercept(0xe0a0072c,lambda *_:self.als_sample)
    def clear_samples(ptr,value,length,_):
        assert (ptr,value,length)==(self.light+12,0,200)
        u.mem_write(ptr,bytes(length))
        return ptr
    intercept(0xe0a03804,clear_samples) # OS memset
    u.mem_write(0xe031a84a,b'\x01')
    u.mem_write(0xe031a8a4,struct.pack('<I',0x10000))
    u.mem_write(0xe031a874,struct.pack('<I',0x106000))
    u.mem_write(0x106004,struct.pack('<HH',1100,1500)) # initial level 4
    def ioctl(cpu,pc,length,_):
        handle,cmd,sub,arg=[cpu.reg_read(reg) for reg in
            (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if pc==0x20c70:
            assert handle==0x17 and cmd==0x1e and sub in (0,1,2,4,6)
            self.key_queries.append(sub)
            cpu.reg_write(UC_ARM_REG_PC,0xe0a00ca0)
        else:
            assert handle==0x18 and cmd in (10,0x142,0x143)
            if cmd==10:
                cpu.reg_write(UC_ARM_REG_R0,1)
                cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
                return
            if cmd==0x142:self.levels.append(self.word(arg))
            cpu.reg_write(UC_ARM_REG_PC,0xe030020c)
    for pc in (0x20c70,0xe1f163b0):
        u.hook_add(uni.UC_HOOK_CODE,ioctl,begin=pc,end=pc)
    def display_open(ptr,*_):
        assert bytes(u.mem_read(ptr,16))==b'b:\\DISP\\DISPLAY\0'
        return 0x18
    intercept(0xe1f16310,display_open)
    intercept(0xe1f1631c,lambda *_:0)
    def alloc(size,*_):
        if size==128:return 0x103500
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
    self.released=[]
    intercept(0x59f4,lambda ptr,n,*_:self.released.append((ptr,n)))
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
        key_path=b'b:\\INPUT\\MATRIX_KEY\0'
        if bytes(u.mem_read(ptr,len(key_path)))==key_path:
            return 0x17 if self.key_ok else 0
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
        if handle==0x17:return 0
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
    # Queue the actual messages issued by the stock UART decoder and parent.
    self.events=[]
    def post(ptr,*_):
        self.events.append(bytes(u.mem_read(ptr,28)))
    gui(0x64,lambda *_:41)
    gui(0x518,post)
    gui(0x50c,post)
    self.boot_events=[]
    self.boot_timer=False
    self.uart_started=0
    def start_uart(*_):
        self.uart_started+=1
    def timer(win,key,interval,_):
        assert key==3 and interval==100
        self.boot_timer=True
    def cancel(win,key,*_):
        assert key==3
        self.boot_timer=False
    def next_window(win,event,a,b):
        self.boot_events.append((event,a,b))
    intercept(0xc8bc,start_uart)
    intercept(0xa308,next_window)
    intercept(0x32f78,lambda *_:0)
    for off in (0x1dc,0x1e0):
        intercept(self.word(0xe1f00000+off),lambda *_:0)
    for off in (0x1c,0x110,0x33c,0x364):
        gui(off,lambda *_:0)
    gui(0x14c,lambda *_:int(self.boot_timer))
    gui(0x140,timer)
    gui(0x148,timer)
    gui(0x144,cancel)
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
 def power_event(self,packet):
    self.rx(packet)
    for callback in (0xdf38,0x1fae8):
        assert len(self.events)==1
        self.u.mem_write(0x100000,self.events.pop())
        self.run(callback,0x100000)
    assert not self.events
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
def test_boot(assets):
    arm=Melis(assets)
    def msg(kind,key=0):
        arm.u.mem_write(0x100000,struct.pack('<7I',kind,0,42,key,0,0,0))
        arm.run(0xb4f4,0x100000)
    msg(0)
    assert arm.uart_started==1 and arm.ctx==0x103500
    msg(2)
    assert arm.boot_timer and arm.screens==1 and not arm.art_open
    shots=[]
    for left in range(5,-1,-1):
        if left!=5:msg(0x13,3)
        assert arm.word(arm.ctx+0x38)==left and not arm.boot_events
        arm.check_splash(assets)
        for i in range(5):
            pos=54+3*((479-460)*800+247+54*i)
            assert arm.presented[pos:pos+3]==(b'\xcf\xf5\x86' if i<5-left else b'\x79\x61\x53')
        shots.append(bytes(arm.presented))
        arm.save('countdown-%d.bmp'%left)
    assert len(set(shots))==6
    msg(0x13,3)
    assert arm.boot_events==[(1,0,0)] and not arm.boot_timer
    msg(1)
    assert (0x103500,128) in arm.released and (0x500000,len(assets)) in arm.released
    assert sum(ptr==0x200000 for ptr,n in arm.released)==1
    print('Power-on callback, 5 to 0, parent transition and cleanup passed')

def test_backlight_recovery(assets):
    for light,initial,target in [(50,9,10),(201,1,0)]:
        arm=Melis(assets)
        arm.msg(0)
        arm.u.mem_write(arm.light+4,struct.pack('<I',light))
        arm.u.mem_write(0x106004,struct.pack('<HH',1500-initial*100,1500))
        def step():
            for _ in range(5):arm.msg(0x13,0x13)
        # Display getter unavailable after filter configuration. Make the
        # emulated desktop getter return -1 for the first two attempts.
        getter=arm.word(0xe1f0005c)
        arm.u.mem_write(0x100100,struct.pack('<2I',0xe3e00000,0xe12fff1e))
        arm.u.mem_write(0xe1f0005c,struct.pack('<I',0x100100))
        step()
        step()
        assert arm.key_queries==[6] and not arm.levels
        arm.u.mem_write(0xe1f0005c,struct.pack('<I',getter))
        step()
        # The real setter silently skips a write when the output is gated.
        arm.u.mem_write(0xe031a8a4,struct.pack('<I',0))
        step()
        assert arm.levels==[target] and arm.word(arm.light)==target
        assert arm.word(0x106004)==(1500<<16)+1500-initial*100
        arm.u.mem_write(0xe031a8a4,struct.pack('<I',0x10000))
        for _ in range(8):step()
        assert arm.levels==[target,target] and arm.key_queries.count(6)==1
        assert arm.word(0x106004)==(1500<<16)+1500-target*100
    print('Backlight filter setup, missed final writes and recovery passed')

def test(extended,assets):
    arm=Melis(assets)
    m=CPU(B/'TEST-stm32f071.bin' if extended else ROOT/'lam01-backup/stm32f071-a.bin')
    m.u.mem_write(R+0x128,bytes((18,42,37)))
    m.u.mem_write(R+0x138,bytes((1,12,21,26)))
    m.u.mem_write(R+0x714,b'\x08')
    m.u.mem_write(R+0x18,b'\x01')
    m.u.mem_write(R+0x82e,b'\x05')
    m.u.mem_write(R+0xd5,b'\x04')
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
    assert arm.key_queries.count(6)==1 and arm.word(arm.light+0xd4)==8
    assert not arm.levels # wait for confirmation before moving
    assert arm.screens==1
    assert arm.word(0x200014)==1  # Auto starts with a 15-minute window.
    # No second splash or hold after the power-on window.
    for row in range(3):
        pos=54+3*((479-130-144*row)*800+528)
        assert arm.presented[pos:pos+3]==b'\xcd\xa6\xa6', 'expected dashboard on first paint'
    arm.save('dashboard-first.bmp')
    for _ in range(15):arm.msg(0x13,0x13)
    assert arm.levels==[5,6,7] and arm.word(arm.light)==7
    assert arm.word(0x106004)==(1500<<16)+800
    # Clear the initialization read before the controlled sample sequence.
    arm.u.mem_write(0x200008,b'\0'*20)
    arm.sent.clear()
    activity=bytes.fromhex('55 aa 02 01 0f 44 bb')
    for i in range(3):
        m.u.mem_write(R+0x724,struct.pack('<H',15+i))
        m.u.mem_write(R+0x36,struct.pack('<H',32-i))
        m.u.mem_write(R+0x12a,bytes([[37,39,42][i]]))
        m.u.mem_write(R+0x71a,struct.pack('<HHH',10,18,24))
        m.pulse(220+i)
        pkt=m.poll()
        arm.rx(pkt)
        assert arm.word(0x10201c)==15+i and arm.word(0x10200c)==32-i
        for _ in range(20):
            arm.msg(0x13,0x13)
            if i==1 and _==9:assert arm.sent==[poll,activity]
        assert arm.word(0x200008)==([1,3,6] if extended else [1,3,5])[i]
        if i==0:assert arm.sent==[poll]
    assert arm.word(0x200008)==(6 if extended else 5)
    assert arm.levels==[5,6,7,8,9,10]
    arm.u.mem_write(arm.light+4,struct.pack('<I',201))
    assert arm.sent.count(activity)==1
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
    arm.tap(730,22)
    arm.tap(739,225)
    assert arm.word(0x200014)==4
    arm.tap(730,22)
    arm.tap(739,265)
    assert arm.word(0x200014)==1
    arm.tap(250,110)
    assert arm.word(0x200018)==1
    arm.tap(227,22)
    assert arm.word(0x200018)==0
    arm.tap(34,22)
    arm.tap(460,318)
    arm.tap(460,318)
    for _ in range(20):arm.msg(0x13,0x13)
    assert arm.levels==[5,6,7,8,9,10,9,8,7] and arm.word(arm.light)==7
    assert arm.word(0x106004)==(1500<<16)+800
    assert bytes.fromhex('55 aa 05 01 44 bb') in arm.sent
    arm.tap(201,318)
    # Missing reply: the first dash appears on all three rows immediately.
    def pixel(x,y):
        offset=54+3*((479-y)*800+x)
        return int.from_bytes(arm.presented[offset:offset+3],'little')
    assert pixel(550,21)==0xff7c72
    assert all(pixel(528,130+144*r)==0xa6a6cd for r in range(3))
    arm.key_ok=False
    arm.rx(pkt)
    for _ in range(20):arm.msg(0x13,0x13)
    assert pixel(550,21)==0x75d7a3
    assert pixel(665,18)==0x69f7b7 and pixel(671,18)==0x121231
    assert all(pixel(528,130+144*r)!=0xa6a6cd for r in range(3))
    assert arm.levels[-1]==7
    arm.key_ok=True
    for _ in range(20):arm.msg(0x13,0x13)
    assert arm.levels[-4:]==[6,5,4,3]
    # A -1 delta from 3 to 2 is a valid step. Both profiles reach level 0
    # at >200. No UART replies are required for light adjustments.
    arm.tap(34,22)
    def light_tick():
        for _ in range(5):arm.msg(0x13,0x13)
    for light,profile,expected in [(201,1,2),(201,1,1),(201,1,0),(201,1,0),
                                   (200,1,0),(201,1,0), # one threshold glitch
                                   (200,0,0),(200,0,1),(200,0,2),(200,0,2),
                                   (201,0,2),(201,0,1),(201,0,0)]:
        arm.u.mem_write(arm.light+4,struct.pack('<II',light,profile))
        prev,n=arm.levels[-1],len(arm.levels)
        light_tick()
        assert len(arm.levels)==n+(prev!=expected)
        assert arm.word(arm.light)==arm.levels[-1]==expected
    assert arm.word(0x106004)==(1500<<16)+1500
    # Test the real key timer using 8 samples. A one-step rounding offset
    # should not cause continuous writes. A display reset must recover.
    arm.als_sample=201
    for _ in range(8):arm.run(0xe0a02268)
    assert arm.word(arm.light+4)==201
    arm.als_sample=1
    arm.run(0xe0a02268)
    assert arm.word(arm.light+4)==176
    for _ in range(7):arm.run(0xe0a02268)
    assert arm.word(arm.light+4)==1
    for _ in range(9):light_tick()
    assert arm.word(arm.light)==8
    arm.u.mem_write(0x106004,struct.pack('<HH',600,1500)) # reads as 9
    n=len(arm.levels)
    light_tick()
    assert len(arm.levels)==n
    arm.u.mem_write(0x106004,struct.pack('<HH',300,1500)) # reads as 12
    for _ in range(4):light_tick()
    assert arm.levels[-4:]==[11,10,9,8]
    assert arm.key_queries.count(6)==1
    arm.tap(201,318)
    # Reproduce expiry of active mode at 09:00 on external power. Execute
    # the STM32 transition and pass the actual event via both stock windows.
    m.u.mem_write(R+0xc8,bytes([2,2,2,2]))
    m.u.mem_write(R+0xd1,b'\x01')
    m.u.mem_write(R+0x128,b'\x09')
    m.u.mem_write(R+0xe0,b'\x01\0')
    m.tx.clear()
    m.call(0x1e40)
    m.call(0x1ea8)
    m.call(0x1fd4)
    assert m.tx==[bytes.fromhex('55 aa 87 02 44 bb')],m.tx
    arm.power_event(m.tx[0])
    assert arm.sent[-1]==bytes.fromhex('55 aa 02 01 15 44 bb')
    arm.rx(pkt)
    queries=len(arm.key_queries)
    for _ in range(20):arm.msg(0x13,0x13)
    assert arm.sent[-1]==poll and len(arm.key_queries)>queries
    assert pixel(550,21)==0x75d7a3
    arm.tap(250,110)
    assert arm.word(0x200018)==1
    arm.power_event(bytes.fromhex('55 aa 87 03 44 bb'))
    assert not arm.power and arm.sent[-1]==bytes.fromhex('55 aa 02 01 14 44 bb')
    arm.power_event(bytes.fromhex('55 aa 87 01 44 bb'))
    assert arm.sent[-1]==bytes.fromhex('55 aa 02 01 13 44 bb')
    arm.check_splash(assets,shutdown=True)
    arm.save('emulated-shutdown.bmp')
    # A missing physical power cut must not latch the splash forever.
    for _ in range(140):arm.msg(0x13,0x13)
    assert arm.sent[-1]==poll and pixel(550,21)==0x75d7a3
    # Missing status at the 30-second boundary must not lose the refresh.
    if not extended:
        arm.u.mem_write(0x200008,struct.pack('<I',29))
        arm.sent.clear()
        for _ in range(20):arm.msg(0x13,0x13)
        assert arm.word(0x200008)>=30 and activity not in arm.sent
        arm.rx(pkt)
        for _ in range(30):arm.msg(0x13,0x13)
        assert arm.sent.count(activity)==1
    arm.msg(1)
    assert arm.ctx==0
    print('ARM926 lifecycle and dashboard passed. Extended:',extended,'render calls:',arm.screens)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets',type=Path,default=B/'artwork-public.dat')
    parser.add_argument('--build',type=Path,default=B)
    args=parser.parse_args()
    B=args.build
    assets=args.assets.read_bytes()
    test_boot(assets)
    test_backlight_recovery(assets)
    test(False,assets)
    test(True,assets)
