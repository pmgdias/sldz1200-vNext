"""WAV files: which ones are accepted, whether every sample arrives at SC unchanged, and changes between WAV and MP3.

    python test_wav.py [part ...]
"""
import os
import struct
import sys

import numpy as np

from fatimage import Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect, mp3, titles
from test_events import FastDecoder, busy
from test_names import answer, frame, tag


def noise(pairs, channels=2, seed=1):
    return np.random.default_rng(seed).integers(-32768, 32767, (pairs, channels), dtype="<i2", endpoint=True)


def chunk(name, data, size=None):
    return name + struct.pack("<I", len(data) if size is None else size) + data + bytes(len(data) & 1)


def wav(pcm, hz=44100, bits=16, kind=1, before=b"", behind=b"", size=None, extensible=False):
    channels = pcm.shape[1]
    f = struct.pack("<HHIIHH", 0xFFFE if extensible else kind, channels, hz, hz * channels * bits // 8, channels * bits // 8, bits)
    if extensible:
        f += struct.pack("<HHI", 22, bits, 3) + struct.pack("<H", kind) + bytes.fromhex("000000001000800000aa00389b71")
    body = b"WAVE" + chunk(b"fmt ", f) + before + chunk(b"data", pcm.tobytes(), size) + behind
    return b"RIFF" + struct.pack("<I", len(body)) + body


def unit(files, decoder=FastDecoder, scatter=1, spc=64, **card):
    """files = [(name, contents)]"""
    v = Volume(32, 60000000, spc, card_sectors=60010000, first_cluster=700000)
    for name, data in files:
        v.file(v.rootdir, name, data, scatter=scatter)
    u = Unit(IMAGE, decoder=decoder())
    u.boot(Card("sdhc", 60010000, v.finish(), **card))
    return u, u.select_card()


def get(u, track, first, count, ms=8000):
    """asks for audio like SC, and accepts blocks like SC does: only the next one that is missing. Returns (blocks, header bits other than track)"""
    del u.sectors[:]
    u.command(0x0D, SD | track)
    u.command(5, SD | track, first, count)
    u.run(lambda: len(u.sectors) >= count and not busy(u), ms)
    u.run(ms=250)
    got, bits = [], set()
    for s in u.sectors:
        if s[1] & 0x1FFFFFF == SD | track and s[2] == first + len(got) and len(got) < count:
            got.append(s[3])
            bits.add(s[1] >> 25)
    return got, bits


def blocks(pcm, first, count):
    """the same from the file: stereo, the last block filled up with silence"""
    if pcm.shape[1] == 1:
        pcm = np.repeat(pcm, 2, axis=1)
    raw = pcm.tobytes()
    raw += bytes(-len(raw) % 2352)
    return [raw[2352 * i:2352 * (i + 1)] for i in range(first, first + count)]


def audio():
    """every sample, from different places, for different kinds of files"""
    ok = True
    big = 588 * 900 + 77
    junk = chunk(b"LIST", b"INFOISFT\5\0\0\0Lavf\0") + chunk(b"JUNK", bytes(4001)) + chunk(b"bext", bytes(602))
    kinds = {
        "stereo": (noise(big), {}),
        "mono": (noise(big, 1), {}),
        "other parts in front, one of odd length": (noise(big), dict(before=junk)),
        "extensible": (noise(big), dict(extensible=True)),
        "tag behind": (noise(big), dict(behind=chunk(b"LIST", bytes(30000)))),
        "length 0, recording broken off": (noise(big), dict(size=0)),
        "length FFFFFFFF, written to a pipe": (noise(big), dict(size=0xFFFFFFFF)),
    }
    u, status = unit([(f"{i} {k}.{'WAV' if i & 1 else 'wav'}", wav(pcm, **opt)) for i, (k, (pcm, opt)) in enumerate(kinds.items())])
    ok &= expect("status, tracks", (status, u.command(9, SD)), (0, len(kinds)))
    for i, (k, (pcm, opt)) in enumerate(kinds.items()):
        ok &= expect(f"{k}: length", u.command(0x0B, SD | i), 901)
        for first, count in ((0, 150), (150, 75), (800, 101), (3, 2)):
            got, bits = get(u, i, first, count)
            ok &= expect(f"  {first}+{count}: all blocks, samples unchanged", (len(got), bits, got == blocks(pcm, first, count)), (count, {0}, True))
    pcm = noise(588 * 900 + 77)
    u, _ = unit([("f.wav", wav(pcm))], scatter=3, spc=8)
    got, _ = get(u, 0, 0, 150)
    ok &= expect("in pieces all over the card", got == blocks(pcm, 0, 150), True)
    u.watch_memory((0xE00000, 0xF80000), [(0xE00000, 0x1000000), (0xCFA890, 0xCFA890 + 75 * 2352), (0xD80000, 0xD90000), (0x40000, 0x60000), (0x5100000, 0x5101000),
                                          (0xC53000, 0xC58000), (0xD8D000, 0xD90000), (0xCFA000, 0xCFB000)])
    get(u, 0, 400, 100)
    new = {(hex(pc), n) for pc, n in u.misaligned if pc >= 0xE00000}
    return ok & expect("no access the ARM processor cannot do", (new, {hex(a) for a in u.foreign}), (set(), set()))


def refused():
    """files that the player cannot use stay in the list like MPEG-2 files; SC skips them because they have a length of 1"""
    pcm = noise(588 * 100)
    good = wav(pcm)
    files = {
        "48 kHz": wav(pcm, hz=48000), "24 bits": wav(pcm, bits=24), "floating point": wav(pcm, kind=3), "float, extensible": wav(pcm, kind=3, extensible=True),
        "four channels": wav(noise(588 * 50, 4)), "ADPCM": wav(pcm, kind=2), "no data": good[:36] + bytes(3000), "only the name": bytes(5000), "RF64": b"RF64" + good[4:],
        "cut off in the header": (good[:20] + b"\xFF" * 2000), "size of a part too large": good[:12] + b"JUNK\xF0\xFF\xFF\xFF" + good[12:], "one block": wav(noise(588), behind=bytes(2000)),
        "nothing but parts": b"RIFF\0\0\0\0WAVE" + b"abcd\0\0\0\0" * 1000,
    }
    u, _ = unit([(f"{i:02d}.wav", d) for i, d in enumerate(files.values())] + [("99.wav", good)])
    ok = expect("all in the list", u.command(9, SD), len(files) + 1)
    for i, k in enumerate(files):
        ok &= expect(k, u.command(0x0B, SD | i), 1)
    got, bits = get(u, 0, 0, 2, 1500)
    ok &= expect("SC is told that it cannot be played", {b >> 6 for b in bits}, {1})
    got, bits = get(u, len(files), 0, 99)
    return ok & expect("the good one behind them plays", got == blocks(pcm, 0, 99), True)


def mixed():
    """changes between WAV and MP3, as at the cue pads, also in the middle of a request"""
    a, b = noise(588 * 900, seed=1), noise(588 * 700, seed=2)
    u, _ = unit([("1.wav", wav(a)), ("2.mp3", mp3(1500, 320)), ("3.wav", wav(b)), ("4.mp3", mp3(1500, vbr=lambda i: (128, 320, 192, 224)[i % 4]))])
    ok = expect("order", titles(u, 4), ["1", "2", "3", "4"])
    while not u.command(0x0B, SD | 3):                         # its frames have to be counted; SC asks again, too
        pass
    ok &= expect("lengths", [u.command(0x0B, SD | i) for i in range(4)], [900, 1500 * 1152 // 588, 700, 1500 * 1152 // 588])
    songs = {0: a, 2: b}
    for track, first, count in ((0, 0, 150), (1, 0, 75), (2, 100, 75), (3, 500, 75), (1, 75, 75), (0, 150, 75), (0, 225, 75), (2, 0, 2), (3, 0, 75)):
        got, bits = get(u, track, first, count)
        want = blocks(songs[track], first, count) if track in songs else None
        ok &= expect(f"track {track + 1}, {first}+{count}", (len(got), bits, want is None or got == want), (count, {0}, True))
    for k in range(8):                                         # quick cueing
        u.command(5, SD | k % 4, 60 * k, 150)
        u.run(ms=40 + 30 * k)
    for track in (2, 1):
        got, bits = get(u, track, 300, 100)
        ok &= expect(f"after quick changes, track {track + 1}", (len(got), bits, track == 1 or got == blocks(b, 300, 100)), (100, {0}, True))
    ok &= expect("decoder never restarted after a time-out", [w for t, w in u.dsp_loads if w == "reload"], [])
    u.command(5, SD, 0, 150)
    u.run(ms=60)
    u.host.card = None
    u.run(lambda: not busy(u), 5000)
    ok &= expect("card pulled out while a WAV file plays: the request ends", busy(u), 0)
    u.run(ms=1500)
    return ok & expect("  and the card is gone", u.command(0, SD), 2)


def damage():
    """a sector that cannot be read"""
    pcm = noise(588 * 900)
    v = Volume(32, 60000000, 64, card_sectors=60010000, first_cluster=700000)
    v.file(v.rootdir, "a.wav", wav(pcm))
    disk = v.finish()
    want = wav(pcm)[2352 * 300 // 512 * 512:][:512]
    bad = next(s for s, d in disk.items() if d == want)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 60010000, disk, bad={bad}))
    u.select_card()
    got, bits = get(u, 0, 0, 150)
    ok = expect("in front of it", got == blocks(pcm, 0, 150), True)
    got, bits = get(u, 0, 250, 100)
    return ok & expect("there: the request ends with TRACK ERROR, as with an MP3 file", (len(got), 1 in {b >> 6 for b in bits}), (100, True))


def tags():
    pcm = noise(588 * 100)
    id3 = tag(frame(b"TIT2", b"\0Second Floor"), frame(b"TPE1", b"\0Harbour Lights"), frame(b"TBPM", b"\000126"))
    u, _ = unit([("1.wav", wav(pcm, behind=chunk(b"id3 ", id3))), ("2.wav", wav(pcm, before=chunk(b"ID3 ", id3))), ("Somebody - Something.wav", wav(pcm)),
                 ("x - y.wav", wav(pcm, size=0, behind=chunk(b"id3 ", id3)))])
    ok = True
    for i, want in enumerate([("Harbour Lights", "Second Floor", b"BPM:126")] * 2 + [("Somebody", "Something", b""), ("x", "y", b"")]):
        ok &= expect(f"file {i + 1}", (answer(u, i, 1), answer(u, i, 0), u.command(0x0A, SD | i, 0, 5).rstrip(b"\0")), want)
    return ok


def identity():
    """what SC takes as the number of the card must not change for cards without WAV files, or the stored cue points are lost"""
    songs = [(f"{i:02d}.mp3", mp3(60 + i, (128, 192, 320)[i % 3], seed=i)) for i in range(45)]
    numbers = []
    for image in (IMAGE, os.path.join(os.path.dirname(IMAGE), "..", "out-1.1.002", "DZ12MD.DAT")):
        if not os.path.exists(image):
            print("         version 1.1.002 is not there: not compared")
            return True
        v = Volume(32, 60000000, 64, card_sectors=60010000, first_cluster=700000)
        for name, data in songs:
            v.file(v.rootdir, name, data)
        u = Unit(image, decoder=FastDecoder())
        u.boot(Card("sdhc", 60010000, v.finish()))
        u.select_card()
        numbers.append(u.command(0x0C, SD))
    ok = expect("card with MP3 files only: number as in version 1.1.002", numbers[0], numbers[1])
    u, _ = unit([(f"{i:02d}.wav", wav(noise(588 * 750, seed=i))) for i in range(45)])
    n = u.command(0x0C, SD)
    ok &= expect("45 WAV files of 10 s: tracks and seconds", (n >> 22, n & 0x3FFFFF), (45, 450))
    return ok


def both():
    """SC's original player with the modified MD program: a whole card with WAV and MP3 files, one of them not playable"""
    from sc_sim import Sim
    from test_both import RealMD
    a, b = noise(588 * 400, seed=3), noise(588 * 300 + 100, 1, seed=4)
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    for name, data in (("1.wav", wav(a)), ("2.mp3", mp3(150, 320)), ("3.wav", wav(a, hz=48000)), ("4.wav", wav(b))):
        v.file(v.rootdir, name, data)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    md = RealMD(u)
    s = Sim(md, card_selected=1)
    s.boot()
    ok = expect("SC reports ready to play", s.run(8000, lambda s: s.prop.get(0x400D) == 1), True)
    s.press_play()
    s.run(24000, lambda s: getattr(s, "ended", None))
    ok &= expect("every song from the first to the last block", [(at[1], a, b) for _, at, a, b, good in s.played() if b > a and good], [(0, 0, 399), (1, 0, 150 * 1152 // 588 - 1), (3, 0, 300)])
    ok &= expect("times SC ran out of audio", getattr(s, "hold", 0), 0)
    print(f"         slowest answer to a command: {md.slowest:.0f} ms (limit 500)")
    return ok & (md.slowest < 400)


PARTS = dict(audio=audio, refused=refused, mixed=mixed, damage=damage, tags=tags, identity=identity, both=both)

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
