"""How does the MD firmware limit the MP3 bit rate?  Run its own code and see.

* 0092f75c works out the length of a frame from its header and flags rates above
  a limit;
* 0092dc2c counts flagged frames among the first 16 of a track (MP3 disc);
* 0092b7ec does the same for SD-Audio MP3 tracks.
"""
from __future__ import annotations

import rtsid

RATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
SFREQ = [44100, 48000, 32000]
FRAME_INFO, SCRATCH = 0x0092F75C, 0x01080000
CHECKS = {"MP3 disc": (0x0092DC2C, 0x00C55F96, 0x00C55F98, 0x00C55F9C),
          "SD-Audio": (0x0092B7EC, 0x00D82320, 0x00D82322, 0x00D81918)}


def header(kbps, sf=0, pad=0, mode=1):
    """MPEG-1 layer III header without CRC."""
    return bytes((0xFF, 0xFB, RATES.index(kbps) << 4 | sf << 2 | pad << 1, mode << 6))


def frame_info(e, h):
    e.uc.mem_write(SCRATCH, h + b"\0" * 4)
    n = e.call(FRAME_INFO, SCRATCH, SCRATCH + 8)[0]
    return rtsid.s32(n), e.uc.mem_read(SCRATCH + 8, 1)[0]


def track_accepted(e, which, high):
    """Feed the first frames of a track; high[i] says whether frame i is over the limit."""
    fn, bits, count, size = CHECKS[which]
    e.uc.mem_write(bits, b"\0\0")
    e.uc.mem_write(count, b"\0\0")
    e.uc.mem_write(size, (5_000_000).to_bytes(4, "little"))
    for i, h in enumerate(high):
        if h and rtsid.s32(e.call(fn, i)[0]) < 0:
            return i
    return None


if __name__ == "__main__":
    e = rtsid.Emu("md_app")
    print("frame length and over-limit flag as computed by the firmware (44.1 kHz)")
    for k in RATES[1:15]:
        n, flag = frame_info(e, header(k))
        assert n == 144 * k * 1000 // 44100, (k, n)
        print(f"  {k:3d} kbps: {n:4d} bytes{'   OVER THE LIMIT' if flag else ''}")
    big = max(frame_info(e, header(320, s, 1))[0] for s in range(3))
    print(f"  longest frame at 320 kbps: {big} bytes (32 kHz, padded); the frame buffer holds 2044")
    print("when is a track rejected?")
    for which in CHECKS:
        for name, high in (("all frames over the limit", [1] * 400), ("8 of the first 16", [1] * 8 + [0] * 8 + [1] * 384),
                           ("9 of the first 16", [1] * 9 + [0] * 391), ("low start, everything after frame 16 over", [0] * 16 + [1] * 384)):
            at = track_accepted(e, which, high)
            print(f"  {which:9s} {name:42s} {'plays' if at is None else f'rejected at frame {at}'}")
