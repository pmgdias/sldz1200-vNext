"""Runs SC's real playback code (sc_app: play_init, playback task, receive task, play_publish_state) against a
modelled MD, a modelled playback DSP and a minimal scheduler.  Only the kernel calls, link_command, GPIO, the property
store and the beat detector are replaced.

    MD model: class Medium (albums = list of lists of (length in frames, title)), class MD
    Sim(md).run(ms)
"""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import fwimage
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_MODE_ARM, Uc, UcError
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP)

M = 0xFFFFFFFF
STOP = 0x30000000
ALL = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
       UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR,
       UC_ARM_REG_PC, UC_ARM_REG_CPSR]
RING, TAGS = 0xF8A89C, 0xF8624C
BEAT = (0x3B08, 0x93AE84)                      # bpm_analyse_block, bpm_reset
FRAME = 2352


def s16(x):
    x &= 0xFFFF
    return x - 0x10000 if x >> 15 else x


def s32(x):
    x &= M
    return x - (1 << 32) if x >> 31 else x


class Medium:
    """kind: 'cd' (audio CD), 'mp3' (MP3 disc), 'sd' (card).  albums: [[(frames, title), ...], ...]"""

    def __init__(self, kind, albums, ident=None, rate=0):
        self.kind, self.albums, self.rate = kind, albums, rate
        secs = sum(t[0] for a in albums for t in a) // 75
        self.ident = ident if ident is not None else (sum(map(len, albums)) & 0x3FF) << 22 | secs

    def track(self, a, t):
        return self.albums[a][t] if a < len(self.albums) and t < len(self.albums[a]) else None


class MD:
    """Answers like md_app 00930600 / 00930488.  state: 0 ready, 1 loading, 2 none, 3 busy."""

    def __init__(self, disc=None, card=None, speed=8.0):
        self.disc, self.card, self.speed = disc, card, speed
        self.log, self.req, self.credit, self.mount = [], None, 0.0, {0: 0, 1: 0}
        self.sel = None
        self.length_override = {}

    def med(self, a0):
        return self.card if a0 & 0x1000000 else self.disc

    def status(self, a0):
        m = self.med(a0)
        if m is None:
            return 2
        which = 1 if a0 & 0x1000000 else 0
        if self.mount[which] > 0:
            self.mount[which] -= 1
            return 1
        return 0

    def command(self, sim, code, a0, a1, a2):
        m, alb, trk = self.med(a0), a0 >> 12 & 0xFFF, a0 & 0xFFF
        r = 0
        if code == 0:
            r = self.status(a0)
        elif code == 1:
            self.sel, self.req = a0 >> 24, None
            self.mount[a0 >> 24] = 2
        elif code == 2:
            self.req = None
            if a1 == 1:
                self.disc = None
        elif code == 3:
            r = {None: 2, "cd": 0, "mp3": 1, "sd": 0}[m and m.kind]
        elif code == 5:
            self.req = [a0, a1, a2]
        elif code == 7:
            r = len(m.albums) if m else 0
        elif code == 9:
            r = len(m.albums[alb]) if m and alb < len(m.albums) else 0
        elif code == 0xA:
            t = m and m.track(alb, trk)
            txt = t[1] if t else None
            sim.w(a1, (b"\xFF" * 32) if txt is None else txt.encode("ascii").ljust(32, b"\0")[:32])
        elif code == 0xB:
            if (alb, trk) in self.length_override:
                v = self.length_override[alb, trk]
                r = v.pop(0) if isinstance(v, list) else v
            elif m and m.kind == "mp3":
                r = 0xFFFFFF
            elif m and trk == 999:
                r = sum(t[0] for a in m.albums for t in a)
            else:
                t = m and m.track(alb, trk)
                r = t[0] if t else 0
        elif code == 0xC:
            r = m.ident if m else 0
        elif code == 0x11:
            r = 0x1000 + a1
        self.log.append((sim.ms, code, a0, a1, a2, r))
        return r

    def busy(self, sim):
        return self.req is not None or sim.r16(0x40212) != sim.r16(0x40214)

    def step(self, sim, ms):
        self.credit = min(self.credit + self.speed * 75 * ms / 1000, 8)
        while self.req and self.credit >= 1:
            i, first, n = self.req
            if self.med(i) is None:
                self.req = None
                break
            t = self.med(i).track(i >> 12 & 0xFFF, i & 0xFFF) if self.med(i) else None
            flags = self.med(i).rate << 26 if self.med(i) else 0
            if t and first >= t[0] and (self.med(i).kind == "mp3" or getattr(self.med(i), "mark_end", False)):
                flags |= 0x40000000
            if not sim.fifo_push(i & 0x1FFFFFF | flags, first):
                break
            self.credit -= 1
            self.req = [i, first + 1, n - 1] if n > 1 else None


class Task:
    def __init__(self, name, sp):
        self.name, self.sp, self.ctx, self.wait, self.wake, self.sync = name, sp, None, None, None, False


class Sim:
    def __init__(self, md, verbose=False, card_selected=0):
        self.md, self.verbose = md, verbose
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.mem_map(0, 0x10000)
        uc.mem_map(0x30000, 0x30000)
        uc.mem_map(0x100000, 0x200000)
        uc.mem_map(0x900000, 0x1000000)
        uc.mem_map(STOP, 0x1000)
        img = fwimage.IMAGES["sc_app"]
        for a, b in fwimage.memory(img).items():
            uc.mem_write(a, b)
        for a, b in fwimage.cinit_records(img):
            uc.mem_write(a, bytes(b))
        self.ms, self.calls = 0.0, 0
        self.sem = {}
        self.prop = {0x4001: card_selected, 8: 10000, 0x13: 0}
        self.plog, self.events, self.unblocked = [], [], []
        self.tasks = {}
        self.cur = None
        self.main = Task("main", 0x1800000)
        self.main_q = []
        self.w32hl(0x40100, (RING - 0x900000) // 2)
        self.w32hl(0x40114, 300 * 1176)
        self.w16(0x4020C, 0x5000)
        self.w16(0x4020E, 0x4000)
        self.w16(0x40210, 8)
        self.w16(0x40168, 0x400)
        self.w32hl(0x4016A, (RING - 0x900000) // 2)
        self.w16(0x30588, 0xFFFF)
        self.w16(0x3058A, 0xFFFF)
        self.stubs = {}
        S = self.stub
        S(0x9418F8, self.k_wai_sem)
        S(0x941A80, self.k_sig_sem)
        S(0x941B54, self.k_pol_sem)
        S(0x93F3A4, self.k_dly)
        S(0x93F914, self.k_act)
        for a in (0x3D9C, 0x3E10, 0x93EEAC, 0x93F0E8, 0x93F800, 0x93F54C, 0x93C6C4, 0x93C6D4, 0x93C69C, 0x93C6B0, 0x93C5E8, 0x91E72C,
                  0x912C14, 0x919B64):
            S(a, lambda *r: 0)
        S(0x93C50C, self.k_ticks)
        S(0x93C858, lambda *r: int(self.md.busy(self)))
        S(0x93C7C4, lambda *r: 0)
        S(0x93C8A0, lambda *r: 0)
        S(0x93C5B0, lambda *r: 1)
        S(0x93C5CC, lambda *r: 1)
        S(0x938F60, self.h_link)
        S(0x913500, lambda *r: int(self.md.card is not None))
        S(0x919E8C, self.h_pset)
        S(0x919DA4, lambda i, *r: self.prop.get(i & 0xFFFF, 0) & M)
        for n in self.bpm():
            S(n, lambda *r: 0)
        uc.hook_add(UC_HOOK_MEM_READ, self.h_dspread, None, 0x40168, 0x4016F)
        self.heard, self.bad = [], 0
        self.play = 0
        self.last_i = None

    # ---- small helpers
    @staticmethod
    def bpm():
        return BEAT

    def w(self, a, b):
        self.uc.mem_write(a, bytes(b))

    def r(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def w16(self, a, v):
        self.w(a, struct.pack("<H", v & 0xFFFF))

    def w32(self, a, v):
        self.w(a, struct.pack("<I", v & M))

    def r16(self, a):
        return struct.unpack("<H", self.r(a, 2))[0]

    def r32(self, a):
        return struct.unpack("<I", self.r(a, 4))[0]

    def w32hl(self, a, v):
        self.w16(a, v >> 16)
        self.w16(a + 2, v)

    def r32hl(self, a):
        return self.r16(a) << 16 | self.r16(a + 2)

    def stub(self, a, fn):
        self.w32(a, 0xE1A0F00E)          # mov pc, lr
        self.stubs[a] = fn
        self.uc.hook_add(UC_HOOK_CODE, self.h_stub, None, a, a)

    def h_stub(self, uc, a, size, ud):
        r = self.stubs[a](*[uc.reg_read(x) for x in ALL[:4]])
        if r is not None:
            uc.reg_write(UC_ARM_REG_R0, r & M)

    def block(self, why):
        t = self.cur
        t.ctx = [self.uc.reg_read(x) for x in ALL]
        t.wait = why
        self.uc.emu_stop()

    # ---- kernel
    def k_wai_sem(self, n, *r):
        if self.sem.get(n, 0) > 0 and not (n == 2 and not self.cur.sync):
            self.sem[n] -= 1
            self.cur.sync = False
            return 0
        self.cur.sync = True
        self.block(("sem", n))

    def k_sig_sem(self, n, *r):
        self.sem[n] = self.sem.get(n, 0) + 1
        return 0

    def k_pol_sem(self, n, *r):
        t = self.cur
        if self.sem.get(n, 0) > 0:
            self.sem[n] -= 1
            t.wake = None
            return 0
        if t.name == "task2":              # equal priorities, 1 ms round robin (tick_rotate_tasks)
            if t.wake is None:
                t.wake = self.ms + 1
            if self.ms < t.wake:
                self.block(("time", t.wake))
                return None
            t.wake = None
        return -50

    def k_dly(self, n, *r):
        t = self.cur
        if t is None:
            return 0
        if t.wake is None:
            t.wake = self.ms + n
        if self.ms >= t.wake:
            t.wake = None
            return 0
        self.block(("time", t.wake))

    def k_act(self, n, *r):
        entry = {2: 0x90B5C0, 3: 0x909700}[n]
        t = Task(f"task{n}", 0x1800000 - n * 0x10000)
        t.ctx = [0] * 13 + [t.sp, STOP, entry, 0x1F]
        self.tasks[n] = t
        return 0

    def k_ticks(self, *r):
        self.calls += 1
        t = self.cur
        if t is not None and t.name == "task3":
            if t.wake is None:
                t.wake = self.ms + 1
            if self.ms < t.wake:
                self.block(("time", t.wake))
                return None
            t.wake = None
        return int(self.ms) // 2

    def h_link(self, cmd, *r):
        code = self.r(cmd, 1)[0]
        a0, a1, a2 = struct.unpack("<3I", self.r(cmd + 4, 12))
        res = self.md.command(self, code, a0, a1, a2)
        if code in (0, 3, 7, 9, 0xB, 0xC, 0xE, 0xF, 0x11):
            self.w32(cmd + 0x10, res)
        if self.verbose:
            print(f"   {self.ms:8.0f} ms  cmd {code:02x} {a0:07x} {a1:x} {a2:x} -> {res:x}")
        return 0

    def h_pset(self, i, v, *r):
        i16 = i & 0xFFFF
        if self.prop.get(i16) != v or i & 0xFF0000 == 0x20000:
            self.plog.append((self.ms, i16, s32(v)))
            if i16 == 0x4004:
                self.events.append((self.ms, s32(v)))
        self.prop[i16] = v
        return v

    # ---- DSP model
    def h_dspread(self, uc, acc, a, size, v, ud):
        if a == 0x40168:
            c = self.r16(0x40168)
            if c & 0x200:
                self.w32hl(0x4016A, self.r32hl(0x40154))
                self.w16(0x40168, c & ~0x3FF)
        elif a == 0x4016E:
            self.w16(0x4016E, self.r16(0x4015C))

    def dsp_step(self, ms):
        self.w16(0x4016E, self.r16(0x4015C))
        c = self.r16(0x40168)
        if c & 0x200:
            self.h_dspread(None, 0, 0x40168, 2, 0, None)
            c = self.r16(0x40168)
        sp = s16(self.r16(0x4015A))
        if c & 0x400 or sp == 0:
            return
        base, size = self.r32hl(0x40100), 5 * self.r32hl(0x40114)
        p, stop = self.r32hl(0x4016A) - base, self.r32hl(0x40180) - base
        move = int(44.1 * ms * 2 * sp / 2048) & ~1
        d = (stop - p) % size if sp > 0 else (p - stop) % size
        self.note(base, size, p, move if not (0 <= stop < size and d <= abs(move)) else (d if sp > 0 else -d))
        if 0 <= stop < size and d <= abs(move):
            self.w32hl(0x4016A, base + stop)
            self.w16(0x40168, c | 0x400)
            return
        self.w32hl(0x4016A, base + (p + move) % size)

    def note(self, base, size, p, move):
        """records every ring frame the DSP plays"""
        if base != (RING - 0x900000) // 2:
            self.hold = getattr(self, "hold", 0) + 1
            return
        a, b = p // 1176, (p + move) // 1176
        for k in range(a, b + 1) if move >= 0 else range(a, b - 1, -1):
            k %= 1500
            if k == self.last_i:
                continue
            self.last_i = k
            i, f = struct.unpack("<II", self.r(TAGS + 12 * k, 8))
            ok = self.r(RING + k * FRAME, 8) == struct.pack("<II", i & 0x1FFFFFF, f)
            self.heard.append((self.ms, i, f, ok))

    def fifo_push(self, i, f):
        wr, rd, n = self.r16(0x40214), self.r16(0x40212), self.r16(0x40210)
        if (wr + 1) % n == rd:
            return False
        h = 0x40000 + 2 * self.r16(0x4020E) + 8 * wr
        self.w32hl(h, i)
        self.w32hl(h + 4, f)
        self.w(0x40000 + 2 * self.r16(0x4020C) + FRAME * wr, struct.pack("<II", i & 0x1FFFFFF, f) * (FRAME // 8))
        self.w16(0x40214, (wr + 1) % n)
        return True

    # ---- scheduler
    def go(self, t):
        """runs task t until it blocks; True when a plain call has returned"""
        self.cur = t
        self.uc.reg_write(UC_ARM_REG_CPSR, t.ctx[16])      # mode first, sp and lr are banked
        for x, v in zip(ALL[:16], t.ctx):
            self.uc.reg_write(x, v)
        t.wait = None
        pc = t.ctx[15]
        try:
            self.uc.emu_start(pc, STOP, timeout=60_000_000)
        except UcError as e:
            raise RuntimeError(f"{t.name}: {e} at {self.uc.reg_read(UC_ARM_REG_PC):08x}")
        self.cur = None
        if t.wait is None:
            if self.uc.reg_read(UC_ARM_REG_PC) != STOP:
                raise RuntimeError(f"{t.name} still running at {self.uc.reg_read(UC_ARM_REG_PC):08x}")
            t.ctx = None
            return True
        return False

    def ready(self, t):
        if t.ctx is None:
            return False
        if t.wait is None:
            return True
        k, v = t.wait
        return self.sem.get(v, 0) > 0 if k == "sem" else self.ms >= v

    def irq(self, f, *a):
        t = Task("irq", 0x17C0000)
        t.ctx = [x & M for x in a] + [0] * (13 - len(a)) + [t.sp, STOP, f, 0x1F]
        assert self.go(t), "interrupt code blocked"
        return self.uc.reg_read(UC_ARM_REG_R0)

    def call(self, f, *a):
        self.main_q.append((f, a))

    def pump_main(self):
        while True:
            if self.main.ctx is None:
                if not self.main_q:
                    return
                f, a = self.main_q.pop(0)
                self.main.ctx = [x & M for x in a[:4]] + [0] * (13 - len(a[:4])) + [self.main.sp, STOP, f, 0x1F]
                if len(a) > 4:
                    self.main.ctx[13] = self.main.sp - 16
                    self.w(self.main.sp - 16, struct.pack("<4I", *[x & M for x in (list(a[4:]) + [0] * 4)[:4]]))
            if not self.ready(self.main) or not self.go(self.main):
                return

    def step(self, ms=2):
        self.ms += ms
        self.md.step(self, ms)
        self.dsp_step(ms)
        if int(self.ms) % 10 == 0 and self.r16(0x12EA9A8):
            raw = 474 if self.r16(0x12EA986) else 0
            self.irq(0x1E1C, -raw if self.prop.get(0x11) else raw)
        for n in (3, 2):
            t = self.tasks.get(n)
            if t and self.ready(t):
                self.go(t)
        if int(self.ms) % 10 == 0 and self.tasks:
            n = len(self.plog)
            self.call(0x906C44)
            self.pump_main()
            for _, i, v in self.plog[n:]:
                self.react(i, v)
        self.pump_main()

    def react(self, i, v):
        """what the main task does with the player's properties (009100e0), turntable mode"""
        if i == 0x400B:
            self.prop[1] = 1 if v else 0
            self.call(0x9069AC, v)
        elif i == 0x4004 and v == 1 and self.prop.get(1):
            self.ended = getattr(self, "ended", []) + [self.ms]

    def run(self, ms, until=None):
        end = self.ms + ms
        while self.ms < end:
            self.step()
            if until and until(self):
                return True
        return False

    def boot(self):
        self.call(0x907B40)
        self.call(0x9067FC, 0, 0)                          # auto cue off
        self.pump_main()

    def press_play(self, on=1):
        self.prop[0] = on
        self.call(0x906400, on)
        self.call(0x9065A8, 1, 0x800 if on else 0, 0x800 - 300 if on else 0, 0x800 + 300 if on else 0)
        self.pump_main()

    def info(self):
        n = ("disc_state card_state medium id type albums album tracks search_first search_last track total_tracks track_frames frame "
             "total_frames speed_min speed_max").split()
        return dict(zip(n, struct.unpack("<15I2i", self.r(0x1F0, 68))))

    def played(self):
        """run-length list of (album, track, first frame, last frame, all in order, audio matches tag)"""
        out = []
        for _, i, f, ok in self.heard:
            a, t = i >> 12 & 0xFFF, i & 0xFFF
            if out and out[-1][0] == (i & 0x1FFFFFF) and abs(f - out[-1][3]) == 1:
                out[-1][3] = f
                out[-1][4] &= ok
            else:
                out.append([i & 0x1FFFFFF, (a, t), f, f, ok])
        return out
