"""Identify compiler-runtime functions by running them in an emulator.

Every small function is executed with random inputs and compared with a list of
hypotheses (integer division, soft-float, memcpy, strlen, ...).  A name is given
only when every trial matches.    python rtsid.py [image ...]
"""
from __future__ import annotations

import random
import struct
import sys

from unicorn import UC_ARCH_ARM, UC_MODE_ARM, Uc, UcError
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

import armscan
import fwimage

STOP = 0x30000000
BUF = 0x01000000
M = 0xFFFFFFFF
R = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]


class Emu:
    def __init__(self, key):
        self.img = fwimage.IMAGES[key]
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.mem_map(0, 0x10000)
        uc.mem_map(0x100000, 0x200000)
        uc.mem_map(0x900000, 0x1000000)
        uc.mem_map(STOP, 0x1000)
        for a, b in fwimage.memory(self.img).items():
            uc.mem_write(a, b)

    def call(self, f, *args, n=20000):
        uc = self.uc
        for r, v in zip(R, list(args) + [0] * (4 - len(args))):
            uc.reg_write(r, v & M)
        uc.reg_write(UC_ARM_REG_CPSR, 0x1F)
        uc.reg_write(UC_ARM_REG_SP, 0x7F00)
        uc.reg_write(UC_ARM_REG_LR, STOP)
        try:
            uc.emu_start(f, STOP, count=n)
        except UcError:
            return None
        if uc.reg_read(UC_ARM_REG_PC) != STOP:
            return None
        return uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)


def s32(x):
    x &= M
    return x - (1 << 32) if x >> 31 else x


def fbits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def bitsf(x):
    return struct.unpack("<f", struct.pack("<I", x))[0]


def dwords(x):
    """TI stores doubles high word first in the lower register."""
    hi, lo = struct.unpack(">II", struct.pack(">d", x))
    return hi, lo


def words2d(hi, lo):
    return struct.unpack(">d", struct.pack(">II", hi & M, lo & M))[0]


rnd = random.Random(1200)
INTS = [(rnd.getrandbits(rnd.randint(1, 32)), rnd.getrandbits(rnd.randint(1, 32)) or 1) for _ in range(24)]
INTS += [(-abs(s32(a)) & M, b & 0x7FFFFFFF or 3) for a, b in INTS[:6]] + [(100, 7), (0xFFFFFF9C, 7), (100, 0xFFFFFFF9)]
FL = [rnd.uniform(-1, 1) * 10 ** rnd.randint(-6, 6) for _ in range(20)]


def t_int(fn):
    def test(e, f):
        for a, b in INTS:
            want = fn(a, b)
            if want is None:
                continue
            got = e.call(f, a, b)
            if got is None or any(w is not None and (g ^ w) & M for g, w in zip(got, want)):
                return False
        return True
    return test


def tdiv(a, b):
    q = abs(s32(a)) // abs(s32(b)) if b else 0
    q = -q if (s32(a) < 0) != (s32(b) < 0) else q
    return (s32(a) - q * s32(b)) & M, q & M


def near(x, y, eps):
    return x == y or abs(x - y) <= eps * max(abs(x), abs(y))


def t_f2(fn):
    def test(e, f):
        for i in range(len(FL)):
            a, b = bitsf(fbits(FL[i])), bitsf(fbits(FL[-1 - i]))
            r = e.call(f, fbits(a), fbits(b))
            if r is None or not near(bitsf(r[0]), fn(a, b), 3e-7):
                return False
        return True
    return test


def t_d2(fn):
    def test(e, f):
        for i in range(len(FL)):
            a, b = FL[i], FL[-1 - i]
            r = e.call(f, *dwords(a), *dwords(b))
            if r is None or not near(words2d(*r), fn(a, b), 1e-14):
                return False
        return True
    return test


def t_cmp(kind):
    def test(e, f):
        seen = set()
        for i in range(len(FL)):
            for a, b in ((FL[i], FL[-1 - i]), (FL[i], FL[i])):
                if kind == "f":
                    a, b = bitsf(fbits(a)), bitsf(fbits(b))
                    r = e.call(f, fbits(a), fbits(b))
                else:
                    r = e.call(f, *dwords(a), *dwords(b))
                if r is None:
                    return False
                c = (a > b) - (a < b)
                s = s32(r[0])
                if (s > 0) - (s < 0) != c:
                    return False
                seen.add(c)
        return seen == {-1, 0, 1}
    return test


def t_conv(mk, chk):
    def test(e, f):
        for v in [0, 1, 2, 3, 100, 12345, 7654321, 2000000000] + [int(x) for x in FL if abs(x) >= 1]:
            a = mk(v)
            if a is None:
                continue
            r = e.call(f, *a)
            if r is None or not chk(r, v):
                return False
        return True
    return test


def buf(e, off, data):
    e.uc.mem_write(BUF + off, data)
    return BUF + off


def t_memcpy(e, f):
    for n in (0, 1, 3, 4, 7, 16, 33, 100):
        for sa in (0, 1, 2):
            src = bytes(rnd.getrandbits(8) for _ in range(n + 8))
            s = buf(e, 0x100 + sa, src)
            d = buf(e, 0x400, b"\xA5" * (n + 8))
            r = e.call(f, d, s, n)
            got = bytes(e.uc.mem_read(d, n + 4))
            if r is None or got != src[:n] + b"\xA5" * 4:
                return False
    return True


def t_memset(e, f):
    for n in (0, 1, 5, 16, 37):
        d = buf(e, 0x400, b"\xA5" * (n + 8))
        if e.call(f, d, 0x3C, n) is None or bytes(e.uc.mem_read(d, n + 4)) != b"\x3C" * n + b"\xA5" * 4:
            return False
    return True


def t_strlen(e, f):
    return all((e.call(f, buf(e, 0x100, s + b"\0zz")) or (None,))[0] == len(s) for s in (b"", b"a", b"hello", b"x" * 40))


def sgn(x):
    return (x > 0) - (x < 0)


STRS = [(b"abc", b"abc"), (b"abc", b"abd"), (b"b", b"abc"), (b"", b"a"), (b"abcd", b"abc"), (b"", b"")]


def t_strcmp(e, f):
    for a, b in STRS:
        r = e.call(f, buf(e, 0x100, a + b"\0"), buf(e, 0x200, b + b"\0"))
        if r is None or sgn(s32(r[0])) != sgn((a > b) - (a < b)):
            return False
    return True


def t_ncmp(stop_at_nul):
    def test(e, f):
        cases = [(b"abcX", b"abcY", 3), (b"abcX", b"abcY", 4), (b"abd", b"abc", 3), (b"a", b"b", 0), (b"ab\0X", b"ab\0Y", 4)]
        for a, b, n in cases:
            r = e.call(f, buf(e, 0x100, a + b"\0"), buf(e, 0x200, b + b"\0"), n)
            x, y = a[:n], b[:n]
            if stop_at_nul:
                x, y = x.split(b"\0")[0], y.split(b"\0")[0]
            if r is None or sgn(s32(r[0])) != sgn((x > y) - (x < y)):
                return False
        return True
    return test


def t_strcpy(e, f):
    for s in (b"", b"a", b"hello world"):
        d = buf(e, 0x400, b"\xA5" * 32)
        if e.call(f, d, buf(e, 0x100, s + b"\0")) is None or bytes(e.uc.mem_read(d, len(s) + 2)) != s + b"\0\xA5":
            return False
    return True


def t_strncpy(e, f):
    for s, n in ((b"hello", 3), (b"hi", 6), (b"abc", 3)):
        d = buf(e, 0x400, b"\xA5" * 32)
        want = s[:n].ljust(n, b"\0")
        if e.call(f, d, buf(e, 0x100, s + b"\0"), n) is None or bytes(e.uc.mem_read(d, n + 1)) != want + b"\xA5":
            return False
    return True


def t_strcat(e, f):
    for a, b in ((b"foo", b"bar"), (b"", b"x")):
        d = buf(e, 0x400, a + b"\0" + b"\xA5" * 16)
        if e.call(f, d, buf(e, 0x100, b + b"\0")) is None or bytes(e.uc.mem_read(d, len(a + b) + 1)) != a + b + b"\0":
            return False
    return True


def t_strchr(last):
    def test(e, f):
        for s, c in ((b"hello", b"l"), (b"hello", b"h"), (b"hello", b"z"), (b"a/b/c", b"/")):
            p = buf(e, 0x100, s + b"\0")
            i = s.rfind(c) if last else s.find(c)
            r = e.call(f, p, c[0])
            if r is None or r[0] != (0 if i < 0 else p + i):
                return False
        return True
    return test


def t_atoi(e, f):
    return all((e.call(f, buf(e, 0x100, s + b"\0")) or (None,))[0] == v & M
               for s, v in ((b"0", 0), (b"42", 42), (b"-17", -17), (b"  99x", 99)))


def t_ctype(fn):
    def test(e, f):
        for c in range(1, 127):
            r = e.call(f, c)
            if r is None or r[0] != fn(c):
                return False
        return True
    return test


def small(v):
    return abs(v) < 2 ** 31


# name, prototype, comment, test
HYP = [
    ("I_DIV", "longlong I_DIV(int num, int den)", "TI RTS I$DIV: remainder in r0, quotient in r1", t_int(lambda a, b: tdiv(a, b))),
    ("U_DIV", "ulonglong U_DIV(uint num, uint den)", "TI RTS U$DIV: remainder in r0, quotient in r1", t_int(lambda a, b: (a % b, a // b))),
    ("FS_ADD", "float FS_ADD(float a, float b)", "TI RTS single-precision add", t_f2(lambda a, b: a + b)),
    ("FS_SUB", "float FS_SUB(float a, float b)", "TI RTS single-precision subtract", t_f2(lambda a, b: a - b)),
    ("FS_MUL", "float FS_MUL(float a, float b)", "TI RTS single-precision multiply", t_f2(lambda a, b: a * b)),
    ("FS_DIV", "float FS_DIV(float a, float b)", "TI RTS single-precision divide", t_f2(lambda a, b: a / b)),
    ("FD_ADD", "", "TI RTS double add", t_d2(lambda a, b: a + b)),
    ("FD_SUB", "", "TI RTS double subtract", t_d2(lambda a, b: a - b)),
    ("FD_MUL", "", "TI RTS double multiply", t_d2(lambda a, b: a * b)),
    ("FD_DIV", "", "TI RTS double divide", t_d2(lambda a, b: a / b)),
    ("FS_CMP", "", "TI RTS single-precision compare", t_cmp("f")),
    ("FD_CMP", "", "TI RTS double compare", t_cmp("d")),
    ("FS_ITOF", "float FS_ITOF(int v)", "TI RTS int to float", t_conv(lambda v: (v,) if small(v) else None, lambda r, v: near(bitsf(r[0]), v, 1e-7))),
    ("FD_ITOD", "", "TI RTS int to double", t_conv(lambda v: (v,) if small(v) else None, lambda r, v: words2d(*r) == v)),
    ("FS_FTOI", "int FS_FTOI(float v)", "TI RTS float to int", t_conv(lambda v: (fbits(v),) if abs(v) < 2 ** 23 else None, lambda r, v: s32(r[0]) == v)),
    ("FD_DTOI", "", "TI RTS double to int", t_conv(lambda v: dwords(v) if small(v) else None, lambda r, v: s32(r[0]) == v)),
    ("FS_TOD", "", "TI RTS float to double", t_conv(lambda v: (fbits(v),) if abs(v) < 2 ** 23 else None, lambda r, v: words2d(*r) == v)),
    ("FD_TOF", "", "TI RTS double to float", t_conv(lambda v: dwords(v), lambda r, v: near(bitsf(r[0]), v, 1e-7))),
    ("memcpy", "void * memcpy(void *dst, void *src, uint n)", "", t_memcpy),
    ("memset", "void * memset(void *dst, int c, uint n)", "", t_memset),
    ("strlen", "int strlen(char *s)", "", t_strlen),
    ("strcmp", "int strcmp(char *a, char *b)", "", t_strcmp),
    ("strncmp", "int strncmp(char *a, char *b, uint n)", "", t_ncmp(True)),
    ("memcmp", "int memcmp(void *a, void *b, uint n)", "", t_ncmp(False)),
    ("strcpy", "char * strcpy(char *dst, char *src)", "", t_strcpy),
    ("strncpy", "char * strncpy(char *dst, char *src, uint n)", "", t_strncpy),
    ("strcat", "char * strcat(char *dst, char *src)", "", t_strcat),
    ("strchr", "char * strchr(char *s, int c)", "", t_strchr(False)),
    ("strrchr", "char * strrchr(char *s, int c)", "", t_strchr(True)),
    ("atoi", "int atoi(char *s)", "", t_atoi),
    ("toupper", "int toupper(int c)", "", t_ctype(lambda c: c - 32 if 97 <= c <= 122 else c)),
    ("tolower", "int tolower(int c)", "", t_ctype(lambda c: c + 32 if 65 <= c <= 90 else c)),
]


def identify(key):
    e = Emu(key)
    s = armscan.run(key)
    order = sorted(s.funcs)
    out = []
    for a, b in zip(order, order[1:] + [order[-1] + 0x100]):
        if not 8 <= b - a <= 0x500:
            continue
        for nm, proto, cm, test in HYP:
            try:
                ok = test(e, a)
            except UcError:
                ok = False
            if ok:
                out.append((a, nm, proto, cm))
                break
    return out


if __name__ == "__main__":
    for k in sys.argv[1:] or fwimage.IMAGES:
        for a, nm, proto, cm in identify(k):
            print(f"{k}\t{a:08x}\t{nm}\t{proto}\t{cm}")
