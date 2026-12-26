"""Plays MP3 files from a modelled card through the modified MD program and the real decoder program, and compares the audio with ffmpeg.

    python test_play.py [part ...]        needs ffmpeg

Each part makes a file with ffmpeg, asks for pieces of it like SC does (from the start, continuing, jumping forward and back) and checks for every piece:
all blocks arrive in order with the right headers, the sound matches ffmpeg's, and the time offset is the same everywhere, that is, jumps are exact.
"""
import os
import subprocess
import sys
import tempfile

import numpy as np

from fatimage import Volume
from mdsim import Unit
from sdmodel import Card

SD = 0x01000000
IMAGE = os.environ.get("VN_IMAGE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "out", "DZ12MD.DAT"))          # file to test; vnext.map must lie beside it
# name: sampling rate, seconds, encoder options, tags, sectors per cluster, gaps between clusters, pieces (first, count)
PARTS = {
    "cbr128": (44100, 40, "-b:a 128k -write_xing 0", 0, 64, 1, [(0, 30), (30, 30), (2500, 30)]),
    "cbr192": (44100, 40, "-b:a 192k", 0, 64, 1, [(0, 30), (30, 30), (2500, 30)]),
    "cbr320": (44100, 40, "-b:a 320k -write_xing 0", 0, 64, 1, [(0, 30), (30, 30), (2500, 30)]),
    "cbr320b": (44100, 40, "-b:a 320k", 1, 64, 1, [(1200, 30), (1230, 25), (600, 30)]),
    "cbr320_48": (48000, 40, "-b:a 320k", 0, 64, 1, [(0, 30), (30, 25), (2000, 30)]),
    "cbr192_48": (48000, 40, "-b:a 192k", 0, 64, 1, [(0, 30), (30, 25), (2000, 30)]),
    "cbr256_32": (32000, 40, "-b:a 256k", 0, 64, 1, [(0, 30), (30, 25), (2000, 30)]),
    "cbr192_32": (32000, 40, "-b:a 192k", 0, 64, 1, [(0, 30), (30, 25), (2000, 30)]),
    "vbr": (44100, 40, "-q:a 0", 1, 64, 1, [(0, 30), (2500, 30), (900, 30)]),
    "vbr_plain": (44100, 40, "-q:a 2 -write_xing 0", 0, 64, 1, [(2700, 30), (2730, 25), (100, 30)]),
    "fragmented": (44100, 40, "-b:a 256k", 0, 8, 3, [(0, 30), (1800, 30), (1830, 25)]),
    "mono": (44100, 40, "-ac 1 -b:a 96k", 0, 64, 1, [(0, 30), (1800, 30)]),
}


# music that starts after digital silence, or is interrupted by it: silent frames with a lot of filler must not confuse the decoder. The condition says when it is silent
SILENT = {
    "silent_320": (44100, 6, "-b:a 320k", 1, 64, 1, [(0, 60), (60, 60)], "lt(t,0.2)"),
    "silent_320b": (44100, 6, "-b:a 320k", 0, 64, 1, [(0, 60), (60, 60)], "lt(t,0.226)"),        # one frame later: the decoder skipped every second one
    "silent_gaps": (44100, 6, "-b:a 320k", 0, 64, 1, [(0, 60), (60, 60), (150, 60)], "gt(mod(t,0.4),0.25)"),
    "silent_256": (44100, 6, "-b:a 256k", 0, 64, 1, [(0, 60), (60, 60)], "lt(t,0.226)"),
    "silent_mono": (44100, 6, "-ac 1 -b:a 320k", 0, 64, 1, [(0, 60), (60, 60)], "lt(t,0.226)"),
    "silent_32": (32000, 6, "-b:a 256k", 0, 64, 1, [(0, 60), (60, 60)], "lt(t,0.25)"),
    "silent_48": (48000, 6, "-b:a 320k", 0, 64, 1, [(0, 60), (60, 60)], "lt(t,0.2)"),
    "silent_nores": (44100, 6, "-b:a 128k -reservoir 0", 0, 64, 1, [(0, 60), (60, 60), (150, 60)], "gt(mod(t,0.9),0.45)"),      # an encoder that does not use the bit reservoir
    "silent_128": (44100, 6, "-b:a 128k", 0, 64, 1, [(0, 60), (60, 60), (150, 60)], "gt(mod(t,0.9),0.45)"),
    "silent_64": (44100, 6, "-ac 1 -b:a 64k -reservoir 0", 0, 64, 1, [(0, 60), (60, 60)], "gt(mod(t,0.9),0.45)"),
    "silent_192": (44100, 6, "-b:a 192k -reservoir 0", 0, 64, 1, [(0, 60), (60, 60), (150, 60)], "gt(mod(t,0.9),0.45)"),
}
PARTS.update({name: p[:7] for name, p in SILENT.items()})


def ffmpeg(*a):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *a], check=True, capture_output=True).stdout


def make(part, folder):
    rate, secs, opt, tag, *_ = PARTS[part]
    f = os.path.join(folder, part + ".mp3")
    # noise: no two places are alike, so that a wrong position cannot match
    ffmpeg("-f", "lavfi", "-i", f"anoisesrc=r={rate}:a=0.6:d={secs}:c=brown:s=11", "-f", "lavfi", "-i", f"anoisesrc=r={rate}:a=0.5:d={secs}:c=brown:s=12",
           "-filter_complex", "[0][1]join=inputs=2:channel_layout=stereo" + (f",volume=0:enable='{SILENT[part][7]}'" if part in SILENT else ""), "-id3v2_version", "3" if tag else "0",
           "-metadata", "title=" + "x" * 3000, "-c:a", "libmp3lame", *opt.split(), f)
    data = open(f, "rb").read()
    pcm = np.frombuffer(ffmpeg("-flags2", "+skip_manual", "-i", f, "-ar", "44100", "-ac", "2", "-f", "s16le", "-"), dtype="<i2").reshape(-1, 2).astype(float)
    return data, pcm


def match(x, ref, expected):
    """(similarity, offset) of the best fit near the expected position"""
    best = (-1, 0)
    n = len(x)
    e = (x ** 2).sum()
    for lag in range(-3000, 3001):
        i = expected + lag
        if i < 0 or i + n > len(ref):
            continue
        r = ref[i:i + n]
        q = (x * r).sum() / np.sqrt(e * (r ** 2).sum() + 1e-9)
        if q > best[0]:
            best = (q, lag)
    return best


def run(part):
    from dspdecoder import Decoder
    rate, secs, opt, tag, spc, gaps, pieces = PARTS[part]
    with tempfile.TemporaryDirectory() as folder:
        data, ref = make(part, folder)
    v = Volume(32, 60000000, spc, card_sectors=60010000, first_cluster=700000)
    v.file(v.rootdir, "a first file.mp3", data[:30000])
    v.file(v.rootdir, "test.mp3", data, scatter=gaps)
    card = Card("sdhc", 60010000, v.finish())
    u = Unit(IMAGE, decoder=Decoder())
    u.boot(card)
    good = u.select_card() == 0 and u.command(9, SD) == 2
    length = asked = 0
    while not length and asked < 100:                      # 0 = not known yet; SC asks again, too
        length, asked = u.command(0x0B, SD | 1), asked + 1
    want = len(ref) / 588
    print(f"  {len(data):,} bytes; length {length} blocks, ffmpeg {want:.1f}, asked {asked}x")
    good &= abs(length - want) < 5
    offsets = []
    for first, count in pieces:
        del u.sectors[:], u.decoded[:]
        t = u.t
        u.command(0x0D, SD | 1)
        u.command(5, SD | 1, first, count)
        u.run(lambda: len(u.sectors) >= count and not u.r8(0xD82324), 8000)
        u.run(ms=20)
        got = []                                           # accept blocks as SC does (sc_app play_rx_frame): only the next one that is missing
        for s in u.sectors:
            if s[1] & 0x1FFFFFF == SD | 1 and s[2] == first + len(got) and len(got) < count:
                got.append(s)
        rate_bits = {44100: 0, 48000: 3, 32000: 2}[rate]
        order = len(got) == count and all(s[1] & 0xFFFFFFFF == SD | 1 | rate_bits << 26 for s in got)
        x = np.frombuffer(b"".join(s[3] for s in got if s[3]), dtype="<i2").reshape(-1, 2).astype(float)
        # the decoder is one frame behind, and it makes 1058 (1586) samples of a 48 (32) kHz frame instead of 1058.4 (1587.6)
        per_frame, exact = {44100: (1152, 1152), 48000: (1058, 1058.4), 32000: (1586, 1587.6)}[rate]
        skip = 3000 if first == 0 else 0
        middle = (first * 588 + skip + 4500) / per_frame
        if part in SILENT:                                 # every piece of the sound counts, not only its beginning
            pieces_ok = [match(x[i:i + 4000], ref, first * 588 + i) for i in range(skip, len(x) - 4000, 4000) if np.abs(ref[first * 588 + i:first * 588 + i + 3000]).mean() > 200]
            skip = next(i for i in range(skip, len(x) - 9000, 500) if np.abs(ref[first * 588 + i:first * 588 + i + 3000]).mean() > 200)
            middle = (first * 588 + skip + 4500) / per_frame
        q, lag = match(x[skip:skip + 9000], ref, first * 588 + skip)
        if part in SILENT:
            q = min([q] + [p[0] for p in pieces_ok])
        lag = lag + per_frame - round(middle * (exact - per_frame))
        busy = sum(d[2] for d in u.decoded)
        ok = order and q > {44100: 0.99, 48000: 0.97, 32000: 0.96}[rate] and u.r8(0xCFA827) == 0
        offsets.append(lag)
        wait = (got[0][0] - t) / 1000 if got else -1
        print(f"  {'ok  ' if ok else 'FAIL'} {first:5d}+{count}: {'all blocks in order' if order else 'BLOCKS MISSING OR WRONG HEADER ' + str([(hex(s[1]), s[2]) for s in u.sectors[:4]])}, match {q:.4f}, offset {lag}, "
              f"first block after {wait:.0f} ms, all after {(got[-1][0] - t) / 1000 if got else -1:.0f} ms, decoder {len(u.decoded)} frames {busy / max(1, len(u.decoded)) / 1000:.1f} ms each")
        good &= ok
    same = max(offsets) - min(offsets) <= (0 if rate == 44100 else 3)
    print(f"  {'ok  ' if same else 'FAIL'} same offset everywhere")
    print(f"       card: {len(card.reads)} read commands, {sum(n for _, n in card.reads) // 2} KB")
    return good and same


if __name__ == "__main__":
    todo = sys.argv[1:] or list(PARTS)
    if len(todo) == 1:
        print(todo[0], flush=True)
        good = run(todo[0])
        print("  passed" if good else "  FAILED")
        sys.exit(0 if good else 1)
    jobs = [subprocess.Popen([sys.executable, __file__, p], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for p in todo]
    bad = 0
    for j in jobs:
        print(j.communicate()[0], end="")
        bad += j.returncode != 0
    print(f"{len(jobs) - bad} of {len(jobs)} parts passed")
    sys.exit(bad != 0)
