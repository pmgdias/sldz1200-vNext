"""Sample pads, panel data and formatting: SC's file commands, given to the original and to the modified MD program, must leave exactly the same card behind.

    python test_files.py [part ...]        parts: pads format large disc_panel message exchange driver

"large" does the same with an SDHC card: the commands have to fail quickly, and nothing may be written. "exchange" and "driver" change the card at a bad moment.
"""
import struct
import sys

from fatimage import Volume
from mdsim import Unit
from sdmodel import Card
from test_card import IMAGE, SD, expect, mp3
from test_disc import STOCK
from test_events import FastDecoder, _leave

P = struct.pack


def panel_file(medium, ident, salt=0):
    """what SC writes, 224 bytes: text, checksum (0 = none), medium, number of the medium, then settings and points"""
    return b"DZ1200 PANELINFO" + P("<3I", 0, medium, ident) + bytes(i * 5 + salt & 255 for i in range(196))


def unit(path, kind):
    v = Volume(16, 1900000, 64, card_sectors=1910000) if kind == "sd" else Volume(32, 15000000, 64, card_sectors=15010000)
    v.file(v.rootdir, "a.mp3", mp3(60, 128))
    c = Card(kind, v.sectors, v.finish())
    c.writable = True
    u = Unit(path, decoder=FastDecoder())
    u.replace(0x906EA0, lambda x, *a: _leave(x, 0xFFFFFFFF))             # the original's search for SD-Audio is not part of this test
    u.boot(c)
    u.select_card()
    return u, c


def send(u, *what):
    """one file command; returns MD's answer and its first 16-bit number"""
    data = b"\x10" + b"".join(bytes([w]) if isinstance(w, int) else w for w in what)
    u.uc.mem_write(u.MSG, data)
    u.sent.clear()
    t = u.t
    u.call(0x922350, u.MSG, len(data), ms=60000)
    u.took = (u.t - t) / 1000
    r = u.sent[-1] if u.sent else b""
    return r, struct.unpack_from("<h", r, 2)[0] if len(r) >= 4 else None


def pads(u):
    """what SC sends for SD SAVE of a set and of panel data, then for loading them"""
    label = b"DZ1200 SPAD DATA" + P("<4i4I", -3, -3, 0, 5, 1, 0, 2, 1)
    sound = bytes(i * 7 & 255 for i in range(3000))
    panel = panel_file(1, 0xC00006)
    r = [send(u, 0x1B, P("<H", 1))[1], send(u, 0x07, P("<BB5s", 0, 0, b"TEST_"))[1], send(u, 0x0B, P("<BBH", 0, 0, 4))[1],
         send(u, 0x00, P("<BBHI", 0, 0, 4, 48))[1], send(u, 0x0A, P("<H", 48) + label)[1], send(u, 0x05)[1],
         send(u, 0x03, P("<HHI", 4, 0, 3000))[1], send(u, 0x0A, P("<H", 1500) + sound[:1500])[1], send(u, 0x0A, P("<H", 1500) + sound[1500:])[1], send(u, 0x05)[1],
         send(u, 0x12, P("<II", 1, 0xC00006))[1], send(u, 0x13, P("<III", 1, 0xC00006, 224))[1], send(u, 0x0A, P("<H", 224) + panel)[1], send(u, 0x05)[1],
         send(u, 0x1C)[1]]
    back = [send(u, 0x01, P("<BBH", 0, 0, 4))[1], label in send(u, 0x09, P("<H", 48))[0], send(u, 0x05)[1],
            send(u, 0x04, P("<HH", 4, 0))[1], sound[:1500] in send(u, 0x09, P("<H", 1500))[0], send(u, 0x05)[1],
            panel in send(u, 0x0E, P("<IIH", 1, 0xC00006, 224))[0], send(u, 0x1B, P("<H", 0))[1]]
    return r + back


def format_card(u):
    return [send(u, 0x1B, P("<H", 1))[1], send(u, 0x0F)[1], send(u, 0x1B, P("<H", 0))[1]]


def same(action, kind="sd"):
    result = []
    for path in (STOCK, IMAGE):
        u, c = unit(path, kind)
        before = dict(c.disk)
        answers = action(u)
        u.run(ms=1500)
        after = {s: d for s, d in c.disk.items() if any(d)}
        result.append((answers, after, u.command(9, SD)))
        print(f"         {'original' if path == STOCK else 'modified'}: {c.writes} write commands, {sum(before.get(s, bytes(512)) != d for s, d in c.disk.items())} sectors changed")
    (a, x, _), (b, y, tracks) = result
    ok = expect("answers of the modified program", b, a)
    ok &= expect("sectors that differ between the two cards", sum(x.get(s) != y.get(s) for s in set(x) | set(y)), 0)
    return ok, a, tracks


def part_pads():
    ok, answers, tracks = same(pads)
    gone = [answers.pop(i) for i in (10, 2)]                             # deleting what is not there yet
    ok &= expect("everything was saved and read back", gone == [-104, -104] and all(a is None or a is True or a >= 0 for a in answers) and answers.count(True) == 3, True)
    return ok & expect("MP3 files available again afterwards", tracks, 1)


def part_format():
    ok, answers, tracks = same(format_card)
    return ok & expect("formatted", answers[1], 0) & expect("MP3 files afterwards", tracks, 0)


def part_large():
    u, c = unit(IMAGE, "sdhc")
    slowest, answers = 0, []
    for action in (pads, format_card):
        t = u.t
        answers.append(action(u))
        slowest = max(slowest, (u.t - t) / 1000)
    ok = expect("creating a set and formatting fail", answers[0][3] < 0 and answers[1][1] < 0, True)
    print(f"         {slowest:.0f} ms for all commands of one action")
    u.run(ms=1500)
    return ok & expect("write commands", c.writes, 0) & expect("MP3 files available again afterwards", u.command(9, SD), 1)


def part_disc_panel():
    """Panel data of a disc on a card with MP3 files: saved in a session, then read as SC does it when the disc is ready, with the CD selected and without a session.
    Playing from the card has to work before and after."""
    ok = True
    panel = bytes(255 - i for i in range(224))
    for path in (STOCK, IMAGE):
        u, c = unit(path, "sd")
        answers = [send(u, 0x1B, P("<H", 1))[1], send(u, 0x13, P("<III", 0, 0x12345678, 224))[1], send(u, 0x0A, P("<H", 224) + panel)[1], send(u, 0x05)[1],
                   send(u, 0x1B, P("<H", 0))[1]]
        u.run(ms=300)
        u.command(1, 0)
        u.run(ms=300)
        answers.append(panel in send(u, 0x0E, P("<IIH", 0, 0x12345678, 224))[0])
        ok &= expect(f"{'original' if path == STOCK else 'modified'}: saved and read back", answers, [None, 0, 224, 0, None, True])
    ok &= expect("status after selecting the card", u.select_card(), 0) & expect("tracks", u.command(9, SD), 1)
    u.sectors.clear()
    u.command(5, SD, 0, 60)
    u.run(lambda: not u.r8(0xD82324), 3000)
    u.run(ms=300)
    return ok & expect("plays", len(u.sectors) >= 60, True)


def part_message():
    """A card that shows a message has an identity for SC, 0040000A, and SC offers to save panel data for it. It deletes the panel file of the card first, but that may
    belong to music that is only unreadable for the moment. So MD refuses both. The panel data of other cards, and of a disc with the same number, are saved as before."""
    ok = True
    panel = panel_file(1, 0xC00006, 0x55)
    for path in (STOCK, IMAGE):
        u, c = unit(path, "sd")
        send(u, 0x1B, P("<H", 1))
        saved = [send(u, 0x13, P("<III", 1, 0xC00006, 224))[1], send(u, 0x0A, P("<H", 224) + panel)[1], send(u, 0x05)[1], send(u, 0x1C)[1]]
        ok &= expect(f"{'original' if path == STOCK else 'modified'}: panel data of an ordinary card", saved, [0, 224, 0, 224])
        before = c.writes
        refused = [send(u, 0x12, P("<II", 1, 0x40000A))[1], send(u, 0x13, P("<III", 1, 0x40000A, 224))[1]]
        if path == IMAGE:
            ok &= expect("  delete and create for a message: NO DATA", refused, [-20, -20]) & expect("  write commands", c.writes - before, 0)
            ok &= expect("  the panel data are still there", panel in send(u, 0x0E, P("<IIH", 1, 0xC00006, 224))[0], True)
        else:
            print(f"         the original answers {refused} and writes {c.writes - before} times")
        send(u, 0x05)
        ok &= expect("  a disc with this number", [send(u, 0x13, P("<III", 0, 0x40000A, 224))[1], send(u, 0x0A, P("<H", 224) + panel)[1], send(u, 0x05)[1]], [0, 224, 0])
        send(u, 0x1B, P("<H", 0))
    return ok


def part_old_panel():
    """The panel file of the card belongs to songs that have been changed on a PC since (B2). The original hands it out all the same; then SC uses neither the file nor its own
    cue points. Now the answer is "there is none", also for a file that is not a panel file. The file itself stays, and new panel data replace it."""
    ok = True
    old, new = panel_file(1, 0xC00006), panel_file(1, 0x1000123, 3)
    for path in (STOCK, IMAGE):
        u, c = unit(path, "sd")

        def save(ident, data):
            return [send(u, 0x13, P("<III", 1, ident, 224))[1], send(u, 0x0A, P("<H", 224) + data)[1], send(u, 0x05)[1], send(u, 0x1C)[1]]

        def load(ident, medium=1):
            answer, n = send(u, 0x0E, P("<IIH", medium, ident, 224))
            return n, answer[4:228] if n and n > 0 else b""
        send(u, 0x1B, P("<H", 1))
        ok &= expect(f"{'original' if path == STOCK else 'modified'}: saved", save(0xC00006, old), [0, 224, 0, 224])
        ok &= expect("  asked for by the same songs", load(0xC00006), (224, old))
        before = c.writes
        ok &= expect("  asked for by other songs", load(0x1000123), (224, old) if path == STOCK else (-104, b""))
        ok &= expect("  nothing is written for that", c.writes - before, 0)
        if path == IMAGE:
            ok &= expect("  the file is still there for the songs it belongs to", load(0xC00006), (224, old))
            send(u, 0x12, P("<II", 1, 0x1000123))
            ok &= expect("  saving for the new songs", save(0x1000123, new), [0, 224, 0, 224]) & expect("  and loading", load(0x1000123), (224, new))
            for what, data in (("a disc", panel_file(0, 0x1000123)), ("something else", bytes(range(224)))):
                send(u, 0x12, P("<II", 1, 0x1000123))
                ok &= expect(f"  a file that belongs to {what}", (save(0x1000123, data), load(0x1000123)), ([0, 224, 0, 224], (-104, b"")))
            ok &= expect("  panel data of a disc", [send(u, 0x13, P("<III", 0, 0x55, 224))[1], send(u, 0x0A, P("<H", 224) + old)[1], send(u, 0x05)[1], load(0x55, 0)], [0, 224, 0, (224, old)])
        send(u, 0x1B, P("<H", 0))
    return ok


def part_exchange():
    """The card is changed between two writes: nothing of the second one may get to the new card."""
    ok = True
    for path in (STOCK, IMAGE):
        u, first = unit(path, "sd")
        send(u, 0x1B, P("<H", 1))
        send(u, 0x07, P("<BB5s", 0, 0, b"TEST_"))
        ok &= expect("a set is being written", send(u, 0x00, P("<BBHI", 0, 0, 4, 48))[1], 0)
        _, second = unit(path, "sd")
        second.reset()                                                   # as it comes out of the box
        u.host.card = None
        u.run(ms=300)
        u.host.card = second
        second.writes = 0
        u.run(ms=1200)                                                   # long enough for the new card to be noticed and mounted
        answers = [send(u, 0x0A, P("<H", 2000) + bytes(2000))[1] for _ in range(3)] + [send(u, 0x05)[1]]
        print(f"         {'original' if path == STOCK else 'modified'}: answers {answers}")
        ok &= expect("write commands to the second card", second.writes, 0)
    return ok


def part_driver():
    """The same one level lower: a write request to the card driver after an exchange, before anything has been read from the new card. The new code may already have
    started that card, so the request must be refused. (The original waits several seconds for the card and then fails.)"""
    u, first = unit(IMAGE, "sd")

    def request(code):
        u.uc.mem_write(0x10D0000, P("<HHIHHI", code, 0, 5000, 8, 0, 0x10E0000))
        return u.call(0x92A9C4, 0x10D0000)
    u.uc.mem_write(0x10E0000, b"\x5A" * 4096)
    ok = expect("start and write", (request(0), request(4), first.writes > 0), (0, 0, True))
    _, second = unit(IMAGE, "sd")
    second.reset()
    second.writes = 0
    u.host.card = None
    u.run(ms=300)
    u.host.card = second
    u.run(ms=300)
    return ok & expect("write after the exchange fails", request(4), 4) & expect("write commands to the second card", second.writes, 0)


PARTS = {"pads": part_pads, "format": part_format, "large": part_large, "disc_panel": part_disc_panel, "message": part_message, "old_panel": part_old_panel, "exchange": part_exchange, "driver": part_driver}

if __name__ == "__main__":
    good = all([PARTS[p]() for p in sys.argv[1:] or PARTS])
    print("  passed" if good else "  FAILED")
    sys.exit(0 if good else 1)
