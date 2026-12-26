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

from scscreen import Screens
from test_card import IMAGE, expect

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
        self.stubs[self.at["tick_rotate_tasks"]] = lambda *r: 0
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
        self.uc.mem_write(self.at["cfg_block"] + 12, struct.pack("<I", 0xFFFFFFF7 if new else 0xFFFFFFFF))
        self.s, self.sound, self.base, self.since, self.count, self.fade, self.splices, self.own = 0, at, at, 0, 0, None, [], 0
        self.fast = self.slow = 0
        self.passes = []
        self.uc.hook_add(UC_HOOK_BLOCK, self.block)
        self.show()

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
    for what, action in (("switched off in the menu", lambda: d.uc.mem_write(d.at["cfg_block"] + 12, b"\xFF" * 4)), ("PITCH LOCK off", lambda: d.set(0x0C, 0)),
                         ("scratching", lambda: d.uc.mem_write(d.at["platter_lock_count"], bytes(4))), ("pause", lambda: d.put(0xB4, 0x400)), ("no audio: short loop", lambda: d.put(0x8B, 0x1260))):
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
    ok &= expect("tempo changed on the way: the sound stays with the platter, in ms, at most 35", most < 35 * 44.1, True)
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


# Two songs in which kicks are missed by the detector or too long to be avoided. There they land within up to 15 ms, see docs/pitch-lock.md
HARD = [("808", "4x4", 125, 6), ("hard", "break", 165, 6)]
PARTS = {f"songs{i}": lambda c=c: songs([c], 25, 16 if c in HARD else 8) for i, c in enumerate(CASES)}
PARTS.update({"dsp_faster": lambda: dsp(6), "dsp_slower": lambda: dsp(-6), "controls": controls, "memory": memory})

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
