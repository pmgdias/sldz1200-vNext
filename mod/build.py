"""Build modified update files for the SL-DZ1200.

    python build.py [--gcc PREFIX] [--stock DIR] [--out DIR] [--only-bitrate]

Compiles src/, puts the result behind the original MD application and changes the places listed in hooks.py. Writes to out/:
    DZ12MD.DAT, DZ12SC.DAT     the modified MD file and the unchanged SC file: both belong on the card
    vnext.elf, vnext.map       for debugging and for the tests
    stock/                     the original pair, for the way back
--only-bitrate makes the smallest possible change instead: one instruction, no new code.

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

from hooks import ENTRIES, WORDS

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
SHA = {"DZ12MD.DAT": "44d39b54", "DZ12SC.DAT": "6a98b20c"}           # beginning of the SHA-256 of the v2.3 files
APP_LOAD, APP_RUN = 0x37820, 0x900000                                 # the main code lies here in the file and runs there
BASE = 0x100000                                                       # flash address of the first byte of the file
LIMIT = 0x1F0000                                                      # MD's updater refuses anything larger
CFLAGS = ["-mcpu=arm7tdmi", "-marm", "-Os", "-std=gnu11", "-ffreestanding", "-ffunction-sections", "-fno-common", "-Wall", "-Wextra",
          "-Wno-unused-parameter", "-Wno-pointer-sign"]


def die(text):
    sys.exit("build.py: " + text)


def offset(address):
    """file offset of an address of the running application"""
    return address - APP_RUN + APP_LOAD if address >= APP_RUN else address - BASE


def branch(at, to):
    d = to - at - 8
    if d & 3 or not -0x2000000 <= d < 0x2000000:
        die(f"{to:08x} cannot be reached from {at:08x}")
    return 0xEA000000 | (d >> 2 & 0xFFFFFF)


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


def check(image, address, old, what):
    v = struct.unpack_from("<I", image, offset(address))[0]
    if v != old:
        die(f"{address:08x} ({what}) contains {v:08x} instead of {old:08x}")


def check_names():
    """compares the addresses in src/fw.ld with the name table of the original program"""
    table = os.path.join(HERE, "..", "analysis", "symbols", "md_app.csv")
    if not os.path.exists(table):
        print(f"  {table} not found: addresses in fw.ld not checked")
        return
    with open(table, encoding="utf8") as f:
        known = {r["name"]: int(r["address"], 16) for r in csv.DictReader(f)}
    for name, address in re.findall(r"^(\w+)\s*=\s*0x([0-9a-f]+);", open(os.path.join(SRC, "fw.ld")).read(), re.M):
        if known.get(name) != int(address, 16):
            die(f"fw.ld: {name} = {address}, but md_app.csv has {known.get(name, 0):08x}")


def trampolines():
    s = "        .section .tramp, \"ax\"\n        .arm\n"
    for a, old, name, _, keep in ENTRIES:
        if keep:
            if old >> 16 != 0xE92D:                                  # stmdb sp!,{...} does not depend on its address
                die(f"{name}: first instruction {old:08x} cannot be moved")
            s += f"        .global orig_{name}\norig_{name}:\n        .word 0x{old:08x}\n        ldr pc, [pc, #-4]\n        .word 0x{a + 4:08x}\n"
    return s


def compile_all(gcc, out):
    obj = os.path.join(out, "obj")
    os.makedirs(obj, exist_ok=True)
    open(os.path.join(obj, "tramp.S"), "w").write(trampolines())

    def run(*a):
        if subprocess.run(a, cwd=SRC).returncode:
            die("stopped: " + os.path.basename(a[0]) + " reported an error")

    objects = []
    for f in sorted(glob.glob(os.path.join(SRC, "*.c")) + glob.glob(os.path.join(SRC, "*.S"))) + [os.path.join(SRC, "fatfs", "ffunicode.c"), os.path.join(obj, "tramp.S")]:
        o = os.path.join(obj, os.path.basename(f) + ".o")
        run(gcc + "gcc", *CFLAGS, *(["-w"] if "fatfs" in f else []), "-c", f, "-o", o)
        objects.append(o)
    elf = os.path.join(out, "vnext.elf")
    run(gcc + "gcc", "-mcpu=arm7tdmi", "-marm", "-nostartfiles", "-Wl,--gc-sections,--no-warn-rwx-segments,-Map=" + os.path.join(out, "vnext.map"),
        *(f"-Wl,--undefined={e[3]}" for e in ENTRIES), "-T", "link.ld", "-T", "fw.ld", *objects, "-lc", "-lgcc", "-o", elf)
    blob = os.path.join(obj, "vnext.bin")
    run(gcc + "objcopy", "-O", "binary", elf, blob)
    syms = {}
    for line in subprocess.run([gcc + "nm", elf], check=True, capture_output=True, text=True).stdout.splitlines():
        p = line.split()
        if len(p) == 3:
            syms[p[2]] = int(p[0], 16)
    return open(blob, "rb").read(), syms


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gcc", default=os.environ.get("ARMGCC", "arm-none-eabi-"))
    ap.add_argument("--stock", default=os.path.join(HERE, "..", "firmware"))
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--only-bitrate", action="store_true")
    a = ap.parse_args()
    stock = read_stock(a.stock)
    image = bytearray(stock["DZ12MD.DAT"])
    os.makedirs(a.out, exist_ok=True)

    for ad, old, new, what in WORDS:
        check(image, ad, old, what)
        struct.pack_into("<I", image, offset(ad), new)
        print(f"  {ad:08x}  {old:08x} -> {new:08x}  {what}")
    if not a.only_bitrate:
        check_names()
        blob, syms = compile_all(a.gcc, os.path.abspath(a.out))
        for ad, old, name, new, _ in ENTRIES:
            check(image, ad, old, name)
            struct.pack_into("<I", image, offset(ad), branch(ad, syms[new]))
            print(f"  {ad:08x}  {name} -> {new} {syms[new]:08x}")
        start = syms["vn_boot"] - BASE
        if start < len(image):
            die("the new code overlaps the original image")
        image = image.ljust(start, b"\xFF") + blob
        print(f"new code: {len(blob)} bytes at flash {BASE + start:08x}, runs at {syms['__code_start']:08x}-{syms['__code_end']:08x}, variables up to {syms['__bss_end']:08x}")
    if not 0x10000 < len(image) <= LIMIT:
        die(f"{len(image)} bytes: the updater would refuse the file or overwrite the boot loader")
    if image[:0x10000] != stock["DZ12MD.DAT"][:0x10000]:
        die("the boot loader part has changed")
    os.makedirs(os.path.join(a.out, "stock"), exist_ok=True)
    open(os.path.join(a.out, "DZ12MD.DAT"), "wb").write(image)
    open(os.path.join(a.out, "DZ12SC.DAT"), "wb").write(stock["DZ12SC.DAT"])
    for n, d in stock.items():
        open(os.path.join(a.out, "stock", n), "wb").write(d)
    print(f"{os.path.join(a.out, 'DZ12MD.DAT')}: {len(image)} bytes, SHA-256 {hashlib.sha256(image).hexdigest()[:16]}...")


if __name__ == "__main__":
    main()
