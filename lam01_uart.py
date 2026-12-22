"""Offline BT1/STM32 builder and authenticated LAM01 dashboard UART client."""
import argparse
import binascii
import hashlib
import lzma
import os
from pathlib import Path
import secrets
import shutil
import struct
import subprocess
import tempfile
import time

from lam01_layout import ART_START, BASE
from lam01_update import (ROOT, V1, ORDER, SECTOR, sha, validate, factory, changes)

OUT = ROOT / 'dashboard/build/uart'
KEY = ROOT / '.private/lam01-uart.key'
NOR = OUT / 'UART-gd25q64c.bin'
MCU = OUT / 'UART-stm32f071.bin'
START, STOP = 0x6000, 0x17600
SCRATCH = slice(0x6a0000, 0x6b4000)
STM_HASH = '5a456f5d59338604e7fa0430900054d1219e81e4b69a503b6ec5b4afcf959380'
HOOKS = {0x6608: ('cold', 0x1ac4), 0x1cc2: ('uart_init', 0x2524),
         0x6320: ('rx', 0x184), 0x632a: ('radio_rx', 0x4758),
         0x08ea: ('send_stock', 0x25f4),
         0x61fc: ('timer', 0x1ddc), 0x660c: ('pump', 0x57f0)}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def secret(create=False):
    if create and not KEY.exists():
        KEY.parent.mkdir(mode=0o700, exist_ok=True)
        with KEY.open('xb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(secrets.token_bytes(32))
    key = KEY.read_bytes()
    require(len(key) == 32 and not KEY.stat().st_mode & 0o077, 'Check local UART key permissions and size')
    return key


def symbols(name, objects=None):
    objects=objects or OUT
    return {parts[2]: int(parts[0], 16) for line in (objects / (name+'.sym')).read_text().splitlines()
            if len(parts := line.split()) == 3}


def thumb_bl(pc, target):
    delta = target - pc - 4
    require(-0x400000 <= delta < 0x400000 and not delta & 1, 'Invalid Thumb call')
    return struct.pack('<HH', 0xf000 | ((delta >> 12) & 2047), 0xf800 | ((delta >> 1) & 2047))


def bridge(objects=None):
    objects=objects or OUT
    src = (ROOT / 'lam01-backup/stm32f071-a.bin').read_bytes()
    require(sha(src) == STM_HASH and src == (ROOT / 'lam01-backup/stm32f071-b.bin').read_bytes(),
            'STM32 backup mismatch')
    code = (objects / 'bridge.bin').read_bytes()
    names = symbols('bridge', objects)
    image = bytearray(src)
    require(0 < len(code) < 2048 and src[0x7000:0x7800] == b'\xff'*2048, 'Bridge space')
    image[0x7000:0x7000+len(code)] = code
    for pc, (name, old) in HOOKS.items():
        dest = names[name]-0x08000000
        require(0x7000 <= dest < 0x7000+len(code) and src[pc:pc+4] == thumb_bl(pc, old), name)
        image[pc:pc+4] = thumb_bl(pc, dest)
    return bytes(image)


def checksum(bt):
    words = list(struct.unpack('<%dI' % (len(bt)//4), bt))
    words[3] = 0x5f0a6c39
    return sum(words) & 0xffffffff


LOGO_ENTRY=0x276fc
LOGO_START=0x6c0000
LOGO_END=0x7e0000


def boot_bitmap(data):
    """Serialize the existing startup frame in the shell's 32-bit top-down format."""
    font,frame=struct.unpack_from('<II',data,ART_START+8)
    require(frame==800*480*2,'Invalid startup frame size')
    start=ART_START+20+font
    raw=bytearray(54+2*frame)
    struct.pack_into('<2sIIIIiiHHII',raw,0,b'BM',len(raw),0xffffffff,54,40,800,-480,1,32,0,len(raw)-54)
    for i,(pixel,) in enumerate(struct.iter_unpack('<H',data[start:start+frame])):
        r,g,b=pixel>>11,(pixel>>5)&63,pixel&31
        struct.pack_into('4B',raw,54+i*4,b<<3|b>>2,g<<2|g>>4,r<<3|r>>2,255)
    return bytes(raw)


def boot_logo(data):
    # The shell opens logo.bmp before the app or its first timer exists.
    # Preserve the old extent and use only empty space beyond the UART journal.
    old,size,raw=struct.unpack_from('<III',data,LOGO_ENTRY)
    require((BASE+old,size,raw)==(0x4f16a8,3408,3408)
            and data[LOGO_ENTRY+20:LOGO_ENTRY+28]==b'logo.bmp'
            and SCRATCH.stop<=LOGO_START and not any(data[LOGO_START:LOGO_END]),
            'Unexpected boot logo or free space')
    bmp=boot_bitmap(data)
    filters=[dict(id=lzma.FILTER_LZMA1,dict_size=65536,lc=3,lp=0,pb=2,preset=6)]
    prefix=b'AZ10'+struct.pack('<IBI',len(bmp),0x5d,65536)
    require(data[BASE+old:BASE+old+13]==prefix,'Factory logo codec mismatch')
    blob=prefix+lzma.compress(bmp,format=lzma.FORMAT_RAW,filters=filters)
    require(len(blob)<=LOGO_END-LOGO_START and
            lzma.decompress(blob[13:],format=lzma.FORMAT_RAW,filters=filters)==bmp,
            'Invalid boot logo size or stream')
    image=bytearray(data)
    image[LOGO_START:LOGO_START+len(blob)]=blob
    struct.pack_into('<III',image,LOGO_ENTRY,LOGO_START-BASE,len(blob),len(blob))
    used=struct.unpack_from('<I',data,BASE+0x18)[0]
    struct.pack_into('<I',image,BASE+0x18,used-size+len(blob))
    return bytes(image)


def seed(data, key, objects=None):
    objects=objects or OUT
    stock = factory()
    validate(data, stock)
    require(data[0x500000:0x500008] == b'LAM01V2\0' and not any(data[SCRATCH]), 'Need v2 artwork and free journal')
    bt = bytearray(data[START:STOP])
    code = (objects/'service.bin').read_bytes()
    require(len(key) == 32 and 0 < len(code) <= 0x3fc0 and bt[0x4000:0x8000] == bytes([255])*0x4000
            and symbols('service', objects)['start'] == 0x80404000, 'BT1 layout')
    require(checksum(bt) == struct.unpack_from('<I',bt,12)[0] == 0x8a775477
            and bt[0x85b4:0x85b8] == bytes.fromhex('db1200eb'), 'BT1 revision')
    bt[0x4000:0x4000+len(code)] = code
    bt[0x7fc0:0x7fe0] = key
    struct.pack_into('<I',bt,0x85b4,0xeb000000 | (((0x4000-0x85bc)//4)&0xffffff))
    struct.pack_into('<I',bt,12,checksum(bt))
    return boot_logo(data[:START]+bt+data[STOP:])


def collect(data):
    return b''.join(data[i:i+SECTOR] for i in ORDER)


def tag(key, data):
    return hashlib.blake2s(data, key=key).digest()


def package(source, target, key, *, apply=False):
    """Both inputs are ordinary v1 build images, before BT1 installation."""
    stock = factory()
    for data in (source, target):
        validate(data, stock)
        require(data[0x500000:0x500008] == b'LAM01V2\0', 'Expected dashboard artwork')
    require(set(changes(source, target)) <= set(ORDER), 'UART updates only the application, keep artwork unchanged')
    # The boot logo's MINFS space count shares the application header sector.
    # Reconstruct the physical source and preserve all of its non-app bytes.
    installed=boot_logo(source)
    updated=bytearray(target)
    updated[BASE+0x18:BASE+0x1c]=installed[BASE+0x18:BASE+0x1c]
    content = b'AMJ1'+tag(key, collect(installed))+struct.pack('<I',int(apply))+bytes(24)+collect(updated)
    return content+tag(key,content)


def frames(packet):
    require(len(packet) == 18*4096+96, 'Wrong packet length')
    for seq,offset in enumerate(range(0,len(packet),256)):
        frame = struct.pack('<H256s',seq,packet[offset:offset+256])
        yield frame+struct.pack('<H',binascii.crc_hqx(frame,0xffff))


def transactions(packet, apply):
    if packet is None:
        yield b'\xff\xff',0x6001
        return
    for index,f in enumerate(frames(packet)):
        yield f, index+1 if index<288 else 0x6000
    yield (b'AMW1',0x6002) if apply else (b'AMX1',0x6001)


def handshake(link):
    # Boot output may precede the reply. Read through the last ACK byte
    # without consuming the next frame or retriggering on a partial ACK.
    deadline=time.monotonic()+12
    retry=0
    received=b''
    while (now:=time.monotonic())<deadline:
        if now>=retry:
            require(link.write(b'AMU1')==4,'Incomplete trigger')
            retry=now+0.15
        byte=link.read(1)
        if byte:
            received=(received+byte)[-4:]
            if received==b'LA\0\0':
                return
            if received.endswith((b'L',b'LA',b'LA\0')):
                retry=time.monotonic()+0.5
    raise RuntimeError('No boot receiver handshake')


def direct(port, tx):
    import serial
    with serial.Serial(port,9600,timeout=0.15,write_timeout=2,exclusive=True) as link:
        link.reset_input_buffer()
        handshake(link)
        for data,expected in tx:
            link.timeout = 45 if expected>=0x6000 else 3
            if link.write(data)!=len(data) or link.read(4)!=struct.pack('<2sH',b'LA',expected):
                raise RuntimeError(f'Missing acknowledgment {expected:#x}. Check device before retrying')


def script(tx):
    text = (ROOT/'uart/mailbox.tcl').read_text() + '\n'
    image=bridge()
    for pos in [*HOOKS, *range(0x7000,0x7800,4)]:
        if pos in HOOKS:
            for n in (pos,pos+2):
                value=struct.unpack_from('<H',image,n)[0]
                text+=f'check_word {0x8000000+n:#x} 16 {value:#x}\n'
        else:
            word=struct.unpack_from('<I',image,pos)[0]
            text+=f'check_word {0x8000000+pos:#x} 32 {word:#x}\n'
    for index,(data,expected) in enumerate(tx):
        words = struct.unpack('<%dI'%((len(data)+3)//4), data+bytes(-len(data)%4))
        if index==0:
            text+='wait_boot {%s}\n'%' '.join(hex(v) for v in words)
            words=()
        text += 'send_frame %d {%s} 0x%08x\n'%(len(data),' '.join(hex(v) for v in words),expected<<16|0x414c)
    return text+'echo LAM01_UART_OK\n'


def swd(tx):
    tools=ROOT/'.tools/openocd/usr'
    serial=os.getenv('LAM01_DAP_SERIAL')
    if not serial and (ROOT/'stm32_read.py').exists():
        from stm32_read import SERIAL
        serial=SERIAL
    require(serial,'Set LAM01_DAP_SERIAL to the probe serial')
    serials=[f.with_name('serial').read_text().strip() for f in Path('/sys/bus/usb/devices').glob('*/idVendor')
             if f.read_text().strip()=='0d28' and f.with_name('idProduct').read_text().strip()=='0204']
    require(serials==[serial], 'Expected only the configured NanoDAP')
    with tempfile.TemporaryDirectory(dir=OUT) as folder:
        path=Path(folder)/'send.tcl'
        path.write_text(script(tx))
        cmd=['openocd']
        env=os.environ.copy()
        if (tools/'bin/openocd').exists():
            cmd=[tools/'bin/openocd','-s',tools/'share/openocd/scripts']
            env['LD_LIBRARY_PATH']=str(tools/'lib/x86_64-linux-gnu')
        cmd+=['-f',ROOT/'uart/swd.cfg','-c','init; lam01_check','-f',path,'-c','shutdown']
        # Never echo the Tcl payload or a dump of target memory to the console.
        log=Path(folder)/'openocd.log'
        with log.open('wb') as output, subprocess.Popen(cmd,cwd=folder,env=env,
                stdout=output,stderr=subprocess.STDOUT,start_new_session=True) as proc:
            try:
                begin=time.monotonic()
                offset=0
                while proc.poll() is None:
                    logdata=log.read_bytes()
                    end=logdata.rfind(b'\n')+1
                    for line in logdata[offset:end].splitlines():
                        if line.startswith((b'LAM01: Armed.', b'LAM01: Receiver answered.', b'LAM01: ACK ')):
                            print(line.decode('ascii',errors='replace')[:80],flush=True)
                    offset=end
                    if time.monotonic()-begin>540:
                        raise TimeoutError('SWD bridge timeout. Check the meter before retrying.')
                    time.sleep(0.1)
            finally:
                if proc.poll() is None:
                    # Ctrl-C goes to the host only. Give OpenOCD time to
                    # clear the standby flag before closing the adapter.
                    (Path(folder)/'cancel').touch()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        lines=log.read_text(errors='replace').splitlines()
        if proc.returncode or 'LAM01_UART_OK' not in lines or any('Error :' in x for x in lines):
            raise RuntimeError('SWD bridge failed. '+ '\n'.join(x[:140] for x in lines
                if 'LAM01:' in x or 'Error :' in x)[-600:])


def audit(source):
    """Report one-time bootstrap differences against archived inputs. No hardware."""
    current=source.read_bytes()
    validate(current,factory())
    base=(OUT/'base.bin').read_bytes()
    nor=seed(base,secret())
    mcu=bridge()
    manifest=(OUT/'SHA256SUMS').read_text().splitlines()
    for path,blob in ((NOR,nor),(MCU,mcu),(OUT/'base.bin',base)):
        require(path.read_bytes()==blob and sha(blob)+'  '+path.name in manifest,
                'Rebuild required for '+path.name)
    stock_mcu=(ROOT/'lam01-backup/stm32f071-a.bin').read_bytes()
    print('Offline comparison only. Live chip contents are unknown.')
    print('Expected prior NOR',sha(current))
    for name,before,after,unit in [('NOR',current,nor,4096),('STM32',stock_mcu,mcu,2048)]:
        offsets=[i for i in range(0,len(before),unit) if before[i:i+unit]!=after[i:i+unit]]
        print(name,sha(after),len(offsets),'changed blocks of',unit,'bytes')
        print(' '.join(hex(i) for i in offsets))


def publish(stage, destination):
    # Never overwrite the only archived base or its matching object files.
    previous = None
    if destination.exists():
        previous = Path(tempfile.mkdtemp(prefix='uart-previous-', dir=destination.parent))/'uart'
        destination.rename(previous)
    try:
        stage.rename(destination)
    except BaseException:
        if previous is not None and not destination.exists():
            previous.rename(destination)
        raise
    if previous is not None:
        print('Previous UART build preserved at', previous)


def build(data, compile_objects):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.uart-', dir=OUT.parent) as tmp:
        stage = Path(tmp)/'uart'
        stage.mkdir()
        if compile_objects:
            subprocess.run(['bash', 'uart/compile.sh', stage], cwd=ROOT, check=True)
        else:
            for name in ('bridge', 'service'):
                for ext in ('.bin', '.sym', '.elf'):
                    shutil.copyfile(OUT/(name+ext), stage/(name+ext))
        nor=seed(data,secret(True),stage)
        mcu=bridge(stage)
        lines=''
        for path,blob in ((NOR,nor),(MCU,mcu),(OUT/'base.bin',data)):
            candidate = stage/path.name
            candidate.write_bytes(blob)
            require(candidate.read_bytes()==blob, 'Staging mismatch for '+path.name)
            lines+=sha(blob)+'  '+path.name+'\n'
        (stage/'SHA256SUMS').write_text(lines)
        publish(stage, OUT)
        print(lines,end='')


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['build','audit','plan','probe','check','apply'])
    parser.add_argument('--compile',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--source',type=Path,help='Exact base dashboard installed, before adding UART service')
    parser.add_argument('--target',type=Path,default=V1)
    parser.add_argument('--confirm',help='Full SHA-256 printed by plan')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--swd',action='store_true',help='NanoDAP and UART bridge firmware')
    mode.add_argument('--port',help='Direct TTL only with MCU UART electrically isolated')
    args=parser.parse_args()
    if args.action=='audit':
        require(args.source is not None,'Specify --source with the prior ordinary NOR image')
        audit(args.source)
        return
    if args.action=='build':
        data=args.target.read_bytes()
        require(sha(data)+'  '+args.target.name in args.target.with_name('AIR-METER-SHA256SUMS').read_text().splitlines(),
                'Check dashboard manifest')
        build(data,args.compile)
        return
    packet=None
    if args.action!='probe':
        require(args.source is not None,'Specify --source with the archived base.bin')
        src,target=args.source.read_bytes(),args.target.read_bytes()
        if args.target.resolve()==V1.resolve():
            require(sha(target)+'  '+V1.name in V1.with_name('AIR-METER-SHA256SUMS').read_text().splitlines(),
                    'Dashboard manifest mismatch')
        packet=package(src,target,secret(),apply=args.action=='apply')
        print('Dashboard SHA-256',sha(target),'UART bytes',len(packet),flush=True)
        if args.action=='plan':return
        if args.action=='apply':
            require(args.confirm==sha(target) and src!=target,'Require a changed target and exact --confirm digest')
    require(args.swd or args.port,'Select --swd or --port')
    tx=transactions(packet,args.action=='apply')
    if args.swd:swd(tx)
    else:direct(args.port,tx)
    print('UART completed:',args.action)


if __name__=='__main__':
    main()
