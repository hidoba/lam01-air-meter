from capstone import *
import struct,sys,re
from pathlib import Path
src=Path('re/local/root')
paths={'s':Path('lam01-backup/stm32f071-a.bin'),'a':src/'apps/app_root.axf.0','d':src/'mod/desktop.mod.0','t':src/'drv/touchpanel.drv.0','i':src/'apps/init.axf.0','l':src/'drv/display.drv.0','u':src/'drv/uart.drv.0','o':src/'mod/orange.mod.0'}
def dis(key,lo=0,hi=0):
 b=paths[key].read_bytes()
 thumb=key=='s'
 hi=hi or (0x6690 if thumb else len(b))
 if thumb:lo=max(lo,0xc0)
 md=Cs(CS_ARCH_ARM,CS_MODE_THUMB|CS_MODE_MCLASS if thumb else CS_MODE_ARM)
 md.skipdata=True
 for a,size,op,arg in md.disasm_lite(b[lo:hi],lo):
    if op=='ldr' and re.search(r'\[pc, #-?(?:0x[0-9a-f]+|[0-9]+)\]$',arg):
        x=(a+(4 if thumb else 8))&~3
        x+=int(arg.split('#')[-1][:-1],0)
        if 0<=x<=len(b)-4:arg=arg.split(',')[0]+', =%08x'%struct.unpack_from('<I',b,x)[0]
    elif not thumb and op in ['add','sub'] and ', pc, #' in arg:
        try:
            x=a+8+int(arg.split('#')[1],0)*(1 if op=='add' else -1)
            if 0<=x<len(b):arg=arg.split(',')[0]+', @%x'%x+(' '+repr(b[x:x+45].split(b'\x00')[0]) if 32<=b[x]<127 else '')
        except ValueError:pass
    yield f'{a:04x} {op} {arg}'.replace('#0x','').replace('0x','').replace('#','').replace(', ',',')
if __name__=='__main__':
 if len(sys.argv)>1: print('\n'.join(dis(sys.argv[1],*[int(v,16) for v in sys.argv[2:]])))
 else:
    for key in paths:Path('re/local/'+key+'.asm').write_text('\n'.join(dis(key))+'\n')
