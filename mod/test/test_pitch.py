"""The new pitch lock. SC's real code plans the jumps; the DSP is a model that moves on by a millisecond at a time and does what the real one does with the words that SC writes (in the
part "dsp", the program from the update file runs instead, for a second of sound). The songs, the measurements and the figures of the original are those of
../../analysis/pitchlock.

    python test_pitch.py [part ...]
"""
import os
import struct
import sys

import numpy as np
from unicorn import UC_HOOK_BLOCK

import clocks
from scscreen import Screens
from test_card import IMAGE, expect
from test_measure import symbols

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ("pitchlock", "emulators"):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis", folder))
import compare  # noqa: E402
from pitchlock import original, play  # noqa: E402

NEW = os.path.join(os.path.dirname(os.path.abspath(IMAGE)), "DZ12SC.DAT")
RING, LEAD = 882000, 132300                                    # samples in the ring; the songs begin after three seconds
POSITION, SPEED, LOCK, JUMP, READ, RING_START, COUNT, FADE_AT, BITS, SHORTEST, TABLE = 0xB5, 0xBF, 0xAC, 0xC4, 0x7042, 0x7044, 0x70B1, 0x70AD, 0x70B0, 0x70AC, 0x29A7


class Deck(Screens):
    def __init__(self, x, percent, new=True, at=0):
        super().__init__(NEW, lambda code, a: 0)
        self.stubs[self.at["tick_rotate_tasks"]] = self.rotate
        from unicorn import UC_HOOK_CODE
        self.uc.hook_add(UC_HOOK_CODE, self.replaced, begin=self.at["tick_rotate_tasks"], end=self.at["tick_rotate_tasks"])
        self.x, self.speed = x, round(2048 * (1 + percent / 100))
        ring = np.zeros((RING, 2), "<i2")
        ring[:len(x)] = x
        self.uc.mem_write(self.at["play_ring_audio"], ring.tobytes())
        self.call(self.word(0x941EE8, call=True), self.at["dsp_fx_sections"])
        self.timer, self.loop = self.word(0x943B90), self.word(0x23846C)
        self.start = self.at["play_ring_audio"] - 0x900000 >> 1
        self.pair(RING_START, self.start)
        for a, v in ((LOCK, 1), (SPEED, self.speed), (0x8B, 0x6220), (FADE_AT, 43076), (BITS, 10), (COUNT, 0), (JUMP, 0), (0xB4, 0)):
            self.put(a, v)
        for name, form, v in (("platter_follow", "<H", 1), ("platter_lock_count", "<i", 60), ("play_ahead", "<i", 650), ("dsp_program", "<B", 0)):
            self.uc.mem_write(self.at[name], struct.pack(form, v))
        self.set(0x0C, 1)
        self.uc.mem_write(self.at["cfg_block"] + 12, struct.pack("<I", 0xFFFFFFFF if new else 0xFFFFFFEF))
        self.s, self.sound, self.base, self.since, self.count, self.fade, self.splices, self.own = 0, at, at, 0, 0, None, [], 0
        self.fast = self.slow = 0
        self.passes, self.taken, self.loops = [], [], []
        self.late = symbols()["v"] + 4                         # number of late jumps, see pitch.c
        self.uc.hook_add(UC_HOOK_BLOCK, self.block)
        self.show()

    def rotate(self, *r):
        self.rotated = True

    def word(self, a, call=False):
        v, = struct.unpack("<I", self.uc.mem_read(a, 4))
        if call:
            d = v & 0xFFFFFF
            return a + 8 + 4 * (d - (d >> 23 << 24))
        return v

    def block(self, uc, a, n, _):
        if a < 0x8000:
            self.fast += n // 4
        else:
            self.slow += n // 4

    def set(self, p, v):
        self.call(self.at["prop_set"], 0x02000000 | p, v)
        self.run(20)

    def put(self, a, v): self.uc.mem_write(0x40000 + 2 * a, struct.pack("<H", v & 0xFFFF))
    def get(self, a): return struct.unpack("<H", self.uc.mem_read(0x40000 + 2 * a, 2))[0]
    def pair(self, a, v): self.uc.mem_write(0x40000 + 2 * a, struct.pack("<HH", v >> 16 & 0xFFFF, v & 0xFFFF))

    @property
    def platter(self): return self.base + ((self.s - self.since) * self.speed >> 11)

    def show(self):
        self.pair(POSITION, self.start + 2 * (self.platter % RING))
        self.pair(READ, self.start + 2 * (self.sound % RING))
        self.put(COUNT, self.count)

    def tempo(self, percent):
        self.base, self.since, self.speed = self.platter, self.s, round(2048 * (1 + percent / 100))
        self.put(SPEED, self.speed)

    def advance(self, n):
        """n samples of sound"""
        while n:
            k = n
            if self.fade:
                k = min(k, self.fade[0] - self.s)
            self.s, self.sound, self.count, n = self.s + k, self.sound + k, self.count + k, n - k
            if self.fade and self.s == self.fade[0]:           # the new piece alone goes on
                self.sound, self.fade, self.count = self.fade[1], None, 0
        if not self.fade and self.count >= self.get(TABLE + min(abs(self.speed - 2048) >> 6, 16)):
            self.jump(self.platter, 1024)                      # by itself; the real one waits for a crossing of the waves
            self.own += 1

    def jump(self, to, f):
        self.splices.append((self.s, self.sound, to, f))
        self.fade = self.s + f, to + f

    def millisecond(self):
        self.advance(44 + (self.s // 44 % 10 == 0))
        self.show()
        self.call(self.timer, 0)
        count, start = self.get(COUNT), self.get(FADE_AT)
        if count != self.count & 0xFFFF:
            self.count = count
            if count == start and not self.fade:
                j = self.get(JUMP)
                self.jump(self.sound + (j - (j >> 15 << 16)) // 2 if j else self.platter, 1 << self.get(BITS))
                self.put(JUMP, 0)
                self.own += not j

    def play(self, seconds, every=2):
        for i in range(int(seconds * 1000)):
            self.millisecond()
            if i % every == 0:
                self.t += 1
                a = self.fast, self.slow
                self.call(self.loop, 0x3011, 0)
                self.passes.append((self.fast - a[0], self.slow - a[1]))
        return self


class Clock(Deck):
    """The same with real time: every instruction and every access to memory takes the clocks that the unit needs for it, and the timer interrupts the main loop wherever it is. The
    Deck above gives SC as much time as it wants, and so did not show that version 1.1.005 is too slow (B6).
"""
    CLOCKS = 54000

    def __init__(self, x, percent, slower=1, **options):
        self.WAITS = {k: slower * v for k, v in clocks.WAITS.items()}
        self.clocks, self.costs, self.stopped, self.in_timer, self.counting = 0, {}, False, False, False
        super().__init__(x, percent, **options)
        from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
        for (a, b), wait in self.WAITS.items():
            self.uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.access, wait, begin=a, end=b)

    def access(self, uc, kind, address, size, value, wait):
        self.clocks += wait

    def block(self, uc, a, n, _):
        super().block(uc, a, n, _)
        cost = self.costs.get((a, n))
        if cost is None:
            cost = clocks.of_block(uc, a, n, self.WAITS)
            self.costs[a, n] = cost
        self.clocks += cost
        if self.counting and not self.in_timer and self.clocks >= self.due:
            self.stopped = True
            uc.emu_stop()

    def pause(self):
        """a millisecond is over: the sound goes on, then the interrupt; after it, others have their turns of 1 ms, unless the main loop keeps its own"""
        self.due += self.CLOCKS
        self.in_timer, self.rotated = True, False
        self.millisecond()
        self.in_timer = False
        self.turn += self.others * self.rotated
        while self.turn >= 1:
            self.turn -= 1
            self.clocks = max(self.clocks, self.due)
            self.due += self.CLOCKS
            self.in_timer = True
            self.millisecond()
            self.in_timer = False

    def busy(self, clocks):
        """the original's own work"""
        end = self.clocks + clocks
        while end >= self.due:
            left = end - self.due
            self.clocks = self.due
            self.pause()
            end = self.clocks + left
        self.clocks = end

    def pass_(self):
        """the listener of the main loop, with interruptions"""
        from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP
        from scscreen import STACK, STOP
        uc = self.uc
        for r, v in ((UC_ARM_REG_R0, 0x3011), (UC_ARM_REG_R1, 0), (UC_ARM_REG_R2, 0), (UC_ARM_REG_CPSR, 0x1F), (UC_ARM_REG_SP, STACK - 0x400), (UC_ARM_REG_LR, STOP)):
            uc.reg_write(r, v)
        pc, self.counting = self.loop, True
        while True:
            self.stopped = False
            uc.emu_start(pc, STOP)
            pc = uc.reg_read(UC_ARM_REG_PC)
            if pc == STOP:
                break
            assert self.stopped, f"stopped at {pc:08x}"
            state = uc.context_save()
            self.pause()
            uc.context_restore(state)
        self.counting = False

    def play(self, seconds, original=1., others=0.):
        """original = ms that the original program needs for one pass of its main loop; others = turns of the other tasks for every turn of the main loop"""
        self.others, self.turn, end = others, 0., self.s + seconds * 44100
        self.due = self.clocks + self.CLOCKS
        while self.s < end:
            before, own = self.s, self.clocks
            a = self.fast, self.slow
            self.pass_()
            self.taken.append((self.clocks - own) / self.CLOCKS)
            self.passes.append((self.fast - a[0], self.slow - a[1]))
            self.busy(original * self.CLOCKS)
            self.loops.append((self.s - before) / 44.1)
            self.t = int(self.s / 88.2)
        return self


def pieces(splices, n):
    """in the form that play() wants: without the last one if it is not complete"""
    return [v for v in splices if v[0] + v[3] < n]


def measure(case):
    kind, pattern, bpm, percent = case
    ratio, out = round(2048 * (1 + percent / 100)) / 2048, {}
    x, drum, on, other = compare.song(kind, pattern, bpm, LEAD)
    n = int(len(x) / ratio) - 12000
    d = Deck(x, percent).play(n / 44100)
    for name, splices in (("original", original(x, d.speed, n)), ("new", pieces(d.splices, n))):
        out[name] = [(compare.judge(drum, on, play(drum, splices, n), ratio, compare.kick(kind)[1]), compare.places(splices, other, ratio, n), len(splices) * 44100 / n)]
    return case, out, 1.0, d


def songs(cases, damaged, spread):
    results = [measure(c) for c in cases]
    compare.table([(c, {k: v for k, v in o.items()}, f) for c, o, f, _ in results])
    kicks = np.array([k for _, o, *_ in results for k in o["new"][0][0]], float)
    times = [np.ptp([k[0] for k in o["new"][0][0]]) for _, o, *_ in results]
    ok = True
    for (c, o, _, d), t in zip(results, times):
        k = np.array(o["new"][0][0], float)
        fast, slow = np.array(d.passes).T
        print(f"         {' '.join(map(str, c))} %: kicks damaged {np.sum(k[:, 1] > -10)} of {len(k)}, land within {t:.1f} ms, jumps of the DSP itself {d.own}, "
              f"instructions per second {fast.sum() / d.s * .0441:.1f} million in internal RAM, {slow.sum() / d.s * .0441:.2f} in flash, longest pass {fast.max()} + {slow.max()}")
    ok &= expect("kicks damaged, in %, at most", round(100 * np.mean(kicks[:, 1] > -10), 1) <= damaged, True)
    return ok & expect("kicks land within, on average, in ms, at most", (round(float(np.mean(times)), 1), np.mean(times) <= spread), (round(float(np.mean(times)), 1), True))


def clock(case, original_ms, others=3, slower=1):
    """SC has only the time that it really has. On the main screen, one pass of its main loop takes 16 to 26 ms, and there the three other tasks take most of the turns: seen with the
    complete program of 1.1.005 (sc_unit.py) and the same clocks"""
    kind, pattern, bpm, percent = case
    ratio = round(2048 * (1 + percent / 100)) / 2048
    x, drum, on, _ = compare.song(kind, pattern, bpm, LEAD)
    n = int(len(x) / ratio) - 12000
    d = Clock(x, percent, slower=slower).play(n / 44100, original_ms, others)
    k = np.array(compare.judge(drum, on, play(drum, pieces(d.splices, n), n), ratio, compare.kick(kind)[1]), float)
    late, = struct.unpack("<H", d.uc.mem_read(d.late, 2))
    print(f"         {' '.join(map(str, case))} %, {np.mean(d.loops):.0f} ms for a pass, {max(d.loops):.0f} at most: jumps {len(d.splices)}, of the DSP itself {d.own}, late {late}, "
          f"kicks damaged {np.sum(k[:, 1] > -10)} of {len(k)}, land within {np.ptp(k[:, 0]):.1f} ms, new code {100 * sum(d.taken) / sum(d.loops):.0f} % of the time, longest {max(d.taken):.0f} ms")
    return d, k, late, drum, on, n, ratio


def real(case, original_ms, others=3, slower=1):
    d, k, late, *_ = clock(case, original_ms, others, slower)
    most = 2 if case[1] == "break" else 1                                 # as many as without a limit of time, see the parts "songs"
    # 6 ms: with the memory 1 to 4 % faster or slower, the same case gives 2.8 to 5.6 ms with 1.1.010 and 3.7 to 5.6 with 1.1.011. A limit of 5 was a matter of luck
    return expect(f"  no jump too late, at most {most} of the kicks damaged, all within 6 ms", (late, bool(np.sum(k[:, 1] > -10) <= most), bool(np.ptp(k[:, 0]) < 6)), (0, True, True))


def edge():
    """memory twice as slow as assumed: just too slow. Then the original's jumps and the new ones take turns, but none comes too late"""
    d, k, late, drum, on, n, ratio = clock(CASES[0], 12, slower=2.5)
    o = np.array(compare.judge(drum, on, play(drum, original(d.x, round(2048 * ratio), n), n), ratio, compare.kick("909")[1]), float)
    return expect("  no jump too late, and fewer kicks damaged than with the original", (late, bool(np.sum(k[:, 1] > -10) < np.sum(o[:, 1] > -10))), (0, True))


def hopeless():
    """far too slow: then it has to stay with the original's own jumps"""
    ok = True
    for case, ms in ((("909", "4x4", 125, 6), 80), (("909", "4x4", 125, 16), 150)):
        d, k, late, drum, on, n, ratio = clock(case, ms)
        speed = round(2048 * ratio)
        o = np.array(compare.judge(drum, on, play(drum, original(d.x, speed, n), n), ratio, compare.kick(case[0])[1]), float)
        ok &= expect("  not one jump too late, and the DSP makes them all", (late, d.own == len(d.splices)), (0, True))
        ok &= expect("  as many jumps as with the original, +-20 %", abs(len(d.splices) / len(original(d.x, speed, n)) - 1) < .2, True)
    return ok


def dsp(percent):
    """SC's code together with the real program of the DSP, as SC loads and changes it"""
    from dsp_fx import Player
    x, at, n = compare.song("909", "4x4", 125, 0, bars=2)[0], 4000, 44100 * 3
    d = Deck(x, percent, at=at)
    ring = np.zeros((RING, 2), "<i2")
    ring[:len(x)] = x
    p = Player(ring)
    D = p.c.D
    for a in list(range(0x626A, 0x626C)) + list(range(0x6BC0, 0x6BE0)):
        D[a] = d.get(a)
    ok = expect("the DSP has the changed program", (D[0x626A], D[0x626B], D[0x6BC0]), (0xF074, 0x6BC0, 0xF7B8))
    D[LOCK], D[SPEED - 0x12] = 1, d.speed
    p.seek(at)
    p.run(6000)                                                # until the volume is up. Then back to the beginning, with a new piece
    p.long(0x7046, 2 * at)
    p.long(READ, 2 * at - 2)
    D[0x7039] = D[COUNT] = D[0x70B2] = 0
    words = [JUMP, COUNT, FADE_AT, BITS] + list(range(TABLE, TABLE + 17))
    d.start = 0
    d.pair(RING_START, 0)
    y, splices, s = [], [], 0
    for i in range(int(n / 44.1)):
        k = 44 + (i % 10 == 0)
        y += p.run(k)
        s += k
        for a in words + [POSITION, POSITION + 1, READ, READ + 1, SHORTEST, SPEED]:
            d.put(a, D[a])
        r = (D[READ] << 16 | D[READ + 1]) // 2 + 1             # the next sample
        d.call(d.timer, 0)
        for a in words:
            D[a] = d.get(a)
        if D[JUMP] and D[COUNT] == D[FADE_AT]:
            j = D[JUMP]
            splices.append((s, r, r + (j - (j >> 15 << 16)) // 2, 1 << D[BITS]))
        if i % 2 == 0:
            d.t += 1
            d.call(d.loop, 0x3011, 0)
    want = play(np.concatenate([x[at:], np.zeros((44100, 2), x.dtype)]), [(s, r - at, q - at, f) for s, r, q, f in splices if s + f < len(y)], len(y))[:, 0]
    error = np.abs(np.array(y) - want)[:len(y) - 1200]
    for s, r, q, f in splices:                                 # the DSP's own way to begin a fade: in its second sample, both sounds are up to two and a half steps of the fade off
        if s < len(error):
            error[s] -= min(error[s], 2.5 * (abs(int(x[r + 1, 0])) + abs(int(x[q + 1, 0]))) / f)
    print(f"         {len(splices)} jumps in {len(y) / 44100:.1f} s, at {[round(v[0] / 44100, 2) for v in splices]}")
    return ok & expect("sound: difference from the calculated one, of 32768, at most 16", int(error.max()) <= 16, True) & expect("jumps", len(splices) > 4, True)


def controls():
    """switched off, other speeds, cue points, scratching: the original goes on, and nothing is left behind"""
    x = compare.song("909", "4x4", 125, 0)[0]
    d = Deck(x, 6, new=False).play(1.5)
    table = [d.get(TABLE + i) for i in range(17)]
    ok = expect("ORIGINAL in the menu: nothing is changed in the DSP's variables, its own jumps", (table[:6], d.own > 3, d.own == len(d.splices)), ([8820] * 5 + [7056], True, True))
    d = Deck(x, 6).play(4)
    ok &= expect("NEW: the DSP does not jump by itself", (d.own <= 1, len(d.splices) > 5), (True, True))
    for what, action in (("switched off in the menu", lambda: d.uc.mem_write(d.at["cfg_block"] + 12, b"\xEF\xFF\xFF\xFF")), ("PITCH LOCK off", lambda: d.set(0x0C, 0)),
                         ("scratching: platter.c switches it off", lambda: d.put(LOCK, 0)), ("pause", lambda: d.put(0xB4, 0x400)), ("no audio: short loop", lambda: d.put(0x8B, 0x1260))):
        d = Deck(x, 6).play(2)
        action()
        d.play(.1)
        ok &= expect(f"{what}: the DSP has its own values again", ([d.get(TABLE + i) for i in range(17)] == table, d.get(JUMP), d.get(BITS), d.get(FADE_AT)), (True, 0, 10, 43076))
    d = Deck(x, 6).play(3)
    d.base, d.since = d.platter + 100000, d.s                  # cue point: platter and sound are somewhere else
    d.sound, d.count, d.fade = d.platter, 0, None
    n, own = len(d.splices), d.own
    d.play(3)
    ok &= expect("cue point: goes on there after a moment", (len(d.splices) - n > 4, d.own - own <= 2, abs(d.sound - d.platter) < 1500), (True, True, True))
    d = Deck(x, 3).play(2)
    most = 0
    for percent in (3.5, 5, 8, 2, -1, -6, 0, 1, 6):            # the tempo slider
        d.tempo(percent)
        d.play(.7)
        most = max(most, abs(d.sound - d.platter))
    ok &= expect("tempo changed on the way: the sound stays with the platter, in ms, at most 25", most < 25 * 44.1, True)
    d = Deck(x, 6)
    d.play(2, every=2)
    before = d.own
    d.play(3, every=60)                                        # the main loop hardly gets any time
    print(f"         one pass in 60 ms: {d.own - before} jumps of the DSP itself in 3 s")
    ok &= expect("  the sound stays with the platter all the same", abs(d.sound - d.platter) < 60 * 44.1, True)
    foreign = set()

    def written(uc, access, address, size, value, _):
        from unicorn.arm_const import UC_ARM_REG_PC
        pc = uc.reg_read(UC_ARM_REG_PC)
        if 0x4000 <= pc < 0x8000 and (address % size or not (0x4000 <= address < 0x7C00 or 0x18D4B40 <= address < 0x18FCB40 or 0x40000 <= address < 0x50000 or 0x17BE000 <= address < 0x17C0000)):
            foreign.add((hex(pc), hex(address)))
    from unicorn import UC_HOOK_MEM_WRITE
    d.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    d.play(2)
    return ok & expect("writes outside its own memory", foreign, set())


def middle():
    """begins in the middle of the music, as at a cue point. In 1.1.006 and 1.1.007 bass notes then counted as kicks until the next start (B7). All other songs here begin with silence"""
    ok = True
    for kind, pattern, bpm, percent, at in (("909", "4x4", 125, 6, .55), ("909", "4x4", 125, -6, 1.1), ("hard", "4x4", 138, 6, .1), ("808", "4x4", 118, -3, .8)):
        x, drum, on, _ = compare.song(kind, pattern, bpm, 0, bars=6)
        ratio, at = round(2048 * (1 + percent / 100)) / 2048, int(at * 44100)
        n = int((len(x) - at) / ratio) - 40000
        d, found, place = Deck(x, percent, at=at), set(), symbols()["kick"]
        for i in range(int(n / 4410)):
            d.play(.1)
            kicks = np.frombuffer(bytes(d.uc.mem_read(place, 256)), "<i4") - RING                    # places of the kicks, see pitch.c
            found |= {int(p) for p in kicks if d.platter < p < d.platter + 13230 and i > 15}         # what the plans need, after a second and a half
        wrong = [p for p in found if min(abs(p + 100 - k) for k in on) > 600]
        first, last = min(found, default=0), max(found, default=0)
        missing = [k for k in on if first + 1000 < k < last - 1000 and min(abs(p + 100 - k) for p in found) > 600]
        k = np.array(compare.judge(drum[at:], [p - at for p in on if p >= at], play(drum[at:], [(s, r - at, q - at, f) for s, r, q, f in pieces(d.splices, n)], n), ratio, compare.kick(kind)[1]), float)[3:]
        print(f"         {kind} {bpm} {percent:+} %, from {at / 44100:.2f} s: {len(found)} kicks, {len(wrong)} of them wrong, {len(missing)} missing; damaged {np.sum(k[:, 1] > -10)} of {len(k)}")
        # an 808 kick lasts 600 ms. That is longer than the time between two jumps, so some of its end is always touched
        ok &= expect("  every kick, nothing else, none damaged (808: a quarter at most)", (len(wrong), len(missing), bool(np.mean(k[:, 1] > -10) <= (.25 if kind == "808" else 0))), (0, 0, True))
    return ok


def loops():
    """a loop: at its end the DSP puts platter and sound at its beginning (seen in its program, in the emulator). What is known about the music stays, so the new pitch lock goes on (F39).
    1.1.008 began from nothing at every pass, and never took over in a loop of one beat"""
    ok = True
    x, drum, on, _ = compare.song("909", "4x4", 125, 0, bars=10)
    for beats, percent in ((1, 6), (4, 6), (.5, 8), (2, -8)):
        d, begin, length = Deck(x, percent), 4 * 21168 - 200, int(beats * 21168)
        d.play((begin + length) / 44100 / (d.speed / 2048) - .002)
        s0, own, passes = d.s, d.own, 0
        for i in range(8000):
            if d.platter >= begin + length:
                if d.fade:                                     # in the middle of a jump: this ends it
                    s, r, q, f = d.splices.pop()
                    if d.s > s:
                        d.splices.append((s, r, q, d.s - s))
                        d.sound = q + d.s - s
                d.splices.append((d.s, d.sound, begin, 1))
                d.base, d.since, d.sound, d.count, d.fade, passes = begin, d.s, begin, 0, None, passes + 1
                d.show()
            d.play(.001, every=1 if i % 20 == 0 else 2)
        y, lag, t, bad, n = play(drum, [v for v in d.splices if v[0] + v[3] < d.s], d.s), 0, 0, 0, 0
        for s, r, q, f in d.splices + [(d.s, 0, 0, 1)]:        # each kick of each pass that is not cut off by the end of the loop
            for p in on:
                i = p - lag
                if max(t, s0 + 44100) <= i < s - 6700 and p + 6700 < begin + length:
                    a, b = drum[p:p + 6615].sum(1).astype(float), y[i:i + 6615].sum(1)
                    n, bad = n + 1, bad + (np.sum((a - b) ** 2) > .1 * np.sum(a ** 2))
            t, lag = s + f, q - s
        print(f"         {beats} beats at {percent:+} %: {passes} passes, {d.own - own} jumps of the DSP itself, {len(d.splices)} in all, kicks damaged {bad} of {n}")
        ok &= expect("  the DSP makes at most 2 of them, no kick damaged", (d.own - own <= 2, bad), (True, 0))
    return ok


def arrives_slowly():
    """after a jump to a new place, a song of 320 kbps arrives at only 1.35 times normal speed. The new pitch lock has to begin with little music in advance (B8): 1.1.008 waited for 1.5 s of
    it, for 4.3 s at +6 % and 5.4 at +12 %"""
    ok = True
    x = compare.song("909", "4x4", 125, 0, bars=6)[0]
    for percent in (6, 12, -8):
        d, first = Clock(x, percent), None
        for i in range(200):
            d.uc.mem_write(d.at["play_ahead"], struct.pack("<i", int(min(650, 25 + (1.35 - d.speed / 2048) * 75 * i / 40))))
            d.play(.025, 6, 3)
            if first is None and d.uc.mem_read(d.late + 7, 1)[0]:
                first = i / 40
        late, = struct.unpack("<H", d.uc.mem_read(d.late, 2))
        print(f"         {percent:+} %: takes over after {first} s, {late} jumps too late, {d.own} of the DSP itself")
        ok &= expect("  after 1.2 s at the latest, and no jump too late", (first is not None and first <= 1.2, late), (True, 0))
    return ok


def between_kicks():
    """voices, synths and hats (F42): the jumps have to be where they are heard least. Flaws a second above -10 dB, in bass, middle and treble, see analysis/pitchlock/between.py"""
    from between import flaws
    found, seconds, away = {"original": [], "new": []}, 0, []

    def distance(places, splices):
        """how far from the platter each of these places of the song is heard, in ms"""
        out, t, lag = [], 0, 0
        for s, r, q, f in splices + [(n, 0, 0, 0)]:
            out += [abs(p - lag - p / ratio) / 44.1 for p in places if t <= p - lag < s + f // 2]
            t, lag = s + f // 2, q - s
        return out
    for kind, pattern, bpm, percent in (("909", "4x4", 125, 6), ("909", "4x4", 121, -6), ("hard", "4x4", 138, 12), ("808", "4x4", 118, -3)):
        x, _, on, other = compare.song(kind, pattern, bpm, LEAD)
        ratio = round(2048 * (1 + percent / 100)) / 2048
        n = int(len(x) / ratio) - 12000
        d = Deck(x, percent).play(n / 44100)
        away += distance([p for p in other if LEAD + 88200 < p and min(abs(p - k) for k in on) > 1500], pieces(d.splices, n))
        found["original"] += flaws(x, original(x, d.speed, n))
        found["new"] += flaws(x, pieces(d.splices, n))
        seconds += n / 44100
    a, b = (np.sum(np.array(v) > -10, 0) / seconds for v in found.values())
    print(f"         flaws a second in bass / middle / treble: original {a.round(2)}, new {b.round(2)}")
    print(f"         claps and hats: {np.mean(away):.1f} ms from the platter on average, 90 % within {np.quantile(away, .9):.1f}")
    return expect("  flaws: at most a third of the original's, all together. Claps and hats: 6 ms on average, at most", (bool(b.sum() < a.sum() / 3), bool(np.mean(away) < 6)), (True, True))


def missing():
    """a kick that cannot be heard, here because it has been cut out: the kicks before and after it come at regular intervals, so its place is known (since 1.1.010)"""
    x, _, on, _ = compare.song("909", "4x4", 125, 0, bars=6)
    x, gone, place = x.copy(), on[12], symbols()["kick"]
    x[gone - 200:gone + 9000] = 0
    d, found = Deck(x, 6), set()
    while d.platter < gone + 20000:
        d.play(.05)
        found |= {int(p) - RING for p in np.frombuffer(bytes(d.uc.mem_read(place, 256)), "<i4")}
    near = min(abs(p + 100 - gone) for p in found) / 44.1
    print(f"         nearest place in the list: {near:.1f} ms from the missing kick")
    return expect("  at most 3 ms", bool(near <= 3), True)


CASES = compare.CASES["chosen with these"] + compare.CASES["not used before"] + compare.CASES["+16 and -16 %"]
def memory():
    """the internal RAM and the end of the heap that the new code uses belong to nobody else: SC's original and new code play a card, with cue points and jumps"""
    from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_PC
    import sc_sim
    others = set()
    for medium in (1, 0):
        m = sc_sim.Medium("sd" if medium else "cd", [[(1200, "A"), (900, "B"), (1500, "C")]])
        s = sc_sim.Sim(sc_sim.MD(card=m) if medium else sc_sim.MD(disc=m), card_selected=medium)
        with open(NEW, "rb") as f:
            s.w(0x100000, f.read())

        def look(uc, access, address, size, value, _):
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not (0x4000 <= pc < 0x7C00 or 0x2811E0 <= pc < 0x290000):
                others.add((hex(pc), hex(address)))
        for a, b in ((0x4000, 0x7BFF), (0x18D4B40, 0x18FCB3F)):
            s.uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, look, begin=a, end=b)
        s.boot()
        s.run(3000)
        s.press_play()
        s.run(4000)
        s.call(0x9064CC, 0, 2)
        s.run(3000)
        print(f"         {'card' if medium else 'disc'}: played {[(at, b - a) for _, at, a, b, _ in s.played() if b > a]}")
    return expect("used by the original", others, set())


# Kicks that are too long to be avoided, are missed by the detector, or follow each other after 160 ms: then there is no place for a jump between them, and at -5 % they are 8 ms apart
HARD = [("808", "4x4", 125, 6), ("hard", "break", 165, 6), ("909", "break", 100, -5)]
PARTS = {f"songs{i}": lambda c=c: songs([c], 25, 16 if c in HARD else 8) for i, c in enumerate(CASES)}
# with real time. Main screen as it is, twice as slow, and with memory that is twice as slow as assumed
PARTS.update({"clock_main": lambda: real(CASES[0], 6), "clock_main_fast": lambda: real(("909", "4x4", 125, 16), 6), "clock_main_back": lambda: real(("909", "4x4", 125, -16), 6),
              "clock_hard": lambda: real(("hard", "4x4", 140, -6), 6), "clock_break": lambda: real(("909", "break", 174, 4), 6), "clock_page": lambda: real(CASES[0], 1),
              "clock_slow": lambda: real(CASES[0], 12), "clock_memory": lambda: real(CASES[0], 8, slower=1.5), "clock_edge": edge, "clock_hopeless": hopeless})
PARTS.update({"dsp_faster": lambda: dsp(6), "dsp_slower": lambda: dsp(-6), "controls": controls, "memory": memory, "middle": middle, "loops": loops, "arrives_slowly": arrives_slowly, "between_kicks": between_kicks, "missing": missing})

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
