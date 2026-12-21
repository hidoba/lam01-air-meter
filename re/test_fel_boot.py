"""Offline BT1 UART setup and single-byte recovery decision from both NOR images."""
import struct
import unittest

import unicorn as uni
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP, UC_CPU_ARM_926)
from extract import ROOT, verified

BASE = 0x80400000
UART = 0x01C25400
ROM = 0xFFFF0020
LOAD_EPOS = BASE + 0x87BC


def boot_branch(bt1, incoming):
    cpu = uni.Uc(uni.UC_ARCH_ARM, uni.UC_MODE_ARM)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_926)
    cpu.mem_map(BASE, 0x20000)
    cpu.mem_write(BASE, bt1)
    cpu.mem_map(0x01C00000, 0x30000)
    cpu.mem_map(0xFFFF0000, 0x10000)
    cpu.reg_write(UC_ARM_REG_SP, BASE + 0x1FFF0)

    def stub(u, pc, size, data):
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    # Skip pinmux hardware, printf and cleanup of clocks, peripherals and MMU.
    for offset in (0xC8C4, 0xB380, 0xA674, 0xA330, 0x83C8, 0x10DA8, 0x960C,
                   0xC6D4, 0x10D68, 0x98AC, 0x10D88):
        cpu.hook_add(uni.UC_HOOK_CODE, stub, begin=BASE+offset, end=BASE+offset)
    cpu.emu_start(BASE + 0x851C, BASE + 0x8530, count=10000)
    # Check port, divisor and 8N1 before replacing the fake divisor with RBR.
    if (cpu.reg_read(UC_ARM_REG_PC) != BASE + 0x8530 or
            struct.unpack('<4I', cpu.mem_read(UART, 16)) != (55, 0, 7, 3)):
        raise RuntimeError('UART initialization changed')
    cpu.mem_write(UART + 0x14, bytes([int(incoming is not None)]))
    cpu.mem_write(UART, bytes([incoming or 0]))
    cpu.hook_add(uni.UC_HOOK_CODE, lambda u, *_: u.emu_stop(),
                 begin=LOAD_EPOS, end=LOAD_EPOS)
    cpu.emu_start(BASE + 0x8620, ROM, count=50000)
    return cpu.reg_read(UC_ARM_REG_PC)


class Boot(unittest.TestCase):
    def test_decision(self):
        stock = verified('gd25q64c', '51b261688f317d71ceeb80621cfab8dc68c5476a7cda6cd817098c79b3ec3631')
        test = (ROOT / 'dashboard/build/TEST-gd25q64c.bin').read_bytes()
        boot = slice(0x6000, 0x17600)
        self.assertEqual(stock[boot], test[boot])
        for image in (stock, test):
            self.assertEqual(image[boot][0x3c:0x4c], bytes.fromhex('0102050101ff00000103050101ff0000'))
            for byte, destination in ((None, LOAD_EPOS), (2, LOAD_EPOS), (ord('2'), ROM)):
                with self.subTest(byte=byte, factory=image is stock):
                    self.assertEqual(boot_branch(image[boot], byte), destination)


if __name__ == '__main__':
    unittest.main()
