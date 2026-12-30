"""Exact tempo and beat jump, with the complete SC program in real time (see test_whole.py): the detector for kicks, beat.c, the original player and its memory, keys.
Songs whose tag is missing or wrong are measured without real time, which is faster.

    python test_beat.py [part ...]
"""
import struct
import sys

import numpy as np

import test_pitch
from test_card import expect
from test_measure import symbols
from test_whole import BASE, NEW, POSITION, RING, Whole, compare

TAGS, AHEAD, HOLD, READY = 0xF8624C, 0x2A8, 0x2EE, 0x2E2


class Deck(Whole):
    def __init__(self, bpm, bars=22, kind="909", speed=8.0, tag=None):
        x, self.tag = compare.song(kind, "4x4", bpm, 0, bars=bars)[0], tag or round(bpm)
        super().__init__(NEW, x, True)
        self.md.speed, self.bpm, self.at = speed, bpm, symbols()

    def request(self, p):
        code, a, _, part = struct.unpack("<B3I", p[:13]) if len(p) >= 13 else (0, 0, 0, 0)
        if code == 0x0A and part == 5:
            self.mdlog.append((self.ms, code, a, 0, part))
            self.reply(struct.pack("<BI", code, a) + b"BPM:%03d KEY:19".ljust(34, b"\0") % self.tag)
        else:
            super().request(p)

    def shown(self):
        """beats per minute with two digits, as beat_bpm() returns them: from the tag until they are measured"""
        return self.beat("bpm") / 100

    def beat(self, name):
        """a field of the variable b in beat.c"""
        return self.r32(self.at["b"] + {"song": 0, "size": 16, "half": 20, "sure": 24, "kept": 28, "bpm": 32}[name])

    def place(self):
        """sample of the song under the platter"""
        i = (self.r32hl(POSITION) - self.r32hl(BASE)) // 2 % RING
        _, frame, _ = struct.unpack("<IiI", self.r(TAGS + 12 * (i // 588), 12))
        return 588 * frame + i % 588

    def leap(self, key, beats, ms=400):
        """ms beside the place where it should be, after the key. How far the platter gets in this time is measured before"""
        a = self.place()
        self.run(ms)
        b = self.place()
        self.press(key, 60, ms - 60)
        return (self.place() - 2 * b + a - beats * 2646000 / self.bpm) / 44.1


def tempo(bpm, locked):
    """in the tag is a whole number. It is shown at once, and replaced as soon as the unit knows better"""
    u = Deck(bpm, bars=16)
    if locked:
        u.tempo(600)
        u.switch("LOCK", 1)
    u.run(1000)
    u.passes.clear()
    start = u.ms
    seen = [u.shown()]
    while not u.beat("kept") and u.ms < start + 24000:
        u.run(250)
        seen.append(u.shown())
    slow, better = np.diff(u.passes), next((i for i, v in enumerate(seen) if abs(v - bpm) < .1), 0)
    print(f"         {bpm} BPM, pitch lock {'on' if locked else 'off'}: {seen[better]:.2f} after {better / 4 + 1:.0f} s, {u.shown():.2f} after {(u.ms - start) / 1000 + 1:.0f} s; a pass of the main loop takes {slow.mean():.1f} ms, {slow.max():.0f} at most")
    ok = expect("  the tag at once, then nothing that is far away", (seen[0], all(v == u.tag or abs(v - bpm) < .1 for v in seen)), (u.tag, True))
    return ok & expect("  exact to 0.01 in the end", (u.beat("kept") > 0, abs(u.shown() - bpm) < .0101), (True, True))


class Quick(test_pitch.Deck):
    """a song of any length: the ring is filled again and again, as the player does it. With the new pitch lock, but without real time"""

    def __init__(self, x, tag):
        super().__init__(x[:RING], 0)
        self.x, self.filled, at = x, min(RING, len(x)), symbols()
        for i in range(1500):
            self.uc.mem_write(TAGS + 12 * i, struct.pack("<IiI", 0x1000001, i, 0))
        for p, v in ((0, 1), (2, 1), (3, 77), (0x400B, 1)):
            self.set(p, v)
        self.uc.mem_write(self.at["play_track_id"], struct.pack("<I", 0x1000001))
        self.uc.mem_write(at["song_bpm"], struct.pack("<IiII", 77, 1, tag, 0))
        self.uc.mem_write(self.at["bpm_current"], bytes(2))
        self.bpm = at["b"] + 32

    def listen(self, seconds):
        """beats per minute after every second"""
        out = []
        for _ in range(seconds):
            self.play(1, every=10)
            for f in range(self.filled // 588, min((self.platter + 9 * 44100) // 588, len(self.x) // 588)):
                self.uc.mem_write(self.at["play_ring_audio"] + 2352 * (f % 1500), self.x[588 * f:588 * f + 588].astype("<i2").tobytes())
                self.uc.mem_write(TAGS + 12 * (f % 1500), struct.pack("<IiI", 0x1000001, f, 0))
                self.filled = 588 * f + 588
            out.append(struct.unpack("<I", self.uc.mem_read(self.bpm, 4))[0] / 100)
        return out


def tags(cases):
    ok = True
    for what, kind, pattern, bpm, tag, want in cases:
        got = Quick(compare.song(kind, pattern, bpm, 0, bars=20)[0], tag).listen(32)
        right = next((i + 1 for i, v in enumerate(got) if abs(v - want) < .1), None)
        print(f"         {what}: {bpm} BPM, in the tag {tag}: {got[0]:.2f} at first, {got[-1]:.2f} in the end, right after {right} s")
        ok &= expect("  the tag, and then nothing that is far away", (got[0], all(v == tag or abs(v - want) < .1 for v in got), abs(got[-1] - want) < .0151), (tag, True, True))
    return ok


def stops():
    """pitch lock off: the detector runs only until the tempo is known. For a song that was measured before it does not begin, and the display knows the value"""
    u = Deck(125, bars=16)
    u.run(2000)
    passes = np.diff(u.passes[-40:]).mean()
    on = lambda: u.r(u.at["v"] + 8, 1)[0]
    ok = expect("it listens", on(), 1)
    song, medium = u.r32(u.at["b"]), u.r32(u.at["b"] + 4)
    for i, v in enumerate((song, medium, round(1323000 * 256 / 124.5))):
        u.w32(u.at["results"] + 4 * i, v)
    u.w32(u.at["b"] + 8, 0)                                    # as if the song had just been loaded
    u.run(1000)
    ok &= expect("measured before: shown at once, and it does not listen", (u.shown(), on()), (124.5, 0))
    u.passes.clear()
    u.run(1000)
    print(f"         a pass of the main loop takes {passes:.1f} ms while it listens, {np.diff(u.passes).mean():.1f} afterwards")
    return ok


def leaps(locked, speed):
    """speed = how many times faster than normal MD delivers; 1.35 was measured on the turntable with 320 kbps"""
    u = Deck(125, bars=24, speed=speed)
    u.tempo(600)
    if locked:
        u.switch("LOCK", 1)
    u.run(9000)
    off, played, least = [], [], 1500
    for key, beats, pause in (("TRIM_P", 16, 4000), ("TRIM_M", -16, 1500), ("TRIM_P", 16, 1500)):
        for _ in range(80):                                    # the first one uses up nearly everything that is in memory
            if beats < 0 or u.r32(AHEAD) > 640:
                break
            u.run(100)
        off.append(round(u.leap(key, beats), 1))
        for _ in range(pause // 100):
            u.run(100)
            played.append(u.r16(HOLD) == 0 and u.r16(READY) == 1)
            least = min(least, u.r32(AHEAD))
    print(f"         pitch lock {'on' if locked else 'off'}, MD {speed} times as fast: beside the beat {off} ms, at the least {least / 75:.1f} s left in memory")
    return expect("  all of them land within 2 ms, and the music never stops", (max(map(abs, off)) < 2, all(played)), (True, True))


def dsp(percent, locked):
    """SC's code with the real program of the DSP: where does the platter land, and can the jump be heard as a click?"""
    from dsp_fx import Player
    x = compare.song("909", "4x4", 125, 0, bars=10)[0]
    ring = np.zeros((RING, 2), "<i2")
    ring[:len(x)] = x
    ok, off, beats = True, [], 16 * 2646000 / 125
    for at in (4000, 440000, 26037):                           # the last one in the middle of a kick
        forward = at < 400000
        d, p, y = Quick(x, 125), Player(ring), []
        D = p.c.D
        D[0xAC], D[0xAD] = locked, round(2048 * (1 + percent / 100))
        p.seek(at)
        p.run(4000)                                            # until the volume is up
        d.start = 0
        d.pair(test_pitch.RING_START, 0)
        for name, v in (("play_position", at // 588 + 7), ("play_ahead", 1480 - at // 588 - 7), ("play_behind", at // 588 + 7)):
            d.uc.mem_write(d.at[name], struct.pack("<i", v))
        d.set(0x58, 1500)
        d.uc.mem_write(d.at["prop_values"] + 4 * 0x58, struct.pack("<I", 1500))

        def pointer(): return (D[0xB5] << 16 | D[0xB6]) // 2

        def step(n):
            for i in range(n):
                y.extend(p.run(44 + (i % 10 == 0)))
                for a in (0xAD, 0xAE, 0xB4, 0xB5, 0xB6, 0xB7):
                    d.put(a, D[a])
                d.call(d.timer, 0)
                for a in (0xAA, 0xAB, 0xAE, 0xB4):
                    D[a] = d.get(a)
        step(30)
        a = pointer()
        step(40)
        b = pointer()
        d.call(symbols()["beat_key"], int(forward))
        begun = len(y)
        step(40)
        off.append(round((pointer() - 2 * b + a - (beats if forward else -beats)) / 44.1, 2))
        y = np.array(y, float)
        steps, usual = np.abs(np.diff(y[begun:begun + 900])).max(), np.abs(np.diff(x[:, 0].astype(float))).max()
        silent = int(np.sum(np.abs(y[begun:begun + 900]) < 2))
        print(f"         from {at / 44100:.1f} s {'forward' if forward else 'back'}: largest step from sample to sample {steps:.0f}, in the song itself {usual:.0f}; {silent / 44.1:.1f} ms without sound; volume afterwards {D[0xB7]:x}")
        ok &= expect("  no click, and the volume is up again", (bool(steps <= usual), D[0xB7]), (True, 0x7FFF))
    print(f"         {percent:+} %, pitch lock {'on' if locked else 'off'}: beside the beat {off} ms")
    return ok & expect("  all within 1 ms", max(map(abs, off)) < 1, True)


def refused():
    """no jump while a loop runs, before the beginning, or if the music does not get into memory within 3 s"""
    u = Deck(125, bars=40)
    u.run(5000)
    ok = expect("before the beginning", abs(u.leap("TRIM_M", 0)) < 2, True)
    u.press("LOOP_IN", 60, 900)
    u.press("LOOP_OUT", 60, 600)
    n = len(u.orders)
    u.press("TRIM_P", 60, 300)
    ok &= expect("while a loop runs: only the jumps of the loop", len(u.orders) - n <= 1, True)
    return ok


PARTS = {"tempo125": lambda: tempo(125, False), "tempo_locked": lambda: tempo(125, True), "tempo_odd": lambda: tempo(123.4, False), "stops": stops,
         "untagged": lambda: tags([("no value", "909", "4x4", 123.4, 0, 123.4), ("no value, hard", "hard", "4x4", 140, 0, 140)]), "wrong": lambda: tags([("wrong value", "909", "4x4", 129, 161, 129)]),
         "double": lambda: tags([("counted twice as fast", "808", "4x4", 87, 174, 174), ("breakbeat", "909", "break", 172, 172, 172)]),
         "jumps": lambda: leaps(False, 8), "jumps_locked": lambda: leaps(True, 8),
         "jumps_slow": lambda: leaps(False, 1.35), "jumps_slow_locked": lambda: leaps(True, 1.35), "refused": refused,
         "dsp": lambda: dsp(0, 0), "dsp_tempo": lambda: dsp(6, 0), "dsp_locked": lambda: dsp(6, 1)}

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
