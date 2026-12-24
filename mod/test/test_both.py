"""Both processors together: SC's original playback program (stock file) and the modified MD program, connected by the link commands and the audio blocks.

    python test_both.py [part ...]        (uses ../../analysis/emulators/sc_sim.py)

SC is switched to the card and PLAY is pressed. Expected: the original SC program finds the tracks and plays the whole card in order, without a gap,
and passes over a file that cannot be played.
The decoder is replaced by a fast stand-in; what the blocks contain is checked by test_play.py.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "analysis", "emulators"))
from sc_sim import Sim  # noqa: E402

from fatimage import Volume  # noqa: E402
from mdsim import Unit  # noqa: E402
from sdmodel import Card  # noqa: E402
from test_card import IMAGE, expect, id3, mp3, mpeg2  # noqa: E402
from test_events import FastDecoder, card  # noqa: E402


class RealMD:
    """gives sc_sim the interface of its own MD model, with the real program behind it"""

    def __init__(self, unit):
        self.u, self.log, self.queue, self.slowest = unit, [], [], 0
        self.card, self.disc = unit.host.card, None

    def command(self, sim, code, a0, a1, a2):
        t = self.u.t
        r = self.u.command(code, a0, 0 if code == 0x0A else a1, 0 if code == 0x0A else a2)
        self.slowest = max(self.slowest, (self.u.t - t) / 1000)
        if code == 0x0A:
            sim.w(a1, r.ljust(32, b"\0")[:32])
            r = 0
        self.log.append((sim.ms, code, a0, a1, a2, r))
        return r

    def busy(self, sim):
        return bool(self.u.r8(0xD82324) or self.queue or sim.r16(0x40212) != sim.r16(0x40214))

    def step(self, sim, ms):
        self.u.run(ms=ms)
        self.queue += [(s[1], s[2]) for s in self.u.sectors]
        self.u.sectors.clear()
        while self.queue and sim.fifo_push(*self.queue[0]):
            self.queue.pop(0)


def play(files, bad=()):
    """files = MP3 data in the order of the card, bad = numbers of those that cannot be played"""
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    f = v.folder(v.rootdir, "Set 1")
    for i, data in enumerate(files):
        v.file(f, f"{i + 1:02d} track.mp3", data[0])
    want = [1 if i in bad else data[1] * 1152 // 588 for i, data in enumerate(files)]
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    md = RealMD(u)
    s = Sim(md, card_selected=1)
    s.boot()
    ready = s.run(8000, lambda s: s.prop.get(0x400D) == 1)
    ok = expect("SC reports ready to play", ready, True)
    i = s.info()
    print(f"         after {s.ms:.0f} ms; dialogue: " + " ".join(f"{c:02X}" for _, c, *_ in md.log if c)[:120])
    ok &= expect("albums, tracks, total time as SC sees them", (i["albums"], i["tracks"], i["total_frames"]),
                 (1, len(files), sum(w for k, w in enumerate(want) if k not in bad) // 75 * 75))
    s.press_play()
    s.run(24000, lambda s: getattr(s, "ended", None))
    played = s.played()
    for n, at, first, last, good in played:
        print(f"         played {'card' if n >> 24 else 'disc'} track {at[1]} blocks {first}..{last}{'' if good else '  WRONG AUDIO'}")
    ok &= expect("played from the first to the last block of every track", [(at[1], a, b, g) for _, at, a, b, g in played if b > a or at[1] in bad],
                 [(k, 0, n - 1, True) for k, n in enumerate(want)])
    ok &= expect("end of the card noticed", bool(getattr(s, "ended", None)), True)
    ok &= expect("times SC ran out of audio", getattr(s, "hold", 0), 0)
    print(f"         slowest answer to a command: {md.slowest:.0f} ms (limit 500)")
    return ok & (md.slowest < 400)


def message():
    """a card without a readable file system: SC has to show the message as the title of an ordinary track"""
    c = card(kind="sdhc")
    for s in (0, 8192):
        c.disk[s] = bytes(512)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(c)
    md = RealMD(u)
    s = Sim(md, card_selected=1)
    s.boot()
    ok = expect("SC reports ready to play", s.run(8000, lambda s: s.prop.get(0x400D) == 1), True)
    i = s.info()
    ok &= expect("tracks, total time", (i["tracks"], i["total_frames"]), (1, 750))
    ok &= expect("title in SC's memory", b"NOT FAT32: FORMAT CARD ON A PC" in bytes(s.uc.mem_read(0x900000, 0x1000000)), True)
    s.press_play()
    s.run(3000)
    print(f"         played {[(at[1], a, b) for _, at, a, b, g in s.played()]}")
    return ok & expect("no track error", s.prop.get(0x5E, 0) in (0, None), True)


PARTS = {
    "whole_card": lambda: play([(mp3(100, 320, tag=id3(20000), seed=1), 100), (mp3(80, 128, seed=2), 80),
                                (mp3(90, vbr=lambda i: (128, 320, 192, 224)[i % 4], xing=90, seed=3), 90)]),
    "bad_file": lambda: play([(mp3(60, 128, seed=1), 60), (mpeg2(500), 0), (mp3(70, 128, seed=2), 70)], bad=(1,)),
    "message": message,
}

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
