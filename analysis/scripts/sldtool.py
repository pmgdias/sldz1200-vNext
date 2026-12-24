"""Pack and unpack the compressed ".SLD" variant of the update files.

    python sldtool.py unpack DZ12MD.SLD DZ12MD.DAT
    python sldtool.py pack   DZ12MD.DAT DZ12MD.SLD [4|8]

Layout, from the decoders at MD boot 0x00004188 / 0x00004414:

    "SLIDE"  '4' or '8'  1 byte (not read)  1 byte (not read)
    3-byte big-endian uncompressed size
    LZSS stream: flag byte, LSB first; 1 = literal, 0 = 2-byte match
        SLIDE4: 4096-byte ring, start 0xFEE,  pos = b0 | (b1 & 0xF0) << 4, len = (b1 & 0x0F) + 3
        SLIDE8: 8192-byte ring, start 0x1FF6, pos = b0 | (b1 & 0xF8) << 5, len = (b1 & 0x07) + 3
    The ring starts zero-filled.

There is no checksum: the boot loader trusts whatever this expands to.
"""
from __future__ import annotations

import sys

PARAM = {"4": (4096, 4, 0xF0, 4, 0x0F), "8": (8192, 3, 0xF8, 5, 0x07)}


def unpack(b: bytes) -> bytes:
    if b[:5] != b"SLIDE":
        raise ValueError("no SLIDE header: the boot loader would flash this file as is")
    n, _, hmask, hshift, lmask = PARAM[chr(b[5])]
    size = int.from_bytes(b[8:11], "big")
    f = lmask + 3
    ring = bytearray(n)
    r = n - f
    out = bytearray()
    p, flags = 11, 0
    while len(out) < size:
        flags >>= 1
        if not flags & 0x100:
            flags = b[p] | 0xFF00
            p += 1
        if flags & 1:
            c = b[p]
            p += 1
            out.append(c)
            ring[r] = c
            r = (r + 1) & (n - 1)
        else:
            pos = b[p] | (b[p + 1] & hmask) << hshift
            ln = (b[p + 1] & lmask) + 3
            p += 2
            for k in range(ln):
                c = ring[(pos + k) & (n - 1)]
                out.append(c)
                ring[r] = c
                r = (r + 1) & (n - 1)
    return bytes(out)


def pack(d: bytes, kind: str = "4") -> bytes:
    n, lbits, hmask, hshift, lmask = PARAM[kind]
    if len(d) >= 1 << 24:
        raise ValueError("size field is 24 bits")
    f = lmask + 3
    start = n - f
    out = bytearray(b"SLIDE" + kind.encode() + b"\0\0" + len(d).to_bytes(3, "big"))
    chains: dict[bytes, list[int]] = {}
    i = 0
    while i < len(d):
        fpos = len(out)
        out.append(0)
        flags = 0
        for bit in range(8):
            if i >= len(d):
                break
            best, bpos = 0, 0
            key = d[i:i + 3]
            if len(key) == 3:
                cand = chains.get(key, ())
                for j in reversed(cand[-64:]):
                    if i - j > n - f:
                        break
                    m = 3
                    while m < f and i + m < len(d) and d[j + m] == d[i + m]:
                        m += 1
                    if m > best:
                        best, bpos = m, j
                        if m == f:
                            break
            if best >= 3:
                pos = (start + bpos) & (n - 1)
                out += bytes((pos & 0xFF, (pos >> hshift) & hmask | (best - 3)))
                step = best
            else:
                flags |= 1 << bit
                out.append(d[i])
                step = 1
            for k in range(i, min(i + step, len(d) - 2)):
                chains.setdefault(d[k:k + 3], []).append(k)
            i += step
        out[fpos] = flags
    return bytes(out)


if __name__ == "__main__":
    mode, src, dst = sys.argv[1:4]
    data = open(src, "rb").read()
    res = unpack(data) if mode == "unpack" else pack(data, sys.argv[4] if len(sys.argv) > 4 else "4")
    open(dst, "wb").write(res)
    print(f"{len(data)} -> {len(res)} bytes")
