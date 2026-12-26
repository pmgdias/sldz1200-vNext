"""How many clocks of 54 MHz the ARM processor needs, for tests in which time matters.

Instructions as in the data sheet of the ARM7TDMI. Waits for every access: flash from the bus settings (two accesses of 8 clocks for a word, plus one for the change), SDRAM estimated from the
measured speed of the card driver (docs/card-speed.md), memory of the DSP estimated. Nobody has measured the real unit, so tests should also pass with other values."""
import struct

FLASH, SDRAM, DSP = (0x100000, 0x2FFFFF), (0x900000, 0x18FFFFF), (0x40000, 0x5FFFF)
WAITS = {FLASH: 17, SDRAM: 12, DSP: 8}
SECOND = 54_000_000


def of_block(uc, a, n, waits=WAITS):
    """a piece of code without the accesses to memory that it makes"""
    fetch, cost = 0 if a < 0x8000 else waits[FLASH] if a < 0x900000 else waits[SDRAM], 0
    for w, in struct.iter_unpack("<I", bytes(uc.mem_read(a, n & ~3))):
        kind = w >> 25 & 7
        if kind == 5 or w & 0x0FFFFFF0 == 0x012FFF10:                                          # branch: two more words are fetched
            cost += 3 + 2 * fetch
        elif kind in (2, 3) or kind == 0 and w & 0x90 == 0x90 and w & 0x60:                     # load, store
            cost += 3 if w >> 20 & 1 else 2
        elif kind == 0 and w & 0xF0 == 0x90:                                                    # multiply, 16 bits
            cost += 3 + (w >> 21 & 1) + (w >> 23 & 1)
        elif kind == 4:
            cost += 2 + bin(w & 0xFFFF).count("1") + (2 * fetch + 2) * (w >> 15 & w >> 20 & 1)
        else:
            cost += 1
        cost += fetch
    return cost
