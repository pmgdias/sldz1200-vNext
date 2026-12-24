"""Look at initialised memory of a program at its run-time address.

    python peek.py <image> <hex addr> [count] [b|h|w|s|p]
        b bytes, h halfwords, w words, s strings (count = how many), p pointers with what they point at
"""
import struct
import sys

import fwimage
import symbols


def mem(key):
    img = fwimage.IMAGES[key]
    m = dict(fwimage.memory(img))
    for a, b in fwimage.cinit_records(img):
        m[a] = b
    return m


def read(m, a, n):
    for base, b in m.items():
        if base <= a < base + len(b):
            return b[a - base:a - base + n]
    return b""


def cstr(m, a, limit=80):
    b = read(m, a, limit)
    z = b.find(b"\0")
    b = b[:z] if z >= 0 else b
    return b.decode("latin1") if len(b) >= 2 and all(32 <= c < 127 for c in b) else None


if __name__ == "__main__":
    key, a = sys.argv[1], int(sys.argv[2], 16)
    n = int(sys.argv[3], 0) if len(sys.argv) > 3 else 64
    f = sys.argv[4] if len(sys.argv) > 4 else "w"
    m = mem(key)
    names = {r["addr"]: r["name"] for r in symbols.load(key) + symbols.load("registers") + symbols.load("external_" + key[:2])}
    if not read(m, a, 1):
        sys.exit(f"{a:08x} is not initialised memory (bss, register or unmapped)")
    if f == "s":
        for _ in range(n):
            b = read(m, a, 400)
            z = b.find(b"\0")
            print(f"{a:08x} {b[:z]!r}")
            a += z + 1
            while read(m, a, 1) in (b"\0", b"\xa0"):
                a += 1
    elif f == "p":
        for k in range(n):
            v, = struct.unpack("<I", read(m, a + 4 * k, 4))
            s = cstr(m, v)
            print(f"{a + 4 * k:08x}: {v:08x} {names.get(v, '')} {s!r}" if s else f"{a + 4 * k:08x}: {v:08x} {names.get(v, '')}")
    else:
        sz = {"b": 1, "h": 2, "w": 4}[f]
        per = 16 // sz
        for k in range(0, n, per):
            row = read(m, a + k * sz, min(per, n - k) * sz)
            v = [int.from_bytes(row[i:i + sz], "little") for i in range(0, len(row), sz)]
            print(f"{a + k * sz:08x}: " + " ".join(f"{x:0{sz * 2}x}" for x in v)
                  + ("  " + "".join(chr(c) if 32 <= c < 127 else "." for c in row) if f == "b" else ""))
