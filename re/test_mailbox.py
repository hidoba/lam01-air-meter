"""Run the generated transfer script with a fake memory port. No adapter."""
if not __debug__:
    raise RuntimeError("Firmware verification requires assertions. Disable Python -O and PYTHONOPTIMIZE.")
import os
import subprocess
import tempfile
from pathlib import Path
import lam01_uart as L
from unittest.mock import Mock, patch

MOCK = """
set active 0
set reply 0
set idx 0
proc lam01.bus {op addr width args} {
    global active reply frames idx pending image
    if {$op eq "read_memory"} {
        if {$addr < 0x20000000} {return $image($addr)}
        if {$addr == 0x200000d9} {return 0}
        if {$addr == 0x20002024} {return $pending}
        if {$addr == 0x20002000} {return 0x31424d41}
        if {$addr == 0x20002008} {return $active}
        if {$addr == 0x2000200c} {return 0}
        if {$addr == 0x20002010} {return $reply}
        error "unexpected read"
    }
    if {$op ne "write_memory" || $width != 32} {error "unexpected operation"}
    set data [lindex $args 0]
    if {$addr == 0x20002004 && $data == 0x31414d41} {
        if {$pending ne [lindex [lindex $frames 0] 1]} {error "first frame missing"}
        set active 2
        set reply 0x414c
    } elseif {$addr == 0x20002004 && $data == 0} {
        echo DISARMED
    } elseif {$addr == 0x20002010 && $data == 0} {
        set reply 0
    } elseif {$addr == 0x20002024} {
        if {$idx==0 && $active!=0} {error "first frame staged late"}
        set pending $data
    } elseif {$addr == 0x2000200c} {
        set spec [lindex $frames $idx]
        if {$data != [lindex $spec 0] || $pending ne [lindex $spec 1]} {error "frame mismatch"}
        set reply [lindex $spec 2]
        incr idx
    } else {error "unexpected write"}
}
"""

def simulate(tx, corrupt=False, bad_readback=False, cancel=False):
    image=L.MCU.read_bytes()
    text=MOCK
    if bad_readback:
        text=text.replace('return $pending','return [lreplace $pending 0 0 0x1234]')
    for pos in [*L.HOOKS,*range(0x7000,0x7800,4)]:
        width=2 if pos in L.HOOKS else 4
        for offset in range(pos,pos+4,width):
            val=int.from_bytes(image[offset:offset+width],'little')
            if corrupt and offset==0x7000:
                val^=1
            text+=f'set image({0x8000000+offset:#x}) {val:#x}\n'
    text+='set frames {\n'
    for data,ack in tx:
        words=' '.join(hex(int.from_bytes(data[i:i+4],'little')) for i in range(0,len(data),4))
        text+='{%d {%s} %d}\n'%(len(data),words,(ack<<16)+0x414c)
    text+='}\n'+L.script(tx)
    text+='if {$idx != [llength $frames]} {error "missing frames"}\necho COMPLETE\n'
    env=os.environ.copy()
    tools=L.ROOT/'.tools/openocd/usr'
    with tempfile.TemporaryDirectory() as folder:
        f=Path(folder)/'offline.tcl'
        if (tools/'bin/openocd').exists():
            env['LD_LIBRARY_PATH']=str(tools/'lib/x86_64-linux-gnu')
            cmd=[tools/'bin/openocd','-s',tools/'share/openocd/scripts',
                 '-c','noinit; gdb_port disabled; telnet_port disabled; tcl_port disabled',
                 '-f',f,'-c','shutdown']
        else:
            text='proc echo {s} {puts $s}\nproc sleep {ms} {}\n'+text
            cmd=['tclsh',f]
        if cancel:
            (Path(folder)/'cancel').touch()
            text=text.replace('set active 2','set active 0')
        f.write_text(text)
        result=subprocess.run(cmd,cwd=folder,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              timeout=30,text=True)
    if cancel:
        assert 'DISARMED' in result.stdout.splitlines() and 'standby request cancelled' in result.stdout,result.stdout[:500]
    elif bad_readback:
        assert 'Armed.' not in result.stdout and 'initial frame readback failed' in result.stdout,result.stdout[:500]
    elif corrupt:
        assert 'Armed.' not in result.stdout and 'installed bridge differs' in result.stdout,result.stdout[:500]
    else:
        assert not result.returncode and 'COMPLETE' in result.stdout.splitlines(),result.stdout[:500]

def test_handshake():
    for prefix in (b'',b'?',b'boot logs\r\n'):
        link=Mock()
        link.write.return_value=4
        link.read.side_effect=[bytes([b]) for b in prefix+b'LA']+[b'',b'\0',b'\0']
        with patch.object(L.time,'monotonic',side_effect=[i*.01 for i in range(50)]):
            L.handshake(link)
        link.write.assert_called_once_with(b'AMU1')
    with patch.object(L.time,'monotonic',side_effect=[0,0,13]):
        link.read.side_effect=[b'']
        try:
            L.handshake(link)
        except RuntimeError as err:
            assert 'handshake' in str(err)
        else:
            raise AssertionError("silent receiver")
    print('UART prefix, split handshake and silent receiver passed')


if __name__=='__main__':
    test_handshake()
    simulate(list(L.transactions(None,False)),cancel=True)
    simulate(list(L.transactions(None,False)),True)
    simulate(list(L.transactions(None,False)),bad_readback=True)
    simulate(list(L.transactions(None,False)))
    simulate(list(L.transactions(bytes(range(256))*288+bytes(96),False)))
    print('Mailbox script passed bridge mismatch, first frame mismatch, probe and 289-frame transfer')
