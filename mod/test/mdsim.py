"""Runs an MD update file (original or modified) in an ARM emulator.

Real code: everything in the file, that is the original application and the new code, tasks 1, 2, 3 and 5, and the 1 ms audio interrupt.
Modelled: kernel services, SD controller and card (sdmodel.py), decoder DSP, audio link to SC, an empty CD drive.
Time is simulated in microseconds; ARM code costs `cpi` cycles of 54 MHz per instruction, controller accesses, transfers and the DSP have their own times.
The tasks take turns of one millisecond, as in the unit: a task can be interrupted at any jump, not only when it calls the kernel.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "analysis", "scripts"), HERE]
sys.dont_write_bytecode = True
import fwimage  # noqa: E402
from sdmodel import Host  # noqa: E402
from unicorn import (UC_ARCH_ARM, UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE, UC_MODE_ARM, Uc, UcError)  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,  # noqa: E402
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                               UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP)

STOP = 0x30000000
RESERVED = 0x3400, 0x7400                                      # FAST in wav.c: internal RAM
FAST_CPI = 3.6                                                 # clocks per instruction there: one for the instruction, three more for a multiplication, one for every word
REGS = [UC_ARM_REG_CPSR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
        UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC]     # CPSR first: it selects the bank
R0, SP, LR, PC = 1, 14, 15, 16
KERNEL = {0x935240: "wai_sem", 0x93549C: "pol_sem", 0x9353C8: "sig_sem", 0x934FCC: "snd_mbx", 0x935090: "rcv_mbx", 0x935160: "prcv_mbx",
          0x934388: "act_tsk", 0x933E18: "dly_tsk", 0x934274: "nothing", 0x3078: "nothing", 0x3004: "nothing", 0x935B98: "nothing", 0x935B20: "nothing", 0x93306C: "ticks", 0x92A93C: "delay", 0x931290: "link_send",
          0x933664: "dsp_set", 0x933718: "dsp_reload", 0x933458: "dsp_tx", 0x9334E8: "dsp_rx", 0x92F9A4: "index_clear"}
TASKS = {2: (0x92FDB8, 0xD865F0), 3: (0x925FFC, 0xD855F0), 5: (0x9238E8, 0xD835F0)}


class Task:
    def __init__(self, name, entry, sp):
        self.name, self.entry, self.sp0, self.state, self.again = name, entry, sp, "dormant", False

    def start(self, args=()):
        self.regs = [0] * 17
        self.regs[0], self.regs[SP], self.regs[LR], self.regs[PC] = 0x1F, self.sp0, STOP, self.entry
        for i, a in enumerate(args):
            self.regs[R0 + i] = a & 0xFFFFFFFF
        self.state = "ready"
        self.low = self.sp0


class EmptyDrive:
    """ATAPI CD drive without a disc: every command that needs one ends with "not ready, no medium". Offsets from 0x06900010."""

    def __init__(self):
        self.status, self.reason, self.count, self.state, self.packet, self.buf, self.expect = 0x50, 0, 0, "idle", b"", b"", 0

    def _done(self, bad=False):
        self.status, self.reason, self.state = 0x51 if bad else 0x50, 3, "idle"

    def _give(self, d):
        self.buf, self.count, self.status, self.reason, self.state = d, len(d), 0x58, 2, "in"

    def read(self, off):
        if off == 0:
            v = int.from_bytes(self.buf[:2], "little")
            self.buf = self.buf[2:]
            if not self.buf:
                self._done()
            return v
        return {2: 0x20, 4: self.reason, 8: self.count & 255, 10: self.count >> 8, 14: self.status, 28: self.status}.get(off, 0)

    def write(self, off, v):
        if off == 14 and v == 0xA0:
            self.state, self.status, self.reason, self.packet = "packet", 0x58, 1, b""
        elif off == 0 and self.state == "out":
            self.expect -= 2
            if self.expect <= 0:
                self._done()
        elif off == 0 and self.state == "packet":
            self.packet += struct.pack("<H", v & 0xFFFF)
            if len(self.packet) == 12:
                op = self.packet[0]
                if op == 0x03:                                 # REQUEST SENSE
                    self._give(bytes([0x70, 0, 2, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0x3A, 0, 0, 0, 0, 0])[:self.packet[4]])
                elif op == 0x5A:                               # MODE SENSE
                    page = bytes([self.packet[2] & 0x3F, 10]) + bytes(10)
                    self._give((struct.pack(">H", 18) + bytes(6) + page)[:self.packet[7] << 8 | self.packet[8]])
                elif op == 0x55:                               # MODE SELECT
                    self.expect = self.packet[7] << 8 | self.packet[8]
                    self.count, self.status, self.reason, self.state = self.expect, 0x58, 0, "out"
                else:
                    self._done(op not in (0xBB, 0x1B))


class Unit:
    poll_step = 20.0                # microseconds
    guard = 0                       # microseconds of computing time after which an endless loop is reported; slow, only for debugging

    def __init__(self, path, decoder=None, cpi=6.0, host=None):
        raw = self.raw = open(path, "rb").read()
        self.img = fwimage.IMAGES["md_app"]
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.mem_map(0, 0x10000)
        uc.mem_map(0x40000, 0x20000)
        uc.mem_map(0x100000, 0x200000)
        uc.mem_map(0x900000, 0x800000)
        uc.mem_map(STOP, 0x1000)
        uc.mem_write(0x100000, raw.ljust(0x200000, b"\xFF"))
        self.t = 0.0
        self.per = {}                                          # peripheral registers; pins high, UART ready to send
        self.host = Host(self, **(host or {}))
        uc.mmio_map(0x30000, 0x1000, lambda u, o, n, _: 0x0400 if o == 0x30C else self.per.get(o, 0xFFFF if o in (0x588, 0x58A) else 0), None,
                    lambda u, o, n, v, _: self.peripheral(o, v), None)
        uc.mmio_map(0x05100000, 0x1000, lambda u, o, n, _: self.host.read(o), None, lambda u, o, n, v, _: self.host.write(o, v & 0xFFFF), None)
        self.drive = EmptyDrive()
        uc.mmio_map(0x06900000, 0x1000, lambda u, o, n, _: self.drive.read(o - 0x10), None, lambda u, o, n, v, _: self.drive.write(o - 0x10, v), None)
        # what _c_int00 does: initial values, code to internal RAM and SDRAM (memory is zero already)
        for a, b in fwimage.cinit_records(self.img):
            uc.mem_write(a, b)
        for s in self.img.segments:
            if s.name in ("IRAM_CODE", "SDRAM_CODE"):
                uc.mem_write(s.addr, raw[s.file_off:s.file_off + s.size])
        self.sem = {i: [0, []] for i in range(1, 17)}
        self.mbx = {i: [[], []] for i in range(1, 5)}
        self.tasks = {k: Task(k, e, sp) for k, (e, sp) in TASKS.items()}
        self.decoded = []
        self.sent, self.sectors, self.dsp_loads, self.unknown = [], [], [], []
        self.decoder = decoder
        self.pending = self.sending = None
        self.next_ms = 1000.0
        self.next_block = 0.0                                  # when the link to SC is free again (blocks that need no decoder)
        self.in_irq = self.running = False
        self.polls = self.main_calls = 0
        self.reader_starts, self.reader_at = 0, 0.0
        self.next_main = 0.0
        self.stops = dict(KERNEL)
        self.calls = {}
        for a in self.stops:
            uc.hook_add(UC_HOOK_CODE, self._stop, begin=a, end=a)
        self.us = cpi / 54.0 / 4
        self.us_fast = FAST_CPI / 54.0 / 4
        self.cut = False                                       # the running task has used up its millisecond
        self.switches = 0
        uc.hook_add(UC_HOOK_BLOCK, self._block)
        self.intruder = None
        uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self._reserved, begin=RESERVED[0], end=RESERVED[1] - 1)

    def peripheral(self, o, v):
        if o in (0x588, 0x58A):                                # writing sets output pins; reading gives the state of the pins, which are all high here
            return
        if o in (0x306, 0x308):
            v &= 0x7FFF                                        # UART FIFO reset bits clear themselves
        elif o == 0xA44 and v & 1:                             # DMA from the CD drive, done at once
            n = self.per.get(0xA40, 0) & ~3
            d = b"".join(self.drive.read(0).to_bytes(2, "little") for _ in range(n // 2))
            self.uc.mem_write(0x900000 + ((self.per.get(0xA3C, 0) & 0x3FF) << 16 | self.per.get(0xA3E, 0)), d)
            v &= ~1
        self.per[o] = v

    def _block(self, uc, a, n, _):
        self.t += n * (self.us_fast if RESERVED[0] <= a < RESERVED[1] else self.us)
        if self.t >= self.next_ms and not self.in_irq and not self.cut:
            self.cut = True
            uc.emu_stop()

    def _reserved(self, uc, kind, a, n, v, _):
        """internal RAM that the new code uses for WAV files, because the original only clears it at start-up: nobody else may touch it"""
        pc = uc.reg_read(UC_ARM_REG_PC)
        if not (0xE00000 <= pc < 0x1000000 or RESERVED[0] <= pc < RESERVED[1]):
            self.intruder = pc, a
            uc.emu_stop()

    def _stop(self, uc, a, n, _):
        uc.emu_stop()

    def replace(self, address, function):
        """function(unit, r0, r1, r2, r3) runs in place of the code at address"""
        if address not in self.stops:
            self.uc.hook_add(UC_HOOK_CODE, self._stop, begin=address, end=address)
        self.stops[address] = function

    def watch_memory(self, code, own):
        """Collects two kinds of mistakes the unit would not report:
        misaligned = accesses to an address that is not divisible by the size (the ARM7TDMI delivers wrong data then), as {(program counter, size): address};
        foreign = addresses outside `own` written by code in the range `code`."""
        self.misaligned, self.foreign = {}, set()

        def look(uc, kind, a, n, v, _):
            if a & n - 1:
                self.misaligned.setdefault((uc.reg_read(UC_ARM_REG_PC), n), a)
            if kind == UC_MEM_WRITE and not any(x <= a < y for x, y in own) and code[0] <= uc.reg_read(UC_ARM_REG_PC) < code[1]:
                self.foreign.add(a)
        self.uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, look)

    # ---- memory
    def mem(self, a, n): return bytes(self.uc.mem_read(a, n))
    def r8(self, a): return self.mem(a, 1)[0]
    def r16(self, a): return int.from_bytes(self.mem(a, 2), "little")
    def r32(self, a): return int.from_bytes(self.mem(a, 4), "little")
    def w8(self, a, v): self.uc.mem_write(a, bytes([v & 255]))
    def w16(self, a, v): self.uc.mem_write(a, struct.pack("<H", v & 0xFFFF))
    def w32(self, a, v): self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))

    # ---- execution
    def _enter(self, task):
        """run a task until it waits, ends, or has used up its millisecond"""
        uc = self.uc
        while True:
            for r, v in zip(REGS, task.regs):
                uc.reg_write(r, v)
            self.cut = False
            try:
                uc.emu_start(task.regs[PC], STOP, timeout=self.guard)
            except UcError as e:
                raise RuntimeError(f"task {task.name}: {e} at {uc.reg_read(UC_ARM_REG_PC):08x}, lr {uc.reg_read(UC_ARM_REG_LR):08x}") from None
            if self.intruder:
                raise RuntimeError("task %s: %08x uses internal RAM at %08x, which the new code takes for its own" % (task.name, *self.intruder))
            task.regs = [uc.reg_read(r) for r in REGS]
            pc = task.regs[PC]
            task.low = min(task.low, task.regs[SP])
            if pc == STOP:
                task.state = "dormant"
                task.result = task.regs[R0]
                if task.again:
                    task.again = False
                    task.start()
                return
            if pc not in self.stops:
                if not self.cut:
                    raise RuntimeError(f"task {task.name} stopped at {pc:08x}")
                self.switches += 1
                return
            f = self.stops[pc]
            task.regs[PC] = task.regs[LR]
            a = task.regs[R0:R0 + 4]
            if f not in ("ticks", "wai_sem", "sig_sem"):
                self.polls = 0
            r = f(self, *a) if callable(f) else getattr(self, "k_" + f)(task, *a)
            if r is not None:
                task.regs[R0] = r & 0xFFFFFFFF
            if task.state != "ready" or (not self.in_irq and self.t >= self.next_ms):
                return

    def interrupt(self, entry):
        """timer interrupt: runs to completion on a stack of its own"""
        t = Task("irq", entry, 0x7E00)
        t.start()
        self.in_irq = True
        while t.state != "dormant":
            self._enter(t)
        self.in_irq = False

    def millisecond(self):
        while self.t >= self.next_ms:
            self.next_ms += 1000
            self.dsp()
            if self.r8(0xD8E9C8):                              # main_loop_running
                self.interrupt(0x28A4)                         # dsp_out_tick
            self.dsp()

    def main_loop(self):
        """the main task between two commands: link, card change, card switch"""
        m = self.tasks.get("main") or self.tasks.setdefault("main", Task("main", 0x935C80, 0xD885F0))
        if m.state == "dormant" and "call" not in self.tasks and self.t >= self.next_main and self.running:
            self.next_main = self.t + 12000
            self.main_calls += 1
            m.entry = 0x935CC8 if self.main_calls & 1 else 0x935C80        # main_slot4_12ms, main_background
            m.start()

    def run(self, until=None, ms=1000):
        end = self.t + ms * 1000
        while self.t < end:
            if until and until():
                return True
            self.main_loop()
            for t in self.tasks.values():
                if t.state == "delay" and t.wake <= self.t:
                    t.state = "ready"
            ready = [t for t in self.tasks.values() if t.state == "ready"]
            for t in ready:
                if t.state == "ready":
                    self._enter(t)
                    self.millisecond()
            if not ready:
                times = [t.wake for t in self.tasks.values() if t.state == "delay"] + [self.next_ms]
                self.t = max(self.t, min(times))
                self.millisecond()
        return bool(until and until())

    def call(self, address, *args, ms=20000, name="call", sp=0xD885F0):
        """run a function as task 1 (the main task) and wait for it"""
        self.run(lambda: "main" not in self.tasks or self.tasks["main"].state == "dormant", ms)
        t = self.tasks[name] = Task(name, address, sp)
        t.start(args)
        if not self.run(lambda: t.state == "dormant", ms):
            raise RuntimeError(f"function {address:08x} has not returned after {ms} ms (stopped in {t.regs[PC]:08x}, state {t.state})")
        self.stack_used = t.sp0 - t.low
        del self.tasks[name]
        return t.result

    # ---- kernel services
    def k_nothing(self, t, *a): return 0
    def k_ticks(self, t, *a):
        self.polls += 1
        self.t += 1.0 if self.polls < 10 else self.poll_step   # somebody is waiting in a loop: larger steps save computing time
        return int(self.t // 2000)

    def k_delay(self, t, n, *a):
        """0092a93c, a loop that waits for the 2 ms counter"""
        ticks = (n >> 1) // 49 + 1
        t.wake = (self.t // 2000 + ticks) * 2000
        t.state = "delay"

    def k_dly_tsk(self, t, ms, *a):
        self.t += 2
        self.reader()
        t.wake = self.t + max(ms, 0) * 1000
        t.state = "delay"
        t.regs[R0] = 0

    def k_wai_sem(self, t, i, *a):
        s = self.sem[i]
        if s[0]:
            s[0] = 0
            return 0
        s[1].append(t)
        t.state = "sem"
        t.regs[R0] = 0

    def k_pol_sem(self, t, i, *a):
        s = self.sem[i]
        if s[0]:
            s[0] = 0
            return 0
        return -50

    def k_sig_sem(self, t, i, *a):
        s = self.sem[i]
        if s[1]:
            s[1].pop(0).state = "ready"
        elif s[0]:
            return -43
        else:
            s[0] = 1
        return 0

    def reader(self):
        if self.reader_starts and self.t >= self.reader_at:
            self.w8(0xA3DC82, 1)

    def k_snd_mbx(self, t, i, msg, *a):
        if i == 3 and self.r16(msg + 10) and self.reader_starts:
            self.reader_starts = 0
            self.w8(0xA3DC82, 0)
            return 0
        q, w = self.mbx[i]
        if w:
            o, p = w.pop(0)
            self.w32(p, msg)
            o.state = "ready"
        else:
            q.append(msg)
        return 0

    def k_rcv_mbx(self, t, i, p, *a):
        q, w = self.mbx[i]
        if q:
            self.w32(p, q.pop(0))
            return 0
        w.append((t, p))
        t.state = "mbx"
        t.regs[R0] = 0

    def k_prcv_mbx(self, t, i, p, *a):
        q, w = self.mbx[i]
        if not q:
            return -50
        self.w32(p, q.pop(0))
        return 0

    def k_act_tsk(self, t, i, *a):
        o = self.tasks.get(i)
        if i == 4:                                             # read-ahead for SD-Audio: only its flag is modelled
            self.reader_starts += 1
            assert self.reader_starts < 2, "task 4 started twice"
            self.reader_at = self.t + 1500
        elif o is None:
            self.unknown.append(f"act_tsk({i})")
        elif o.state == "dormant":
            o.start()
        else:
            o.again = True
        return 0

    def k_link_send(self, t, p, n, *a):
        self.sent.append(self.mem(p, n & 0xFFFF))
        return 0

    def k_index_clear(self, t, *a):                            # uses the block fill of the SDRAM controller
        self.uc.mem_write(0xB93754, b"\xFF" * 0x4000C)
        self.w32(0xB13750, 0xFFFFFFFF)
        return 0

    # ---- decoder DSP and link to SC, seen from the ARM
    def dsp_ready(self):
        self.w16(0x40220, 0x63B0)
        self.w16(0x40222, 0x63B1)
        self.w16(0x40224, 0x120)
        self.w16(0x40000 + 2 * 0x63B0, 0)
        self.w16(0x40180, 0x777)
        self.w16(0x40100, 0)
        self.pending = self.sending = None
        if self.r8(0xD8E9F2) == 0:                             # program for CD audio and silence: the DSP fetches the blocks itself
            self.w16(0x40204, 0x200)
            self.w16(0x40206, 56)
            self.w16(0x40208, 0)
            self.w16(0x4020A, 0)

    def k_dsp_set(self, t, mode, *a):
        if self.r8(0xD8E9F2) != mode:
            self.w8(0xD8E9F2, mode)
            self.k_dsp_reload(t, f"mode {mode}")
        return 0

    def k_dsp_reload(self, t, why="reload", *a):
        self.dsp_loads.append((round(self.t / 1000), why if isinstance(why, str) else "reload"))
        self.t += 8000
        if self.decoder:
            self.decoder.restart()
        self.dsp_ready()
        return 0

    k_dsp_tx = k_dsp_rx = k_dsp_reload

    def pair(self, a): return self.r16(a) << 16 | self.r16(a + 2)

    def dsp(self):
        if self.pending is None and self.r16(0x40100) == 0x510 and self.r16(0x4017C) == 0:
            base, first, end = 0x900000 + self.pair(0x40108), self.pair(0x40110), self.pair(0x40114)
            data = self.mem(base + first, end - first)
            out, size = 0x900000 + self.pair(0x40118), self.pair(0x4011C)
            assert end <= self.pair(0x4010C) and self.r16(0x40104) == 10
            if self.decoder:
                flag = self.r16(0x40000 + 2 * 0x6289)          # the only word of the decoder's memory that the new code sets
                pcm, us = self.decoder.decode(data, size, flag)
            else:
                pcm, us = bytes(size), 5000
            self.decoded.append((round(self.t), len(data), round(us)))
            self.pending = (self.t + us, out, pcm[:size].ljust(size, b"\0"))
            for a, v in ((0x40100, 0), (0x4017C, 1), (0x4017E, 0), (0x40176, 0)):
                self.w16(a, v)
        if self.pending and self.t >= self.pending[0]:
            _, out, pcm = self.pending
            self.uc.mem_write(out, pcm)
            self.w16(0x40178, len(pcm) >> 16)
            self.w16(0x4017A, len(pcm))
            self.w16(0x4017E, 2)
            self.pending = None
        flag = 0x40000 + 2 * 0x63B0
        if self.r8(0xD8E9F2) == 0:                             # pull mode
            rd, wr = self.r16(0x40208), self.r16(0x4020A)
            if rd != wr and self.r16(0x40204) and self.t >= self.next_block:
                self.next_block = max(self.t - 1000, self.next_block) + 3200
                h = 0x40000 + 2 * self.r16(0x40204) + 8 * rd
                self.sectors.append((self.t, self.pair(h), self.pair(h + 4), self.mem(0x900000 + 2 * self.pair(0x40200) + 2352 * rd, 2352)))
                self.w16(0x40208, (rd + 1) % self.r16(0x40206))
        elif self.r16(flag) == 1:
            if self.sending is None:                           # one block takes 3.2 ms on the link to SC
                self.sending = self.t + 3200
                self.sectors.append((self.t, self.pair(0x40240), self.pair(0x40244), self.mem(flag + 2, 2352)))
            if self.t >= self.sending:
                self.w16(flag, 0)
                self.sending = None

    # ---- life of the unit
    def boot(self, card=None):
        """main_task up to the main loop, then a card in the slot"""
        self.host.card = card
        self.dsp_ready()
        self.replace(0x933578, lambda u, *a: 0)                # dsp_init
        self.replace(0x90607C, lambda u, *a: 0)                # sda_reset_all: clears 1 MB for the SD-Audio code, which takes this simulator 14 s
        self.call(0x935C4C)                                    # main_init_system; in a modified file it copies the new code first
        self.w32(0xB13750, 0xFFFFFFFF)
        self.call(0x935C24)                                    # main_init_drivers: starts task 2, card detection, link
        self.call(0x935C20)
        self.w8(0xD8E9C8, 1)
        self.running = True
        self.run(ms=50)

    MSG = 0x10F0000

    def command(self, code, a=0, b=0, c=0, ms=20000):
        """a command from SC: returns the 32-bit answer, or the text for commands 08 and 0A"""
        self.uc.mem_write(self.MSG, struct.pack("<BIII", code, a & 0xFFFFFFFF, b, c))
        self.sent.clear()
        t = self.t
        r = self.call(self.r32(0x13349C + 8 * code), self.MSG, ms=ms)
        self.took = (self.t - t) / 1000
        return self.sent[-1][5:] if code in (8, 10) and self.sent else r

    def select_card(self, ms=10000):
        """what SC does after the switch has been set to SD: select, then ask for the status until it is not busy"""
        self.command(1, 0x01000000)
        t = self.t
        if not self.run(lambda: self.r16(0xA3DC8A) == 0, ms):
            raise RuntimeError("the card manager has not finished")
        self.mount_time = (self.t - t) / 1000
        return self.command(0, 0x01000000)
