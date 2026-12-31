"""The song browser of the modified SC program. SC's original screens, properties and drawing code run together with MD's complete program, which gives the names.

    python test_browse.py [part ...] [--save FOLDER]        --save: writes the pictures as PNG files (needs the package pillow)
"""
import os
import struct
import sys

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

from fatimage import Volume
from mdsim import Unit
from scscreen import Screens, save
from sdmodel import Card
from test_card import IMAGE, expect, mp3
from test_both import RealMD, Sim
from test_events import FastDecoder

OUT = os.path.dirname(os.path.abspath(IMAGE))
STOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware")
FOLDER = None
MAIN, BROWSER = 0x11, 0x15
CLASSIC = 0x100                                                # bit of the settings word that is 0 for the main screen CLASSIC
CUE, PLAY, EXECUTE, BANK_PLUS, BANK_MINUS, VINYL, TYPE, ANGLE, PLUS, MINUS, NEXT, PREVIOUS = 0x1000, 0x1001, 0x1010, 0x1014, 0x1015, 0x1016, 0x1018, 0x1020, 0x1021, 0x1022, 0x1023, 0x1024
NAMES = ["Basement Window", "Closer to the Speaker", "Deep End (Original Mix)", "Four in the Morning", "Harbour Lights", "Late Train Home (Extended Mix 12)", "Northern Rooms",
         "Second Floor", "Warehouse Letter"]


def many(n):
    return [f"{i + 1:03d} Song number {i + 1}" for i in range(n)]


def titles(names):
    """answers of MD's complete program for a card with these files"""
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    f = v.folder(v.rootdir, "Set 1")
    data = mp3(30, 128, seed=1)
    for n in names:
        v.file(f, n + ".mp3", data)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    u.select_card()
    return u


def numbers(groups, part, n):
    """what MD answers about the folders: 6 = folder n, 7 = folder of song n, 8 = name of folder n"""
    if part == 7:
        n = song(n)
        n = next((i for i, (_, first, count) in enumerate(groups) if first <= n < first + count), len(groups))
    if n >= len(groups):
        return bytes(32)
    name, first, count = groups[n]
    return (name.encode() if part == 8 else struct.pack("<2s4H", b"F\1", len(groups), n, first, count)).ljust(32, b"\0")


def letters(songs, groups, how, n):
    """what MD answers about the first letter. how: 1 = forward, 2 = only in the folder of the song, 4 = folders"""
    names = [name for name, *_ in groups] if how & 4 else songs
    if n >= len(names):
        return bytes(32)
    first, count = next((f, c) for _, f, c in groups if f <= n < f + c) if how & 2 else (0, len(names))
    places = [i for i in range(first, first + count) if i == first or names[i][0].upper() != names[i - 1][0].upper()]
    to = min((i for i in places if i > n), default=n) if how & 1 else max((i for i in places if i < n), default=n)
    return struct.pack("<2sH", b"L\1", to).ljust(32, b"\0")


def song(word):
    """number of a song from the album and track that SC sends: more than 999 songs are divided into albums of 999"""
    return (word >> 12 & 0xFFF) * 999 + (word & 0xFFF)


class Browser(Screens):
    """switched on, with a card that is ready and has these songs; a song is playing"""
    HALO = True                                                # the main screen that is chosen in the menu

    def __init__(self, names, track=0, playing=1, sc=None, ask=None, medium=1, groups=()):
        self.names, self.loads, self.asked, self.groups = names, [], [], groups     # groups = folders: [(name, first song, number of songs)]
        self.reads = {}
        super().__init__(sc or os.path.join(OUT, "DZ12SC.DAT"), self.answer if ask is None else ask)
        self.stubs[self.at["play_req_goto_track"]] = self.goto  # one of the functions that are replaced already
        if not self.HALO:
            self.uc.mem_write(self.at["cfg_block"] + 12, struct.pack("<I", 0xFFFFFFFF & ~CLASSIC))
        self.run(9500)
        self.uc.mem_write(self.at["media_selected"], struct.pack("<I", 0x1000000))
        for p, v in ((0x12, 1), (2, medium), (3, 0x1234), (0x56, (len(names) + 998) // 999), (0x57, self.tracks(track // 999)), (4, track // 999), (5, track % 999), (6, 75 * 73), (0x58, 75 * 375), (0x4010, 1), (0x400B, 1)):
            self.set(p, v)
        self.run(3000)
        for p, v in ((4, track // 999), (5, track % 999), (6, 75 * 73), (1, 1), (0, playing)):
            self.set(p, v)
        self.run(100)
        self.loads.clear()

    def tracks(self, album):
        return max(0, min(999, len(self.names) - 999 * album))

    def goto(self, album, track, *_):
        self.loads.append((album, track))

    def answer(self, code, a):
        if code == 0x0A and 0x20 <= self.part & 0xFF <= 0x2E:
            return self.storage(self.part & 0xFF, a & 0xFFFFFF, self.part >> 8)
        if code == 0x0A and self.part & 0xFF in (6, 7, 8):
            return numbers(self.groups, self.part, a & 0xFFFFFF)
        if code == 0x0A and self.part & 0xFF == 9:
            how = self.part >> 8
            return letters(self.names, self.groups, how, a & 0xFFFFFF if how & 4 else song(a & 0xFFFFFF))
        if code == 0x0A:
            self.asked.append(song(a))
            return self.names[song(a)].encode("latin-1")[:32].ljust(32, b"\0")
        if code == 9:
            return self.tracks(a >> 12 & 0xFFF)
        return 0

    def storage(self, code, word, value):
        """what the card remembers, see test_points.py. Here: nothing, and it is not possible"""
        return b"S\1".ljust(32, b"\0")

    def set(self, p, v):
        self.call(self.at["prop_set"], 0x02000000 | p, v)

    def get(self, p):
        return self.call(self.at["prop_get"], p)

    def press(self, *keys, hold=60, wait=250):
        for k in keys:
            self.call(self.at["prop_set"], 0x04000000 | k, 1)
            self.run(hold)
            self.call(self.at["prop_set"], 0x04000000 | k, 0)
            self.run(wait)

    @property
    def screen(self):
        return self.get(0x3001)

    @property
    def picture(self):
        """what the user sees: the original program lays the key legend over the picture and turns both; turned back here"""
        self.uc.mem_map(0x20000000, 0x4000) if not getattr(self, "mapped", 0) else None
        self.mapped = 1
        angle = self.get(0x0E)
        self.call(self.at["lcd_compose_rotate"], 0x20000000, 0x18B6810, 0x18B5810, angle)
        raw = bytes(self.uc.mem_read(0x20000000, 0x4000))
        turn = {0: lambda x, y: raw[128 * (127 - x) + y], 1: lambda x, y: raw[128 * y + x], 2: lambda x, y: raw[128 * x + 127 - y],
                3: lambda x, y: raw[128 * (127 - y) + 127 - x]}[angle]
        return bytes(turn(x, y) for y in range(128) for x in range(128))

    def shot(self, name):
        if FOLDER:
            save(self.picture, os.path.join(FOLDER, name + ".png"))


def table(sc):
    """the screens in the file"""
    with open(sc, "rb") as f:
        return struct.unpack_from("<32I", f.read(), 0x1384BC)


class Classic(Browser):
    HALO = False


def hidden(b):
    """what HALO changes for a moment: where the original draws, and the position that it sees"""
    return [(b.at["lcd_draw_buffer"], 4), (b.at["prop_values"] + 4 * 6, 4)]


def shown_names(b):
    """what the browser has in its memory, by track"""
    raw = bytes(b.uc.mem_read(b.at["lcd_bmp_file"], 2110))
    return {n: raw[o + 2:o + 35].split(b"\0")[0].decode() for o in range(272, 272 + 46 * 36, 36) for n in struct.unpack_from("<h", raw, o) if n >= 0}


def lit(picture, rows):
    return sum(picture[128 * y + x] for y in rows for x in range(128))


def names():
    """opening it, with the names of MD's real program"""
    u = titles(NAMES)
    ok = expect("songs on the card", u.command(9, 0x1000000), len(NAMES))
    b = Browser(NAMES, track=5, ask=lambda code, a: u.command(code, a))
    ok &= expect("main screen", b.screen, MAIN)
    b.press(EXECUTE)
    b.shot("list")
    ok &= expect("EXECUTE opens the browser", b.screen, BROWSER)
    ok &= expect("names as MD has them, in capitals", shown_names(b), {i: NAMES[i][:32].upper() for i in range(2, 9)})
    a = b.picture
    b.run(4000)
    c = b.picture
    ok &= expect("a long name runs, the other rows stand still", (a[128 * 53:128 * 64] != c[128 * 53:128 * 64], a[:128 * 53] == c[:128 * 53], a[128 * 64:] == c[128 * 64:]), (True, True, True))
    far = max(((x - 63.5) ** 2 + (y - 63.5) ** 2) ** 0.5 for y in range(128) for x in range(128) if a[128 * y + x] and not 53 <= y < 64)
    ok &= expect("everything but the bar is inside the round window (62 dots)", far < 62, True)
    b.set(6, 75 * 100)
    b.run(700)
    ok &= expect("the remaining time follows", b.picture[128 * 6:128 * 13] != c[128 * 6:128 * 13], True)
    odd = ["", "\xe9t\xe9 {x}~", "a" * 32]
    b = Browser(odd, track=0)
    b.press(EXECUTE)
    ok &= expect("odd names", shown_names(b), {0: "TRACK 001", 1: "_T_ {X}~", 2: "A" * 32})
    return ok


def keys():
    b = Browser(many(999), track=0)
    ok = True
    pos = lambda: struct.unpack_from("<h", b.uc.mem_read(b.at["lcd_bmp_file"] + 4, 2))[0]
    b.press(EXECUTE)
    b.press(MINUS)
    ok &= expect("up on the first song", pos(), 0)
    b.press(PLUS, PLUS, PLUS)
    b.press(MINUS)
    ok &= expect("down 3, up 1", pos(), 2)
    t = b.t
    b.call(b.at["prop_set"], 0x04000000 | PLUS, 1)
    while pos() < 998 and b.t - t < 30000:
        b.run(100)
    print(f"         through 999 songs with a held key in {(b.t - t) / 500:.0f} s")
    b.run(1000)
    ok &= expect("a held key reaches the last song and stays there", pos(), 998)
    b.call(b.at["prop_set"], 0x04000000 | PLUS, 0)
    b.run(500)
    b.shot("last")
    ok &= expect("names around the last song", {k: v for k, v in shown_names(b).items() if k > 994}, {i: f"{i + 1:03d} SONG NUMBER {i + 1}" for i in range(995, 999)})
    ok &= expect("nothing loaded by scrolling", b.loads, [])
    b.press(MINUS)                                             # draws only the names
    after = b.picture
    b.set(0x0E, 1)
    b.run(100)
    b.set(0x0E, 0)
    b.run(100)
    ok &= expect("scrolling leaves the same picture as drawing everything", b.picture == after, True)
    count = [0]
    hook = b.uc.hook_add(UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1), begin=0x281000, end=0x28FFFF)
    b.call(b.at["prop_set"], 0x04000000 | MINUS, 1)
    b.run(6)
    b.uc.hook_del(hook)
    b.call(b.at["prop_set"], 0x04000000 | MINUS, 0)
    print(f"         {count[0]} instructions in flash for one step")
    ok &= expect("one step is short, because the keys wait for it", 1000 < count[0] < 90000, True)
    b.press(PLUS)
    b.press(PREVIOUS)
    ok &= expect("previous track key closes, without changing the track", (b.screen, b.loads), (MAIN, []))
    b.press(EXECUTE)
    ok &= expect("opens again at the song that is playing", (b.screen, pos()), (BROWSER, 0))
    b.press(EXECUTE)
    ok &= expect("EXECUTE closes", b.screen, MAIN)
    b.call(b.at["prop_set"], 0x04000000 | EXECUTE, 1)
    b.run(1500)
    ok &= expect("held for 1.5 s it stays open; what comes after 2 s is in test_measure.py", b.screen, BROWSER)
    b.call(b.at["prop_set"], 0x04000000 | EXECUTE, 0)
    b.run(12500)
    ok &= expect("open after 14 s without a key", b.screen, BROWSER)
    b.run(2500)
    ok &= expect("closed after 16 s", b.screen, MAIN)
    b.press(NEXT)
    ok &= expect("the track keys do their old job again", b.loads, [(0, 1)])
    return ok


TREE = {"": ["Loose One", "Loose Two"], "Alpha": ["A1", "A2", "A3"], "Beta": [], "Beta/CD 1": ["B1", "B2"], "Beta/CD 2": ["B3"], "Empty": [], "Empty/Deeper": [],
        "Long Name Of A Compilation Vol 12": ["L1", "L2", "L3", "L4"], "Long Name Of A Compilation Vol 12/Extra": ["X1"], "Zulu": ["Z1"]}
GROUPS = [("NO FOLDER", 0, 2), ("Alpha", 2, 3), ("CD 1 (Beta)", 5, 2), ("CD 2 (Beta)", 7, 1), ("Long Name Of A Compilation Vol 1", 8, 4), ("Extra (Long Name Of A Compilati)", 12, 1), ("Zulu", 13, 1)]
SONGS = [n for f in TREE.values() for n in f]


def tree_card(tree):
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    at = {"": v.rootdir}
    data = mp3(30, 128, seed=1)
    for path in reversed(tree):                                # the order on the card does not matter
        for i in range(len(path.split("/")) if path else 0):
            p = "/".join(path.split("/")[:i + 1])
            if p not in at:
                at[p] = v.folder(at[p.rpartition("/")[0]], p.rpartition("/")[2])
        for n in tree[path]:
            v.file(at[path], n + ".mp3", data)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    u.select_card()
    return u


def folders():
    """the list of folders"""
    sd = 0x1000000
    u = tree_card(TREE)
    ok = expect("songs on the card, folder by folder", [u.command(0x0A, sd | i)[:32].rstrip(b"\0").decode() for i in range(u.command(9, sd))], SONGS)
    ok &= expect("MD: name, first song and number of songs of every folder with songs", [u.command(0x0A, sd | i, 0, part) for part in (6, 8) for i in range(8)],
                 [numbers(GROUPS, part, i) for part in (6, 8) for i in range(8)])
    ok &= expect("MD: folder of every song", [u.command(0x0A, sd | i, 0, 7) for i in range(len(SONGS))], [numbers(GROUPS, 7, i) for i in range(len(SONGS))])

    def state(b):
        raw = bytes(b.uc.mem_read(b.at["lcd_bmp_file"], 2110))
        return dict(zip(("selected", "count"), struct.unpack_from("<2h", raw, 4)), **dict(zip(("first", "folders", "folder", "here", "choosing"), struct.unpack_from("<4hB", raw, 272 + 46 * 36))))

    def seen(b, *k):
        x = state(b)
        return tuple(x[i] for i in k)
    b = Browser(SONGS, track=6)
    b.ask = lambda code, a: u.command(code, a, 0, b.part if code == 0x0A else 0)     # MD's real program
    b.press(EXECUTE)
    ok &= expect("EXECUTE opens all songs, as before", (b.screen, seen(b, "choosing", "selected", "count", "folders")), (BROWSER, (0, 6, 14, 7)))
    b.press(PREVIOUS)
    b.shot("folders")
    ok &= expect("back: the folders, that of the selected song first", (b.screen, seen(b, "choosing", "selected", "count", "here")), (BROWSER, (1, 3, 8, 3)))
    b.run(500)
    ok &= expect("  their names", {k - 0x4000: v for k, v in shown_names(b).items() if k >= 0x4000}, dict(enumerate(["ALL SONGS"] + [n.upper() for n, *_ in GROUPS[:6]])))
    b.press(NEXT)
    b.shot("folder")
    ok &= expect("load opens the folder, with the loaded song selected", (b.screen, seen(b, "choosing", "folder", "first", "count", "selected"), b.loads), (BROWSER, (0, 3, 5, 2, 6), []))
    b.press(PLUS, PLUS)
    ok &= expect("  the list ends with the folder", seen(b, "selected"), (6,))
    b.press(MINUS, MINUS, MINUS)
    ok &= expect("  and begins with it", seen(b, "selected"), (5,))
    b.press(NEXT)
    ok &= expect("  asks before loading", (b.screen, b.loads), (BROWSER, []))
    b.press(PLUS)
    ok &= expect("  NO: the same folder again", seen(b, "choosing", "folder", "first", "count", "selected"), (0, 3, 5, 2, 5))
    b.press(PREVIOUS)
    ok &= expect("back again: the folder that was open is selected", seen(b, "choosing", "selected"), (1, 3))
    b.press(MINUS, NEXT)
    ok &= expect("another folder: its first song is selected", seen(b, "folder", "first", "count", "selected"), (2, 2, 3, 2))
    b.press(PLUS, NEXT, MINUS)
    ok &= expect("YES: loads the song by its number on the card", (b.screen, b.loads), (MAIN, [(0, 3)]))
    b.press(EXECUTE, PREVIOUS)
    b.press(*[MINUS] * 8)
    ok &= expect("first line: all songs", seen(b, "choosing", "selected"), (1, 0))
    b.press(NEXT)
    ok &= expect("  opens them", seen(b, "choosing", "folder", "first", "count", "selected"), (0, 0, 0, 14, 6))
    b.press(PREVIOUS)
    b.press(*[PLUS] * 8)
    ok &= expect("last folder", seen(b, "selected"), (7,))
    b.set(5, 8)                                                # the next song begins, in another folder
    b.run(700)
    ok &= expect("the mark follows the song, the selection stays", seen(b, "here", "selected"), (5, 7))
    b.press(PREVIOUS)
    ok &= expect("back from the folders: main screen", b.screen, MAIN)
    b.press(EXECUTE, PREVIOUS, EXECUTE)
    ok &= expect("EXECUTE closes from there, too", b.screen, MAIN)
    b.press(EXECUTE, PREVIOUS)
    b.run(16500)
    ok &= expect("closes after 15 s without a key", b.screen, MAIN)
    b.press(EXECUTE, PREVIOUS)
    b.set(0x400B, 0)
    b.run(300)
    ok &= expect("card removed: closes", b.screen != BROWSER, True)
    for a in range(4):
        c = Browser(SONGS, track=9, groups=GROUPS)
        c.set(0x0E, a)
        c.press(EXECUTE, PREVIOUS)
        c.run(700)
        c.shot(f"folders-angle{a}")
        p = c.picture
        bar = range(64, 75) if a == 2 else range(53, 64)
        far = max(((x - 63.5) ** 2 + (y - 63.5) ** 2) ** 0.5 for y in range(128) for x in range(128) if p[128 * y + x] and y not in bar)
        ok &= expect(f"angle {a}: inside the round window", far < 62, True)
    for what, groups in (("a card with a single folder", [("Set 1", 0, len(SONGS))]), ("an MD program without folders", ())):
        c = Browser(SONGS, groups=groups)
        c.press(EXECUTE, PREVIOUS)
        ok &= expect(f"{what}: back closes, as before", c.screen, MAIN)
    c = Browser(SONGS, groups=GROUPS)
    c.press(EXECUTE, PREVIOUS)
    c.ask = lambda code, a: None
    c.press(PLUS, NEXT)
    ok &= expect("MD does not answer any more: the list stays", (c.screen, state(c)["choosing"]), (BROWSER, 1))
    u = tree_card({f"Folder {i:03d}": [f"Song {i:03d}"] for i in range(999)})
    ok &= expect("999 folders", [u.command(0x0A, sd | n, 0, part) for n in (0, 500, 998) for part in (6, 7, 8)],
                 [numbers([(f"Folder {i:03d}", i, 1) for i in range(999)], part, n) for n in (0, 500, 998) for part in (6, 7, 8)])
    return ok


def bank():
    """BANK - and + go to the last and next first letter"""
    sd, tree = 0x1000000, {"": ["01 Intro", "12 Inch", "2 Many", "alone", "Apart", "Blue", "zoom", "Zulu", "_x"], "Mix 1": ["Able", "Air", "Bell", "Cone", "car"], "Mix 2": ["Cure"], "Next": ["Dawn", "Dusk"]}
    u = tree_card(tree)
    songs = [u.command(0x0A, sd | i)[:32].rstrip(b"\0").decode() for i in range(u.command(9, sd))]
    groups = [("NO FOLDER", 0, 9), ("Mix 1", 9, 5), ("Mix 2", 14, 1), ("Next", 15, 2)]
    ok = expect("MD: from every song and folder in both directions", [u.command(0x0A, sd | n, 0, 9 | how << 8) for how in range(6) for n in range(len(songs) + 2)],
                [letters(songs, groups, how, n) if how & 4 or n < len(songs) else bytes(32) for how in range(6) for n in range(len(songs) + 2)])

    def at(b):
        return struct.unpack_from("<h", b.uc.mem_read(b.at["lcd_bmp_file"] + 4, 2))[0]

    def walk(b, key):
        out = [at(b)]
        for _ in range(30):
            b.press(key)
            if at(b) == out[-1]:
                break
            out.append(at(b))
        return out
    b = Browser(songs, track=7)
    b.ask = lambda code, a: u.command(code, a, 0, b.part if code == 0x0A else 0)     # MD's real program
    before = b.get(0x37)
    b.press(EXECUTE)
    ok &= expect("all songs, forward: every letter in every folder, then it stays", [songs[i] for i in walk(b, BANK_PLUS)], ["zoom", "Able", "Bell", "car", "Dawn"])
    b.shot("letters")
    ok &= expect("  back, to the first name of each letter", [songs[i] for i in walk(b, BANK_MINUS)], ["Dawn", "car", "Bell", "Able", "zoom", "Blue", "alone", "_x", "2 Many", "12 Inch", "01 Intro"])
    b.press(*[PLUS] * 5)
    b.press(BANK_MINUS)
    ok &= expect("  from the middle of a letter to its beginning", songs[at(b)], "alone")
    ok &= expect("  the names around it are fetched", shown_names(b).get(at(b)), "ALONE")
    ok &= expect("the original keeps its cue bank, nothing is loaded", (b.get(0x37) == before, b.loads), (True, []))
    b.press(PREVIOUS)
    ok &= expect("folders", walk(b, BANK_PLUS), [1, 2, 4])
    ok &= expect("  back, as far as ALL SONGS", walk(b, BANK_MINUS), [4, 2, 1, 0])
    ok &= expect("  and from there", walk(b, BANK_PLUS), [0, 1, 2, 4])
    b.press(MINUS, MINUS, NEXT)
    ok &= expect("in a folder: only its songs", ([songs[i] for i in walk(b, BANK_PLUS)], [songs[i] for i in walk(b, BANK_MINUS)]), (["Able", "Bell", "car"], ["car", "Bell", "Able"]))
    b.press(NEXT, BANK_PLUS, BANK_MINUS)
    ok &= expect("while it asks LOAD INSTEAD: nothing", (b.screen, songs[at(b)], b.loads), (BROWSER, "Able", []))
    b.press(MINUS)
    ok &= expect("  YES loads the song", (b.screen, b.loads), (MAIN, [(0, 9)]))
    b.press(BANK_PLUS)
    ok &= expect("on the main screen: the cue bank, as before", b.get(0x37), before + 1)

    names = sorted((f"{chr(97 + 7 * i % 26)}{i:04d}" for i in range(1300)))
    b = Browser(names, track=0, groups=[("All", 0, 1300)])
    b.press(EXECUTE)
    b.call(b.at["prop_set"], 0x04000000 | BANK_PLUS, 1)
    t = b.t
    while names[at(b)][0] != "z" and b.t - t < 15000:
        b.run(50)
    print(f"         from a to z in 1300 songs with a held key: {(b.t - t) / 500:.1f} s")
    b.run(1000)
    b.call(b.at["prop_set"], 0x04000000 | BANK_PLUS, 0)
    ok &= expect("held: letter by letter, up to the last one", (names[at(b)], at(b) > 999), (next(n for n in names if n[0] == "z"), True))
    b.ask = lambda code, a: bytes(32)
    b.press(BANK_MINUS)
    ok &= expect("an MD program that does not know the question: nothing", names[at(b)][0], "z")
    v = tree_card({"Many": names[:1100]})
    ok &= expect("MD: song 1051 is number 51 in the second album", v.command(0x0A, sd | 1 << 12 | 51, 0, 9), letters(names[:1100], [("Many", 0, 1100)], 0, 1050))
    return ok


def loading():
    ok = True
    b = Browser(NAMES, track=5)
    b.press(EXECUTE, MINUS, MINUS, NEXT)
    b.shot("question")
    ok &= expect("while a song plays: asks first", (b.screen, b.loads), (BROWSER, []))
    b.press(NEXT, PREVIOUS)
    ok &= expect("the outer keys do nothing there", (b.screen, b.loads), (BROWSER, []))
    b.press(PLUS)
    ok &= expect("NO: back to the list", (b.screen, b.loads), (BROWSER, []))
    b.press(NEXT, MINUS)
    ok &= expect("YES: loads the selected song and closes", (b.screen, b.loads), (MAIN, [(0, 3)]))
    ok &= expect("goes on playing", b.get(0), 1)
    b = Browser(NAMES, track=5, playing=0)
    b.press(EXECUTE, PLUS, NEXT)
    ok &= expect("paused: loads at once, stays paused", (b.screen, b.loads, b.get(0)), (MAIN, [(0, 6)], 0))
    b = Browser(NAMES, track=5)
    b.press(EXECUTE, NEXT)
    ok &= expect("the song that is playing is not started again", (b.screen, b.loads), (MAIN, []))
    result = []
    for browser in (False, True):                             # with auto cue the original track keys switch to pause
        b = Browser(NAMES, track=5)
        b.set(0x1D, 1)
        b.set(0, 1)
        b.press(*((EXECUTE, PLUS, NEXT, MINUS) if browser else (NEXT,)))
        result.append((b.loads, b.get(0), b.get(1)))
    ok &= expect("auto cue: same result as with the track key", result[1], result[0])
    return ok


def others():
    """what else can happen while it is open"""
    ok = True
    for what, medium in (("an audio CD", 0), ("an MP3 disc", 2), ("nothing", 0xFFFFFFFF)):
        b, old = Browser(NAMES, medium=medium), Browser(NAMES, medium=medium, sc=os.path.join(STOCK, "DZ12SC.DAT"))
        before = b.picture[128 * 81:128 * 105]
        b.press(EXECUTE)
        old.press(EXECUTE)
        ok &= expect(f"EXECUTE with {what}: nothing, like the original", (b.screen, old.screen, b.picture[128 * 81:128 * 105] == before), (MAIN, MAIN, True))
    b = Browser(NAMES)
    b.set(0x400B, 0)
    b.press(EXECUTE)
    ok &= expect("card not ready: does not open", b.screen, MAIN)
    for what, p, v in (("card removed", 0x400B, 0), ("PLAY SELECT to CD", 0x12, 0), ("another medium", 2, 0)):
        b = Browser(NAMES)
        b.press(EXECUTE)
        b.set(p, v)
        b.run(300)
        ok &= expect(f"{what}: closes", b.screen != BROWSER, True)
    b = Browser(NAMES, track=5)
    b.press(EXECUTE)
    b.set(5, 6)
    b.run(700)
    ok &= expect("the next song begins: stays open, the selection too", (b.screen, struct.unpack_from("<2h", b.uc.mem_read(b.at["lcd_bmp_file"] + 4, 6))[0]), (BROWSER, 5))
    b.press(ANGLE)
    ok &= expect("DISPLAY ANGLE turns the display, the browser stays", (b.screen, b.get(0x0E)), (BROWSER, 1))
    for a in range(4):
        b.set(0x0E, a)
        b.run(200)
        b.shot(f"angle{a}")
        band = b.picture
        ok &= expect(f"angle {a}: four signs in the legend, clear of the names", 250 < sum(band[128 * y + x] for y in range(128) for x in range(128) if (x - 63.5) ** 2 + (y - 63.5) ** 2 > 48.5 ** 2) < 1700, True)
    b.press(VINYL, TYPE)
    ok &= expect("TYPE opens the effects as usual, with the simulator on", b.screen, 0x12)
    b.run(6000)
    ok &= expect("and the main screen follows", b.screen, MAIN)
    b = Classic(NAMES, ask=lambda code, a: None)               # HALO uses more of the memory that is looked at here
    b.run(6000)                                                # every question takes seconds, so the main screen comes later
    b.press(EXECUTE)
    b.run(40000)
    ok &= expect("MD does not answer: numbers instead of names, and it closes", (b.screen, shown_names(b)[0]), (MAIN, "TRACK 001"))
    return ok


def surroundings():
    """the original program around it"""
    ok = True
    a, b = Classic(NAMES, track=5), Browser(NAMES, track=5, groups=[("Alpha", 0, 4), ("Beta", 4, 3), ("Gamma", 7, 2)])
    old = Browser(NAMES, track=5, sc=os.path.join(STOCK, "DZ12SC.DAT"))
    def rest(p):                                               # what the main screen leaves as it was. Its own rows are tested in test_names.py
        return p[:128 * 19]
    row = a.picture[128 * 81:128 * 105]
    ok &= expect("main screen: CD and SD as in the original", rest(a.picture) == rest(old.picture), True)
    old.press(EXECUTE)
    a.run(310)
    ok &= expect("EXECUTE does nothing there in the original", (old.screen, rest(old.picture) == rest(a.picture)), (MAIN, True))
    pictures = []                                              # the digits blink, so all pictures of two seconds are compared
    for x, screen in ((a, BROWSER), (old, 0x1D)):
        for n in (screen, MAIN):
            x.set(0x3001, n)
            x.run(500)
        x.set(6, 75 * 80)
        x.run(200)
        seen = set()
        for _ in range(40):
            x.run(50)
            seen.add(rest(x.picture))
        pictures.append(seen)
    ok &= expect("main screen after the browser as after an original screen, BPM and tempo as before", (a.screen, pictures[0] == pictures[1], a.picture[128 * 81:128 * 105] == row), (MAIN, True, True))
    a.shot("main")
    new, stock = table(os.path.join(OUT, "DZ12SC.DAT")), table(os.path.join(STOCK, "DZ12SC.DAT"))
    ok &= expect("changed screens", [hex(i) for i in range(32) if new[i] != stock[i]], ["0x11", "0x15", "0x1d"])

    allowed = [(0x4000, 0x3C00), (b.at["lcd_bmp_file"], 2110), (b.at["lcd_base_layer"], 0x4000), (b.at["lcd_overlay_layer"], 0x1000), (0x17C0000 - 0x2000, 0x2000), (0x18D4B40, 0x28000)] + hidden(b)
    wrong, b.lowest = set(), 0x17C0000

    def written(uc, access, address, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if (0x2811E0 <= pc < 0x290000 or 0x4000 <= pc < 0x7C00) and (address % size or not any(start <= address and address + size <= start + n for start, n in allowed)):
            wrong.add((hex(pc), hex(address)))
    b.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    for angle in range(4):
        b.set(0x0E, angle)
        b.press(EXECUTE, MINUS, MINUS, MINUS, MINUS, MINUS, MINUS, PLUS, NEXT, PLUS)
        b.run(3000)
        b.press(PLUS, PLUS, PLUS, PLUS, PLUS, PLUS, PLUS, PLUS, PLUS, PREVIOUS, PLUS, NEXT, PLUS, PREVIOUS, MINUS, NEXT, EXECUTE)
    ok &= expect("writes outside its own memory, the picture and the stack", wrong, set())
    print(f"         {0x17C0000 - b.lowest} bytes of the stack used")
    ok &= expect("less than 2 KB of the stack used (8 KB are there)", b.lowest > 0x17C0000 - 2048, True)
    return ok


class Both(Sim):
    """SC's original player with the modified MD program, and the browser called as the main loop would do it"""

    def __init__(self, md):
        super().__init__(md, card_selected=1)
        with open(os.path.join(OUT, "DZ12SC.DAT"), "rb") as f:
            raw = f.read()
        self.w(0x100000, raw)
        self.screen = table(os.path.join(OUT, "DZ12SC.DAT"))[BROWSER]
        self.w32(0x18A2FC0, 0x18B6810)                         # lcd_draw_buffer
        self.sem[6] = self.sem.get(6, 0) + 1                   # the picture is free

    def event(self, i, v):
        self.call(self.screen, 0x04000000 | i, v)
        self.pump_main()

    def press(self, *keys):
        for k in keys:
            for v in (1, 0):
                self.prop[k] = v
                self.event(k, v)
                self.idle(100)

    def idle(self, ms):
        for _ in range(ms // 10):
            self.run(10)
            if self.prop.get(0x3001) == BROWSER:
                self.event(0x3011, 0)


def playing():
    """browsing while a song plays: the audio must not stop, and the chosen song is played from its first block"""
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    f = v.folder(v.rootdir, "Set 1")
    files = [mp3(700, 320, seed=1), mp3(300, 128, seed=2), mp3(300, 192, seed=3)]
    for i, data in enumerate(files):
        v.file(f, f"{i + 1:02d} track.mp3", data)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    md = RealMD(u)
    s = Both(md)
    s.boot()
    ok = expect("SC reports ready to play", s.run(8000, lambda s: s.prop.get(0x400D) == 1), True)
    s.press_play()
    s.run(3000)
    s.prop[0x3001] = BROWSER
    s.event(0x3001, BROWSER)
    s.idle(500)
    asked = {a0 & 0xFFF for _, code, a0, *_ in md.log if code == 0x0A}
    ok &= expect("names fetched while the song plays", asked, {0, 1, 2})
    s.press(PLUS, PLUS)
    before = s.played()
    ok &= expect("one song so far, without a gap", [(at[1], a, good) for _, at, a, b, good in before if b > a], [(0, 0, True)])
    ok &= expect("times SC ran out of audio", getattr(s, "hold", 0), 0)
    s.press(NEXT)
    ok &= expect("asks first", (s.prop[0x3001], s.prop.get(5)), (BROWSER, 0))
    s.press(MINUS)
    ok &= expect("closed", s.prop[0x3001], MAIN)
    s.run(3000)
    after = [p for p in s.played() if p[3] > p[2]]
    print("         played", [(p[1][1], p[2], p[3]) for p in after])
    ok &= expect("then the third song from its first block, correct audio", (after[-1][1], after[-1][2], after[-1][4], after[-1][3] > 100), ((0, 2), 0, True, True))
    print(f"         slowest answer to a command: {md.slowest:.0f} ms (limit 500)")
    return ok & expect("no track error", s.prop.get(0x5E, 0) in (0, None), True)


def thousands():
    """more than 999 songs: SC gets them as albums of 999, the user sees one list"""
    names = [f"{i + 1:04d} Song number {i + 1}" for i in range(4995)]
    groups = [("First", 0, 900), ("Across the border", 900, 600), ("Last", 1500, 3495)]
    b = Browser(names, track=1200, groups=groups)
    b.press(EXECUTE)
    b.shot("thousands")
    ok = expect("opens at song 1201", (b.screen, shown_names(b).get(1200)), (BROWSER, "1201 SONG NUMBER 1201"))
    b.press(MINUS, NEXT, MINUS)
    ok &= expect("  loads song 1200 as album 1, track 200", b.loads, [(1, 200)])
    b = Browser(names, track=998, playing=0, groups=groups)
    b.press(EXECUTE, PLUS)
    ok &= expect("over the border", shown_names(b).get(999), "1000 SONG NUMBER 1000")
    b.press(NEXT)
    ok &= expect("  song 1000 is album 1, track 0", b.loads, [(1, 0)])
    b = Browser(names, track=998, groups=groups)
    b.press(EXECUTE)
    b.set(4, 1)
    b.set(0x57, 999)
    b.set(5, 0)
    b.run(600)
    ok &= expect("the next song is in the next album: stays open, marks it", (b.screen, struct.unpack_from("<h", bytes(b.uc.mem_read(b.at["lcd_bmp_file"], 16)), 8)[0]), (BROWSER, 999))
    b.press(PREVIOUS)
    b.press(MINUS, NEXT)
    ok &= expect("folders: the first one", {k: v for k, v in shown_names(b).items() if k in (0, 1)}, {0: "0001 SONG NUMBER 1", 1: "0002 SONG NUMBER 2"})
    b = Browser(names, track=0)
    b.press(EXECUTE)
    t = b.t
    b.call(b.at["prop_set"], 0x04000000 | PLUS, 1)
    while b.t - t < 30000 and 4994 not in shown_names(b):
        b.run(500)
    b.call(b.at["prop_set"], 0x04000000 | PLUS, 0)
    b.run(300)
    b.shot("last of thousands")
    print(f"         through 4995 songs with a held key in {(b.t - t) / 500:.0f} s")
    ok &= expect("  arrives at the last song", (shown_names(b).get(4994), (b.t - t) / 500 < 30), ("4995 SONG NUMBER 4995", True))
    return ok


PARTS = dict(names=names, keys=keys, thousands=thousands, folders=folders, bank=bank, loading=loading, others=others, surroundings=surroundings, playing=playing)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
