"""Runs a complete SC program (original or modified DZ12SC.DAT) from its reset vector in an ARM emulator.

Real: everything in the file - start-up, initial values, kernel with its four tasks, timer and UART interrupts, screens, player, sample pads, EEPROM and link drivers.
Modelled: interrupt controller, timer, UARTs, DMA, GPIO with the EEPROM on it, display controller, the panel processor, SC's DSP (positions, pads and blocks, no sound
processing), and MD (answers to its commands, audio, a card with files).

Every access of the ARM, of the DMA controller and of the DSP to the heap (018ccb40) and to everything behind it, and of the ARM to the internal RAM from 4000 to 7bff, is recorded in
Unit.hits; ../scripts/emu_heap.py uses this.

    u = Unit("DZ12SC.DAT", MD(card=Medium("sd", [[(75 * 180, "ARTIST - TITLE")]])), switches={"SELECT": 0})      SELECT 0 = card, 1 = disc
    u.run(11500); u.press("PLAY"); u.run(3000); u.show("display.png")

The platter turns at normal speed while the motor is on; Unit.wheel sets another speed. A second of the unit takes about half a second.
"""
import collections
import csv
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "scripts"), HERE]
sys.dont_write_bytecode = True
from unicorn import (UC_ARCH_ARM, UC_HOOK_EDGE_GENERATED, UC_HOOK_INTR, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE, UC_MODE_ARM, Uc, UcError)  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_SPSR, UC_CPU_ARM_TI925T)  # noqa: E402
from sc_sim import MD, Medium  # noqa: E402

HEAP, HEAP_END, TOP = 0x18CCB40, 0x18FCB40, 0x1900000
IRAM = 0x4000, 0x7C00                                         # internal RAM that the original does not use, as far as is known
JUNK = b"\xA5\x5A\xC3\x3C"
SDRAM = 0x900000
NAMES = {}
with open(os.path.join(HERE, "..", "symbols", "sc_app.csv"), encoding="utf8") as f:
    for r in csv.DictReader(f):
        NAMES[int(r["address"], 16)] = (r["name"], r["kind"] if "kind" in r else "")
ORDER = sorted(NAMES)

KEYS = dict(CUE=0x30, PLAY=0x31, S1=0x32, S2=0x33, S3=0x34, S4=0x35, MEMORY=0x36, C1=0x37, C2=0x38, C3=0x39, C4=0x3A, REC=0x3B, EDIT=0x3C, TRIM_M=0x3D, TRIM_P=0x3E, INSTANT=0x3F,
            LOAD=0x40, SAVE=0x41, FX=0x42, VINYL=0x43, PADS_PANEL=0x44, BANK_M=0x45, BANK_P=0x46, TYPE_M=0x47, TYPE_P=0x48, LOCK=0x49, RANGE=0x4A, RESET=0x4B, LOOP_IN=0x4C,
            LOOP_OUT=0x4D, RELOOP=0x4E, REMAIN=0x4F, L_OUT=0x50, L_IN=0x51, R_IN=0x52, R_OUT=0x53, ANGLE=0x54, SELECT=0x55, EJECT=0x57, REVERSE=0x58, WHEEL=0x59, EXECUTE=0x5A, LID=0x5C)


def name(a):
    import bisect
    i = bisect.bisect_right(ORDER, a) - 1
    return f"{NAMES[ORDER[i]][0]}+{a - ORDER[i]:x}" if i >= 0 else "?"


class Eeprom:
    """24C64 on two pins"""

    def __init__(self, data=None):
        self.mem = bytearray(data or b"\xFF" * 0x2000)
        self.scl = self.sda = 1                                # as driven by the ARM; self.out = pulled low by the chip
        self.out, self.state, self.bits, self.n, self.addr, self.writes = 1, "idle", 0, 0, 0, 0

    def line(self):
        return self.sda & self.out

    def drive(self, scl, sda):
        if scl and self.scl and sda != self.sda:               # start or stop
            if self.sda and not sda:
                self.state, self.bits, self.n, self.out = "device", 0, 0, 1
            else:
                self.state, self.out = "idle", 1
        elif scl and not self.scl:                             # rising edge: a bit is read
            self.rise(sda)
        elif self.scl and not scl:
            self.fall()
        self.scl, self.sda = scl, sda

    def rise(self, sda):
        if self.state in ("device", "high", "low", "write") and self.n < 8:
            self.bits = self.bits << 1 | (sda & self.out)
            self.n += 1
        elif self.state == "read":
            self.n += 1
            if self.n == 9 and sda:                            # no acknowledge: last byte
                self.state = "idle"

    def fall(self):
        s = self.state
        if s in ("device", "high", "low", "write"):
            if self.n == 8:
                self.out, self.n = 0, 9                        # acknowledge
            elif self.n == 9:
                b, self.bits, self.n, self.out = self.bits & 0xFF, 0, 0, 1
                if s == "device":
                    self.state = "idle" if b >> 4 != 0xA else "read" if b & 1 else "high"
                    if self.state == "read":
                        self.give()
                elif s == "high":
                    self.addr, self.state = b << 8, "low"
                elif s == "low":
                    self.addr, self.state = (self.addr | b) & 0x1FFF, "write"
                else:
                    self.mem[self.addr] = b
                    self.addr = self.addr & ~31 | (self.addr + 1) & 31
                    self.writes += 1
        elif s == "read":
            if self.n == 8:
                self.out = 1                                   # the ARM acknowledges
            elif self.n >= 9:
                self.addr = (self.addr + 1) & 0x1FFF
                self.give()
            else:
                self.out = self.byte >> (7 - self.n) & 1
        elif s == "idle":
            self.out = 1

    def give(self):
        self.byte, self.n = self.mem[self.addr], 0
        self.out = self.byte >> 7


class Files:
    """MD's file service: numbered sets, pad sounds, panel files, one test file"""

    def __init__(self):
        self.data, self.open, self.label, self.log, self.bulk = {}, None, b"_____", [], None

    def command(self, u, p):
        sub, a = p[1], p[2:]
        r, data = 0, b""
        num = lambda k: struct.unpack_from("<H", a, k)[0]
        if sub == 0:
            self.open = ("set", a[1], num(2))
            self.data[self.open], self.pos = bytearray(), 0
            self.data["label", a[1], num(2)] = self.label
        elif sub == 1:
            r = self.use(("set", a[1], num(2)))
        elif sub == 2:
            r = int(u.md.card is not None)
        elif sub == 3:
            self.open = ("pad", num(0), num(2))
            self.data[self.open], self.pos = bytearray(), 0
        elif sub == 4:
            r = self.use(("pad", num(0), num(2)))
            if r == 0:
                r = 0
        elif sub == 6:
            r = 0 if ("set", a[1], num(2)) in self.data else -104
            data = bytes(self.data.get(("label", a[1], num(2)), b"_____")).ljust(6, b"\0")
        elif sub == 7:
            self.label = bytes(a[2:7])
        elif sub == 8:
            m = bytearray(125)
            for k in self.data:
                if k[0] == "set" and k[1] == a[1]:
                    m[k[2] >> 3] |= 1 << (k[2] & 7)
            data = bytes(m)
        elif sub == 9:
            d = self.data.get(self.open, b"")[self.pos:self.pos + num(0)]
            self.pos += len(d)
            r, data = len(d), bytes(d)
        elif sub == 0xA:
            n = num(0)
            d = self.data[self.open]
            d[self.pos:self.pos + n] = a[2:2 + n]
            self.pos += n
            r = n
        elif sub == 0xB:
            r = 0 if self.data.pop(("set", a[1], num(2)), None) is not None else -104
            for i in range(4):
                self.data.pop(("pad", num(2), i), None)
        elif sub in (0xD, 0xE, 0x12, 0x14):
            k = ("panel",) + struct.unpack_from("<2I", a)
            r = 0 if k in self.data else -104 if sub != 0xD else -1
            if sub == 0xE and k in self.data:
                data = bytes(self.data[k])
                r = len(data)
            if sub == 0x12:
                self.data.pop(k, None)
        elif sub == 0x13:
            self.open, self.pos = ("panel",) + struct.unpack_from("<2I", a), 0
            self.data[self.open] = bytearray()
        elif sub == 0xF:
            self.data.clear()
        elif sub == 0x15:
            self.bulk = ["out", struct.unpack_from("<I", a)[0]]
        elif sub == 0x17:
            self.bulk = ["in", struct.unpack_from("<I", a)[0], struct.unpack_from("<I", a)[0], u.ms]
            self.log.append((u.ms, sub, a[:12].hex(), "bulk"))
            return
        elif sub == 0x1B:
            u.reply(bytes(p[:2]))
            self.log.append((u.ms, sub, a[:12].hex(), ""))
            return
        elif sub == 0x1E:
            self.open, self.pos = ("test",), 0
            self.data[self.open] = bytearray()
        elif sub == 0x1F:
            r = self.use(("test",))
        elif sub == 0x20:
            self.data.pop(("test",), None)
        self.log.append((u.ms, sub, a[:12].hex(), r))
        u.reply(bytes(p[:2]) + struct.pack("<h", r) + data)

    def use(self, k):
        self.pos = 0
        if k not in self.data:
            return -104
        self.open = k
        return 0

    def step(self, u):
        """blocks through the two DSPs"""
        if not self.bulk:
            return
        if self.bulk[0] == "out":                              # card to SC: at most 1024 words each
            while self.bulk[1] > 0:
                d = bytes(self.data[self.open][self.pos:self.pos + min(self.bulk[1], 2048)]).ljust(min(self.bulk[1], 2048), b"\0")
                if not u.block(0, len(d) // 2, d):
                    return
                self.pos += len(d)
                self.bulk[1] -= len(d)
            self.bulk = None
        elif u.program == "mp3":
            rd, wr, n = u.r16(0x40208), u.r16(0x4020A), u.r16(0x40206)
            while n and rd != wr and self.bulk[1] > 0:
                h = 0x40000 + 2 * u.r16(0x40204) + 8 * rd
                words = u.r32hl(h + 4)
                at = SDRAM + 2 * u.r32hl(0x40200) + 2352 * rd
                d = u.dsp_read(at, 2 * words, "bulk")
                f = self.data[self.open]
                f[self.pos:self.pos + len(d)] = d
                self.pos += len(d)
                self.bulk[1] -= len(d)
                rd = (rd + 1) % n
                u.w16(0x40208, rd)
            if self.bulk[1] <= 0:
                u.reply(b"\x10\x17" + struct.pack("<i", self.bulk[2]))
                self.bulk = None


class Unit:
    cpi = 12.0                                                  # clocks of 54 MHz per instruction

    def __init__(self, path, md=None, held=(), switches=None, heap=None, eeprom=None, poison=False, cd_player=False, verbose=False):
        raw = self.raw = bytearray(open(path, "rb").read())
        if heap:                                               # F37: start value of _memory_size
            assert struct.unpack_from("<3I", raw, 0x107A4) == (4, 0x18CCB14, 0x30000)
            struct.pack_into("<I", raw, 0x107AC, heap)
        self.keep = HEAP + struct.unpack_from("<I", raw, 0x107AC)[0]           # first address behind the heap
        self.verbose, self.poison = verbose, poison
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.ctl_set_cpu_model(UC_CPU_ARM_TI925T)                # ARMv4T, as in the unit
        uc.mem_map(0, 0x8000)
        uc.mem_map(0x40000, 0x20000)
        uc.mem_map(0x100000, 0x200000)
        uc.mem_map(SDRAM, 0x1000000)
        uc.mem_write(0x100000, bytes(raw).ljust(0x200000, b"\xFF"))
        self.per = {}
        uc.mmio_map(0x30000, 0x1000, self.per_read, None, self.per_write, None)
        uc.mmio_map(0x6900000, 0x1000, lambda *a: 0x0B, None, self.lcd_write, None)
        self.eeprom = Eeprom(eeprom)
        self.pins = 0xFFFF & ~(1 << 2) & ~(1 << 5) & ~(2 if cd_player else 0), 0xFFFF & ~(1 << 10)
        self.t, self.ms, self.next_ms = 0.0, 0.0, 1.0
        self.pending = set()
        self.rx0, self.rx1, self.tx0, self.tx1 = collections.deque(), collections.deque(), bytearray(), bytearray()
        self.md = md or MD()
        self.files = Files()
        self.held, self.switches = list(held), {"SELECT": 1, "REVERSE": 1, "WHEEL": 1, "LOCK": 0, "RESET": 0, "LID": 0, "RANGE": 1, **(switches or {})}
        self.lamps, self.panel_log = {}, []
        self.dma, self.dsp_area, self.hits, self.seen, self.frames = collections.Counter(), {}, {}, set(), 0
        self.heap_high = 0
        self.running, self.program, self.pads, self.dsp_position = False, None, {}, 0
        self.mdlog = []
        self.sync = False
        uc.hook_add(UC_HOOK_INTR, self.intr)
        uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.watched, None, HEAP, TOP - 1)
        uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.watched, None, IRAM[0], IRAM[1] - 1)
        uc.hook_add(UC_HOOK_EDGE_GENERATED, self.edge)
        uc.hook_add(UC_HOOK_MEM_READ, self.mailbox, None, 0x40168, 0x4016F)
        self.broken, self.swis = None, {}
        self.regs(cpsr=0xD3, pc=0x110000)
        self.wheel = None                                      # speed of the platter, +-, 14 bits
        self.wheel_next, self.motor, self.backwards, self.turning = 0, False, False, False
        self.slice = 900
        self.steps = 0

    # ---- memory
    def r(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def w(self, a, b):
        self.uc.mem_write(a, bytes(b))

    def r16(self, a):
        return struct.unpack("<H", self.r(a, 2))[0]

    def w16(self, a, v):
        self.w(a, struct.pack("<H", v & 0xFFFF))

    def r32(self, a):
        return struct.unpack("<I", self.r(a, 4))[0]

    def w32(self, a, v):
        self.w(a, struct.pack("<I", v & 0xFFFFFFFF))

    def r32hl(self, a):
        return self.r16(a) << 16 | self.r16(a + 2)

    def w32hl(self, a, v):
        self.w16(a, v >> 16)
        self.w16(a + 2, v)

    def regs(self, cpsr=None, pc=None):
        if cpsr is not None:
            self.uc.reg_write(UC_ARM_REG_CPSR, cpsr)
        if pc is not None:
            self.uc.reg_write(UC_ARM_REG_PC, pc)

    # ---- what the check is about
    def watched(self, uc, kind, a, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        zone = "internal RAM" if a < SDRAM else "heap" if a < self.keep else "freed part of the heap" if a < HEAP_END else "behind the heap"
        k = zone, "write" if kind == UC_MEM_WRITE else "read", pc
        e = self.hits.setdefault(k, [0, a, a, self.ms])
        e[0] += 1
        e[1], e[2] = min(e[1], a), max(e[2], a + size - 1)

    def area(self, who, at, n):
        """memory used by the DMA controller or by the DSP"""
        e = self.dsp_area.setdefault(who, [at, at + n])
        e[0], e[1] = min(e[0], at), max(e[1], at + n)
        if at + n > HEAP or at < SDRAM:
            self.hits.setdefault(("DSP or DMA, heap or behind", who, at), [0, at, at + n, self.ms])[0] += 1

    def dsp_read(self, at, n, who):
        self.area("DSP reads: " + who, at, n)
        return self.r(at, n)

    def dsp_write(self, at, d, who):
        self.area("DSP writes: " + who, at, len(d))
        self.w(at, d)

    def edge(self, uc, cur, prev, _):
        self.seen.add((cur.pc, cur.size))

    # ---- exceptions
    def intr(self, uc, n, _):
        """SWI 1, 2, 5: interrupts off, on, state. The mode does not change, so there is no need to stop"""
        c = uc.reg_read(UC_ARM_REG_CPSR)
        pc = uc.reg_read(UC_ARM_REG_PC)
        k = self.swis.get(pc)
        if k is None:
            op = self.r32(pc - 4)
            k = self.swis[pc] = op & 0xFFFFFF if op >> 24 & 0xF == 0xF else -1
        if k == 5:
            uc.reg_write(UC_ARM_REG_R0, c)
        elif k == 1:
            uc.reg_write(UC_ARM_REG_CPSR, c | 0x80)
        elif k == 2:
            uc.reg_write(UC_ARM_REG_CPSR, c & ~0x80)
        else:
            self.broken = RuntimeError(f"exception {n}, swi {k} at {pc:08x} ({name(pc)}), lr {uc.reg_read(UC_ARM_REG_LR):08x}, {self.ms} ms")
            uc.emu_stop()

    def irq(self):
        c = self.uc.reg_read(UC_ARM_REG_CPSR)
        if c & 0x80:
            return
        on = self.per.get(0x524, 0)
        if self.rx0:
            self.pending.add(12)
        if self.rx1:
            self.pending.add(13)
        ready = [n for n in sorted(self.pending) if on >> n & 1]
        if not ready:
            return
        self.level = ready[0]
        pc = self.uc.reg_read(UC_ARM_REG_PC)
        self.uc.reg_write(UC_ARM_REG_CPSR, c & ~0xBF | 0x92)
        self.uc.reg_write(UC_ARM_REG_SPSR, c)
        self.uc.reg_write(UC_ARM_REG_LR, pc + 4)
        self.uc.reg_write(UC_ARM_REG_PC, 0x18)

    # ---- peripherals
    def per_read(self, uc, o, n, _):
        v = self.per_value(o)
        return v if n < 4 else v | self.per_value(o + 2) << 16

    def per_value(self, o):
        if o == 0x300:
            return 0x1000 | self.rx0.popleft() if self.rx0 else 0
        if o == 0x380:
            return 0x1000 | self.rx1.popleft() if self.rx1 else 0
        if o == 0x30C:
            return 1 | (4 if self.rx0 else 0)
        if o == 0x38C:
            return 1 | (4 if self.rx1 else 0)
        if o in (0x306, 0x308, 0x386, 0x388):                  # bit 15: the FIFO is being cleared; bit 5 of 08: transmitter full
            return self.per.get(o, 0) & 0x7F00
        if o == 0x504:
            return 0xFFFF & ~sum(1 << n for n in self.pending)
        if o == 0x50C:
            return 0x24 + 4 * self.level
        if o == 0x50E:
            return 0
        if o == 0x588:
            return self.pins[0]
        if o == 0x58A:
            return self.pins[1] & ~2 | self.eeprom.line() << 1
        if o in (0x880, 0x882, 0x884):
            return self.per.get(o, 0) | 0x8000
        if o == 0xA44:
            return 0
        if o == 0x18A:                                         # timer 3 in the hardware set-up: 1 ms is over
            return 0xD2EF
        if o == 0x00A:
            return int((self.t % 1) * 54000)
        return self.per.get(o, 0)

    def per_write(self, uc, o, n, v, _):
        if n == 4:
            self.per_write(uc, o, 2, v & 0xFFFF, _)
            o, v = o + 2, v >> 16
        v &= 0xFFFF
        if o == 0x504:
            self.pending -= {k for k in range(16) if v >> k & 1}
            return
        if o in (0x306, 0x386) and v & 0x8000:
            (self.rx1 if o == 0x386 else self.rx0).clear()
        if o == 0x300:
            self.panel(v & 0xFF)
        elif o == 0x380:
            self.link(v & 0xFF)
        elif o in (0x588, 0x58A, 0x58C, 0x58E, 0x582):
            self.per[o] = v
            e, scl, sda = self.eeprom, self.eeprom.scl, getattr(self, "latch", 1)
            if o == 0x588 and v & 0x8000:
                scl = 1
            if o == 0x58C and v & 0x8000:
                scl = 0
            if o == 0x58A and v & 2:
                sda = 1
            if o == 0x58E and v & 2:
                sda = 0
            self.latch = sda
            if o in (0x588, 0x58C) and v & 0x4000:
                self.motor = o == 0x58C                        # GIO14 low = the platter turns
            if o in (0x58A, 0x58E) and v & 1:
                self.backwards = o == 0x58A                    # GIO16
            e.drive(scl, 1 if self.per.get(0x582, 0) & 2 else sda)
            return
        elif o == 0x600:
            old = self.per.get(o, 0x180)
            if not v & 0x100:
                self.running, self.program = False, None
            if old & 0x80 == 0 and v & 0x80:
                self.start_dsp()
        elif o == 0xA44 and v & 1:
            p = self.per.get
            n = p(0xA40, 0)
            src, dst = (SDRAM + (p(0xA38 + k, 0) << 16 | p(0xA3A + k, 0)) for k in (0, 4))
            self.dma[src, dst, n] += 1
            self.area("DMA reads", src, n)
            self.area("DMA writes", dst, n)
            self.w(dst, self.r(src, n))
        self.per[o] = v

    def lcd_write(self, uc, o, n, v, _):
        if o == 4 and v & 0xFF == 0xB0:
            self.frames += 1

    # ---- panel processor
    def panel(self, b):
        t = self.tx0
        if b >= 0xF8:
            return
        t.append(b)
        if t[0] == 0xF0:
            if b == 0xF7 and len(t) >= 4944:
                t.clear()
                self.rx0 += bytes([0x90, 0x2B, 0x7F])
            return
        if t[0] < 0x80:
            t.clear()
        if len(t) == 3:
            m = bytes(t)
            t.clear()
            self.panel_log.append((self.ms, m.hex()))
            if m[:2] == b"\x90\x26":
                self.report()
            elif m[0] == 0x90:
                self.lamps[m[1]] = m[2]

    def report(self):
        self.rx0 += bytes([0x90, 0x27, 0x19])
        for k, v in self.switches.items():
            self.rx0 += bytes([0x90, KEYS[k], v if k == "RANGE" else 0x7F * v])
        for k in self.held:
            self.rx0 += bytes([0x90, KEYS[k], 0x7F])
        self.rx0 += bytes([0x91, 0x40, 0, 0x90, 0x26, 0x7F])

    def key(self, k, on=1):
        self.rx0 += bytes([0x90, KEYS[k], 0x7F if on else 0])

    def press(self, k, ms=80, after=250):
        self.key(k)
        self.run(ms)
        self.key(k, 0)
        self.run(after)

    def switch(self, k, v, ms=100):
        self.switches[k] = v
        self.rx0 += bytes([0x90, KEYS[k], v if k == "RANGE" else 0x7F * v])
        self.run(ms)

    def tempo(self, percent100):
        v = abs(percent100)
        self.rx0 += bytes([0x91, v // 100 | (0x40 if percent100 > 0 else 0), v % 100])

    # ---- MD
    def link(self, b):
        t = self.tx1
        if b >= 0x80:
            t.clear()
        t.append(b)
        if t[0] == 0x80 and len(t) >= 2:
            n, k = t[1], 2
        elif t[0] == 0x90 and len(t) >= 3:
            n, k = t[1] | t[2] << 7, 3
        else:
            return
        if len(t) == k + n:
            bits = sum(x << 7 * i for i, x in enumerate(t[k:]))
            p = bits.to_bytes(n * 7 // 8 + 1, "little")[:n * 7 // 8]
            t.clear()
            self.request(p)

    def reply(self, p):
        n = (8 * len(p) + 6) // 7
        bits = int.from_bytes(p, "little")
        self.rx1 += bytes([0x80, n] if n < 128 else [0x90, n & 0x7F, n >> 7]) + bytes(bits >> 7 * i & 0x7F for i in range(n))

    def request(self, p):
        if p[0] == 0x10:
            return self.files.command(self, p)
        code, a0, a1, a2 = struct.unpack_from("<B3I", p)
        self.mdlog.append((self.ms, code, a0, a1, a2))
        if code in (8, 0xA):
            self.title = b"\0" * 32
            keep, self.w_title = self.uc, None
            box = {}
            fake = type("S", (), {"ms": self.ms, "w": lambda s, at, d: box.update(d=bytes(d))})()
            if code == 0xA and a2 == 0:
                self.md.command(fake, code, a0, 0, a2)
            self.reply(struct.pack("<BI", code, a0) + box.get("d", self.album_title())[:32].ljust(32, b"\0"))
            return
        if code == 0xF:
            self.reply(struct.pack("<BII", code, a0, {0: 0x19, 1: 1}.get(a1, 0)))
            return
        r = self.md.command(self, code, a0, a1, a2)
        if code in (0, 3, 7, 9, 0xB, 0xC, 0xE, 0x11):
            self.reply(struct.pack("<BII", code, a0, r & 0xFFFFFFFF))

    def album_title(self):
        return b"VNEXT SIM".ljust(16, b"\0") + b"FULL 0000"

    def block(self, a, b, data):
        """one block from MD into the memory of the DSP"""
        if not self.running or self.program != "fx":
            return False
        wr, rd, n = self.r16(0x40214), self.r16(0x40212), self.r16(0x40210)
        if n == 0 or (wr + 1) % n == rd:
            return False
        h = 0x40000 + 2 * self.r16(0x4020E) + 8 * wr
        self.w32hl(h, a)
        self.w32hl(h + 4, b)
        self.w(0x40000 + 2 * self.r16(0x4020C) + 2352 * wr, data)
        self.w16(0x40214, (wr + 1) % n)
        return True

    def fifo_push(self, i, f):
        return self.block(i, f, struct.pack("<II", i & 0x1FFFFFF, f) * 294)

    # ---- DSP
    def start_dsp(self):
        self.running = True
        self.program = "mp3" if self.r(0x18CCB24, 1) == b"\1" else "fx"
        for a in range(0x40200, 0x40216, 2):
            self.w16(a, 0)
        self.w16(0x4020C, 0x5000)
        self.w16(0x4020E, 0x4F00)
        self.w16(0x40210, 8)
        self.w16(0x40204, 0x4E00)
        self.w16(0x40206, 8)                                 # SC has room for 8 blocks at 018bb2a4
        self.w16(0x40168, 0x400)
        self.w16(0x40178, 0)
        self.pads.clear()

    def mailbox(self, uc, kind, a, size, v, _):
        if self.running and self.program == "fx":
            c = self.r16(0x40168)
            if c & 0x200:
                self.w32hl(0x4016A, self.r32hl(0x40154))
                self.w16(0x40168, c & ~0x3FF)
            self.w16(0x4016E, self.r16(0x4015C))

    def dsp(self, ms):
        if not self.running or self.program != "fx" or self.r16(0x40184):
            return
        self.mailbox(None, 0, 0, 0, 0, None)
        for i in range(4):
            self.w16(0x40170 + 2 * i, self.r16(0x4015E + 2 * i))
        c = self.r16(0x40168)
        v = self.r16(0x4015A)
        sp = v - 0x10000 if v >> 15 else v
        base, size = self.r32hl(0x40100), 5 * self.r32hl(0x40114)
        if base and size:
            self.area("DSP reads: song", SDRAM + 2 * base, 2 * size)
        if not c & 0x400 and sp and base and size:
            p, stop = self.r32hl(0x4016A) - base, self.r32hl(0x40180) - base
            move = int(44.1 * ms * 2 * sp / 2048) & ~1
            d = (stop - p) % size if sp > 0 else (p - stop) % size
            if 0 <= stop < size and d <= abs(move):
                self.w32hl(0x4016A, base + stop)
                self.w16(0x40168, c | 0x400)
            else:
                self.w32hl(0x4016A, base + (p + move) % size)
        self.pad_step(ms)

    def pad_step(self, ms):
        b = self.r16(0x40178)
        words = int(88.2 * ms)
        for i in range(4):
            at, ln = 0x40134 + 8 * i, 0x40138 + 8 * i
            if b >> i & 1:
                n = self.r32hl(ln)
                self.pads[i] = [0, n]
                b = b & ~(1 << i) | 1 << 4 + i
                if n:
                    self.area("DSP reads: pads", SDRAM + 2 * self.r32hl(at), 2 * n)
            if b >> 4 + i & 1 and i in self.pads and len(self.pads[i]) == 2:
                p = self.pads[i]
                p[0] += words
                if p[0] >= p[1]:
                    p[0] = 0
                    if not b >> 12 + i & 1:
                        b &= ~(1 << 4 + i)
            if b >> 8 + i & 1:
                p = self.pads.get(i)
                if not p or len(p) != 5:
                    p = self.pads[i] = [0, self.r32hl(at), self.r32hl(ln), self.r32hl(0x401B4), self.r32hl(0x401B8)]
                n, a0, n0, a1, n1 = p
                for k in range(0, words):
                    if n >= n0 + n1:
                        b &= ~(1 << 8 + i)                     # memory full
                        break
                    where = a0 + n if n < n0 else a1 + n - n0
                    if k == 0 or n == n0:
                        run = min(words - k, (n0 if n < n0 else n0 + n1) - n)
                        self.dsp_write(SDRAM + 2 * where, bytes((i * 40 + (n + j) * 7) & 0xFF for j in range(2 * run)), "recording")
                    n += 1
                p[0] = n
                self.w32hl(ln, min(n, n0))
                if n > n0:
                    self.w32hl(0x401B8, n - n0)
            elif i in self.pads and len(self.pads[i]) == 5:
                del self.pads[i]
        self.w16(0x40178, b)

    # ---- time
    def tick(self):
        self.ms += 1
        self.pending.add(0)
        self.md.step(self, 1)
        self.files.step(self)
        self.dsp(1)
        v = self.wheel if self.wheel is not None else 0 if not self.motor else -474 if self.backwards else 474      # 474 = normal speed
        if (v or self.turning) and self.ms >= self.wheel_next and len(self.rx0) < 100:
            self.turning = bool(v)
            self.rx0 += bytes([0xE3, -v & 0x7F, (-v & 0x3FFF) >> 7])
            self.wheel_next = self.ms + 10

    def run(self, ms, until=None):
        end = self.ms + ms
        uc = self.uc
        while self.ms < end:
            self.irq()
            pc = uc.reg_read(UC_ARM_REG_PC)
            if pc == 0x110060:                                 # clears all RAM with bursts; done here at once
                self.w(4, bytes(0x7FFC))
                if self.poison:                                # what a new variable could leave there
                    self.w(self.keep, JUNK * ((TOP - self.keep) // 4))
                    self.w(IRAM[0], JUNK * ((IRAM[1] - IRAM[0]) // 4))
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                continue
            try:
                uc.emu_start(pc | uc.reg_read(UC_ARM_REG_CPSR) >> 5 & 1, 0x110060 if self.ms < 5 else 0xFFFFFFF0, count=self.slice)
            except UcError as e:
                pc = uc.reg_read(UC_ARM_REG_PC)
                raise RuntimeError(f"{e} at {pc:08x} ({name(pc)}), lr {uc.reg_read(UC_ARM_REG_LR):08x}, {self.ms} ms") from None
            if self.broken:
                raise self.broken
            self.t += self.slice * self.cpi / 54000
            self.steps += 1
            while self.t >= self.next_ms:
                self.next_ms += 1
                self.tick()
            if until and until(self):
                return True
        return False

    # ---- results
    def prop(self, n):
        """value of a property, from the table of the program"""
        return self.r32(0x18C514C + 4 * n)

    def picture(self):
        return self.r(0x18A3810, 0x4000)

    def show(self, path=None):
        p = self.picture()
        if path:
            from PIL import Image
            Image.frombytes("L", (128, 128), bytes(255 if x else 30 for x in p)).resize((384, 384), 0).save(path)
        return p

    def report_hits(self):
        out = []
        for (zone, kind, pc), (n, lo, hi, ms) in sorted(self.hits.items(), key=lambda x: (x[0][0], x[0][2])):
            out.append(f"  {zone:26} {kind:6} {pc:08x} {name(pc):28} {n:7} x  {lo:08x}-{hi:08x}  first at {ms:.0f} ms")
        return out
