"""The measurement page: figures of MD while music plays, decoder test and card test, and the page of SC.

    python test_measure.py [part ...] [--save FOLDER]      --save: writes the pictures as PNG files (needs the package pillow)
"""
import struct
import sys

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

import test_browse
from sdmodel import Card
from test_browse import ANGLE, BROWSER, EXECUTE, MAIN, MINUS, NEXT, PLUS, PREVIOUS, Browser
from test_card import SD, expect, mp3
from test_events import FastDecoder, busy
from test_wav import get, noise, unit, wav

PLAYING, DECODER, DECODER_DONE, NO_MP3, CARD, CARD_DONE, FAILED = range(7)
NAMES = "mark state percent kbps rate wav speed lowest decode decode_max a a_max b b_max errors retries lines"


def figures(u, code=0x10, track=0, place=0):
    r = u.command(0x0A, SD | track, 0, code | place << 8)
    return dict(zip(NAMES.split(), struct.unpack("<BBHHBB11H", r[:30])))


def wait(u, state, ms=60000):
    """asks every half second, like the page. Returns the figures and the slowest answer"""
    slowest = 0
    for _ in range(ms // 500):
        f = figures(u)
        slowest = max(slowest, u.took)
        if f["state"] != state:
            break
        u.run(ms=500)
    return f, slowest


def near(value, want, part=0.1): return abs(value - want) <= part * want


class Decoder12(FastDecoder):
    """every fourth frame takes longer"""
    n = 0

    def decode(self, data, size, flag):
        self.n += 1
        return bytes(size), 20000 if self.n % 4 == 0 else 12000


def one(u, track, first, count):
    """a request, and the speed at which it is really served: playing time / time"""
    t = u.t
    u.command(5, SD | track, first, count)
    u.run(lambda: not busy(u), 8000)
    speed = count / 75 / ((u.t - t) / 1e6)
    u.run(ms=250)
    return speed


# The simulator looks after the decoder once per millisecond, so a frame seems to take 1 to 2 ms longer than Decoder12 says. The unit does not add this
FRAME = range(140, 165)


def playing():
    """figures while music plays"""
    u, _ = unit([("1.mp3", mp3(3000, 320)), ("2.wav", wav(noise(588 * 900))), ("3.mp3", mp3(1500, 128, 48000)), ("4.mp3", mp3(1500, vbr=lambda i: (128, 320, 192, 224)[i % 4]))], Decoder12)
    u.command(0x0B, SD | 0)
    f = figures(u, 0x11)
    ok = expect("nothing has played", (f["mark"], f["state"], f["speed"], f["decode"], f["errors"]), (77, PLAYING, 0, 0, 0))
    real = [100 * one(u, 0, 150 * i, 150) for i in range(3)]
    f = figures(u)
    print(f"         {f}, really {[round(r) for r in real]}")
    ok &= expect("song", (f["kbps"], f["rate"], f["wav"]), (320, 0, 0))
    ok &= expect("time per frame, 14 ms on average, 20 at most", (f["decode"] in FRAME, 20 <= f["decode_max"] <= 24), (True, True))
    ok &= expect("speed as measured from outside, average and lowest", (near(f["speed"], sum(real) / 3, 0.05), near(f["lowest"], min(real), 0.05)), (True, True))
    ok &= expect("card: KB/s and longest read of 32 KB", (f["a"] > 500, 2 <= f["a_max"] < 60), (True, True))
    one(u, 0, 900, 35)
    ok &= expect("a short request does not count", figures(u)["lowest"], f["lowest"])
    figures(u, 0x11)
    real = 100 * one(u, 1, 0, 150)
    f = figures(u, track=1)
    ok &= expect("WAV: song, no decoder, speed", (f["kbps"], f["wav"], f["decode"], f["speed"] > 350, near(f["speed"], real, 0.05)), (1411, 2, 0, True, True))
    for i in (2, 3):
        u.command(0x0B, SD | i)
    return ok & expect("the other songs", [(figures(u, track=i)["kbps"], figures(u, track=i)["rate"]) for i in (2, 3)], [(128, 1), (0, 0)])


def quick(files, decoder=Decoder12):
    u, _ = unit(files, decoder)
    u.poll_step = 100.0                                        # waiting loops in larger steps: a test decodes for a long time
    return u


def decoder():
    """the decoder test"""
    u = quick([("1.mp3", mp3(4000, 320))])
    one(u, 0, 0, 75)
    del u.sectors[:], u.decoded[:]
    ok = expect("begins", figures(u, 0x12, 0, 1000)["state"], DECODER)
    f, slowest = wait(u, DECODER)
    first, last = u.decoded[0][0], u.decoded[-1][0]
    print(f"         {(last - first) / 1e6:.1f} s: {f}")
    ok &= expect("30 s of music", (f["state"], f["percent"], len(u.decoded) in range(1140, 1160)), (DECODER_DONE, 100, True))
    ok &= expect("speed as measured from outside", near(f["speed"], 3000 / ((last - first) / 1e6), 0.05), True)
    ok &= expect("time per frame", (f["decode"] in FRAME, 20 <= f["decode_max"] <= 24), (True, True))
    ok &= expect("nothing of it goes to SC", len(u.sectors), 0)
    ok &= expect("answers meanwhile (SC waits 500 ms)", slowest < 100, True)
    u.run(ms=1000)
    ok &= expect("the result stays", figures(u), f)
    got, bits = get(u, 0, 150, 100)
    ok &= expect("then the song goes on", (len(got), bits), (100, {0}))
    return ok & expect("begin again: back to the figures of playing", figures(u, 0x11)["state"], PLAYING)


def interrupted():
    """requests during the decoder test, and breaking it off"""
    u = quick([("1.mp3", mp3(500, 320)), ("2.wav", wav(noise(588 * 300))), ("3.mp3", mp3(300, 128))])
    figures(u, 0x12)
    ok = True
    for k in range(4):
        u.run(ms=700)
        t = u.t
        got, bits = get(u, k % 3, 100 + 20 * k, 40)
        ok &= expect(f"request during the test, track {k % 3 + 1}: served first", (len(got), bits, (u.t - t) / 1000 < 1600), (40, {0}, True))
        ok &= expect("  the test goes on", figures(u)["state"], DECODER)
    f, _ = wait(u, DECODER)
    ok &= expect("  and gives a sensible result", (f["state"], 145 < f["speed"] < 188), (DECODER_DONE, True))
    figures(u, 0x12)
    u.run(ms=1000)
    ok &= expect("broken off", figures(u, 0x11)["state"] in (PLAYING, DECODER), True)
    u.run(ms=700)
    ok &= expect("  ", figures(u)["state"], PLAYING)
    del u.decoded[:]
    u.run(ms=500)
    ok &= expect("  the decoder is idle", len(u.decoded), 0)
    got, bits = get(u, 0, 0, 100)
    return ok & expect("  and plays", (len(got), bits), (100, {0}))


def songs():
    """the decoder test with other songs, from the first frame and from elsewhere"""
    u = quick([("1.mp3", mp3(300, 128)), ("2.mp3", mp3(300, 320, tag=b"ID3\3\0\0\0\0\x0F\x76" + bytes(2038))), ("3.wav", wav(noise(588 * 300))), ("4.mp3", mp3(400, 320, 48000)),
               ("5.mp3", mp3(400, vbr=lambda i: (128, 320, 192, 224)[i % 4])), ("6.mp3", b"\xFF\xF3\x84\x40" * 1000)])
    ok = True
    for i, (what, state) in enumerate((("without a tag: the first frame lies at position 0", DECODER_DONE), ("with a tag", DECODER_DONE), ("a WAV file", NO_MP3), ("48 kHz", DECODER_DONE),
                                       ("variable bit rate", DECODER_DONE), ("a file that cannot be played", NO_MP3))):
        while not u.command(0x0B, SD | i):
            pass
        figures(u, 0x12, i, 7000)
        f, _ = wait(u, DECODER, 15000)
        ok &= expect(what, (f["state"], state == NO_MP3 or 135 < f["speed"] < 188), (state, True))
    return ok


def stuck():
    """a decoder that no longer answers, and a card that is pulled out"""
    class Dead(FastDecoder):
        n = 0

        def decode(self, data, size, flag):
            self.n += 1
            return bytes(size), 12000 if self.n < 60 else 10 ** 9
    u = quick([("1.mp3", mp3(500, 320))], Dead)
    figures(u, 0x12)
    f, slowest = wait(u, DECODER, 10000)
    ok = expect("decoder does not answer: the test ends", (f["state"], slowest < 100), (FAILED, True))
    for code, what in ((0x12, "decoder test"), (0x13, "card test")):
        u = quick([("1.mp3", mp3(1000, 320))])
        figures(u, code)
        u.run(ms=1000)
        ok &= expect(f"{what} is running", figures(u)["state"], DECODER if code == 0x12 else CARD)
        u.host.card = None
        u.run(ms=3000)
        ok &= expect("  card pulled out: noticed", u.command(0, SD), 2)
        ok &= expect("  no figures", u.command(0x0A, SD, 0, 0x10)[:1], b"\0")
    return ok


def card():
    """the card test"""
    u, _ = unit([("1.mp3", mp3(500, 320))])
    c = u.host.card
    del c.reads[:]
    figures(u, 0x13)
    f, slowest = wait(u, CARD)
    print(f"         {f}")
    ok = expect("finished, without errors, nothing written", (f["state"], f["percent"], f["errors"], f["retries"], c.writes), (CARD_DONE, 100, 0, 0, 0))
    ok &= expect("four data lines", f["lines"], 4)
    big = [s for s, n in c.reads if n == 64]
    ok &= expect("64 reads of 32 KB in order, 64 all over the card", (len(big), [b - a for a, b in zip(big, big[1:64])] == [64] * 63, max(big) > 40000000, min(big[64:]) < 10000000), (128, True, True, True))
    want = 32000 / (0.3 + 64 * 1044 / 13.5e3)                  # the model: 0.3 ms until the card answers, four data lines at 13.5 MHz; the program needs time, too
    ok &= expect(f"KB/s: below the {want:.0f} of the model, above half of it", (want / 2 < f["a"] < want, want / 2 < f["b"] < want), (True, True))
    ok &= expect("answers meanwhile", slowest < 100, True)
    got, bits = get(u, 0, 0, 75)
    ok &= expect("then a song plays", (len(got), bits), (75, {0}))
    first = big[0]
    u, _ = unit([("1.mp3", mp3(500, 320))], bad={first + 700})
    figures(u, 0x13)
    f, _ = wait(u, CARD)
    ok &= expect("one bad sector: counted, the test goes on", (f["state"], f["errors"], f["retries"]), (CARD_DONE, 1, 3))
    u, _ = unit([("1.mp3", mp3(500, 320))], one_bit=True)
    figures(u, 0x13)
    f, _ = wait(u, CARD)
    ok &= expect("a card with only one working line", (f["state"], f["lines"]), (CARD_DONE, 1))
    u, _ = unit([("1.mp3", mp3(500, 320))], bad=set(range(first + 700, first + 4096)))
    figures(u, 0x13)
    f, _ = wait(u, CARD)
    return ok & expect("many: ends", (f["state"], f["errors"]), (FAILED, 4))


# ---- the page

class Lines(list):
    """0 and O are the same letter in the small font"""
    def __getitem__(self, i): return Text(super().__getitem__(i))
    def __eq__(self, other): return [x.replace("0", "O") for x in self] == [x.replace("0", "O") for x in other]


class Text(str):
    __hash__ = str.__hash__
    def __eq__(self, other): return self.replace("0", "O") == other.replace("0", "O")


class Page(Browser):
    """SC's screens with an MD that gives fixed figures"""

    def __init__(self, songs=6, **k):
        self.codes, self.values = [], dict(state=PLAYING, percent=0, kbps=320, rate=0, wav=0, speed=146, lowest=131, decode=142, decode_max=17, a=812, a_max=45, b=0, b_max=0, errors=0, retries=0, lines=4)
        super().__init__([f"Song {i}" for i in range(songs)], **k)
        self.level(720)

    def level(self, blocks): self.uc.mem_write(self.at["play_ahead"], struct.pack("<i", blocks))

    def answer(self, code, a):
        if code == 0x0A and 0x10 <= self.part & 0xFF < 0x20:
            self.codes.append((self.part & 0xFF, a & 0xFFF, self.part >> 8))
            if self.part & 0xFF in (0x12, 0x13):
                self.values["state"] = DECODER if self.part & 0xFF == 0x12 else CARD
            elif self.part & 0xFF == 0x11:
                self.values["state"] = PLAYING
            return struct.pack("<BBHHBB11H", 77, *(self.values[k] for k in NAMES.split()[1:])).ljust(32, b"\0")
        return super().answer(code, a)

    def open(self):
        self.call(self.at["prop_set"], 0x04000000 | EXECUTE, 1)
        self.run(2300)
        self.call(self.at["prop_set"], 0x04000000 | EXECUTE, 0)
        self.run(200)

    @property
    def lines(self):
        """the seven rows as text"""
        p, angle, out = self.picture, self.get(0x0E), []
        if not Page.glyphs:
            Page.glyphs = {self.glyph(chr(c)): chr(c) for c in range(32, 91)}   # O replaces 0: they look the same
        glyphs = Page.glyphs
        for y in ROWS[angle == 2]:
            rows = [p[128 * (y + r):128 * (y + r + 1)] for r in range(7)]
            best = ""
            for x0 in range(5):                                # the text can begin at any column
                text = "".join(glyphs.get(tuple(bytes(row[x + i] for i in range(4)) for row in rows), "\1") for x in range(x0, 123, 5)).strip()
                inner = text.strip("\1 ")
                if "\1" not in inner and len(inner) > len(best):
                    best = inner
            out.append(best)
        return Lines(out)

    def glyph(self, c):
        g = self.call(self.small, ord(c))
        return tuple(bytes(g >> (27 - 4 * r - i) & 1 for i in range(4)) for r in range(7))

    small, glyphs = None, {}


ROWS = [26, 35, 44, 55, 66, 75, 84], [128 - y - 7 for y in (84, 75, 66, 55, 44, 35, 26)]


def symbols():
    import os
    import subprocess
    from test_card import IMAGE
    out = os.path.dirname(os.path.abspath(IMAGE))
    raw = open(os.path.join(out, "obj", "sc.elf"), "rb").read()                 # the symbol table of the new code
    shoff, = struct.unpack_from("<I", raw, 32)
    n, = struct.unpack_from("<H", raw, 48)
    heads = [struct.unpack_from("<10I", raw, shoff + 40 * i) for i in range(n)]
    table = next(h for h in heads if h[1] == 2)
    names = heads[table[6]]
    found = {}
    for o in range(table[4], table[4] + table[5], 16):
        name, value = struct.unpack_from("<2I", raw, o)
        found[raw[names[4] + name:raw.index(b"\0", names[4] + name)].decode()] = value
    return found


def page():
    Page.small = symbols()["small_glyph"]
    b = Page(track=2)
    b.open()
    b.shot("playing")
    ok = expect("EXECUTE held for 2 s: the page opens and MD begins to count", (b.screen, b.codes[0]), (BROWSER, (0x11, 2, 75 * 73)))
    b.run(600)
    want = ["320K 44.1K", "BUF 9.6 MIN 9.6", "SPEED 1.46 MIN 1.31", "DECODE 14.2 MAX 17", "CARD 812 MAX 45", "ERRORS 0 RETRY 0", "PAUSE FOR TESTS"]
    ok &= expect("while a song plays", b.lines, want)
    b.level(533)
    b.run(10)
    b.level(1003)
    b.run(600)
    ok &= expect("lowest level of the buffer", b.lines[1], "BUF 13.3 MIN 7.1")
    b.level(20)
    b.set(5, 3)
    b.run(300)
    b.level(700)
    b.run(600)
    ok &= expect("another song: the empty buffer after the jump does not count", b.lines[1], "BUF 9.3 MIN 7.1")
    b.press(MINUS, PLUS)
    ok &= expect("no tests while a song plays", {c for c, *_ in b.codes}, {0x10, 0x11})
    b.run(20000)
    ok &= expect("stays open", b.screen, BROWSER)
    b.press(NEXT)
    ok &= expect("begin again", (b.codes[-1][0] in (0x10, 0x11), b.lines[1]), (True, "BUF 9.3 MIN 9.3"))

    b.set(0, 0)
    b.values.update(kbps=0, rate=1, lowest=0)
    b.run(700)
    ok &= expect("pause, variable bit rate", (b.lines[0], b.lines[2], b.lines[6]), ("VBR 48K", "SPEED 1.46", "D=DECODER C=CARD"))
    b.values.update(kbps=1411, rate=0, wav=2)
    b.run(700)
    ok &= expect("WAV", b.lines[0], "WAV 1411K 44.1K")
    b.values.update(kbps=2116, wav=2 | 16)
    b.run(4500)
    ok &= expect("AIFF", b.lines[0], "AIF 2116K 44.1K")
    b.values.update(percent=45)
    b.press(MINUS)
    b.run(700)
    b.shot("decoder")
    ok &= expect("decoder test, with song and place", ([c for c in b.codes if c[0] == 0x12], b.lines[0], b.lines[6]), ([(0x12, 3, 75 * 73)], "DECODER TEST", "RUNNING 45%"))
    for state, text in ((DECODER_DONE, "DONE"), (NO_MP3, "NOT AN MP3 FILE"), (FAILED, "FAILED")):
        b.values.update(state=state)
        b.run(700)
        ok &= expect("  end", (b.lines[0], b.lines[6]), ("DECODER TEST", text))
    b.values.update(a=6123, a_max=8, b=5011, b_max=120, errors=2, retries=14)
    b.press(PLUS)
    b.run(700)
    b.shot("card")
    ok &= expect("card test", b.lines, ["CARD, 4 LINES", "6123 MAX 8 MS", "KB/S IN ORDER", "5011 MAX 120 MS", "KB/S SCATTERED", "ERRORS 2 RETRY 14", "RUNNING 45%"])
    for lines, text in ((1, "CARD, 1 LINE"), (0, "CARD TEST")):      # 0: an MD program from before 1.1.004
        b.values.update(lines=lines)
        b.run(700)
        ok &= expect("  data lines", b.lines[0], text)
    b.codes.clear()
    b.press(PREVIOUS)
    ok &= expect("closes, and ends the test", (b.screen, b.codes[-1][0]), (MAIN, 0x11))
    b.press(EXECUTE)
    ok &= expect("a short press shows the list as before", (b.screen, b.lines[3].strip()), (BROWSER, ""))
    b.press(EXECUTE)
    ok &= expect("  and closes it", b.screen, MAIN)
    return ok


def others():
    """display angles, card removed, MD silent or older, memory and time"""
    Page.small = symbols()["small_glyph"]
    ok = True
    worst = dict(speed=412, lowest=398,                          # the simulated speed of 320 kbps is 1.5, a WAV file on the unit had 6.0; SC keeps 800 blocks at most
                  decode=288, decode_max=120, a=8888, a_max=100, b=8888, b_max=100, errors=12, retries=345, kbps=1411, wav=2)
    b = Page(track=2, playing=1)
    allowed = [(b.at["lcd_bmp_file"], 2110), (b.at["lcd_base_layer"], 0x4000), (b.at["lcd_overlay_layer"], 0x1000), (0x17C0000 - 0x2000, 0x2000), (0x18D4B40, 0x28000), (0x4000, 0x3C00)] + test_browse.hidden(b)      # the last two: pitch.c
    wrong, count = set(), [0]

    def written(uc, access, address, size, value, _):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if (0x2811E0 <= pc < 0x290000 or 0x4000 <= pc < 0x7C00) and (address % size or not any(start <= address and address + size <= start + n for start, n in allowed)):
            wrong.add((hex(pc), hex(address)))
    b.uc.hook_add(UC_HOOK_MEM_WRITE, written)
    b.lowest = 0x17C0000
    b.values.update(worst)
    b.level(800)
    b.open()
    for angle in range(4):
        b.set(0x0E, angle)
        b.set(0, 1)
        b.run(700)
        b.shot(f"measure_angle{angle}")
        ok &= expect(f"angle {angle}, large numbers: nothing is cut off", b.lines,
                     ["WAV 1411K 44.1K", "BUF 10.6 MIN 10.6", "SPEED 4.12 MIN 3.98", "DECODE 28.8 MAX 120", "CARD 8888 MAX 100", "ERRORS 12 RETRY 345", str(b.lines[6])])      # the last row takes turns
        picture = b.picture
        far = max(((x - 63.5) ** 2 + (y - 63.5) ** 2) ** 0.5 for y in range(128) for x in range(128) if picture[128 * y + x])
        ok &= expect("  inside the round window", far < 62, True)
        b.set(0, 0)
        b.press(PLUS)
        b.run(700)
        ok &= expect("  card test", b.lines, ["CARD, 4 LINES", "8888 MAX 100 MS", "KB/S IN ORDER", "8888 MAX 100 MS", "KB/S SCATTERED", "ERRORS 12 RETRY 345", "RUNNING 0%"])
        b.press(NEXT)
    b.set(0x0E, 0)
    b.press(ANGLE)
    ok &= expect("DISPLAY ANGLE turns the display, the page stays", (b.screen, b.get(0x0E)), (BROWSER, 1))
    b.uc.hook_add(UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1), begin=0x281000, end=0x28FFFF)
    most = 0
    for _ in range(300):
        count[0] = 0
        b.run(6)
        most = max(most, count[0])
    print(f"         {most} instructions in flash in one pass at most, {0x17C0000 - b.lowest} bytes of the stack used")
    ok &= expect("one pass is short, because keys and platter wait for it", most < 90000, True)
    ok &= expect("writes outside its own memory, the picture and the stack", wrong, set())
    ok &= expect("less than 2 KB of the stack used (8 KB are there)", b.lowest > 0x17C0000 - 2048, True)
    for what, p, v in (("card removed", 0x400B, 0), ("PLAY SELECT to CD", 0x12, 0), ("another medium", 2, 0)):
        b = Page()
        b.open()
        b.set(p, v)
        b.run(300)
        ok &= expect(f"{what}: closes", b.screen != BROWSER, True)
    b = Page()
    b.set(0x400B, 0)
    b.open()
    ok &= expect("card not ready: does not open", b.screen, MAIN)
    for what, answer in (("an older MD program", b"\0" * 32), ("MD does not answer", None)):
        asked = []
        b = Page(ask=lambda code, a, r=answer: (asked.append(b.part & 0xFF), r)[1] if code == 0x0A and 0x10 <= b.part & 0xFF < 0x20 else b"x".ljust(32, b"\0") if code == 0x0A else 0)
        b.open()
        b.run(9000)
        ok &= expect(what, (b.screen, b.lines[3]), (BROWSER, "NO FIGURES FROM MD"))
        ok &= expect("  asked", len(asked), 5) if answer is None else True       # the five attempts of the original
        b.press(PREVIOUS)
        ok &= expect("  closes", b.screen, MAIN)
    return ok


def together():
    """SC's page with the answers of MD's complete program"""
    Page.small = symbols()["small_glyph"]
    u = quick([("1.mp3", mp3(400, 320))])

    class Real(Page):
        def answer(self, code, a):
            if code != 0x0A:
                return 0
            if self.part & 0xFF >= 0x20:                       # cue points: not possible, or the question about the card would be in the way
                return self.storage(0, 0, 0)
            r = u.command(code, a, 0, self.part).ljust(32, b"\0")
            u.run(ms=400)
            return r
    b = Real(songs=1, track=0, playing=0)
    b.open()
    b.press(MINUS)
    for _ in range(400):
        b.run(500)
        if b.lines[6] == "DONE":
            break
    print("         " + " / ".join(b.lines))
    ok = expect("decoder test on the page", (b.lines[0], b.lines[1], 1.35 < float(b.lines[2].split()[1].replace("O", "0")) < 1.88), ("DECODER TEST", "320K 44.1K", True))
    b.press(PLUS)
    for _ in range(400):
        b.run(500)
        if b.lines[6] == "DONE":
            break
    print("         " + " / ".join(b.lines))
    return ok & expect("card test on the page", (b.lines[0], int(b.lines[1].split()[0].replace("O", "0")) > 1000, b.lines[5]), ("CARD, 4 LINES", True, "ERRORS 0 RETRY 0"))


PARTS = dict(playing=playing, decoder=decoder, interrupted=interrupted, songs=songs, stuck=stuck, card=card, page=page, others=others, together=together)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        test_browse.FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
