"""Build modified update files for the SL-DZ1200.

    python build.py [--gcc PREFIX] [--stock DIR] [--out DIR] [--only-bitrate]

Compiles src/ (MD) and sc/ (SC), puts the results behind the original programs and changes the places listed in hooks.py. Writes to out/:
    DZ12MD.DAT, DZ12SC.DAT     the modified files: both belong on the card
    update-card.img            the same two files as a card image that the updater accepts, for a raw image writer; for any SD card of 128 MB to 2 GB. The card is then called
                               DZ1200_ and the version without dots and leading zeros: DZ1200_1114 for 1.1.014
    version.txt                what the unit shows when it is switched on with these files
    vnext.elf, vnext.map       for debugging and for the tests
    stock/                     the original pair and a card image with it, for the way back
--only-bitrate makes the smallest possible change instead: one instruction for 320 kbps from discs, plus the version on the display. It needs the compiler as well.

PREFIX is the path of the Arm GNU toolchain up to "arm-none-eabi-" (default: from the search path or the variable ARMGCC).
The stock files are read from ../firmware and never changed. Firmware files must not be put into the repository; out/ is ignored by git.
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import os
import re
import struct
import subprocess
import sys

from hooks import ALBUM_TITLE, ENTRIES, SC, SC_FULL, WORDS

VERSION = "1.1.014"                                                   # shown by the unit; raise it for every version that gets installed
ROOM = 16, 12                                                         # characters in the two lines on the display, see sc/version.c

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "analysis", "scripts"))
import make_card_image  # noqa: E402

SRC = os.path.join(HERE, "src")
SHA = {"DZ12MD.DAT": "44d39b54", "DZ12SC.DAT": "6a98b20c"}           # beginning of the SHA-256 of the v2.3 files
APP_RUN = 0x900000                                                    # the main code runs here, and
APP_LOAD = {"DZ12MD.DAT": 0x37820, "DZ12SC.DAT": 0x13CA70}            # lies here in the file
BASE = 0x100000                                                       # flash address of the first byte of a file
LIMIT = {"DZ12MD.DAT": 0x1F0000, "DZ12SC.DAT": 0x190000}              # MD's updater refuses anything larger; SC's file must not need more sectors than the original
CFLAGS = ["-mcpu=arm7tdmi", "-marm", "-Os", "-std=gnu11", "-ffreestanding", "-ffunction-sections", "-fno-common", "-Wall", "-Wextra",
          "-Wno-unused-parameter", "-Wno-pointer-sign"]
LDFLAGS = ["-mcpu=arm7tdmi", "-marm", "-nostartfiles", "-Wl,--gc-sections,--no-warn-rwx-segments"]


def die(text):
    sys.exit("build.py: " + text)


def branch(at, to):
    d = to - at - 8
    if d & 3 or not -0x2000000 <= d < 0x2000000:
        die(f"{to:08x} cannot be reached from {at:08x}")
    return 0xEA000000 | (d >> 2 & 0xFFFFFF)


class Image(bytearray):
    """one update file; addresses are those of the running program"""

    def __init__(self, name, data):
        super().__init__(data)
        self.name = name

    def offset(self, address):
        return address - APP_RUN + APP_LOAD[self.name] if address >= APP_RUN else address - BASE

    def change(self, address, old, new, what):
        v = struct.unpack_from("<I", self, self.offset(address))[0]
        if v != old:
            die(f"{self.name}: {address:08x} ({what}) contains {v:08x} instead of {old:08x}")
        struct.pack_into("<I", self, self.offset(address), new)
        print(f"  {self.name[4:6]} {address:08x}  {old:08x} -> {new:08x}  {what}")

    def append(self, address, data):
        if address - BASE < len(self):
            die(f"{self.name}: the new code overlaps the original")
        self += b"\xFF" * (address - BASE - len(self)) + data + bytes(-len(data) % 4)


def read_stock(folder):
    files = {}
    for name, sha in SHA.items():
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            die(f"{path} not found")
        files[name] = open(path, "rb").read()
        if not hashlib.sha256(files[name]).hexdigest().startswith(sha):
            die(f"{path} is not the v2.3 file this was made for")
    return files


def check_names(ld, table):
    """compares the addresses in a linker file with the name table of the original program"""
    table = os.path.join(HERE, "..", "analysis", "symbols", table)
    if not os.path.exists(table):
        print(f"  {table} not found: addresses in {ld} not checked")
        return
    with open(table, encoding="utf8") as f:
        known = {r["name"]: int(r["address"], 16) for r in csv.DictReader(f)}
    for name, address in re.findall(r"^(\w+)\s*=\s*0x([0-9a-fA-F]+);", open(os.path.join(HERE, ld)).read(), re.M):
        if known.get(name) != int(address, 16):
            die(f"{ld}: {name} = {address}, but the name table has {known.get(name, 0):08x}")


def trampolines():
    s = "        .section .tramp, \"ax\"\n        .arm\n"
    for a, old, name, _, keep in ENTRIES:
        if keep:
            if old >> 16 != 0xE92D:                                  # stmdb sp!,{...} does not depend on its address
                die(f"{name}: first instruction {old:08x} cannot be moved")
            s += f"        .global orig_{name}\norig_{name}:\n        .word 0x{old:08x}\n        ldr pc, [pc, #-4]\n        .word 0x{a + 4:08x}\n"
    return s


class Compiler:
    def __init__(self, gcc, out):
        self.gcc, self.out, self.obj = gcc, out, os.path.join(out, "obj")
        os.makedirs(self.obj, exist_ok=True)

    def run(self, folder, tool, *a):
        try:
            code = subprocess.run((self.gcc + tool,) + a, cwd=folder).returncode
        except FileNotFoundError:
            die(f"{self.gcc}{tool} not found: install the Arm GNU toolchain and give its path with --gcc")
        if code:
            die(f"stopped: {tool} reported an error")

    def link(self, folder, sources, elf, *options):
        """returns (binary, {name: address})"""
        objects = []
        for f in sources:
            objects.append(os.path.join(self.obj, os.path.basename(f) + ".o"))
            self.run(folder, "gcc", *CFLAGS, *(["-w"] if "fatfs" in f else []), "-c", f, "-o", objects[-1])
        self.run(folder, "gcc", *LDFLAGS, *options, "-T", "link.ld", "-T", "fw.ld", *objects, "-lc", "-lgcc", "-o", elf)
        blob = elf + ".bin"
        self.run(folder, "objcopy", "-O", "binary", elf, blob)
        syms = {}
        for line in subprocess.run([self.gcc + "nm", elf], check=True, capture_output=True, text=True).stdout.splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        return open(blob, "rb").read(), syms

    def md(self):
        tramp = os.path.join(self.obj, "tramp.S")
        with open(tramp, "w") as f:
            f.write(trampolines())
        sources = sorted(glob.glob(os.path.join(SRC, "*.c")) + glob.glob(os.path.join(SRC, "*.S"))) + [os.path.join(SRC, "fatfs", "ffunicode.c"), tramp]
        return self.link(SRC, sources, os.path.join(self.out, "vnext.elf"), "-Wl,-Map=" + os.path.join(self.out, "vnext.map"),
                         *(f"-Wl,--undefined={e[3]}" for e in ENTRIES))

    def sc(self, hooks):
        needed = (f"-Wl,--undefined={h[2].lstrip('=@')}" for h in hooks if isinstance(h[2], str))
        return self.link(os.path.join(HERE, "sc"), sorted(glob.glob(os.path.join(HERE, "sc", "*.c"))), os.path.join(self.obj, "sc.elf"), *needed)


def check_free(folder):
    """An image writer may still be reading the old files. Better stop now than leave a mixture of old and new ones."""
    for f in [os.path.join(folder, d, n) for d in ("", "stock") for n in (*SHA, "update-card.img", "version.txt")]:
        try:
            if os.path.exists(f):
                os.replace(f, f)
        except PermissionError:
            die(f"{f} is open in another program. Close it and build again; nothing has been changed")


def write(path, data):
    """never leaves half a file behind"""
    with open(path + ".new", "wb") as f:
        f.write(data)
    os.replace(path + ".new", path)


def write_set(folder, files, label=""):
    os.makedirs(folder, exist_ok=True)
    for name, data in files.items():
        write(os.path.join(folder, name), data)
    write(os.path.join(folder, "update-card.img"), make_card_image.build({n: bytes(d) for n, d in files.items()}, 64, label))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gcc", default=os.environ.get("ARMGCC", "arm-none-eabi-"))
    ap.add_argument("--stock", default=os.path.join(HERE, "..", "firmware"))
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--only-bitrate", action="store_true")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    stock = read_stock(a.stock)
    md, sc = (Image(n, stock[n]) for n in SHA)
    compiler = Compiler(a.gcc, out)

    # SC: the line on the start-up screen, the browser
    check_names("sc/fw.ld", "sc_app.csv")
    hooks = SC if a.only_bitrate else SC + SC_FULL
    blob, syms = compiler.sc(hooks)
    for ad, old, new, what in hooks:
        if isinstance(new, str):
            new = syms[new[1:]] if new[0] == "=" else branch(ad, syms[new[1:]]) | 0x01000000 if new[0] == "@" else branch(ad, syms[new])
        sc.change(ad, old, new, what)
    sc.append(syms["vn_show_version"], blob)

    # MD: single instructions, and the name of this firmware as the answer to a question that the original SC never asks:
    # ldr r0, [pc]; bx lr; address of the text; the text, two fields of 16 characters
    for ad, old, new, what in WORDS:
        md.change(ad, old, new, what)
    at = BASE + len(md)
    title, kind = f"VNEXT {VERSION}", "320K" if a.only_bitrate else "FULL"
    if len(title) > ROOM[0]:
        die(f"{title!r} is too long for the display")
    label = "DZ1200_" + "".join(str(int(p)) for p in VERSION.split("."))
    if len(label) > 11:
        die(f"{label!r} is too long for the name of a card")
    md.change(*ALBUM_TITLE, branch(ALBUM_TITLE[0], at), "answer to \"album title\": the name of this firmware")
    print(f"new code of SC: {len(blob)} bytes")
    md.append(at, struct.pack("<III", 0xE59F0000, 0xE12FFF1E, at + 12) + title.encode().ljust(32, b"\0"))

    if not a.only_bitrate:
        check_names("src/fw.ld", "md_app.csv")
        blob, syms = compiler.md()
        for ad, old, name, new, _ in ENTRIES:
            md.change(ad, old, branch(ad, syms[new]), f"{name} -> {new}")
        md.append(syms["vn_boot"], blob)
        print(f"new code of MD: {len(blob)} bytes at flash {syms['vn_boot']:08x}, runs at {syms['__code_start']:08x}-{syms['__code_end']:08x}, variables up to {syms['__bss_end']:08x}")

    # the second line tells builds apart: its number changes with every byte of either file
    second = f"{kind} {hashlib.sha256(md + sc).hexdigest()[:4].upper()}"
    assert len(second) <= ROOM[1]
    p = at + 12 + 16 - BASE
    md[p:p + len(second)] = second.encode()

    for f in (md, sc):
        if not 0x10000 < len(f) <= LIMIT[f.name]:
            die(f"{f.name}: {len(f)} bytes: the updater would refuse the file or overwrite the boot loader")
        if f[:0x10000] != stock[f.name][:0x10000]:
            die(f"{f.name}: the boot loader part has changed")
    check_free(out)
    write_set(out, {f.name: f for f in (md, sc)}, label)
    write_set(os.path.join(out, "stock"), stock)
    sums = "".join(f"{f.name}  {len(f)} bytes  SHA-256 {hashlib.sha256(f).hexdigest()}\n" for f in (md, sc))
    write(os.path.join(out, "version.txt"), f"{title}\n{second}\n\n{sums}".encode())
    print(f"{out}:\n{sums}shown when the unit is switched on: {title} / {second}")


if __name__ == "__main__":
    main()
