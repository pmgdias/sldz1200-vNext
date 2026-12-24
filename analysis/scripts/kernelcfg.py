"""Dump the TOPPERS/JSP kernel configuration tables baked into each application.

Table addresses come from the kernel's own *_initialize() functions.
"""
import struct
import sys

import fwimage

CFG = {
    "md_app": dict(ntsk=5, tinib=0x00133C64, tcb=0x00D82550, nsem=16, seminib=0x00133D08,
                   nflg=4, flginib=0x00133DCC, nmbx=4, mbxinib=0x00133DF4, ninh=28, inhinib=0x00133E20),
    "sc_app": dict(ntsk=4, tinib=0x00237C24, tcb=0x018BFE3C, nsem=16, seminib=0x00237CA8,
                   nflg=4, flginib=0x00237D6C, nmbx=4, mbxinib=0x00237D94, ninh=28, inhinib=0x00237DC0),
}


def words(key, addr, n):
    d = fwimage.IMAGES[key].raw()
    return struct.unpack_from(f"<{n}I", d, addr - fwimage.FLASH_BASE)


def dump(key):
    c = CFG[key]
    print(f"== {key}")
    print("tasks: id  atr exinf    entry    pri(int) stksz  stack     texatr texrtn")
    for i in range(c["ntsk"]):
        w = words(key, c["tinib"] + 32 * i, 8)
        print(f"   {i + 1:2d}  {w[0]:3x} {w[1]:08x} {w[2]:08x} {w[3]:3d}(={w[3] + 1}) {w[4]:#7x} {w[5]:08x} {w[6]:6x} {w[7]:08x}")
    print("semaphores: id atr init max")
    print("   " + "  ".join(f"{i + 1}:{'/'.join(str(x) for x in words(key, c['seminib'] + 12 * i, 3))}" for i in range(c["nsem"])))
    print("event flags: id atr initial")
    print("   " + "  ".join("%d:%x/%x" % (i + 1, *words(key, c["flginib"] + 8 * i, 2)) for i in range(c["nflg"])))
    print("4th object table (8-byte entries): " + "  ".join("%d:%x/%x" % (i + 1, *words(key, c["mbxinib"] + 8 * i, 2)) for i in range(c["nmbx"])))
    print("interrupt handlers: inhno atr handler")
    for i in range(c["ninh"]):
        n, a, h = words(key, c["inhinib"] + 12 * i, 3)
        print(f"   INT{n:<2d} {a:x} {h:08x}")
    # whatever sits between the tables is also configuration
    lo = c["tinib"] + 32 * c["ntsk"]
    print("words after tinib:", " ".join(f"{x:x}" for x in words(key, lo, (c["seminib"] - lo) // 4 or 1)))
    lo = c["mbxinib"] + 8 * c["nmbx"]
    print("words before inhinib:", " ".join(f"{x:x}" for x in words(key, lo, max(1, (c["inhinib"] - lo) // 4))))


for k in sys.argv[1:] or CFG:
    dump(k)
