"""The start-up screen of the modified SC program shows which MD program is running. SC's original drawing code and MD's complete program are run.

    python test_version.py [part ...] [--save FOLDER]        --save: writes the pictures as PNG files (needs the package pillow)
"""
import hashlib
import os
import struct
import sys
import tempfile

from mdsim import Unit
from scscreen import Screens, reach, save
from test_card import IMAGE, expect

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(os.path.abspath(IMAGE))
STOCK = os.path.join(HERE, "..", "..", "firmware")
FOLDER = None
LONGEST = "VNEXT 99.99.9999"                                              # 16 characters
def rows(lines): return ((0x56, 3) if len(lines[0]) > 10 else (0x52, 0)), (0x66, 3)      # rows and fonts of the two lines, as in ../sc/version.c


def md(path):
    """MD's complete program, switched on without a card and a disc"""
    u = Unit(path)
    u.boot(None)
    return lambda code, a: u.command(code, a)


def start(sc, ask, name):
    s = Screens(sc, ask)
    s.run(12000)
    if FOLDER:
        save(s.pictures[-2][1], os.path.join(FOLDER, name + ".png"))
    return s


def shown():
    """the files of this build, the original files, and wrong mixtures"""
    lines = open(os.path.join(OUT, "version.txt")).read().split("\n")[:2]
    new, old = os.path.join(OUT, "DZ12SC.DAT"), os.path.join(STOCK, "DZ12SC.DAT")
    mine, stock = md(IMAGE), md(os.path.join(STOCK, "DZ12MD.DAT"))
    other = ["VNEXT 9.99", "TEST 0123456"]                                 # the text has to come from MD; these are the longest lines in the large and the small font
    b = bytearray(open(IMAGE, "rb").read())
    p = os.path.getsize(os.path.join(STOCK, "DZ12MD.DAT")) + 12
    b[p:p + 32] = b"".join(t.encode().ljust(16, b"\0") for t in other)
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "DZ12MD.DAT"), "wb") as f:
            f.write(b)
        changed = md(f.name)
        b[p:p + 16] = LONGEST.encode()
        with open(os.path.join(folder, "DZ12MD.DAT"), "wb") as f:
            f.write(b)
        long = md(f.name)
    a = start(old, mine, "original_sc")
    ok = expect("original SC program: pictures", len(a.pictures), 9)
    ok &= expect("it never asks for the text", [q for q in a.questions if q[1] == 8], [])
    same = lambda t: t and t.replace("O", "0")                             # the digit 0 and the letter O look the same in these fonts
    for name, ask, want in (("this build", mine, lines), ("MD file with another text", changed, other), ("the longest text", long, [LONGEST, other[1]]), ("MD file is the original", stock, ["MD FILE", "NOT UPDATED"]),
                            ("MD does not answer", lambda code, x: None, ["NO ANSWER", "FROM MD"])):
        s = start(new, ask, name.replace(" ", "_"))
        ok &= expect(f"{name}: pictures", len(s.pictures), 10)           # DZ1200, then the same with the text
        picture = s.pictures[8][1]
        ok &= expect("  text on the display", [same(s.read(picture, *r)) for r in rows(want)], [same(t) for t in want])
        ok &= expect("  DZ1200 itself looks as before", picture[:0x52 * 128] == a.pictures[7][1][:0x52 * 128], True)
        ok &= expect("  all other pictures, up to the main screen, are the same", [p[1] for p in s.pictures[:8]] == [p[1] for p in a.pictures[:8]], True)
        rest = lambda p: p[:128 * 19] + p[128 * 44:128 * 81]             # without artist, title, BPM, tempo, track number and CUE BANK, see test_names.py
        ok &= expect("  main screen, too, except for the new lines", [rest(p[1]) for p in s.pictures[9:]] == [rest(p[1]) for p in a.pictures[8:]], True)
        far = reach(picture, 0x52), reach(a.pictures[8][1], 0x60)
        print(f"         distance from the middle of the display: {far[0]:.0f} dots (lowest lines of the original main screen: {far[1]:.0f})")
        ok &= expect("  not nearer to the edge than those, clear of the corner that shows card access",
                     (far[0] <= max(far[1], 59), any(picture[128 * y + x] for y in range(100, 128) for x in range(100, 128))), (True, False))
        seconds = (s.pictures[9][0] - s.pictures[8][0]) / 1000
        ok &= expect("  visible for about 3 seconds", 2.5 < seconds < 3.5, True)
        print(f"         visible for {seconds:.1f} s; main screen {s.pictures[9][0] / 1000:.1f} s after the first loop (original {a.pictures[8][0] / 1000:.1f} s)")
        ok &= expect("  questions to MD", {q[1:] for q in s.questions if q[1] == 8}, {(8, 0)})
        ok &= expect("  less than 2 KB of the stack used (8 KB are there)", s.lowest > 0x17C0000 - 2048, True)
    return ok


def titles():
    """the other answers of MD are not affected: titles of a disc without titles stay empty"""
    ok = True
    for path in (os.path.join(STOCK, "DZ12MD.DAT"), IMAGE):
        ask = md(path)
        ok &= expect("track titles without a disc", [ask(0x0A, t) for t in (0, 5, 0x1000)], [bytes(32)] * 3)
    return ok


def differences():
    """where the files differ from the original ones"""
    ok = True
    old, new = (open(os.path.join(f, "DZ12SC.DAT"), "rb").read() for f in (STOCK, OUT))
    at = [i for i in range(0, len(old), 4) if old[i:i + 4] != new[i:i + 4]]
    ok &= expect("SC: changed words", [f"{i - 0x13CA70 + 0x900000:08x}" for i in at], ["007d3d3c", "008fb9dc", "008fb9fc", "008fba2c", "008fba90", "008fbaa0", "008fbac0", "008ff9d8", "00907be0", "009115d4", "00911610", "00925128", "00927060", "009270a0", "009270c0", "009270d8", "00927108", "00927120", "00927ac0", "00927af0",
                                                                                   "0093d5b8", "0093d5c0", "00941e68", "00941e94", "00941ee8", "00943b90"])      # the first ones are flash addresses: size of the heap, 001107ac; table of listeners, 0023844c, 0023846c, 0023849c; table of screens, 00238500, 00238510, 00238530; panel interrupt, 0023c448
    print(f"         SC: {len(new) - len(old)} bytes behind the original program")
    ok &= expect("SC: still the same 24 sectors", (len(new) + 0xFFFF) // 0x10000, (len(old) + 0xFFFF) // 0x10000) & expect("SC: whole words", len(new) % 4, 0)
    old, new = (open(os.path.join(f, "DZ12MD.DAT"), "rb").read() for f in (STOCK, OUT))
    text = new[len(old) + 12:len(old) + 44]
    lines = open(os.path.join(OUT, "version.txt")).read().split("\n")[:2]
    ok &= expect("MD: text in the file", [text[:16].rstrip(b"\0").decode(), text[16:].rstrip(b"\0").decode()], lines)
    blank = new[:len(old) + 28] + bytes(16) + new[len(old) + 44:]
    with open(os.path.join(OUT, "DZ12SC.DAT"), "rb") as f:
        number = hashlib.sha256(blank + f.read()).hexdigest()[:4].upper()
    at = 0x935C4C - 0x900000 + 0x37820                                    # only the full version changes this place
    ok &= expect("MD: second line says what these two files are", lines[1], ("320K " if new[at:at + 4] == old[at:at + 4] else "FULL ") + number)
    ok &= expect("MD: address of the text", struct.unpack_from("<I", new, len(old) + 8)[0], 0x100000 + len(old) + 12)
    return ok


PARTS = dict(shown=shown, titles=titles, differences=differences)

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--save" in args:
        i = args.index("--save")
        FOLDER = args[i + 1]
        del args[i:i + 2]
    good = all([PARTS[p]() for p in args or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
