"""The main screens HALO, LABEL, STICKER, LOW HORIZON and SKYLINE: SC's complete screens with the original main screen running underneath. Every picture is compared, dot by dot, with the one that picture() below calculates
from the description in docs/modifying.md.

    python test_halo.py [part ...] [--save FOLDER]        --save: writes the pictures as PNG files (needs the package pillow)
"""
import math
import os
import struct
import sys

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

import test_browse
import test_names
from scscreen import save
from test_browse import EXECUTE, MAIN, PREVIOUS
from test_card import expect
from test_measure import symbols
from test_names import LONG, OLD, set_point

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", *p) for p in ((), ("..", "analysis", "emulators"))]
import make_halo  # noqa: E402
import sc_unit  # noqa: E402
from sc_unit import MD, Medium, Unit  # noqa: E402

LAYER, MINOR, CARD, LENGTH = 0x18B6810, 12, 0x1000000, 75 * 375
STEPS = 256, 256, 256, 164, 256                                # how finely the place in the song is shown
LETTERS = make_halo.letters()
FACE_NAMES = "halo", "label", "sticker", "low", "skyline"
TRIM_PLUS, TRIM_MINUS = 0x100D, 0x100E
HALO, LABEL, STICKER, LOW, SKYLINE = FACES = range(5)


class Screen(test_names.Screen):
    def __init__(self, *a, face=HALO, **k):
        self.FACE = face
        super().__init__(*a, **k)
        self.set(0x400D, 1)                                    # the player is ready
        self.run(300)

    @property
    def layer(self):
        """the visible picture before it is turned"""
        return bytes(self.uc.mem_read(LAYER, 0x4000))

    def player(self, track, measured=0):
        """what the playback task would do; measured: as if the unit had found this tempo before"""
        self.uc.mem_write(self.at["play_track_id"], struct.pack("<I", CARD | track))
        if measured:
            self.uc.mem_write(symbols()["results"], struct.pack("<3I", CARD | track, self.get(3), round(1323000 * 256 / measured)))
        self.set(5, track)

    def shot(self, name):
        if test_browse.FOLDER:
            save(self.layer, os.path.join(test_browse.FOLDER, f"{FACE_NAMES[self.FACE]} " + name.replace(":", "") + ".png"))


# ---- the picture as it should be

def sign(font, c):
    """a sign that is missing in the large letters is taken from the small ones"""
    return LETTERS[font].get(c) or LETTERS["s"][c]


def width(font, t):
    w = 0
    for c in t:
        w += make_halo.SPACE[font] if c == " " else len(sign(font, c)[0]) + make_halo.GAP[font]
    return max(0, w - make_halo.GAP[font])


def room(y, end=None):
    """columns of the text area that all rows of a line have"""
    return min(sum(math.hypot(x - 63.5, r - 63.5) < 47.5 for x in range(128)) for r in (y, y + 6 if end is None else end))


def cut(t, font, rooms):
    """breaks a name into lines of these widths, behind spaces and _; returns the lines and what is left"""
    lines = []
    for r in rooms:
        t = t.lstrip(" ")
        n = 0
        while n < len(t) and (t[n] == " " or wide(font, t[:n + 1]) <= r):
            n += 1
        if n < len(t):
            n = max([i for i in range(1, n + 1) if t[i - 1] in " _"], default=n)
        lines.append(t[:n].rstrip(" "))
        t = t[n:]
    return lines, t.lstrip(" ")


def wide(font, t):
    return 5 * len(t) - 1 if font == "narrow" else width(font, t)


def parts(t, font, rooms):
    """all parts of a name, each a list of lines. The last one begins as early as possible"""
    result, begin = [], t
    while True:
        lines, rest = cut(begin, font, rooms)
        if not rest:
            break
        result.append(lines)
        last, begin = begin, rest
    if result:
        starts = [last[i:] for i in range(1, len(last)) if last[i - 1] in " _" and len(last) - i > len(begin)]
        lines = next((cut(s, font, rooms)[0] for s in starts if not cut(s, font, rooms)[1]), lines)
    return result + [lines]


PAD_1, PAD_2, PAD_3, PAD_4 = (".#.", "##.", ".#.", ".#.", "###"), ("##.", "..#", ".#.", "#..", "###"), ("##.", "..#", ".#.", "..#", "##."), ("#.#", "#.#", "###", "..#", "..#")
ANGLE = [[math.atan2(x - 63.5, 63.5 - y) / math.pi % 2 * 128 + 1e-9 for x in range(128)] for y in range(128)]      # in 1/256 of a turn, clockwise from the top
RADIUS = [[math.hypot(x - 63.5, y - 63.5) for x in range(128)] for y in range(128)]


def picture(b, number=(2, 6), artist="", title="", time=0, remain=False, card=True, light=False, bpm="", key="", tempo="0.00", rec=False, auto=False, bank="1", used=False,
            place=0, loop=None, pads=(None,) * 4, pressed=0, mark=0, page=0, blank=False, nothing="", face=HALO):
    """page: which part of long names is shown, or on the other screens how many pictures a name has been running for. nothing: what is said if there is nothing to play.
    place, loop and pads: in 1/256 of the song, on LOW HORIZON in 1/164"""
    if nothing:
        number, title, place, mark = (0, 0), nothing, None, None
    p = [[0] * 128 for _ in range(128)]

    def box(x, y, w, h, v=1):
        for j in range(y, y + h):
            for i in range(x, x + w):
                p[j][i] = v

    def put(font, x, y, t, v=1, cell=0):
        for c in t:
            if c != " ":
                rows = LETTERS[font][c]
                for j, r in enumerate(rows):
                    for i, d in enumerate(r):
                        if d == "#":
                            p[y + j][x + i + ((cell - len(r)) // 2 if cell and c.isdigit() else 0)] = v
            x += cell + make_halo.GAP[font] if cell and c.isdigit() else width(font, c) + make_halo.GAP[font] if c != " " else make_halo.SPACE[font]

    def middle(font, y, t):
        put(font, 64 - (width(font, t) + 1) // 2, y, t)

    def name(t, *rows):
        kinds = [parts(t, font, [room(y) for y in rows]) for font in ("s", "narrow")]
        font = "narrow" if len(kinds[1]) < len(kinds[0]) else "s"
        which = kinds[font == "narrow"]
        order = [0, *range(len(which))] if len(which) > 1 else [0]      # the first part twice as long
        for y, line in zip(rows, which[order[page % len(order)]]):
            if font == "s":
                middle("s", y, line)
                continue
            for i, c in enumerate(line):                       # the letters of the song browser
                g = b.call(symbols()["small_glyph"], ord(c))
                for k in range(28):
                    if g >> (27 - k) & 1:
                        p[y + k // 4][64 - 5 * len(line) // 2 + 5 * i + k % 4] = 1

    inside = lambda x, y: RADIUS[y][x] < (47.5 if face == HALO or face == LOW and y < 83 else 57.5)
    dy, clock_y, values_y, boxes_y, bank_y = {HALO: (0, 0, 0, 0, 0), LABEL: (0, 0, 12, 14, 0), STICKER: (0, 0, 0, 17, 0), LOW: (0, 5, 0, 11, 10), SKYLINE: (0, -14, -50, -70, -89)}[face]

    def run(t, font, y, cap):
        """a name in large letters: in the middle if it fits, otherwise running; cut off at the round edge"""
        w = width(font, t)
        space = min(sum(inside(x, r) for x in range(128)) for r in range(y, y + cap))
        starts = [64 - (w + 1) // 2] if w <= space else [64 - space // 2 - max(0, page % (20 + w + 40) - 20) + n * (w + 40) for n in (0, 1)]
        line = [[0] * 128 for _ in range(14)]
        for x in starts:
            for c in t:
                if c != " ":
                    for j, r in enumerate(sign(font, c)):
                        for i, d in enumerate(r):
                            if d == "#" and 0 <= x + i < 128:
                                line[j][x + i] = 1
                x += make_halo.SPACE[font] if c == " " else len(sign(font, c)[0]) + make_halo.GAP[font]
        for j in range(12 if font == "m" and cap == 10 else 14):
            for x in range(128):
                if inside(x, y + j):
                    p[y + j][x] = line[j][x]

    if face:
        artist_y, title_y, alone_y = {LABEL: (23, 36, 29), STICKER: (21, 33, 27), LOW: (30, 41, 35), SKYLINE: (81, 93, 87)}[face]
        if artist:
            run(artist, "m", artist_y, 10)
        y = title_y if artist else alone_y
        run(title, "m" if nothing and width("n", title) > min(sum(inside(x, r) for x in range(128)) for r in range(y, y + 14)) else "n", y, 14)
    # a short title in large letters, or in one line; a long one in two lines, then number and artist move up
    if not face:
        y = 39 if artist else 35
        large = all(c == " " or c in LETTERS["m"] for c in title) and width("m", title) <= room(y, y)
        two = not large and min(wide("s", title), wide("narrow", title)) > room(42 if artist else 37)
        if artist:
            name(artist, 28 if two else 30 if large else 32)
        if large:
            middle("m", y, title)
        elif title:
            name(title, *((36, 44) if two else (42,) if artist else (37,)))
    # song number: 02/07, 7/123. If there is no room, the number of all songs gets smaller, then both
    n, total = number
    if 0 < n <= total:
        first, second = f"{n:0{2 if n > 9 or total < 100 else 1}d}", f"/{total:02d}"
        if face in (LABEL, STICKER):                           # along the upper edge, the middle of every letter 52.5 dots from the middle of the display
            x = 64 - (width("s", first + second) + 1) // 2
            for c in first + second:
                d = x + len(LETTERS["s"][c][0]) / 2 - 63.5
                put("s", x, math.floor(60.5 - math.floor(2 * math.sqrt(52.5 ** 2 - d * d)) / 2), c)
                x += len(LETTERS["s"][c][0]) + 1
        elif face == LOW:
            middle("t", 21, first + second)
        else:
            y = 109 if face else 20 if two else 21
            fits = lambda w, y: w <= sum(inside(x, y) for x in range(128))
            if fits(width("s", first + second), y):
                middle("s", y, first + second)
            else:
                y = 109 if face else 20 if two else 22
                if fits(width("s", first) + 1 + width("t", second), y):
                    x = 64 - (width("s", first) + width("t", second) + 2) // 2
                    put("s", x, y, first)
                    put("t", x + width("s", first) + 1, y + 2, second)
                else:
                    middle("t", y + 1, first + second)
    # time
    seconds, v = time // 75, 0 if light else 1
    if light:
        for j in range(*{LABEL: (72, 88), STICKER: (87, 103)}.get(face, (51 + clock_y, 77 + clock_y))):
            for i in range(128):
                if inside(i, j):
                    p[j][i] = 1
    clock = "-:--" if nothing else "" if blank else f"{seconds // 60:0{1 if seconds < 600 else 2}d}:{seconds % 60:02d}"
    if face in (LABEL, STICKER):
        y, n = 73 if face == LABEL else 88, width("t", bank)
        x = 64 - (22 + n + 57) // 2
        box(x, y - 1, 12, 9, v)
        put("s", x + 1, y, "SD" if card else "CD", 1 - v)
        put("t", x, y + 9, "BANK", v)
        if used:
            box(x + 21, y + 8, n + 2, 7, v)
        put("t", x + 22, y + 9, bank, 1 - v if used else v)
        x += 22 + n + 4
        if nothing:
            put("d", x, y, clock)
        elif seconds < 600:
            put("d", x, y, clock, v, 11)
        else:
            put("m", x, y + 2, clock, v, 7)
        x, y = x + 42, y
    else:
        y = clock_y
        if nothing:
            put("l", 21, y + 52, clock)
        elif seconds < 600:
            put("l", 21, y + 52, clock, v, 19)
        else:
            x = 21
            for c in clock:
                rows = LETTERS["m"][c]
                w = 2 * len(rows[0])
                for j in range(20):
                    for i in range(w):
                        if rows[j // 2][i // 2] == "#":
                            p[y + 56 + j][x + i + (0 if c == ":" else (14 - w) // 2)] = v
                x += 2 + (w if c == ":" else 14)
        box(92, y + 52, 12, 9, v)
        put("s", 93, y + 53, "SD" if card else "CD", 1 - v)
        x, y = 92, y + 62
    if remain:
        put("t", x, y, "REM", v)
    if not blank and not nothing:
        put("s", x, y + 7, f"{time % 75:02d}", v, 5)
    t = tempo + "%"
    if face == STICKER:                                        # a light plate: BPM above the tempo, the key twice as large beside them
        half, k = max(width("m", bpm), width("s", t)), 2 * width("s", key)
        whole = half + (k + 8 if key else 0)
        x = 64 - (whole + 1) // 2
        box(x - 5, 49, whole + 10, 20)
        put("m", x + (half - width("m", bpm)) // 2, 50, bpm, 0)
        put("s", x + (half - width("s", t)) // 2, 61, t, 0)
        if key:
            box(x + half + 3, 49, 1, 20, 0)
        x += half + 8
        for c in key:
            for j, r in enumerate(LETTERS["s"][c]):
                for i, d in enumerate(r):
                    if d == "#":
                        box(x + 2 * i, 52 + 2 * j, 2, 2, 0)
            x += 2 * len(LETTERS["s"][c][0]) + 2
    elif face == LOW:                                          # in the middle; if it is wider than 90 dots, smaller letters
        k = width("s", key) + 9 if key else 2
        for large, small in (("m", "s"), ("m", "t"), ("s", "t")):
            whole = width(large, bpm) + 5 + k + width(small, t)
            if whole <= 90:
                break
        x = 64 - (whole + 1) // 2
        put(large, x, 87 if large == "m" else 89, bpm)
        x += width(large, bpm) + 5
        if key:
            box(x, 88, k - 5, 9)
            put("s", x + 2, 89, key, 0)
        put(small, x + k, 89 if small == "s" else 90, t)
    else:                                                      # BPM from column 23 on, tempo up to column 104, the key in the middle between them; if there is no room, the tempo in small letters
        cells, y = lambda t: sum(6 if c.isdigit() else width("s", c) + 1 for c in t) - 1, values_y
        left = 23 + cells(bpm) if bpm else 23
        put("s", 23, y + 79, bpm, 1, 5)
        small = key and 105 - cells(t) - left < width("s", key) + 4
        right = 105 - (width("t", t) if small else cells(t))
        put("t" if small else "s", right, y + (80 if small else 79), t, 1, 0 if small else 5)
        if key:
            k = width("s", key) + 2
            x = left + (right - left - k) // 2
            box(x, y + 78, k, 9)
            put("s", x + 1, y + 79, key, 0)
    # REC, AUTO
    x = 43
    for t, on in (("REC", rec), ("AUTO", auto)):
        w = width("t", t) + 4
        box(x, boxes_y + 88, w, 9)
        if not on:
            box(x + 1, boxes_y + 89, w - 2, 7, 0)
        put("t", x + 2, boxes_y + 90, t, 1 - on)
        x += w + 2
    # cue bank
    if face not in (LABEL, STICKER):
        x = 64 - (width("s", "BANK") + 4 + width("s", bank) + 1) // 2
        put("s", x, bank_y + 99, "BANK")
        x += width("s", "BANK") + 4
        if used:
            box(x - 1, bank_y + 98, width("s", bank) + 2, 9)
        put("s", x, bank_y + 99, bank, 1 - used)
    if face in (LABEL, STICKER, SKYLINE):
        bar(p, face, place, loop, pads, pressed, box, put)
    # the ring; on LOW HORIZON the song is 164 steps long and begins 82 steps before the top, and everything ends at row 83
    start, steps, end = (82, 164, 83) if face == LOW else (0, 256, 128)
    if face in (HALO, LOW):
        for y in range(end):
            for x in range(128):
                a, r = (int(ANGLE[y][x]) + start) % 256, RADIUS[y][x]
                if 51 <= r < 57:
                    away = (a - place + 128) % 256 - 128 if place is not None else 128
                    p[y][x] = 1 if abs(away) <= 1 else 0 if abs(away) <= 3 else int(a < steps and (r < 52.5 or place is not None and a >= place))
        for i, a in enumerate(pads):
            if a is None:
                continue
            if face == LOW:                                    # not below the horizon
                a = (min(max(a, 3), 160) - start) % 256
            s, c, large = math.sin(a * math.pi / 128), math.cos(a * math.pi / 128), pressed == i + 1
            x, y = (64 + round(53 * abs(s) - .5) if a < 128 else 63 - round(53 * abs(s) - .5)), (64 + round(53 * abs(c) - .5) if 64 <= a < 192 else 63 - round(53 * abs(c) - .5))
            for j in range(max(0, y - 7), min(end, y + 8)):
                for k in range(max(0, x - 7), min(128, x + 8)):
                    if RADIUS[j][k] >= 47.5 and math.hypot(k - x, j - y) <= 5.8 + large:
                        p[j][k] = int(math.hypot(k - x, j - y) <= 4.3 + large)
            for j, r in enumerate((PAD_1, PAD_2, PAD_3, PAD_4)[i]):
                for k, d in enumerate(r):
                    if d == "#" and y - 2 + j < end:
                        p[y - 2 + j][x - 1 + k] = 0
    if face == LOW:
        for x in range(128):
            if inside(x, 83):
                p[83][x] = 1
    for y in range(128):
        for x in range(128):
            a, r = int(ANGLE[y][x]), RADIUS[y][x]
            if face in (HALO, LOW) and y < end and loop and 47.5 <= r < 50 and min(loop[0], steps - 3) <= (a + start) % 256 <= max(loop[1], min(loop[0], steps - 3) + 2):
                p[y][x] = 1
            if 58.5 <= r < 61.5:
                p[y][x] = int(mark is not None and abs((a - mark + 128) % 256 - 128) <= 11)
    return bytes(v for r in p for v in r)


def bar(p, face, place, loop, pads, pressed, box, put):
    """the song as a straight bar, five rows from y on. On LABEL it runs through a hole"""
    y, column = {LABEL: (61, lambda n: 9 + n * 47 // 128 if n < 128 else 72 + (n - 128) * 47 // 128), STICKER: (79, lambda n: 11 + n * 106 // 256), SKYLINE: (72, lambda n: 9 + n * 110 // 256)}[face]
    end = column(255)
    box(column(0), y + 2, end + 1 - column(0), 1)
    if place is not None:
        box(column(place), y, end + 1 - column(place), 5)
    if face == LABEL:
        box(56, y, 16, 5, 0)
        for j in range(57, 71):
            for i in range(57, 71):
                r = math.hypot(i - 63.5, j - 63.5)
                if r <= 4.9:
                    p[j][i] = int(r > 2.5)
    if place is not None:
        box(column(place) - 2, y - 1, 5, 7, 0)
        box(column(place) - 1, y - 1, 3, 7)
    for i, n in enumerate(pads):
        if n is not None:
            x, large = column(n), pressed == i + 1
            box(x, y - 2, 1, 3)
            box(x - 3, y - 9, 7, 7) if large else box(x - 2, y - 8, 5, 5, 0)
            put("t", x - (i > 0), y - 8, str(i + 1), 1 - large)
    if loop:
        first = min(loop[0], 253)
        x, e = column(first), column(max(loop[1], first + 2))
        box(x, y + 6, max(3, e - x + 1), 2)


def turn(frame, length=LENGTH, steps=256):
    return min(steps - 1, frame * steps // length)


def check(b, what, pages=1, **k):
    """the picture is right, with any part of a long name"""
    got = b.layer
    want = [picture(b, **{"face": b.FACE, **k, "page": n}) for n in range(pages)]
    ok = got in want
    if not ok:
        wrong = [(i % 128, i // 128) for i in range(0x4000) if got[i] != want[0][i]]
        print(f"         {len(wrong)} dots wrong, columns {min(x for x, _ in wrong)}-{max(x for x, _ in wrong)}, rows {min(y for _, y in wrong)}-{max(y for _, y in wrong)}")
        b.shot("BAD " + what.strip())
        if test_browse.FOLDER:
            save(want[0], os.path.join(test_browse.FOLDER, "halo BAD " + what.strip() + " wanted.png"))
    lit = max(RADIUS[i // 128][i % 128] for i in range(0x4000) if got[i])
    return expect(what, (ok, lit < 61.5), (True, True))


# ---- the parts

NAMES = [("", ""), ("Harbour Lights", "Second Floor"), ("Ana", "Tide"), (LONG, "Late Train Home (Extended Mix)"), ("", "Yuma"), ("Gypsy, Jr. & Co", "(What) a {Day}; Yes, @ 100%"),
         ("Trio", "Why? Because, \"Now\""), ("Dana Marsh & The Night Bus, Ivo Lund", "Warehouse Letter (Extended Mix)"), ("Ana", "Four in the Morning"), ("The_Very_Long_File_Name_Without_Any_Spaces_In_It_At_All_0123456", "X" * 64)]


def frames(frame, face=HALO):
    return dict(time=frame, place=turn(frame, steps=STEPS[face]), mark=frame % 135 * 256 // 135)


def running(face):
    """names on the other screens: in the middle if they fit, otherwise running dot by dot, cut off at the round edge"""
    ok = True
    for i in (1, 4, 5, 6, 7, 8, 9):
        artist, title = NAMES[i]
        b = Screen(NAMES, track=i, face=face)
        b.run(300)
        k = dict(number=(i + 1, len(NAMES)), artist=artist.upper(), title=title.upper(), face=face, **frames(75 * 73, face))
        seen, n = [], len(b.pictures)
        b.shot(f"song{i}")
        for _ in range(700):
            b.run(20)
            if not seen or b.layer != seen[-1]:
                seen.append(b.layer)
        b.shot(f"song{i} later")
        speed = (len(b.pictures) - n) / 14
        steps = {}
        for n in range(170):
            steps.setdefault(picture(b, page=n, **k), n)
        got = [steps.get(s, -1) for s in seen]
        runs = len(steps) > 1
        whole = [n for n in got if n >= 0]
        ok &= expect(f"{artist[:20]} / {title[:20]}: every picture is right, one dot after the other", (whole == got, whole == sorted(whole), whole[-1] > 100 if runs else whole == [0]), (True, True, True))
        if runs:
            print(f"         {speed:.1f} pictures a second, {len(whole)} different ones")
            ok &= expect("  about ten in a second", 8 < speed < 10.5, True)
        if not ok and test_browse.FOLDER:
            save(picture(b, **k), os.path.join(test_browse.FOLDER, f"{FACE_NAMES[face]} wanted{i}.png"))
    longest = Screen([("", "")] + [("W" * 64, "W" * 64), ("_" * 64, " " * 20 + "a")] * 2, track=1, face=face)
    longest.run(20000)
    longest.player(2)
    longest.run(9000)
    ok &= expect("the longest names do no harm", longest.screen, MAIN)
    for track, count in ((98, 99), (122, 123), (999, 1500), (4994, 4995)):
        b = Screen([("Ana", "Tide")] * count, track=track, face=face)
        b.run(500)
        ok &= check(b, f"song {track + 1} of {count}", number=(track + 1, count), artist="ANA", title="TIDE", **frames(75 * 73, face))
    b = Screen(NAMES, track=1, medium=0, face=face)            # audio CD
    b.set(0x12, 0)
    b.set(0x400F, 1)
    b.set(0x0A, 128)
    b.run(3000)
    b.set(0x3001, MAIN)
    b.run(300)
    for q, v in ((5, 1), (6, 75 * 73), (0x58, LENGTH), (0, 1), (1, 0), (1, 1)):
        b.set(q, v)
    b.run(700)
    b.shot("disc")
    return ok & check(b, "audio CD", number=(2, 10), title="TRACK 02", card=False, bpm="128", **frames(75 * 73, face))


def names():
    """all kinds of names; long ones in parts"""
    ok = True
    for i, (artist, title) in enumerate(NAMES):
        b = Screen(NAMES, track=i)
        b.run(500)
        b.shot(f"song{i}")
        k = dict(number=(i + 1, len(NAMES)), artist=artist.upper(), title=title.upper(), **frames(75 * 73))
        ok &= check(b, f"{artist[:20]} / {title[:20]}", **k)
        seen, first = [], b.layer
        for _ in range(12):
            b.run(1000)
            if b.layer not in seen:
                seen.append(b.layer)
        want = {picture(b, page=n, **k) for n in range(24)}
        ok &= expect("  parts of long names, two seconds each", (set(seen) <= want, len(seen) >= min(len(want), 5)), (True, True))
    longest = Screen([("", "")] + [("W" * 64, "W" * 64), ("_" * 64, " " * 20 + "a")] * 2, track=1)
    longest.run(3000)
    longest.player(2)
    longest.run(3000)
    return ok & expect("the longest names do no harm", longest.screen, MAIN)


def times(face=HALO):
    """passed and remaining time, ten minutes and more, the last 30 seconds, song number"""
    ok, base = True, dict(number=(3, 10), artist="ANA", title="TIDE")
    b = Screen(NAMES, track=2, face=face)
    for frame in (0, 1, 74, 75 * 9 + 5, 75 * 60, 75 * 111 + 11, 75 * 240 + 40, LENGTH - 75 * 31, LENGTH - 1):
        b.set(7, 0)
        b.set(6, frame)
        b.run(300)
        ok &= check(b, f"position {frame}", **{**base, **frames(frame, face)}, light=LENGTH - frame <= 2250 and (LENGTH - frame) % 75 >= 38)
        b.set(7, 1)
        b.run(300)
        ok &= check(b, "  remaining", **{**base, **frames(frame, face), "time": LENGTH - frame}, remain=True, light=LENGTH - frame <= 2250 and (LENGTH - frame) % 75 >= 38)
    b.shot("end")
    b.set(7, 0)
    for length, frame in ((75 * 1500, 75 * 599), (75 * 1500, 75 * 600), (75 * 1500, 75 * 754 + 33), (75 * 5990, 75 * 5983 + 1)):
        b.set(0x58, length)
        b.set(6, frame)
        b.run(300)
        ok &= check(b, f"{frame // 75} s of {length // 75}", **{**base, **frames(frame, face), "place": turn(frame, length, STEPS[face])}, light=length - frame <= 2250 and (length - frame) % 75 >= 38)
    b.shot("long")
    b.set(0x58, LENGTH)
    b.set(6, LENGTH - 75 * 20 - 60)
    b.set(0, 0)
    b.run(300)
    ok &= check(b, "in pause nothing flashes", **{**base, **frames(LENGTH - 75 * 20 - 60, face)})
    b.set(0x400D, 0)                                           # the next song is not in memory yet
    k, seen = {**base, **frames(LENGTH - 75 * 20 - 60, face), "face": face}, []
    for _ in range(40):
        b.run(48)
        seen.append(b.layer)
    want = [picture(b, **k), picture(b, **k, blank=True)]
    ok &= expect("not ready: the digits blink", (set(seen) == set(want), .3 < seen.count(want[1]) / 40 < .7), (True, True))
    b.set(0x400D, 1)
    b.run(300)
    ok &= check(b, "  ready", **k)
    b.set(0x58, 0)
    b.run(300)
    ok &= check(b, "length not known: only the thin line of the ring", **{**base, **frames(LENGTH - 75 * 20 - 60, face), "place": None})
    if face:
        return ok                                              # the other numbers are in running()
    for title in ("Tide", "Warehouse Letter (Extended Mix)"):
        for track, count in ((0, 5), (98, 99), (6, 123), (122, 123), (226, 529), (999, 1500), (4, 1500), (4994, 4995)):
            b = Screen([("Ana", title)] * count, track=track)
            b.run(500)
            b.shot(f"number {track + 1} {title[:4]}")
            ok &= check(b, f"song {track + 1} of {count}", number=(track + 1, count), artist="ANA", title=title.upper(), **frames(75 * 73))
    return ok


def values(face=HALO):
    """BPM, key, tempo, the three boxes, cue bank"""
    b = Screen(NAMES, track=2, face=face, bpm={2: 125, 3: 95}, key={2: 7 + MINOR, 3: 1 + MINOR})
    base = dict(number=(3, 10), artist="ANA", title="TIDE", **frames(75 * 73, face))

    def look(what, **k):
        b.run(400)
        b.shot("values " + what.strip())
        return check(b, what, **{**base, **k})
    b.set(0x0B, 1)
    ok = look("no tempo known", key="Gm", tempo="0.0")
    b.set(0x0A, 88)
    ok &= look("measured by the original: a whole number", bpm="88", key="Gm", tempo="0.0")
    b.set(0x0A, 125)
    b.player(2)
    ok &= look("value of the tag", bpm="125.00", key="Gm", tempo="0.0")
    b.player(3)
    b.run(300)
    b.player(2, 125.30)
    b.run(300)
    ok &= look("measured", bpm="125.30", key="Gm", tempo="0.0")
    for percent, bpm, key, tempo in ((10600, "132.82", "Abm", "+6.0"), (9400, "117.78", "F#m", "-6.0"), (11600, "145.35", "Bbm", "+16.0"), (8800, "110.26", "Fm", "-12.0"), (10005, "125.36", "Gm", "+0.0")):
        b.set(8, percent)
        b.set(0x0A, round(125 * percent / 10000))
        ok &= look(f"tempo {tempo}", bpm=bpm, key=key, tempo=tempo)
    b.set(0x0B, 0)
    b.set(8, 10625)
    ok &= look("range 8 %: two digits", bpm="133.13", key="Abm", tempo="+6.25")
    b.set(0x0C, 1)
    ok &= look("pitch lock: the key stays", bpm="133.13", key="Gm", tempo="+6.25")
    b.set(9, 1)
    ok &= look("RESET", bpm="125.30", key="Gm", tempo="0.00")
    b.set(9, 0)
    b.set(0x0B, 3)
    b.set(8, 5000)
    b.set(0x0A, 63)
    ok &= look("-50 %", bpm="62.65", key="Gm", tempo="-50.0")
    b.set(0x0C, 0)
    b.set(8, 10000)
    b.set(0x0A, 125)
    rest = dict(bpm="125.30", key="Gm", tempo="0.0")
    b.set(0x1D, 1)
    b.set(0x15, 4)
    ok &= look("AUTO CUE on, recording", **rest, auto=True, rec=True)
    b.set(0x1D, 0)
    b.set(0x15, 0)
    b.press(TRIM_PLUS, TRIM_MINUS, TRIM_PLUS)
    ok &= look("TRIM does nothing, as in the original", **rest) & expect("  and the song stays where it is", b.get(6), 75 * 73)
    for bank in (0, 3, 9):
        b.set(0x37, bank)
        ok &= look(f"bank {bank + 1}, empty", **rest, bank=str(bank + 1))
        set_point(b, 0x38 + 3 * bank, 4, 75 * 10)
        ok &= look("  in use", **rest, bank=str(bank + 1), used=True)
    b.set(0x5F, 1)
    ok &= look("auto cue point", **rest, bank="AT")
    set_point(b, 0x69, 2, 75)
    ok &= look("  found", **rest, bank="AT", used=True)
    b.set(0x5F, 0)
    b.press(EXECUTE)
    b.uc.mem_write(b.at["cfg_block"] + 12, struct.pack("<I", 0xFFFFFF7F - (face << 9)))
    b.press(PREVIOUS)
    b.run(600)
    return ok & look("back from the browser, now with the key as 6A", bpm="125.30", key="6A", tempo="0.0", bank="10", used=True)


def ring(face=HALO):
    """place in the song, cue pads, loop, platter mark"""
    b = Screen(NAMES, track=2, face=face)
    turn = lambda f: globals()["turn"](f, steps=STEPS[face])
    base = dict(number=(3, 10), artist="ANA", title="TIDE")
    at = 75 * 73
    ok = check(b, "nothing set", **base, **frames(at, face))
    points = [75 * 2, 75 * 60, 75 * 180, LENGTH - 1]
    for i, frame in enumerate(points):
        set_point(b, 0x2B + 3 * i, 2, frame)
    b.run(400)
    b.shot("pads")
    pads = [turn(f) for f in points]
    ok &= check(b, "four cue pads", **base, **frames(at, face), pads=pads)
    for i in range(4):
        b.set(6, points[i])
        b.press(0x1007 + i, hold=60, wait=300)
        ok &= check(b, f"pad {i + 1} pressed", **base, **frames(points[i], face), pads=pads, pressed=i + 1)
    b.shot("pressed")
    b.run(2000)
    ok &= check(b, "  and small again", **base, **{**frames(points[3], face)}, pads=pads, light=True) if (LENGTH - points[3]) % 75 >= 38 else check(b, "  and small again", **base, **frames(points[3], face), pads=pads)
    b.set(6, at)
    for start, end in ((75 * 170, 75 * 200), (75 * 170, 75 * 170 + 20), (0, LENGTH - 1), (LENGTH - 30, LENGTH - 1)):
        set_point(b, 0x24, 2, start)
        set_point(b, 0x27, 2, end)
        b.run(400)
        ok &= check(b, f"loop {start} to {end}", **base, **frames(at, face), pads=pads, loop=(turn(start), turn(end)))
        b.shot(f"loop {start}")
    set_point(b, 0x2B, 5, 75 * 2)                              # pad 1 belongs to another song now
    b.set(0x30, 0xFFFFFFFF)                                    # pad 2 is erased
    set_point(b, 0x27, 2, 0xFFFFFFFF)
    b.run(400)
    ok &= check(b, "another song, erased, loop without an end", **base, **frames(at, face), pads=[None, None, *pads[2:]])
    for frame in range(0, LENGTH, 1999 if face else 110):      # HALO: every step of the ring
        b.set(6, frame)
        b.run(250)
        light = LENGTH - frame <= 2250 and (LENGTH - frame) % 75 >= 38
        if b.layer != picture(b, face=face, **base, **frames(frame, face), pads=[None, None, *pads[2:]], light=light):
            ok &= check(b, f"position {frame}", **base, **frames(frame, face), pads=[None, None, *pads[2:]], light=light)
    return ok & expect("the ring at many more places", True, True)


def same(b, old, what, disc=False):
    """the picture of the original"""
    keep = [i for i in range(0x4000) if disc or not 77 <= i // 128 < 81]      # with a card, its triangle only follows in steps of 3.4 s
    a, c = b.layer, bytes(old.uc.mem_read(LAYER, 0x4000))
    ok = expect(what, (all(a[i] == c[i] for i in keep), any(a)), (True, True))
    if not ok:
        print("         different:", [(i % 128, i // 128, a[i], c[i]) for i in keep if a[i] != c[i]][:10])
        b.shot("BAD " + what)
    return ok


def messages(face=HALO):
    """without a card the new screens say so themselves; whatever else the original says instead of the time is shown as it is, and they come back"""
    ok, base = True, dict(number=(3, 10), artist="ANA", title="TIDE", **frames(75 * 73, face))
    units = [Screen(NAMES, track=2, face=face), test_names.Screen(NAMES, track=2, sc=OLD)]

    def both(f, ms=600):
        for u in units:
            f(u)
            u.run(ms)
    b, old = units
    both(lambda u: u.set(0x400D, 1))
    ok &= check(b, "at first", **base)
    both(lambda u: (u.set(1, 2), u.set(0x5E, 1)))
    ok &= same(b, old, "TRACK ERROR") & expect("  number of the message", b.uc.mem_read(b.at["ui_main_message"], 1)[0], 6)
    b.shot("track error")
    both(lambda u: (u.set(0x5E, 0), u.set(1, 1)))
    ok &= check(b, "  over", **base)
    both(lambda u: u.set(1, 0))
    ok &= same(b, old, "stopped: number and time of all songs")
    b.shot("stopped")
    both(lambda u: u.set(1, 1))
    ok &= check(b, "  over", **base)
    pictures = len(b.pictures)
    for u in units:
        u.call(0x927A70)                                       # pad memory is moved: PLEASE WAIT, then the main screen is drawn again
    ok &= same(b, old, "PLEASE WAIT") & expect("  shown at once", len(b.pictures) > pictures, True)
    b.shot("please wait")
    for u in units:
        u.call(0x9277F0)
        u.run(800)
    ok &= check(b, "  over", **base)
    for u in units:                                            # the mark for FREE WHEEL has just been drawn, which leads the original's drawing back to the visible picture
        u.call(u.at["lcd_set_draw_layer"], 0)
        u.call(0x927A70)
    a, c = b.layer, bytes(old.uc.mem_read(LAYER, 0x4000))
    ok &= expect("PLEASE WAIT right after the mark for FREE WHEEL: the message is there", (a[128 * 44:128 * 69] == c[128 * 44:128 * 69], a[128 * 80:] == picture(b, face=face, **base)[128 * 80:]), (True, True))
    for u in units:
        u.call(0x9277F0)
        u.run(800)
    ok &= check(b, "  over", **base)
    said = lambda: tuple(u.uc.mem_read(u.at["ui_main_message"], 1)[0] for u in units)
    both(lambda u: [set_point(u, p, 2, frame) for p, frame in ((0x2B, 7500), (0x24, 750), (0x27, 1500))])         # neither pads nor loop may be seen without the card
    for number, text, *state in ((7, "PLEASE WAIT", (0x400F, 1), (0x400B, 0)), (7, "PLEASE WAIT", (2, 0xFFFFFFFF)), (5, "NO SD AUDIO TRACK", (0x400B, 1)), (4, "NO SD CARD", (0x400B, 0), (0x4010, 0))):
        both(lambda u: [u.set(*s) for s in state])
        ok &= check(b, text, nothing=text) & expect("  number of the message", said(), (number, number))
        b.shot(text.lower())
    both(lambda u: (u.set(8, 10620), u.set(0x1D, 1), u.set(7, 1)))
    ok &= check(b, "  tempo, AUTO and REM", nothing="NO SD CARD", tempo="+6.20", auto=True, remain=True)
    b.shot("no card, values")
    both(lambda u: (u.set(8, 10000), u.set(0x1D, 0), u.set(7, 0)))
    both(lambda u: [u.set(p, 0xFFFFFFFF) for p in (0x2D, 0x26, 0x29)])
    both(lambda u: (u.set(0x4010, 1), u.set(2, 1), u.set(3, 0x1234), u.set(0x400B, 1)), 900)
    both(lambda u: (u.set(0x3001, MAIN), u.set(0x57, 10), u.set(4, 0), u.set(5, 2), u.set(6, 75 * 73)), 300)
    both(lambda u: u.set(1, 1))
    ok &= check(b, "card back", **base)
    return ok


def menu():
    """MAIN SCREEN in the menu: all five, there and back"""
    from test_browse import ANGLE, MINUS, PLUS
    ok, b = True, Screen(NAMES, track=2)
    for key, face in [(MINUS, n) for n in (LABEL, STICKER, LOW, SKYLINE, SKYLINE)] + [(PLUS, n) for n in (LOW, STICKER, LABEL, HALO, HALO)]:
        b.press(ANGLE, hold=2200)
        b.press(*[PREVIOUS] * 6, key, hold=40, wait=60)
        b.shot(f"menu {face}")
        b.set(0x3001, MAIN)
        b.run(900)
        ok &= check(b, FACE_NAMES[face], number=(3, 10), artist="ANA", title="TIDE", face=face, **frames(75 * 73, face))
    return ok


def discs():
    """audio CD: HALO, with TRACK and its number as the title. MP3 disc: the picture of the original"""
    ok = True

    def ready(u, track):
        u.run(3000)
        u.set(0x3001, MAIN)                                    # NOW LOADING would stay, because no disc answers here
        u.run(300)
        for p, v in ((5, track), (6, 75 * 73), (0x58, LENGTH), (0, 1), (1, 0), (1, 1)):         # 1, 0 first: only a change is reported
            u.set(p, v)
        u.run(700)
    for medium in (0, 2):
        units = [Screen(NAMES, track=1, medium=medium), test_names.Screen(NAMES, track=1, medium=medium, sc=OLD)]
        for u in units:
            u.set(0x12, 0)
            u.set(0x400F, 1)
            u.set(0x400D, 1)
            u.set(0x0A, 128)
            ready(u, 1)
        b, old = units
        b.shot(f"disc {medium}")
        cd = dict(number=(2, 10), title="TRACK 02", card=False, bpm="128", **frames(75 * 73))
        ok &= check(b, "audio CD", **cd) if medium == 0 else same(b, old, "MP3 disc", True)
        if medium == 0:
            b.set(5, 6)
            b.run(500)
            ok &= check(b, "  next track", **{**cd, "number": (7, 10), "title": "TRACK 07"})
        for u in units:                                        # PLAY SELECT
            u.set(2, 1)
            u.set(0x12, 1)
            ready(u, 2)
        ok &= check(b, "  to the card", number=(3, 10), artist="ANA", title="TIDE", bpm="128", **frames(75 * 73))
        for u in units:
            u.set(0x12, 0)
            u.set(2, medium)
            ready(u, 2)
        ok &= check(b, "  and back", **{**cd, "number": (3, 10), "title": "TRACK 03"}) if medium == 0 else same(b, old, "  and back", True)
    return ok


def surroundings(face=HALO):
    """memory, stack, time; the original underneath draws nothing that can be seen"""
    b = Screen(NAMES, track=3, face=face)
    draw, values_ = b.at["lcd_draw_buffer"], b.at["prop_values"] + 4 * 6
    allowed = [(0x4000, 0x3C00), (b.at["lcd_bmp_file"], 2110), (LAYER, 0x4000), (0x17C0000 - 0x2000, 0x2000), (0x18D4B40, 0x28000), (draw, 4), (values_, 4)]
    wrong, seen, count = set(), set(), [0]

    def written(uc, access, address, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        new = 0x2811E0 <= pc < 0x290000 or 0x4000 <= pc < 0x7C00
        if new and (address % size or not any(start <= address and address + size <= start + n for start, n in allowed)):
            wrong.add((hex(pc), hex(address)))
        if not new and LAYER <= address < LAYER + 0x4000:
            seen.add(hex(pc))
    b.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    b.lowest = 0x17C0000
    for angle in range(4):
        b.set(0x0E, angle)
        for t in (3, 5, 2, 7):
            b.set(5, t)
            b.set(8, 10000 + 100 * t)
            b.press(0x1007 + t % 4)
            for i in range(40):
                b.set(6, 75 * 60 * angle + 8 * i)
                b.run(100)
        b.set(7, angle & 1)
    ok = expect("writes outside its own memory, the picture and the stack", wrong, set())
    ok &= expect("dots that the original draws into the visible picture", seen, set())
    print(f"         {0x17C0000 - b.lowest} bytes of the stack used")
    ok &= expect("less than 2 KB of the stack used (8 KB are there)", b.lowest > 0x17C0000 - 2048, True)
    b.uc.hook_add(UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1), begin=0x281000, end=0x28FFFF)
    most, n = 0, len(b.pictures)
    for i in range(1000):
        count[0] = 0
        b.set(6, 75 * 100 + i)
        if i % 100 == 50:
            b.set(5, 3 + 4 * (i // 100 % 2))                   # both have long names
        b.run(14)
        most = max(most, count[0])
    seconds = 1000 * 14 / 1000
    print(f"         {most} instructions in flash in 14 ms at most, {(len(b.pictures) - n) / seconds:.1f} pictures a second")
    ok &= expect("one pass is short, because keys and platter wait for it", most < 60000, True)
    ok &= expect("about ten pictures a second while a name runs" if face else "not more than six pictures a second", (8 < (len(b.pictures) - n) / seconds < 10.5) if face else 4 < (len(b.pictures) - n) / seconds < 6.5, True)
    ok &= expect("the position is not changed for others", b.get(6), 75 * 100 + 999)
    b.press(EXECUTE)
    ok &= expect("in the browser drawing goes to the visible picture again", (b.screen, struct.unpack("<I", b.uc.mem_read(draw, 4))[0]), (test_browse.BROWSER, LAYER))
    return ok


def start(what):
    """The complete program from power-on: which pictures appear, one after the other? The main screen of the original is not among them, not even for a moment"""
    signs = ".###...####.", "#...#..#...#", "#......#...#", "#......#...#", "#......#...#", "#...#..#...#", ".###...####."       # CD, at the top of the original from column 46 on

    def original(p):
        dots = [[p[128 * (y + k) + 46 + x] == (signs[k][x] == "#") for k in range(7) for x in range(12)] for y in range(6, 16)]
        return any(all(d) or not any(d) for d in dots)

    def run(u, ms):
        seen, end = [], u.ms + ms
        while u.ms < end:
            u.run(20)
            p = bytes(u.picture())
            if not seen or p != seen[-1]:
                seen.append(p)
        return [bytes(p[128 * (127 - x) + y] for y in range(128) for x in range(128)) for p in seen]
    md = MD(card=Medium("sd", [[(75 * 90, "CARD")] * 3]) if what == "card" else None)
    md.mount[1] = 5
    unit = Unit(os.path.join(test_browse.OUT, "DZ12SC.DAT"), md, switches={"SELECT": int(what == "disc")})
    first = run(unit, 11500)
    if what == "card":
        control = run(Unit(OLD, MD(), switches={"SELECT": 0}), 9000)
        ok = expect("control: the main screen of the original is recognised", any(map(original, control)), True)
        return ok & expect("switched on with a card: only HALO", (any(map(original, first)), unit.r16(unit_at("ui_main_ready"))), (False, 1))
    card = what == "nothing"
    ok = expect("switched on: the picture at the end", first[-1] == picture(None, nothing="NO SD CARD" if card else "NO DISC", card=card, tempo="0.0"), True)
    if card:                                                   # a card without songs
        md.card, md.mount[1] = Medium("sd", []), 3
        unit.switch("LID", 1, 300)
        unit.switch("LID", 0)
    else:
        md.disc, md.mount[0] = Medium("mp3", []), 3
    then = run(unit, 8000)
    ok &= expect("nothing on it that can be played", then[-1] == picture(None, nothing="NO SD AUDIO TRACK" if card else "NO CD AUDIO TRACK", card=card, tempo="0.0"), True)
    return ok & expect("the main screen of the original was never there", any(map(original, first + then)), False)


def unit_at(name):
    return next(a for a, (n, _) in sc_unit.NAMES.items() if n == name)


def letters():
    """every sign that can occur in a name is there, and the table in the program is the one that make_halo.py makes"""
    missing = [chr(c) for c in range(33, 127) if not 97 <= c <= 122 and chr(c) not in LETTERS["s"]]
    with open(os.path.join(os.path.dirname(make_halo.__file__), "sc", "halo_dots.h"), encoding="ascii") as f:
        return expect("missing signs", missing, []) & expect("halo_dots.h is up to date", f.read() == make_halo.header(), True)


PARTS = dict(names=names, times=times, values=values, ring=ring, messages=messages, menu=menu, discs=discs, surroundings=surroundings, letters=letters,
             start_card=lambda: start("card"), start_empty=lambda: start("nothing"), start_disc=lambda: start("disc"))
for n_ in FACES[1:]:
    for f_ in (running, times, values, ring, messages, surroundings):
        PARTS[f"{f_.__name__}_{FACE_NAMES[n_]}"] = lambda f=f_, n=n_: f(n)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        test_browse.FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
