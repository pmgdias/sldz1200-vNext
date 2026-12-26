"""exFAT cards: the same contents on FAT32 and on exFAT must give the same songs, folders, lengths and audio data.

    python test_exfat.py [part ...]
"""
import random
import struct
import sys

from fatimage import ExVolume, Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect, id3, mp3, titles
from test_events import FastDecoder


class Recorder(FastDecoder):
    """keeps what the decoder gets"""

    def __init__(self):
        self.data = []

    def decode(self, data, size, flag):
        self.data.append(bytes(data))
        return super().decode(data, size, flag)


def wav(seconds, seed=1):
    pcm = random.Random(seed).randbytes(176400 * seconds)
    return b"RIFF" + struct.pack("<I4s4sIHHIIHH4sI", len(pcm) + 36, b"WAVE", b"fmt ", 16, 1, 2, 44100, 176400, 4, 16, b"data", len(pcm)) + pcm


SONGS = [("", "Zebra.mp3", mp3(400, 128), 1), ("", "\u00e7a va \u6771.mp3", mp3(60, 192, seed=2), 1), ("", "empty.mp3", b"", 1), ("", "cover.jpg", bytes(5000), 1),
         ("Techno", "02 second track.mp3", mp3(300, 320, tag=id3(70000), end=b"TAG" + bytes(125), seed=3), 1), ("Techno", "01 scattered.mp3", mp3(200, 192, 48000, seed=4), 3),
         ("Techno/CD 1", "variable.mp3", mp3(300, vbr=lambda i: (128, 320, 96, 224)[i % 4], seed=5), 2), ("Techno/CD 1", "wave.wav", wav(3), 2),
         ("Techno/CD 2", "a name that is much longer than the thirty-two characters SC can show, and longer still.mp3", mp3(100, 256, seed=6), 1),
         ("SD_AUDIO", "AOB001.MP3", mp3(30), 1), ("nothing in here", None, None, 1)]


def fill(v):
    folders = {"": v.rootdir}
    for where, name, data, scatter in SONGS:
        path = ""
        for part in where.split("/") if where else ():
            path, above = f"{path}/{part}", path
            if path not in folders:
                folders[path] = v.folder(folders[above], part)
        if name:
            v.file(folders[path], name, data, scatter=scatter)
    return v


def unit(v):
    c = Card("sdhc", v.sectors, v.finish())
    u = Unit(IMAGE, decoder=Recorder())
    u.boot(c)
    return u, u.select_card(20000), c


def everything(v):
    """all that SC can find out about the card, and the data for the decoder"""
    u, status, c = unit(v)
    n = u.command(9, SD)
    lengths = []
    for i in range(n):
        for _ in range(100):
            length = u.command(0x0B, SD | i)
            if length:
                break
        lengths.append(length)
    folders = [(u.command(0x0A, SD | i, 0, 6), u.command(0x0A, SD | i, 0, 8)) for i in range(5)]
    heard = []
    for i in range(n):
        for first in (0, max(0, lengths[i] - 60)):
            u.decoder.data.clear()
            u.sent.clear()
            u.command(5, SD | i, first, min(60, lengths[i]))
            done = u.run(lambda: not u.r8(0xD82324), 9000)
            heard.append((done, b"".join(u.decoder.data)))
    return dict(status=status, titles=titles(u, n), lengths=lengths, folders=folders, total=u.command(0x0C, SD), heard=heard, written=c.writes), u, c


def same():
    want, u, _ = everything(fill(Volume(32, 62325760, 64, card_sectors=62333952)))
    ok = expect("FAT32: titles", want["titles"], ["ca va _", "Zebra", "01 scattered", "02 second track", "variable", "wave", "a name that is much longer than t"[:32]])
    ok &= expect("  data for the decoder at every place, except for the WAV file", [bool(d) for _, d in want["heard"]], [True] * 10 + [False] * 2 + [True] * 2)
    for what, v in (("32 KB clusters", ExVolume(62325760, 64)), ("128 KB clusters", ExVolume(124000000, 256)), ("4 KB clusters", ExVolume(15000000, 8)), ("512 bytes", ExVolume(6000000, 1)),
                    ("every file and folder with a chain in the FAT", ExVolume(62325760, 64, chained=True)), ("no partition table", ExVolume(62325760, 64, start=0)),
                    ("1 TB, files at its end", ExVolume(1953000000, 512, first_cluster=3800000)), ("2 TB", ExVolume(4000000000, 1024, first_cluster=3900000))):
        got, u, c = everything(fill(v))
        ok &= expect(f"exFAT, {what}: differences", [k for k in want if want[k] != got[k]], [])
        print(f"         mounted in {u.mount_time:.0f} ms, highest sector read {max(s + n for s, n in c.reads):,}")
    return ok


def folders():
    """many files, folders in pieces, deleted entries in between"""
    r = random.Random(4)
    song, names = mp3(30), [f"{a} {b:03d}" for a in ("Artist", "another artist", "Zed") for b in range(320)] + [f"A name with the same first thirty-two characters, {i:02d}" for i in range(39)]
    r.shuffle(names)
    ok = True
    for what, spc, chained, deleted in (("32 KB clusters", 64, False, 0), ("4 KB clusters, in pieces, with deleted entries", 8, True, 3)):
        v = ExVolume(30000000, spc, chained=chained)
        f = v.folder(v.rootdir, "All", scatter=3 if chained else 1)
        f["deleted"] = deleted
        for n in names:
            v.file(f, n + ".mp3", song)
        u, status, c = unit(v)
        got = titles(u, u.command(9, SD))
        print(f"         999 files, {what}: mounted in {u.mount_time:.0f} ms with {len(c.reads)} read commands")
        ok &= expect("  tracks, alphabetical", (len(got), got == sorted(got, key=str.lower)), (999, True)) & expect("  within 2 s", u.mount_time < 2000, True)
    v = ExVolume(30000000, 64)
    v.file(v.rootdir, "b.mp3", song)
    v.file(v.rootdir, "a five gigabytes.wav", song, size=5 << 30)
    v.file(v.rootdir, "c.mp3", song)
    u, status, c = unit(v)
    return ok & expect("a file above 4 GB is left out", titles(u, u.command(9, SD)), ["b", "c"])


def damaged():
    def card(change):
        v = ExVolume(15000000, 8, card_sectors=15040000)
        f = v.folder(v.rootdir, "good", scatter=2)
        v.file(f, "good.mp3", mp3(300, 128))
        c = v.file(v.rootdir, "a.mp3", mp3(300, 128, seed=2), scatter=2)
        v.file(v.rootdir, "z.mp3", mp3(300, 128, seed=3))
        data = v.finish()
        change(v, data, f, c)
        u = Unit(IMAGE, decoder=FastDecoder())
        k = Card("sdhc", v.sectors, data)
        k.strict = False
        u.boot(k)
        status = u.select_card(30000)
        n = u.command(9, SD)
        got = {}
        for i, name in enumerate(titles(u, n)):
            for _ in range(20):
                got[name] = u.command(0x0B, SD | i)
                if got[name]:
                    break
            u.command(5, SD | i, 0, 60)
            if not u.run(lambda: not u.r8(0xD82324), 9000):
                got[name] = "never ends"
        print(f"         mounted in {u.mount_time:.0f} ms, tracks {got}")
        return got

    def poke(data, sector, offset, value):
        d = bytearray(data[sector])
        d[offset:offset + len(value)] = value
        data[sector] = bytes(d)

    def entry(v, data, name):
        s = v.sector(v.rootdir["chain"][0])
        return s, data[s].index(name.encode("utf-16-le")) - 2 - 64

    def fat(v, data, cluster, value):
        poke(data, v.fat0 + cluster // 128, cluster % 128 * 4, struct.pack("<I", value))
    L = 300 * 1152 // 588
    ok = expect("undamaged", card(lambda *a: None), {"a": L, "z": L, "good": L})
    ok &= expect("a damaged entry: the others are still there", card(lambda v, d, f, c: poke(d, *entry(v, d, "a.mp3"), b"\x85\x02\x55\xAA")), {"z": L, "good": L})
    ok &= expect("the root folder runs in a circle", card(lambda v, d, f, c: fat(v, d, v.rootdir["chain"][-1], v.rootdir["chain"][0])), {"NO MP3 FILES ON THIS CARD": 750})

    def circle(v, d, f, c):
        fat(v, d, f["cluster"], f["cluster"])
    got = card(circle)
    ok &= expect("another folder does: the songs outside of it are there", (got.get("a"), got.get("z")), (L, L))
    got = card(lambda v, d, f, c: fat(v, d, c[1], c[0]))
    ok &= expect("a file does: the others are fine", (got.get("z"), got.get("good"), got.get("a") != "never ends"), (L, L, True))
    got = card(lambda v, d, f, c: fat(v, d, c[1], 0x0ABCDEF0))
    ok &= expect("a file leads out of the card", (got.get("z"), got.get("good"), got.get("a") != "never ends"), (L, L, True))
    return ok


def message():
    """a card with neither: NTFS"""
    boot = bytearray(512)
    boot[0:11], boot[510:512] = b"\xEB\x52\x90NTFS    ", b"\x55\xAA"
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 15010000, {0: bytes(boot)}))
    u.select_card()
    return expect("message on the display", titles(u, u.command(9, SD)), ["NOT FAT32/EXFAT: FORMAT ON A PC"])


PARTS = dict(same=same, folders=folders, damaged=damaged, message=message)

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
