"""Pitch lock steps aside while the platter is moved by hand. SC's program and its real DSP program run together: every 12 ms a message with the speed of the platter, then
the sound of these 12 ms.

    python test_pitchlock.py [part ...]
"""
import os
import struct
import sys

import numpy as np
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

from scscreen import Screens
from test_card import IMAGE, expect

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "analysis", "emulators"))
from dsp_fx import MAILBOX, Player  # noqa: E402

NEW = os.path.join(os.path.dirname(os.path.abspath(IMAGE)), "DZ12SC.DAT")
STOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware", "DZ12SC.DAT")
HANDLER = 0x3908                                                # in the interrupt of the panel processor: address of the function for the platter
MESSAGE = 525                                                   # samples between two messages
PITCH_LOCK, LOCK, GAIN, GAIN_NOW, SPEED = 0x0C, 0xAC, 0xAE, 0xB7, 0xAD
SCRATCH = [0.86, 0.6, 0.3, 0.12, -0.3, -0.7, -0.5, 0.3, 0.8, 1.02]


def tones():
    t = np.arange(44100 * 4) / 44100
    x = 9000 * np.sin(2 * np.pi * 220 * t) + 6000 * np.sin(2 * np.pi * 554.37 * t + 1) + 3000 * np.sin(2 * np.pi * 1318.5 * t + 2)
    return np.repeat(np.rint(x)[:, None], 2, axis=1)


class Deck(Screens):
    def __init__(self, path=NEW, lock=1, tempo=1.06, wait=0):
        super().__init__(path, lambda code, a: 0)
        self.run(1000)
        self.tempo = round(tempo * 2048)
        for name, form, v in (("play_engine_enabled", "<H", 1), ("play_speed_max", "<i", 20000), ("play_speed_min", "<i", -20000), ("play_gain_target", "<H", 0x7FFF),
                              ("play_fade_step", "<H", 0x100), ("play_stop_addr_fwd", "<I", 0x7FFFFFFF), ("platter_follow", "<H", 1), ("platter_nominal_speed", "<i", self.tempo),
                              ("platter_window_high", "<i", self.tempo * 107 // 100), ("platter_window_low", "<i", self.tempo * 89 // 100), ("platter_motor_on", "<H", 1)):
            self.poke(name, form, v)
        self.player = Player(tones())
        self.player.seek(44100)
        self.sound, self.locks, self.muted = [], [], []
        self.exchange(back=True)
        self.set(lock)
        self.exchange()
        self.function = struct.unpack("<I", self.uc.mem_read(HANDLER, 4))[0]
        self.message(*[tempo] * 45)
        self.sound = self.player.run(wait) if wait else []
        self.start = len(self.sound)
        self.locks.clear()
        self.muted.clear()

    def poke(self, name, form, v): self.uc.mem_write(self.at[name], struct.pack(form, v))

    def set(self, lock):
        self.call(self.at["prop_set"], 0x02000000 | PITCH_LOCK, lock)
        self.run(20)

    def exchange(self, back=False):
        """the mailbox is the same memory for both processors"""
        D, base = self.player.c.D, 0x40000 + 2 * MAILBOX[0]
        if back:
            self.uc.mem_write(base, struct.pack(f"<{len(MAILBOX)}H", *(D[a] for a in MAILBOX)))
        else:
            D[MAILBOX[0]:MAILBOX[-1] + 1] = struct.unpack(f"<{len(MAILBOX)}H", self.uc.mem_read(base, 2 * len(MAILBOX)))

    def message(self, *speeds, sound=True):
        for v in speeds:
            self.exchange(back=True)
            self.call(self.function, round(v * 473.54))
            self.exchange()
            self.locks.append(self.player.c.D[LOCK])
            self.muted.append(self.player.c.D[GAIN] == 0)
            if sound:
                self.sound += self.player.run(MESSAGE)

    def jump(self, first=0, last=None):
        """largest sudden change of the sound (second difference) between two messages since the start"""
        y = np.array(self.sound, float)
        end = len(y) if last is None else self.start + last * MESSAGE
        return abs(np.diff(y[max(self.start + first * MESSAGE - 3, 0):end], 2)).max()


def pitch(y):
    """the lowest of the three tones"""
    y = np.array(y, float)
    spectrum = abs(np.fft.rfft(y * np.hanning(len(y)), 1 << 17))
    k = np.arange(len(spectrum)) * 44100 / (1 << 17)
    low = (k > 60) & (k < 420)
    return k[low][spectrum[low].argmax()]


def scratch():
    """a hand on the platter, at different moments of the song"""
    ok = True
    usual = Deck(STOCK, lock=0)                                # what the original itself does: out and in again, as at a pause
    for gain in (0, 0x7FFF, 0, 0x7FFF):
        usual.player.c.D[GAIN] = gain
        usual.sound += usual.player.run(700)
    limit = 1.5 * usual.jump()
    print(f"         largest sudden change of the original's fading: {usual.jump():.0f}")
    for wait in (0, 1000, 2700, 4100):
        old, new = Deck(STOCK, wait=wait), Deck(wait=wait)
        for d in (old, new):
            d.message(*SCRATCH, *[1.06] * 3)
        print(f"         largest sudden change: original {old.jump(0, 13):.0f}, new {new.jump(0, 13):.0f}")
        ok &= expect("original: pitch lock stays on", set(old.locks), {1})
        ok &= expect("new: off from the third message on, silent only for the one before", (new.locks[:12], [i for i, m in enumerate(new.muted) if m]), ([1, 1] + [0] * 10, [1]))
        ok &= expect("  no click: not more than a step of the usual fading", new.jump(0, 13) < limit, True)
    for v in (0.45, 0.3, 0.2, -0.3):                           # a firm grab: slow at once
        new = Deck()
        new.message(*[v] * 8)
        loud = [np.abs(new.sound[new.start + i * MESSAGE:new.start + (i + 1) * MESSAGE]).max() for i in range(8)]
        print(f"         grabbed at once to {v}: loudest value of every 12 ms {[int(x) for x in loud]}")
        ok &= expect("  off from the third message on, heard again at once, without a click", (new.locks[:3], loud[1] > 5000, new.jump(0, 8) < limit), ([1, 0, 0], True, True))
    new = Deck()
    new.message(*[0.0] * 8)
    ok &= expect("held at once: silent after 12 ms", (new.locks[:3], max(np.abs(new.sound[new.start + MESSAGE:]))), ([1, 0, 0], 0))
    return ok


def record():
    """the point of it: with a slow platter the pitch falls like that of a record, and returns when the platter is released"""
    old, new = Deck(STOCK), Deck()
    for d in (old, new):
        d.message(*[0.6] * 14)
    y = [pitch(d.sound[3 * MESSAGE:]) for d in (old, new)]
    print(f"         tone of 220 Hz with the platter at 0.6: original {y[0]:.0f} Hz, new {y[1]:.0f} Hz")
    ok = expect("original: same pitch; new: 0.6 of it", (abs(y[0] - 220) < 6, abs(y[1] - 132) < 6), (True, True))
    begin = len(new.sound)
    new.message(*[0.9] * 4, *[1.06] * 50)
    on = new.locks[14:].index(1)
    ok &= expect("comes back when the platter has run steadily for half a second", on in range(38, 46), True)
    ok &= expect("  without a click", new.jump(14 + on, 14 + on + 3) < 1000, True)
    y = pitch(new.sound[begin + (on + 1) * MESSAGE:])
    return ok & expect("  and the tone has its pitch again", abs(y - 220) < 6, True)


def same():
    """what stays as it was: the values for the DSP are those of the original after every message"""
    ok = True

    def compare(what, speeds, prepare=lambda d: None, lock=1, words=MAILBOX):
        seen = []
        for path in (STOCK, NEW):
            d = Deck(path, lock=lock)
            prepare(d)
            log = []
            for v in speeds:
                d.message(v, sound=False)
                d.player.run(24)                               # a short piece: the DSP takes the new values
                log.append([d.player.c.D[a] for a in words])
            seen.append(log)
        return expect(what, seen[0] == seen[1], True)
    ok &= compare("pitch lock off: scratching", SCRATCH + [1.06] * 3, lock=0)
    ok &= compare("pitch lock on, corrections by hand of up to 20 %", [1.0, 0.92, 0.88, 0.85, 0.9, 1.0, 1.06, 1.12, 1.25, 1.2, 1.1, 1.06])
    ok &= compare("tempo +16 %, then RESET: the platter needs a moment", [1.16, 1.15, 1.12, 1.08, 1.04, 1.01] + [1.0] * 5,
                  lambda d: (d.poke("platter_nominal_speed", "<i", 2048), d.poke("platter_window_high", "<i", 2191), d.poke("platter_window_low", "<i", 1823)))
    ok &= compare("INSTANT CHANGE: speed does not depend on the platter", [0.0, 0.1, 0.4, 0.8, 1.0, 1.06], lambda d: d.poke("platter_follow", "<H", 0))
    ok &= compare("while the pads are saved, with another DSP program", SCRATCH, lambda d: d.poke("dsp_program", "<B", 1))
    return ok


def others():
    ok = True
    d = Deck()
    d.poke("play_gain_target", "<H", 0)                        # what a pause does
    d.uc.mem_write(0x4015C, b"\0\0")
    d.exchange()
    d.player.run(300)
    d.message(*SCRATCH)
    ok &= expect("paused: stays silent", (d.player.c.D[GAIN], d.player.c.D[GAIN_NOW]), (0, 0))
    for what, before, nominal, run in (("starts", 0, 1.06, [0.05, 0.2, 0.4, 0.6, 0.8, 0.95]), ("runs down", 1.06, 0, [1.0, 0.8, 0.6, 0.4, 0.3, 0.27])):
        d = Deck()
        for v, count in ((before, 45), (None, 0)):
            tempo = round((before if v is not None else nominal) * 2048)
            for name, x in (("platter_nominal_speed", tempo), ("platter_window_high", tempo * 107 // 100 + 40), ("platter_window_low", tempo * 89 // 100 - 40)):
                d.poke(name, "<i", x)
            d.message(*[before] * count, sound=False)
            if count:
                d.player.run(3000)
                before_lock = d.player.c.D[LOCK]
        d.locks.clear()
        d.message(*run)
        ok &= expect(f"the platter {what}: like a record", (before_lock, d.locks[2:]), (1, [0] * 4))
        d.message(*[nominal] * 44, sound=False)
        ok &= expect("  and pitch lock is back when it runs steadily" if nominal else "  and pitch lock is back when it stands", d.locks[-1], 1)
    speeds = []
    for path in (STOCK, NEW):
        d = Deck(path)
        d.poke("play_speed_max", "<i", 0)                      # what the player does if there is no audio left
        d.poke("play_speed_min", "<i", 0)
        for v in SCRATCH[:6]:
            d.message(v)
            speeds.append(d.player.c.D[SPEED])
    ok &= expect("no audio left: fades out and stands still, like the original", (speeds[6:], speeds[7:]), (speeds[:6], [0] * 5))
    d = Deck(lock=0)
    d.message(0.6, 0.3)
    d.exchange(back=True)
    d.set(1)
    d.exchange()
    d.message(*[0.3] * 4)
    ok &= expect("key pressed during a scratch: waits for the end of it", d.locks[-3:], [0, 0, 0])
    d.message(*[1.06] * 44, sound=False)
    ok &= expect("  then it is on", d.locks[-1], 1)
    d = Deck()
    d.message(0.5, 0.5, 0.5)
    d.exchange(back=True)
    d.set(0)
    d.exchange()
    d.message(*[1.06] * 44, sound=False)
    ok &= expect("key switched off during a scratch: stays off", (d.locks[-1], d.player.c.D[GAIN]), (0, 0x7FFF))
    d = Deck()
    wrong = set()

    def written(uc, access, address, size, value, _):
        if 0x2811E0 <= uc.reg_read(UC_ARM_REG_PC) < 0x290000 and address not in (0x40158, 0x4015A, 0x4015C) and not 0x17C0000 - 0x2000 <= address < 0x17C0000:
            wrong.add(hex(address))
    d.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    d.lowest = 0x17C0000
    d.message(*SCRATCH, *[1.06] * 44, sound=False)
    return ok & expect("writes only three words for the DSP", wrong, set())


PARTS = dict(scratch=scratch, record=record, same=same, others=others)

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
