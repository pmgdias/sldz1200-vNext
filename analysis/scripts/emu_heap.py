"""Does the original SC program use the memory that the new code takes: the heap beyond its first 32 KB, and internal RAM from 4000 to 7bff? (F37 in docs/backlog.md)

    python emu_heap.py [--new DZ12SC.DAT] [scenario ...]        needs the packages unicorn and pillow

Runs the complete program (../emulators/sc_unit.py) through 36 scenarios: playing, discs, effects, recording, saving and loading pads, menus, service pages, random keys. Each
one runs twice: as delivered (A), and with the start value 00008000 at flash 001107ac and rubbish in both places (B). Reported are all accesses to them, and differences
between the two runs: pictures, properties, EEPROM, files on the card, timing, code that ran. With --new the modified firmware runs once, as it is (N); there, accesses count only if
they come from original code.
Results are kept in ../out/heap, so parts can be run one after the other: --report shows everything that is there, and which functions never ran; --way B repeats only one of the two. All scenarios take about three minutes with 14 processors.
"""
import argparse
import csv
import glob
import hashlib
import os
import pickle
import random
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "emulators"))
from unicorn.arm_const import UC_ARM_REG_R0  # noqa: E402

from sc_unit import HEAP, IRAM, JUNK, KEYS, MD, SDRAM, TOP, Medium, Unit, name  # noqa: E402

STOCK, OUT = os.path.join(HERE, "..", "..", "firmware", "DZ12SC.DAT"), os.path.join(HERE, "..", "out", "heap")
SMALL = 0x8000                                                # the heap in mod/hooks.py
NEW = 0x2811E0, 0x300000                                      # flash with the new code; the rest of it runs in IRAM


def songs(n=12, a=1): return [[(75 * (40 + 13 * i % 200), f"ARTIST {i} - A SONG WITH A LONG NAME {i}"[:32]) for i in range(n)] for _ in range(a)]
card = lambda n=12, a=1: Medium("sd", songs(n, a))
disc = lambda n=9: Medium("cd", [[(75 * 180 + 7 * i, None) for i in range(n)]])
mp3d = lambda: Medium("mp3", songs(8, 3))

class Run:
    def __init__(self, path, heap, poison, md=None, boot=11500, **k):
        self.u = Unit(path, md or MD(disc=disc(), card=card()), heap=heap, poison=poison, **{"switches": {"SELECT": 0}, **k})
        self.marks = []
        self.u.run(boot); self.mark("start")
    def mark(self, label):
        u = self.u
        self.marks.append((label, u.picture(), hashlib.sha256(u.r(0x18C514C, 0x2000)).hexdigest()[:12]))
    def do(self, *keys, after=250):
        for k in keys: self.u.press(k, after=after)
        self.mark(" ".join(keys))
    def wait(self, ms): self.u.run(ms); self.mark(f"{ms} ms")
    def record(self, pad, ms):
        u = self.u
        u.key("REC"); u.run(120); u.press(pad, 60, 0); u.run(ms); u.press(pad, 60, 60); u.key("REC", 0); u.run(400); self.mark(f"record {pad}")

def play(r):
    u = r.u; r.do("PLAY"); r.wait(2500); r.do("C1", "C2"); r.do("MEMORY", "C3"); r.do("LOOP_IN"); r.wait(900); r.do("LOOP_OUT"); r.wait(1800); r.do("RELOOP", "RELOOP", "TRIM_P", "TRIM_M")
    for v in (300, 800, -800, 0): u.tempo(v); r.wait(400)
    for v in (2, 3, 0, 1): u.switch("RANGE", v)
    u.switch("LOCK", 1); u.tempo(700); r.wait(700); u.switch("RESET", 1); r.wait(200); u.switch("RESET", 0); u.switch("LOCK", 0)
    u.switch("REVERSE", 0); r.wait(1200); u.switch("REVERSE", 1)
    for v in (600, -900, 40, 474): u.wheel = v; r.wait(500)
    u.wheel = None; u.switch("WHEEL", 0); r.wait(400); u.switch("WHEEL", 1)
    r.do("R_OUT", "R_OUT", "L_OUT", "REMAIN", "BANK_P", "MEMORY", "BANK_M", "INSTANT", "C1", "C2"); u.key("R_IN"); r.wait(1500); u.key("R_IN", 0)
    u.key("REMAIN"); r.wait(2500); u.key("REMAIN", 0); r.do("CUE", "PLAY", "PLAY", "CUE")
def discs(r):
    u = r.u; u.switch("SELECT", 1); r.wait(4000); r.do("PLAY"); r.wait(3000); r.do("R_OUT", "C1", "LOOP_IN"); r.wait(800); r.do("LOOP_OUT"); r.wait(1500); r.do("PLAY"); r.wait(500); r.do("EJECT"); r.wait(4000)
    u.md.disc = mp3d(); u.md.mount[0] = 3; r.wait(6000); r.do("PLAY"); r.wait(3000); r.do("BANK_P", "R_OUT", "L_OUT", "R_OUT", "PLAY"); u.switch("SELECT", 0); r.wait(4000); u.switch("SELECT", 1); r.wait(4000)
def fx(r):
    u = r.u; r.do("PLAY"); r.wait(800)
    for k in ("VINYL", "FX"):
        r.do(k)
        for _ in range(9): r.do("TYPE_P", after=150)
        r.do("TRIM_P", "TRIM_M", "R_IN", "L_IN", "L_OUT", "R_OUT"); u.key("TYPE_M"); r.wait(1800); u.key("TYPE_M", 0); r.do(k)
    u.key("TYPE_P"); r.wait(800); u.key("TYPE_P", 0)
def pads(r):
    u = r.u; r.do("PLAY"); u.run(500)
    for i, p in enumerate(("S1", "S2", "S3", "S4")): r.record(p, 900 + 500 * i)
    r.do("S1", "S2", "S3", "S4"); r.record("S2", 3300); r.record("S3", 400); r.record("S1", 2600); r.do("EDIT"); r.wait(500)
    for k in ("S1", "S2", "S3"):
        r.do(k, "TRIM_P", "TRIM_P", "TRIM_M", "R_IN", "L_IN", "R_OUT", "L_OUT", "INSTANT", "BANK_P", "BANK_M"); r.do("MEMORY"); u.run(600)
    r.do("EDIT"); r.wait(800); r.do("S1", "S2", "S3"); u.key("S4"); r.wait(2500); u.key("S4", 0); u.key("REC"); r.do("C1", "C2"); u.key("REC", 0)
def padsfull(r):
    u = r.u; r.do("PLAY"); u.run(300); r.record("S1", 9000); r.record("S2", 12000); r.record("S3", 14500); r.record("S4", 1500); r.record("S1", 1200); r.record("S2", 13000); r.do("S1", "S3")
def saveload(r):
    u = r.u; r.do("PLAY"); u.run(300)
    for i, p in enumerate(("S1", "S2", "S3", "S4")): r.record(p, 500 + 350 * i)
    was = [u.r(u.r32(0x12EAB0C + 28 * i), u.r32(0x12EAB10 + 28 * i)) for i in range(4)]
    r.do("PLAY"); u.run(300); r.do("SAVE"); r.wait(900); r.do("EXECUTE"); r.wait(3500)                                   # panel data
    r.do("SAVE"); r.wait(900); r.do("PADS_PANEL"); r.wait(500); r.do("EXECUTE"); r.wait(9000)
    r.do("SAVE"); r.wait(900); r.do("BANK_P"); r.do("R_IN"); r.wait(600); r.do("R_IN", "R_OUT", "L_IN", "R_OUT", "R_IN"); r.do("EXECUTE"); r.wait(9000)
    sets = sorted(k for k in u.files.data if k[0] in ("set", "pad", "panel"))
    r.do("LOAD"); r.wait(1500); r.do("BANK_P", "BANK_M"); r.do("EXECUTE"); r.wait(9000)
    now = [u.r(u.r32(0x12EAB0C + 28 * i), u.r32(0x12EAB10 + 28 * i)) for i in range(4)]
    r.result = {"files on the card": [f"{k[0]} {k[1:]}: {len(u.files.data[k])}" for k in sets], "length of the pads": [len(x) for x in was], "pads the same after loading": was == now and all(was)}
    r.do("SAVE"); r.wait(900); r.do("PADS_PANEL"); r.wait(300); r.do("PADS_PANEL"); r.wait(300); r.do("EXECUTE"); r.wait(700); r.do("R_IN"); r.wait(600); r.do("L_IN"); r.wait(600); r.do("EXECUTE"); r.wait(3000)
def cardops(r):
    u = r.u; r.do("SAVE"); r.wait(900); r.do("EXECUTE"); r.wait(3000); r.do("SAVE"); r.wait(900); r.do("L_IN"); r.wait(2500); r.do("SAVE"); r.wait(900); u.switch("LID", 1); r.wait(3000); u.switch("LID", 0); r.wait(3000)
    u.key("SAVE"); r.wait(5600); u.key("SAVE", 0); r.wait(500); r.do("EXECUTE"); r.wait(4000); r.do("LOAD"); r.wait(1200); r.do("EXECUTE"); r.wait(3000)
    u.md.card = None; r.wait(4000); r.do("SAVE"); r.wait(3000); r.do("LOAD"); r.wait(3000); u.md.card = card(5); u.md.mount[1] = 2; r.wait(6000)
def menus(r):
    u = r.u
    for a in range(4):
        u.key("ANGLE"); r.wait(2300); u.key("ANGLE", 0); r.wait(200); r.do("L_OUT", "R_IN", "L_IN", "R_OUT", "R_IN", "L_IN"); u.key("R_IN"); r.wait(1700); u.key("R_IN", 0); r.wait(5200); r.do("ANGLE"); r.wait(300)
    u.key("C1"); u.key("C2"); u.key("C3"); u.key("C4"); r.wait(3000)
    for k in ("C1", "C2", "C3", "C4"): u.key(k, 0)
    u.key("MEMORY"); u.key("CUE"); r.wait(3000); u.key("MEMORY", 0); u.key("CUE", 0); r.wait(500); u.key("INSTANT"); r.wait(3000); u.key("INSTANT", 0); r.do("EXECUTE", "R_IN", "L_IN"); r.wait(3000)
def service(r):
    u = r.u
    for i in range(16):
        r.do("EXECUTE"); r.wait(900); r.do("R_IN", "PLAY", after=120); r.wait(1200); r.do("R_OUT", after=120); r.wait(500)
def service_keys(r):
    """switch and lamp test: every control once"""
    u = r.u
    for i in range(8):
        for k in KEYS:
            if k in ("SELECT", "REVERSE", "WHEEL", "LOCK", "RESET", "LID"): u.switch(k, 1 - u.switches[k], 30); u.switch(k, 1 - u.switches[k], 30)
            elif k not in ("EXECUTE", "R_OUT", "L_OUT"): u.press(k, 30, 30)
        r.mark(f"round {i}"); r.do("R_OUT"); r.wait(300)
def init(r): r.wait(4000)
def cogging(r): r.do("PLAY"); r.u.wheel = 300; r.wait(3000); r.do("PLAY", "EXECUTE"); r.wait(1000)
def fuzz(r, seed):
    u, g = r.u, random.Random(seed); keys = [k for k in KEYS if k not in ("RANGE",)]
    down = set()
    for i in range(130):
        x = g.random()
        if x < .08: u.tempo(g.randrange(-1600, 1600))
        elif x < .14: u.wheel = g.choice([None, None, 474, g.randrange(-2000, 2000)])
        elif x < .17: u.switch("RANGE", g.randrange(4), 20)
        elif x < .19 and "EJECT" in down: u.md.disc = g.choice([disc(g.randrange(1, 40)), mp3d(), None]); u.md.mount[0] = 2
        else:
            k = g.choice(keys)
            if k in ("SELECT", "REVERSE", "WHEEL", "LOCK", "RESET", "LID"): u.switch(k, 1 - u.switches[k], 20)
            elif k in down: down.discard(k); u.key(k, 0)
            else: u.key(k); (down.add(k) if g.random() < .25 else (u.run(g.choice([30, 60, 150])), u.key(k, 0)))
        u.run(g.choice([20, 60, 120, 250, 500]))
        if i % 26 == 0: r.mark(f"step {i}")

def erase(r):
    u = r.u; r.do("PLAY"); u.run(500); r.record("S1", 1200); r.record("S2", 700); r.record("S3", 1500); r.do("C1", "C2", "LOOP_IN"); u.run(600); r.do("LOOP_OUT"); u.run(300); r.do("LOOP_IN")
    for k, answer in (("S1", "L_IN"), ("S3", "R_IN"), ("S2", "L_IN"), ("C1", "L_IN"), ("LOOP_IN", "L_IN"), ("C2", "REC")):
        u.key(k); r.wait(2400); u.key(k, 0); r.wait(200); r.do(answer); r.wait(2300)
    r.record("S4", 900); r.do("S3", "S4")
def service2(r):
    u = r.u; r.do("R_OUT", "R_OUT", "R_OUT", after=500); r.do("EXECUTE", after=500)
    for k in KEYS:
        if k in ("SELECT", "REVERSE", "WHEEL", "LOCK", "RESET", "LID"): u.switch(k, 1 - u.switches[k], 60); u.switch(k, 1 - u.switches[k], 60)
        elif k == "RANGE": [u.switch(k, v, 60) for v in (2, 3, 0, 1)]
        else: u.press(k, 60, 60)
    for v in (-1600, -800, 0, 800, 1600, 0): u.tempo(v); u.run(100)
    u.pins = u.pins[0] ^ 2, u.pins[1]; u.run(300); u.pins = u.pins[0] ^ 2, u.pins[1]; u.run(300); r.mark("P4 done"); r.wait(1500)
    for page in range(5):
        r.do("R_OUT"); r.wait(500); r.do("R_IN"); r.wait(2500); r.do("EXECUTE", "PLAY", "L_IN"); r.wait(2500); r.do("PLAY"); r.wait(1000)
def newfw(r):
    u = r.u; r.do("PLAY"); r.wait(1000); r.do("EXECUTE"); r.wait(1500)
    for k in ("R_IN", "R_IN", "L_IN", "R_OUT", "L_OUT", "ANGLE", "ANGLE", "ANGLE", "ANGLE"): r.do(k); r.wait(300)
    u.key("R_IN"); r.wait(1800); u.key("R_IN", 0); r.do("EXECUTE"); r.wait(3000); r.do("TYPE_P"); u.key("TYPE_M"); r.wait(700); u.key("TYPE_M", 0)
    u.key("EXECUTE"); r.wait(3000); u.key("EXECUTE", 0); r.wait(2500); r.do("R_IN", "L_IN", "R_OUT", "L_OUT", "EXECUTE"); r.wait(1500)
    u.key("ANGLE"); r.wait(2300); u.key("ANGLE", 0); r.wait(300)
    for k in ("R_OUT", "R_IN", "R_OUT", "R_IN", "L_IN", "R_OUT", "R_IN", "R_OUT", "L_OUT", "R_IN"): r.do(k)
    r.wait(5500); u.key("TYPE_P"); r.wait(900); u.key("TYPE_P", 0); r.do("PLAY"); r.wait(1000)
def full_table():
    """an EEPROM with 50 media, made from the entry that the program writes for one card"""
    u = Unit(STOCK, MD(card=card()), switches={"SELECT": 0}); u.run(11500); u.press("C1"); u.run(1500)
    m = bytearray(u.eeprom.mem)
    for i in range(50):
        m[8 + i] = i; struct.pack_into("<HI", m, 0x3A + 6 * i, struct.unpack_from("<H", m, 0x3A)[0], 0x01000100 + i); m[0x166 + 0x9C * i:0x166 + 0x9C * (i + 1)] = m[0x166:0x166 + 0x9C]
    return bytes(m)
def media(r):
    u = r.u
    for i in range(7):
        u.md.card = Medium("sd", [[(75 * (90 + i), f"CARD {i}")] * (i + 1)]); u.md.mount[1] = 2; u.switch("LID", 1, 500); u.switch("LID", 0, 4500); r.do("C1", "MEMORY", "C2"); u.run(400)
    r.result["media with cue points in the EEPROM"] = len({bytes(u.eeprom.mem[0x3C + 6 * i:0x40 + 6 * i]) for i in range(50)})
def panelfile(r):
    u = r.u; r.do("PLAY"); r.wait(900); r.do("C1"); r.wait(700); r.do("C2", "LOOP_IN"); r.wait(900); r.do("LOOP_OUT", "MEMORY", "C1", "PLAY"); r.do("SAVE"); r.wait(900); r.do("EXECUTE"); r.wait(3500)
    keep = u.md.card; u.md.card = None; u.switch("LID", 1, 2500); u.md.card = keep; u.md.mount[1] = 2; u.switch("LID", 0, 6500); r.mark("again"); r.do("C1"); r.wait(900); r.do("C2"); r.wait(900); r.do("RELOOP"); r.wait(1500)
    u.pins = u.pins[0] ^ 2, u.pins[1]; r.wait(2500); u.pins = u.pins[0] ^ 2, u.pins[1]; r.wait(3500)                      # rear switch: CD PLAYER and back
    r.do("SAVE"); r.wait(900); r.do("PADS_PANEL"); [r.do("BANK_P", after=100) for _ in range(7)]; [r.do("BANK_M", after=100) for _ in range(9)]; u.key("BANK_P"); r.wait(6000); u.key("BANK_P", 0); r.do("SAVE")
def silent(r):
    u = r.u; real = u.request; r.do("PLAY"); r.wait(1500)
    u.request = lambda p: None
    r.wait(5000); r.do("R_OUT"); r.wait(5000); u.request = real; r.wait(5000); r.do("PLAY"); r.wait(2000)
    n = [0]
    def some(p):
        n[0] += 1
        if n[0] % 3: real(p)
    u.request = some; r.do("R_OUT", "R_OUT", "L_OUT"); r.wait(5000); r.do("SAVE"); r.wait(6000); r.do("EXECUTE"); r.wait(5000); u.request = real; r.wait(3000)
def cdtest(r):
    for i in range(3):
        r.wait(2500)
        for k in ("L_IN", "R_IN", "PLAY", "L_OUT", "R_OUT", "EXECUTE"): r.do(k); r.wait(700)
def padmodes(r):
    u = r.u; r.do("PLAY"); u.run(300); r.record("S1", 700); r.record("S2", 900); r.do("EDIT"); r.wait(300); r.do("S1")
    for k in ("INSTANT", "INSTANT", "RELOOP", "LOOP_IN", "LOOP_OUT", "REMAIN", "R_IN", "L_IN", "BANK_P", "BANK_M", "TYPE_P", "TYPE_M"): r.do(k)
    r.do("MEMORY"); r.wait(2300); r.do("EDIT"); r.wait(300); r.do("S2", "INSTANT", "S2"); r.do("L_IN"); r.wait(300); r.do("MEMORY"); r.wait(2300); r.do("EDIT"); r.wait(2300); r.do("S1"); r.wait(1500); r.do("S1", "S2"); r.wait(1500); r.do("S2")
    u.key("INSTANT"); r.do("S1", "S2", "S1"); u.key("INSTANT", 0); r.wait(2500); r.do("S1"); r.wait(1500); r.do("S1")
S = {"media": (media, dict(eeprom=0)), "panelfile": (panelfile, {}), "silent": (silent, {}), "cdtest": (cdtest, dict(held=["EXECUTE", "C3"], switches={"SELECT": 1})), "padmodes": (padmodes, {}), "newfw": (newfw, {}), "erase": (erase, {}), "service2": (service2, dict(held=["EXECUTE", "S3"], boot=8500)), "play": (play, {}), "discs": (discs, {}), "fx": (fx, {}), "pads": (pads, {}), "padsfull": (padsfull, {}), "saveload": (saveload, {}), "cardops": (cardops, {}), "menus": (menus, {}),
     "service": (service, dict(held=["EXECUTE", "S3"])), "service_keys": (service_keys, dict(held=["EXECUTE", "S3"])), "jitter": (service, dict(held=["EXECUTE", "C3"])), "cogging": (cogging, dict(held=["EXECUTE", "C2"])),
     "init": (init, dict(held=["S1", "S4"])), "cdplayer": (discs, dict(cd_player=True)), "nomedia": (cardops, dict(nomedia=True))}
for n in range(12): S[f"fuzz{n}"] = (lambda r, n=n: fuzz(r, n), {})
S["fuzzservice"] = (lambda r: fuzz(r, 99), dict(held=["EXECUTE", "S3"]))


def one(job):
    scenario, way, new = job
    (f, k), t = S[scenario], time.time()
    k = dict(k)
    if k.pop("nomedia", None):
        k["md"] = MD()
    if k.get("eeprom") == 0:
        k["eeprom"] = full_table()
    path, small = new if way == "N" else STOCK, way == "B"
    r, err = Run.__new__(Run), None
    r.result = {}
    try:
        r.__init__(path, SMALL if small else None, small, **k)
        f(r)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    u = r.u
    digest = lambda b: hashlib.sha256(b).hexdigest()
    x = dict(job=(scenario, way), hits=u.hits, area=u.dsp_area, sec=time.time() - t, junk=not small or all(u.r(a, b - a) == JUNK * ((b - a) // 4) for a, b in ((u.keep, TOP), IRAM)),
             same=dict(pictures=r.marks, time=u.ms, frames=u.frames, code=u.seen, eeprom=digest(u.eeprom.mem), card=u.files.log, error=err, result=r.result,
                       files=digest(repr(sorted((str(k), bytes(v)) for k, v in u.files.data.items())).encode())))
    with open(os.path.join(OUT, f"{scenario}_{way}.pkl"), "wb") as h:
        pickle.dump(x, h)
    return x


def line(x):
    """one line for a run; True if it is good"""
    s, new = x["same"], lambda k: x["job"][1] == "N" and isinstance(k[2], int) and (NEW[0] <= k[2] < NEW[1] or IRAM[0] <= k[2] < IRAM[1])
    inside = lambda v: HEAP <= v[1] and v[2] < HEAP + SMALL
    far = {k: v for k, v in x["hits"].items() if not inside(v) and not new(k)}
    used = max((v[2] for k, v in x["hits"].items() if inside(v)), default=HEAP - 1) + 1 - HEAP
    own = sum(v[0] for k, v in x["hits"].items() if new(k))
    good = not far and x["junk"] and not s["error"] and s["result"].get("pads the same after loading", True)
    print(f"{'ok  ' if good else 'FAIL'} {x['job'][0]:13}{x['job'][1]} {s['time'] / 1000:5.0f} s, {len({p[1] for p in s['pictures']}):2} different pictures, {len(far)} places in the original reach the new memory, "
          f"{used} bytes of the heap used{f', new code: {own} accesses' if own else ''}  ({x['sec']:.0f} s){'  ' + s['error'] if s['error'] else ''}", flush=True)
    for (zone, kind, pc), (n, lo, hi, ms) in list(far.items())[:5]:
        print(f"       {zone}: {kind} at {pc:08x} ({name(pc)}), {n} x {lo:08x}-{hi:08x}, first after {ms:.0f} ms")
    return good


def compare(runs):
    good = True
    pairs = [n for n, way in sorted(runs) if way == "A" and (n, "B") in runs]
    for n in pairs:
        differ = [k for k, v in runs[n, "A"]["same"].items() if v != runs[n, "B"]["same"][k]]
        good &= not differ
        if differ:
            print(f"FAIL {n}: A and B differ in {', '.join(differ)}")
    if pairs:
        print(f"{len(pairs)} scenarios run both ways:", "no difference" if good else "THEY DIFFER")
    return good


def control():
    """the watch has to notice accesses of the ARM, the DMA controller and the DSP, and the smaller heap has to be in use"""
    u = Unit(STOCK, heap=SMALL, poison=True)
    u.run(3000)
    size = u.r32(0x18CCB14), u.r32(0x18CCB48)                  # _memory_size; the free block behind the four bytes of the EEPROM self-test
    clean = all(k[0] == "heap" for k in u.hits)
    u.w(0x7F00, struct.pack("<3I", 0xE5901000, 0xE5801000, 0xE1A00000))
    u.uc.reg_write(UC_ARM_REG_R0, 0x18F0000)
    u.uc.emu_start(0x7F00, 0x7F08)                             # ldr r1, [r0]; str r1, [r0]
    for o, v in ((0xA38, 0x90), (0xA3A, 0), (0xA3C, 0xFF), (0xA3E, 0), (0xA40, 64), (0xA44, 1)):
        u.per_write(u.uc, o, 2, v, None)
    u.dsp_write(0x18E0000, bytes(8), "control")
    n = sum(k[0] != "heap" for k in u.hits)
    good = clean and n == 4 and size == (SMALL, SMALL - 12)
    print(f"{'ok  ' if good else 'FAIL'} control: {n} of 4 deliberate accesses noticed; heap {size[0]:x}, free {size[1]:x}")
    return good


def coverage(runs):
    with open(os.path.join(HERE, "..", "symbols", "sc_app.csv"), encoding="utf8") as f:
        rows = [(int(r["address"], 16), r) for r in csv.DictReader(f) if "func" in r.values()]
    rows = sorted((a, r) for a, r in rows if 0x320 <= a < 0x3F28 or SDRAM <= a < 0x944770)
    code = sorted({a & ~1 for (_, way), x in runs.items() if way in "AB" for a, _ in x["same"]["code"]})
    ran, i = set(), -1
    for a in code:
        while i + 1 < len(rows) and rows[i + 1][0] <= a:
            i += 1
        if i >= 0:
            ran.add(rows[i][0])
    print(f"{len(ran)} of {len(rows)} functions of the original ran. Not:", " ".join(r["name"] for a, r in rows if a not in ran))
    area = {}
    for x in runs.values():
        for k, (lo, hi) in x["area"].items():
            e = area.setdefault(k, [lo, hi])
            e[0], e[1] = min(e[0], lo), max(e[1], hi)
    for k, (lo, hi) in sorted(area.items()):
        print(f"  {k:26} {lo:08x}-{hi - 1:08x}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--new", help="modified DZ12SC.DAT")
    p.add_argument("--report", action="store_true")
    p.add_argument("--way", choices="AB")
    p.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    p.add_argument("scenario", nargs="*")
    a = p.parse_args()
    os.makedirs(OUT, exist_ok=True)
    good = True
    if a.report:
        runs = {}
        for f in glob.glob(os.path.join(OUT, "*.pkl")):
            with open(f, "rb") as h:
                x = pickle.load(h)
            runs[x["job"]] = x
        for k in sorted(runs):
            good &= line(runs[k])
        good &= control()
        coverage(runs)
    else:
        jobs = [(n, way, a.new) for n in a.scenario or S for way in ("N" if a.new else a.way or "AB")]
        runs = {}
        with ProcessPoolExecutor(min(a.jobs, len(jobs))) as pool:
            for f in as_completed([pool.submit(one, j) for j in jobs]):
                x = f.result()
                runs[x["job"]] = x
                good &= line(x)
    return 0 if compare(runs) & good else 1


if __name__ == "__main__":
    sys.exit(main())
