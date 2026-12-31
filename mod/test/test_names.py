"""Artist and title on the main screen: MD's reading of the tags, and SC's screen CLASSIC with the answers of the complete MD program. The other screen: test_halo.py.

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
    HALO = False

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


def dots(b, rows, columns=(0, 128)):
    p = b.picture
    return [bytes(p[128 * y + columns[0]:128 * y + columns[1]]) for y in range(*rows)]


def far(b, rows):
    p = b.picture
    return max((((x - 63.5) ** 2 + (y - 63.5) ** 2) ** 0.5 for y in range(*rows) for x in range(128) if p[128 * y + x]), default=0)


def symbols():
    from test_measure import symbols                           # not at the top: that file needs this one
    return symbols()


def row(b, whole=None, part=None, key="", tempo="0.0", jump="", lit=False, auto=False, rec=False):
    """rows 81 to 104 as in the table of docs/backlog.md, F44 to F46, with the fonts and pictures of the original"""
    p = [bytearray(128) for _ in range(128)]

    def put(x, y, rows, v=1):
        for j, r in enumerate(rows):
            for i, d in enumerate(r):
                if d:
                    p[y + j][x + i] = v

    def glyph(font, c):
        w, h, _, _, at = struct.unpack("<4HI", b.uc.mem_read(0x1D0A00 + 20 * font, 12))
        return [[g >> (7 - x) & 1 for x in range(w)] for g in b.uc.mem_read(at + (ord(c) - 32) * h, h)]

    def small(x, y, text):
        for i, c in enumerate(text):
            g = b.call(symbols()["small_glyph"], ord(c))
            put(x + 5 * i, y, [[g >> (27 - 4 * j - k) & 1 for k in range(4)] for j in range(7)])

    def picture(x, y, n):
        w, h, at = struct.unpack("<HHI", b.uc.mem_read(0x235EA4 + 8 * n, 8))
        dots = b.uc.mem_read(at, w * h)
        put(x, y, [[d == 1 for d in dots[w * j:w * j + w]] for j in range(h)])
    put(35, 81, [[int(c) for c in r] for r in ("11001100101", "10101010111", "11001100101", "10101000101", "11001000101")])
    if whole:
        for i, c in enumerate(f"{whole:3d}"):
            if c != " ":
                put(9 + 8 * i + (i == 0 and c == "1"), 82, glyph(15, c))
        if part is not None:
            put(35, 92, [[1, 1]] * 2)
            small(38, 87, f"{part:02d}")
    if key:
        n = len(key)
        put(61 - 3 * n, 82, [[1] * (6 * n + 3)] * 11)
        for i, c in enumerate(key):
            put(62 - 3 * n + 6 * i, 84, glyph(3, c), 0)
    digits, sign = tempo.lstrip("+-"), tempo[0] if tempo[0] in "+-" else ""
    end, places = (82, (83, 94, 102)) if digits[1] == "." and len(digits) == 4 else (90, (91, 102))
    if len(digits) == 4 and digits[2] == ".":
        end, places = (85, (84, 91, 102)) if digits[0] == "1" else (82, (83, 91, 102))
    for x, c in zip(places, digits.replace(".", "")):
        put(x, 82, glyph(15, c))
    put(92 if places[1] == 94 else 100, 92, [[1, 1]] * 2)
    if sign:
        put(end - 6, 82, glyph(15, sign))
    put(110, 82, glyph(13, "%"))
    picture(20, 95, 11 if rec else 19)
    picture(70, 95, 8 if auto else 18)
    if jump:
        small(43 + (23 - 5 * len(jump)) // 2, 96, jump)
        for y in range(95, 104):
            for x in range(43, 65):
                p[y][x] = p[y][x] ^ 1 if lit else p[y][x] | (y in (95, 103) or x in (43, 64))
    return [bytes(r) for r in p[81:105]]


def layout():
    """BPM with two digits, key, tempo, boxes: every value at its place, also right after it has changed"""
    MINOR, CARD = 12, 0x1000000
    b = Screen(track=1, bpm={1: 125, 2: 95, 3: 161}, key={1: 7 + MINOR, 2: 6, 3: 1 + MINOR})

    def player(track, half=0):
        """what the playback task would do; half: as if the unit had measured this song before"""
        b.uc.mem_write(b.at["play_track_id"], struct.pack("<I", CARD | track))
        if half:
            b.uc.mem_write(symbols()["results"], struct.pack("<3I", CARD | track, b.get(3), round(1323000 * 256 / half)))
        b.set(5, track)

    def check(what, **k):
        got = dots(b, (81, 105)) == row(b, **k)
        if not got:
            b.shot("BAD " + what.strip())
        return expect(what, (got, far(b, (81, 105)) < 62.5), (True, True))
    b.set(0x0B, 1)
    b.run(60)
    ok = check("no tempo known: no jump", key="Gm")
    b.set(0x0A, 125)
    b.run(60)
    ok &= check("measured by the original: a whole number", whole=125, key="Gm")
    player(1)
    b.run(700)
    ok &= check("value of the tag: two digits at once", whole=125, part=0, key="Gm", jump="<16>")
    b.set(8, 10350)
    b.run(60)
    ok &= check("  and with the tempo, before anything is measured", whole=129, part=38, key="Abm", tempo="+3.5", jump="<16>")
    b.set(8, 10000)
    b.shot("row 125")
    player(2)
    b.set(0x0A, 95)
    b.run(700)
    ok &= check("below 100, another key", whole=95, part=0, key="F#", jump="<16>")
    player(1, 125.30)
    b.set(0x0A, 125)
    b.run(700)
    ok &= check("measured before: two digits at once", whole=125, part=30, key="Gm", jump="<16>")
    b.shot("row 125.30")
    for percent, whole, part, key, shown in ((10600, 132, 82, "Abm", "+6.0"), (9400, 117, 78, "F#m", "-6.0"), (11600, 145, 35, "Bbm", "+16.0"), (8800, 110, 26, "Fm", "-12.0"), (10005, 125, 36, "Gm", "+0.0")):
        b.set(8, percent)
        b.set(0x0A, round(125 * percent / 10000))
        b.run(60)
        ok &= check(f"tempo {shown}: key and BPM follow", whole=whole, part=part, key=key, tempo=shown, jump="<16>")
    b.set(0x0B, 0)
    b.set(8, 10625)
    b.run(60)
    ok &= check("range 8 %: two digits", whole=133, part=13, key="Abm", tempo="+6.25", jump="<16>")
    b.shot("row +6.25")
    b.set(0x0C, 1)
    b.run(60)
    ok &= check("pitch lock: the key stays", whole=133, part=13, key="Gm", tempo="+6.25", jump="<16>")
    b.set(9, 1)
    b.run(60)
    ok &= check("RESET", whole=125, part=30, key="Gm", tempo="0.00", jump="<16>")
    b.set(0x0B, 3)
    b.set(9, 0)
    b.set(8, 5000)
    b.set(0x0A, 63)
    b.run(60)
    ok &= check("-50 %", whole=62, part=65, key="Gm", tempo="-50.0", jump="<16>")
    b.shot("row -50")
    b.set(0x0C, 0)
    b.set(8, 10000)
    b.set(0x0A, 125)
    b.set(0x1D, 1)
    b.set(0x15, 4)
    b.run(60)
    ok &= check("AUTO CUE on, recording", whole=125, part=30, key="Gm", jump="<16>", auto=True, rec=True)
    b.set(0x1D, 0)
    b.set(0x15, 0)
    b.set(0x23, 1)
    b.run(60)
    ok &= check("a loop runs: no jump, the other boxes stay", whole=125, part=30, key="Gm")
    b.set(0x23, 0)
    b.press(0x100D)
    ok &= check("TRIM + : the box is filled", whole=125, part=30, key="Gm", jump="+16", lit=True)
    b.shot("row jump")
    b.press(0x100E)
    ok &= check("TRIM - ", whole=125, part=30, key="Gm", jump="-16", lit=True)
    b.run(4500)
    ok &= check("  and back", whole=125, part=30, key="Gm", jump="<16>")
    b.press(EXECUTE)
    b.uc.mem_write(b.at["cfg_block"] + 12, struct.pack("<I", (0xFFFFFF1F | 1 << 5) & ~test_browse.CLASSIC))
    b.press(PREVIOUS)
    b.run(700)
    ok &= check("back from another screen, now with 4 beats and the key as 6A", whole=125, part=30, key="6A", jump="<4>")
    b.call(0x927A70)
    b.call(0x9277F0)
    b.run(1000)
    ok &= check("after PLEASE WAIT", whole=125, part=30, key="6A", jump="<4>")
    return ok


def look():
    ok = True
    for i in range(len(SONGS)):
        b, old = Screen(track=i), Screen(track=i, sc=OLD)
        b.run(500)
        b.shot(f"song{i}")
        ok &= expect(f"song {i}: asked once for every part", b.parts, [(i, 1)] + [(i, 2)] * (len(SONGS[i][0]) >= 32) + [(i, 3), (i, 5)])
        old.run(500)
        b.run(1)
        ok &= expect("  CD and SD as in the original, new rows for BPM and tempo", (dots(b, (0, 19)) == dots(old, (0, 19)), dots(b, (81, 105)) == row(b, tempo="0.00")), (True, True))       # range 8 %
        ok &= expect("  CUE BANK two rows higher", dots(b, (105, 113)) == dots(old, (107, 115)), True)
        ok &= expect("  inside the visible circle", (far(b, (19, 44)) < 62.5, far(b, (105, 128)) < 60), (True, True))
        ok &= expect("  artist, title", (any(map(any, dots(b, (20, 31)))), any(map(any, dots(b, (31, 44))))), tuple(bool(t) for t in SONGS[i]))
    b = Screen(track=2)
    b.run(300)
    first, text = dots(b, (31, 44)), []
    for _ in range(400):                                       # one pass takes 30 s: 2 s of rest and 280 dots
        b.run(100)
        text.append(dots(b, (31, 44)))
    ok &= expect("a long title runs and comes back to the beginning", (len(set(map(tuple, text))) > 250, text.count(first) > 25), (True, True))
    ok &= expect("  the title of the original does not appear in the scale", dots(b, (70, 78)) == dots(Screen(track=1), (70, 78)), True)
    return ok


def remain():
    b = Screen(track=1)
    b.run(300)
    a = dots(b, (19, 44))
    b.set(7, 1)
    b.run(300)
    b.shot("remain")
    c = dots(b, (19, 44))
    ok = expect("remaining time: REM beside the artist, title as before", (a[:12] != c[:12], any(any(r[19:33]) for r in c[:12]), a[12:] == c[12:]), (True, True, True))
    b.set(7, 0)
    b.run(300)
    ok &= expect("and back", dots(b, (19, 44)) == a, True)
    return ok


def changes():
    ok = True
    b = Screen(track=1)
    b.run(300)
    b.parts.clear()
    n = len(b.pictures)
    b.set(5, 2)
    b.set(6, 0)
    b.run(60)
    ok &= expect("next song: the old names are gone at once", any(map(any, dots(b, (19, 44)))), False)
    b.run(600)
    ok &= expect("  new ones asked for", b.parts, [(2, 1), (2, 3), (2, 5)])
    seen = {bytes(p[128 * 19:128 * 44]) for _, p in b.pictures[n:]}
    ok &= expect("  shown in between: nothing but the empty rows and the new names", len(seen), 2)
    b.parts.clear()
    for t in (3, 4, 5, 1, 2, 3, 4):                            # key held
        b.set(5, t)
        b.run(100)
    b.run(500)
    ok &= expect("quick changes: only the last song is asked for", b.parts, [(4, 1), (4, 3), (4, 5)])
    before = dots(b, (0, 128))
    b.call(0x927A70)                                           # pad memory is moved: PLEASE WAIT, then the main screen is drawn again
    ok &= expect("PLEASE WAIT: names stay", (dots(b, (19, 43)) == before[19:43], dots(b, (43, 70)) != before[43:70]), (True, True))
    old = Screen(track=4, sc=OLD)
    old.call(0x927A70)
    ok &= expect("  message as in the original", dots(b, (43, 70)) == dots(old, (43, 70)), True)
    b.call(0x9277F0)
    b.run(1000)
    ok &= expect("  and afterwards", (dots(b, (0, 44)) == before[:44], dots(b, (69, 128)) == before[69:]), (True, True))
    b.press(EXECUTE)
    b.shot("browser")
    ok &= expect("browser", b.screen, BROWSER)
    before = dots(Screen(track=4), (19, 44))
    b.press(PREVIOUS)
    b.run(300)
    ok &= expect("back from the browser: names are there again", (b.screen, dots(b, (19, 44)) == before), (MAIN, True))
    b.set(0x400B, 0)
    b.set(2, 0xFFFFFFFF)
    b.set(0x4010, 0)
    b.run(300)
    b.shot("nocard")
    ok &= expect("card removed: no names, no number", (any(map(any, dots(b, (19, 43)))), any(map(any, dots(b, (114, 123))))), (False, False))
    old.set(0x400B, 0)
    old.set(2, 0xFFFFFFFF)
    old.set(0x4010, 0)
    old.run(300)
    ok &= expect("  NO SD CARD as in the original", dots(b, (43, 70)) == dots(old, (43, 70)), True)
    b.songs = [("New", "Card")] * 6
    b.set(0x4010, 1)
    b.set(2, 1)
    b.set(0x400B, 1)
    b.set(5, 4)
    b.run(1000)
    ok &= expect("another card, same number of the song: new names", dots(b, (19, 44)) not in (before, [bytes(128)] * 25), True)
    big = Screen([("A", f"Song {i}") for i in range(999)], track=998)
    big.run(300)
    big.shot("999")
    ok &= expect("999 songs: number inside the circle", 0 < far(big, (114, 124)) < 61, True)
    for track, name in ((4994, "4995"), (999, "1000 of 4995"), (5, "6 of 4995")):
        big = Screen([("A", f"Song {i}") for i in range(4995)], track=track)
        big.run(400)
        big.shot(name)
        ok &= expect(f"song {name}: names of the right song, number inside the circle", (big.parts[0], 0 < far(big, (113, 124)) < 61), ((track, 1), True))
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


# ---- the time box as progress bar

LENGTH = 75 * 375                                              # of the song, see Browser
DIGITS = ("010110010010111", "110001010100111", "110001010001110", "101101111001001")


def column(frame, length=LENGTH):
    return min(frame * 116 // length, 115)


def drained(old, frame, length=LENGTH):
    """rows 43 to 69 of the original, with the part that has been played inverted"""
    rows = [bytearray(r) for r in dots(old, (43, 70))]
    for y in range(45, 68):
        for x in range(6, 6 + column(frame, length)):
            rows[y - 43][x] ^= 1
    return [bytes(r) for r in rows]


def marks(pads=(), loop=None, length=LENGTH):
    """rows 69 to 80 as they should look. pads = [(number, frame)], loop = (first frame, last frame)"""
    rows, following = [bytearray(128) for _ in range(12)], 0
    for x in range(column(loop[0], length), column(loop[1], length) + 1) if loop else ():
        rows[1][6 + x] = rows[2][6 + x] = 1
    for x, n in sorted((column(f, length), n) for n, f in pads):
        rows[1][6 + x] = rows[2][6 + x] = 1
        if x >= following:
            following = x + 4
            for i, dot in enumerate(DIGITS[n - 1]):
                rows[4 + i // 3][5 + x + i % 3] |= dot == "1"
    return [bytes(r) for r in rows]


def set_point(b, first, track, frame):
    for i, v in enumerate((0, track, frame)):
        b.set(first + i, v)


def pair(**k):
    return Screen(track=1, **k), Screen(track=1, sc=OLD, **k)


def disc(medium):
    both = pair(medium=medium)
    for b in both:
        b.set(0x12, 0)
        b.set(0x400F, 1)
        b.run(3000)
        b.set(0x3001, MAIN)
        b.run(300)
    return both


def box():
    ok = True
    for what, (b, old) in (("card", pair()), ("audio CD", disc(0))):
        def both(ms, units=(b, old)):
            for x in units:                                    # in step, or the digits flash at different times
                x.run(ms)
        for x in (b, old):
            x.run(300)
        ok &= expect(f"{what}: numbers are shown", (b.screen, any(map(any, dots(old, (45, 46))))), (MAIN, True))
        good = []
        for frame in (0, 75 * 3, 75 * 73, 75 * 200, 75 * 100, 75 * 2, 75 * 344):                    # also backwards
            for x in (b, old):
                x.set(6, frame)
                x.run(150)
            good.append((dots(b, (43, 70)) == drained(old, frame), dots(b, (69, 81)) == marks()))
        ok &= expect("  drained up to the position, no scale below", good, [(True, True)] * 7)
        b.shot("box " + what)
        for x in (b, old):
            x.set(7, 1)
            x.run(300)
        ok &= expect("  remaining time: the same way", dots(b, (43, 70)) == drained(old, 75 * 344), True)
        for x in (b, old):
            x.set(6, 75 * 350)
        seen, same = [], True
        for _ in range(40):                                    # the digits flash
            for x in (b, old):
                x.run(48)
            seen.append(dots(b, (43, 70)))
            same &= seen[-1] == drained(old, 75 * 350)
        ok &= expect("  last 30 s: flashes like the original", (same, len(set(map(tuple, seen))) > 1), (True, True))
        for x in (b, old):
            x.set(7, 0)
            x.set(6, 75 * 150)
        pads = [(1, 75 * 20), (2, 75 * 30), (3, 75 * 180), (4, LENGTH - 1)]
        for n, frame in pads:
            set_point(b, 0x28 + 3 * n, 1, frame)
        both(200)
        ok &= expect("  four cue pads; 1 and 2 are too close for two numbers", dots(b, (69, 81)) == marks(pads), True)
        set_point(b, 0x24, 1, 75 * 200)
        both(100)
        ok &= expect("  loop without an end: nothing", dots(b, (69, 81)) == marks(pads), True)
        set_point(b, 0x27, 1, 75 * 260)
        both(200)
        ok &= expect("  loop", dots(b, (69, 81)) == marks(pads, (75 * 200, 75 * 260)), True)
        b.shot("marks " + what)
        set_point(b, 0x2B, 2, 75 * 20)                          # pad 1 belongs to another song now
        b.set(0x30, 0xFFFFFF)                                  # pad 2 is erased
        both(200)
        ok &= expect("  only points of this song", dots(b, (69, 81)) == marks(pads[2:], (75 * 200, 75 * 260)), True)
        ok &= expect("  inside the visible circle", far(b, (69, 81)) < 62.5, True)
        for x in (b, old):
            x.set(5, 2)
            x.set(0x58, 75 * 60)
            x.set(6, 75 * 15)
            x.run(1000)
        ok &= expect("  next song: its own points and length", (dots(b, (43, 70)) == drained(old, 75 * 15, 75 * 60), dots(b, (69, 81)) == marks([(1, 75 * 20)], length=75 * 60)), (True, True))
        for x in (b, old):
            x.call(0x927A70)
        ok &= expect("  PLEASE WAIT as in the original", dots(b, (43, 70)) == dots(old, (43, 70)), True)
        for x in (b, old):
            x.call(0x9277F0)
            x.run(1000)
        ok &= expect("  and afterwards", (dots(b, (43, 70)) == drained(old, 75 * 15, 75 * 60), dots(b, (69, 81)) == marks([(1, 75 * 20)], length=75 * 60)), (True, True))
    b, old = pair()
    set_point(b, 0x2B, 1, 0)
    set_point(b, 0x2E, 1, LENGTH - 1)
    for x in (b, old):
        x.run(300)
        x.set(0x400B, 0)
        x.set(2, 0xFFFFFFFF)
        x.set(0x4010, 0)
        x.run(500)
    ok &= expect("card removed: message as in the original, no marks left", dots(b, (43, 81)) == dots(old, (43, 81)), True)
    b, old = disc(2)
    ok &= expect("MP3 disc: as in the original", dots(b, (0, 105)) == dots(old, (0, 105)), True)
    return ok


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
    ok &= expect("titles not known: nothing drawn", any(map(any, dots(b, (19, 44)))), False)
    b = Screen(track=1, ask=lambda code, a: b"Title".ljust(32, b"\0") if code == 0x0A else 0)
    b.run(500)
    ok &= expect("an older MD program: only the title", (any(map(any, dots(b, (20, 31)))), any(map(any, dots(b, (31, 44))))), (False, True))
    return ok


def cd():
    """CD selected: as in the original, except for CUE BANK"""
    ok = True
    for what, medium in (("audio CD", 0), ("MP3 disc", 2)):
        pictures = []
        for sc in (NEW, OLD):
            b = Screen(track=1, medium=medium, sc=sc)
            b.set(0x12, 0)
            b.set(0x400F, 1)
            b.run(3000)
            b.set(0x3001, MAIN)                                # NOW LOADING would stay, because no disc answers here
            b.run(300)
            for i in (5, 7, 0x1D):
                b.set(i, 1 if i != 5 else 3)
                b.set(0x3001, MAIN)
                b.run(700)
            pictures.append(b)
        b, old = pictures
        b.shot("disc" + str(medium))
        ok &= expect(f"{what}: main screen with the word TRACK", (b.screen, old.screen, any(any(r[15:46]) for r in dots(b, (29, 36)))), (MAIN, MAIN, True))
        ok &= expect("  picture above CUE BANK, for the audio CD without time box and scale", [dots(b, r) == dots(old, r) for r in (((0, 43), (81, 105)) if medium == 0 else ((0, 105),))],
                     [True, True] if medium == 0 else [True])
        ok &= expect("  CUE BANK two rows higher, nothing below", (dots(b, (105, 114)) == dots(old, (107, 116)), any(map(any, dots(b, (114, 128))))), (True, False))
        b.set(2, 1)
        b.set(0x12, 1)
        b.set(0x3001, MAIN)
        b.run(1500)
        ok &= expect("  PLAY SELECT to the card: names and small number", (any(map(any, dots(b, (31, 44)))), any(map(any, dots(b, (114, 123))))), (True, True))
        b.set(7, 0)
        b.set(0x12, 0)
        b.set(2, medium)
        b.set(0x3001, MAIN)
        old.set(7, 0)
        b.run(1500)
        old.run(1500)
        ok &= expect("  and back: TRACK and its number again", (dots(b, (19, 44)) == dots(old, (19, 44)), any(map(any, dots(b, (114, 128))))), (True, False))
    return ok


def surroundings():
    """memory, stack and time"""
    b = Screen(track=2)
    allowed = [(0x4000, 0x3C00), (b.at["lcd_bmp_file"], 2110), (b.at["lcd_base_layer"], 0x4000), (0x17C0000 - 0x2000, 0x2000), (0x18D4B40, 0x28000)]
    wrong, count = set(), [0]

    def written(uc, access, address, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if (0x2811E0 <= pc < 0x290000 or 0x4000 <= pc < 0x7C00) and (address % size or not any(start <= address and address + size <= start + n for start, n in allowed)):
            wrong.add((hex(pc), hex(address)))
    b.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    b.lowest = 0x17C0000
    for angle in range(4):
        b.set(0x0E, angle)
        for t in (3, 5, 2):
            b.set(5, t)
            b.run(4000)
        b.shot(f"angle{angle}")
        b.set(7, angle & 1)
    ok = expect("writes outside its own memory, the picture and the stack", wrong, set())
    print(f"         {0x17C0000 - b.lowest} bytes of the stack used")
    ok &= expect("less than 2 KB of the stack used (8 KB are there)", b.lowest > 0x17C0000 - 2048, True)
    b.uc.hook_add(UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1), begin=0x281000, end=0x28FFFF)
    most = 0
    for _ in range(600):
        count[0] = 0
        b.run(6)
        most = max(most, count[0])
    print(f"         {most} instructions in flash in one pass at most")
    return ok & expect("one pass is short, because keys and platter wait for it", most < 60000, True)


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
        b.run(400)
        want.run(400)
        ok &= expect(f"{artist} / {title}", dots(b, (19, 44)) == dots(want, (19, 44)), True)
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


PARTS = dict(tags=tags, bpm=bpm, layout=layout, beats=beats, counting=counting, look=look, remain=remain, changes=changes, box=box, silent=silent, cd=cd, surroundings=surroundings, together=together, playing=playing)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        test_browse.FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
