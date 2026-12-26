"""Awkward moments: requests that interrupt each other, a card pulled out while playing, changing between disc and card, the unit's own files, SD-Audio cards.

    python test_events.py [part ...]
The decoder is replaced by a fast stand-in (every frame takes 12 ms), because only the behaviour matters here.
"""
import os
import subprocess
import sys

from fatimage import Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect, id3, mp3, titles


class FastDecoder:
    def restart(self): pass
    def decode(self, data, size, flag): return bytes(size), 12000


def unit(card):
    u = Unit(IMAGE, decoder=FastDecoder())
    u.boot(card)
    return u


def card(names=("a.mp3", "b.mp3", "c.mp3"), kind="sdhc", frames=1500, extra=None, ident=1):
    v = Volume(32, 15000000, 64, card_sectors=15010000) if kind == "sdhc" else Volume(16, 1900000, 64, card_sectors=1910000)
    for i, n in enumerate(names):
        v.file(v.rootdir, n, mp3(frames, 320, seed=i))
    if extra:
        extra(v)
    return Card(kind, v.sectors, v.finish(), ident=ident)


def accepted(u, track, first, count):
    n = 0
    for s in u.sectors:
        if s[1] & 0x1FFFFFF == SD | track and s[2] == first + n and n < count and not s[1] >> 31:
            n += 1
    return n


def busy(u): return u.r8(0xD82324)


def interrupt():
    u = unit(card())
    ok = expect("status", u.select_card(), 0)
    u.command(0x0D, SD)
    u.command(5, SD, 0, 150)
    u.run(ms=300)
    before = len(u.sectors)
    ok &= expect("first request is running", 0 < before < 150 and busy(u) == 1, True)
    u.command(5, SD | 1, 1000, 50)                                       # another track while the first is still being decoded
    print(f"         a new request was accepted after {u.took:.0f} ms")
    ok &= expect("accepted quickly (SC waits 500 ms)", u.took < 100, True)
    u.run(lambda: not busy(u), 3000)
    u.run(ms=300)
    ok &= expect("blocks of the second request", accepted(u, 1, 1000, 50), 50)
    for k in range(6):                                                   # quick cueing
        u.command(5, SD | k % 3, 100 * k, 150)
        u.run(ms=70)
    u.command(5, SD | 2, 700, 40)
    u.run(lambda: not busy(u), 3000)
    u.run(ms=300)
    ok &= expect("blocks of the last of seven requests", accepted(u, 2, 700, 40), 40)
    ok &= expect("DSP was never restarted after a time-out", [w for t, w in u.dsp_loads if w == "reload"], [])
    return ok


def removal():
    u = unit(card())
    ok = expect("status", u.select_card(), 0)
    u.command(5, SD, 0, 150)
    u.run(ms=400)
    u.host.card = None
    u.run(lambda: not busy(u), 5000)
    ok &= expect("request ended", busy(u), 0)
    u.run(ms=300)
    ok &= expect("status without card", u.command(0, SD), 2)
    ok &= expect("tracks without card", u.command(9, SD), 0)
    u.host.card = card(("new.mp3",), ident=2)
    u.run(ms=1500)
    u.run(lambda: u.command(0, SD) == 0, 4000)
    ok &= expect("status with the next card", u.command(0, SD), 0)
    ok &= expect("its tracks", titles(u, u.command(9, SD)), ["new"])
    u.sectors.clear()
    u.command(5, SD, 0, 50)
    u.run(lambda: not busy(u), 3000)
    u.run(ms=300)
    return ok & expect("it plays", accepted(u, 0, 0, 50), 50)


def pulled_early():
    """The card is pulled out while it is being mounted, and another one is put in: MD has to go on answering, and the second card has to work."""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    for i in range(150):
        v.file(v.rootdir, f"{i:03d}.mp3", mp3(60, 128, seed=i, tag=id3(9000)))
    many, ok, slowest, waits = v.finish(), True, 0, []
    for k, ms in enumerate((30, 120, 350, 700)):
        u = unit(Card("sdhc", 15010000, many))
        u.command(1, SD)
        u.run(ms=ms)
        u.host.card = None
        u.run(ms=(150, 60, 400)[k % 3])
        u.host.card = card(("new.mp3",), ident=2)
        t = u.t
        while (u.command(0, SD) != 0 or u.command(9, SD) == 0) and u.t - t < 8e6:       # "ready" without tracks is the answer after a failed attempt
            slowest = max(slowest, u.took)
            u.run(ms=50)
        waits.append((u.t - t) / 1000)
        ok &= expect(f"pulled after {ms} ms: tracks of the second card", titles(u, u.command(9, SD)), ["new"])
    print(f"         the second card was ready after {', '.join(f'{w:.0f}' for w in waits)} ms, slowest answer {slowest:.0f} ms")
    return ok & expect("ready within 6 s, answers within 500 ms", max(waits) < 6000 and slowest < 500, True)


def disc_question():
    """The disc driver asks the same function as the player whether to stop. A cancelled request for the card is none of its business."""
    u = unit(card())
    ok = expect("status", u.select_card(), 0)
    u.command(5, SD, 0, 150)
    u.run(ms=200)
    ok &= expect("the player is working for the card", u.r8(symbol("vn") + 1), 1)
    u.w8(0xD82333, 1)                                                    # sdplay_cancel
    ok &= expect("answer for the disc driver", u.call(0x9240B0, name="disc", sp=0xD835F0), 0)
    return ok & expect("the player stops", u.run(lambda: not busy(u), 300), True)


def switching():
    u = unit(card())
    ok = expect("status", u.select_card(), 0)
    u.command(5, SD, 0, 150)
    u.run(ms=300)
    u.command(1, 0)                                                      # switch to CD
    print(f"         switching away took {u.took:.0f} ms")
    u.run(ms=1500)
    ok &= expect("card released", u.command(9, SD), 0)
    ok &= expect("status of the empty drive", u.command(0, 0) in (1, 2), True)
    ok &= expect("back to the card", u.select_card(), 0)
    ok &= expect("tracks", u.command(9, SD), 3)
    u.sectors.clear()
    u.command(5, SD | 1, 0, 60)
    u.run(lambda: not busy(u), 3000)
    u.run(ms=300)
    return ok & expect("plays", accepted(u, 1, 0, 60), 60)


def own_files():
    """SC opens a file session (sample pads, panel data) while a card with MP3 files is selected, then closes it"""
    ok = True
    for kind, want in (("sd", 1), ("sdhc", 1)):
        c = card(kind=kind)
        u = unit(c)
        ok &= expect(f"{kind}: status", u.select_card(), 0)
        t = u.t
        u.sent.clear()
        u.uc.mem_write(u.MSG, bytes([0x10, 0x1B, 1, 0]))
        u.call(0x922350, u.MSG, 4)
        ok &= expect(f"{kind}: MP3 files released during the session", u.command(9, SD), 0)
        print(f"         opening took {(u.t - t) / 1000:.0f} ms")
        u.uc.mem_write(u.MSG, bytes([0x10, 0x1B, 0, 0]))
        t = u.t
        u.call(0x922350, u.MSG, 4)
        u.run(lambda: u.r16(0xA3DC8A) == 0, 5000)
        print(f"         closing and mounting again took {(u.t - t) / 1000:.0f} ms")
        ok &= expect(f"{kind}: MP3 files are back", u.command(9, SD), 3)
    return ok


def power_up():
    """SC first selects the CD, even with the switch on SD. With an SDHC card in the slot the original code must not be started then."""
    u = unit(card())
    started = []
    u.replace(0x906EA0, lambda x, *a: started.append(1) or _leave(x, 0))
    u.command(1, 0)
    u.run(ms=300)
    ok = expect("original mount function called", len(started), 0)
    ok &= expect("status after selecting the card", u.select_card(), 0)
    return ok & expect("tracks", u.command(9, SD), 3)


def contact():
    """The contact that reports the card opens for a moment (a knock). With an SDHC card the original code must not be started then: it would never return."""
    u = unit(card())
    started = []
    u.replace(0x906EA0, lambda x, *a: started.append(1) or _leave(x, 0))
    ok = expect("status", u.select_card(), 0)
    back = []
    for reads in (1, 2, 3, 4, 5, 6, 7, 10, 50, 5000):
        if reads % 2:
            u.command(5, SD, 0, 150)                                     # also while it is playing
            u.run(ms=60)
        u.host.drop = reads
        u.run(ms=60)
        u.host.drop = 0
        u.run(ms=90)
        back.append(u.select_card() == 0 and u.command(9, SD) == 3)
    for ms in (25, 60, 150):
        u.host.open_until = u.t + 1000 * ms
        u.run(ms=ms + 90)
        back.append(u.select_card() == 0 and u.command(9, SD) == 3)
    ok &= expect("original mount function called", len(started), 0)
    return ok & expect("card usable after selecting it again", back, [True] * len(back))


def knocks():
    """openings of less than 20 ms must not be noticed at all, not even many of them while a track is playing"""
    u = unit(card())
    ok = expect("status", u.select_card(), 0)
    got = []
    for k in range(3):
        u.sectors.clear()
        u.command(5, SD | 1, 200 * k, 90)
        for ms in (1, 3, 9, 16, 16, 9, 5, 12):
            u.host.open_until = u.t + 1000 * ms
            u.run(ms=29 + 3 * k)
        u.run(lambda: not busy(u), 3000)
        u.run(ms=200)
        got.append(accepted(u, 1, 200 * k, 90))
    ok &= expect("three requests with eight openings of 1 to 16 ms each are complete", got, [90] * 3)
    ok &= expect("status", u.command(0, SD), 0)
    u.host.card = None
    u.run(ms=200)
    return ok & expect("a real removal is still noticed", u.command(0, SD), 2)


def cue_points():
    """While a track plays, SC fetches the sound at stored cue points in other tracks. With variable bit rate the way to a position has to be searched the first
    time; afterwards every change must be quick, or the playing track would run dry."""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    rates = (128, 160, 96, 224, 320)
    for i in range(5):
        v.file(v.rootdir, f"{i}.mp3", mp3(6000, vbr=lambda k: rates[k // 5 % 5], xing=6000, seed=i))
    u = unit(Card("sdhc", 15010000, v.finish()))
    ok = expect("status", u.select_card(), 0)

    def fetch(track, first, count):
        t = u.t
        u.sectors.clear()
        u.command(5, SD | track, first, count)
        u.run(lambda: accepted(u, track, first, count) >= 1 or not busy(u), 9000)
        wait = (u.t - t) / 1000
        u.run(lambda: not busy(u), 9000)
        u.run(ms=30)
        return wait, accepted(u, track, first, count) == count
    first = [fetch(k, 9000 + 100 * k, 30) for k in range(5)]
    print(f"         first jump to 2 minutes, 3.5 MB into the file: {max(w for w, _ in first):.0f} ms")
    again = [fetch(k, 9000 + 100 * k + 30 * n, 30) for n in (1, 2) for k in (0, 1, 0, 2, 0, 3, 4, 0)]
    print(f"         later changes between the tracks: {max(w for w, _ in again):.0f} ms at most")
    ok &= expect("all blocks", all(g for _, g in first + again), True)
    return ok & expect("later changes take less than 0.3 s", max(w for w, _ in again) < 300, True)


def dead_decoder():
    """the decoder does not answer once: only the running request may suffer"""
    u = unit(card())
    ok = expect("status", u.select_card(), 0)
    good = u.decoder.decode
    count = [0]

    def sometimes(data, size, flag):
        count[0] += 1
        return bytes(size), 10 ** 9 if count[0] == 12 else 12000
    u.decoder.decode = sometimes
    u.command(5, SD, 0, 60)
    u.run(lambda: not busy(u), 9000)
    u.run(ms=300)
    ok &= expect("request suffered", accepted(u, 0, 0, 60) < 60, True)
    u.decoder.decode = good
    u.sectors.clear()
    u.command(5, SD, 60, 60)
    u.run(lambda: not busy(u), 9000)
    u.run(ms=300)
    return ok & expect("the next request is complete", accepted(u, 0, 60, 60), 60)


def memory():
    """No word or halfword access of the new code to an address that is not divisible by its size, also with frames of odd length and a tag of odd length,
    and no write access outside its own memory except where that is intended."""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    v.file(v.rootdir, "a.mp3", mp3(400, 128, tag=id3(4099), end=b"TAG" + bytes(125)))
    v.file(v.rootdir, "b.mp3", mp3(400, vbr=lambda i: (128, 320, 96)[i % 3], seed=3)[:-77])
    v.file(v.rootdir, "Long name with an odd number of signs.mp3", mp3(100, 320))
    u = Unit(IMAGE, decoder=FastDecoder())
    start, code_end, end = (symbol(n) for n in ("__code_start = .", "__code_end = .", "__bss_end = ."))
    u.watch_memory((start, end), [(code_end, end), (0xD82550, 0xD885F0), (0x5100000, 0x5100200)])      # variables, stacks, SD controller
    u.boot(Card("sdhc", 15010000, v.finish()))
    ok = expect("status", u.select_card(), 0)
    for t in range(3):
        u.command(0x0A, SD | t)
        u.command(0x0B, SD | t)
        for first in (0, 150):
            u.command(5, SD | t, first, 40)
            u.run(lambda: not busy(u), 5000)
    new = {f"{pc:08x}": hex(a) for (pc, n), a in u.misaligned.items() if start <= pc < end or 0x2B00 <= pc < 0x2E30}
    print(f"         accesses of this kind in the original program: {len(u.misaligned) - len(new)} places")
    ok &= expect("misaligned accesses in new code and copy functions", new, {})
    buffer = {a for a in u.foreign if 0xC55FA8 <= a < 0xC571A8}          # cdmp3_hdr_buf to the end of cdmp3_main_data
    names = {0x4C512: "decoder flag", 0xC5378C: "cdmp3_track_word", 0xCFA842: "cd_open_track", 0xD82324: "sdplay_req_active", 0xD8E3D8: "sdp_detect_state", 0xD8D368: "media_cur_disc_track",
             0xD8D36C: "media_cur_sd_track"}
    print(f"         writes outside its own memory: {', '.join(names.get(a, hex(a)) for a in sorted(u.foreign - buffer))}; read buffer of the player")
    return ok & expect("unexpected writes", [hex(a) for a in sorted(u.foreign - buffer) if a not in names], [])


def stack():
    """deepest stack use of tasks 1 and 2 while mounting nested folders, playing and changing the card; interrupts need some more on the real unit"""
    v = Volume(32, 15000000, 64, card_sectors=15010000)
    d = v.rootdir
    for k in range(6):
        d = v.folder(d, f"A folder with a long name, level {k}")
        v.file(d, f"song with a rather long file name number {k}.mp3", mp3(600, vbr=lambda i: (128, 320, 96)[i % 3], seed=k))
    u = Unit(IMAGE, decoder=FastDecoder())
    stacks = {1: (0xD865F0, 0xD885F0), 2: (0xD855F0, 0xD865F0)}
    for a, b in stacks.values():
        u.uc.mem_write(a, b"\xA5" * (b - a - 64))
    u.boot(Card("sdhc", 15010000, v.finish()))
    ok = expect("status", u.select_card(), 0)
    for t in range(u.command(9, SD)):
        for code in (0x0A, 0x0B, 0x0D):
            u.command(code, SD | t)
        u.command(5, SD | t, 500, 40)
        u.run(lambda: not busy(u), 4000)
    u.host.card = None
    u.run(ms=600)
    for k, (a, b) in stacks.items():
        used = b - a - next(i for i, x in enumerate(u.mem(a, b - a)) if x != 0xA5)
        print(f"         task {k} used {used} of {b - a} bytes")
        ok &= expect(f"task {k}: at least half of the stack is left", used < (b - a) // 2, True)
    return ok


def sd_audio():
    """A card with SD-Audio must go to the original code. That code is replaced here by a stand-in, because its content protection is not modelled."""
    ok = True

    def content(v):
        f = v.folder(v.rootdir, "SD_AUDIO")
        v.file(f, "SD_AUDIO.PLM", bytes(2000))
    for result, tracks in ((0, 0), (0xFFFFFFFF, 3)):
        u = unit(card(kind="sd", extra=content))
        called = []
        u.replace(0x906EA0, lambda x, *a: called.append(1) or _leave(x, result))
        status = u.select_card()
        ok &= expect(f"original mount function called (it answers {'good' if not result else 'no tracks'})", len(called) >= 1, True)
        if result:
            ok &= expect("then the MP3 files of the card are offered", u.command(9, SD), tracks)
        else:
            ok &= expect("the new code stays out", u.r8(symbol("vn")), 0)
    return ok


def exchanged():
    """An SD-Audio card is exchanged for an SDHC card while nobody looks, then released: the original code must not start the new card."""
    def content(v):
        v.file(v.folder(v.rootdir, "SD_AUDIO"), "SD_AUDIO.PLM", bytes(2000))
    u = unit(card(kind="sd", extra=content))
    called = []
    u.replace(0x906EA0, lambda x, *a: called.append(u.host.card.kind if u.host.card else None) or _leave(x, 0))
    ok = expect("status", u.select_card(), 0) & expect("mounted by the original code", called, ["sd"])
    u.host.card = card()
    u.w8(0xD8DF99, 1)                                                    # what the card detection sets when it sees a new card
    u.command(1, 0)                                                      # SC selects the CD: the card is released
    u.run(ms=300)
    ok &= expect("original mount function called with the SDHC card", "sdhc" in called, False)
    ok &= expect("status after selecting the card again", u.select_card(), 0)
    return ok & expect("tracks", u.command(9, SD), 3)


def unreadable():
    """A card that the new code cannot read: the original code gets its chance as before, but never with an SDHC card"""
    ok = True
    for kind in ("sd", "sdhc"):
        c = card(kind=kind)
        for s in (0, 8192):                                              # partition table and boot sector
            c.disk[s] = bytes(512)
        u = unit(c)
        called = []
        u.replace(0x906EA0, lambda x, *a: called.append(1) or _leave(x, 0xFFFFFFFF))
        u.command(1, SD)
        ok &= expect(f"{kind}: the card manager finishes", u.run(lambda: u.r16(0xA3DC8A) == 0, 5000), True)
        ok &= expect(f"{kind}: original mount function called", len(called) >= 1, kind == "sd")
        ok &= expect(f"{kind}: message instead of tracks", titles(u, u.command(9, SD)), ["NO FILE SYSTEM: USE SD FORMAT" if kind == "sd" else "NOT FAT32/EXFAT: FORMAT ON A PC"])
    return ok


def messages():
    """a card that does not start: the display has to say where it stopped"""
    ok = True
    for kind, host, change, want in (("sdhc", dict(hangs="silent any"), {}, "CARD ERROR 2 (55:-1 V:0 H:0)"), ("sdhc", {}, dict(ready_after=10 ** 6), "CARD ERROR 2 ("),
                                     ("sdhc", {}, dict(one_bit=None), "CARD ERROR 5 (18:-5 V:1 H:1)"), ("sd", {}, dict(one_bit=None), "CARD ERROR 5 (18:-5 V:0 H:0)")):
        c = card(kind=kind)
        for k, v in change.items():
            setattr(c, k, v)
        u = Unit(IMAGE, decoder=FastDecoder(), host=host)
        u.replace(0x906EA0, lambda x, *a: _leave(x, 0xFFFFFFFF))
        u.boot(c)
        ok &= expect(f"{kind}: status", u.select_card(30000), 0)
        n = u.command(9, SD)
        text = titles(u, n)
        ok &= expect(f"{kind}: title", (n, text[0][:len(want)] if text else ""), (1, want)) & expect("its length", u.command(0x0B, SD), 750)
        print(f"         full text: {text}")
        u.sectors.clear()
        u.command(5, SD, 700, 60)
        u.run(lambda: not busy(u), 3000)
        u.run(ms=300)
        ok &= expect("silence, the last blocks marked as behind the end", [sum(1 for s in u.sectors if s[1] >> 30 == k) for k in (0, 1)], [50, 10])
        u.host.card = None
        u.run(ms=200)
        u.host.card = card(kind="sd")
        u.run(lambda: u.command(9, SD) == 3, 4000)
        ok &= expect("the next card works", (u.command(0, SD), u.command(9, SD)), (0, 3))
    return ok


def empty():
    """Cards that can be read but have nothing to play, and cards that fail while the files are being looked for. The original shows NO SD AUDIO TRACK for all of them.
    That must stay so for small cards that are in order, because they are used for sample pads; in all other cases the title of a silent track says what is wrong.
    The original code gets its chance with small cards."""
    def pads(v):
        v.file(v.folder(v.folder(v.rootdir, "PRIVATE"), "MEIGROUP"), "PAD.SWV", bytes(3000))
        v.file(v.rootdir, "readme.txt", bytes(100))
    ok = True
    for kind, bad, want in (("sd", False, None), ("sdhc", False, "NO MP3 FILES ON THIS CARD"), ("sd", True, "READ ERROR (18:-5 V:0 H:0)"), ("sdhc", True, "READ ERROR (18:-5 V:1 H:1)")):
        v = Volume(32, 3850000 if kind == "sd" else 15000000, 8, card_sectors=3862528 if kind == "sd" else 15010000)
        pads(v)
        if bad:
            for i in range(6):
                v.file(v.folder(v.rootdir, f"Folder {i}"), "song.mp3", mp3(100))
        c = Card(kind, v.sectors, v.finish())
        if bad:                                                          # the root folder can be read, the folders in it cannot
            c.bad = {v.sector(f["cluster"]) + k for f in v.rootdir["entries"] if f["attr"] & 0x10 for k in range(8)}
        u = unit(c)
        called = []
        u.replace(0x906EA0, lambda x, *a: called.append(1) or _leave(x, 0xFFFFFFFF))
        status = u.select_card(30000)
        n = u.command(9, SD)
        ok &= expect(f"{kind}, {'folders cannot be read' if bad else 'no MP3 files'}: status, titles", (status, titles(u, n)), (0, [want] if want else []))
        ok &= expect("  original mount function called", len(called) >= 1, kind == "sd") & expect("  card never written", c.writes, 0)
        if want is None:
            ok &= expect("  albums: SC then shows NO SD AUDIO TRACK", u.command(7, SD), 0)
            continue
        ok &= expect("  length", u.command(0x0B, SD), 750)
        u.sectors.clear()
        u.command(5, SD, 0, 60)
        u.run(lambda: not busy(u), 3000)
        u.run(ms=300)
        ok &= expect("  silence without an error mark", [len(u.sectors), sum(1 for x in u.sectors if x[1] >> 31)], [60, 0])
    return ok


def old_list():
    """The folders of a card become unreadable while SC has the card for its own files. SC does not ask for the tracks again, so requests for the old ones must be answered
    with an error, not with silence. After SC has asked, the message is an ordinary track."""
    from test_files import send
    ok = True
    for kind in ("sd", "sdhc"):
        folders = []

        def extra(v):
            for i in range(6):
                folders.append(v.folder(v.rootdir, f"Folder {i}"))
                v.file(folders[-1], "song.mp3", mp3(300, 128, seed=i))
            extra.volume = v
        c = card(names=(), kind=kind, extra=extra)
        u = unit(c)
        u.replace(0x906EA0, lambda x, *a: _leave(x, 0xFFFFFFFF))
        ok &= expect(f"{kind}: status, tracks", (u.select_card(), u.command(9, SD)), (0, 6))
        send(u, 0x1B, b"\1\0")                                           # SC opens the card for its own files
        c.bad = {extra.volume.sector(f["cluster"]) + k for f in folders for k in range(64)}
        send(u, 0x1B, b"\0\0")
        u.run(lambda: u.command(0, SD) == 0, 30000)
        for track in (0, 3):
            u.sectors.clear()
            u.command(5, SD | track, 0, 60)
            u.run(lambda: not busy(u), 5000)
            u.run(ms=300)
            ok &= expect(f"  old track {track + 1}: blocks, marked as faulty", (len(u.sectors), sum(1 for x in u.sectors if x[1] >> 31)), (60, 60))
        ok &= expect("  message", titles(u, u.command(9, SD))[0][:10], "READ ERROR")
        u.sectors.clear()
        u.command(5, SD, 0, 60)
        u.run(lambda: not busy(u), 5000)
        u.run(ms=300)
        ok &= expect("  now silence without an error mark", (len(u.sectors), sum(1 for x in u.sectors if x[1] >> 31)), (60, 0))
    return ok


def _leave(u, value):
    """return from a function whose first instruction (stmdb sp!,{r4-r9,lr}) has already run"""
    t = u.tasks[2]
    sp = t.regs[14]
    regs = [u.r32(sp + 4 * i) for i in range(7)]
    t.regs[5:11] = regs[:6]
    t.regs[14] = sp + 28
    t.regs[16] = regs[6]
    return value


def symbol(name):
    import re
    for line in open(os.path.join(os.path.dirname(IMAGE), "vnext.map")):
        m = re.match(r"\s+0x([0-9a-f]+)\s+" + re.escape(name) + r"\s*$", line)
        if m:
            return int(m.group(1), 16)
    raise KeyError(name)


PARTS = dict(dead_decoder=dead_decoder, memory=memory, power_up=power_up, interrupt=interrupt, removal=removal, switching=switching, own_files=own_files, sd_audio=sd_audio,
             unreadable=unreadable, stack=stack, contact=contact, knocks=knocks, cue_points=cue_points,
             pulled_early=pulled_early, disc_question=disc_question, exchanged=exchanged, messages=messages, empty=empty, old_list=old_list)

if __name__ == "__main__":
    todo = sys.argv[1:] or list(PARTS)
    if len(todo) == 1:
        print(todo[0], flush=True)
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
