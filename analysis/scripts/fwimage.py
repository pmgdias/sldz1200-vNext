"""Memory model of the SL-DZ1200 firmware update files.

Each update file holds two independently linked ARM programs (a boot loader and
the application) plus, inside the application, one TMS320C54x DSP program.
Everything below was derived from the start-up code in the images themselves:

* file offset 0 is flash address 0x00100000;
* the boot loader occupies the first 64 KiB and the application starts at
  0x00110000;
* each program's _c_int00 clears internal RAM (and, in the applications, SDRAM),
  walks a TI ".cinit" table, and copies its RAM-resident code out of flash.

Run directly to print the map and self-check it:  python fwimage.py
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
FW_DIR = os.environ.get("DZ1200_FW_DIR", os.path.join(REPO, "firmware"))
FLASH_BASE = 0x00100000


@dataclass(frozen=True)
class Segment:
    name: str
    addr: int          # run address
    size: int
    file_off: int | None  # None = uninitialised (bss / peripheral)
    perm: str          # 'rx', 'rw', 'r', 'io'
    note: str = ""


@dataclass(frozen=True)
class Image:
    key: str
    file: str
    title: str
    entry: int
    cinit: int         # flash address of the .cinit table
    segments: tuple[Segment, ...] = field(default_factory=tuple)

    def raw(self) -> bytes:
        with open(os.path.join(FW_DIR, self.file), "rb") as fh:
            return fh.read()

    def seg_bytes(self, seg: Segment) -> bytes:
        return self.raw()[seg.file_off:seg.file_off + seg.size]


# (name, flash source, run address, size) as programmed into the start-up code.
IMAGES = {
    "md_boot": Image("md_boot", "DZ12MD.DAT", "MD boot loader", 0x00100000, 0x00100C70, (
        Segment("IRAM_CODE", 0x00000004, 0x63DE, 0x00CC0, "rx", "vectors + RAM-resident boot code"),
        Segment("IRAM_BSS", 0x000063E4, 0x1C1C, None, "rw", "stacks / bss"),
        Segment("FLASH_BOOT", 0x00100000, 0x10000, 0x00000, "rx", "boot sector(s)"),
        Segment("SDRAM", 0x00900000, 0x00800000, None, "rw", "8 MiB SDRAM"),
    )),
    "md_app": Image("md_app", "DZ12MD.DAT", "MD application", 0x00110000, 0x00110260, (
        Segment("IRAM_LOW", 0x00000000, 0x1F0, None, "rw", "vectors + exception stacks"),
        Segment("IRAM_CODE", 0x000001F0, 0x3060, 0x347C0, "rx", "RAM-resident code"),
        Segment("IRAM_BSS", 0x00003250, 0x4DB0, None, "rw", ""),
        Segment("FLASH_APP", 0x00110000, 0x277C0 - 0x3000, 0x10000, "rx", "start-up, .cinit, DSP image, .const"),
        Segment("SDRAM_CODE", 0x00900000, 0x37010, 0x37820, "rx", "main ARM code + const"),
        Segment("SDRAM_BSS", 0x00937010, 0x00800000 - 0x37010, None, "rw", "8 MiB SDRAM remainder"),
    )),
    "sc_boot": Image("sc_boot", "DZ12SC.DAT", "SC boot loader", 0x00100000, 0x001035F0, (
        Segment("IRAM_CODE", 0x00000004, 0x29D6, 0x03630, "rx", "vectors + RAM-resident boot code"),
        Segment("IRAM_BSS", 0x000029DC, 0x5624, None, "rw", "stacks / bss"),
        Segment("FLASH_BOOT", 0x00100000, 0x10000, 0x00000, "rx", "boot sector(s)"),
        Segment("SDRAM", 0x00900000, 0x01000000, None, "rw", "16 MiB SDRAM"),
    )),
    "sc_app": Image("sc_app", "DZ12SC.DAT", "SC application", 0x00110000, 0x00110260, (
        Segment("IRAM_LOW", 0x00000000, 0x320, None, "rw", "vectors + exception stacks"),
        Segment("IRAM_CODE", 0x00000320, 0x3C08, 0x138E60, "rx", "RAM-resident code"),
        Segment("IRAM_BSS", 0x00003F28, 0x40D8, None, "rw", ""),
        Segment("FLASH_APP", 0x00110000, 0x128E60, 0x10000, "rx", "start-up, .cinit, bitmaps, DSP image, .const"),
        Segment("SDRAM_CODE", 0x00900000, 0x44770, 0x13CA70, "rx", "main ARM code + const"),
        Segment("SDRAM_BSS", 0x00944770, 0x01000000 - 0x44770, None, "rw", "16 MiB SDRAM remainder"),
    )),
}

# Regions shared by every program.
COMMON = (
    Segment("PERIPH", 0x00030000, 0x1000, None, "io", "TI DSC peripheral registers"),
    Segment("DSP_HPI", 0x00040000, 0x20000, None, "io", "C54x memory seen through the host port"),
)

# Devices on the external bus (service manual AD0404041C0): the MD side has the
# MN5772 SD host and the ATAPI CD drive, the SC side the LCD controller.
EXTERNAL = {
    "md": (Segment("SD_HOST", 0x05100000, 0x200, None, "io", "MN5772AA SD host (CE0)"),
           Segment("ATAPI", 0x06900000, 0x40, None, "io", "ATAPI CD drive (CE1)")),
    "sc": (Segment("LCD", 0x06900000, 0x10, None, "io", "LCD controller (CE1)"),),
}


def io_segments(key: str) -> tuple:
    """Peripheral and external-bus blocks visible to one program."""
    return COMMON + EXTERNAL[key[:2]]


def cinit_records(img: Image):
    """Yield (dst, data) from the TI .cinit table: [len][dst][data], 4-aligned, len 0 ends."""
    d = img.raw()
    o = img.cinit - FLASH_BASE
    while True:
        n, = struct.unpack_from("<I", d, o)
        if n == 0:
            return
        dst, = struct.unpack_from("<I", d, o + 4)
        yield dst, d[o + 8:o + 8 + n]
        o = (o + 8 + n + 3) & ~3


def memory(img: Image) -> dict[int, bytes]:
    """Initialised run-time segments keyed by address."""
    return {s.addr: img.seg_bytes(s) for s in img.segments if s.file_off is not None}


def main() -> None:
    for img in IMAGES.values():
        raw = img.raw()
        print(f"{img.key}: {img.title}  file={img.file} ({len(raw)} bytes) entry={img.entry:#010x}")
        for s in img.segments:
            src = "bss" if s.file_off is None else f"file {s.file_off:#08x}-{s.file_off + s.size:#08x}"
            print(f"   {s.addr:08x}-{s.addr + s.size:08x} {s.perm:3s} {s.name:11s} {src:28s} {s.note}")
            if s.file_off is not None and s.file_off + s.size > len(raw):
                raise SystemExit("segment runs past end of file")
        recs = list(cinit_records(img))
        print(f"   .cinit {len(recs)} records, {sum(len(b) for _, b in recs)} bytes")
    # The application's last copied section must end exactly at end of file.
    for key in ("md_app", "sc_app"):
        img = IMAGES[key]
        code = next(s for s in img.segments if s.name == "SDRAM_CODE")
        assert code.file_off + code.size == len(img.raw()), key
    print("self-check ok: SDRAM_CODE ends exactly at end of file in both images")


if __name__ == "__main__":
    main()
