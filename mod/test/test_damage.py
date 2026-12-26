"""Cards with random damage in the file system and in the MP3 files: the unit must neither hang nor access memory outside its own.

    python test_damage.py [first seed] [number of cards]        from seed 1000 on: exFAT

Each card is mounted, every title and length is asked for, and a piece of every track is played. Any contents are accepted as a result; what counts is that
every step comes to an end.
"""
import random
import sys

from fatimage import ExVolume, Volume, rotate
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, id3, mp3
from test_events import FastDecoder


def base(bits, chained=False):
    v = ExVolume(15000000, 8, card_sectors=15040000, chained=chained) if bits == "exFAT" else Volume(32, 15000000, 8, card_sectors=15010000) if bits == 32 else Volume(16, 500000, 16, card_sectors=510000)
    a = v.folder(v.rootdir, "First folder with a long name")
    b = v.folder(a, "Inside")
    v.file(v.rootdir, "constant.mp3", mp3(150, 128, tag=id3(3000)))
    v.file(a, "with header.mp3", mp3(150, vbr=lambda i: (128, 320, 96)[i % 3], xing=150, seed=2))
    v.file(b, "without header.mp3", mp3(150, vbr=lambda i: (128, 320, 96)[i % 3], seed=3, end=b"TAG" + bytes(125)))
    v.file(b, "scattered.mp3", mp3(150, 256, 48000, seed=4), scatter=3)
    return v


def damage(v, data, r):
    """changes a few bytes in places that matter; returns a description"""
    places = {"boot sector": [v.start], "FAT": [v.fat0, v.fat0 + 1], "folders": [], "MP3 files": []}
    if v.bits == "exFAT":
        places["folders"] = [s for s in v.folders if any(data.get(s, b""))]
        places["MP3 files"] = [s for s in data if s >= v.data + 3 * v.spc and s not in v.folders]
    for s, d in data.items() if v.bits != "exFAT" else ():
        if s >= v.root:
            places["folders" if b"MP3" in d or b"INSIDE" in d or d[:2] == b". " else "MP3 files"].append(s)
    done = []
    for _ in range(r.randint(2, 6)):
        what = r.choice(["boot sector", "FAT", "FAT", "folders", "folders", "MP3 files", "MP3 files"])
        s = r.choice(places[what])
        d = bytearray(data.get(s, bytes(512)))
        o = r.randrange(*((64, 113) if v.bits == "exFAT" else (11, 90))) if what == "boot sector" else r.randrange(0, 128 if what == "FAT" else 512)
        if what == "MP3 files" and r.random() < 0.7:                        # change a frame header rather than its contents
            h = [i for i in range(511) if d[i] == 0xFF]
            o = min(511, r.choice(h) + r.randint(0, 3)) if h else o
        elif what in ("FAT", "folders") and any(d):                         # bytes that are in use
            o = r.choice([i for i in range(512) if d[i]])
        n = r.choice([1, 1, 2, 4])
        for i in range(o, min(512, o + n)):
            d[i] = r.choice([0, 255, r.randrange(256)])
        if v.bits == "exFAT" and what == "folders" and r.random() < 0.8:       # with a right checksum, or the entry would only be skipped
            for i in range(0, 512, 32):
                n = 32 * (1 + d[i + 1])
                if d[i] == 0x85 and i + n <= 512:
                    d[i + 2:i + 4] = rotate(d[i:i + n], skip=(2, 3)).to_bytes(2, "little")
        data[s] = bytes(d)
        done.append(f"{what} {s}+{o}")
    return ", ".join(done)


def check(seed):
    r = random.Random(seed)
    v = base("exFAT", r.random() < 0.5) if seed >= 1000 else base(r.choice((16, 32)))
    data = v.finish()
    what = damage(v, data, r)
    u = Unit(IMAGE, decoder=FastDecoder())
    step = "boot"
    try:
        card = Card("sd" if v.bits == 16 else "sdhc", v.sectors, data)
        card.strict = False
        u.boot(card)
        u.replace(0x906EA0, lambda x, *a: leave(x))                       # the original mount function is not part of this test
        step = "mounting"
        u.select_card(20000)
        n = u.command(9, SD)
        for i in range(min(n, 8)):
            step = f"track {i} of {n}"
            u.command(0x0A, SD | i)
            for _ in range(20):
                if u.command(0x0B, SD | i):
                    break
            u.command(5, SD | i, r.choice((0, 60, 100000)), 20)
            if not u.run(lambda: not u.r8(0xD82324), 9000):
                raise RuntimeError("the request does not end")
    except RuntimeError as e:
        print(f"    FAIL card {seed} ({what}), {step}: {e}")
        return False
    return True


def leave(u):
    from test_events import _leave
    return _leave(u, 0xFFFFFFFF)


if __name__ == "__main__":
    first, count = int(sys.argv[1]) if len(sys.argv) > 1 else 0, int(sys.argv[2]) if len(sys.argv) > 2 else 12
    bad = sum(not check(s) for s in range(first, first + count))
    print(f"    {count - bad} of {count} damaged cards handled\n  {'FAILED' if bad else 'passed'}")
    sys.exit(bad != 0)
