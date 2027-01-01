"""The complete new SC program (../../analysis/emulators/sc_unit.py: kernel, all tasks, interrupts, display) in real time: every instruction takes the clocks that it needs, see
clocks.py. Version 1.1.005 passed all other tests, but on the turntable its new pitch lock came too late: only here it shows why.

    python test_whole.py [part ...]
"""
import os
import struct
import sys

import numpy as np

import clocks
from test_card import IMAGE, expect

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ("pitchlock", "emulators"):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis", folder))
import compare  # noqa: E402
from pitchlock import play  # noqa: E402
from sc_unit import MD, Medium, Unit  # noqa: E402
from test_measure import symbols  # noqa: E402
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE  # noqa: E402

NEW = os.path.join(os.path.dirname(os.path.abspath(IMAGE)), "DZ12SC.DAT")
RING, AUDIO, CONFIG, MAIN_LOOP = 882000, 0xF8A89C, 0x18C4ED4, 0x942A6C
BASE, BUFFERS, MOVE_TO, POSITION, SPEED, STOP, COMMAND, LOOP = 0x40100, 0x4020C, 0x40154, 0x4016A, 0x4015A, 0x40180, 0x40168, 0x401AA
LOCK, SPEED_NOW, JUMP, READ, RING_START, FADE_AT, BITS, COUNT, TABLE = (0x40000 + 2 * a for a in (0xAC, 0xBF, 0xC4, 0x7042, 0x7044, 0x70AD, 0x70B0, 0x70B1, 0x29A7))


class Whole(Unit):
    """plays a song, and does what the DSP does with pitch lock: the sound goes on at normal speed and jumps to the platter by itself or as ordered"""

    def __init__(self, path, song, new, sdram=None, face=0):
        """face: main screen, 1 to 4 = LABEL, STICKER, LOW HORIZON, SKYLINE, with names that are too long for it, so that both of them run all the time"""
        self.names = (b"Dana Marsh & The Night Bus, Ivo", b"Warehouse Letter (Extended Mix)") if face else None
        self.waits = {**clocks.WAITS, clocks.SDRAM: sdram or clocks.WAITS[clocks.SDRAM]}
        self.spent, self.costs, self.song, self.passes, self.orders, self.moved_to, self.passes_of_loop = 0, {}, song, [], [], 0, 0
        self.sound, self.fade, self.count, self.splices, self.own, self.s = None, None, 0, [], 0, 0
        super().__init__(path, MD(card=Medium("sd", [[(len(song) // 588, "ARTIST - A LONG TITLE THAT HAS TO RUN")]])), switches={"SELECT": 0})
        self.uc.hook_add(UC_HOOK_CODE, lambda *a: self.passes.append(self.ms), None, MAIN_LOOP, MAIN_LOOP)
        self.uc.hook_add(UC_HOOK_BLOCK, self.block_of_code)
        for (a, b), wait in self.waits.items():
            self.uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.access, wait, a, b)
        self.slice = 200                                       # instructions between two looks at the clock
        self.run(4000)                                         # start-up screen: the settings have been read, and the main screen is not open yet
        self.w32(CONFIG, self.r32(CONFIG) - (face << 9))
        self.run(12000)                                        # card
        self.w32(CONFIG, self.r32(CONFIG) | 16 if new else self.r32(CONFIG) & ~16)
        self.press("PLAY")
        self.run(500)

    def request(self, p):
        code, a, _, part = struct.unpack("<B3I", p[:13]) if len(p) >= 13 else (0, 0, 0, 0)
        if self.names and code == 0x0A and part in (1, 3, 5):
            self.mdlog.append((self.ms, code, a, 0, part))
            self.reply(struct.pack("<BI", code, a) + {1: self.names[0], 3: self.names[1], 5: b"BPM:125 KEY:16"}[part].ljust(34, b"\0"))
        else:
            super().request(p)

    @property
    def cpi(self):
        spent, self.spent = self.spent, 0
        return spent / self.slice

    def access(self, uc, kind, a, size, value, wait): self.spent += wait

    def block_of_code(self, uc, a, n, _):
        cost = self.costs.get((a, n))
        if cost is None:
            cost = self.costs[a, n] = clocks.of_block(uc, a, n, self.waits)
        self.spent += cost

    def fifo_push(self, i, f):
        return self.block(i, f, self.song[588 * f:588 * f + 588].tobytes().ljust(2352, b"\0"))

    def start_dsp(self):
        super().start_dsp()
        self.w16(BUFFERS, 0x8000)                              # not on top of the variables that are used here
        self.w16(BITS, 10)
        self.w16(FADE_AT, 43076)
        self.sound = None

    def jump(self, distance):
        f = 1 << self.r16(BITS)
        to = self.sound + distance
        self.splices.append((self.s, self.sound, to, f))
        self.fade = self.s + f, to + f

    def dsp(self, ms):
        on = self.running and self.program == "fx" and self.r16(LOCK)
        away = lambda: (self.platter - self.sound + RING // 2) % RING - RING // 2
        if on and self.sound is not None and self.r16(COUNT) != self.count & 0xFFFF:                 # the ARM has written since the last ms
            self.count = self.r16(COUNT)
            if self.count == self.r16(FADE_AT) and not self.fade:
                j = self.r16(JUMP)
                self.jump((j - (j >> 15 << 16)) // 2 if j else away())
                self.own += not j
                self.w16(JUMP, 0)
        super().dsp(ms)
        c, at = self.r16(COMMAND), self.r32hl(POSITION)
        if self.program == "fx" and c & 0x400 and self.r16(LOOP) & 1 and at == self.r32hl(STOP):          # the end of a loop: platter and sound go to its beginning
            self.w32hl(POSITION, self.r32hl(MOVE_TO))
            self.w32hl(READ, self.r32hl(MOVE_TO))
            self.w16(COMMAND, c & ~0x400)
            self.w16(COUNT, 0)
            self.passes_of_loop += 1
            if self.sound is not None:
                self.sound = self.platter = (self.r32hl(MOVE_TO) - self.r32hl(BASE)) // 2
                self.count, self.fade = 0, None
        if self.r32hl(MOVE_TO) != self.moved_to:               # the player wants to go to another place
            self.moved_to = self.r32hl(MOVE_TO)
            self.orders.append(self.ms)
        base = self.r32hl(BASE)
        if self.program != "fx" or not base:
            return
        self.w32hl(RING_START, base)
        speed = self.r16(SPEED)
        self.w16(SPEED_NOW, speed)
        if not on:
            self.sound = None
            return
        platter = (self.r32hl(POSITION) - base) // 2
        if self.sound is None:
            self.begun, self.path, self.sound, self.count, self.fade, self.splices, self.own, self.s = platter, 0, platter, 0, None, [], 0, 0
        else:
            self.path += (platter - self.platter + RING // 2) % RING - RING // 2
        self.platter, n = platter, 44 + (int(self.ms) % 10 == 0)
        while n:
            k = min(n, self.fade[0] - self.s) if self.fade else n
            self.s, self.sound, self.count, n = self.s + k, self.sound + k, self.count + k, n - k
            if self.fade and self.s == self.fade[0]:
                self.sound, self.fade, self.count = self.fade[1], None, 0
        if not self.fade and self.count >= self.r16(TABLE + 2 * min(abs(speed - (speed >> 15 << 16) - 2048) >> 6, 16)):
            self.jump(away())
            self.own += 1
        self.w32hl(READ, base + 2 * (self.sound % RING))
        self.w16(COUNT, self.count)

    def kicks(self, drum, on, kind):
        """what has become of them since pitch lock was switched on: see compare.judge()"""
        ring = np.frombuffer(self.r(AUDIO, 4 * RING), "<i2").reshape(-1, 2)
        i = (self.begun + 420000) % RING                       # which place of the song is this? It is long enough ago to be there, and not so long that it has been replaced
        want = ring[i:i + 400]
        start = next(p for p in np.nonzero(self.song[:-400, 0] == want[0, 0])[0] if p >= 420000 and np.array_equal(self.song[p:p + 400], want)) - 420000
        drum = np.concatenate([drum[start:], np.zeros((44100, 2), drum.dtype)])
        y = play(drum, [(s, r - self.begun, q - self.begun, f) for s, r, q, f in self.splices if s + f < self.s], self.s)
        return np.array(compare.judge(drum, [p - start for p in on if p >= start], y, self.path / (self.s - 44), compare.kick(kind)[1]), float)


def song(kind): return compare.song(kind, "4x4", 125, 0, bars=22)


def listen(kind, percent, new, page=False, sdram=None, face=0):
    x, drum, on, _ = song(kind)
    u = Whole(NEW, x, new, sdram, face)
    if page:
        u.key("EXECUTE")
        u.run(3000)
        u.key("EXECUTE", 0)
        u.run(300)
    u.tempo(int(100 * percent))
    u.run(700)
    u.switch("LOCK", 1)
    u.passes.clear()
    u.run(14000)
    k, d = u.kicks(drum, on, kind)[5:], np.diff(u.passes)      # in the first two seconds, the DSP makes the jumps as in the original
    print(f"         {kind}, +{percent} %, {'NEW' if new else 'ORIGINAL'}, {'measurement page' if page else 'main screen' if not face else ('LABEL', 'STICKER', 'LOW HORIZON', 'SKYLINE')[face - 1]}, SDRAM {u.waits[clocks.SDRAM]}: {d.mean():.1f} ms for a pass, {d.max():.0f} at most; "
          f"jumps {len(u.splices)}, of the DSP itself {u.own}; kicks damaged {np.sum(k[:, 1] > -10)} of {len(k)}, land within {np.ptp(k[:, 0]):.1f} ms")
    return u, k


def lock(kind, percent, damaged=1, within=6, **options):
    u, k = listen(kind, percent, True, **options)
    return expect("  the new pitch lock is in charge after two seconds; kicks damaged and moved, at most", (u.own <= 6, bool(np.sum(k[:, 1] > -10) <= damaged), bool(np.ptp(k[:, 0]) <= within)), (True,) * 3)


def compared():
    """the model of the DSP is right: the original's pitch lock damages the kicks as in the table of docs/pitch-lock.md"""
    u, k = listen("909", 7, False)
    return expect("  all jumps of the DSP itself, most kicks damaged, but in their place", (u.own == len(u.splices), bool(np.mean(k[:, 1] > -10) > .8), bool(np.ptp(k[:, 0]) < 10)), (True,) * 3)


def keys():
    """how long after the key does the DSP get the order to jump to a cue point? With the new pitch lock not noticeably later"""
    u, means = Whole(NEW, song("909")[0], False), {}
    u.tempo(700)
    u.switch("LOCK", 1)
    for pad in "C1", "C2":                                     # store two points
        u.press("REC")
        u.press(pad, after=1500)
    for new in (False, True):
        u.w32(CONFIG, u.r32(CONFIG) | 16 if new else u.r32(CONFIG) & ~16)
        u.run(1500)
        times = []
        for i in range(14):
            u.orders.clear()
            t = u.ms
            u.press("C1" if i % 2 else "C2", 150, 517 + 13 * i)                                      # long enough for the new pitch lock to be at work again
            times.append(u.orders[0] - t if u.orders else 999)
        means[new] = np.mean(times)
        print(f"         {'NEW' if new else 'ORIGINAL'}: {np.mean(times):.1f} ms on average, {min(times):.0f} to {max(times):.0f}")
    return expect("  all of them jump, and the average is later by, in ms, at most 5", bool(means[True] - means[False] <= 5 and max(means.values()) < 100), True)


def in_charge(u, ms):
    """for how much of this time the new pitch lock makes the jumps"""
    taken, n = symbols()["v"] + 11, 0
    for _ in range(ms // 20):
        u.run(20)
        n += u.r(taken, 1)[0]
    return n / (ms // 20)


def loop(beats, percent=6):
    """a loop that is set with the keys (F39). 1.1.008: never in charge in a loop of one beat"""
    u, beat = Whole(NEW, song("909")[0], True), 480 / (1 + percent / 100)
    u.tempo(int(100 * percent))
    u.run(700)
    u.switch("LOCK", 1)
    u.run(2500)
    u.press("LOOP_IN", 60, 0)
    u.run(beats * beat - 60)
    u.press("LOOP_OUT", 60, 0)
    u.run(1000)
    own, n = u.own, u.passes_of_loop
    share = in_charge(u, 7000)
    print(f"         {beats} beats: {u.passes_of_loop - n} passes, in charge {100 * share:.0f} % of the time, jumps of the DSP itself {u.own - own}")
    return expect("  the loop runs, and the new pitch lock stays in charge for 95 % of the time", (u.passes_of_loop - n >= 7000 / beats / beat - 2, share >= .95), (True, True))


def push():
    """the platter is pushed by hand for 0.3 s (B8). The original then needs 0.5 s until it holds the tempo again. 1.1.008 began from nothing after that:
    1.2 s; 1.1.009 waited for it: 0.6 s"""
    u, gaps = Whole(NEW, song("909")[0], True), []
    u.wheel = 502                                              # +6 %
    u.tempo(600)
    u.run(700)
    u.switch("LOCK", 1)
    u.run(3000)
    for by in (1.12, .85):
        u.wheel = round(502 * by)
        t = .3 * (1 - in_charge(u, 300))
        u.wheel = 502
        gaps.append(round(t + 3 * (1 - in_charge(u, 3000)), 2))
    print(f"         without the new pitch lock for {gaps} s")
    return expect("  at most 0.5 s", max(gaps) <= .5, True)


# page: at tempos from +6.8 to +7.2 % and with the memory up to 8 % faster or slower, 1.1.011 and 1.1.012 both land within 3.4 to 7.3 ms, on average 4.5 and 4.7. A limit of 6 was a matter of luck
# within: the largest of 25 deviations varies a lot. In nine cases with this kind of music it was 5.5 ms on average with 1.1.012 and 5.6 with 1.1.013, and above 6 in two and three of them
PARTS = {"main": lambda: lock("909", 7), "hard": lambda: lock("hard", 5, within=8), "slow_memory": lambda: lock("909", 7, sdram=18), "page": lambda: lock("909", 7, within=8, page=True), "compared": compared, "keys": keys, "loop1": lambda: loop(1), "loop4": lambda: loop(4), "push": push,
         **{name: lambda n=n: lock("909", 7, within=8, face=n) for n, name in enumerate(("label", "sticker", "low", "skyline"), 1)}}

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
