"""The MP3 decoder programs of the SL-DZ1200's DSPs, running in the C54x emulator.

    python dsp_mp3.py FILE.mp3 [PROGRAM] [FRAMES]       decodes the beginning of a file and reports the load of the DSP

The programs come from the update files. What the emulator cannot take from them is modelled here:
* the DSP/BIOS calls and the constant tables in the DSP's mask ROM. The tables were rebuilt from the MP3 standard (iso11172_tables.json); only their
  arrangement was read from the way the programs use them. That the output agrees with ffmpeg shows that they are right.
* the block transfer engine between DSP and SDRAM (I/O ports 0-9).
Clock cycles follow TI's SPRU172C for code and data in on-chip memory without wait states. Pipeline conflicts, interrupts and ROM calls are not counted.
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np

from c54emu import CPU, Halt

HERE = os.path.dirname(os.path.abspath(__file__))
CLOCK = 94.5e6

# ---------------------------------------------------------------- cycles
FIXED = {"B": 4, "BD": 2, "BACC": 6, "BACCD": 4, "CALL": 4, "CALLD": 2, "CALA": 6, "CALAD": 4, "FB": 4, "FBD": 2, "FCALL": 4, "FCALLD": 2, "RET": 5, "RETD": 3,
         "RETE": 5, "RETED": 3, "RETF": 3, "RETFD": 1, "FRET": 6, "FRETD": 4, "FRETE": 6, "FRETED": 4, "BCD": 3, "CCD": 3, "RCD": 3, "BANZD": 2, "XC": 1,
         "RPTB": 4, "RPTBD": 2, "RPTZ": 2, "MVPD": 3, "MVDP": 4, "READA": 5, "WRITA": 5, "MACP": 3, "MACD": 3, "FIRS": 3, "DST": 2, "INTR": 3, "TRAP": 3, "IDLE": 4}
TAKEN = {"BC": (5, 3), "CC": (5, 3), "RC": (5, 3), "BANZ": (4, 2)}
REPEATED = {"MVPD": (1, 2), "MACP": (1, 2), "MACD": (1, 2), "FIRS": (1, 2), "READA": (1, 4), "WRITA": (1, 4), "MVDK": (1, 1), "MVKD": (1, 1), "MVDM": (1, 1),
            "MVMD": (1, 1), "MVDP": (1, 3), "DST": (2, 0), "PORTR": (2, 0), "PORTW": (2, 0)}


def cost(i):
    return FIXED.get(i.mn, 3 if i.mn == "LD" and i.text.endswith(",DP") and i.words[0] >> 8 == 0x46 else i.size)


class CountingCPU(CPU):
    cyc = 0

    def slots(self, pc):
        end = pc + 2
        while pc < end:
            f, n, i = self.op(pc)
            nx = f(self, self.D, self.rd, self.wr)
            self.count += 1
            self.cyc += cost(i)
            if i.mn == "XC":
                self.cyc += pc + n + 1 + (i.words[0] >> 9 & 1) - nx if nx != pc + n else 0
                pc = nx
                continue
            if nx != pc + n:
                raise Halt("flow in delay slot")
            pc += n

    def rpt(self, pc, k):
        i = self.op(pc)[2]
        a, b = REPEATED.get(i.mn, (i.size, 0))
        self.cyc += a * k + b
        return super().rpt(pc, k)

    def run(self, pc, stop=None, limit=50_000_000):
        D, rd, wr, ops, first = self.D, self.rd, self.wr, self.ops, self.count
        while True:
            if pc == stop:
                return pc
            if self.IFR and not self.INTM:
                m = self.IFR & D[0]
                if m:
                    b = (m & -m).bit_length() - 1
                    self.IFR &= ~(1 << b)
                    self.push(pc)
                    self.INTM = 1
                    pc = 0x7F80 + 4 * (16 + b)
            if pc >= 0xF000:
                h = self.hooks.get(pc)
                if h is None:
                    raise Halt(f"call to ROM {pc:04x}")
                h(self)
                pc = self.pop()
                continue
            o = ops.get(pc) or self.op(pc)
            i = o[2]
            if self.trace:
                self.trace(self, pc, i)
            nx = o[0](self, D, rd, wr)
            self.count += 1
            t = TAKEN.get(i.mn)
            if t:
                self.cyc += t[0] if nx != pc + o[1] else t[1]
            elif i.mn == "XC":
                self.cyc += 1 + (1 + (i.words[0] >> 9 & 1) if nx != pc + o[1] else 0)      # skipped words still take their cycles
            elif i.mn in ("RPT", "RPTZ"):
                self.cyc += i.size
            else:
                self.cyc += cost(i)
            pc = nx
            if self.tick and not self.count & 0xFF:
                self.tick(self)
            if self.BRAF and pc in self.ends and pc == (D[0x1C] + 1 & 0xFFFF):
                if D[0x1A]:
                    D[0x1A] -= 1
                    pc = D[0x1B]
                else:
                    self.BRAF = 0
            if self.count - first > limit:
                raise Halt(f"limit at {pc:04x}")


# ---------------------------------------------------------------- mask ROM
class Kernel:
    """DSP/BIOS calls in the ROM (names inferred from their use): data pipes and software interrupts"""

    def __init__(self, c):
        self.c, self.swi, self.log = c, [], []
        h = c.hooks
        for a in (0xF1C7, 0xF1F8, 0xF2B0, 0xF512, 0xF716, 0xF71C, 0xF70D, 0xF336):
            h[a] = lambda c: None

        def version(c):
            c.A = 0x460
        h[0xF1F9] = version
        h[0xF695] = lambda c: self.swi.append(c.A & 0xFFFF)
        h[0xF3AB] = lambda c: self.swi.append(c.D[0x12])
        h[0xF748], h[0xF752], h[0xF75F], h[0xF769] = self.alloc, self.put, self.get, self.free

    def notify(self, p, off):
        if self.c.D[p + off] == 0xF695:
            self.swi.append(self.c.D[p + off + 2])

    def alloc(self, c):
        D, p = c.D, c.A & 0xFFFF
        D[p + 19] = D[p + 19] - 1 & 0xFFFF
        D[p + 15], D[p + 16] = D[D[p + 17]], D[p]
        if D[p + 19]:
            self.notify(p, 9)

    def put(self, c):
        D, p = c.D, c.A & 0xFFFF
        fr = D[p + 17]
        D[fr + 1], D[p + 17], D[p + 6] = D[p + 16], D[fr + 2], D[p + 6] + 1 & 0xFFFF
        self.notify(p, 22)

    def get(self, c):
        D, p = c.D, c.A & 0xFFFF
        fr = D[p + 4]
        D[p + 6] = D[p + 6] - 1 & 0xFFFF
        D[p + 2], D[p + 3], D[p + 4] = D[fr], D[fr + 1], D[fr + 2]
        if D[p + 6]:
            self.notify(p, 22)

    def free(self, c):
        D, p = c.D, c.A & 0xFFFF
        D[p + 19] = D[p + 19] + 1 & 0xFFFF
        self.notify(p, 9)


def q31(x):
    return max(-2 ** 31, min(2 ** 31 - 1, int(round(x * 2 ** 31)))) & 0xFFFFFFFF


def tree(code):
    """Huffman table as the decoder walks it: a word holds the two offsets to the next nodes, or 0 and the value"""
    root = {}
    for s, v in code.items():
        n = root
        for b in s[:-1]:
            n = n.setdefault(b, {})
        n[s[-1]] = v

    def size(n):
        return 1 if isinstance(n, int) else 1 + size(n["0"]) + size(n["1"])

    def emit(n):
        if isinstance(n, int):
            return [n]
        zero_first = size(n["0"]) <= size(n["1"])
        first, second = (n["0"], n["1"]) if zero_first else (n["1"], n["0"])
        f = emit(first)
        o = 1 + len(f)
        return [1 << 8 | o if zero_first else o << 8 | 1] + f + emit(second)
    return emit(root)


def rom_tables(D, window_scale=0.5):
    def long(a, v):
        D[a], D[a + 1] = v >> 16 & 0xFFFF, v & 0xFFFF
    std = json.load(open(os.path.join(HERE, "iso11172_tables.json")))
    for i in range(200, 256):                                    # helpers for the 4/3 power
        z = (i + .5) / 256
        D[0xC004 + i - 200] = min(65535, int(round(65536 / (3 * z * z))))
    m = np.linspace(.5, 1, 2001)
    for k, x in enumerate(np.polyfit(m, m ** (1 / 3), 3)):
        D[0xC03C + k] = int(round(x * 32768)) & 0xFFFF
    for x in range(128):
        e = x.bit_length()
        D[0xC040 + x] = e
        long(0xC0C0 + 2 * x, q31((x / 2 ** e) ** (4 / 3)) if x else 0)
    for e in range(16):
        i = -(-4 * e // 3)
        D[0xC1C0 + e], D[0xC1D0 + e] = i, 12 * i - 16 * e
    for j in range(24):
        long(0xC1E0 + 2 * j, q31(2 ** (-(j % 12) / 12)))
    w = [x / 65536 for x in std["window"]]                       # synthesis window
    for j in range(32):
        for i in range(8):
            long(0xC210 + 2 * (8 * j + i), q31(w[64 * i + j] * window_scale))
            long(0xC410 + 2 * (8 * j + i), q31(w[64 * i + 32 + j] * window_scale))
    pos, at = 0xC610, {}
    for n in "1 2 3 5 6 7 8 9 10 11 12 13 15 16 24 A B".split():
        t = tree(std["huffman"][n])
        at[n] = pos, len(t)
        D[pos:pos + len(t)] = t
        pos += len(t)
    linbits = {16: 1, 17: 2, 18: 3, 19: 4, 20: 6, 21: 8, 22: 10, 23: 13, 24: 4, 25: 5, 26: 6, 27: 7, 28: 8, 29: 9, 30: 11, 31: 13}
    size = {1: 2, 2: 3, 3: 3, 5: 4, 6: 4, 7: 6, 8: 6, 9: 6, 10: 8, 11: 8, 12: 8, 13: 16, 15: 16}
    for t in range(34):
        a = 0xD104 + 10 * t
        n = {32: "A", 33: "B"}.get(t) or ("16" if 16 <= t < 24 else "24" if 24 <= t < 32 else str(t))
        if n in at:
            D[a + 8], D[a + 9] = at[n]
        x = size.get(t, 16) if t < 32 else 1
        D[a + 3], D[a + 4], D[a + 5] = x, x if t < 32 else 16, linbits.get(t, 0)
    for n, base in ((18, 0xD258), (6, 0xD4E0)):
        for k in range(n):
            for i in range(n):
                long(base + 2 * (n * k + i), q31(math.cos(math.pi / (4 * n) * (2 * k + 1) * (2 * i + 1))))


# ---------------------------------------------------------------- SDRAM
class SDRAM:
    """block transfers between SDRAM (bytes from ARM address 00900000) and the DSP's buffer memory at 8000"""

    def __init__(self, c, size=1 << 22):
        self.c, self.m, self.reg = c, bytearray(size), [0] * 10
        for k in range(10):
            c.portw[k] = lambda v, k=k: self.write(k, v)
            c.portr[k] = lambda k=k: self.reg[k]
        c.portw[0xFFFF] = lambda v: None                         # interrupt line to the ARM

    def write(self, k, v):
        self.reg[k] = v
        if k != 7 or v not in (2, 3):
            return
        r, D = self.reg, self.c.D
        address, stride, buf, n, bstride, lines, select, swap = r[0] << 16 | r[1], r[2], r[3], r[4], r[5], r[6], r[8], r[9] & 0x20
        base = 0x8000 if select & 3 == 3 and select & 12 != 12 else 0x9000 if select & 12 == 12 and not select & 3 else 0xA000 if select & 0x30 and not select & 15 else 0
        for y in range(lines):
            for x in range(n):
                b, d = 2 * (address + y * stride + x), (base if buf < 0x1000 else 0) + buf + y * bstride + x & 0xFFFF
                if v == 3:
                    lo, hi = self.m[b], self.m[b + 1]
                    D[d] = lo << 8 | hi if swap else hi << 8 | lo
                else:
                    self.m[b], self.m[b + 1] = D[d] & 255, D[d] >> 8
        self.c.irq(8, 0)


# ---------------------------------------------------------------- the decoder
class Decoder:
    IN, OUT = 0x1000, 0x20000

    def __init__(self, program="md_dsp_mp3b"):
        """program: md_dsp_mp3b (plays discs), md_dsp_mp3, sc_dsp_mp3"""
        c = self.cpu = CountingCPU(program)
        self.kernel, self.ram = Kernel(c), SDRAM(c)

        def tick(c):
            if c.D[0] & 0xC00:
                c.IFR |= 0xC00
        c.tick = tick
        c.dma, c.serial = [0] * 0x40, {}

        def write(a, v):
            if a == 0x56:                                        # DMA register with automatic increment
                c.dma[c.D[0x55]] = v
                c.D[0x55] += 1
            elif a == 0x57:
                c.dma[c.D[0x55]] = v
            c.D[a] = v
        c.wrper, c.rdper = write, lambda a: c.dma[c.D[0x55]] if a == 0x57 else c.D[a]
        c.INTM = 1
        c.run(next(f for f in c.p.order if "vector 0" in c.p.funcs[f]), stop=0xF20C, limit=5_000_000)       # start-up until the idle loop
        c.tick = None
        rom_tables(c.D)
        self.decode_swi = 0x1890 if program == "md_dsp_mp3b" else 0x1892
        self.output_swi = next(f for f in (0x1F39, 0x1F8F, 0x1FBA) if any(w.startswith("pointer @") for w in c.p.funcs.get(f, ())))
        c.CPL = 1

    def command(self, data, output_bytes, input_bytes=0x800):
        """what md_app writes into the mailbox for one MP3 frame"""
        D = self.cpu.D
        self.ram.m[self.IN:self.IN + len(data)] = data
        for a, v in ((0x84, self.IN), (0x86, input_bytes), (0x88, 0), (0x8A, len(data)), (0x8C, self.OUT), (0x8E, output_bytes)):
            D[a], D[a + 1] = v >> 16, v & 0xFFFF
        D[0x82], D[0x80], D[0xBE] = 10, 0x510, 0

    def step(self):
        self.kernel.swi.clear()
        self.cpu.call(self.decode_swi)
        self.cpu.call(self.output_swi)

    def reset(self):
        """a command with an empty window: the player sends it at the beginning of every request"""
        self.command(b"", 0x1200)
        for _ in range(3):
            self.step()

    def feed(self, data, output_bytes=0x1200):
        """one frame (even length) -> (PCM, error flag, cycles). The sound is that of the frame before."""
        D, start = self.cpu.D, self.cpu.cyc
        self.command(data, output_bytes)
        for _ in range(20):
            self.step()
            if D[0x80] != 0x510 and (D[0xBB] or D[0xBF] > 1):
                break
        n = D[0xBC] << 16 | D[0xBD]
        return bytes(self.ram.m[self.OUT:self.OUT + n]), D[0xBB], self.cpu.cyc - start


RATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
HERTZ = [44100, 48000, 32000, 0]


def frames(b):
    """(offset, length) of the MPEG-1 layer III frames"""
    o = 0
    while o + 4 <= len(b):
        if b[o] == 0xFF and b[o + 1] & 0xFE == 0xFA and RATES[b[o + 2] >> 4] and HERTZ[b[o + 2] >> 2 & 3]:
            n = 144000 * RATES[b[o + 2] >> 4] // HERTZ[b[o + 2] >> 2 & 3] + (b[o + 2] >> 1 & 1)
            yield o, n
            o += n
        else:
            o += 1


def main():
    data = open(sys.argv[1], "rb").read()
    d = Decoder(*(sys.argv[2:3] or ["md_dsp_mp3b"]))
    d.cpu.D[0x6289] = 1                                          # see docs/mp3-playback.md: left over from earlier frames in normal operation
    d.reset()
    rate = HERTZ[data[next(frames(data))[0] + 2] >> 2 & 3]
    size = {44100: 1152, 48000: 1058, 32000: 1586}[rate] * 4
    odd, used, errors = 0, [], 0
    for o, n in list(frames(data))[:int(sys.argv[3]) if len(sys.argv) > 3 else 40]:
        part = data[o + odd:o + n]
        odd = len(part) & 1
        _, bad, cycles = d.feed(part + b"\xff" * odd, size)
        used.append(cycles)
        errors += bool(bad)
    budget = CLOCK * 1152 / rate
    used = used[4:]
    print(f"{len(used)} frames, {errors} errors; load of the DSP: {100 * sum(used) / len(used) / budget:.0f} % of real time on average, {100 * max(used) / budget:.0f} % at most")


if __name__ == "__main__":
    main()
