"""An MP3 disc must behave as before: plays the same modelled disc with the original and with the modified file and compares every audio block.
Discs above 192 kbps are refused by the original and play with the modification.

    python test_disc.py
"""
import os
import struct
import sys
import zlib

from mdsim import Unit
from test_card import IMAGE, expect, id3, mp3

STOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware", "DZ12MD.DAT")


class HashDecoder:
    """The "audio" depends on every byte the player has fed so far, so that equal blocks mean equal decoder input."""

    def __init__(self):
        self.state = 0

    def restart(self):
        self.state = 0

    def decode(self, data, size, flag):
        self.state = zlib.crc32(data, self.state if data else 0)
        return struct.pack("<I", self.state) * (size // 4), 9000


def disc(u, files):
    """what the disc scan leaves in memory (md_cd.md, section 7), and a drive that delivers sectors"""
    sectors, at = [], 100
    entries = [(b"ROOT", 0, 0, 2, len(files))]
    for name, data in files:
        n = (len(data) + 2047) // 2048
        sectors.append((at, n, data))
        entries.append((name, at, len(data), 1, 0))
        at += n + 3
    for i, (name, first, size, kind, count) in enumerate(entries):
        u.uc.mem_write(0xCD122C + 0x50 * i, name.ljust(32, b"\0") + b"\xFF" * 32 + struct.pack("<IIHB", first, size, count, kind) + bytes(5))
    for a, v in ((0xCD1184, len(entries)), (0xCD1186, 1), (0xCD1188, len(files)), (0xCD118A, 0), (0xC57D64, 2048), (0xCF8A90, 0)):
        u.w16(a, v)

    def read(u, first, count, buf, _):
        out = b""
        for s in range(first, first + count):
            out += next((d[(s - a) * 2048:(s - a + 1) * 2048] for a, n, d in sectors if a <= s < a + n), b"").ljust(2048, b"\0")
        u.uc.mem_write(buf, out)
        u.t += 20000
        return 0
    u.replace(0x925F70, read)                                            # cdf_read_sectors
    u.w8(0xCFA815, 1)                                                    # no polling of the drive
    for a in (0xCFA819, 0xCFA81A, 0xCFA81D):
        u.w8(a, 0)
    u.w8(0xCFA81B, 3)
    u.w8(0xCFA81C, 3)
    u.call(0x926A50)                                                     # cdf_start_readahead: task 3


def play(path, files, requests):
    u = Unit(path, decoder=HashDecoder())
    u.boot(None)
    disc(u, files)
    log = [("type", u.command(3)), ("albums", u.command(7)), ("tracks", u.command(9)), ("length", u.command(0x0B, 0))]
    for track, first, count in requests:
        u.sectors.clear()
        u.command(0x0D, track)
        u.run(lambda: u.command(0) != 3, 3000)
        u.command(5, track, first, count)
        u.run(lambda: not (u.r8(0xCFA820) or u.r8(0xCFA821)), 8000)
        u.run(ms=250)
        log.append(((track, first, count), [(s[1], s[2], zlib.crc32(s[3] or b"")) for s in u.sectors]))
        log.append(("title", u.command(0x0A, track)))
    return log


def main():
    title = b"TIT2" + struct.pack(">IH", 13, 0) + b"\0A disc title"
    tagged = b"ID3\3\0\0" + bytes([0, 0, 0, len(title) + 40]) + title + bytes(40)
    low = [(b"ONE.MP3", mp3(900, 128, tag=tagged)), (b"TWO.MP3", mp3(700, 192, seed=5)), (b"VBR.MP3", mp3(800, vbr=lambda i: (128, 160, 192)[i % 3], seed=6))]
    requests = [(0, 0, 60), (0, 60, 60), (0, 1000, 60), (0, 200, 40), (1, 0, 50), (1, 1300, 60), (2, 500, 60), (2, 0, 20)]
    a, b = play(STOCK, low, requests), play(IMAGE, low, requests)
    ok = expect("number of answers and requests compared", len(b), len(a))
    ok &= expect("audio blocks delivered by the original", sum(len(x[1]) for x in a if isinstance(x[1], list)) > 400, True)
    ok &= expect("everything identical up to 192 kbps", a == b, True)
    high = [(b"HIGH.MP3", mp3(900, 320))]
    good = lambda log: sum(1 for x in log if isinstance(x[1], list) for s in x[1] if s[0] >> 30 == 0)
    a, b = play(STOCK, high, [(0, 0, 60)]), play(IMAGE, high, [(0, 0, 60)])
    ok &= expect("blocks with sound from a 320 kbps disc, original", good(a) < 60, True)
    ok &= expect("blocks with sound from a 320 kbps disc, modified", good(b), 60)
    print(f"         (original: {good(a)} of 60)")
    return ok


if __name__ == "__main__":
    good = main()
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
