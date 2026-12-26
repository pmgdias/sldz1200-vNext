"""WAV files: which ones are accepted, whether every sample arrives at SC unchanged, and changes between WAV and MP3.

    python test_wav.py [part ...]
"""
import os
import struct
import sys

import numpy as np

sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import make_filter  # noqa: E402

from fatimage import Volume
from mdsim import RESERVED, Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect, mp3, titles
from test_events import FastDecoder, busy
from test_names import answer, frame, tag


def noise(pairs, channels=2, seed=1, bits=16):
    top = 1 << bits - 1
    return np.random.default_rng(seed).integers(-top, top - 1, (pairs, channels), dtype="<i2" if bits == 16 else "<i4", endpoint=True)


def chunk(name, data, size=None):
    return name + struct.pack("<I", len(data) if size is None else size) + data + bytes(len(data) & 1)


def samples(pcm, bits):
    """the bytes in the file; pcm with 24 bits lies in 32-bit numbers"""
    return pcm.tobytes() if bits != 24 else np.frombuffer(pcm.astype("<i4").tobytes(), np.uint8).reshape(-1, 4)[:, :3].tobytes()


def wav(pcm, hz=44100, bits=16, kind=1, before=b"", behind=b"", size=None, extensible=False, align=None):
    channels = pcm.shape[1]
    f = struct.pack("<HHIIHH", 0xFFFE if extensible else kind, channels, hz, hz * channels * bits // 8, align or channels * bits // 8, bits)
    if extensible:
        f += struct.pack("<HHI", 22, bits, 3) + struct.pack("<H", kind) + bytes.fromhex("000000001000800000aa00389b71")
    body = b"WAVE" + chunk(b"fmt ", f) + before + chunk(b"data", samples(pcm, bits), size) + behind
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


def convert(pcm):
    """48 to 44.1 kHz, calculated like fast_convert in ../src/fast.S"""
    rows = make_filter.rows()
    factors, place = np.array([c for c, _ in rows]), np.cumsum([0] + [step for _, step in rows])
    n = -(-len(pcm) // 640) * 588
    padded = np.concatenate([np.zeros((make_filter.TAPS // 2 - 1, 2), int), pcm.astype(int), np.zeros((700, 2), int)])
    row = np.arange(n) % 147
    at = np.arange(n) // 147 * 160 + place[row]
    out = np.zeros((n, 2), int)
    for k in range(make_filter.TAPS):
        out += padded[at + k] * factors[row, k][:, None]
    return np.clip(out + 0x4000 >> 15, -32768, 32767).astype("<i2")


def blocks(pcm, first, count, hz=44100, bits=16):
    """the same from the file: stereo, 16 bits, 44.1 kHz, the last block filled up with silence"""
    if pcm.shape[1] == 1:
        pcm = np.repeat(pcm, 2, axis=1)
    if bits == 24:
        pcm = (pcm >> 8).astype("<i2")
    if hz == 48000:
        pcm = convert(pcm)
    raw = pcm.tobytes()
    raw += bytes(-len(raw) % 2352)
    return [raw[2352 * i:2352 * (i + 1)] for i in range(first, first + count)]


def audio(share, shares):
    """every sample, from different places, for different kinds of files. Divided into shares, which can run at the same time"""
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
    more = 640 * 900 + 77                                      # 48 kHz: 640 samples in a block
    for bits in (16, 24):
        for hz in (44100, 48000):
            for channels in (2, 1):
                if (bits, hz) != (16, 44100):
                    kinds[f"{bits} bits, {hz} Hz, {'stereo' if channels == 2 else 'mono'}"] = noise(big if hz == 44100 else more, channels, bits=bits), dict(hz=hz, bits=bits)
    kinds["24 bits, extensible"] = noise(big, bits=24), dict(bits=24, extensible=True)
    kinds = dict(list(kinds.items())[share::shares])
    u, status = unit([(f"{chr(97 + i)} {k}.{'WAV' if i & 1 else 'wav'}", wav(pcm, **opt)) for i, (k, (pcm, opt)) in enumerate(kinds.items())])
    ok &= expect("status, tracks", (status, u.command(9, SD)), (0, len(kinds)))
    for i, (k, (pcm, opt)) in enumerate(kinds.items()):
        ok &= expect(f"{k}: length", u.command(0x0B, SD | i), 901)
        for first, count in ((0, 150), (150, 75), (800, 101), (3, 2)):
            got, bits = get(u, i, first, count)
            want = blocks(pcm, first, count, opt.get("hz", 44100), opt.get("bits", 16))
            ok &= expect(f"  {first}+{count}: all blocks, samples as expected", (len(got), bits, got == want), (count, {0}, True))
    return ok


def pieces():
    """files in pieces, and no access that the processor cannot do"""
    ok, more = True, 640 * 900 + 77
    pcm, fine = noise(588 * 900 + 77), noise(more, bits=24)
    u, _ = unit([("f.wav", wav(pcm)), ("g.wav", wav(fine, hz=48000, bits=24))], scatter=3, spc=8)
    got, _ = get(u, 0, 0, 150)
    ok &= expect("in pieces all over the card", got == blocks(pcm, 0, 150), True)
    got, _ = get(u, 1, 0, 150)
    ok &= expect("  the same with 24 bits and 48 kHz", got == blocks(fine, 0, 150, 48000, 24), True)
    u.watch_memory((0xE00000, 0xF80000), [(0xE00000, 0x10F0000), (0xCFA890, 0xCFA890 + 75 * 2352), (0xD80000, 0xD90000), (0x40000, 0x60000), (0x5100000, 0x5101000),
                                          (0xC53000, 0xC58000), (0xD8D000, 0xD90000), (0xCFA000, 0xCFB000), RESERVED])
    get(u, 0, 400, 100)
    get(u, 1, 400, 100)
    new = {(hex(pc), n) for pc, n in u.misaligned if pc >= 0xE00000}
    return ok & expect("no access the ARM processor cannot do", (new, {hex(a) for a in u.foreign}), (set(), set()))


def refused():
    """files that the player cannot use stay in the list like MPEG-2 files; SC skips them because they have a length of 1"""
    pcm = noise(588 * 100)
    good = wav(pcm)
    files = {
        "96 kHz": wav(pcm, hz=96000), "24 bits in four bytes": wav(noise(588 * 100, bits=24), bits=24, align=8), "32 bits": wav(noise(588 * 100, bits=24), bits=32),
        "floating point": wav(pcm, kind=3), "float, extensible": wav(pcm, kind=3, extensible=True),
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
    silent = [i for i, (a, b) in enumerate(zip(got, blocks(pcm, 250, 100))) if a != b]
    return ok & expect("there: silence for 4 KB, no TRACK ERROR, everything else is right (more in test_repair.py)", (len(got), bits, silent), (100, {0}, [49, 50, 51]))


def tone(hz, rate, seconds=2.0, level=0.5):
    return np.repeat(np.rint(level * 32767 * np.sin(2 * np.pi * hz * np.arange(int(rate * seconds)) / rate))[:, None], 2, axis=1).astype("<i2")


def quality():
    """tones with 48 kHz as they arrive at SC: their level, and everything that does not belong there. For comparison linear interpolation, the original's way for MP3 files"""
    ok = True
    tones = (100, 1000, 5000, 10000, 15000, 18000)
    square = np.where(tone(997, 48000) >= 0, 32767, -32768).astype("<i2")
    u, _ = unit([(f"{hz:05d}.wav", wav(tone(hz, 48000), hz=48000)) for hz in tones] + [("loud.wav", wav(square, hz=48000))])

    def level(x, hz):
        """of the tone, and of everything else compared with it"""
        x = x[4000:4000 + 65536].astype(float)
        window = np.blackman(len(x))
        spectrum = abs(np.fft.rfft(x * window)) ** 2
        k = round(hz * len(x) / 44100)
        own = spectrum[k - 6:k + 7].sum()
        full = (0.5 * 32767) ** 2 / 4 * len(x) * (window ** 2).sum()
        return 10 * np.log10(own / full), 10 * np.log10((spectrum[8:].sum() - spectrum[max(k - 6, 8):k + 7].sum()) / own)
    for i, hz in enumerate(tones):
        got, _ = get(u, i, 0, 149)
        gain, rest = level(np.frombuffer(b"".join(got), "<i2").reshape(-1, 2)[:, 0], hz)
        pcm = tone(hz, 48000)[:, 0].astype(float)
        _, line = level(np.interp(np.arange(87000) * 160 / 147, np.arange(len(pcm)), pcm), hz)
        print(f"         {hz:5d} Hz: level {gain:+.2f} dB, everything else {rest:.0f} dB; with linear interpolation {line:.0f} dB")
        ok &= expect("  level kept, nothing added", (abs(gain) < (0.2 if hz < 16000 else 1.7), rest < -50), (True, True))
    got, _ = get(u, len(tones), 0, 149)
    x = np.frombuffer(b"".join(got), "<i2").reshape(-1, 2)[:, 0].astype(int)
    changes = (np.diff(np.sign(x[1000:45100])) != 0).sum()
    return ok & expect("full scale is limited and does not turn into the opposite", (x.max(), x.min(), 1990 <= changes <= 1998), (32767, -32768, True))


def speed():
    """How much faster than real time the audio arrives. +16 % needs 1.16. The simulation is too fast in two ways: the card that was measured gives 1066 KB/s instead of 3700,
    and the main loop, which never waits, takes every other millisecond. The second number takes both into account"""
    ok = True
    pcm, fine = noise(640 * 760), noise(640 * 760, bits=24)
    files = {"16 bits, 44.1 kHz": (wav(pcm), 176.4), "24 bits, 44.1 kHz": (wav(fine, bits=24), 264.6), "16 bits, 48 kHz": (wav(pcm, hz=48000), 192),
             "24 bits, 48 kHz": (wav(fine, hz=48000, bits=24), 288)}
    u, _ = unit([(f"{i}.wav", data) for i, (data, _) in enumerate(files.values())])
    for i, (k, (_, rate)) in enumerate(files.items()):
        get(u, i, 0, 150)
        start, done = u.t, 0
        for first in range(150, 600, 150):
            del u.sectors[:]
            u.command(5, SD | i, first, 150)
            u.run(lambda: len(u.sectors) >= 150 and not busy(u), 8000)
            done += len(u.sectors)
        load = (u.t - start) / 1e6 / (done / 75)               # share of real time
        real = 1 / (2 * (load - rate / 3700) + rate / 1066)
        print(f"         {k}: {1 / load:.2f} times real time; on the real unit about {real:.2f}")
        ok &= expect("  all blocks, fast enough", (done, real > 1.35), (450, True))
    return ok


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
    numbers = []
    kinds = [(f"{i:02d}.{'mp3' if i % 3 else 'wav'}", mp3(60 + i, 192, seed=i) if i % 3 else wav(noise(588 * (60 + i), 1 + i % 2, seed=i))) for i in range(45)]
    for image in (IMAGE, os.path.join(os.path.dirname(IMAGE), "..", "out-1.1.003", "DZ12MD.DAT")):
        if os.path.exists(image):
            v = Volume(32, 60000000, 64, card_sectors=60010000, first_cluster=700000)
            for name, data in kinds:
                v.file(v.rootdir, name, data)
            u = Unit(image, decoder=FastDecoder())
            u.boot(Card("sdhc", 60010000, v.finish()))
            u.select_card()
            numbers.append(u.command(0x0C, SD))
    ok &= expect("card with MP3 and WAV files of 16 bits and 44.1 kHz: number as in version 1.1.003", len(set(numbers)), 1)
    u, _ = unit([(f"{i:02d}.wav", wav(noise(588 * 750, seed=i))) for i in range(45)])
    n = u.command(0x0C, SD)
    ok &= expect("45 WAV files of 10 s: tracks and seconds", (n >> 22, n & 0x3FFFFF), (45, 450))
    return ok


def both():
    """SC's original player with the modified MD program: a whole card with WAV and MP3 files, one of them not playable"""
    from sc_sim import Sim
    from test_both import RealMD
    a, b, c = noise(588 * 400, seed=3), noise(588 * 300 + 100, 1, seed=4), noise(640 * 300 + 100, seed=5, bits=24)
    v = Volume(32, 62325760, 64, card_sectors=62333952, first_cluster=900000)
    for name, data in (("1.wav", wav(a)), ("2.mp3", mp3(150, 320)), ("3.wav", wav(a, hz=96000)), ("4.wav", wav(b)), ("5.wav", wav(c, hz=48000, bits=24))):
        v.file(v.rootdir, name, data)
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(Card("sdhc", 62333952, v.finish()))
    md = RealMD(u)
    s = Sim(md, card_selected=1)
    s.boot()
    ok = expect("SC reports ready to play", s.run(8000, lambda s: s.prop.get(0x400D) == 1), True)
    s.press_play()
    s.run(24000, lambda s: getattr(s, "ended", None))
    ok &= expect("every song from the first to the last block", [(at[1], a, b) for _, at, a, b, good in s.played() if b > a and good], [(0, 0, 399), (1, 0, 150 * 1152 // 588 - 1), (3, 0, 300), (4, 0, 300)])
    ok &= expect("times SC ran out of audio", getattr(s, "hold", 0), 0)
    print(f"         slowest answer to a command: {md.slowest:.0f} ms (limit 500)")
    return ok & (md.slowest < 400)


SHARES = 5
PARTS = dict({f"audio{i}": lambda i=i: audio(i, SHARES) for i in range(SHARES)}, pieces=pieces, refused=refused, quality=quality, speed=speed, mixed=mixed, damage=damage, tags=tags, identity=identity, both=both)

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
