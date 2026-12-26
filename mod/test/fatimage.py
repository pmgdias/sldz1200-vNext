"""Builds FAT12, FAT16, FAT32 and exFAT volumes of any size in memory (only the used sectors exist), with long file names and folders."""
import struct

SEC = 512


def short_name(name, used):
    """(11 bytes, needs a long name)"""
    base, dot, ext = name.rpartition(".") if "." in name[1:] else (name, "", "")
    ok = lambda s: "".join(c if c.isalnum() and ord(c) < 128 or c in "_-~!#$%&'()@^{}" else "_" for c in s.upper() if c not in " .")
    b, e = ok(base), ok(ext)[:3]
    fits = base == b and ext == e and len(b) <= 8 and len(ext) <= 3
    n = 1
    s = b
    while not fits:
        t = f"~{n}"
        s = b[:8 - len(t)] + t
        if (s, e) not in used:
            break
        n += 1
    used.add((s, e))
    return s.ljust(8).encode("ascii") + e.ljust(3).encode("ascii"), not fits


class Volume:
    """bits 12, 16 or 32; total = sectors of the partition; spc = sectors per cluster; start = first sector (0: no partition table)"""

    def __init__(self, bits, total, spc, start=8192, card_sectors=None, first_cluster=3):
        self.bits, self.total, self.spc, self.start = bits, total, spc, start
        self.sectors = card_sectors or start + total
        self.disk = {}
        self.res = 32 if bits == 32 else 1
        self.roots = 0 if bits == 32 else 512
        rs = self.roots * 32 // SEC
        spf = 1
        while True:
            n = (total - self.res - 2 * spf - rs) // spc
            need = ((n + 2) * {12: 3, 16: 4, 32: 8}[bits] // 2 + SEC - 1) // SEC
            if need <= spf:
                break
            spf = need
        self.clusters, self.spf = n, spf
        lo, hi = {12: (1, 4084), 16: (4085, 65524), 32: (65525, 0x0FFFFFF5)}[bits]
        assert lo <= n <= hi, f"{n} clusters do not make a FAT{bits}"
        self.fat0 = start + self.res
        self.root = self.fat0 + 2 * spf
        self.data = self.root + rs
        self.fat = {0: 0x0FFFFFF8, 1: 0x0FFFFFFF}
        self.free = first_cluster
        self.dirs = {}
        b = bytearray(SEC)
        b[0:3], b[3:11] = b"\xEB\x58\x90", b"MSDOS5.0"
        struct.pack_into("<HBHBHHBHHHII", b, 11, SEC, spc, self.res, 2, self.roots, total if total < 65536 and bits != 32 else 0, 0xF8,
                         0 if bits == 32 else spf, 63, 255, start, 0 if total < 65536 and bits != 32 else total)
        if bits == 32:
            struct.pack_into("<IHHIHH", b, 36, spf, 0, 0, 2, 1, 6)
            b[64], b[66], b[71:90] = 0x80, 0x29, b"NO NAME    FAT32   "
            self.fat[2] = 0x0FFFFFFF
        else:
            b[36], b[38], b[43:62] = 0x80, 0x29, b"NO NAME    " + (b"FAT12   " if bits == 12 else b"FAT16   ")
        b[510:512] = b"\x55\xAA"
        self.disk[start] = bytes(b)
        if start:
            m = bytearray(SEC)
            struct.pack_into("<B3sB3sII", m, 446, 0, b"\xFE\xFF\xFF", {12: 1, 16: 6, 32: 0x0C}[bits], b"\xFE\xFF\xFF", start, total)
            m[510:512] = b"\x55\xAA"
            self.disk[0] = bytes(m)
        self.rootdir = self.folder(None)

    def alloc(self, n, step=1):
        c = [self.free + i * step for i in range(n)]
        self.free += n * step
        assert not n or c[-1] < self.clusters + 2, "volume full"
        for a, b in zip(c, c[1:] + [0x0FFFFFFF]):
            self.fat[a] = b
        return c

    def sector(self, cluster):
        return self.data + (cluster - 2) * self.spc

    def store(self, chain, data):
        size = self.spc * SEC
        for i, c in enumerate(chain):
            part = data[i * size:(i + 1) * size]
            for k in range(0, len(part), SEC):
                self.disk[self.sector(c) + k // SEC] = part[k:k + SEC].ljust(SEC, b"\0")

    def folder(self, parent, name=None, attr=0x10):
        d = dict(entries=[], used=set(), parent=parent, name=name, attr=attr, cluster=0)
        if parent is not None:
            parent["entries"].append(d)
        return d

    def file(self, folder, name, data, attr=0x20, scatter=1):
        """scatter > 1 leaves gaps between the clusters, so that every cluster is a fragment of its own"""
        c = self.alloc((len(data) + self.spc * SEC - 1) // (self.spc * SEC), scatter)
        self.store(c, data)
        folder["entries"].append(dict(name=name, attr=attr, cluster=c[0] if c else 0, size=len(data)))
        return c

    def _entries(self, d):
        out = b""
        cl = d["cluster"]
        if d["parent"] is not None:
            for n, c in ((b".          ", cl), (b"..         ", d["parent"]["cluster"])):
                out += n + bytes([0x10]) + bytes(8) + struct.pack("<HHHHI", c >> 16, 0, 0, c & 0xFFFF, 0)
        for e in d["entries"]:
            sfn, long = short_name(e["name"], d["used"])
            if long:
                u = e["name"].encode("utf-16-le")
                n = len(u) // 2
                if n % 13:
                    u += b"\0\0" + b"\xFF\xFF" * (12 - n % 13)
                sum_ = 0
                for x in sfn:
                    sum_ = ((sum_ & 1) << 7 | sum_ >> 1) + x & 0xFF
                k = len(u) // 26
                for i in range(k, 0, -1):
                    p = u[(i - 1) * 26:i * 26]
                    out += bytes([i | (0x40 if i == k else 0)]) + p[:10] + bytes([0x0F, 0, sum_]) + p[10:22] + b"\0\0" + p[22:]
            out += sfn + bytes([e["attr"]]) + bytes(8) + struct.pack("<HHHHI", e["cluster"] >> 16, 0, 0, e["cluster"] & 0xFFFF, e.get("size", 0))
        return out

    def finish(self):
        """writes folders and both FATs; returns the card contents as {sector: bytes}"""
        todo, order = [self.rootdir], []
        while todo:
            d = todo.pop()
            order.append(d)
            size = len(self._entries(dict(d, used=set()))) or 1
            if d["parent"] is None and self.bits != 32:
                d["chain"] = None
            else:
                n = (size + self.spc * SEC - 1) // (self.spc * SEC)
                if d["parent"] is None:                      # root of a FAT32 volume starts at cluster 2
                    d["chain"] = [2] + self.alloc(n - 1)
                    for a, b in zip(d["chain"], d["chain"][1:] + [0x0FFFFFFF]):
                        self.fat[a] = b
                else:
                    d["chain"] = self.alloc(n)
                    d["cluster"] = d["chain"][0]
            todo += [e for e in d["entries"] if "entries" in e]
        for d in order:
            raw = self._entries(d)
            if d["chain"] is None:
                for i in range(0, len(raw), SEC):
                    self.disk[self.root + i // SEC] = raw[i:i + SEC].ljust(SEC, b"\0")
            else:
                self.store(d["chain"], raw.ljust(len(d["chain"]) * self.spc * SEC, b"\0"))
        fat = {}
        for c, v in self.fat.items():
            if self.bits == 12:
                o = c * 3 // 2
                v = (v & 0xFFF) << (4 if c & 1 else 0)
                for k in (0, 1):
                    s = fat.setdefault((o + k) // SEC, bytearray(SEC))
                    s[(o + k) % SEC] |= v >> 8 * k & 0xFF
            else:
                w = self.bits // 8
                s = fat.setdefault(c * w // SEC, bytearray(SEC))
                s[c * w % SEC:c * w % SEC + w] = (v & (1 << self.bits) - 1).to_bytes(w, "little")
        for i, s in fat.items():
            for k in (0, 1):
                self.disk[self.fat0 + k * self.spf + i] = bytes(s)
        return self.disk


def rotate(data, total=0, bits=16, skip=()):
    for i, x in enumerate(data):
        if i not in skip:
            total = ((total & 1) << bits - 1 | total >> 1) + x & (1 << bits) - 1
    return total


class ExVolume:
    """exFAT, used like Volume. Files and folders in one piece are marked as such and have no entries in the FAT, as Windows writes them; with chained=True they do"""

    bits = "exFAT"

    def __init__(self, total, spc, start=32768, card_sectors=None, first_cluster=None, chained=False):
        self.total, self.spc, self.start, self.chained = total, spc, start, chained
        self.sectors = card_sectors or start + total
        self.disk = {}
        self.clusters = total // spc
        self.spf = ((self.clusters + 2) * 4 + SEC - 1) // SEC
        self.fat0 = start + 128
        self.data = start + (128 + self.spf + spc - 1) // spc * spc
        self.clusters = (start + total - self.data) // spc
        self.fat, self.used = {0: 0xFFFFFFF8, 1: 0xFFFFFFFF}, set()
        self.free = 2
        self.bitmap = self.alloc(((self.clusters + 7) // 8 + spc * SEC - 1) // (spc * SEC))
        self.upcase = self.alloc(1)
        self.root = None
        self.table = b"".join(struct.pack("<H", ord(chr(i).upper()) if len(chr(i).upper()) == 1 and ord(chr(i).upper()) < 128 else i) for i in range(128)) + struct.pack("<HH", 0xFFFF, 0xFF80)
        self.first = first_cluster
        self.rootdir = dict(entries=[], parent=None, name=None, attr=0x10)

    def alloc(self, n, step=1):
        c = [self.free + i * step for i in range(n)]
        self.free += n * step
        assert not n or c[-1] < self.clusters + 2, "volume full"
        self.used.update(c)
        return c

    def link(self, chain):
        for a, b in zip(chain, chain[1:] + [0xFFFFFFFF]):
            self.fat[a] = b

    sector, store = Volume.sector, Volume.store

    def place(self, n, step=1):
        """clusters for a file or folder, and whether they are marked as one piece"""
        if self.first and self.free < self.first:
            self.free = self.first
        c = self.alloc(n, step)
        whole = not self.chained and all(b == a + 1 for a, b in zip(c, c[1:]))
        if not whole:
            self.link(c)
        return c, whole

    def folder(self, parent, name, attr=0x10, scatter=1):
        d = dict(entries=[], parent=parent, name=name, attr=attr, scatter=scatter)
        parent["entries"].append(d)
        return d

    def file(self, folder, name, data, attr=0x20, scatter=1, size=None):
        c, whole = self.place((len(data) + self.spc * SEC - 1) // (self.spc * SEC), scatter)
        self.store(c, data)
        folder["entries"].append(dict(name=name, attr=attr, cluster=c[0] if c else 0, size=len(data) if size is None else size, whole=whole))
        return c

    @staticmethod
    def entry(e):
        name = e["name"].encode("utf-16-le")
        n = len(name) // 2
        parts = [name[i:i + 30].ljust(30, b"\0") for i in range(0, len(name), 30)]
        up = "".join(x.upper() if len(x.upper()) == 1 else x for x in e["name"]).encode("utf-16-le")
        s = bytearray(struct.pack("<BBHHH", 0x85, 1 + len(parts), 0, e["attr"], 0) + bytes(24))
        s += struct.pack("<BBBBHHQII", 0xC0, 1 | (2 if e["whole"] and e["cluster"] else 0), 0, n, rotate(up), 0, e["size"], 0, e["cluster"]) + struct.pack("<Q", e["size"])
        for p in parts:
            s += b"\xC1\0" + p
        struct.pack_into("<H", s, 2, rotate(s, skip=(2, 3)))
        return bytes(s)

    def _size(self, d):
        return sum(32 * (2 + (len(e["name"].encode("utf-16-le")) + 29) // 30) for e in d["entries"])

    def finish(self):
        todo, order = [self.rootdir], []
        while todo:
            d = todo.pop()
            order.append(d)
            size = self._size(d) + (96 if d is self.rootdir else 0) + 64 + len(d["entries"]) * 32 * d.get("deleted", 0)
            n = (size + self.spc * SEC - 1) // (self.spc * SEC)
            if d is self.rootdir:
                d["chain"] = self.alloc(n)                      # the root folder always has a chain in the FAT
                self.link(d["chain"])
                self.root = self.sector(d["chain"][0])
            else:
                d["chain"], d["whole"] = self.place(n, d["scatter"])
            d["cluster"], d["size"] = d["chain"][0], n * self.spc * SEC
            todo += [e for e in d["entries"] if "entries" in e]
        self.folders = [self.sector(c) + i for d in order for c in d["chain"] for i in range(self.spc)]
        for d in order:
            raw = b""
            if d is self.rootdir:
                raw = struct.pack("<BB22s", 0x83, 5, "MUSIC".encode("utf-16-le")).ljust(32, b"\0")
                raw += struct.pack("<BB18sIQ", 0x81, 0, b"", self.bitmap[0], (self.clusters + 7) // 8)
                raw += struct.pack("<BBHI12sIQ", 0x82, 0, 0, rotate(self.table, bits=32), b"", self.upcase[0], len(self.table))
            for e in d["entries"]:
                raw += (b"\x05" + bytes(31)) * d.get("deleted", 0) + self.entry(e)      # deleted entries in between
            self.store(d["chain"], raw.ljust(len(d["chain"]) * self.spc * SEC, b"\0"))
        bits = bytearray(max(self.used) // 8 + 1)
        for c in self.used:
            bits[(c - 2) >> 3] |= 1 << (c - 2 & 7)
        self.store(self.bitmap, bytes(bits))
        self.link(self.bitmap)
        self.link(self.upcase)
        self.store(self.upcase, self.table)
        fat = {}
        for c, v in self.fat.items():
            struct.pack_into("<I", fat.setdefault(c // 128, bytearray(SEC)), c % 128 * 4, v)
        for i, s in fat.items():
            self.disk[self.fat0 + i] = bytes(s)
        b = bytearray(SEC)
        b[0:11] = b"\xEB\x76\x90EXFAT   "
        struct.pack_into("<QQIIIIIIHHBBBBB", b, 64, self.start, self.total, self.fat0 - self.start, self.spf, self.data - self.start, self.clusters, self.rootdir["cluster"], 0x12345678,
                         0x100, 0, 9, self.spc.bit_length() - 1, 1, 0x80, 0xFF)
        b[510:512] = b"\x55\xAA"
        area = [bytes(b)] + [bytes(510) + b"\x55\xAA"] * 8 + [bytes(SEC)] * 2
        area.append(struct.pack("<I", rotate(b"".join(area), bits=32, skip=(106, 107, 112))) * 128)
        for i, s in enumerate(area * 2):
            self.disk[self.start + i] = s
        if self.start:
            m = bytearray(SEC)
            struct.pack_into("<B3sB3sII", m, 446, 0, b"\xFE\xFF\xFF", 7, b"\xFE\xFF\xFF", self.start, self.total)
            m[510:512] = b"\x55\xAA"
            self.disk[0] = bytes(m)
        return self.disk
