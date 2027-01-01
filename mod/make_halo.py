"""Makes the tables of the main screens, sc/halo_dots.h, from sc/halo_letters.txt. Only needed again if a letter or the ring is to be changed.

    python make_halo.py [FILE]

Letters: width, number of rows, then the rows with 8 dots in a byte, the first dot in the highest bit. halo_letter() in sc/halo.c draws them.
Ring: all dots between the radii 47.5 and 61.5 of one eighth of a turn, from 12 o'clock on; the other seven are its mirror images. halo.c calculates them when the unit is switched
on, because flash is scarce. Here are the numbers that it needs: how many dots there are, the radii, and the borders between the angles. A full turn has 256 steps.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SPACE = dict(t=2, s=3, m=4, l=0, n=5, d=0)                                     # width of a space
GAP = dict(t=1, s=1, m=1, l=2, n=1, d=1)                                       # dots between two letters
RADII = 47.5, 50, 51, 52.5, 57, 58.5, 61.5                             # inside is the text; loop, nothing, line of what has been played, rest of the bar, nothing, platter mark
ZONES = dict(LOOP=0, LINE=2, BAR=3, MARK=5)                             # those with dots of their own
FREE = 57.5                                                            # radius of the text where there is no ring, one dot before the path of the platter mark
PADS = 53                                                              # radius on which the discs of the cue pads lie


def letters():
    """{font: {sign: [rows as strings]}}"""
    fonts, now = {}, None
    with open(os.path.join(HERE, "sc", "halo_letters.txt"), encoding="ascii") as f:
        for text in f.read().split("\n\nfont ")[1:]:
            name, *rows = text.strip("\n").split("\n")
            now = fonts[name] = {line[0]: line[2:].split("/") for line in rows}
            assert len({len(r) for r in now.values()}) == 1 and all(len({len(x) for x in r}) == 1 and set("".join(r)) <= set("#.") for r in now.values()), name
    return fonts


def eighth():
    """[(long way - 33, short way, angle)] for each zone between two radii"""
    zones = []
    for a, b in zip(RADII, RADII[1:]):
        dots = []
        for j in range(33, 62):
            for i in range(j + 1):
                if a <= math.hypot(i + .5, j + .5) < b:
                    dots.append((j - 33, i, min(31, int(128 * math.atan2(i + .5, j + .5) / math.pi))))
        zones.append(dots)
    return zones


def chord(radius):
    """for every row outwards from the middle: how many dots of the text area lie on each side"""
    return [sum((i + .5) ** 2 + (n + .5) ** 2 < radius ** 2 for i in range(64)) for n in range(int(radius))]


def places():
    """for a quarter of a turn: the place of a disc, in whole dots from the two in the middle"""
    return [round(PADS * math.sin(math.pi * k / 128) - .5) for k in range(65)]


def table(kind, name, values, per_line=24):
    lines = [", ".join(str(v) for v in values[i:i + per_line]) for i in range(0, len(values), per_line)]
    return f"static const {kind} {name}[{len(values)}] = {{\n    " + ",\n    ".join(lines) + " };\n"


def header():
    out = "/* Made by ../make_halo.py from halo_letters.txt. The letters are under the licence in halo_letters_licence.txt */\n"
    out += "struct letters { u8 first, count, space, gap; const u16 *at; const u8 *dots; };         /* at: 0 = there is no such letter */\n"
    for name, font in letters().items():
        first, last = min(map(ord, font)), max(map(ord, font))
        dots, at = [0], []
        for c in range(first, last + 1):
            at.append(len(dots) if chr(c) in font else 0)
            if chr(c) in font:
                rows = font[chr(c)]
                while not rows[-1].strip("."):
                    rows = rows[:-1]
                dots += [len(rows[0]), len(rows)]
                for r in rows:
                    r += "." * (-len(r) % 8)
                    dots += [int(r[i:i + 8].replace("#", "1").replace(".", "0"), 2) for i in range(0, len(r), 8)]
        out += table("u8", f"dots_{name}", dots) + table("u16", f"at_{name}", at)
        out += f"static const struct letters font_{name} = {{ {first}, {last - first + 1}, {SPACE[name]}, {GAP[name]}, at_{name}, dots_{name} }};\n"
    zones = eighth()
    out += table("u16", "ring_radii", [round(4 * RADII[n + k] ** 2) for n in ZONES.values() for k in (0, 1)]) + table("u16", "ring_angles", [int(65536 * math.tan(math.pi * k / 128)) + 1 for k in range(1, 32)])
    at = 0
    for name, n in ZONES.items():
        out += f"#define RING_{name} {at}\n"
        at += len(zones[n])
    out += f"#define RING_END {at}\n"
    return out + table("u8", "chord", chord(RADII[0])) + table("u8", "chord_free", chord(FREE)) + table("u8", "places", places())


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "sc", "halo_dots.h")
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(header())
