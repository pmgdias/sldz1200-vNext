"""Damaged MP3 and WAV files: the song goes on behind the damage, at the right time, and without a bang. Real MP3 files (ffmpeg), the modified MD program and the unit's decoder program.

    python test_repair.py [part ...]        needs ffmpeg
"""
import random
import sys
import tempfile

import numpy as np

from dspdecoder import Decoder
from fatimage import Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect
from test_events import FastDecoder
from test_play import make, match

FRAME = 1152


def frames(data):
    """[(place, length)]"""
    kbps, hz, out, p = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0), (44100, 48000, 32000, 1), [], 0
    if data[:3] == b"ID3":
        p = 10 + (data[6] << 21 | data[7] << 14 | data[8] << 7 | data[9])
    while p + 4 <= len(data) and data[p] == 0xFF and data[p + 1] & 0xFE == 0xFA:
        n = 144000 * kbps[data[p + 2] >> 4] // hz[data[p + 2] >> 2 & 3] + (data[p + 2] >> 1 & 1)
        out.append((p, n))
        p += n
    return out


def unit(data, bad=(), decoder=None, name="test.mp3"):
    v = Volume(32, 60000000, 64, card_sectors=60010000, first_cluster=700000)
    v.file(v.rootdir, name, data)
    disk = v.finish()
    where = {bytes(d): s for s, d in disk.items()}
    sectors = {where[bytes(data[512 * i:512 * i + 512]).ljust(512, b"\0")] for i in bad}            # their contents are different everywhere
    u = Unit(IMAGE, decoder=decoder or Decoder())
    u.boot(Card("sdhc", 60010000, disk, bad=sectors))
    assert u.select_card() == 0 and u.command(9, SD) == 1
    n = asked = 0
    while not n and asked < 100:
        n, asked = u.command(0x0B, SD), asked + 1
    return u, n


def ask(u, first, count, ms=15000):
    """as SC takes the blocks: only the next one that is missing, none that is marked as faulty"""
    u.sectors.clear()
    t = u.t
    u.command(0x0D, SD)
    u.command(5, SD, first, count)
    u.run(lambda: not u.r8(0xD82324), ms)
    n = -1
    while n != len(u.sectors):                                 # the last blocks are still on their way
        n = len(u.sectors)
        u.run(ms=100)
    got = []
    for s in u.sectors:
        if s[1] & 0x1FFFFFF == SD and s[2] == first + len(got) and not s[1] >> 28 & 0xB:
            got.append(s[3])
    return np.frombuffer(b"".join(got), "<i2").reshape(-1, 2).astype(float), (u.t - t) / 1000


def around(what, u, ref, start, stop, late=0):
    """plays from half a second before the damage to a second behind it. start, stop: first and last damaged frame"""
    first, count = start * FRAME // 588 - 40, (stop - start) * FRAME // 588 + 120
    x, _ = ask(u, first, count)
    ok = expect(f"{what}: all blocks, none faulty", len(x) // 588, count)
    if not ok:
        return False
    at = lambda i: i * FRAME - first * 588
    q0, lag0 = match(x[2000:2000 + 9000], ref, first * 588 + 2000)
    behind = at(stop) + 5 * FRAME
    q1, lag1 = match(x[behind:behind + 9000], ref, first * 588 + behind)
    hole = x[at(start) + 3 * FRAME:at(stop) - FRAME]
    loud = np.abs(x[at(start) - 2 * FRAME:behind]).max() / np.abs(ref).max()
    ok &= expect("  the sound before it, and from five frames behind it on: like ffmpeg", (bool(q0 > .98), bool(q1 > .98)), (True, True))
    print(f"         likeness {q0:.3f} and {q1:.3f}; behind it, the time is off by {(lag1 - lag0) / 44.1:.1f} ms; loudest sample in between {loud:.2f} of the song's; silent for {np.mean(np.abs(hole).max(1) < 50) * len(hole) / 44.1 if len(hole) else 0:.0f} ms")
    ok &= expect("  time in the song, frames off at most", bool(abs(lag1 - lag0) <= late * FRAME), True)
    return ok & expect("  no bang", bool(loud <= 1.25), True)


def damaged(part, late):
    with tempfile.TemporaryDirectory() as folder:
        data, ref = make(part, folder)
    f, r = frames(data), random.Random(5)
    _, length = unit(data, decoder=FastDecoder())
    a, b = len(f) // 2, len(f) // 2 + 200
    d = bytearray(data)
    p = f[a][0] + 100
    d[p:p + 5000] = bytes(5000)                                # zeros, from the middle of a frame on
    p2 = f[b][0] - 50
    d[p2:p2 + 700] = r.randbytes(700)                          # rubbish over a header or two
    end = lambda q: next(i for i, (s, n) in enumerate(f) if s >= q)
    u, n = unit(bytes(d))
    ok = expect("length as without damage, blocks off at most", bool(abs(n - length) <= late * 2 * 3), True)
    ok &= around("5000 zeros", u, ref, a, end(p + 5000), late)
    ok &= around("700 bytes of rubbish", u, ref, b - 1, end(p2 + 700), 2 * late)
    for what, frame in (("a jump into the damaged place", a + 2), ("a jump right behind it", end(p + 5000) + 1), ("a jump far behind both", b + 200)):
        first = frame * FRAME // 588 + 1
        x, ms = ask(u, first, 60)
        q, lag = match(x[-9000:], ref, first * 588 + len(x) - 9000)
        ok &= expect(f"{what}: all blocks, right sound, at the right time", (len(x) // 588, bool(q > .98), bool(abs(lag + FRAME) <= 2 * late * FRAME + 1)), (60, True, True))
    x, _ = ask(u, n - 60, 60)
    return ok & expect("the end of the song", len(x) // 588 >= 58, True)


def cut():
    """3,333 bytes are missing in the middle: the song is shorter, but plays to the end"""
    with tempfile.TemporaryDirectory() as folder:
        data, ref = make("cbr128", folder)
    f = frames(data)
    a = len(f) // 2
    d = data[:f[a][0] + 100] + data[f[a][0] + 3433:]
    u, n = unit(d)
    lost = 3333 / (f[-1][0] / (len(f) - 1))
    ok = expect("length: shorter by what is missing, frames off at most 2", bool(abs(n - (len(f) - lost) * FRAME / 588) < 2 * 2), True)
    first = a * FRAME // 588 - 40
    x, _ = ask(u, first, 120)
    q, lag = match(x[-9000:], np.concatenate([ref[int(lost) * FRAME:], np.zeros((9000, 2))]), first * 588 + len(x) - 9000)
    ok &= expect("plays across it", (len(x) // 588, bool(q > .98)), (120, True))
    x, _ = ask(u, n - 100, 90)
    q, _ = match(x[4000:13000], ref, (n - 100) * 588 + 4000 + int(lost) * FRAME)
    return ok & expect("and to the end", (len(x) // 588, bool(q > .98)), (90, True))


def sectors():
    """places that the card cannot read"""
    with tempfile.TemporaryDirectory() as folder:
        data, ref = make("cbr320", folder)
    f, ok = frames(data), True
    middle = f[len(f) // 2][0] // 512
    for what, n in (("one sector", 1), ("20 sectors", 20)):
        u, length = unit(data, bad=range(middle, middle + n))
        t = u.t
        start = next(i for i, (s, k) in enumerate(f) if s + k > middle * 512 & ~4095)
        stop = next(i for i, (s, k) in enumerate(f) if s >= (middle + n) * 512 + (4096 if n == 1 else 28672))
        ok &= around(f"{what} unreadable", u, ref, start, stop)
        print(f"         the request took {(u.t - t) / 1000:.0f} ms")
    u, length = unit(data, bad=range(middle, len(data) // 512))
    first = middle * 512 // 1045 * FRAME // 588 - 40
    x, ms = ask(u, first, 600, 60000)
    return ok & expect("the whole rest unreadable: gives up in the end", (bool(len(x) // 588 < 600), u.r8(0xD82324)), (True, 0))


def twice():
    """a place that is too large to be repaired: the song ends there, as before. But behind it everything works, also the repair of another place"""
    with tempfile.TemporaryDirectory() as folder:
        data, ref = make("cbr320", folder)
    f = frames(data)
    a, b = len(f) // 3, 2 * len(f) // 3
    d = bytearray(data)
    d[f[a][0]:f[a][0] + 200000] = bytes(200000)
    d[f[b][0] + 50:f[b][0] + 3000] = bytes(2950)
    u, n = unit(bytes(d))
    ok = expect("length as without damage", n, len(f) * FRAME // 588)
    x, _ = ask(u, a * FRAME // 588 - 40, 200)
    ok &= expect("200 KB of zeros: the song ends at the damage", 30 <= len(x) // 588 < 60, True)
    return ok & around("a second place, 3 KB", u, ref, b, b + 3)


def wav():
    import struct
    x = np.random.default_rng(1).integers(-9000, 9000, (44100 * 8, 2)).astype("<i2")
    data = b"RIFF" + struct.pack("<I", 36 + x.nbytes) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 176400, 4, 16) + b"data" + struct.pack("<I", x.nbytes) + x.tobytes()
    u, n = unit(data, bad=(700, 701), decoder=FastDecoder(), name="test.wav")
    y, _ = ask(u, 100, 120)
    ok = expect("WAV: all blocks", len(y) // 588, 120)
    same = (y == x[100 * 588:220 * 588]).all(1)
    wrong = np.nonzero(~same)[0]
    return ok & expect("  silence for 4 KB, all others are right", (bool(len(wrong) <= 1024), bool((y[wrong] == 0).all())), (True, True))


def behind():
    """what comes behind the music does not count as damage"""
    with tempfile.TemporaryDirectory() as folder:
        data, _ = make("vbr_plain", folder)
    _, n = unit(data, decoder=FastDecoder())
    return all([expect(f"{what} behind the end: length", unit(data + more, decoder=FastDecoder())[1], n)
                for what, more in (("zeros", bytes(200000)), ("rubbish", bytes(random.Random(3).randbytes(9000))), ("text", b"LYRICSBEGIN" + b"la " * 3000))])


PARTS = {"cbr320": lambda: damaged("cbr320", 0), "cbr128": lambda: damaged("cbr128", 0), "mono": lambda: damaged("mono", 0), "vbr": lambda: damaged("vbr", 4), "vbr_plain": lambda: damaged("vbr_plain", 4),
         "cut": cut, "sectors": sectors, "twice": twice, "wav": wav, "behind": behind}

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
