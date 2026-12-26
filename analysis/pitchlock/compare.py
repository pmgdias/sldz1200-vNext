"""Compares ways of doing pitch lock by what they do to kick drums. See docs/pitch-lock.md.

    python compare.py               the table of docs/pitch-lock.md, about a minute
    python compare.py --dsp         runs the DSP program of the unit in the emulator: is the model of the original right, and does the patch for C and D work?

The test songs are synthetic, so it is known where every sound belongs. The splices are chosen with the complete song and then done to the kick drum alone, which is compared
with the untouched kick.
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from pitchlock import FS, TABLE, Song, matched, moments, original, play

# kick drum, pattern, beats per minute, tempo in %. The numbers in matched() were chosen with the first group only
CASES = {"chosen with these": [("909", "4x4", 125, 6), ("909", "4x4", 121, -6), ("909", "4x4", 128, 3), ("808", "4x4", 125, 6), ("808", "4x4", 122, -5), ("hard", "4x4", 135, 6),
                               ("hard", "4x4", 140, -6), ("909", "break", 174, 4), ("909", "break", 170, -4)],
         "not used before": [("909", "4x4", 118, 2), ("909", "4x4", 132, 8), ("hard", "4x4", 138, -8), ("909", "4x4", 126, -1.5), ("808", "4x4", 118, -3), ("hard", "4x4", 150, 4),
                             ("hard", "break", 165, 6), ("909", "break", 100, -5)],
         "+16 and -16 %": [("909", "4x4", 125, 16), ("909", "4x4", 125, -16)]}


# ---------------------------------------------------------------- test songs

def shape(n, attack, release):
    e = np.ones(n)
    a, r = min(attack, n // 2), min(release, n // 2)
    e[:a], e[n - r:] = np.linspace(0, 1, a), np.linspace(1, 0, r)
    return e


def lowpass(x, fc):
    n = 2 * len(x)
    return np.fft.irfft(np.fft.rfft(x, n) / (1 + (np.fft.rfftfreq(n, 1 / FS) / fc) ** 4), n)[:len(x)]


def saw(f, n, phase=0.):
    t = np.arange(n) / FS
    return .6 * sum(np.sin(2 * np.pi * (k * f * t + k * phase)) / k for k in range(1, int(6000 // f) + 1))


def noise(seed, n, level):
    return np.random.default_rng(seed).normal(0, level, n)


def hat(seed, decay):
    n = int(.12 * FS)
    y = noise(seed, n, .5)
    return (y - lowpass(y, 7000)) * np.exp(-np.arange(n) / FS / decay) * shape(n, 5, 200)


def clap(seed):
    n = int(.18 * FS)
    y = noise(seed, n, .6)
    return lowpass(y - lowpass(y, 900), 5000) * np.exp(-np.arange(n) / FS / .05) * shape(n, 10, 300)


def voice(f0, n, seed):
    f = f0 * (1 + .012 * np.sin(2 * np.pi * 5.3 * np.arange(n) / FS + seed))
    phase, y = np.cumsum(f) / FS, np.zeros(n)
    for k in range(1, 28):
        y += (.03 + sum(a * np.exp(-((k * f0 - c) / w) ** 2) for c, w, a in ((650, 160, 1), (1150, 200, .6), (2600, 300, .25)))) * np.sin(2 * np.pi * k * phase)
    return y * shape(n, 900, 1500) * .35


def kick(kind):
    length, f, sweep, fall, decay, click = {"909": (.3, 50, 110, .035, .11, .35), "808": (.6, 46, 60, .025, .3, .12), "hard": (.2, 58, 260, .018, .06, .6)}[kind]
    n = int(length * FS)
    t = np.arange(n) / FS
    y = np.sin(2 * np.pi * (f * t + sweep * fall * (1 - np.exp(-t / fall)))) * np.exp(-t / decay)
    y[:90] += noise(3, 90, click) * np.linspace(1, 0, 90)
    return y * shape(n, 12, 1200), n


def song(kind, pattern, bpm, start, bars=4):
    """(song, the kick alone, samples where the kicks begin, samples of hats and claps between them)"""
    beat = 60 / bpm
    size = int((bars * 4 * beat + .4) * FS) + start
    drum, music = np.zeros((size, 2)), np.zeros((size, 2))

    def add(track, b, y, left, right):
        i = int(round(b * beat * FS)) + start
        m = min(len(y), size - i)
        if m > 0:
            track[i:i + m] += y[:m, None] * np.array((left, right))
        return i
    span, beats = (4, (0, 1, 2, 3)) if pattern == "4x4" else (8, (0, .75, 2.5, 4, 5.25, 6.5, 6.75))
    on = [add(drum, a + b, kick(kind)[0], .75, .75) for a in range(0, bars * 4, span) for b in beats]
    other, short, bar = [], int(.2 * beat * FS), int(4 * beat * FS)
    for b in range(bars * 4):
        root = (55, 55, 65.41, 48.99)[b // 4 % 4]
        other += [add(music, b + .5, hat(1, .03), .22, .16), add(music, b + .25, hat(2, .012), .1, .14), add(music, b + .75, hat(2, .012), .1, .14)]
        if b % 2:
            add(music, b, clap(5), .3, .3)
        for q in (.25, .5, .75):
            add(music, b + q, lowpass(saw(root, short), 260) * shape(short, 200, 500), .38, .38)
        if b % 4 == 0:
            for i, k in enumerate((4, 4 * 1.1892, 4 * 1.4983)):
                add(music, b, lowpass(saw(root * k, bar, .13 * i), 3000) * shape(bar, 3000, 4000), .07, .05)
            for i, (q, length, k) in enumerate(((0, .9, 4), (1, .4, 4.5), (1.5, 1.3, 6))):
                add(music, b + q, voice(root * k, int(length * beat * FS), i), .28, .28)

    def samples(y):
        return np.clip(y * .6 * 32767, -32768, 32767).astype(np.int16)
    return samples(music + drum), samples(drum), on, [p for p in other if min(abs(p - k) for k in on) > 2000]


# ---------------------------------------------------------------- measuring

def band(m, lo, hi):
    n = 1 << int(np.ceil(np.log2(len(m) + 4000)))
    f = np.fft.rfftfreq(n, 1 / FS)
    return np.fft.irfft(np.fft.rfft(m, n) / (1 + (f / hi) ** 8) / (1 + (lo / np.maximum(f, 1e-3)) ** 8), n)[:len(m)]


def judge(drum, on, y, ratio, length):
    """for each kick: (time error in ms, error of its first 70 % in dB, lowest level of its bass in dB, second click?, weak click?)"""
    windows = np.lib.stride_tricks.sliding_window_view
    a, b = drum.astype(float).sum(1) * .5, y.sum(1) * .5
    n, out = min(int(length * .7), 9000), []
    bass_a, bass_b, click_a, click_b = band(a, 20, 200), band(b, 20, 200), band(a, 1500, 15000), band(b, 1500, 15000)
    for p in on:
        c = int(p / ratio)
        if c < 3000 or c + n + 3000 > len(b) or p + n > len(a):
            continue
        i = c - 2600 + int(np.argmax(windows(b[c - 2600:c + 3800], 1200) @ a[p:p + 1200]))           # here it is
        error = 10 * np.log10((np.sum((b[i:i + n] - a[p:p + n]) ** 2) + 1) / (np.sum(a[p:p + n] ** 2) + 1))
        ea, eb = (np.convolve(v ** 2, np.ones(1300), "valid") for v in (bass_a[p:p + n], bass_b[i:i + n]))
        level = 10 * np.log10(((eb + 1) / (ea + 1))[ea > .06 * ea.max()].min())
        peak, near = np.abs(click_a[p:p + 90]).max(), np.abs(click_b[max(i - 2600, 0):i + 2600]).copy()
        near[2450:2860] = 0
        out.append(((i - p / ratio) / 44.1, error, level, near.max() > .25 * peak, np.abs(click_b[i:i + 90]).max() < .7 * peak))
    return out


def places(splices, on, ratio, n):
    """for each attack: (time error of its loudest copy in ms, or nan if there is none above 70 %; a second one above 25 %?)"""
    pieces, t, rise, off, out = [], 0, 0, 0, []
    for s, r, q, f in splices + [(10 ** 9, 0, 0, 1)]:
        pieces.append((t, rise, s, f, off))
        t, rise, off = s, f, q - s
    for p in on:
        if 4000 <= p <= ratio * (n - 4000):
            g = []
            for t, rise, s, f, off in pieces:
                i = p - off
                if t <= i < s + f:
                    g.append((min((i - t) / rise if rise and i < t + rise else 1, 1 - (i - s) / f if i >= s else 1), i))
            g.sort(reverse=True)
            out.append(((g[0][1] - p / ratio) / 44.1 if g and g[0][0] > .7 else np.nan, len(g) > 1 and g[1][0] > .25))
    return out


def measure(case):
    kind, pattern, bpm, percent = case
    speed, out, found = round(2048 * (1 + percent / 100)), {}, []
    ratio = speed / 2048
    for start in (0, 5003):
        x, drum, on, other = song(kind, pattern, bpm, start)
        n, s = int(len(x) / ratio) - 12000, Song(x)
        found += [any(abs(p - k) < 260 for k in s.kicks) for p in on]
        for name, splices in (("original", original(x, speed, n)), ("original, fade 12 ms", original(x, speed, n, fade_log2=9)),
                              ("original, fade 46 ms", original(x, speed, n, fade_log2=11)), ("A: pieces twice as long", original(x, speed, n, [2 * v for v in TABLE])),
                              ("B: best moment", moments(s, speed, n)), ("C: best moment and jump", matched(s, speed, n, anchor=False)), ("D: C, kicks in place", matched(s, speed, n))):
            out.setdefault(name, []).append((judge(drum, on, play(drum, splices, n), ratio, kick(kind)[1]), places(splices, other, ratio, n), len(splices) * FS / n))
    return case, out, np.mean(found)


def table(results):
    print("  kicks found by the detector: " + ", ".join(f"{100 * f:.0f} %" for _, _, f in results))
    print("  %-25s %9s | %9s %7s %9s %8s %10s | %14s %6s | %14s %8s %5s" % ("", "splices/s", "untouched", "damaged", "bass<-3dB", "2 clicks", "weak click", "range of kicks", ">5 ms", "range of hats",
                                                                          "doubled", "lost"))
    for name in results[0][1]:
        runs = [run for _, r, _ in results for run in r[name]]
        k, h = np.array([v for r in runs for v in r[0]], float), np.array([v for r in runs for v in r[1]], float)
        times = [np.array(r[0], float)[:, 0] for r in runs]
        print("  %-25s %9.1f | %7.0f %% %5.1f %% %7.0f %% %6.0f %% %8.0f %% | %11.1f ms %4.1f %% | %11.1f ms %6.0f %% %3.0f %%" % (
            name, np.mean([r[2] for r in runs]), 100 * np.mean(k[:, 1] < -30), 100 * np.mean(k[:, 1] > -10), 100 * np.mean(k[:, 2] < -3), 100 * k[:, 3].mean(), 100 * k[:, 4].mean(),
            np.mean([np.ptp(t) for t in times]), 100 * np.mean(np.concatenate([np.abs(t - np.median(t)) for t in times]) > 5),
            np.mean([np.nanmax([v[0] for v in r[1]]) - np.nanmin([v[0] for v in r[1]]) for r in runs]), 100 * h[:, 1].mean(), 100 * np.isnan(h[:, 0]).mean()))
    return sum(len(r[0]) for _, v, _ in results for r in v["original"])


# ---------------------------------------------------------------- the DSP program of the unit

STUB, JUMP = 0x6BC0, 0xC4                                        # free program memory; an unused word of the mailbox, 0 after the start


def patch():
    """called instead of DST A,*(read_ptr_next) at 626A, where a new piece begins. If the ARM has written a jump, the piece begins that far from the sound, not at the platter"""
    code, labels, targets = [], {}, []

    def op(*words, to=None):
        code.extend(words)
        if to:
            targets.append((len(code), to))
            code.append(0)
    op(0xF7B8)                                                   # SSBX SXM
    op(0x11F8, JUMP)                                             # LD *(jump),B
    op(0xF84D, to="store")                                       # BC store,BEQ       no jump: as before, A is the place of the platter
    op(0x76F8, JUMP, 0)                                          # ST #0,*(jump)      taken
    op(0x56F8, 0x7042, 0xF600, 0x4EF8, 0x704A)                   # DLD *(read_ptr),A; ADD B,0,A; DST A,*(read_ptr_next)
    op(0x54F8, 0x7048)                                           # DSUB *(ring_end),A
    op(0xF843, to="inside")                                      # BC inside,ALT
    op(0x50F8, 0x704C)                                           # DADD *(ring_start2),A
    op(0xF073, to="store")                                       # B store
    labels["inside"] = len(code)
    op(0x56F8, 0x704A, 0x54F8, 0x7044)                           # DLD *(read_ptr_next),A; DSUB *(ring_start),A
    op(0xF842, to="done")                                        # BC done,AGEQ
    op(0x50F8, 0x704E)                                           # DADD *(ring_end2),A
    labels["store"] = len(code)
    op(0x4EF8, 0x704A)                                           # DST A,*(read_ptr_next)
    labels["done"] = len(code)
    op(0xFC00)                                                   # RET
    for i, label in targets:
        code[i] = STUB + labels[label]
    return code


def on_the_dsp(job, n=26000):
    """plays 0.6 s with the program from the update file, as it is or with the patch: (largest difference from play() in the left channel, splices, clock cycles per sample)"""
    percent, patched = job
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "emulators"))
    import dsp_fx
    from dsp_mp3 import CountingCPU
    simple = dsp_fx.CPU

    class Counting(CountingCPU):
        def run(self, *a, **k):                                  # the start needs the function "tick", which only the simple version has
            return (simple if self.tick else CountingCPU).run(self, *a, **k)
    dsp_fx.CPU = Counting

    x, speed = song("909", "4x4", 125, 0, bars=1)[0], round(2048 * (1 + percent / 100))
    p = dsp_fx.Player(x)
    d = p.c.D
    d[0xAC], d[0xAD] = 1, speed
    if patched:
        code, splices = patch(), matched(Song(x), speed, n + 4000)
        assert d[0x626A:0x626C] == [0x4EF8, 0x704A] and not any(d[STUB:STUB + len(code)])
        d[STUB:STUB + len(code)] = code
        d[0x626A:0x626C] = [0xF074, STUB]                        # CALL
        d[0x29A7:0x29A7 + 17] = [22050] * 17                     # the DSP's own splices only come if the ARM has been silent for half a second
    else:
        splices = original(x, speed, n + 4000)
    splices = [v for v in splices if v[0] + v[3] + 50 < n]
    p.seek(0)
    p.run(6000)                                                  # until the volume is up. Then back to the beginning, with a new piece
    p.long(0x7046, 0)
    p.long(0x7042, (d[0x7048] << 16 | d[0x7049]) - 2)            # the program goes on by one sample before it reads
    d[0x7039] = d[0x70B1] = d[0x70B2] = 0
    todo, y, cycles = {s: (q - r, f) for s, r, q, f in splices} if patched else {}, np.zeros(n), []
    for i in range(n):
        if i in todo:                                            # what the ARM has to do for a splice
            jump, f = todo[i]
            d[0x70B0], d[0x70AD] = f.bit_length() - 1, 44100 - f                         # length of the fade
            d[JUMP], d[0x70B1] = 2 * jump & 0xFFFF, 44100 - f                            # where to, and go
        before, alone = p.c.cyc, p.count & 3
        y[i] = p.run(1)[0]
        if alone:                                                # without the control pass
            cycles.append(p.c.cyc - before)
    return int(np.abs(y - play(x, splices, n)[:, 0])[:n - 50].max()), len(splices), int(np.mean(cycles)), max(cycles)


def main():
    if "--dsp" in sys.argv:
        jobs = [(t, patched) for patched in (False, True) for t in (6, -6, 3)]
        print(f"patch: {len(patch())} words")
        with ProcessPoolExecutor(len(jobs)) as pool:
            for (percent, patched), (error, count, mean, most) in zip(jobs, pool.map(on_the_dsp, jobs)):
                ok = error <= 16
                print(f"{'ok  ' if ok else 'FAIL'} {'with the patch, method D' if patched else 'original program       '} {percent:+} %: {count} splices, "
                      f"{error} LSB from the model at most, {mean} clock cycles per sample, {most} at most")
        return
    with ProcessPoolExecutor() as pool:
        results = {name: pool.map(measure, cases) for name, cases in CASES.items()}
        for name, r in results.items():
            print(name)
            print("  ", table(list(r)), "kicks in each row")


if __name__ == "__main__":
    main()
