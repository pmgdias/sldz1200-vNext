"""Join decompiled functions of an address range into one readable file.

    python bundle.py <export_dir> <out.c> <lo-hi> [<lo-hi> ...]     (hex, hi exclusive)
"""
import os
import re
import sys

src, out = sys.argv[1], sys.argv[2]
rng = [tuple(int(x, 16) for x in r.split("-")) for r in sys.argv[3:]]
n = size = 0
with open(out, "w", encoding="utf-8", newline="\n") as fh:
    for f in sorted(os.listdir(os.path.join(src, "c"))):
        a = int(f[:8], 16)
        if any(lo <= a < hi for lo, hi in rng):
            t = open(os.path.join(src, "c", f), encoding="utf-8").read()
            t = re.sub(r"^\s*/\* WARNING: (Function: .*replaced with injection|Do nothing block|Globals starting with).*\*/\n", "", t, flags=re.M)
            t = re.sub(r"\n\s*\n+", "\n", t)
            t = t.replace("undefined4", "u32").replace("undefined2", "u16").replace("undefined1", "u8")
            fh.write(t.rstrip() + "\n\n")
            n += 1
            size += len(t)
print(f"{out}: {n} functions, {size} bytes")
