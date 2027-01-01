"""Card start-up, file systems, track list and track lengths of the modified MD program.

    python test_card.py [part ...]        parts: see PARTS at the end of this file
"""
import os
import random
import struct
import subprocess
import sys

from fatimage import Volume
from mdsim import Unit
from sdmodel import Card

SD = 0x01000000
IMAGE = os.environ.get("VN_IMAGE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "out", "DZ12MD.DAT"))          # file to test; vnext.map must lie beside it
RATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]


def mp3(frames, kbps=128, hz=44100, vbr=None, tag=b"", end=b"", seed=1, xing=None):
    """a stream of valid headers with random contents; vbr = function(frame number) -> kbps"""
    r = random.Random(seed)
    out, rest = [], 0
    sf = (44100, 48000, 32000).index(hz)
    if xing is not None:
        n = 144000 * 128 // hz
        kind = b"Xing" if vbr else b"Info"
        out.append((bytes([0xFF, 0xFB, 9 << 4 | sf << 2, 0x40]) + bytes(32) + kind + struct.pack(">II", 1, xing)).ljust(n, b"\0"))
    offsets = []
    for i in range(frames):
        k = vbr(i) if vbr else kbps
        n, f = divmod(144000 * k, hz)
        pad = 0
        if not vbr:
            rest += f
            if rest >= hz:
                pad, rest = 1, rest - hz
        body = bytes(x if x != 0xFF else 0xFE for x in r.randbytes(n + pad - 4))
        offsets.append(sum(map(len, out[-1:])) + (offsets[-1] if offsets else 0) if out else 0)
        out.append(bytes([0xFF, 0xFB, RATES.index(k) << 4 | sf << 2 | pad << 1, 0x40]) + body)
    return tag + b"".join(out) + end


def mpeg2(frames, seed=1):
    """64 kbps at 24 kHz, as used for speech: MPEG-2, which the player does not support"""
    r = random.Random(seed)
    return b"".join(bytes([0xFF, 0xF3, 0x84, 0x40]) + bytes(x if x != 0xFF else 0xFE for x in r.randbytes(188)) for _ in range(frames))


def id3(size):
    n = size - 10
    return b"ID3\3\0\0" + bytes([n >> 21 & 127, n >> 14 & 127, n >> 7 & 127, n & 127]) + bytes(n)


def expect(what, got, want):
    ok = got == want
    print(f"    {'ok  ' if ok else 'FAIL'} {what}: {got!r}" + ("" if ok else f"   expected {want!r}"))
    return ok


def start(card, **host):
    u = Unit(IMAGE, host=host)
    u.boot(card)
    status = u.select_card()
    return u, status


def titles(u, n):
    return [u.command(0x0A, SD | i).split(b"\0")[0].decode("latin1") for i in range(n)]


def simple(kind, bits, total, spc, sectors, first=3, **kw):
    """one card with three files, one of them behind a large ID3 tag; the files lie as far back on the card as `first` says"""
    v = Volume(bits, total, spc, card_sectors=sectors, first_cluster=first)
    v.file(v.rootdir, "Zebra.mp3", mp3(400, 128))
    f = v.folder(v.rootdir, "Techno")
    v.file(f, "02 second track.mp3", mp3(300, 320, tag=id3(70000), end=b"TAG" + bytes(125)))
    v.file(f, "01 first track.mp3", mp3(200, 192, 48000))
    v.file(f, "cover.jpg", bytes(5000))
    host = {k: kw.pop(k) for k in ("explicit_types", "cmd8_answer", "hangs") if k in kw}
    c = Card(kind, sectors, v.finish(), **kw)
    u, status = start(c, **host)
    ok = expect("status after selecting the card", status, 0)
    print(f"         mounted in {u.mount_time:.0f} ms, card starts from ACMD41 no. {c.tries}, {'4' if c.wide else '1'} data lines, highest sector read {max(s + n for s, n in c.reads):,}")
    ok &= expect("tracks", u.command(9, SD), 3)
    ok &= expect("titles", titles(u, 3), ["Zebra", "01 first track", "02 second track"])
    ok &= expect("lengths in 1/75 s", [u.command(0x0B, SD | i) for i in range(3)], [400 * 1152 // 588, 200 * 1058 // 588, 300 * 1152 // 588])
    print(f"         last length question took {u.took:.0f} ms")
    ok &= expect("card never written", c.writes, 0)
    return ok


def fat12():
    v = Volume(12, 60000, 32, start=95)
    v.file(v.rootdir, "SONG.MP3", mp3(100))
    u, status = start(Card("sd", 61000, v.finish()))
    return expect("status", status, 0) & expect("tracks", u.command(9, SD), 1) & expect("titles", titles(u, 1), ["SONG"])


def names():
    v = Volume(32, 8000000, 8)
    r = v.rootdir
    song = mp3(30)
    for n, a in (("b.mp3", 0x20), ("A.MP3", 0x20), ("ação é ñandú.mp3", 0x20), ("._b.mp3", 0x20), ("hidden.mp3", 0x22), ("notes.txt", 0x20),
                 ("a name that is much longer than the thirty-two characters SC can show.mp3", 0x20), ("empty.mp3", 0x20), ("no extension", 0x20)):
        v.file(r, n, b"" if n == "empty.mp3" else song, a)
    v.file(v.folder(r, "SD_AUDIO"), "AOB001.MP3", song)
    v.file(v.folder(r, "PRIVATE"), "X.MP3", song)
    v.file(v.folder(r, "System Volume Information", 0x16), "y.mp3", song)
    b = v.folder(r, "Beta")
    v.file(b, "3.mp3", song)
    v.file(v.folder(b, "inner"), "4.mp3", song)
    v.file(v.folder(r, "alpha"), "2.mp3", song)
    v.folder(r, "nothing in here")
    u, status = start(Card("sdhc", 8010000, v.finish()))
    n = u.command(9, SD)
    return expect("order and names", titles(u, n), ["A", "a name that is much longer than ", "acao e nandu", "b", "2", "3", "4"])


def many():
    v = Volume(32, 30000000, 64)
    song = mp3(30)
    for k in range(11):
        f = v.folder(v.rootdir, f"Folder {10 - k:02d}")
        for i in range(100):
            v.file(f, f"track {i:03d} of folder {10 - k:02d}.mp3", song)
    c = Card("sdhc", 30010000, v.finish())
    u, status = start(c)
    n = u.command(9, SD)
    print(f"         1100 files in 11 folders: mounted in {u.mount_time:.0f} ms with {len(c.reads)} read commands")
    ok = expect("two albums of 999 and 101", (u.command(7, SD), n, u.command(9, SD | 1 << 12), u.command(9, SD | 2 << 12)), (2, 999, 101, 0))
    return ok & expect("some titles", [title(u, i) for i in (0, 99, 100, 998, 999, 1099)],
                       ["track 000 of folder 00", "track 099 of folder 00", "track 000 of folder 01", "track 098 of folder 09", "track 099 of folder 09", "track 099 of folder 10"])


def word(i):
    return SD | i // 999 << 12 | i % 999


def title(u, i):
    return u.command(0x0A, word(i)).split(b"\0")[0].decode("latin1")


def thousands():
    """5,200 songs: 4,995 of them can be played, as five albums. Meanwhile SC must get its answers"""
    v = Volume(32, 62325760, 64, card_sectors=62333952)
    songs = [mp3(30, seed=1), mp3(60, seed=2)]
    for k in range(52):
        f = v.folder(v.rootdir, f"Folder {k:02d}")
        for i in range(100):
            v.file(f, f"track {i:03d} of folder {k:02d}.mp3", songs[(100 * k + i) % 2])
    c = Card("sdhc", 62333952, v.finish())
    u = Unit(IMAGE)
    u.boot(c)
    slowest = asked = 0
    u.command(1, SD)
    t = u.t
    while u.command(0, SD) != 0 and u.t - t < 60e6:             # as SC does, but more often
        slowest, asked = max(slowest, u.took), asked + 1
        u.run(ms=50)
    print(f"         5,200 files in 52 folders: mounted in {(u.t - t) / 1000:.0f} ms, {asked} questions meanwhile, slowest answer {slowest:.0f} ms")
    ok = expect("albums and their tracks", (u.command(7, SD), [u.command(9, SD | a << 12) for a in range(6)]), (5, [999] * 5 + [0]))
    ok &= expect("titles at the borders", [title(u, i) for i in (0, 998, 999, 1000, 1998, 4994)], [f"track {i % 100:03d} of folder {i // 100:02d}" for i in (0, 998, 999, 1000, 1998, 4994)])
    ok &= expect("lengths there", [u.command(0x0B, word(i)) for i in (998, 999, 4993, 4994)], [n * 1152 // 588 for n in (30, 60, 60, 30)])
    ok &= expect("nothing behind them", (u.command(0x0B, SD | 5 << 12), u.command(0x0B, SD | 999)), (0, 0))
    ident = u.command(0x0C, SD)
    ok &= expect("identity: 1023 songs, plausible time", (ident >> 22, abs((ident & 0x3FFFFF) - 4995 * 45 * 1152 / 44100) < 1200), (1023, True))
    folder = lambda part, n: struct.unpack_from("<2s4H", u.command(0x0A, SD | n, 0, part))
    ok &= expect("folder of song 1000, and the last one", (folder(7, 1 << 12), folder(6, 49)), ((b"F\1", 50, 9, 900, 100), (b"F\1", 50, 49, 4900, 95)))
    for i in (998, 999, 4994):
        u.sectors.clear()
        u.command(5, word(i), 0, 20)
        u.run(lambda: not u.r8(0xD82324), 9000)
        u.run(ms=200)                                           # the last blocks are still on their way
        got = [(s[1], s[2]) for s in u.sectors]
        ok &= expect(f"audio of song {i + 1}: 20 blocks with the right mark", [(hex(w), k) for w, k in got], [(hex(word(i)), k) for k in range(20)])
    return ok & expect("no answer took longer than 500 ms", slowest < 500, True)


def uncounted():
    """Files with variable bit rate and nothing that tells their length have to be read completely. That must not hold up the mounting of the card, and
    two of them that are asked for in turns must both get finished."""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    frames = [3000 + 500 * i for i in range(8)]
    for i, n in enumerate(frames):
        v.file(v.rootdir, f"{i}.mp3", mp3(n, vbr=lambda k: (128, 160, 96, 224)[k // 7 % 4], seed=i))
    v.file(v.rootdir, "constant.mp3", mp3(500, 256))
    data = v.finish()
    u, status = start(Card("sdhc", 15010000, data))
    ok = expect("status", status, 0)
    print(f"         {sum(frames) * 443 / 1e6:.0f} MB of such files: mounted in {u.mount_time:.0f} ms")
    ok &= expect("mounted within a second", u.mount_time < 1000, True)
    ident = u.command(0x0C, SD)
    got, asked, slowest = {}, 0, 0
    while len(got) < 2 and asked < 100:
        for i in (5, 6):
            n = u.command(0x0B, SD | i)
            asked, slowest = asked + 1, max(slowest, u.took)
            if n:
                got[i] = n
    print(f"         two lengths asked for in turns: {asked} questions, slowest answer {slowest:.0f} ms")
    ok &= expect("their lengths", got, {i: frames[i] * 1152 // 588 for i in (5, 6)})
    ok &= expect("answers in time (SC waits 500 ms)", slowest < 400, True)
    ok &= expect("length of the ordinary file", u.command(0x0B, SD | 8), 500 * 1152 // 588)
    u.command(1, 0)
    u.run(ms=300)
    u.select_card()
    return ok & expect("the card has the same identity when mounted again", u.command(0x0C, SD), ident)


def unplayable():
    """files without usable frames must not hold up the card; they get the length 1, and SC skips them"""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    for i in range(12):
        v.file(v.rootdir, f"podcast {i:02d}.mp3", id3(3000) + mpeg2(1500, i))
    v.file(v.rootdir, "noise.mp3", random.Random(5).randbytes(300000))
    v.file(v.rootdir, "zeros.mp3", bytes(300000))
    v.file(v.rootdir, "song after 20 KB of zeros.mp3", bytes(20000) + mp3(300, 128))
    u, status = start(Card("sdhc", 15010000, v.finish()))
    print(f"         mounted in {u.mount_time:.0f} ms")
    ok = expect("status", status, 0) & expect("mounted within a second", u.mount_time < 1000, True)
    n = u.command(9, SD)
    got = dict(zip(titles(u, n), [u.command(0x0B, SD | i) for i in range(n)]))
    return ok & expect("the song", got.pop("song after 20 KB of zeros"), 300 * 1152 // 588) & expect("all others", set(got.values()), {1})


def endings():
    """something behind the music, or files that have been cut off: the length must be that of the music, or the track would end with an error"""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    r = random.Random(9)
    vbr = lambda i: (128, 320, 192)[i % 3]
    whole, long = mp3(400, 192), mp3(600, vbr=vbr, xing=600, seed=2)
    long = long[:36] + b"Xing" + struct.pack(">III", 3, 600, len(long)) + long[52:]
    files = {"cbr": (whole, 400), "cbr zeros": (whole + bytes(30000), 400), "cbr noise": (whole + r.randbytes(9001), 400), "cbr odd tag": (whole + b"LYRICSBEGIN" + b"x" * 700, 400),
             "cbr cut": (whole[:120000], 120000 * 44100 // (144000 * 192)), "vbr": (long, 600), "vbr zeros": (long + bytes(20000), 600), "vbr cut": (long[:200000], None),
             "vbr wrong": (long[:36] + b"Xing" + struct.pack(">II", 1, 9999999) + long[48:], 600)}
    n, pos = 0, len(long) - sum(144000 * vbr(i) // 44100 for i in range(600))
    while pos + 144000 * vbr(n) // 44100 <= 200000:
        pos, n = pos + 144000 * vbr(n) // 44100, n + 1
    files["vbr cut"] = (files["vbr cut"][0], n)
    for name, (data, _) in files.items():
        v.file(v.rootdir, name + ".mp3", data)
    u = Unit(IMAGE)
    u.boot(Card("sdhc", 15010000, v.finish()))
    ok = expect("status", u.select_card(), 0)
    for i, name in enumerate(titles(u, u.command(9, SD))):
        frames = files[name][1]
        while not (length := u.command(0x0B, SD | i)):
            pass
        want = [k * 1152 // 588 for k in (frames, frames - 1)]              # the last frame before rubbish may be lost
        ok &= expect(f"{name}: length", length in want, True)
        u.sectors.clear()
        u.command(5, SD | i, length - 30, 30)
        u.run(lambda: not u.r8(0xD82324), 9000)
        u.run(ms=200)
        ok &= expect(f"{name}: last 30 blocks", [sum(1 for s in u.sectors if not s[1] >> 30), sum(1 for s in u.sectors if s[1] >> 31)], [30, 0])
    return ok


def damaged(kind):
    """cards with a damaged file system: nothing may go on for ever"""
    v = Volume(32, 15000000, 8, card_sectors=15010000)
    f = v.folder(v.rootdir, "good")
    v.file(f, "good.mp3", mp3(300, 128))
    if kind == "folder":                                                  # a folder that contains the root folder
        v.rootdir["entries"].append(dict(name="loop", attr=0x10, cluster=2, size=0))
        want = {"good": 587}
    else:
        c = v.file(v.rootdir, "circle.mp3", mp3(300, 128, seed=2))        # the chain of clusters runs in a circle
        v.fat[c[-1]] = c[2]
        c = v.file(v.rootdir, "short.mp3", mp3(300, 128, seed=3))         # ends too early
        v.fat[c[3]] = 0x0FFFFFFF
        c = v.file(v.rootdir, "wild.mp3", mp3(300, 128, seed=4))          # leads out of the card
        v.fat[c[3]] = 0x0ABCDEF0
        want = {"circle": 587, "short": None, "wild": None, "good": 587}
    u = Unit(IMAGE)
    u.boot(Card("sdhc", 15010000, v.finish()))
    ok = expect("status", u.select_card(15000), 0)
    n = u.command(9, SD)
    print(f"         mounted in {u.mount_time:.0f} ms, {n} tracks")
    got = {}
    for i, name in list(enumerate(titles(u, n)))[-4:]:
        t = u.t
        while not (length := u.command(0x0B, SD | i)) and u.t - t < 5e6:
            pass
        got[name] = length
        u.command(5, SD | i, 0, 100)
        ok &= expect(f"playing {name} comes to an end", u.run(lambda: not u.r8(0xD82324), 9000), True)
    return ok & expect("lengths of the undamaged ones", {k: got.get(k) for k, w in want.items() if w}, {k: w for k, w in want.items() if w})


def big_folder():
    """one folder with 999 files in random order on the card, some with the same first 32 characters, and 300 folders side by side"""
    r = random.Random(4)
    song = mp3(30)
    v = Volume(32, 30000000, 64)
    names_ = [f"{a} {b:03d}" for a in ("Artist", "another artist", "Zed") for b in range(320)] + [f"A name with the same first thirty-two characters, {i:02d}" for i in range(39)]
    r.shuffle(names_)
    for n in names_:
        v.file(v.rootdir, n + ".mp3", song)
    u, status = start(Card("sdhc", 30010000, v.finish()))
    print(f"         999 files in random order: mounted in {u.mount_time:.0f} ms")
    n = u.command(9, SD)
    got = titles(u, n)
    ok = expect("tracks", n, 999) & expect("alphabetical", got == sorted(got, key=str.lower), True) & expect("mounted within 2 s", u.mount_time < 2000, True)
    v = Volume(32, 30000000, 64)
    for i in r.sample(range(300), 300):
        v.file(v.folder(v.rootdir, f"Single {i:03d}"), f"song {i:03d}.mp3", song)
    u, status = start(Card("sdhc", 30010000, v.finish()))
    n = u.command(9, SD)
    print(f"         300 folders: mounted in {u.mount_time:.0f} ms")
    return ok & expect("tracks", n, 300) & expect("folder by folder", titles(u, n), [f"song {i:03d}" for i in range(300)])


def ordinary():
    """An ordinary 2 GB card, formatted and filled in Windows in the three usual ways, with songs of 320 kbps. (The first card tried on a real turntable was one like this.)"""
    ok = True
    for name, bits, spc, first in (("FAT16", 16, 64, 137), ("FAT16 without partition table", 16, 64, 0), ("FAT32", 32, 8, 8192)):
        v = Volume(bits, 3842048 - first, spc, start=first, card_sectors=3842048)
        v.file(v.folder(v.rootdir, "System Volume Information", 0x16), "WPSettings.dat", bytes(12))
        for i in range(3):
            v.file(v.rootdir, f"{i + 1:02d} - Artist - Song {i + 1} (Original Mix).mp3", mp3(400, 320, seed=i))
        v.file(v.folder(v.rootdir, "Album"), "Track A.mp3", mp3(300, 320, seed=9))
        c = Card("sd", 3842048, v.finish())
        u, status = start(c)
        ok &= expect(f"{name}: status", status, 0)
        ok &= expect("  titles", titles(u, u.command(9, SD)), [f"{i} - Artist - Song {i[1]} (Original M" for i in ("01", "02", "03")] + ["Track A"])
        ok &= expect("  lengths", [u.command(0x0B, SD | i) for i in range(4)], [n * 1152 // 588 for n in (400, 400, 400, 300)]) & expect("  card never written", c.writes, 0)
    return ok


def update_card():
    """the card image made by build.py, with a song copied to it: the same card can be used for the update and for a first try"""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "analysis", "scripts"))
    import make_card_image
    files = {n: open(os.path.join(os.path.dirname(IMAGE), n), "rb").read() for n in ("DZ12MD.DAT", "DZ12SC.DAT")}
    image = open(os.path.join(os.path.dirname(IMAGE), "update-card.img"), "rb").read()
    version = open(os.path.join(os.path.dirname(IMAGE), "version.txt")).readline().split()[1]
    label = "DZ1200_" + "".join(str(int(p)) for p in version.split("."))
    ok = expect(f"image contains the files of this build and is called {label}", image == make_card_image.build(files, 64, label), True)
    image = make_card_image.build({**files, "SONG.MP3": mp3(500, 320)}, 64, label)
    c = Card("sd", 247808, {i // 512: image[i:i + 512] for i in range(0, len(image), 512) if any(image[i:i + 512])})
    u, status = start(c)
    return ok & expect("status, titles, length", (status, titles(u, u.command(9, SD)), u.command(0x0B, SD)), (0, ["SONG"], 500 * 1152 // 588))


PARTS = {
    "thousands": thousands, "ordinary": ordinary, "update_card": update_card,
    "sd": lambda: simple("sd", 16, 240000, 32, 249000, 5),
    "sd2": lambda: simple("sd2", 16, 3850000, 64, 3862528, 59000),
    "sdhc": lambda: simple("sdhc", 32, 62325760, 64, 62333952, 960000),
    "sdxc": lambda: simple("sdhc", 32, 249728000, 128, 249737216, 1940000, ready_after=150),
    "old_answer": lambda: simple("sdhc", 32, 15000000, 64, 15010000, explicit_types=False),
    "lost_answer": lambda: all([simple("sdhc", 32, 15000000, 64, 15010000, cmd8_answer=False, hangs=h) for h in ("", "busy typed", "silent typed")]),
    "stuck_sd": lambda: all([simple("sd", 16, 240000, 32, 249000, 5, hangs=h) for h in ("busy typed", "silent typed", "busy any", "silent any")]),
    "stuck_sd2": lambda: all([simple("sd2", 16, 3850000, 64, 3862528, 59000, hangs=h) for h in ("busy typed", "silent typed", "busy any", "silent any")]),
    "stuck_sdhc": lambda: all([simple("sdhc", 32, 15000000, 64, 15010000, hangs=h) for h in ("busy typed", "silent typed")]),
    "one_bit": lambda: simple("sdhc", 32, 15000000, 64, 15010000, one_bit=True),
    "fat12": fat12, "names": names, "many": many, "uncounted": uncounted, "unplayable": unplayable, "endings": endings, "big_folder": big_folder,
    "loop_folder": lambda: damaged("folder"), "loop_file": lambda: damaged("files"),
}

if __name__ == "__main__":
    todo = sys.argv[1:] or list(PARTS)
    if len(todo) == 1:
        print(todo[0])
        good = PARTS[todo[0]]()
        print("  passed" if good else "  FAILED")
        sys.exit(0 if good else 1)
    jobs = [subprocess.Popen([sys.executable, __file__, p], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for p in todo]
    bad = 0
    for j in jobs:
        print(j.communicate()[0], end="")
        bad += j.returncode != 0
    print(f"{len(jobs) - bad} of {len(jobs)} parts passed")
    sys.exit(bad != 0)
