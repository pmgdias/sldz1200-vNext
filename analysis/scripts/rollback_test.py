"""Prove, in the simulator, that the stock firmware can be put back.

    python rollback_test.py [--md FILE] [--sc FILE] [--jobs N] [--full]

--md / --sc: the modified update files to come back from (default: a made-up MD image with extra code behind the stock image).
Every case starts from stock flash contents, does something to them with the original boot loaders, then installs the stock
files again and compares the application area of both flash chips byte for byte with the stock files.

Cases: a complete modified update; the power failing while the flash chips are being written, during the modified update and on the way back
(half-erased sector, half-programmed word); an application area that is blank or filled with garbage. By default the files are shortened to 192 KiB to save time; --full uses them complete.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import os
import random
import sys

import fwimage
import make_card_image
from emu_flash import SIZE
from simulate_update import POWER_OFF, Simulation

ALL = ["cue1", "cue2", "cue3", "cue4"]


def stock(full):
    d = {s: open(os.path.join(fwimage.FW_DIR, f"DZ12{s}.DAT"), "rb").read() for s in ("MD", "SC")}
    return d if full else {s: b[:0x30000] for s, b in d.items()}


def made_up(md):
    """The stock image with 40 KiB of 'new code' behind it and a few changed words in it."""
    r = random.Random(1200)
    b = bytearray(md.ljust(-len(md) % 4 + len(md), b"\xFF"))
    for a in range(0x10400, 0x18000, 0x940):
        b[a:a + 4] = r.randbytes(4)
    return bytes(b) + r.randbytes(40960)


def flash(app):
    return {s: b.ljust(SIZE, b"\xFF") for s, b in app.items()}


def update(files, start, cut=None):
    """One update with the original boot loaders. Returns (flash contents, seconds, what happened)."""
    card = make_card_image.build({f"DZ12{s}.DAT": b for s, b in files.items()})
    sim = Simulation(card, ALL, "MBM29LV160B", False, start)
    ended = sim.run(900, cut)
    hit = [m.name for m in (sim.md, sim.sc) if m.done == POWER_OFF]
    what = "finished" if ended else f"cut while writing {' and '.join(hit)}" if hit else "cut, but not while writing flash"
    return {"MD": bytes(sim.md.flash.data), "SC": bytes(sim.sc.flash.data)}, max(sim.md.clock, sim.sc.clock), what


def moments(files_start):
    """Times for power cuts during an update with these files: while MD is erased, while MD is programmed, while SC is programmed"""
    files, start = files_start
    sim = Simulation(make_card_image.build({f"DZ12{s}.DAT": b for s, b in files.items()}), ALL, "MBM29LV160B", False, start)
    sim.run(900)
    (a, b, c), (_, e, f) = sim.md.writing, sim.sc.writing
    return round((a + b) / 2, 1), round((b + c) / 2, 1), round((e + f) / 2, 1)


def case(job):
    name, full, mod, cuts = job
    st = stock(full)
    now = flash(st)
    text, real = [], True
    if name.startswith("application area"):
        junk = b"\xFF" * (SIZE - 0x10000) if "blank" in name else random.Random(7).randbytes(SIZE - 0x10000)
        now = {s: b[:0x10000] + junk for s, b in now.items()}
    else:
        now, t, what = update(mod, now, cuts[0])
        real &= cuts[0] is None or "cut while" in what
        text.append(f"modified update {what} at {t:.1f} s")
        hit = {s: now[s][0x10000:len(mod[s])] == mod[s][0x10000:] for s in now}
        text.append("installed: " + ", ".join(f"{s} {'complete' if v else 'incomplete'}" for s, v in hit.items()))
    if cuts[1] is not None:
        now, t, what = update(st, now, cuts[1])
        real &= "cut while" in what
        text.append(f"stock update {what} at {t:.1f} s")
    now, t, what = update(st, now)
    text.append(f"stock update {what} at {t:.0f} s")
    app = all(now[s][0x10000:len(st[s])] == st[s][0x10000:] for s in now)
    boot = all(now[s][:0x10000] == st[s][:0x10000] for s in now)
    left = {s: sum(1 for x in now[s][len(st[s]):] if x != 0xFF) for s in now}
    text.append(f"application {'= stock' if app else 'DIFFERS'}, boot loader {'untouched' if boot else 'CHANGED'}, "
                f"bytes left behind the stock image: MD {left['MD']}, SC {left['SC']}")
    if not real:
        text.append("this is no test: the power did not fail while a flash chip was being written")
    return name, app and boot and what == "finished" and real, text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--md")
    ap.add_argument("--sc")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 2))
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    st = stock(a.full)
    mod = {"MD": open(a.md, "rb").read() if a.md else made_up(st["MD"]), "SC": open(a.sc, "rb").read() if a.sc else st["SC"]}
    good = True
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        there, back = ex.map(moments, [(mod, flash(st)), (st, flash(mod))])
        jobs = [("complete modified update, then stock", a.full, mod, (None, None))]
        jobs += [(f"power fails at {t} s of the modified update", a.full, mod, (t, None)) for t in there]
        jobs += [(f"power fails at {t} s on the way back", a.full, mod, (None, t)) for t in back]
        jobs += [(f"application area {k}", a.full, mod, (None, None)) for k in ("blank", "filled with garbage")]
        for name, ok, text in ex.map(case, jobs):
            good &= ok
            print(f"{'PASS' if ok else 'FAIL'}  {name}")
            for t in text:
                print(f"        {t}")
    print("all cases return to stock" if good else "NOT ALL CASES RETURN TO STOCK")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
