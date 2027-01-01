"""Artist, title, BPM and key from the tags: how MD reads them, and how SC asks for them. What the main screens make of them: test_halo.py.

    python test_names.py [part ...] [--save FOLDER]        --save: writes the pictures as PNG files (needs the package pillow)
"""
import os
import struct
import sys

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP

import test_browse
from fatimage import Volume
from mdsim import Unit
from sdmodel import Card
from test_both import RealMD, Sim
from test_browse import BROWSER, EXECUTE, MAIN, OUT, PREVIOUS, STOCK, Browser, song
from test_card import IMAGE, SD, expect, mp3
from test_events import FastDecoder

NEW, OLD = os.path.join(OUT, "DZ12SC.DAT"), os.path.join(STOCK, "DZ12SC.DAT")


# ---- tags

def size7(n):
    return bytes(n >> 7 * i & 127 for i in (3, 2, 1, 0))


def frame(name, data, version=3, flags=b"\0\0", size=None):
    if version == 2:
        return name + len(data).to_bytes(3, "big") + data
    return name + (size or (size7(len(data)) if version == 4 else struct.pack(">I", len(data)))) + flags + data


def tag(*frames, version=3, flags=0, pad=100):
    body = b"".join(frames)
    if flags & 0x80:
        body = body.replace(b"\xFF\x00", b"\xFF\x00\x00").replace(b"\xFF\xFE", b"\xFF\x00\xFE").replace(b"\xFF\xFB", b"\xFF\x00\xFB")
    body += bytes(pad)
    return b"ID3" + bytes([version, 0, flags]) + size7(len(body)) + body


def v1(title, artist):
    return b"TAG" + title.encode("latin-1")[:30].ljust(30, b"\0") + artist.encode("latin-1")[:30].ljust(30, b"\0") + bytes(65)


def utf16(s):
    return b"\1\xFF\xFE" + s.encode("utf-16-le")


PICTURE = frame(b"APIC", b"\0image/jpeg\0\3\0" + b"\xFF\xD8\xFF\x00" * 15000)
LONG = "The Very Long Name Orchestra of the Northern Harbour Lights"
# name of the file, tag in front, tag behind, artist, title
FILES = [
    ("01 a", tag(frame(b"TIT2", b"\0Second Floor"), frame(b"TPE1", b"\0Harbour Lights")), b"", "Harbour Lights", "Second Floor"),
    ("02 b", tag(frame(b"TPE1", utf16("Bj\u00f6rk & Sigur R\u00f3s")), frame(b"TIT2", utf16("\u017bycie \u2013 \u201cLive\u201d"))), b"", "Bjork & Sigur Ros", 'Zycie - "Live"'),
    ("03 c", tag(frame(b"TPE1", b"\3" + "Ann\0Bo\u00eb".encode(), 4), frame(b"TIT2", b"\3" + "D\u00e9j\u00e0 vu".encode(), 4), version=4), b"", "Ann, Boe", "Deja vu"),
    ("04 d", tag(frame(b"TP1", b"\0Old Program", 2), frame(b"TT2", b"\0Short Names", 2), version=2), b"", "Old Program", "Short Names"),
    ("05 e", tag(PICTURE, frame(b"TPE1", b"\0Behind"), frame(b"TIT2", b"\0The Picture")), b"", "Behind", "The Picture"),
    ("06 f", tag(frame(b"TPE1", utf16("Un\u00ffsync")), frame(b"TIT2", utf16("Every FF")), flags=0x80), b"", "Unysync", "Every FF"),
    ("07 g", b"", v1("Only the old tag", "Somebody"), "Somebody", "Only the old tag"),
    ("08 Harbour Lights - Late Train Home (Extended Mix)", b"", b"", "Harbour Lights", "Late Train Home (Extended Mix)"),
    ("09 - Harbour Lights - Deep End - Remix", b"", b"", "Harbour Lights", "Deep End - Remix"),
    ("10. Harbour_Lights_-_Under_Lines", b"", b"", "", "Harbour_Lights_-_Under_Lines"),       # contains a space, so _ is taken as it is
    ("11 no dash-here", b"", b"", "", "no dash-here"),                                         # 11 follows 10
    ("13 Ghosts - Not a Number", b"", b"", "13 Ghosts", "Not a Number"),                       # there is no 12
    ("50 Cent - Number", b"", b"", "50 Cent", "Number"),
    ("Name - Of File", tag(frame(b"TPE1", b"\0Tag Artist")), b"", "Tag Artist", "Of File"),
    ("Name - Of File 2", tag(frame(b"TIT2", b"\0Tag Title")), b"", "Name", "Tag Title"),
    ("Name - Of File 3", tag(frame(b"TIT2", utf16("\u6771\u4eac")), frame(b"TPE1", b"\0  ")), b"", "Name", "Of File 3"),
    ("n long", tag(frame(b"TIT2", b"\0" + b"T" * 32), frame(b"TPE1", b"\0" + LONG.encode() + b" and Friends")), b"", (LONG + " and Friends")[:64].strip(), "T" * 32),
    ("o itunes", tag(frame(b"TPE1", b"\0" + b"A" * 199, 4, size=struct.pack(">I", 200)), frame(b"TIT2", b"\0Eight Bits", 4), version=4), b"", "A" * 64, "Eight Bits"),
    ("p broken", tag(frame(b"TPE1", b"\0Cut", 3, size=b"\x7F\xFF\xFF\xFF")), b"", "", "p broken"),
    ("q extra", tag(b"\0\0\0\6\0\0\0\0\0\0", frame(b"TIT2", b"\0Header"), frame(b"TPE1", b"\0More"), flags=0x40), b"", "More", "Header"),
    ("r_-_under_lines", b"", b"", "r", "under lines"),
    ("s packed - Yes", tag(frame(b"TPE1", b"\0xxx", 3, b"\0\x80")), b"", "s packed", "Yes"),
]


# TBPM or TBP in the tag, answer of MD
BPM = [(frame(b"TBPM", b"\0" + b"128"), b"BPM:128"), (frame(b"TBPM", b"\0" + b"95"), b"BPM:095"), (frame(b"TBPM", utf16("127.95")), b"BPM:128"), (frame(b"TBPM", b"\3" + b"174,49", 4), b"BPM:174"),
       (frame(b"TBP", b"\0" + b"140", 2), b"BPM:140"), (frame(b"TBPM", b"\0" + b"0"), b""), (frame(b"TBPM", b"\0" + b"fast"), b""), (frame(b"TBPM", b"\0" + b"12800"), b""), (b"", b""),
       (PICTURE + frame(b"TBPM", b"\0" + b" 133 "), b"BPM:133"), (frame(b"TBPM", b"\0" + b"126") + frame(b"TKEY", b"\0" + b"Gm"), b"BPM:126 KEY:19"),
       (frame(b"TKEY", utf16("F#")) + frame(b"TBPM", utf16("99")), b"BPM:099 KEY:06"), (frame(b"TKEY", b"\0" + b"8A"), b"BPM:000 KEY:21"), (frame(b"TKEY", b"\3" + b"D#m", 4), b"BPM:000 KEY:15"),
       (frame(b"TBP", b"\0" + b"128", 2) + frame(b"TKE", b"\0" + b"Dbm", 2), b"BPM:128 KEY:13"), (frame(b"TKEY", b"\0" + b"Bb") + frame(b"TBPM", b"\0" + b"140"), b"BPM:140 KEY:10"),
       (frame(b"TBPM", b"\0" + b"125") + frame(b"TKEY", b"\0" + b"All"), b"BPM:125"), (frame(b"TKEY", b"\0" + b"12B - Energy 6"), b"BPM:000 KEY:04")]


def bpm():
    """beats per minute from the tag, in front of and behind artist and title"""
    ok, names = True, (frame(b"TIT2", b"\0Title"), frame(b"TPE1", b"\0Artist"))
    files = []
    for i, (f, _) in enumerate(BPM):
        version = 2 if f[:4] == b"TBP\0" else 4 if f[10:11] == b"\3" else 3
        own = (frame(b"TT2", b"\0Title", 2), frame(b"TP1", b"\0Artist", 2)) if version == 2 else names
        files.append((f"{i:02d}", tag(*((f,) + own if i & 1 else own + (f,)), version=version), b""))
    u = unit(files)
    slowest = 0
    for i, (_, want) in enumerate(BPM):
        t = u.t
        ok &= expect(f"tag {i}", (u.command(0x0A, SD | i, 0, 5).rstrip(b"\0"), answer(u, i, 1), answer(u, i, 0)), (want, "Artist", "Title"))
        slowest = max(slowest, (u.t - t) / 1000)
    print(f"         three questions take {slowest:.0f} ms at most")
    return ok & expect("fast enough", slowest < 300, True)


def answer(u, track, artist):
    first, second = (u.command(0x0A, SD | track, 0, c) for c in ((1, 2) if artist else (3, 4)))
    return (first + second if len(first.rstrip(b"\0")) == 32 else first).rstrip(b"\0").decode("ascii")


def unit(files, frames=30):
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    f = v.folder(v.rootdir, "Set 1")
    for i, (name, front, back, *_) in enumerate(files):
        v.file(f, name + ".mp3", mp3(frames, 128, tag=front, end=back, seed=i))
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    u.select_card()
    return u


def tags():
    files = sorted(FILES, key=lambda f: f[0].lower())
    u = unit(files)
    ok = expect("songs", u.command(9, SD), len(files))
    slowest = 0
    for i, f in enumerate(files):
        t = u.t
        got = answer(u, i, 1), answer(u, i, 0)
        slowest = max(slowest, (u.t - t) / 1000)
        ok &= expect(f"{f[0]!r}", got, (f[3], f[4]))
        ok &= u.command(0x0A, SD | i).rstrip(b"\0").decode() == f[0][:32]                        # the question of the original
        ok &= u.command(0x0B, SD | i) == 30 * 1152 // 588                                        # length: the reader is shared
    print(f"         four questions take {slowest:.0f} ms at most")
    ok &= expect("fast enough (limit 500 ms for one)", slowest < 300, True)
    ok &= expect("no such song", u.command(0x0A, SD | 0xFFE, 0, 1)[:1], b"\xFF")
    return ok


def counting():
    """a file whose frames have to be counted for a while, with questions about another one in between"""
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    f = v.folder(v.rootdir, "Set 1")
    v.file(f, "a.mp3", mp3(10, 128))
    v.file(f, "b - c.mp3", mp3(9000, vbr=lambda i: (128, 320, 192, 224)[i % 4]))
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    u.select_card()
    n = calls = 0
    while not n and calls < 100:
        n, calls = u.command(0x0B, SD | 1), calls + 1
        ok = answer(u, 0, 0) == "a" and answer(u, 1, 1) == "b"
    print(f"         {calls} questions until the length was known")
    return expect("length is right, names too", (n, ok, calls > 1), (9000 * 1152 // 588, True, True))


# ---- the screen

SONGS = [("", ""), ("Harbour Lights", "Second Floor"), ("Harbour Lights", "Late Train Home (Extended Mix)"), (LONG, "Q"), ("", "No Artist"), ("Gypsy, Jr. & Co", "(What) a {Day}; Yes, @ 100%")]


class Screen(Browser):
    def __init__(self, songs=SONGS, bpm=(), key=(), **k):
        self.songs, self.parts, self.bpm, self.key = songs, [], dict(bpm), dict(key)      # {track: value}; key: number as in tags.c
        super().__init__([t for _, t in songs], **k)

    def answer(self, code, a):
        if code == 0x0A and self.part == 6:
            return bytes(32)                                   # output.c: which kind of card is this?
        if code == 0x0A and self.part and self.part & 0xFF < 0x20:
            self.parts.append((song(a), self.part))
            if self.part == 5:
                value = b"BPM:%03d" % self.bpm.get(song(a), 0) + (b" KEY:%02d" % self.key[song(a)] if song(a) in self.key else b"")
                return (value if song(a) in self.bpm or song(a) in self.key else b"").ljust(32, b"\0")
            text = self.songs[song(a)][self.part > 2].encode()
            return text[0 if self.part & 1 else 32:][:32].ljust(32, b"\0")
        return super().answer(code, a)


def far(b, rows):
    p = b.picture
    return max((((x - 63.5) ** 2 + (y - 63.5) ** 2) ** 0.5 for y in range(*rows) for x in range(128) if p[128 * y + x]), default=0)


def layer(b):
    """the visible picture before it is turned"""
    return bytes(b.uc.mem_read(b.at["lcd_base_layer"], 0x4000))


def rows(b, y, end):
    """inside of the ring"""
    return bytes(layer(b)[128 * j + x] for j in range(y, end) for x in range(128) if (x - 63.5) ** 2 + (j - 63.5) ** 2 < 47.5 ** 2)


def symbols():
    from test_measure import symbols                           # not at the top: that file needs this one
    return symbols()


def questions():
    """which questions SC asks MD, and when"""
    ok = True
    for i in range(len(SONGS)):
        b = Screen(track=i)
        b.run(500)
        b.shot(f"song{i}")
        ok &= expect(f"song {i}: asked once for every part", b.parts, [(i, 1)] + [(i, 2)] * (len(SONGS[i][0]) >= 32) + [(i, 3), (i, 5)])
    names = lambda b: rows(b, 28, 51)                          # without the ring, which shows the place in the song
    b = Screen(track=1)
    b.run(700)
    old = names(b)
    b.parts.clear()
    n = len(b.pictures)
    b.set(5, 2)
    b.set(6, 0)
    b.run(1200)
    ok &= expect("next song: new names are asked for", b.parts, [(2, 1), (2, 3), (2, 5)])
    want = Screen(track=2)
    want.run(700)
    ok &= expect("  and shown", (names(b) == names(want), names(b) != old), (True, True))
    b.parts.clear()
    for t in (3, 4, 5, 1, 2, 3, 4):                            # key held
        b.set(5, t)
        b.run(100)
    b.run(900)
    ok &= expect("quick changes: only the last song is asked for", b.parts, [(4, 1), (4, 3), (4, 5)])
    before = names(b)
    b.press(EXECUTE)
    b.shot("browser")
    ok &= expect("browser", b.screen, BROWSER)
    b.press(PREVIOUS)
    b.run(900)
    ok &= expect("back from the browser: names are there again", (b.screen, names(b) == before), (MAIN, True))
    b.set(0x400B, 0)
    b.set(2, 0xFFFFFFFF)
    b.set(0x4010, 0)
    b.run(600)
    b.songs = [("New", "Card")] * 6
    b.set(0x4010, 1)
    b.set(2, 1)
    b.set(0x400B, 1)
    b.set(5, 4)
    b.run(1500)
    ok &= expect("another card, same number of the song: new names", names(b) != before, True)
    for track, name in ((4994, "4995"), (999, "1000 of 4995"), (5, "6 of 4995")):
        big = Screen([("A", f"Song {i}") for i in range(4995)], track=track)
        big.run(600)
        ok &= expect(f"song {name}: names of the right song", big.parts[0], (track, 1))
    return ok


def beats():
    """the value of the tag instead of the one that SC measures (property 0A), with the tempo, and only for the song it belongs to"""
    def measured(b, v):
        b.uc.mem_write(b.at["bpm_current"], struct.pack("<H", v))

    def shown(b):
        b.call(b.at["play_get_bpm"])                           # the detector itself stays as it is
        return b.call(b.hook)

    b, old = Screen(track=1, bpm={1: 128, 2: 170}), Screen(track=1, sc=OLD)
    b.hook, old.hook = (struct.unpack("<I", bytes(x.uc.mem_read(0x907BE0, 4)))[0] for x in (b, old))
    for x in (b, old):
        measured(x, 64)
        x.run(600)
    ok = expect("function that gives the value: new, as in the original", (b.hook >= 0x2811E0, old.hook == b.at["play_get_bpm"]), (True, True))
    ok &= expect("tag 128, measured 64", (shown(b), shown(old)), (128, 64))
    for tempo, want in ((10000, 128), (11600, 148), (8400, 108)):              # the piece of play_publish_state (00906c44) that asks for it and corrects it by the tempo
        b.set(8, tempo)
        b.uc.reg_write(UC_ARM_REG_SP, 0x17BF000)
        b.uc.emu_start(0x9072C0, 0x907324)
        ok &= expect(f"  shown with tempo {tempo / 100 - 100:+.0f} %", b.get(0x0A), want)
    b.set(8, 10000)
    b.set(5, 2)
    ok &= expect("next song, not asked for yet: the measured value", shown(b), 64)
    b.run(700)
    ok &= expect("  then its own, which the original cannot show", shown(b), 170)
    b.set(5, 3)
    b.run(700)
    ok &= expect("a song without a value in the tag", shown(b), 64)
    b.set(5, 1)
    b.run(700)
    b.press(EXECUTE)
    ok &= expect("in the browser: same song, same value", (b.screen, shown(b)), (BROWSER, 128))
    b.set(5, 2)
    ok &= expect("  next song: measured", shown(b), 64)
    b.set(5, 1)
    for what, p, v, back in (("another card", 3, 0x9999, 0x1234), ("CD", 2, 0, 1)):
        b.set(p, v)
        ok &= expect(f"  {what}: measured", shown(b), 64)
        b.set(p, back)
    b.press(PREVIOUS)
    b.run(700)
    b.set(0x0A, 128)
    b.run(200)
    b.shot("bpm")
    return ok


def set_point(b, first, track, frame):
    for i, v in enumerate((0, track, frame)):
        b.set(first + i, v)


def silent():
    b = Screen(track=1)
    b.ask = lambda code, a: None
    asked = []
    b.ask = lambda code, a: asked.append(b.part) if code == 0x0A else 0
    b.set(5, 2)
    b.run(20000)
    ok = expect("MD does not answer: the five attempts of the original, then no more", ([p for p in asked if p], b.screen), ([1] * 5, MAIN))
    b = Screen(track=1, ask=lambda code, a: b"\xFF" * 32 if code == 0x0A else 0)
    b.run(10000)
    ok &= expect("titles not known: nothing drawn", any(rows(b, 28, 51)), False)
    b = Screen(track=1, ask=lambda code, a: b"Title".ljust(32, b"\0") if code == 0x0A else 0)
    b.run(500)
    ok &= expect("an older MD program: only the title", (any(rows(b, 28, 35)), any(rows(b, 35, 46))), (False, True))        # without an artist, a short title begins in row 35
    return ok


def together():
    """SC's screen with the answers of MD's complete program"""
    files = [(LONG[:20] + " - From the Name", b"", b"", "", ""), ("b", FILES[0][1], b"", "", "")]
    u = unit(sorted(files))
    parts = []

    class Real(Screen):
        def answer(self, code, a):
            if code == 0x0A and self.part & 0xFF >= 0x20:
                return self.storage(0, 0, 0)
            if code == 0x0A:
                parts.append(self.part)
                return u.command(code, a, 0, self.part).ljust(32, b"\0")
            return 0
    ok = True
    for track, (artist, title) in enumerate([("Harbour Lights", "Second Floor"), (LONG[:20], "From the Name")]):
        b = Real([("", "")] * 2, track=track)
        want = Screen([(artist, title)] * 2, track=track)
        b.run(700)
        want.run(700)
        ok &= expect(f"{artist} / {title}", rows(b, 28, 51) == rows(want, 28, 51), True)
    return ok & expect("questions with the new argument", {1, 3} <= set(parts), True)


def playing():
    """tags are read while a song of 320 kbps plays: the audio must not stop"""
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    f = v.folder(v.rootdir, "Set 1")
    big = tag(PICTURE, PICTURE, frame(b"TPE1", b"\0Behind"), frame(b"TIT2", b"\0Two Pictures"))
    slow = tag(PICTURE, frame(b"TPE1", b"\0Too Far"), flags=0x80)
    for i in range(12):
        v.file(f, f"{i:02d} x - y.mp3", mp3(700 if i == 0 else 60, 320, tag=slow if i % 3 == 2 else big, seed=i))
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    md = RealMD(u)
    s = Sim(md, card_selected=1)
    s.boot()
    ok = expect("SC reports ready to play", s.run(8000, lambda s: s.prop.get(0x400D) == 1), True)
    s.press_play()
    s.run(2000)
    got = []
    for i in range(12):
        s.run(150)
        got.append([])
        for part in (1, 3):
            t = u.t
            got[-1].append(u.command(0x0A, SD | i, 0, part).rstrip(b"\0").decode())
            md.slowest = max(md.slowest, (u.t - t) / 1000)
    ok &= expect("names", got, [["x", "y"] if i % 3 == 2 else ["Behind", "Two Pictures"] for i in range(12)])
    s.run(2000)
    ok &= expect("one song so far, without a gap", [(at[1], a, good) for _, at, a, b, good in s.played() if b > a], [(0, 0, True)])
    ok &= expect("times SC ran out of audio", getattr(s, "hold", 0), 0)
    print(f"         slowest answer to a command: {md.slowest:.0f} ms (limit 500)")
    return ok & (md.slowest < 400)


PARTS = dict(tags=tags, bpm=bpm, beats=beats, counting=counting, questions=questions, silent=silent, together=together, playing=playing)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        test_browse.FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
