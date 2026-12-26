"""What the unit writes to a card: the folder SLDZ1200 with the cue points of every song. The music on the card must never be in danger.

    python test_storage.py [part ...]        (command 0A with the arguments 20 to 2E, see ../src/storage.c)
"""
import random
import struct
import sys

from fatimage import ExVolume, Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect, id3, mp3, title, word
from test_events import FastDecoder

NONE = 0xFFFFFF
NOT_POSSIBLE, MISSING, READY, LOCKED, FAILED = range(5)
SIZE = 2 * 2048 * 512


def volume(kind="FAT32", spc=64):
    return ExVolume(62325760, spc) if kind == "exFAT" else Volume(32, 62325760, spc, card_sectors=62333952)


def fill(v, n=6):
    f = v.folder(v.rootdir, "Set 1")
    v.music = {}
    for i in range(n):
        data = mp3(120 + 10 * i, 128, seed=i)
        v.music[f"{i} song"] = (v.file(f, f"{i} song.mp3", data, scatter=1 + i % 3), data)
    return v


def start(card):
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(card)
    u.select_card(30000)
    return u


def card(v, kind="sdhc", **k):
    c = Card(kind, v.sectors, v.finish(), **k)
    c.writable = True
    return c


def state(u):
    r = u.command(0x0A, SD, 0, 0x20)
    return r[2] if r[:2] == b"S\1" else None


def create(u, ms=60000):
    u.command(0x0A, SD, 0, 0x21)
    t = u.t
    while u.t - t < ms * 1000:
        u.run(ms=50)
        if u.command(0, SD) == 0:
            break
    return state(u), (u.t - t) / 1000


def look(u, song, tries=20):
    for n in range(tries):
        r = u.command(0x0A, word(song), 0, 0x22)
        u.slowest = max(getattr(u, "slowest", 0), u.took)
        if r[:3] == b"P\1\1":
            return [int.from_bytes(r[3 + 3 * i:6 + 3 * i], "little") for i in range(6)]
        u.run(ms=50)
    return None


def store(u, song, points):
    for i, p in enumerate(points):
        u.command(0x0A, word(song), 0, 0x28 + i | p << 8)
    u.command(0x0A, word(song), 0, 0x2E)
    u.slowest = max(getattr(u, "slowest", 0), u.took)
    return state(u)


def same_music(v, disk):
    """every sector of every song is what it was"""
    for chain, data in v.music.values():
        for i in range(0, len(data), 512):
            c = chain[i // (512 * v.spc)]
            if disk.get(v.sector(c) + i % (512 * v.spc) // 512, bytes(512))[:len(data[i:i + 512])] != data[i:i + 512]:
                return False
    return True


POINTS = [[100, 200, NONE, 300, 50, 90], [NONE, 7, NONE, NONE, NONE, NONE], [1, 2, 3, 4, 5, 6]]


def life(*kinds):
    ok = True
    for kind, spc in kinds:
        v = fill(volume(kind, spc))
        c = card(v)
        u = start(c)
        ok &= expect(f"{kind}, clusters of {spc // 2} KB: no folder yet, nothing written", (state(u), c.writes, look(u, 0, 2)), (MISSING, 0, None))
        got, ms = create(u)
        print(f"         created and card loaded again in {ms:.0f} ms, {len(c.written)} sectors written")
        ok &= expect("  created; songs still there", (got, u.command(9, SD), title(u, 5)), (READY, 6, "5 song"))
        ok &= expect("  nothing stored yet", look(u, 1), [NONE] * 6)
        n = len(c.written)
        for i, p in enumerate(POINTS):
            ok &= store(u, i, p) == READY
        ok &= expect("  three songs stored with one sector each", len(c.written) - n, 3)
        ok &= expect("  and read again", [look(u, i) for i in range(4)], POINTS + [[NONE] * 6])
        u = start(card_again(c))
        ok &= expect("  switched off and on", (state(u), [look(u, i) for i in range(4)]), (READY, POINTS + [[NONE] * 6]))
        ok &= store(u, 0, [5] * 6) == READY and store(u, 0, POINTS[2]) == READY and store(u, 1, [NONE] * 6) == READY
        ok &= expect("  changed twice, and erased", (look(u, 0), look(u, 1), look(u, 2)), (POINTS[2], [NONE] * 6, POINTS[2]))
        ok &= expect("  the music is untouched", same_music(v, c.disk), True)
        print(f"         slowest answer {u.slowest:.0f} ms")
        ok &= expect("  every answer within 500 ms", u.slowest < 500, True)
    return ok


def card_again(c):
    """the same card, put in again"""
    d = Card(c.kind, c.sectors, c.disk, ident=c.ident)
    d.writable = True
    return d


def identity():
    """a song is recognised after its tags, name and folder have been changed, and next to a song of the same length"""
    a, b, wave = mp3(300, 192, seed=1), mp3(300, 192, seed=2), mp3(400, vbr=lambda i: (128, 320, 192)[i % 3], seed=3)
    v = volume()
    f = v.folder(v.rootdir, "Old")
    for n, d in (("a.mp3", id3(3000) + a), ("b.mp3", b), ("c.mp3", wave)):
        v.file(f, n, d)
    c = card(v)
    u = start(c)
    ok = expect("created", create(u)[0], READY)
    for i in range(3):
        store(u, i, POINTS[i])
    file = file_of(u, c)
    v = volume("exFAT")                                        # another card with the same songs, and the file copied to it
    f = v.folder(v.rootdir, "New")
    for n, d in (("1 new.mp3", mp3(50, 128, seed=9)), ("2 b.mp3", id3(90000) + b + b"TAG" + bytes(125)), ("3 a.mp3", a), ("4 c.mp3", id3(500) + wave)):
        v.file(f, n, d)
    v.file(v.folder(v.rootdir, "SLDZ1200"), "POINTS.DAT", file)
    u = start(card(v))
    return ok & expect("other names, order, tags and file system", (state(u), [look(u, i) for i in range(4)]), (READY, [[NONE] * 6, POINTS[1], POINTS[0], POINTS[2]]))


def file_of(u, c):
    """contents of POINTS.DAT, found by its blocks"""
    blocks = {}
    for s, d in c.disk.items():
        if d[:4] == b"DZPT":
            blocks[s] = d
    assert blocks
    s = min(blocks)
    number = struct.unpack_from("<I", blocks[s], 12)[0]
    for first in (s - 2 * number, s - 2 * number - 1):
        if all(struct.unpack_from("<I", d, 12)[0] == (k - first) // 2 for k, d in blocks.items()):
            return b"".join(c.disk.get(first + i, bytes(512)) for i in range(SIZE // 512))
    raise AssertionError("blocks at unexpected places")


def full():
    """more songs in a bucket than there is room for, and a file that is not in one piece"""
    v = fill(volume(), 3)
    c = card(v)
    u = start(c)
    create(u)
    store(u, 0, POINTS[0])
    file = bytearray(file_of(u, c))
    at = next(i for i in range(0, SIZE, 512) if file[i:i + 4] == b"DZPT")
    b = bytearray(file[at:at + 512])
    for i in range(1, 7):                                      # six other songs in the same bucket
        b[64 * (i + 1):64 * (i + 1) + 32] = struct.pack("<8I", i, i, *[1000 + i] * 6)
    b[60:64] = crc(b)
    file[at:at + 512] = b
    w = volume("FAT32", 8)
    f = w.folder(w.rootdir, "Set 1")
    w.file(f, "0 song.mp3", v.music["0 song"][1])
    w.file(w.folder(w.rootdir, "SLDZ1200"), "POINTS.DAT", bytes(file), scatter=1)
    d = card(w)
    u = start(d)
    ok = expect("full bucket: the song is found", look(u, 0), POINTS[0])
    ok &= expect("  and can be changed", (store(u, 0, POINTS[2]), look(u, 0)), (READY, POINTS[2]))
    new = [x for x in d.disk.values() if x[:4] == b"DZPT" and struct.unpack_from("<I", x, 8)[0] == 2]
    ok &= expect("  the others are still there", [struct.unpack_from("<8I", new[0], 64 * (i + 1)) for i in range(1, 7)], [(i, i) + (1000 + i,) * 6 for i in range(1, 7)])
    w = volume("FAT32", 8)
    w.file(w.folder(w.rootdir, "Set 1"), "0 song.mp3", v.music["0 song"][1])
    w.file(w.folder(w.rootdir, "SLDZ1200"), "POINTS.DAT", bytes(file), scatter=2)
    u = start(card(w))
    ok &= expect("a file in 512 pieces is not used", state(u), FAILED)
    w = volume("FAT32", 64)
    w.file(w.folder(w.rootdir, "Set 1"), "0 song.mp3", v.music["0 song"][1])
    w.file(w.folder(w.rootdir, "SLDZ1200"), "POINTS.DAT", bytes(file[:1000]))
    u = start(card(w))
    return ok & expect("a file of another size is left alone", (state(u), u.host.card.writes), (FAILED, 0))


def crc(b):
    c = 0xFFFFFFFF
    for i, x in enumerate(b):
        if not 60 <= i < 64:
            c ^= x
            for _ in range(8):
                c = c >> 1 ^ (0xEDB88320 if c & 1 else 0)
    return struct.pack("<I", ~c & 0xFFFFFFFF)


def power(kind, share, shares):
    """the power fails after every single sector that is written while the folder is created. Divided into shares, which can run at the same time"""
    v = fill(volume(kind), 3)
    c = card(v)
    clean = dict(c.disk)
    create(start(c))
    total, bad, states = len(c.written), [], {}
    for k in range(share, total, shares):
        d = Card("sdhc", v.sectors, dict(clean))
        d.writable, d.power_left = True, k
        u = start(d)
        u.command(0x0A, SD, 0, 0x21)
        u.run(ms=1500)
        e = card_again(d)
        u = start(e)                                           # power on again
        s = state(u)
        fine = len(d.written) == k and u.command(9, SD) == 3 and [title(u, i) for i in range(3)] == ["0 song", "1 song", "2 song"] and same_music(v, e.disk) and s in (MISSING, READY, FAILED)
        if fine and s == MISSING:                              # and it can be tried once more
            fine = create(u)[0] in (READY, FAILED) and same_music(v, e.disk)
        if fine and state(u) == READY:
            fine = store(u, 1, POINTS[0]) == READY and look(u, 1) == POINTS[0] and same_music(v, e.disk)
        states[s] = states.get(s, 0) + 1
        if not fine:
            bad.append(k)
    print(f"         afterwards: {states} (1 = can be created, 2 = ready, 4 = cannot be used)")
    return expect(f"{kind}: {total} sectors while creating, power off after {share}, {share + shares}, ... of them. Something lost or damaged after", (bad, sum(states.values()) > 0), ([], True))


def torn():
    """the power fails while points are stored"""
    ok = True
    for kind in ("FAT32", "exFAT"):
        v = fill(volume(kind), 3)
        c = card(v)
        u = start(c)
        create(u)
        for points in (POINTS[0], POINTS[1], POINTS[0]):       # both copies are in use
            store(u, 1, points)
        before = dict(c.disk)
        for part in (0, 12, 62, 70, 90):                       # number, checksum and the points of the newest song are in the first 96 bytes; the rest is empty
            d = Card("sdhc", v.sectors, dict(before))
            d.writable = True
            u = start(d)
            store(u, 1, POINTS[2])
            s = d.written[-1]
            d.disk[s] = d.disk[s][:part] + before.get(s, bytes(512))[part:]
            ok &= expect(f"{kind}, storing breaks off after {part} of 512 bytes: the points from before", look(start(card_again(d)), 1), POINTS[0])
            ok &= expect("  the music", same_music(v, d.disk), True)
    return ok


def refused():
    """nothing is written without the question, on small cards, with the switch at LOCK, or to another card"""
    v = Volume(16, 3850000, 64, card_sectors=3862528)
    fill(v, 2)
    c = card(v, "sd2")
    u = start(c)
    u.command(0x0A, SD, 0, 0x21)
    u.run(ms=3000)
    ok = expect("card of 2 GB: not possible, nothing written", (state(u), c.writes), (NOT_POSSIBLE, 0))
    c = card(fill(volume(), 2))
    c.locked = True
    u = start(c)
    u.command(0x0A, SD, 0, 0x21)
    u.run(ms=3000)
    ok &= expect("switch at LOCK", (state(u), c.writes), (LOCKED, 0))
    c.locked = False
    u = start(card_again(c))
    create(u)
    u.host.card.locked = True
    n = u.host.card.writes
    ok &= expect("  moved there later: storing fails, nothing written", (store(u, 0, POINTS[0]), u.host.card.writes - n), (FAILED, 0))
    a, b = card(fill(volume(), 2), ident=0x11 << 100), card(fill(volume(), 3), ident=0x22 << 90)
    u = start(a)
    u.command(0x0A, SD, 0, 0x21)
    u.host.card = None                                         # pulled out right after YES
    u.run(ms=600)
    u.host.card = b
    u.select_card(20000)
    u.run(ms=3000)
    ok &= expect("exchanged after YES: the other card is not touched", (state(u), a.writes, b.writes), (MISSING, 0, 0))
    u = start(card(fill(volume(), 2)))
    create(u)
    c, n = u.host.card, len(u.host.card.written)
    for i in range(5):                                         # one number is missing
        u.command(0x0A, word(0), 0, 0x28 + i | 5 << 8)
    u.command(0x0A, word(0), 0, 0x2E)
    ok &= expect("an incomplete set is not stored", (len(c.written) - n, look(u, 0)), (0, [NONE] * 6))
    from test_events import symbol
    u.uc.mem_write(u.MSG + 0x100, bytes(512))
    r = u.call(symbol("card_write"), 100000, u.MSG + 0x100, 1)
    ok &= expect("the driver refuses a sector that has not been opened for it", (r, len(c.written) - n), (0xFFFFFFFF, 0))
    return ok


def busy():
    """points are stored while a song of 320 kbps plays"""
    from test_both import RealMD, Sim
    v = volume()
    f = v.folder(v.rootdir, "Set 1")
    for i in range(3):
        v.file(f, f"{i} song.mp3", mp3(700, 320, seed=i))
    c = card(v)
    u = start(c)
    create(u)
    md = RealMD(u)
    s = Sim(md, card_selected=1)
    s.boot()
    ok = expect("SC reports ready to play", s.run(8000, lambda s: s.prop.get(0x400D) == 1), True)
    s.press_play()
    s.run(1500)
    r = random.Random(1)
    for i in range(12):
        s.run(300)
        p = [r.randrange(1000) for _ in range(6)]
        store(u, i % 3, p)
        ok &= look(u, i % 3) == p
    s.run(1500)
    ok &= expect("stored 12 times; one song so far, without a gap", (ok, [(at[1], a, good) for _, at, a, b, good in s.played() if b > a]), (True, [(0, 0, True)]))
    print(f"         slowest answer {max(u.slowest, md.slowest):.0f} ms")
    return ok & expect("times SC ran out of audio", getattr(s, "hold", 0), 0) & (max(u.slowest, md.slowest) < 500)


PARTS = {"life32": lambda: life(("FAT32", 64)), "life32_small": lambda: life(("FAT32", 8)), "life_ex": lambda: life(("exFAT", 64)), "life_ex_large": lambda: life(("exFAT", 256), ("exFAT", 1024)),
         "identity": identity, "full": full, "refused": refused, "busy": busy, "torn": torn}
SHARES = 8
PARTS.update({f"power_{kind}_{i}": lambda kind=kind, i=i: power(kind, i, SHARES) for kind in ("FAT32", "exFAT") for i in range(SHARES)})

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
