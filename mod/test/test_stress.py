"""Random commands from SC, changes between CD and card, file sessions, and four kinds of cards going in and out at random moments. In the end everything has to work.

    python test_stress.py [first seed] [number of runs]        one run: 15 seconds in the life of the unit, about half a minute of computing time
"""
import random
import sys

from fatimage import Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, mp3
from test_events import FastDecoder, _leave, accepted, busy, symbol

SECONDS = 15


def cards():
    """(kind, sectors, contents, identity, number of tracks)"""
    long, short, vbr = mp3(1200, 320, seed=2), mp3(40, 128, seed=3), mp3(1500, vbr=lambda i: (128, 192, 256, 160)[i % 4], seed=4)
    result = []
    for ident, (kind, files) in enumerate((("sdhc", [long] * 3), ("sd", [long] * 2), ("sdhc", [vbr, vbr, long, bytes(3000)]),
                                           ("sdhc", [vbr if i % 7 == 0 else short for i in range(230)]))):
        v = Volume(32, 15000000, 64, card_sectors=15010000) if kind == "sdhc" else Volume(16, 1900000, 64, card_sectors=1910000)
        for i, d in enumerate(files):
            v.file(v.rootdir, f"{i:03d}.mp3", d)
        result.append((kind, v.sectors, v.finish(), ident + 1, len(files)))
    return result


def run(seed):
    r = random.Random(seed)
    kinds = cards()
    events, now = [], [r.randrange(4)]

    class Restless(Unit):
        def millisecond(self):
            while events and self.t >= events[0][0]:
                now[0] = events.pop(0)[1]
                self.host.card = None if now[0] is None else Card(*kinds[now[0]][:3], ident=kinds[now[0]][3])
            super().millisecond()

    u = Restless(IMAGE, decoder=FastDecoder())
    wrong, slow = [], []

    def original(x, *a):
        if x.host.card and x.host.card.kind == "sdhc":
            wrong.append(round(x.t / 1000))
        return _leave(x, 0xFFFFFFFF if x.host.card else 0)
    u.replace(0x906EA0, original)

    def nothing_to_do(x, *a):                                            # sda_idle_hook in the loop of task 2: saves computing time
        if not busy(x) and not x.r16(0xA3DC8A) and not x.r8(0xD271C4) and not x.r8(0xD271C5):
            x.t += r.randrange(300, 900)
    u.replace(0x9075B4, nothing_to_do)
    u.boot(Card(*kinds[now[0]][:3], ident=kinds[now[0]][3]))
    u.host.exchanges = True
    vn = symbol("vn")

    def files(*b):
        u.uc.mem_write(u.MSG, bytes(b).ljust(16, b"\0"))
        t = u.t
        u.call(0x922350, u.MSG, len(b), ms=60000)
        u.took = (u.t - t) / 1000

    count, end = 0, u.t + SECONDS * 1e6
    while u.t < end:
        if not events and r.random() < 0.35:                             # a card is pulled out, and the same or another one comes in
            t = u.t + r.randrange(0, 1500000)
            events += [(t, None), (t + r.randrange(150000, 2500000), r.randrange(4))]
        n = u.r16(vn + 4) or 1
        what = r.choices(("05", "0D", "0B", "0A", "0C", "00", "CD", "SD", "10/02", "session"), (30, 8, 12, 5, 5, 15, 5, 8, 4, 3))[0]
        if what == "05":
            u.command(5, SD | r.randrange(n + 1), r.choice((0, 0, r.randrange(3000))), r.choice((2, 35, 75, 150)))
        elif what in ("0D", "0B", "0A"):
            u.command(int(what, 16), SD | r.randrange(n))
        elif what in ("0C", "00"):
            u.command(int(what, 16), SD)
        elif what in ("CD", "SD"):
            u.command(1, SD if what == "SD" else 0)
        elif what == "10/02":
            files(0x10, 2)
        else:
            files(0x10, 0x1B, 1, 0)
            files(0x10, 8, 0, 1)
            u.run(ms=r.randrange(1, 200))
            files(0x10, 0x1B, 0, 0)
        if what != "session" and u.took > (2000 if what in ("05", "0D", "CD", "SD") else 1000):      # SC does not wait for an answer to these four. They wait until a card has
            # been started: up to 1.8 s if it is exchanged meanwhile (the same in 1.1.002). Starting a card can take 0.75 s, and other questions wait for it (since version 1.0); after 500 ms SC repeats its question, up to five times
            slow.append((what, round(u.took)))
        count += 1
        u.run(ms=r.choice((1, 5, 20, 100, 400)))
    del events[:]
    if now[0] is None:
        events.append((u.t + 200000, 0))                                 # not at once: openings below 20 ms are taken for a knock
        u.run(ms=250)
    u.run(ms=700)
    u.command(1, SD)
    k = now[0]
    good = u.run(lambda: u.command(9, SD) == kinds[k][4], 20000)
    u.sectors.clear()
    u.command(5, SD | 1, 0, 30)
    u.run(lambda: not busy(u), 5000)
    u.run(ms=300)
    blocks = accepted(u, 1, 0, 30)
    lock = u.run(lambda: u.sem[7][0], 100)                               # may be in use at this very moment
    ok = good and blocks == 30 and lock == 1 and not wrong and not slow
    print(f"    {'ok  ' if ok else 'FAIL'} run {seed}: {count} commands, {u.switches} task switches at arbitrary points; at the end {'the' if good else 'NOT the'} right tracks, {blocks} of 30 blocks, "
          f"lock {'free' if lock else 'TAKEN'}; original start-up with an SDHC card: {len(wrong)}; late answers: {slow}")
    return ok


if __name__ == "__main__":
    first, number = int(sys.argv[1]) if len(sys.argv) > 1 else 1, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    good = all([run(s) for s in range(first, first + number)])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
