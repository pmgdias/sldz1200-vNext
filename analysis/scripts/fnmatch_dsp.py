"""Match functions between the DSP programs (addresses masked).

    python fnmatch_dsp.py out.tsv
"""
import hashlib
import sys
from collections import defaultdict

import dspscan


def sig(p, f):
    parts, n = [], 0
    a = f
    while a < p.end[f]:
        i = p.insn.get(a)
        if i is None:
            parts.append("?")
            a += 1
            continue
        w = list(i.words)
        if i.target is not None:
            w[-1] = i.target - f if f <= i.target < p.end[f] else 0xFFFF
        elif i.data and i.data[0] >= 0x100:
            w = [0xFFFE if x in i.data else x for x in w]
        elif i.mn in ("STM", "ST", "LD", "ADD", "SUB") and i.imm is not None and i.imm >= 0x400 and len(w) > 1:
            w[-1] = 0xFFFD
        parts.append(",".join(f"{x:04x}" for x in w))
        n += i.size
        a += i.size
    while parts and parts[-1] == "f495":
        parts.pop()
    return hashlib.md5(" ".join(parts).encode()).hexdigest(), n


if __name__ == "__main__":
    names = list(dspscan.PROGRAMS)
    progs = {n: dspscan.Program(n) for n in names}
    g = defaultdict(list)
    for n, p in progs.items():
        for f in p.order:
            if 0x7F80 <= f < 0x8000:
                continue
            h, k = sig(p, f)
            if k >= 4:
                g[h].append((n, f, k))
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as fh:
        fh.write("words\t" + "\t".join(names) + "\n")
        for h, v in sorted(g.items(), key=lambda kv: (names.index(kv[1][0][0]), kv[1][0][1])):
            if len({n for n, _, _ in v}) > 1:
                fh.write(f"{v[0][2]}\t" + "\t".join(" ".join(f"{a:04x}" for m, a, _ in v if m == n) for n in names) + "\n")
    print(f"{'':12s}" + "".join(f"{n[3:]:>12s}" for n in names) + "   (words of code in functions shared by each pair)")
    for x in names:
        row = []
        for y in names:
            row.append(sum(k for v in g.values() for (m, a, k) in v if m == x and any(q == y for q, _, _ in v)))
        print(f"{x:12s}" + "".join(f"{r:12d}" for r in row))
