"""Generate offline LAM01 TEST candidates only. Never opens a device."""
import subprocess
import argparse, hashlib, lzma, os, struct, sys, tempfile
from pathlib import Path
from extract import ROOT, OUT, verified, parse
sys.path.insert(0,str(ROOT))
from lam01_layout import install_artwork, FILE
D=ROOT/'dashboard'/'build'
os.umask(0o077)
def artifact(name,data):
    if (D/name).exists() and (D/name).samefile(ROOT/'lam01-backup/stm32f071-a.bin'):raise ValueError(name)
    with tempfile.NamedTemporaryFile(dir=D,delete=False) as t:
        t.write(data)
    Path(t.name).replace(D/name)
    return hashlib.sha256(data).hexdigest()+'  '+name+'\n'
def verify_release(code,patched,artwork):
    # Check exactly the bytes to be published in a private staging directory.
    with tempfile.TemporaryDirectory(dir=D) as tmp:
        stage=Path(tmp)
        (stage/'app_root.patched.text').write_bytes(code)
        (stage/'TEST-stm32f071.bin').write_bytes(patched)
        (stage/'assets.dat').write_bytes(artwork)
        subprocess.run([sys.executable, ROOT/'re/check_arm.py','--build',stage,
                        '--assets',stage/'assets.dat'],check=True)
        for bmp in stage.glob('*.bmp'):
            bmp.replace(D/bmp.name)

def branch(src,target,link=False):
    rel=target-src-8
    assert rel%4==0 and -(1<<25)<=rel<(1<<25)
    return (0xeb000000 if link else 0xea000000)|((rel//4)&0xffffff)
def make(artwork=None):
    spi=verified('gd25q64c','51b261688f317d71ceeb80621cfab8dc68c5476a7cda6cd817098c79b3ec3631')
    stm=verified('stm32f071','5a456f5d59338604e7fa0430900054d1219e81e4b69a503b6ec5b4afcf959380')
    hook,ext=[(D/(k+'.bin')).read_bytes() for k in ('hook','enrich')]
    assert len(hook)==4 and stm[0xbe0:0xbe4]==bytes.fromhex('1a212800')
    assert len(ext)<2048 and stm[0x6800:0x7000]==b'\xff'*2048
    patched=bytearray(stm)
    for pos,name,limit in [(0xbe0,'hook',4),(0x2396,'ble_tx',2),(0x3236,'ble_rx',16),
                           (0x4832,'clock_rx',44),(0x4d26,'txhook',4),(0x6800,'enrich',2048)]:
        part=(D/(name+'.bin')).read_bytes()
        assert 0<len(part)<=limit
        patched[pos:pos+len(part)]=part
        print(f'STM32 {name:<10} {pos:#07x} {len(part):4} bytes')
    assert len(patched)==131072 and stm[0x1f000:]==patched[0x1f000:]
    index=[]
    parse(spi,0x24400,OUT/'root',index)
    entry=next(e for e in index if e['path']=='root/apps/app_root.axf')
    first=entry['sections'][0]
    code=bytearray((OUT/'root/apps/app_root.axf.0').read_bytes())
    payload=(D/'scene.bin').read_bytes()
    syms={x[2]:int(x[0],16) for line in (D/'melis.sym').read_text().splitlines() if len(x:=line.split())==3}
    assert len(payload)<0x1fae8-0x12404 and len(code)==first['size']==0x38694
    # Keep the trailing literal pool. The window constructor at 0x208b4
    # still loads the Orange table from 0x2053c, behind its own entry.
    code[0x12404:0x1fae8]=payload+bytes(0x1fae8-0x12404-len(payload))
    code[0x1faec:0x2053c]=bytes(0x2053c-0x1faec)
    assert struct.unpack_from('<I',code,0x2053c)==(0xe1800000,)
    for pc in range(0,len(code),4):
        if 0x12404<=pc<0x208b4:continue
        x=struct.unpack_from('<I',code,pc)[0]
        if x&0x0f7f0000==0x051f0000:
            literal=pc+8+(x&0xfff)*(1 if x&0x800000 else -1)
            assert not 0x12404<=literal<0x2053c,(hex(pc),hex(literal))
    # Retire the theme countdown and its overlaid bitmap, and an uncalled
    # touch routine (the power callback consumes touch without dispatch).
    retired=((0xa794,0xa968),(0xaa10,0xaa44),(0xb2e4,0xb4f4))
    for pc in range(0,len(code),4):
        if any(lo<=pc<hi for lo,hi in retired):continue
        x=struct.unpack_from('<I',code,pc)[0]
        if x&0xe000000==0xa000000:
            target=pc+8+4*(((x&0xffffff)^0x800000)-0x800000)
        elif x&0x0f7f0000==0x051f0000:
            target=pc+8+(x&0xfff)*(1 if x&0x800000 else -1)
        else:target=x
        if any(lo<=target<hi for lo,hi in retired):
            assert target==0xa794 and pc in (0xaa48,0xb720,0xb74c),hex(pc)
    for lo,hi in retired:code[lo:hi]=bytes(hi-lo)
    struct.pack_into('<I',code,0xa794,branch(0xa794,syms['boot_frame']))
    struct.pack_into('<I',code,0xaa10,branch(0xaa10,0xaa44))
    # Keep the existing callback address, layer and UART workers.
    struct.pack_into('<I',code,0x1fae8,branch(0x1fae8,syms['scene']))
    for pos,orig,repl in ((0xb554,0xe3a0007c,0xe3a00080),
                          (0xb570,0xe3a0207c,0xe3a02080),
                          (0xb678,0xe3a0107c,0xe3a01080),
                          (0xb64c,0xebfffc0c,branch(0xb64c,syms['boot_release'],True)),
                          (0xc8ac,0xebfffe6f,branch(0xc8ac,syms['receive'],True)),
                          # Keep parent handles valid, park the legacy digits layer hidden.
                          (0xd638,0xe3a01000,0xe3a01003),(0xd640,0xe5942000,branch(0xd640,0xd718)),
                          (0xdd8c,0xe2400e1e,0xe3a00000),(0xdda0,0xe0800080,0xe1a00000)):
        if struct.unpack_from('<I',code,pos)[0]!=orig:raise ValueError(hex(pos))
        struct.pack_into('<I',code,pos,repl)
    # Recover space in the original LZMA slot from unused audio metadata.
    # Preserve the table address, stride, terminators and every adjacent byte.
    genres=code[0x35a48:0x36700]
    assert len(genres)==148*22 and genres.startswith(b'Blues\0') and genres[-22:].startswith(b'Synthpop\0')
    code[0x35a48:0x36700]=bytes(len(genres))
    comp=bytes.fromhex('5d00800000')+lzma.compress(code,format=lzma.FORMAT_RAW,filters=[dict(id=lzma.FILTER_LZMA1,preset=9,dict_size=32768,lc=3,lp=0,pb=2)])
    start=first['offset'];size=first['stored'];hdr=first['header']
    print('Original section slot',size,'compressed replacement',len(comp))
    if len(comp)>size:raise ValueError('Replacement would overlap the next section')
    image=bytearray(spi)
    image[start:start+size]=comp+bytes(size-len(comp))
    struct.pack_into('<I',image,hdr+4,len(comp))
    assert len(image)==8388608 and spi[:hdr+4]==image[:hdr+4] and spi[hdr+8:start]==image[hdr+8:start] and spi[start+size:]==image[start+size:]
    assert hdr==0x24790 and start==0x1331a8
    if artwork is not None:
        install_artwork(image,artwork)
    # Re-extract the full candidate and compare every file/section.
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        folder=Path(tmp)/'root'; readback=[]
        parse(bytes(image),0x24400,folder,readback)
        assert len(readback)==len(index)+bool(artwork)
        files=[f for f in folder.rglob('*') if f.is_file()]
        for f in files:
            rel=f.relative_to(folder)
            if str(rel)==FILE:expected=artwork
            elif str(rel)=='apps/app_root.axf.0':expected=code
            else:expected=(OUT/'root'/rel).read_bytes()
            if f.read_bytes()!=expected:raise ValueError(rel)
        print('Re-extracted and compared',len(files),'payloads')
    name='TEST-gd25q64c.bin' if artwork is None else 'AIR-METER-gd25q64c.bin'
    if artwork is not None:
        verify_release(code,patched,artwork)
    sums=artifact('TEST-stm32f071.bin',patched)
    sums+=artifact(name,image)
    artifact('app_root.patched.text',code)
    artifact('TEST-SHA256SUMS' if artwork is None else 'AIR-METER-SHA256SUMS',sums.encode('ascii'))
    print(sums)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artwork', type=Path)
    args=parser.parse_args()
    make(args.artwork.read_bytes() if args.artwork else None)
