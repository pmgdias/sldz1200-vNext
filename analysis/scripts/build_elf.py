"""Wrap each firmware program in an ELF32 file with its run-time memory map.

    python build_elf.py <out_dir>

The result opens in IDA, Binary Ninja, Ghidra, radare2 or objdump with every
section at the address it runs from, and carries the names in
analysis/symbols/<image>.csv.  It is for analysis only: it is not an update file.
"""
from __future__ import annotations

import os
import struct
import sys

import armscan
import fwimage
import symbols

SHF_WRITE, SHF_ALLOC, SHF_EXEC = 1, 2, 4


def build(key: str, out: str) -> str:
    img = fwimage.IMAGES[key]
    segs = list(img.segments) + list(fwimage.io_segments(key))
    strtab, shstr = bytearray(b"\0"), bytearray(b"\0")

    def intern(tab, s):
        off = len(tab)
        tab.extend(s.encode() + b"\0")
        return off

    body = bytearray()
    ehsize, phsize, shsize = 52, 32, 40
    loadable = [s for s in segs if s.perm != "io"]
    data_off = ehsize + phsize * len(loadable)
    sh = [struct.pack("<10I", *([0] * 10))]
    ph = []
    index = {}
    for s in segs:
        flags = SHF_ALLOC | (SHF_WRITE if s.perm in ("rw", "io") else 0) | (SHF_EXEC if s.perm == "rx" else 0)
        off = data_off + len(body)
        if s.file_off is not None:
            pad = (s.addr - off) % 4
            body.extend(b"\0" * pad)
            off += pad
            body.extend(img.seg_bytes(s))
        index[s.name] = len(sh)
        sh.append(struct.pack("<10I", intern(shstr, "." + s.name.lower()), 1 if s.file_off is not None else 8, flags,
                              s.addr, off, s.size, 0, 0, 4, 0))
        if s in loadable:
            pf = 4 | (2 if flags & SHF_WRITE else 0) | (1 if flags & SHF_EXEC else 0)
            ph.append(struct.pack("<8I", 1, off, s.addr, s.addr, s.size if s.file_off is not None else 0, s.size, pf, 1))

    def shndx(a):
        for s in segs:
            if s.addr <= a < s.addr + s.size:
                return index[s.name]
        return 0xFFF1

    syms = [struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0)]
    scan = armscan.run(key)
    named = {r["addr"]: r for r in symbols.load(key)}
    # $a mapping symbols keep disassemblers in ARM state; $d marks literal pools
    prev = None
    for lo, hi in scan.code_ranges():
        for a in range(lo, hi, 4):
            kind = "$a" if a in scan.insn else "$d"
            if kind != prev or a == lo:
                syms.append(struct.pack("<IIIBBH", intern(strtab, kind), a, 0, 0, 0, shndx(a)))
                prev = kind
    nlocal = len(syms)
    for a in sorted(set(scan.funcs) | set(named)):
        r = named.get(a)
        is_func = a in scan.funcs or (r and r["kind"] == "func")
        nm = r["name"] if r else f"sub_{a:08x}"
        syms.append(struct.pack("<IIIBBH", intern(strtab, nm), a, 0, 0x12 if is_func else 0x11, 0, shndx(a)))
    for r in symbols.load("registers") + symbols.load("external_" + key[:2]):
        syms.append(struct.pack("<IIIBBH", intern(strtab, r["name"]), r["addr"], 2, 0x11, 0, shndx(r["addr"])))

    symblob = b"".join(syms)
    sym_off = data_off + len(body)
    body.extend(symblob)
    str_off = data_off + len(body)
    body.extend(strtab)
    names = [intern(shstr, n) for n in (".symtab", ".strtab", ".shstrtab")]
    shs_off = data_off + len(body)
    body.extend(shstr)
    n = len(sh)
    sh.append(struct.pack("<10I", names[0], 2, 0, 0, sym_off, len(symblob), n + 1, nlocal, 4, 16))
    sh.append(struct.pack("<10I", names[1], 3, 0, 0, str_off, len(strtab), 0, 0, 1, 0))
    sh.append(struct.pack("<10I", names[2], 3, 0, 0, shs_off, len(shstr), 0, 0, 1, 0))
    body.extend(b"\0" * (-(data_off + len(body)) % 4))
    sh_off = data_off + len(body)
    eh = struct.pack("<16sHHIIIIIHHHHHH", b"\x7fELF\x01\x01\x01" + b"\0" * 9, 2, 40, 1, img.entry, ehsize, sh_off,
                     0, ehsize, phsize, len(ph), shsize, len(sh), len(sh) - 1)
    path = os.path.join(out, f"{key}.elf")
    with open(path, "wb") as fh:
        fh.write(eh + b"".join(ph) + body + b"".join(sh))
    return path


if __name__ == "__main__":
    outdir = sys.argv[1]
    os.makedirs(outdir, exist_ok=True)
    for k in fwimage.IMAGES:
        print(build(k, outdir))
