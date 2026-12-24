"""The new card driver against everything the SD controller might do that nobody can look up (see strictmodel.py).

    python test_controller.py [part ...]        parts: busy command8 damage errors registers

An assumption with which one of the two original drivers fails cannot be the real hardware. So those are run first, with the original program, and the new driver has to
work whenever they do.
"""
import itertools
import os
import random
import re
import struct
import sys

import mdsim
from strictmodel import StrictCard, StrictHost
from test_card import IMAGE, expect
from test_disc import STOCK

mdsim.Host = StrictHost
BUF = 0x10C0000
SIZE = {"sd": 240000, "sd2": 3862528, "sdhc": 15010000}
READS = [(0, 1), (100, 4), (5000, 8), (7, 1), (60000, 64), (1, 1)]           # sector, count


class Unit(mdsim.Unit):
    irq_on, fine = False, False

    def alone(self, card):
        """start-up without a card, then nothing but the function under test runs"""
        self.boot(None)
        self.running = False
        self.tasks.clear()
        self.sem = {i: [1, []] for i in range(1, 17)}
        self.w8(0xD8E9C8, 0)
        self.host.card = card

    def k_ticks(self, t, *a):
        if self.fine:
            self.t += 0.9                                                    # what the replaced function costs
            return int(self.t // 2000)
        r = super().k_ticks(t, *a)
        if self.irq_on and not self.in_irq:                                  # the interrupt input of the ARM reacts to an edge
            self.host.advance()
            if self.host.edge:
                self.host.edge = False
                self.interrupt(0x907C5C)
        return r

    def message(self, *w):
        self.uc.mem_write(BUF - 0x100, struct.pack("<H2xIIII", *w, 0)[:16])
        return BUF - 0x100


def address(name):
    """of a function of the new code"""
    text = open(os.path.join(os.path.dirname(IMAGE), "vnext.map")).read()
    return int(re.search(r"\.text\." + name + r"\s+0x([0-9a-f]+)\s", text).group(1), 16)


def contents():
    r = random.Random(3)
    return {s: r.randbytes(512) for lba, n in READS for s in range(lba, lba + n)}


def signed(v): return v - 2 ** 32 if v >> 31 else v


def check(u, read):
    bad = []
    for lba, n in READS:
        u.uc.mem_write(BUF, bytes(512 * n))
        r = read(lba, n)
        if r or u.mem(BUF, 512 * n) != b"".join(u.host.card.data(lba + i) for i in range(n)):
            bad.append((lba, n, r))
    return f"reads {bad}" if bad else "ok"


def polled(card, **h):
    """the original driver of the unit's own files"""
    u = Unit(STOCK, host=h)
    u.alone(card)
    u.call(0x92A994, 1)
    r = u.call(0x92A9C4, u.message(0, 0, 0, 0))
    return f"start {r:x}" if r else check(u, lambda lba, n: u.call(0x92A9C4, u.message(3, lba, n, BUF)))


def sd_audio(card, **h):
    """the original driver of the SD-Audio library, with its interrupt"""
    u = Unit(STOCK, host=h)
    u.alone(card)
    u.call(0x92A9C4, u.message(0, 0, 0, 0))                                  # as in the unit: the other driver has used the card before
    u.irq_on = True
    r = u.call(0x9036D4, 0x9053D4, 0x9053D4) & 0xFFFF
    if r:
        return f"start {r:x}"

    def read(lba, n):
        u.w32(0xD885F0, BUF - 0x40)
        return u.call(0x902D84, BUF, n, lba, 0) & 0xFFFF
    return check(u, read)


def new(card, **h):
    u = Unit(IMAGE, host=h)
    u.alone(card)
    r = u.call(address("card_start"))
    return f"start {signed(r)}" if r else check(u, lambda lba, n: u.call(address("card_read"), lba, BUF, n))


def run(driver, kind, **h):
    try:
        return driver(StrictCard(kind, SIZE[kind], contents()), **h)
    except (RuntimeError, AssertionError) as e:
        return str(e)[:100]


def compare(assumptions):
    ok, possible = True, 0
    for h in assumptions:
        originals = [run(d, "sd2", **h) for d in (polled, sd_audio)]
        results = [run(new, k, **h) for k in SIZE]
        possible += originals == ["ok", "ok"]
        good = results == ["ok"] * 3
        ok &= good or originals != ["ok", "ok"]
        print(f"    {'ok  ' if good else 'FAIL'} {h}: original drivers {originals}, new driver {results}")
    return ok & (possible > 0)


def busy():
    return compare([dict(tail=n) for n in (0, 0.5, 1, 1.5, 2, 3, 8)])


def registers():
    return compare([dict(clk_lock=True), dict(reg_lock=True, tail=3), dict(nbuf=1), dict(cd_glitch=True), dict(reset_option=False), dict(clock=27e6)])


def command8():
    """the original never sends CMD8, so it cannot rule out anything here. Small cards must start in every case, large ones whenever CMD8 reaches the card."""
    ok = True
    for ext, unknown in itertools.product((True, False), ("r1", "none", "error", "reject", "wedge")):
        got = []
        for kind in SIZE:
            c = StrictCard(kind, SIZE[kind], contents(), ncr=64)
            got.append(new(c, ext=ext, unknown=unknown))
        never = not ext and unknown in ("reject", "wedge")
        ok &= expect(f"answer type {'used' if ext else 'ignored'}, unknown number: {unknown}", got, ["ok", "ok", "start -2" if never else "ok"])
    return ok


def damage():
    """a transmission error must never be taken for good data, even if its flag comes a moment after the data; looks at single attempts in fine steps of time"""
    r, ok = random.Random(5), True
    for lag in (0, 17):
        c = StrictCard("sdhc", SIZE["sdhc"], contents())
        u = Unit(IMAGE, host=dict(crc_halts=False, crc_lag=lag))
        u.alone(c)
        for lba, n, bad in ((7, 1, 7), (5000, 8, 5007)):
            wrong = 0
            for _ in range(15):
                u.fine, c.access_us, c.bad[bad] = False, 300, 0
                assert u.call(address("card_start")) == 0
                u.fine, c.access_us, c.bad[bad] = True, 300 + r.random() * 10, 1
                got = u.call(address("read_once"), lba, BUF, n)
                wrong += got == 0 and u.mem(BUF, 512 * n) != b"".join(c.data(lba + i) for i in range(n))
            ok &= expect(f"error flag {lag} clocks late, {n} sectors: damaged data taken for good", wrong, 0)
    return ok


def errors():
    """one and two errors in a row have to be repaired by repeating"""
    ok = True
    for halts, flush, keeps, row in itertools.product((True, False), (True, False), (False, True), (1, 2)):
        got = []
        for lba, n, bad in ((7, 1, 7), (5000, 8, 5000), (60000, 64, 60031)):
            c = StrictCard("sdhc", SIZE["sdhc"], contents())
            u = Unit(IMAGE, host=dict(crc_halts=halts, flush=flush, stp_keeps=keeps))
            u.alone(c)
            assert u.call(address("card_start")) == 0
            c.bad[bad] = row
            t = u.t
            r = u.call(address("card_read"), lba, BUF, n)
            got.append("ok" if r == 0 and u.mem(BUF, 512 * n) == b"".join(c.data(lba + i) for i in range(n)) else f"error {signed(r)}")
        ok &= expect(f"{row} in a row, error {'ends' if halts else 'does not end'} the transfer, buffers {'emptied' if flush else 'kept'} / {'kept' if keeps else 'dropped'}"
                     f" (last read {(u.t - t) / 1000:.0f} ms)", got, ["ok"] * 3)
    return ok


PARTS = dict(busy=busy, command8=command8, damage=damage, errors=errors, registers=registers)

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
