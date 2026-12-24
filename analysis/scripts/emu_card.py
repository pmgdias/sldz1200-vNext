"""Which SD card formats does the MD boot loader accept?  Ask it.

Runs the boot loader's mount routine (0x26f0) with the sector-read function
replaced by Python, for a range of partition tables and boot sectors.
"""
from __future__ import annotations

import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

import rtsid

MOUNT, READ_SECTOR = 0x26F0, 0x25D8


def boot_sector(fstype=b"FAT12   ", code=b"\0" * 8, bps=512, spc=32, fats=2, root=512, spf=12, total=120000, reserved=1):
    b = bytearray(512)
    b[0:3] = b"\xEB\x3C\x90"
    b[3:11] = b"MSDOS5.0"
    struct.pack_into("<HBHBHHBHHHII", b, 11, bps, spc, reserved, fats, root, 0, 0xF8, spf, 32, 64, 37, total)
    b[36:62] = b"\x80\0\x29" + b"\x12\x34\x56\x78" + b"NO NAME    " + fstype
    b[62:62 + len(code)] = code
    b[510:] = b"\x55\xAA"
    return bytes(b)


def mbr(start=37, ptype=1, total=120000):
    b = bytearray(512)
    struct.pack_into("<B3sB3sII", b, 446, 0, b"\0" * 3, ptype, b"\0" * 3, start, total)
    b[510:] = b"\x55\xAA"
    return bytes(b)


def mount(sectors):
    e = rtsid.Emu("md_boot")

    def hook(u, a, size, _):
        lba, buf = u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)
        u.mem_write(buf, sectors.get(lba, b"\0" * 512))
        u.reg_write(UC_ARM_REG_R0, 0)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    e.uc.hook_add(UC_HOOK_CODE, hook, begin=READ_SECTOR, end=READ_SECTOR)
    r = e.call(MOUNT)
    return r is not None and r[0] == 0


WIN = b"\x33\xC9\x8E\xD1\xBC\xF0\x7B\x8E"      # what Windows writes after the label
CASES = [
    ("FAT12, SD-style format (no boot code)", {0: mbr(), 37: boot_sector()}),
    ("FAT12, formatted by Windows (boot code present)", {0: mbr(), 37: boot_sector(code=WIN)}),
    ("FAT16, SD-style format", {0: mbr(ptype=6), 37: boot_sector(b"FAT16   ", spf=240)}),
    ("FAT32", {0: mbr(ptype=0xB), 37: boot_sector(b"FAT16   ", spf=0, root=0)}),
    ("FAT12 without a partition table", {0: boot_sector()}),
    ("FAT12, partition type byte 06", {0: mbr(ptype=6), 37: boot_sector()}),
    ("FAT12, partition at sector 2048", {0: mbr(start=2048), 2048: boot_sector()}),
    ("FAT12, one FAT copy", {0: mbr(), 37: boot_sector(fats=1)}),
    ("FAT12, 1024 root entries", {0: mbr(), 37: boot_sector(root=1024)}),
    ("FAT12, 64 KiB clusters", {0: mbr(), 37: boot_sector(spc=128)}),
    ("FAT12, 250000 sectors (128 MB)", {0: mbr(total=250000), 37: boot_sector(spc=64, total=250000)}),
]

if __name__ == "__main__":
    for name, sec in CASES:
        print(f"  {'accepted' if mount(sec) else 'REJECTED':9s} {name}")
