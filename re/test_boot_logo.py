"""Decode the installed logo with the factory ARM926 shell code, offline."""
import struct
import tempfile
from pathlib import Path
import unicorn as uni
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_CPU_ARM_926)
from extract import OUT, parse
import lam01_uart as L

def decode(root, blob):
    u=uni.Uc(uni.UC_ARCH_ARM,uni.UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM_926)
    u.mem_map(0,0x600000)
    u.mem_map(0xe8700000,0x40000)
    u.mem_write(0xe8700000,(root/'ramdisk/mod/slib.mod.0').read_bytes())
    shell=(root/'ramdisk/shell.zgj.0').read_bytes()+(root/'ramdisk/shell.zgj.1').read_bytes()
    u.mem_write(0,shell)
    assert shell[0xe3ec:0xe3f4]==struct.pack('<II',0xab54,0xab5c)
    u.mem_write(0x100000,blob)
    def trap(cpu,pc,size,ctx):
        if pc==0x9604:
            assert 0<cpu.reg_read(UC_ARM_REG_R0)<0x10000
            cpu.reg_write(UC_ARM_REG_R0,0x20000)
        else:
            assert cpu.reg_read(UC_ARM_REG_R0) in (0,0x20000)
        cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
    for pc in (0x9604,0x9618):
        u.hook_add(uni.UC_HOOK_CODE,trap,begin=pc,end=pc)
    def call(pc,*args):
        for reg,val in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),args):
            u.reg_write(reg,val)
        u.reg_write(UC_ARM_REG_LR,0x1fff0)
        u.reg_write(UC_ARM_REG_SP,0x7fff0)
        u.emu_start(pc,0x1fff0,timeout=20000000)
        assert u.reg_read(UC_ARM_REG_PC)==0x1fff0 and u.reg_read(UC_ARM_REG_SP)==0x7fff0
        return u.reg_read(UC_ARM_REG_R0)
    # Enter the same AZ10 decompression routine as shell.zgj at 0x13c8.
    n=call(0xa450,0x100000,len(blob))
    assert n==54+800*480*4
    assert call(0xa4ac,0x100000,len(blob),0x300000,n)==0
    return bytes(u.mem_read(0x300000,n))

def test():
    base=(L.OUT/'base.bin').read_bytes()
    image=L.NOR.read_bytes()
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        folder=Path(tmp)/'root'
        index=[]
        parse(image,L.BASE,folder,index)
        blob=(folder/'res/boot_ui/logo.bmp').read_bytes()
        assert blob==image[L.LOGO_START:L.LOGO_START+len(blob)]
        assert (folder/'apps/app_root.axf.0').read_bytes()==(L.OUT.parent/'app_root.patched.text').read_bytes()
        assert image[L.SCRATCH]==base[L.SCRATCH]
        assert image[L.LOGO_END:]==base[L.LOGO_END:]
        bmp=decode(folder,blob)
        assert bmp==L.boot_bitmap(base)
        (L.OUT/'emulated-first-frame.bmp').write_bytes(bmp)
        print('Factory ARM926 decoder reproduced the exact embedded frame.',len(blob),'bytes stored.')
if __name__=='__main__':
    test()
