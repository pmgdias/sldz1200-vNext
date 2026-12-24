"""Match identical functions across the four ARM programs.

Two functions match when their instruction sequences are equal after masking
addresses (branch targets and literal-pool contents).  Writes a table of groups
so that a name given in one program can be reused in the others.

    python fnmatch_arm.py out.tsv [--propagate]

--propagate copies names from analysis/symbols/<image>.csv to matching
functions that have none.
"""
from __future__ import annotations

import csv
import hashlib
import os
import sys
from collections import defaultdict

import armscan
import symbols

KEYS = ("md_boot", "md_app", "sc_boot", "sc_app")


def signature(s, a, end):
    parts, n = [], 0
    pool = []
    x = a
    while x < end:
        i = s.insn.get(x)
        if i is None:
            if x not in s.data:
                break
            x += 4
            continue
        m, o = i.mnemonic, i.op_str
        if m in ("bl",) or (m.startswith("b") and m not in ("bic", "bx", "bics") and o.startswith("#")):
            t = i.operands[0].imm & 0xFFFFFFFF
            o = f"@{t - x}" if a <= t < end and m != "bl" else "@ext"
        elif m.startswith("ldr") and "[pc" in o:
            t, v = s.pool(i)
            pool.append(v)
            # keep small constants, mask anything that looks like an address
            o = o.split(",")[0] + "," + (f"={v:x}" if v is not None and (v < 0x100 or 0x30000 <= v < 0x31000 or v > 0x10000000)
                                        else "=ptr")
        parts.append(m + " " + o)
        n += 1
        x += 4
    return hashlib.md5("\n".join(parts).encode()).hexdigest(), n


def groups():
    g = defaultdict(list)
    for k in KEYS:
        s = armscan.run(k)
        order = sorted(s.funcs)
        for a, b in zip(order, order[1:] + [order[-1] + 0x1000]):
            h, n = signature(s, a, min(b, a + 0x4000))
            if n >= 3:
                g[h].append((k, a, n))
    return {h: v for h, v in g.items() if len({k for k, _, _ in v}) > 1}


if __name__ == "__main__":
    g = groups()
    names = {k: {r["addr"]: r for r in symbols.load(k)} for k in KEYS}
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as fh:
        fh.write("insns\t" + "\t".join(KEYS) + "\n")
        for h, v in sorted(g.items(), key=lambda kv: min(a for k, a, n in kv[1] if k == max(kv[1])[0])):
            row = {k: " ".join(f"{a:08x}" for kk, a, n in v if kk == k) for k in KEYS}
            fh.write(f"{v[0][2]}\t" + "\t".join(row[k] for k in KEYS) + "\n")
    tot = defaultdict(int)
    for v in g.values():
        for ks in {tuple(sorted({k for k, _, _ in v}))}:
            tot[ks] += 1
    print(sum(len(v) for v in g.values()), "functions in", len(g), "shared groups:", {"+".join(k): n for k, n in tot.items()})
    if "--propagate" in sys.argv:
        added = 0
        for v in g.values():
            # only unambiguous groups: one function per program
            if any(sum(1 for k2, _, _ in v if k2 == k) > 1 for k in KEYS):
                continue
            src = [(k, names[k][a]) for k, a, n in v if a in names[k]]
            if not src or max(n for _, _, n in v) < 6:
                continue
            best = max(src, key=lambda t: {"high": 3, "medium": 2, "low": 1}.get(t[1].get("confidence"), 0))
            for k, a, n in v:
                if a not in names[k]:
                    r = dict(best[1])
                    r.update(address=f"{a:08x}", addr=a, comment=(r.get("comment") or "") + f" [same code as {best[0]} {best[1]['address']}]")
                    names[k][a] = r
                    added += 1
        for k in KEYS:
            path = os.path.join(symbols.SYMDIR, k + ".csv")
            if names[k]:
                with open(path, "w", encoding="utf-8", newline="") as fh:
                    w = csv.DictWriter(fh, ["address", "kind", "name", "prototype", "confidence", "comment"], extrasaction="ignore")
                    w.writeheader()
                    for a in sorted(names[k]):
                        w.writerow(names[k][a])
        print("propagated", added, "names")
