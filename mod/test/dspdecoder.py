"""The decoder program of the unit (md_dsp_mp3b from the update file) for mdsim.py, running in the C54x emulator of ../../analysis/emulators."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "analysis", "emulators"))
import dsp_mp3  # noqa: E402


class Decoder:
    def __init__(self):
        self.dsp = None
        self.flag = 0                       # memory of the DSP after power-on: assume the worst case (docs/mp3-playback.md)

    def restart(self):
        """the ARM has loaded the program again"""
        if self.dsp:
            self.flag = self.dsp.cpu.D[0x6289]
        self.dsp = dsp_mp3.Decoder("md_dsp_mp3b")
        self.dsp.cpu.D[0x6289] = self.flag

    def decode(self, data, size, flag):
        d = self.dsp
        if flag:
            d.cpu.D[0x6289] = flag
        if not data:
            start = d.cpu.cyc
            d.reset()
            return bytes(size), (d.cpu.cyc - start) / 94.5
        pcm, bad, cycles = d.feed(data, size)
        return bytes(size) if bad else pcm, cycles / 94.5
