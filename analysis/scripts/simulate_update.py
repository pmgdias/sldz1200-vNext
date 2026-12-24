"""Simulate a complete SD-card firmware update before trying it on the turntable.

    python simulate_update.py [--md FILE] [--sc FILE] [--keys cue1,cue2,cue3,cue4] [--chip MBM29LV160B] [--quick]
    python simulate_update.py --card IMAGE          use a card image (a dump of a real card works too)
    python simulate_update.py --card IMAGE --card-mb 128      also run the boot loader's own card driver, with a card of 128 MB

Both boot loaders run unmodified in ARM emulators and talk to each other.
Modelled around them: the SD card (sector by sector, so the boot loader's own FAT
code reads it), the serial link between the two chips, the panel processor
(buttons and LEDs), time, and a flash chip per side.  The report shows the conversation, the LED sequence, what was
erased and programmed, and whether the flash ends up matching the file.

What is NOT modelled: the SD card's own protocol (unless --card-mb is given; ../../mod/test/sdmodel.py then takes the place of
the SD controller and the card), electrical problems, and the application that starts afterwards.  Power loss: see rollback_test.py.  A pass here means the files will be accepted and written as
intended, not that the new firmware works.
"""
from __future__ import annotations

import argparse
import mmap
import os
import random
import sys
from collections import deque

from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_ARM, Uc)
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_SP)

import fwimage
import make_card_image
from emu_flash import FLASH, SIZE, FlashSim

R0, R1, R2, SP, LR, PC = UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
LINK_BYTE = 10 / 281250            # seconds per byte on the MD-SC link
POWER_OFF = "power fails"
PADS = {"cue1": 0x37, "cue2": 0x38, "cue3": 0x39, "cue4": 0x3A}
MSG = {0x00: "prepare SD card", 0x01: "files not found", 0x02: "files found", 0x03: "start / data", 0x04: "send block",
       0x05: "end of file", 0x06: "progress light", 0x07: "MD flash written", 0x08: "error", 0x09: "normal start", 0x0A: "hello"}


class Machine:
    """One DSC25 running its boot loader."""

    def __init__(self, sim, name, image, main, main_end, delay, chip, old):
        self.sim, self.name = sim, name
        self.img = fwimage.IMAGES[image]
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.clock = 0.0
        self.done = None
        self.rx = deque()
        self.flash = FlashSim(chip)
        self.flash.data[:len(old)] = old
        for i in range(len(old), SIZE):
            self.flash.data[i] = 0xFF
        uc.mem_map(0, 0x10000)
        uc.mmio_map(0x30000, 0x1000, self.io_read, None, lambda *a: None, None)
        uc.mem_map(FLASH, 0x10000)
        uc.mem_write(FLASH, bytes(self.flash.data[:0x10000]))
        uc.mmio_map(FLASH + 0x10000, SIZE - 0x10000, lambda u, o, n, _: self.flash.read(u, o + 0x10000, n, _), None,
                    lambda u, o, n, v, _: self.flash_write(o + 0x10000, n, v), None)
        uc.mem_map(0x900000, 0x1000000)
        for s in self.img.segments:
            if s.name == "IRAM_CODE":
                uc.mem_write(s.addr, self.img.seg_bytes(s))
        for a, b in fwimage.cinit_records(self.img):
            uc.mem_write(a, b)
        self.dirty = []
        uc.hook_add(UC_HOOK_MEM_WRITE, self.low_write, begin=FLASH, end=FLASH + 0xFFFF)
        uc.hook_add(UC_HOOK_INTR, self.swi)
        uc.hook_add(UC_HOOK_CODE, self.idle, begin=main, end=main_end)
        self.stub(delay, self.on_delay)
        uc.reg_write(UC_ARM_REG_CPSR, 0x1F)
        uc.reg_write(SP, 0x7000 if image == "md_boot" else 0x31E0)
        uc.reg_write(LR, 0xFFFFFFF0)
        self.pc = main

    # -- plumbing ---------------------------------------------------------
    def stub(self, addr, fn):
        def hook(u, a, size, _):
            r = fn()
            if r is not None:
                u.reg_write(R0, r & 0xFFFFFFFF)
            self.pc = u.reg_read(LR)
            u.reg_write(PC, self.pc)
            if self.yield_now:
                u.emu_stop()
        self.uc.hook_add(UC_HOOK_CODE, hook, begin=addr, end=addr)

    yield_now = False

    def on_delay(self):
        self.clock += self.uc.reg_read(R0) / 1000
        self.yield_now = True

    def io_read(self, u, off, size, _):
        if off == 0x588:                 # GIO 0-15: jig pins 4 and 5 high = no factory jig
            return 0xFFFF
        if off in (0x30C, 0x38C):        # UART status: transmitter ready
            return 0x0400
        return 0

    writing = None                       # times at which this side starts to erase, starts to program, and has written the last word

    def flash_write(self, off, n, v):
        before, clock = len(self.flash.erased), self.clock
        self.flash.write(None, off, n, v, None)
        erased = len(self.flash.erased) > before
        if erased:
            self.clock += 0.7            # typical sector erase time
        elif self.flash.programmed[off] and not self.flash.seq:
            self.clock += 14e-6          # typical word program time
        if self.clock > clock:
            self.writing = [self.writing[0] if self.writing else clock, self.clock if erased else self.writing[1], self.clock]
        if self.sim.cut is not None and self.clock >= self.sim.cut and not self.flash.seq and not self.done:
            r = random.Random(off)       # the power fails in the middle of this operation: half-erased sector, half-programmed word
            if erased:
                so, sz = self.flash.erased[-1]
                self.flash.data[so + sz // 2:so + sz] = r.randbytes(sz - sz // 2)
            else:
                self.flash.data[off:off + 2] = (int.from_bytes(self.flash.data[off:off + 2], "little") | r.getrandbits(16)).to_bytes(2, "little")
            self.done = POWER_OFF
            self.uc.emu_stop()

    def restore(self):
        for off, n in self.dirty:
            self.uc.mem_write(FLASH + off, bytes(self.flash.data[off:off + n]))
        self.dirty.clear()

    def low_write(self, u, access, addr, size, value, _):
        """Commands and data written to the first 64 KiB, which is normal memory here so that code can run."""
        off = addr - FLASH
        self.restore()
        self.flash_write(off, size, value & 0xFFFF)
        if self.flash.idmode:
            self.uc.mem_write(FLASH, self.flash.mfr.to_bytes(2, "little") + self.flash.dev.to_bytes(2, "little"))
            self.dirty.append((0, 4))
        self.dirty.append((off & ~1, 2))
        if self.flash.erased and self.flash.erased[-1][0] < 0x10000:
            so, sz = self.flash.erased[-1]
            self.dirty.append((so, sz))

    def swi(self, u, intno, _):
        n = int.from_bytes(u.mem_read(u.reg_read(PC) - 4, 4), "little") & 0xFFFFFF
        if n in (4, 5):
            self.done = "starts the application" if n == 4 else "runs the factory jig loader"
            u.emu_stop()

    def idle(self, u, addr, size, _):
        if int.from_bytes(u.mem_read(addr, 4), "little") == 0xEAFFFFFE:
            self.done = "stops (waits for power off)"
            u.emu_stop()

    def step(self):
        self.yield_now = False
        self.uc.emu_start(self.pc, 0xFFFFFFF0)
        if not self.yield_now and not self.done:
            self.done = f"left main at {self.uc.reg_read(PC):#x}"
        self.restore()


class Simulation:
    cut = None                           # time at which the power fails

    def __init__(self, card, keys, chip, verbose, start=None):
        """start: {"MD": bytes, "SC": bytes} = flash contents before the update; default: old application, shipped boot loader."""
        self.log_on = verbose
        self.card, self.keys = card, keys
        self.leds, self.led_log, self.blocks = {}, [], 0
        old = {n: fwimage.IMAGES[i].raw() for n, i in (("MD", "md_boot"), ("SC", "sc_boot"))}
        # start from the shipped boot loader with an old application, so that a skipped area is visible
        old = {n: b[:0x10000] + bytes(x ^ 0x5A for x in b[0x10000:]) for n, b in old.items()}
        old.update(start or {})
        self.old = old
        self.md = Machine(self, "MD", "md_boot", 0x5288, 0x53A0, 0x54F0, chip, old["MD"])
        self.sc = Machine(self, "SC", "sc_boot", 0x1C40, 0x1EF8, 0x20E0, chip, old["SC"])
        self._link(self.md, self.sc, 0x3BB8, 0x3EA4)
        self._link(self.sc, self.md, 0x04C8, 0x07B4)
        self._card()
        self._files()
        self._panel()

    def log(self, who, text):
        if self.log_on:
            print(f"  {who.clock:8.2f} s  {who.name}: {text}", flush=True)

    # -- serial link, one call per byte ------------------------------------
    def _link(self, me, other, get, put):
        tx = []

        def on_get():
            if me.rx and me.rx[0][0] <= me.clock:
                return me.rx.popleft()[1]
            return -1

        def on_put():
            b = me.uc.reg_read(R0) & 0xFF
            me.clock += LINK_BYTE
            other.rx.append((me.clock, b))
            if b & 0x80:
                tx.clear()
            tx.append(b)
            if len(tx) == (4 if tx[0] == 0x80 else 5):       # header, length, first payload byte complete
                p = tx[2:] if tx[0] == 0x80 else tx[3:]
                self.message(me, p[0] | (p[1] << 7 & 0xFF))
            return 0
        me.stub(get, on_get)
        me.stub(put, on_put)

    def message(self, me, code):
        if code in (0x04, 0x06) or (code == 0x03 and me is self.md):
            self.blocks += code == 0x03
            if self.blocks and self.blocks % 500 == 0 and code == 0x03:
                self.log(me, f"{self.blocks} blocks sent")
            return
        self.log(me, f"-> {code:02X} {MSG.get(code, '?')}")

    # -- SD card -----------------------------------------------------------
    def _card(self):
        md, uc = self.md, self.md.uc

        def driver():
            """Low-level driver entry: command 0 = initialise the card, 3 = read sectors, 12 = capacity."""
            rq = uc.reg_read(R0)
            cmd = int.from_bytes(uc.mem_read(rq, 2), "little")
            if cmd == 3:
                lba = int.from_bytes(uc.mem_read(rq + 4, 4), "little")
                n = int.from_bytes(uc.mem_read(rq + 8, 2), "little")
                uc.mem_write(int.from_bytes(uc.mem_read(rq + 12, 4), "little"), self.sector(lba, n))
                md.clock += 0.0007 * n
            elif cmd == 0:
                self.log(md, "initialises the SD card" + ("" if self.card else ": no card"))
                return 0 if self.card else 0x30
            return 0
        md.stub(0x47B4, driver)

    def _files(self):
        md, uc = self.md, self.md.uc
        opening = [""]

        def opened(u, a, size, _):
            """Return point of the file-open function."""
            r = u.reg_read(R0)
            self.log(md, f"opens {opening[0]}: " + (f"{int.from_bytes(u.mem_read(r + 12, 4), 'little')} bytes" if r else "not on the card"))

        def opens(u, a, size, _):
            opening[0] = bytes(u.mem_read(u.reg_read(R0), 16)).split(b"\0")[0].decode("latin1")
        uc.hook_add(UC_HOOK_CODE, opens, begin=0x2C60, end=0x2C60)
        uc.hook_add(UC_HOOK_CODE, opened, begin=0x2D8C, end=0x2D8C)

    def sector(self, lba, n):
        b = self.card[lba * 512:(lba + n) * 512]
        return b.ljust(n * 512, b"\0")

    # -- panel processor: MIDI-style note messages ---------------------------
    def _panel(self):
        sc, uc = self.sc, self.sc.uc
        inbox, flips = deque(), {}

        def recv():
            if not inbox:
                return 0
            uc.mem_write(0x018F0000, bytes(inbox.popleft()))
            return 0x018F0000

        def send():
            st, note, val = uc.reg_read(R0) & 0xFF, uc.reg_read(R1) & 0xFF, uc.reg_read(R2) & 0xFF
            if (st, note, val) == (0x90, 0x26, 0x7F):          # "report the buttons held down"
                for k in self.keys:
                    inbox.append((0x90, PADS[k], 0x7F))
                inbox.append((0x90, 0x26, 0x7F))
                return 0
            if self.leds.get(note) != val:
                self.leds[note] = val
                flips[note] = flips.get(note, 0) + 1
                if flips[note] > 8 and note not in (0x34, 0x3C):
                    sc.done = f"flashes panel note {note:02X} for ever (error)"
                    uc.emu_stop()
                    return 0
                self.led_log.append((sc.clock, note, val))
                if note not in (0x34, 0x3C):                   # those two blink with every block
                    self.log(sc, f"panel note {note:02X} {'on' if val else 'off'}")
            return 0
        sc.stub(0x0BF4, recv)
        sc.stub(0x0F44, send)

    def run(self, limit, cut=None):
        """Run both sides until they are done. With cut (seconds) the power fails at that moment, also in the middle of erasing or programming."""
        ms = [self.md, self.sc]
        self.cut = cut
        while not all(m.done for m in ms):
            m = min((x for x in ms if not x.done), key=lambda x: x.clock)
            if cut is not None and m.clock >= cut:             # mains switched off: both sides stop where they are
                return False
            m.step()
            if m.done:
                self.log(m, m.done)
            if m.clock > limit:
                m.done = f"still waiting after {limit} s of simulated time"
                self.log(m, m.done)
        return all(m.done != POWER_OFF for m in ms)


class WithDriver(Simulation):
    """The boot loader's own card driver runs as well, against a model of the SD controller and of a card of this size"""
    mb = 128

    def _card(self):
        sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "mod", "test"))
        from sdmodel import Card, Host
        md, uc, image, tick = self.md, self.md.uc, self.card, 0x010B81FC

        class Clock:                                       # the model counts microseconds
            t = property(lambda s: md.clock * 1e6, lambda s, v: setattr(md, "clock", v / 1e6))

        class Contents(Card):
            def data(self, sector):
                return bytes(image[512 * sector:512 * sector + 512]).ljust(512, b"\0")

        def count(u, access, addr, size, value, _):        # counter of 2 ms steps, normally advanced by the timer interrupt
            md.clock += 1e-6
            u.mem_write(tick, int(md.clock * 500).to_bytes(4, "little"))
        host = Host(Clock())
        host.card = Contents("sdhc" if self.mb > 2048 else "sd", self.mb * 1936, {}) if self.card else None      # cards are a little smaller than their name says
        uc.mmio_map(0x05100000, 0x1000, lambda u, o, n, _: host.read(o), None, lambda u, o, n, v, _: host.write(o, v & 0xFFFF), None)
        uc.hook_add(UC_HOOK_MEM_READ, count, begin=tick, end=tick + 3)


def expected(data):
    import sldtool
    return sldtool.unpack(data) if data[:5] == b"SLIDE" else data


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    fw = fwimage.FW_DIR
    ap.add_argument("--md", help="file to put on the card for MD (.DAT or .SLD), or 'none'; with --card: the file that has to arrive (default: the one beside the image)")
    ap.add_argument("--sc", help="same for SC")
    ap.add_argument("--keys", default="cue1,cue2,cue3,cue4", help="pads held at power-on ('' for none)")
    ap.add_argument("--chip", default="MBM29LV160B", choices=["MBM29LV160T", "MBM29LV160B", "MX29LV160B"])
    ap.add_argument("--card", help="card image to use instead of --md/--sc")
    ap.add_argument("--card-mb", type=int, help="run the boot loader's card driver as well, with a card of this size (above 2048: SDHC)")
    ap.add_argument("--quick", action="store_true", help="use only the first 128 KiB of each file")
    a = ap.parse_args()
    want = {}
    if a.card:
        card = mmap.mmap(os.open(a.card, os.O_RDONLY | getattr(os, "O_BINARY", 0)), 0, access=mmap.ACCESS_READ)
        print("card:", a.card, f"({len(card) // 1048576} MiB)", "| keys held:", a.keys or "none")
        for side, path in (("MD", a.md), ("SC", a.sc)):
            path = path or os.path.join(os.path.dirname(os.path.abspath(a.card)), f"DZ12{side}.DAT")
            if os.path.exists(path):
                want[side] = expected(open(path, "rb").read())
                print(f"{side}: compared with {path}")
    else:
        files = {}
        for side, path in (("MD", a.md or os.path.join(fw, "DZ12MD.DAT")), ("SC", a.sc or os.path.join(fw, "DZ12SC.DAT"))):
            if path == "none":
                continue
            d = open(path, "rb").read()
            if a.quick and d[:5] != b"SLIDE":
                d = d[:0x20000]
            files[make_card_image.card_name(side, d)] = d
            want[side] = expected(d)
            if len(want[side]) <= 0x10000:
                print(f"WARNING: the {side} image is {len(want[side])} bytes. "
                      "Images of 65536 bytes or less are written over the BOOT LOADER.")
        card = make_card_image.build(files) if files else b""
        print("card:", ", ".join(f"{n} ({len(d)} bytes)" for n, d in files.items()) or "none", "| keys held:", a.keys or "none")
    WithDriver.mb = a.card_mb or 0
    sim = (WithDriver if a.card_mb else Simulation)(card, [k for k in a.keys.split(",") if k], a.chip, True)
    sim.run(600)
    ok = compared = True
    print("result")
    for m in (sim.md, sim.sc):
        f, w = m.flash, want.get(m.name)
        er = sorted(set(f.erased))
        if not er:
            print(f"  {m.name}: flash not touched")
            continue
        known = w is not None
        compared &= known
        if not known:                                      # card image without files to compare: only what the loader itself collected
            w = bytes(m.uc.mem_read(0x900000, er[-1][0] + er[-1][1]))
            w = w[:f.programmed.rfind(1) + 1]
        lo = 0x10000 if len(w) > 0x10000 else 0
        good = bytes(f.data[lo:len(w)]) == w[lo:]
        boot = er[0][0] >= 0x10000
        ok &= good and boot and not f.bad
        print(f"  {m.name}: erased {er[0][0]:06x}-{er[-1][0] + er[-1][1]:06x}, flash {('matches the file' if known else 'holds what the loader read, NOT COMPARED with a file') if good else 'DOES NOT MATCH the file'}"
              f" from {lo:06x} on, boot loader {'not touched' if boot else 'ERASED AND REWRITTEN (dangerous)'}")
    updated = bool(sim.md.flash.erased) and bool(sim.sc.flash.erased)
    verdict = ("PASS" if compared else "CARD ACCEPTED, FILES NOT CHECKED") if ok and updated else ("FAIL" if not ok else "NO UPDATE")
    print(f"  simulated duration {max(sim.md.clock, sim.sc.clock):.0f} s; {verdict}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
