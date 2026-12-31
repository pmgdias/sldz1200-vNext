"""Settings of the new firmware: their page in the FUNCTION menu, the word in the EEPROM, and pitch bend with TYPE - and +.

    python test_settings.py [part ...] [--save FOLDER]        --save: writes the pictures as PNG files (needs the package pillow)
"""
import struct
import sys

from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP

import test_browse
from test_browse import ANGLE, BROWSER, EXECUTE, MAIN, MINUS, NEXT, PLUS, PREVIOUS, VINYL
from test_card import expect
from test_measure import symbols
from test_names import NEW, OLD, Screen, far

FUNCTION, TYPE_PLUS, TYPE_MINUS, BLOCK, SPEED = 0x1D, 0x1018, 0x1019, 0x1FF0, 0x9115C4
OFF, ONE, TWO, FOUR = 2, 1, 3, 0                                # the two lowest bits of the word
WITH_ORIGINAL = 0xFFFFFFEF                                      # bit 4: PITCH LOCK


class Unit(Screen):
    """with an EEPROM that remembers, and with the speed that the main loop gives to the player"""
    HALO = True                                                # as the word in the EEPROM says

    def __init__(self, word=0xFFFFFFFF, **k):
        self.memory, self.writes, self.mode = bytearray(b"\xFF" * 0x2000), [], None
        struct.pack_into("<4I", self.memory, BLOCK, 44, 1, 0, word)
        super().__init__(**{"track": 1, **k})
        self.stubs[self.at["platter_set_mode"]] = self.speeds   # these two are replaced already
        self.stubs[self.at["eeprom_write"]] = self.store
        self.uc.mem_write(self.at["panel_loaded"], b"\1\0")       # the playback task, which is not there, has read the EEPROM

    def eeprom(self, to, address, n, _):
        self.uc.mem_write(to, bytes(self.memory[address:address + n]))
        return 0

    def store(self, source, address, n, _):
        self.memory[address:address + n] = self.uc.mem_read(source, n)
        self.writes.append((address, n))
        return 0

    def run(self, ms):
        super().run(ms)
        self.call(self.at["cfg_save_if_dirty"])                 # in every pass of the real main loop

    def speeds(self, follow, nominal, low, high):
        self.mode = [struct.unpack("<i", struct.pack("<I", v))[0] for v in (nominal, low, high)]
        return 0

    def speed(self):
        self.call(SPEED)
        return self.mode[0]

    def hold(self, key, on=1):
        self.call(self.at["prop_set"], 0x04000000 | key, on)
        self.run(20)

    def menu(self):
        self.hold(ANGLE)
        self.run(2200)
        self.hold(ANGLE, 0)
        self.run(50)

    @property
    def word(self):
        return struct.unpack_from("<I", self.memory, BLOCK + 12)[0]


def speed(tempo):
    return tempo * 2048 // 10000


def near(a, b):
    return abs(a - b) <= 1


def bend():
    ok = True
    for sc in (OLD, NEW):
        u = Unit(sc=sc)
        for tempo in (10000, 11600, 8400):
            u.set(8, tempo)
            got = [u.speed()]
            for key in (TYPE_PLUS, TYPE_MINUS):
                u.hold(key)
                got.append(u.speed())
                u.hold(key, 0)
            got.append(u.speed())
            want = [tempo, tempo + 200, tempo - 200, tempo] if sc == NEW else [tempo] * 4
            ok &= expect(f"{'new' if sc == NEW else 'original'}, tempo {tempo / 100 - 100:+.0f} %: released, TYPE +, TYPE -, released", all(near(g, speed(w)) for g, w in zip(got, want)), True)
    u.set(8, 10600)
    u.set(9, 1)
    u.hold(TYPE_PLUS)
    ok &= expect("RESET on: from normal speed", near(u.speed(), speed(10200)), True)
    u.hold(TYPE_MINUS)
    ok &= expect("  both keys: no bend", u.speed(), 2048)
    u.hold(TYPE_PLUS, 0)
    ok &= expect("  only TYPE -", near(u.speed(), speed(9800)), True)
    u.hold(TYPE_MINUS, 0)
    u.set(9, 0)
    ok &= expect("  released, RESET off", near(u.speed(), speed(10600)), True)
    u.hold(TYPE_PLUS)
    u.set(0x11, 1)
    ok &= expect("reverse: faster backwards", near(u.speed(), -speed(10800)), True)
    u.set(0x11, 0)
    u.set(0, 0)
    ok &= expect("pause: stands still", u.speed(), 0)
    u.set(0, 1)
    u.hold(TYPE_PLUS, 0)
    u.set(8, 15000)
    u.hold(TYPE_PLUS)
    ok &= expect("+50 %: no more than that", near(u.speed(), speed(15000)), True)
    u.hold(TYPE_PLUS, 0)
    u.set(8, 10000)
    platter = 2048                                             # it keeps its speed, and has to stay inside the window in which SC ignores it
    for word, size in ((0xFFFFFFFC | FOUR, 400), (0xFFFFFFFC | ONE, 100), (0xFFFFFFFC | OFF, 0), (0xFFFFFFFF, 200)):
        u = Unit(word)
        got = []
        for tempo in (8400, 10000, 11600):
            platter = speed(tempo)
            u.set(8, tempo)
            for key, sign in ((TYPE_PLUS, 1), (TYPE_MINUS, -1)):
                u.hold(key)
                v = u.speed()
                got.append(near(v, speed(tempo + sign * size)) and u.mode[1] < platter < u.mode[2])
                u.hold(key, 0)
        ok &= expect(f"setting {size / 100:.0f} %: right size, and the platter stays in the window", got, [True] * 6)
    return ok


def effects():
    """with an effect on, TYPE - and + choose its type as before"""
    ok = True
    for name, switch, kind in (("VINYL SIM", 0x1F, 0x20), ("DYNAMIC FX", 0x21, 0x22)):
        seen = []
        for sc in (NEW, OLD):
            u = Unit(sc=sc)
            u.set(switch, 1)
            u.set(0x59, 1 if switch == 0x1F else 2)
            u.run(100)
            u.press(TYPE_PLUS, TYPE_PLUS, TYPE_PLUS, TYPE_MINUS)
            u.hold(TYPE_PLUS)
            seen.append((u.screen, u.get(kind), u.speed()))
        ok &= expect(f"{name} on: as in the original, no bend", (seen[0] == seen[1], seen[0][2]), (True, 2048))
    u = Unit()
    u.hold(TYPE_PLUS)
    u.press(VINYL)
    u.hold(TYPE_PLUS, 0)
    ok &= expect("effect switched on while the key is held: ends with the key", u.speed(), 2048)
    u = Unit()
    u.press(EXECUTE)
    u.hold(TYPE_MINUS)
    ok &= expect("in the song browser, too", (u.screen, near(u.speed(), speed(9800))), (BROWSER, True))
    u.hold(TYPE_MINUS, 0)
    return ok


def menu():
    u, old = Unit(), Unit(sc=OLD)
    for x in (u, old):
        x.menu()
    ok = expect("FUNCTION menu opens as before", (u.screen, u.picture == old.picture), (FUNCTION, True))
    for x in (u, old):
        x.press(PREVIOUS)
    first = old.picture
    ok &= expect("  auto cue level as before", u.picture == first, True)
    for x in (u, old):
        x.press(MINUS, PLUS)
    ok &= expect("  and can be changed", (u.picture == old.picture, u.get(0x1E) == old.get(0x1E)), (True, True))
    u.press(PREVIOUS)
    u.shot("settings")
    page = u.picture
    ok &= expect("down once more: the new page", (u.screen, page != first, 0 < far(u, (0, 104)) < 62.5), (FUNCTION, True, True))
    levels, word = [], []
    for key in (PLUS, PLUS, MINUS, MINUS, MINUS, MINUS):
        u.press(key)
        word.append(u.word & 3)
    ok &= expect("  + and - step through 1, 2, 4 % and off, and stop at the ends", word, [FOUR, FOUR, TWO, ONE, OFF, OFF])
    ok &= expect("  the other bits and settings stay", (u.word >> 2, struct.unpack_from("<3I", u.memory, BLOCK)), (0x3FFFFFFF, (44, 1, 0)))
    ok &= expect("  contrast and level are not touched", (u.get(0x0D), u.get(0x1E) == old.get(0x1E)), (44, True))
    u.press(NEXT)
    ok &= expect("up: auto cue level again", u.picture == old.picture, True)
    for x in (u, old):
        x.press(NEXT)
    ok &= expect("  contrast", u.picture == old.picture, True)
    u.press(PREVIOUS, PREVIOUS)
    u.run(3500)
    ok &= expect("stays open for 4.8 s", u.screen, FUNCTION)
    u.run(2000)
    ok &= expect("  then the main screen", u.screen, MAIN)
    u.menu()
    u.press(PREVIOUS, PREVIOUS)
    u.hold(ANGLE)
    u.hold(ANGLE, 0)
    u.run(100)
    ok &= expect("DISPLAY ANGLE closes it, angle as before", (u.screen, u.get(0x0E)), (MAIN, 1))
    again = Unit(u.word)
    ok &= expect("switched off and on: still off", (again.hold(TYPE_PLUS), again.speed()), (None, 2048))
    for angle, word in [(a, w) for a in range(4) for w in (0xFFFFFFFF, WITH_ORIGINAL)]:                  # the longest texts have to be among them
        u = Unit(word)
        u.set(0x0E, angle)
        u.menu()
        u.press(PREVIOUS, PREVIOUS)
        name = "ORIGINAL" if word == WITH_ORIGINAL else "NEW"
        u.shot(f"settings angle {angle} {name}")
        ok &= expect(f"angle {angle}, {name}: opens", u.screen, FUNCTION)
        page, seen, hidden = bytes(u.uc.mem_read(u.at["lcd_base_layer"], 0x4000)), u.picture, 0
        for y in range(42, 128):                               # everything below the title
            hidden += sum(page[128 * y + x] != 0 and seen[128 * y + x] != page[128 * y + x] for x in range(128))
        ok &= expect("  dots of the text hidden by the key legend", hidden, 0)
        u.run(6000)
    return ok


def lock():
    """PITCH LOCK: NEW from the start, ORIGINAL if wanted, and what a unit with 1.1.005 or 1.1.006 has stored"""
    asked = lambda u: u.call(symbols()["setting"], 2)
    ok = True
    for what, word in (("after INITIALIZE", 0xFFFFFFFF), ("NEW (TEST) chosen in 1.1.006", 0xFFFFFFF7), ("the same with PITCH BEND 4 % and WHOLE CARD", 0xFFFFFFF0)):
        u = Unit(word)
        ok &= expect(f"{what}: the new pitch lock", asked(u), 1)
        u.menu()
        u.press(PREVIOUS, PREVIOUS, PREVIOUS, PREVIOUS)
        new = u.picture
        u.press(PLUS)
        ok &= expect("  + changes nothing", (u.word, u.picture == new), (word, True))
        u.press(MINUS)
        ok &= expect("  - : the original, the other settings stay", (u.word, asked(u), u.picture != new), (word & ~16, 0, True))
        again = Unit(u.word)
        ok &= expect("  switched off and on: still the original", asked(again), 0)
        u.press(PLUS)
        ok &= expect("  + : the new one again", (u.word, asked(u), u.picture == new), (word, 1, True))
    return ok


def second():
    """the second page: size of the beat jump, how the key is written, and the main screen"""
    down = [PREVIOUS] * 5
    ok, asked = True, lambda u, i: u.call(symbols()["setting"], i)
    u = Unit()
    ok &= expect("after INITIALIZE: 16 beats, Gm, HALO", (asked(u, 3), asked(u, 4), asked(u, 5)), (3, 1, 1))
    u.menu()
    u.press(*down[:4])
    first = u.picture
    u.press(PREVIOUS)
    page = u.picture
    u.shot("settings 2")
    ok &= expect("one more line down: another page", (u.screen, page != first, 0 < far(u, (0, 104)) < 62.5), (FUNCTION, True, True))
    seen = []
    for key in (PLUS, MINUS, MINUS, MINUS, MINUS, PLUS, PLUS, PLUS, PLUS):
        u.press(key)
        seen.append(u.word >> 5 & 3)
    ok &= expect("  + and - step through 2, 4, 8, 16 beats and stop at the ends", seen, [3, 2, 1, 0, 0, 1, 2, 3, 3])
    ok &= expect("  the other settings stay", (u.word, u.picture == page), (0xFFFFFFFF, True))
    u.press(PREVIOUS, MINUS)
    ok &= expect("key as 6A", (u.word, asked(u, 4)), (0xFFFFFF7F, 0))
    u.press(PREVIOUS, MINUS, MINUS)
    ok &= expect("main screen CLASSIC", (u.word, asked(u, 5)), (0xFFFFFE7F, 0))
    u.press(PREVIOUS)
    ok &= expect("  this is the last line", u.screen, FUNCTION)
    u.press(PLUS, NEXT, PLUS, NEXT, NEXT)
    ok &= expect("up again: the first page", (u.word, u.picture == first), (0xFFFFFFFF, True))
    for angle in range(4):
        u = Unit()
        u.set(0x0E, angle)
        u.menu()
        u.press(*down)
        u.shot(f"settings 2 angle {angle}")
        page, picture = bytes(u.uc.mem_read(u.at["lcd_base_layer"], 0x4000)), u.picture
        hidden = sum(page[i] != 0 and picture[i] != page[i] for i in range(42 * 128, 0x4000))
        ok &= expect(f"angle {angle}: dots of the text hidden by the key legend", hidden, 0)
    return ok


def surroundings():
    u = Unit()
    allowed = [(0x4000, 0x3C00), (u.at["lcd_bmp_file"], 2110), (u.at["lcd_base_layer"], 0x4000), (0x17C0000 - 0x2000, 0x2000), (0x18D4B40, 0x28000), (u.at["cfg_block"] + 12, 4), (u.at["cfg_dirty"], 1),
               (u.at["prop_values"] + 4 * 0x18, 4), (u.at["ui_function_row"], 2)] + test_browse.hidden(u)
    wrong = set()

    def written(uc, access, address, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if (0x2811E0 <= pc < 0x290000 or 0x4000 <= pc < 0x7C00) and (address % size or not any(start <= address and address + size <= start + n for start, n in allowed)):
            wrong.add((hex(pc), hex(address)))
    u.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    u.lowest = 0x17C0000
    u.writes.clear()
    for key in (TYPE_PLUS, TYPE_MINUS):
        u.hold(key)
        u.speed()
        u.hold(key, 0)
    ok = expect("bending writes nothing into the EEPROM", u.writes, [])
    u.menu()
    u.press(PREVIOUS, PREVIOUS, PLUS, MINUS, NEXT, NEXT)
    ok &= expect("writes outside its own memory", wrong, set())
    print(f"         {0x17C0000 - u.lowest} bytes of the stack used")
    ok &= expect("EEPROM: only the settings block, once for every change", (set(u.writes), len(u.writes)), ({(BLOCK, 16)}, 2))
    return ok & expect("less than 2 KB of the stack used (8 KB are there)", u.lowest > 0x17C0000 - 2048, True)


PARTS = dict(bend=bend, effects=effects, menu=menu, lock=lock, second=second, surroundings=surroundings)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        test_browse.FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
