"""Merge analysts' name tables into analysis/symbols/<image>.csv, with checks.

    python merge_names.py <image> <file.csv> [...]

A row is rejected (and reported) when its address is not in the program, a
function row does not start on a known function, or the name is not a C
identifier.  Duplicate names get the address appended.  Names already proven by
emulation (rtsid.py) are kept unless the new row says why they are wrong.
"""
from __future__ import annotations

import csv
import re
import sys

import dspscan
import fwimage
import symbols

FIELDS = ["address", "kind", "name", "prototype", "confidence", "comment"]
RANK = {"high": 3, "medium": 2, "low": 1, "": 0}
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def merge(image: str, files: list[str]) -> None:
    dsp = image in dspscan.PROGRAMS
    if dsp:
        prog = dspscan.Program(image)
        funcs = set(prog.order)
        ok_addr = lambda a: 0 <= a < 0x10000
    else:
        import armscan
        s = armscan.run(image)
        funcs = set(s.funcs)
        segs = [(x.addr, x.addr + x.size) for x in list(fwimage.IMAGES[image].segments) + list(fwimage.io_segments(image))]
        ok_addr = lambda a: any(lo <= a < hi for lo, hi in segs)
    cur = {r["addr"]: {k: r.get(k, "") or "" for k in FIELDS} for r in symbols.load(image)}
    regs = {r["addr"] for r in symbols.load("registers") + symbols.load("external_" + image[:2])}
    stats = dict(read=0, added=0, updated=0, kept=0, bad_addr=0, bad_name=0, not_func=0, register=0)
    problems = []
    for path in files:
        with open(path, encoding="utf-8", newline="") as fh:
            rd = csv.DictReader(fh)
            if rd.fieldnames != FIELDS:
                sys.exit(f"{path}: header is {rd.fieldnames}")
            for r in rd:
                stats["read"] += 1
                r = {k: (r.get(k) or "").strip() for k in FIELDS}
                try:
                    a = int(r["address"], 16)
                except ValueError:
                    stats["bad_addr"] += 1
                    problems.append(f"bad address {r['address']!r} {r['name']}")
                    continue
                if not ok_addr(a):
                    stats["bad_addr"] += 1
                    problems.append(f"{a:08x} {r['name']}: outside the program")
                    continue
                if not IDENT.match(r["name"]):
                    stats["bad_name"] += 1
                    problems.append(f"{a:08x} {r['name']!r}: not an identifier")
                    continue
                if a in regs and not dsp:
                    stats["register"] += 1
                    continue
                if r["kind"] == "func" and a not in funcs:
                    r["kind"] = "code"
                    stats["not_func"] += 1
                r["address"] = f"{a:08x}"
                old = cur.get(a)
                if old is None:
                    stats["added"] += 1
                    cur[a] = r
                elif "rtsid" in old["comment"] and "wrong" not in r["comment"].lower():
                    stats["kept"] += 1
                elif RANK.get(r["confidence"], 0) >= RANK.get(old["confidence"], 0):
                    stats["updated"] += 1
                    cur[a] = r
                else:
                    stats["kept"] += 1
    used = {}
    for a in sorted(cur, key=lambda x: (-RANK.get(cur[x]["confidence"], 0), x)):
        n = cur[a]["name"]
        if n in used:
            cur[a]["name"] = f"{n}_{a:x}"
        used[cur[a]["name"]] = a
    with open(f"{symbols.SYMDIR}/{image}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        for a in sorted(cur):
            w.writerow(cur[a])
    named = sum(1 for a in cur if a in funcs)
    conf = {c: sum(1 for a in cur if a in funcs and cur[a]["confidence"] == c) for c in ("high", "medium", "low")}
    print(f"{image}: {stats}\n   functions named {named}/{len(funcs)} {conf}, data/labels {len(cur) - named}")
    for p in problems[:15]:
        print("   !", p)


if __name__ == "__main__":
    merge(sys.argv[1], sys.argv[2:])
