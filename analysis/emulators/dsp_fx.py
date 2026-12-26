"""Runs SC's player program (sc_dsp_fx) in the C54x interpreter: plays a piece of audio from the simulated SDRAM at any speed, one sample at a time. About 4,000 samples
per second. Not modelled: the link to MD, the interrupts, and overload.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c54emu import CPU  # noqa: E402
from dsp_mp3 import SDRAM  # noqa: E402

ENGINE, CONTROL = 0x57C0, 0x4F92                                 # play_sample_engine, play_control_pass
MAILBOX = range(0x80, 0x100)                                     # ARM: 0x40000 + 2 x address


class Player:
    def __init__(self, pcm):
        """pcm: array (samples, 2) of 16-bit numbers. It becomes the ring from which the program plays"""
        c = self.c = CPU("sc_dsp_fx")
        self.ram, self.count = SDRAM(c), 0
        dma = [0] * 64

        def write(a, v):
            if a in (0x56, 0x57):                                # DMA registers, the first way counts up
                dma[c.D[0x55] & 63] = v
                c.D[0x55] += a == 0x56
            c.D[a] = v

        def read(a):
            if a == 0x24:                                        # timer: always at a time when the program runs its small jobs
                return c.D[0x7031] - 80 & 0xFFFF
            return dma[c.D[0x55] & 63] if a == 0x57 else c.D[a]
        c.wrper, c.rdper = write, read
        c.portr[7] = lambda: self.ram.reg[7] & ~2                # a transfer is done at once
        c.tick = lambda c: c.D.__setitem__(0x7025, 0)            # start-up waits for the first frame of the link
        c.INTM = 1
        c.run(next(f for f in c.p.order if "vector 0" in c.p.funcs[f]), stop=CONTROL, limit=20_000_000)
        c.tick = None
        c.CPL, self.sp = 1, c.D[0x18]
        part = len(pcm) // 2940 * 588                            # five parts
        self.ram.m = bytearray(pcm[:5 * part].astype("<i2").tobytes()) + bytearray(4096)
        for a, v in ((0x80, 0), (0x88, 8 * part), (0x8A, 2 * part), (0xC0, 0x7FFFFFFF)):
            self.long(a, v)
        c.D[0xAD], c.D[0xAE], c.D[0xB3], c.D[0xBE] = 0x800, 0x7FFF, 0x100, 0x7FFF

    def long(self, a, v):
        self.c.D[a], self.c.D[a + 1] = v >> 16 & 0xFFFF, v & 0xFFFF

    def seek(self, sample):
        self.long(0xAA, 2 * sample)
        self.c.D[0xB4] = 0x200                                   # jump, not paused

    def run(self, n):
        """the next n samples, left channel"""
        c, out = self.c, []
        for _ in range(n):
            c.D[0x702D] = 1                                      # the engine is free
            for f in (ENGINE,) if self.count & 3 else (CONTROL, ENGINE):
                c.D[0x18], c.INTM = self.sp, 1
                c.call(f)
            self.count += 1
            x = c.D[0x709A]
            out.append(x - 65536 if x & 0x8000 else x)
        return out
