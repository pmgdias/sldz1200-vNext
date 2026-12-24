"""Who uses an address?   python xref.py <export_dir> <hex addr or name> [...]

Searches the exported disassembly (ghidra_export.py) for every reference to an
address or symbol and prints the function, the instruction and its address.
"""
import os
import re
import sys

out = sys.argv[1]
for q in sys.argv[2:]:
    pat = re.compile(rf"\b(0x0*{q.lstrip('0')}|{q}|\w+_{q.zfill(8)})\b", re.I) if re.fullmatch(r"[0-9a-fA-F]+", q) \
        else re.compile(rf"\b{re.escape(q)}\b")
    print(f"== {q}")
    fn, n = "", 0
    for ln in open(os.path.join(out, "asm.lst"), encoding="utf-8"):
        if ln.startswith("; ----"):
            fn = ln.split()[-1]
            continue
        if pat.search(ln[10:]):
            n += 1
            if n <= 60:
                print(f"   {fn:36s} {ln.rstrip()}")
    print(f"   {n} references")
