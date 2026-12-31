"""Cue pads and loop follow the song. SC's original settings, keys, player requests and EEPROM code run together with the new code; the card is a dictionary, and in the part
"together" the complete MD program with a card.

    python test_points.py [part ...] [--save FOLDER]        --save: writes the pictures as PNG files (needs the package pillow)
"""
import struct
import sys

from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

import test_browse
from test_browse import BROWSER, EXECUTE, MAIN, MINUS, PLUS, PREVIOUS, shown_names, song
from test_card import expect
from test_settings import Unit

NOT_POSSIBLE, MISSING, READY, LOCKED, FAILED = range(5)
NONE = 0xFFFFFF
FIRST = (0x2B, 0x2E, 0x31, 0x34, 0x24, 0x27)                  # pads 1 to 4, beginning and end of the loop
A, B = [100, NONE, 300, NONE, 500, 700], [NONE, 222, NONE, NONE, NONE, NONE]
EMPTY = [NONE] * 6


class Points(Unit):
    def __init__(self, state=READY, card=None, **k):
        start = k.get("playing", 1) and state == MISSING       # MD does not answer until the song plays: before, the unit is in pause
        self.state, self.card, self.got, self.known, self.orders, self.delay, self.asked_song = state, dict(card or {}), {}, None, [], 1, None
        self.jobs, self.loading = [], 10 ** 9 if start else 0
        super().__init__(**k)
        self.loading = 0
        for name in ("play_req_replace_cue", "play_req_store_cue", "play_req_loop_set", "play_req_loop_off", "play_req_loop_start"):
            self.stubs[self.at[name]] = lambda *a, name=name: self.jobs.append((name[9:],) + tuple(x & 0xFFFFFFFF for x in a)) or 0

    def storage(self, code, word, value):
        if self.loading:
            self.loading -= 1
            return bytes(32)
        self.orders.append((code, song(word), value))
        if code == 0x21 and self.state == MISSING:
            self.state, self.loading = self.after, 4
            return (b"S\1" + bytes([MISSING])).ljust(32, b"\0")
        if code == 0x22:
            if self.asked_song != word:
                self.asked_song, self.wait = word, self.delay
            self.wait -= 1
            if self.wait >= 0:
                return b"P\1".ljust(32, b"\0")
            return (b"P\1\1" + b"".join(p.to_bytes(3, "little") for p in self.card.get(song(word), EMPTY))).ljust(32, b"\0")
        if 0x28 <= code <= 0x2D:
            self.got[code - 0x28] = (word, value & NONE)
        if code == 0x2E:
            assert len(self.got) == 6 and all(w == word for w, _ in self.got.values()), "incomplete, or from different songs"
            if self.state == READY and not self.broken:
                self.card[song(word)] = [self.got[i][1] for i in range(6)]
            elif self.broken:
                self.state = FAILED
            self.got = {}
        return (b"S\1" + bytes([self.state])).ljust(32, b"\0")

    broken, after = False, READY

    @property
    def points(self):
        """as the original sees them: position, or NONE; a point in another song would be a mistake"""
        out = []
        for i in FIRST:
            at = self.get(i + 2)
            out.append(NONE if at >= NONE else at if (self.get(i), self.get(i + 1)) == (self.get(4), self.get(5)) else ("other song", self.get(i), self.get(i + 1), at))
        return out

    def press_point(self, i, at):
        for k, v in enumerate((self.get(4), self.get(5), at) if at < NONE else (0, 0, 0xFFFFFFFF)):
            self.set(FIRST[i] + k, v)

    def go(self, n, ms=1200):
        self.set(4, n // 999)
        self.set(5, n % 999)
        self.set(6, 0)
        self.run(ms)


def follow():
    u = Points(card={1: A, 2: B})
    u.run(1500)
    ok = expect("the first song brings its points", u.points, A)
    u.jobs.clear()
    u.go(2)
    ok &= expect("next song: its own", u.points, B)
    ok &= expect("  the player gets pad 2 of this song", any(j[2:4] == (0, 2) and 222 in j for j in u.jobs), True)
    u.go(3)
    ok &= expect("a song without points: empty", u.points, EMPTY)
    u.go(1)
    ok &= expect("back: the points are there again", u.points, A)
    ok &= expect("  nothing was stored", [o for o in u.orders if o[0] >= 0x28], [])
    u.orders.clear()
    for n in (2, 3, 4, 5, 1, 2):                               # track key held
        u.go(n, 60)
    u.run(1000)
    ok &= expect("quick changes: MD is asked for the last song only, points are right", ({o[1] for o in u.orders if o[0] == 0x22}, u.points), ({2}, B))
    u.set(0x23, 1)
    u.go(1)
    ok &= expect("a running loop ends with the song", u.get(0x23), 0)
    songs = [("", f"Song {i}") for i in range(1200)]
    u = Points(card={998: A, 999: B, 1100: A}, songs=songs, track=998)
    u.run(1500)
    got = [u.points]
    for n in (999, 1100):
        u.go(n)
        got.append(u.points)
    return ok & expect("songs 999, 1000 and 1101", got, [A, B, A])


def change():
    u = Points(card={1: A})
    u.run(1500)
    u.press_point(1, 1234)
    u.run(300)
    ok = expect("a new pad: not stored at once", u.card[1], A)
    u.run(1200)
    a = A[:1] + [1234] + A[2:]
    ok &= expect("  but a moment later", (u.card[1], u.points), (a, a))
    u.orders.clear()
    u.run(3000)
    ok &= expect("  and only once", u.orders, [])
    for i, at in ((4, 510), (4, 520), (4, 530), (5, 710)):     # trimming the loop
        u.press_point(i, at)
        u.run(200)
    u.run(1500)
    ok &= expect("loop trimmed: stored when it is finished", (u.card[1][4:], len([o for o in u.orders if o[0] == 0x2E]) <= 2), ([530, 710], True))
    u.press_point(0, NONE)
    u.press_point(2, NONE)
    u.run(1500)
    ok &= expect("pads erased", u.card[1], [NONE, 1234, NONE, NONE, 530, 710])
    u.press_point(3, 4321)
    u.run(12)
    u.go(2, 20)
    u.run(1500)
    ok &= expect("song changed right after a pad was set: stored for the old song, not for the new one", (u.card[1][3], u.card.get(2), u.points), (4321, None, EMPTY))
    u = Points(card={1: A, 2: B})
    u.delay = 8
    u.run(3000)
    u.go(2, 100)
    u.press_point(0, 55)
    u.run(3500)
    ok &= expect("a pad that is set before the stored ones arrive counts more", (u.points, u.card[2]), ([55, 222] + [NONE] * 4,) * 2)
    return ok


def record(u):
    """points of the present card in the EEPROM: 16 points of 10 or 6 bytes behind the medium table"""
    n = u.call(u.at["panel_find_current"])
    raw = u.memory[0x166 + 156 * n:0x166 + 156 * n + 56]
    return [int.from_bytes(raw[o + 3:o + 6], "big") for o in (0x10, 0x1A, 0x24, 0x2E, 0x00, 0x0A)]


class Stored(Points):
    """the EEPROM code runs, too"""

    def run(self, ms):
        for _ in range(max(1, ms // 48)):
            super().run(min(ms, 48))
            self.call(0x91C134)                                # panel_save_changes


def eeprom():
    u = Stored(state=NOT_POSSIBLE)
    u.set(0x400B, 0)                                           # inserted again, now that the EEPROM has been read
    u.run(200)
    u.set(0x400B, 1)
    u.run(1500)
    u.go(1)                                                    # a card that was inserted begins with the first song
    for i, at in enumerate((11, 22, 33, 44, 55, 66)):
        u.press_point(i, at)
    u.run(600)
    whole = [11, 22, 33, 44, 55, 66]
    ok = expect("card that cannot store: as in the original, in the EEPROM", record(u), whole)
    u.state = READY
    u.card = {1: A, 2: B}
    u.set(0x400B, 0)
    u.run(200)
    u.set(0x400B, 1)
    u.run(2000)
    u.go(1)
    ok &= expect("card with the file: points of the song", u.points, A)
    u.writes.clear()
    for n in (2, 1, 3, 1):
        u.go(n)
    u.press_point(1, 99)
    u.run(1500)
    ok &= expect("  the EEPROM keeps the points for the whole card, and is not written", (record(u), u.writes), (whole, []))
    u.uc.mem_write(u.at["cfg_block"] + 12, struct.pack("<I", 0xFFFFFFFB))       # menu: WHOLE CARD
    u.run(600)
    ok &= expect("switched to WHOLE CARD in the menu: they are back", u.points, whole)
    u.press_point(0, 12)
    u.run(1000)
    ok &= expect("  and go into the EEPROM again, not onto the card", (record(u)[0], u.card[1]), (12, [100, 99, 300, NONE, 500, 700]))
    u.uc.mem_write(u.at["cfg_block"] + 12, struct.pack("<I", 0xFFFFFFFF))
    u.run(1500)
    return ok & expect("switched to EACH SONG: those of the song", u.points, [100, 99, 300, NONE, 500, 700])


def question():
    u = Points(state=MISSING)
    u.run(3000)
    ok = expect("while a song plays, nothing is asked", (u.screen, [o for o in u.orders if o[0] == 0x21]), (MAIN, []))
    u.set(0, 0)
    u.run(600)
    u.shot("question")
    ok &= expect("in pause: the question", u.screen, BROWSER)
    u.press(PLUS)
    ok &= expect("  NO: back, nothing ordered", (u.screen, [o for o in u.orders if o[0] == 0x21]), (MAIN, []))
    u.press_point(0, 5)
    u.run(3000)
    ok &= expect("  not asked again, pads work as in the original", (u.screen, u.points[0], [o for o in u.orders if o[0] >= 0x28]), (MAIN, 5, []))
    u.press(EXECUTE)
    ok &= expect("  EXECUTE opens the songs", (u.screen, shown_names(u).get(1)), (BROWSER, "SECOND FLOOR"))
    u.press(EXECUTE)
    u.set(0x400B, 0)
    u.run(200)
    u.set(0x400B, 1)
    u.run(1500)
    ok &= expect("card inserted again: asked again", u.screen, BROWSER)
    u.run(16000)
    ok &= expect("  no answer for 15 s: the same as NO", (u.screen, [o for o in u.orders if o[0] == 0x21]), (MAIN, []))
    for after, page in ((READY, None), (FAILED, "not created")):
        u = Points(state=MISSING, playing=0, card={1: A})
        u.after = after
        u.run(1500)
        u.press(MINUS)
        ok &= expect("YES: ordered once", [o[0] for o in u.orders if o[0] == 0x21], [0x21])
        u.set(0x400B, 0)                                       # MD loads the card again
        u.run(2500)
        u.set(0x400B, 1)
        u.run(1000)
        u.go(1, 3000)
        if page:
            u.shot(page)
            ok &= expect("  it did not work: message", u.screen, BROWSER)
            u.press(EXECUTE)
            ok &= expect("  closes", u.screen, MAIN)
        else:
            ok &= expect("  then the points of the song", (u.screen, u.points), (MAIN, A))
    for angle in range(4):
        u = Points(state=MISSING, playing=0)
        u.set(0x0E, angle)
        u.run(1500)
        u.shot(f"question angle {angle}")
        ok &= expect(f"angle {angle}: asked", u.screen, BROWSER)
    return ok


def trouble():
    u = Points(card={1: A})
    u.run(1500)
    u.broken = True
    u.press_point(1, 1234)
    u.run(3000)
    u.shot("not saved")
    ok = expect("the card cannot be written: message, the points stay for now", (u.screen, u.points[1]), (BROWSER, 1234))
    u.press(EXECUTE)
    u.orders.clear()
    u.press_point(2, 4)
    u.run(3000)
    ok &= expect("  once, and then no more attempts", (u.screen, u.orders), (MAIN, []))
    for what, p, v in (("audio CD", 2, 0), ("CD selected", 0x12, 0), ("CD PLAYER mode", 0x13, 1)):
        u = Points(card={1: A})
        u.set(p, v)
        u.orders.clear()
        u.press_point(0, 9)
        u.run(3000)
        ok &= expect(f"{what}: MD is not asked", u.orders, [])
    u = Points(ask=lambda code, a: 0, card={1: A})
    u.run(4000)
    u.press_point(0, 9)
    u.run(2000)
    ok &= expect("MD of an older version: as in the original", (u.screen, u.points[0]), (MAIN, 9))
    asked = []
    u = Points(card={1: A})
    u.run(1500)
    u.ask = lambda code, a: asked.append(code)                 # MD falls silent
    u.press_point(0, 9)
    u.run(2000)
    u.go(2, 8000)
    ok &= expect("MD falls silent: one question of this code without an answer, not one after the other", len([c for c in asked if c == 0x0A]) <= 11, True)
    u = Points(card={1: A})
    u.run(1500)
    u.lowest = 0x17C0000
    allowed = [(0x4000, 0x3C00), (u.at["lcd_bmp_file"], 2110), (u.at["lcd_base_layer"], 0x4000), (u.at["lcd_overlay_layer"], 0x1000), (0x17C0000 - 0x2000, 0x2000), (u.at["panel_dirty"] + 13, 6), (0x18D4B40, 0x28000)] + test_browse.hidden(u)
    wrong = set()

    def written(uc, access, address, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if (0x2811E0 <= pc < 0x290000 or 0x4000 <= pc < 0x7C00) and (address % size or not any(start <= address and address + size <= start + n for start, n in allowed)):
            wrong.add((hex(pc), hex(address)))
    u.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    for n in (2, 1, 3):
        u.go(n)
        u.press_point(0, 100 + n)
        u.press(EXECUTE, PREVIOUS)
        u.run(1000)
    print(f"         {0x17C0000 - u.lowest} bytes of the stack used")
    return ok & expect("writes outside its own memory; points right with the browser in between", (wrong, u.card), (set(), {1: [101] + A[1:], 2: [102] + EMPTY[1:], 3: [103] + EMPTY[1:]}))


def together():
    """with MD's complete program and a card: question, YES, points, another start"""
    from test_storage import card, card_again, fill, same_music, start, volume
    v = fill(volume("exFAT", 256), 4)
    c = card(v)
    md = start(c)

    class Real(Points):
        def answer(self, code, a):
            if code == 0x0A:
                return md.command(code, a, 0, self.part).ljust(32, b"\0")
            return 0
    songs = [("", f"{i} song") for i in range(4)]
    u = Real(songs=songs, playing=0)

    def both(ms):
        for _ in range(ms // 50):
            u.run(50)
            md.run(ms=50)
    both(1500)
    ok = expect("question", u.screen, BROWSER)
    u.press(MINUS)
    for _ in range(100):
        both(100)
        if md.command(0, 0x1000000) == 0:
            break
    both(2000)
    for i, at in ((0, 100), (3, 400), (4, 50), (5, 90)):
        u.press_point(i, at)
    both(2000)
    want = [100, NONE, NONE, 400, 50, 90]
    u.go(2)
    both(1500)
    ok &= expect("song 3 has none", u.points, EMPTY)
    u.press_point(1, 7)
    both(1500)
    u.go(1)
    both(1500)
    ok &= expect("song 2 again", u.points, want)
    md = start(card_again(c))
    u = Real(songs=songs, track=2)
    both(2000)
    got = [u.points]
    u.go(1)
    both(1500)
    ok &= expect("switched off and on: songs 3 and 2", got + [u.points], [[NONE, 7] + [NONE] * 4, want])
    return ok & expect("the music on the card is untouched", same_music(v, c.disk), True)


PARTS = dict(follow=follow, change=change, eeprom=eeprom, question=question, trouble=trouble, together=together)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        test_browse.FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
