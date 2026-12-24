"""Run the boot loaders' own flash routines against a simulated flash chip.

Answers, by execution rather than reading: which sectors does an update erase
and program for a given file size, and does the result match the file?

    python emu_flash.py
"""
from __future__ import annotations

import sys

from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc)
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

import fwimage

STOP = 0x30000000
FLASH = 0x00100000
SIZE = 0x200000
# id words (manufacturer, device) -> sector map as (offset, size)
TOP = [(i * 0x10000, 0x10000) for i in range(31)] + [(0x1F0000, 0x8000), (0x1F8000, 0x2000), (0x1FA000, 0x2000), (0x1FC000, 0x4000)]
BOT = [(0, 0x4000), (0x4000, 0x2000), (0x6000, 0x2000), (0x8000, 0x8000)] + [(i * 0x10000, 0x10000) for i in range(1, 32)]
CHIPS = {"MBM29LV160T": ((0x04, 0x22C4), TOP), "MBM29LV160B": ((0x04, 0x2249), BOT), "MX29LV160B": ((0xC2, 0x2249), BOT)}


class FlashSim:
    """AMD-style command set on a 16-bit bus; operations complete at once."""

    def __init__(self, chip):
        (self.mfr, self.dev), self.sectors = CHIPS[chip]
        self.data = bytearray(b"\x5A" * SIZE)          # recognisable "old" contents
        self.seq = []
        self.idmode = False
        self.erased, self.programmed, self.bad = [], bytearray(SIZE), []

    def read(self, uc, off, size, _):
        if self.idmode and off < 4:
            return (self.mfr if off < 2 else self.dev) & 0xFFFF
        return int.from_bytes(self.data[off:off + size], "little")

    def write(self, uc, off, size, val, _):
        if size != 2:
            raise RuntimeError(f"{size}-byte write to flash at {off:#x}")
        s = self.seq
        s.append((off, val))
        cmd = [(o & 0xFFF, v & 0xFF) for o, v in s]
        if val & 0xFF == 0xF0 and len(s) == 1:
            self.seq, self.idmode = [], False
        elif len(s) == 3 and cmd == [(0xAAA, 0xAA), (0x554, 0x55), (0xAAA, 0x90)]:
            self.seq, self.idmode = [], True
        elif len(s) == 4 and cmd[:3] == [(0xAAA, 0xAA), (0x554, 0x55), (0xAAA, 0xA0)]:
            old = int.from_bytes(self.data[off:off + 2], "little")
            if old & val != val:
                self.bad.append((off, old, val))       # tried to turn 0 bits back into 1
            self.data[off:off + 2] = (old & val).to_bytes(2, "little")
            self.programmed[off:off + 2] = b"\1\1"
            self.seq = []
        elif len(s) == 6 and cmd[:5] == [(0xAAA, 0xAA), (0x554, 0x55), (0xAAA, 0x80), (0xAAA, 0xAA), (0x554, 0x55)] \
                and cmd[5][1] == 0x30:
            so, sz = next(x for x in self.sectors if x[0] <= off < x[0] + x[1])
            self.data[so:so + sz] = b"\xFF" * sz
            self.erased.append((so, sz))
            self.seq = []
        elif len(s) >= 6:
            raise RuntimeError(f"unknown flash command {[(hex(a), hex(b)) for a, b in s]}")


def run(key, func, stubs, chip, data, off):
    """Call flash_write(base, offset, source, length) and report what changed."""
    img = fwimage.IMAGES[key]
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(0, 0x10000)
    uc.mem_map(0x30000 & ~0xFFF, 0x1000)
    sim = FlashSim(chip)
    uc.mmio_map(FLASH, SIZE, sim.read, None, sim.write, None)
    uc.mem_map(0x900000, 0x1000000)
    uc.mem_map(STOP, 0x1000)
    for s in img.segments:
        if s.name == "IRAM_CODE":
            uc.mem_write(s.addr, img.seg_bytes(s))
    src = 0x00910000 if off else 0x00900000
    uc.mem_write(src, data[off:])

    def stub(u, addr, size, _):
        u.reg_write(UC_ARM_REG_R0, 0)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    for a in stubs:
        uc.hook_add(UC_HOOK_CODE, stub, begin=a, end=a)
    uc.hook_add(UC_HOOK_INTR, lambda u, n, _: None)            # SWI 0/1: interrupts on/off
    for r, v in ((UC_ARM_REG_CPSR, 0x1F), (UC_ARM_REG_R0, FLASH), (UC_ARM_REG_R1, off), (UC_ARM_REG_R2, src), (UC_ARM_REG_R3, len(data) - off),
                 (UC_ARM_REG_SP, 0x7F00), (UC_ARM_REG_LR, STOP)):
        uc.reg_write(r, v)
    try:
        uc.emu_start(func, STOP)
    except Exception as e:
        raise RuntimeError(f"{e} at pc={uc.reg_read(UC_ARM_REG_PC):#x} lr={uc.reg_read(UC_ARM_REG_LR):#x} "
                           f"sp={uc.reg_read(UC_ARM_REG_SP):#x} r0-3="
                           + " ".join(f"{uc.reg_read(r):#x}" for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))) from None
    ret = uc.reg_read(UC_ARM_REG_R0)
    er = sorted(set(sim.erased))
    lo = sim.programmed.find(1)
    hi = sim.programmed.rfind(1) + 1
    ok = bytes(sim.data[off:len(data)]) == data[off:]
    boot_kept = bytes(sim.data[:0x10000]) == b"\x5A" * 0x10000
    erased = f"{er[0][0]:06x}-{er[-1][0] + er[-1][1]:06x} ({len(er)} sectors)" if er else "nothing"
    prog = f"{lo:06x}-{hi:06x}" if lo >= 0 else "nothing"
    print(f"  {chip:12s} file {len(data):#8x}: returns {ret:#x}; erased {erased}; programmed {prog}; "
          f"contents {'match' if ok else 'DIFFER'}; first 64 KiB {'untouched' if boot_kept else 'REWRITTEN'}"
          + (f"; {len(sim.bad)} illegal programs" if sim.bad else ""), flush=True)
    return ret


# image, flash writer, functions replaced by "return 0" (LED/progress messages)
TARGETS = [("md_boot", "DZ12MD.DAT", 0x4FD0, {0x525C}), ("sc_boot", "DZ12SC.DAT", 0x1940, {0x1C00, 0x1BC0})]

if __name__ == "__main__":
    small = "--quick" in sys.argv
    for key, fname, func, stubs in TARGETS:
        raw = fwimage.IMAGES[key].raw()
        print(key, "flash writer at", hex(func))
        # the boot code passes offset 0x10000 for files larger than 0x10000 bytes, else offset 0
        for n in (0x10000, 0x20000):
            run(key, func, stubs, "MBM29LV160B", raw[:n], 0x10000 if n > 0x10000 else 0)
        for chip in CHIPS:
            data = raw if not small else raw[:0x30000]
            run(key, func, stubs, chip, data, 0x10000)
