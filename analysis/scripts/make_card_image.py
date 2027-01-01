"""Build an SD card image that the DZ1200 boot loader can read.

    python make_card_image.py card.img [--md FILE] [--sc FILE] [--mb 32] [--label NAME]

The MD boot loader is picky (checked by running its own code, see emu_card.py):
it wants a FAT12 volume with 512-byte sectors, two FAT copies and at most 512
root entries, and it rejects volumes with boot code after the "FAT12" label,
which is what Windows and mkfs write.  Cards above 64 MB are normally FAT16 and
fail for that reason.  This image avoids all of that, so it can be written to the
start of a larger card (not SDHC/SDXC: the unit predates those).

Without --md and --sc the image contains the original files from ../../firmware.

Writing an image erases the card.  Afterwards the card can be used without
formatting it.  Do not format it as long as it is to be used for updates: the unit
and Windows format cards above 64 MB in ways that the updater refuses.
"""
from __future__ import annotations

import argparse
import os
import struct

import fwimage

SEC = 512


def build(files: dict[str, bytes], mb: int = 32, label: str = "") -> bytes:
    total = mb * 1024 * 1024 // SEC
    start = 64                                     # partition start, aligned to 32 KiB
    vol = total - start
    spc = 32                                       # 16 KiB clusters
    while (vol // spc) > 4000:                     # FAT12 allows 4084
        spc *= 2
    root, spf = 512, 12
    data = 1 + 2 * spf + root * 32 // SEC
    clusters = (vol - data) // spc
    img = bytearray(total * SEC)
    struct.pack_into("<B3sB3sII", img, 446, 0, b"\x02\x01\x01", 1, b"\xfe\x3f\x03", start, vol)
    img[510:512] = b"\x55\xAA"
    b = bytearray(SEC)
    b[0:11] = b"\xEB\x3C\x90" + b"DZ1200  "
    struct.pack_into("<HBHBHHBHHHII", b, 11, SEC, spc, 1, 2, root, vol if vol < 65536 else 0, 0xF8, spf, 63, 255, start,
                     vol if vol >= 65536 else 0)
    b[36:62] = b"\x80\x00\x29" + struct.pack("<I", 0x12001200) + (label or "NO NAME").ljust(11).encode() + b"FAT12   "
    b[510:] = b"\x55\xAA"                          # bytes 62-509 stay zero on purpose
    v = start * SEC
    img[v:v + SEC] = b
    fat = bytearray(spf * SEC)

    def setfat(n, val):
        o = n * 3 // 2
        if n & 1:
            fat[o] = fat[o] & 0x0F | (val & 0x0F) << 4
            fat[o + 1] = val >> 4
        else:
            fat[o] = val & 0xFF
            fat[o + 1] = fat[o + 1] & 0xF0 | val >> 8
    setfat(0, 0xFF8)
    setfat(1, 0xFFF)
    c, rd = 2, bytearray(root * 32)
    for i, (name, body) in enumerate(files.items()):
        n = (len(body) + spc * SEC - 1) // (spc * SEC)
        if c + n > clusters + 2:
            raise ValueError("files do not fit; use a larger --mb")
        for k in range(n):
            setfat(c + k, c + k + 1 if k < n - 1 else 0xFFF)
        o = v + (data + (c - 2) * spc) * SEC
        img[o:o + len(body)] = body
        base, ext = name.upper().split(".")
        struct.pack_into("<8s3sB10sHHHI", rd, i * 32, base.ljust(8).encode(), ext.ljust(3).encode(), 0x20, b"\0" * 10,
                         0, 0x34D2, c if n else 0, len(body))
        c += n
    if label:                                      # Windows reads the name of the drive here, not in the boot sector
        struct.pack_into("<11sB10sHHHI", rd, len(files) * 32, label.ljust(11).encode(), 0x08, b"\0" * 10, 0, 0x34D2, 0, 0)
    for k in range(2):
        img[v + (1 + k * spf) * SEC:v + (1 + (k + 1) * spf) * SEC] = fat
    r = v + (1 + 2 * spf) * SEC
    img[r:r + len(rd)] = rd
    return bytes(img)


def card_name(side: str, body: bytes) -> str:
    return f"DZ12{side}.{'SLD' if body[:5] == b'SLIDE' else 'DAT'}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--md", default=os.path.join(fwimage.FW_DIR, "DZ12MD.DAT"))
    ap.add_argument("--sc", default=os.path.join(fwimage.FW_DIR, "DZ12SC.DAT"))
    ap.add_argument("--mb", type=int, default=32)
    ap.add_argument("--label", default="", help="name of the card, at most 11 characters: A-Z, 0-9 and _")
    a = ap.parse_args()
    fs = {}
    for side, p in (("MD", a.md), ("SC", a.sc)):
        body = open(p, "rb").read()
        fs[card_name(side, body)] = body
    out = build(fs, a.mb, a.label)
    open(a.image, "wb").write(out)
    print(f"{a.image}: {len(out) // 1048576} MiB with", ", ".join(f"{n} ({len(b)} bytes)" for n, b in fs.items()))
    print("check it with: python simulate_update.py --card", a.image)
