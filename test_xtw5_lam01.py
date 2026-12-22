"""Offline-only protocol simulator. All calls to the USB opener are replaced."""
from contextlib import nullcontext
from pathlib import Path
import os
import struct
import shutil
import tempfile
import unittest
from unittest.mock import patch
import xtw5_lam01 as tool
import xtw5_read as xtw


class Adapter:
    serial_number = "mock-xtw"
    def __init__(self, data, fault=None):
        self.data = bytearray(data)
        self.fault = fault
        self.pending = b""
        self.active = False
        self.erase = []
        self.writes = self.reads = 0

    def write(self, ep, packet, timeout):
        assert ep == 2 and not self.pending
        op = packet[1]
        body = packet[6:-2]
        assert packet[:1]==b'\x02' and packet[2:6]==struct.pack('>HH',1,len(body))
        if op != 0x35 or self.writes % 1024 == 0:
            assert xtw.crc(packet[1:-2])==int.from_bytes(packet[-2:],'big')
        self.pending=xtw.ACK
        if op==0x10:
            self.pending=bytes.fromhex('02100001000e58545735462d312e312e352e52310000')
        elif op==0x31:
            self.pending=bytes.fromhex('02310001000625c8401700ff0000')
        elif op==0x39:
            assert body==bytes.fromhex('01000000010000800000')
        elif op==0x20:
            assert body==(b'\0\0' if self.active else b'\0\1')
            self.active=not self.active
        elif op==0x32:
            assert self.active and body[:2]==b'\0\1'
            self.erase.append(body[-1])
            assert self.erase==[255,0,1,1][:len(self.erase)]
            if len(self.erase)==4:
                self.data[:]=b'\xff'*xtw.SIZE
                if self.fault=='blank':self.data[-1]=0
            resp=85 if len(self.erase)==4 else 0
            if self.fault=='ack':resp=5
            self.pending=bytes.fromhex('023200010001')+bytes([resp,0,0])
        elif op in (0x34,0x35):
            sock,kind,addr,size,n=struct.unpack_from('>BBIIH',body)
            assert self.active and (sock,kind,size)==(0,1,xtw.SIZE)
            if op==0x34:
                assert len(body)==12 and n==4096 and addr==(self.reads*n)%size
                self.reads+=1
                self.pending=bytes(self.data[addr:addr+n])
                if self.fault=='late' and self.reads==4*2048:
                    self.pending=self.pending[:-1]+bytes([self.pending[-1]^1])
            else:
                assert n==1024 and len(body)==12+n and addr==self.writes*n
                assert self.reads==4096 and self.data[addr:addr+n]==b'\xff'*n
                self.data[addr:addr+n]=body[12:]
                self.writes+=1
                self.pending=bytes.fromhex('023500010001000000')
                if self.fault=='write':self.pending=bytes.fromhex('023500010001ff0000')
        else:raise AssertionError(op)
        return len(packet)

    def read(self,ep,n,timeout):
        assert ep==0x81 and self.pending
        n=min(n,8 if len(self.pending)<32 else 1024)
        buf,self.pending=self.pending[:n],self.pending[n:]
        return buf


class TestAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig,cls.new=tool.images()

    def simulate(self,dev,action="install",**options):
        if action in ("install","restore") and "candidate" not in options:
            options.setdefault("confirm",tool.digest(self.new if action=="install" else self.orig))
        with patch.dict(os.environ, {"LAM01_XTW_SERIAL":"mock-xtw"}), patch.object(xtw,'programmer',return_value=nullcontext(dev)),patch.object(
                xtw.time,'sleep',lambda _:None),patch('builtins.print'):
            tool.run(action,**options)

    def test_explicit_air_meter_candidate(self):
        candidate=Path("dashboard/build/AIR-METER-gd25q64c.bin")
        if not candidate.is_file():
            self.skipTest("build Air Meter before testing the explicit candidate")
        original,target=tool.images(candidate=candidate)
        dev=Adapter(original)
        with self.assertRaisesRegex(ValueError,"--confirm"):
            self.simulate(dev,candidate=candidate)
        self.assertFalse(dev.erase)
        self.simulate(dev,candidate=candidate,confirm=tool.digest(target))
        self.assertEqual(dev.data,target)
        self.assertEqual((dev.reads,dev.writes),(8192,8192))
        dev=Adapter(target)
        self.simulate(dev,"restore",candidate=candidate,confirm=tool.digest(original))
        self.assertEqual(dev.data,original)

    def test_archived_uart(self):
        if not tool.NOR.is_file():
            self.skipTest("build the UART receiver first")
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp)
            for name in (tool.NOR.name, 'SHA256SUMS', 'base.bin', 'service.bin', 'service.sym'):
                shutil.copyfile(tool.NOR.parent/name, archive/name)
            candidate = archive/tool.NOR.name
            with patch('lam01_uart.OUT', archive/'absent'):
                self.assertEqual(tool.images(candidate, uart=True)[1], candidate.read_bytes())
                code = archive/'service.bin'
                data = bytearray(code.read_bytes())
                data[0] ^= 1
                code.write_bytes(data)
                with self.assertRaisesRegex(ValueError, 'archived rebuild'):
                    tool.images(candidate, uart=True)

    def test_uart(self):
        if not tool.NOR.is_file():
            self.skipTest("build the UART receiver first")
        original, target = tool.images(uart=True)
        with patch.object(xtw, "programmer", side_effect=AssertionError("unexpected USB access")):
            tool.run("audit", uart=True)
            with self.assertRaisesRegex(ValueError, "--confirm"):
                tool.run("install", uart=True, confirm=tool.digest(original))
            with patch.object(tool, "seed", return_value=original):
                with self.assertRaisesRegex(ValueError, "archived rebuild"):
                    tool.run("install", uart=True, confirm=tool.digest(target))
        d=Adapter(self.new)
        with self.assertRaisesRegex(RuntimeError, "Preflight"):
            self.simulate(d,uart=True,confirm=tool.digest(target))
        self.assertFalse(d.erase)
        d=Adapter(self.new)
        self.simulate(d,uart=True,source=tool.V1,confirm=tool.digest(target))
        self.assertEqual(d.data,target)
        d=Adapter(target)
        self.simulate(d,"restore",uart=True,source=tool.V1,confirm=tool.digest(self.new))
        self.assertEqual(d.data,self.new)

    def test_safety(self):
        for img in (self.orig,self.new):
            d=Adapter(img)
            self.simulate(d,'check')
            self.assertFalse(d.erase)
        d=Adapter(self.orig)
        d.data[-1]^=1
        with self.assertRaisesRegex(RuntimeError,'Preflight'):
            self.simulate(d)
        self.assertFalse(d.erase)
        d.serial_number='wrong'
        with self.assertRaisesRegex(RuntimeError,'serial'):
            self.simulate(d)
        self.assertFalse(d.erase)

    def test_install_restore(self):
        d=Adapter(self.orig)
        for action,expected in [('install',self.new),('restore',self.orig)]:
            d=Adapter(d.data)
            self.simulate(d,action)
            self.assertEqual(d.data,expected)
            self.assertEqual((d.reads,d.writes,len(d.erase)),(8192,8192,4))

    def test_stops(self):
        for fault,msg,n in [('ack','status',0),('blank','Blank check',0),('write','status',1),
                            ('late','Independent readback',8192)]:
            d=Adapter(self.orig,fault)
            with self.assertRaisesRegex(RuntimeError,msg):
                self.simulate(d)
            self.assertFalse(d.active)
            self.assertEqual(n,d.writes)
            self.assertLessEqual(len(d.erase),4)


if __name__=='__main__':unittest.main()
