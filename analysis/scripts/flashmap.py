"""Account for every byte of the two update files.

    python flashmap.py [--md]        --md prints Markdown tables

Everything is derived from structures the firmware itself uses: start-up copy
tables, .cinit, DSP section tables, bitmap and font tables.
"""
from __future__ import annotations

import struct
import sys

import dspscan
import extract_assets
import fwimage

F = fwimage.FLASH_BASE


def spans(key_boot, key_app):
    raw = fwimage.IMAGES[key_app].raw()
    n = len(raw)
    out = []          # (start, end, what)
    b, a = fwimage.IMAGES[key_boot], fwimage.IMAGES[key_app]
    ram = next(s for s in b.segments if s.name == "IRAM_CODE")
    out.append((F, b.cinit, "boot loader: flash-resident code"))

    def cinit_end(img):
        o = img.cinit - F
        while True:
            k, = struct.unpack_from("<I", raw, o)
            if k == 0:
                return F + o + 4
            o = (o + 8 + k + 3) & ~3
    out.append((b.cinit, cinit_end(b), "boot loader: .cinit"))
    out.append((F + ram.file_off, F + ram.file_off + ram.size, "boot loader: RAM code (copied to 0x4)"))
    end = F + ram.file_off + ram.size
    k = end - F
    while raw[k] == 0xFF:
        k += 1
    out.append((end, F + k, "padding (0xFF) to the 64 KiB boundary"))
    out.append((a.entry, a.cinit, "application: start-up code"))
    out.append((a.cinit, cinit_end(a), "application: .cinit"))
    for nm, (key, table) in dspscan.PROGRAMS.items():
        if key != key_app:
            continue
        p = dspscan.Program(nm)
        lo = min(src for _, _, src, _ in p.sections)
        hi = max(src + 2 * len(w) for _, w, src, _ in p.sections)
        out.append((lo, hi, f"DSP program {nm} ({p.ident.split('|')[1]}, {p.ident.split('|')[0]})"))
        out.append((table, table + 12 * (len(p.sections) + 1), f"DSP section table of {nm}"))
    if key_app == "sc_app":
        for tab, cnt, name in extract_assets.BITMAPS:
            rows = [struct.unpack("<hhI", extract_assets.rd(tab + 8 * i, 8)) for i in range(cnt)]
            out.append((tab, tab + 8 * cnt, f"bitmap table '{name}'"))
            for w, h, ptr in rows:
                out.append((ptr, ptr + w * h, f"bitmaps '{name}'"))
        ft = extract_assets.FONT_TABLE
        out.append((ft, ft + 20 * extract_assets.FONT_COUNT, "font table"))
        fonts = [f for f in extract_assets.fonts() if f[5]]
        for i, w, h, _, st, data, prop in fonts:
            if prop:
                out.append((prop, prop + 4 * 224, f"font {i} width table"))
                size = max(extract_assets.u16(prop + 4 * c + 2) + ((extract_assets.rd(prop + 4 * c, 1)[0] >> 3) + 1) * h for c in range(224))
            else:
                size = 224 * st * h
            out.append((data, data + size, f"font {i} glyphs ({w}x{h})"))
    for s in a.segments:
        if s.name == "IRAM_CODE":
            out.append((F + s.file_off, F + s.file_off + s.size, f"application: internal-RAM code (runs at {s.addr:#x})"))
        elif s.name == "SDRAM_CODE":
            out.append((F + s.file_off, F + s.file_off + s.size, "application: main code and constants (runs at 0x900000)"))
    return raw, n, sorted(set(out))


def merge(sp):
    out = []
    for lo, hi, w in sp:
        if out and out[-1][2] == w and lo - out[-1][1] <= 4:
            out[-1] = (out[-1][0], max(hi, out[-1][1]), w)
        else:
            out.append((lo, hi, w))
    return out


def main():
    md = "--md" in sys.argv
    for f, kb, ka in (("DZ12MD.DAT", "md_boot", "md_app"), ("DZ12SC.DAT", "sc_boot", "sc_app")):
        raw, n, sp = spans(kb, ka)
        sp = merge(sp)
        rows, pos, unk = [], F, 0
        for lo, hi, w in sp:
            if lo > pos:
                gap = raw[pos - F:lo - F]
                if len(gap) > 7 or any(gap.strip(b"\0\xff")):
                    kind = "padding" if not gap.strip(b"\0\xff") else "constants (tables, strings) and code"
                    rows.append((pos, lo, kind))
                    unk += lo - pos if kind != "padding" else 0
            if hi > pos:
                rows.append((max(lo, pos), hi, w))
                pos = hi
        if pos < F + n:
            rows.append((pos, F + n, "unexplained"))
        print(("### " if md else "== ") + f"{f} ({n:,} bytes)")
        if md:
            print("\n| Flash address | File offset | Size | Contents |\n|---|---|---|---|")
        for lo, hi, w in rows:
            if md:
                print(f"| `{lo:08x}-{hi:08x}` | `{lo - F:06x}` | {hi - lo:,} | {w} |")
            else:
                print(f"  {lo:08x}-{hi:08x} {hi - lo:8d}  {w}")
        print(f"\nBytes not tied to a named structure: {unk:,} ({100 * unk / n:.1f} %)\n")


if __name__ == "__main__":
    main()
