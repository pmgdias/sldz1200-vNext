"""Load the hand-made symbol tables in analysis/symbols/.

<image>.csv columns: address,kind,name,prototype,confidence,comment
    kind        func | data | code (label only)
    confidence  high | medium | low
registers.csv columns: address,name,width,comment      (shared by all programs)
"""
from __future__ import annotations

import csv
import os

SYMDIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "symbols"))


def load(name: str) -> list[dict]:
    path = os.path.join(SYMDIR, name + ".csv")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("address")]
    for r in rows:
        r["addr"] = int(r["address"], 16)
    return rows
