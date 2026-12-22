"""Offline execution of both UART patches. No USB, SWD or physical flash."""
import struct
import unicorn as uni
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR)
from extract import fex
from replay import CPU, F, R
import lam01_uart as L

BASE=0x80400000
UART=0x01c25800
J=L.SCRATCH.start
def word(n):
    return struct.pack('<I',n)
def boot(flash,stream=b'',cut=None,fail=False,spi_error=None):
    cpu=uni.Uc(uni.UC_ARCH_ARM,uni.UC_MODE_ARM)
    cpu.ctl_set_cpu_model(uni.arm_const.UC_CPU_ARM_926)
    for addr,n in [(BASE,0x20000),(0x80af0000,0x10000),(0x81000000,0x210000),(0x01c20000,0x10000)]:
        cpu.mem_map(addr,n)
    cpu.mem_write(BASE,bytes(flash[L.START:L.STOP]))
    cpu.mem_write(UART+20,word(0x60))
    cpu.reg_write(UC_ARM_REG_SP,0x80affff0)
    tx=bytearray()
    sent=iter(stream)
    ops=[]
    armed=False
    status=[]
    def on_send(c,access,addr,size,value,ctx):
        if c.mem_read(UART+12,1)[0]==3:
            tx.append(value)
    cpu.hook_add(uni.UC_HOOK_MEM_WRITE,on_send,begin=UART,end=UART)
    def ret(v=0):
        cpu.reg_write(UC_ARM_REG_R0,v)
        cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
    def intercept(c,pc,size,ctx):
        nonlocal armed
        if pc==BASE+0xd128:
            status.append('mount')
            return ret(42)
        if pc==BASE+0x9520:
            status.append('fel')
            return c.emu_stop()
        if pc!=BASE+0xbb58:
            return ret(next(sent,0xffffffff))
        n,p,count,dest=[c.reg_read(k) for k in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        data=c.mem_read(p,n)
        cmd=data[0]
        if cmd==spi_error:return ret(1)
        if cmd in (5,0x9f):
            c.mem_write(dest,b'\0' if cmd==5 else bytes.fromhex('c84017'))
        elif cmd==6:
            armed=True
        else:
            addr=int.from_bytes(data[1:4],'big')
            if cmd==3:
                assert count==4096 and addr%4096==0
                c.mem_write(dest,bytes(flash[addr:addr+count]))
                return ret()
            assert armed and cmd in (2,32) and not count
            assert addr&~4095 in L.ORDER or J<=addr<L.SCRATCH.stop
            armed=False
            ops.append((cmd,addr))
            if cmd==32:
                assert addr%4096==0
                flash[addr:addr+4096]=b'\xff'*4096
            else:
                assert n==260 and addr%256==0
                flash[addr:addr+256]=bytes(x&y for x,y in zip(flash[addr:addr+256],data[4:]))
            if (cmd,addr)==cut:
                status.append('cut')
                return c.emu_stop()
        ret()
    for addr in [BASE+0xd128,BASE+0x9520,BASE+0xbb58,L.symbols('service')['getbyte']]:
        cpu.hook_add(uni.UC_HOOK_CODE,intercept,begin=addr,end=addr)
    cpu.emu_start(BASE+0x85b4,BASE+0x85b8,timeout=20000000)
    assert status==(['cut'] if cut else ['fel'] if fail else ['mount']),status
    if not cut and not fail:
        assert cpu.reg_read(UC_ARM_REG_R0)==42
        assert cpu.reg_read(UC_ARM_REG_SP)==0x80affff0
    return bytes(tx),ops

def bridge():
    m=CPU(L.MCU)
    u=m.u
    calls=[]
    def skip(c,pc,size,ctx):
        calls.append(pc-F)
        c.reg_write(UC_ARM_REG_PC,c.reg_read(UC_ARM_REG_LR))
    for _,old in L.HOOKS.values():
        u.hook_add(uni.UC_HOOK_CODE,skip,begin=F+old,end=F+old)
    def call(name):
        m.call(L.symbols('bridge')[name]-F)
    def get(off):
        return int.from_bytes(u.mem_read(R+0x2000+off,4),'little')
    def put(off,v):
        u.mem_write(R+0x2000+off,word(v))
    def ack(status):
        for b in word(status<<16|0x414c):
            u.mem_write(0x40004824,word(b))
            call('rx')
        assert get(16)==status<<16|0x414c
    def pump(n):
        sent=bytearray()
        for i in range(n):
            u.mem_write(0x40004828,word(0x100))
            call('pump')
            sent.append(int.from_bytes(u.mem_read(0x40004828,4),'little'))
        return bytes(sent)
    for name in ('cold','uart_init','rx','send_stock','timer','pump'):
        call(name)
    assert calls==[0x1ac4,0x2524,0x184,0x25f4,0x1ddc,0x57f0]
    assert get(0)==0x31424d41 and not get(8)
    u.mem_write(0x4000481c,word(128))
    put(4,0x31414d41)
    call('uart_init')
    assert get(8)==1 and pump(4)==b'AMU1'
    # Queue the last byte of the boot ACK during the trigger retry branch.
    # Unicorn has no NVIC here, so dispatch the pending RX as soon as unmasked.
    from unicorn.arm_const import UC_ARM_REG_PRIMASK
    for b in word(0x414c)[:3]:
        u.mem_write(0x40004824,word(b))
        call('rx')
    pending=[]
    def interrupt(c,access,addr,size,val,ctx):
        assert c.reg_read(UC_ARM_REG_PRIMASK)==1
        pending.append(True)
        c.mem_write(0x40004824,word(0))
        c.mem_write(0x4000481c,word(128|32))
    hook=u.hook_add(uni.UC_HOOK_MEM_READ,interrupt,begin=R+0x2018,end=R+0x2018)
    put(20,25)
    u.mem_write(0x40004828,word(0x100))
    call('pump')
    u.hook_del(hook)
    assert pending and not u.reg_read(UC_ARM_REG_PRIMASK)
    assert bytes(u.mem_read(0x40004828,4))==word(0x100)
    call('rx')
    u.mem_write(0x4000481c,word(128))
    assert get(8)==2 and not get(24) and get(16)==0x414c
    calls.clear()
    call('send_stock')
    assert not calls
    for data,status in [(bytes(range(256))+b'abcd',1),(b'AMX1',0x6001)]:
        u.mem_write(R+0x2024,data)
        put(12,len(data))
        assert pump(len(data))==data and not get(12)
        ack(status)
    assert get(8)==0
    put(8,2)
    put(20,4000)
    call('timer')
    assert not get(8)
    print('STM32 normal dispatch, arm, trigger, data, acknowledgments and timeout passed')

def main():
    src=(L.OUT/'base.bin').read_bytes()
    seed=L.NOR.read_bytes()
    key=L.secret()
    assert L.seed(src,key)==seed and L.bridge()==L.MCU.read_bytes()
    assert list(fex(seed[0x607c:]))==list(fex(src[0x607c:]))
    assert L.checksum(seed[L.START:L.STOP])==struct.unpack_from('<I',seed,L.START+12)[0]
    bridge()
    # Synthetic second build, same artwork. Change one byte of the expanded app.
    import lzma
    from lam01_update import LENGTH,START,END
    filters=[dict(id=lzma.FILTER_LZMA1,preset=9,dict_size=32768,lc=3,lp=0,pb=2)]
    raw=bytearray(lzma.decompress(src[START+5:START+struct.unpack_from('<I',src,LENGTH)[0]],format=lzma.FORMAT_RAW,filters=filters))
    raw[-1]^=1
    packed=src[START:START+5]+lzma.compress(raw,format=lzma.FORMAT_RAW,filters=filters)
    assert len(packed)<=END-START,len(packed)
    dst=bytearray(src)
    dst[START:END]=packed.ljust(END-START,b'\0')
    dst[LENGTH:LENGTH+4]=word(len(packed))
    target=L.seed(bytes(dst),key)
    def wire(packet,apply=False):
        tx=list(L.transactions(packet,apply))
        return (b'AMU1'+b''.join(d for d,_ in tx),
                word(0x414c)+b''.join(word(ack<<16|0x414c) for _,ack in tx))
    packet=L.package(src,dst,key,apply=True)
    check,_=wire(L.package(src,dst,key))
    data,acks=wire(packet,True)
    flash=bytearray(seed)
    assert boot(flash)==(b'',[])
    probe,reply=wire(None)
    assert boot(flash,probe)==(reply,[])
    assert boot(flash,check)==(acks[:-4]+word(0x6001414c),[])
    for bad in [data[:100],data[:8]+bytes([data[8]^1])+data[9:],
                wire(packet[:-1]+bytes([packet[-1]^1]),True)[0],check[:-4]+b'AMW1']:
        out,ops=boot(flash,bad)
        assert not ops and out.endswith(word(0x7fff414c))
    assert flash==seed
    print('BT1 idle, probe, check, truncation, CRC, MAC and mode enforcement passed')
    torn=bytearray(seed)
    boot(torn,data,cut=(32,J))
    torn[J+100:J+4096]=bytes(3996)
    assert boot(torn)==(b'',[(32,J)]) and L.collect(torn)==L.collect(seed)
    boot(flash,data,cut=(2,J+4096))
    assert boot(flash)==(b'',[]) and L.collect(flash)==L.collect(seed)
    boot(flash,data,cut=(32,L.changes(src,dst)[0]))
    assert flash[J:J+4]==b'AMJ1'
    before=bytes(flash)
    for cmd in (5,0x9f):
        assert boot(flash,fail=True,spi_error=cmd)==(b'',[]) and flash==before
    for offset in (0,1,2,3,4096):
        corrupted=bytearray(flash)
        corrupted[J+offset]^=1
        assert boot(corrupted,fail=True)==(b'',[])
    assert boot(flash)[1] and L.collect(flash)==L.collect(target)
    assert boot(flash)==(b'',[])
    torn=bytearray(flash)
    torn[J:J+4]=b'AMJ\xff'
    assert boot(torn)==(b'',[(32,J)]) and L.collect(torn)==L.collect(target)
    torn[J:J+4]=b'AMJ\xff'
    torn[J+4096]^=1
    assert boot(torn,fail=True)==(b'',[])
    print('Interrupted first and final marker erases accepted only known intact endpoints')
    assert boot(flash,data)[1]==[]
    flash[L.SCRATCH]=seed[L.SCRATCH]
    assert flash==target
    print('Interrupted staging, publication recovery, damaged journal and stale source passed')
    out,ops=boot(flash,wire(L.package(dst,src,key,apply=True),True)[0])
    assert out==acks and ops
    flash[L.SCRATCH]=seed[L.SCRATCH]
    assert flash==seed
    print('Reverse update, readback and all protected bytes passed')

if __name__=='__main__':
    main()
