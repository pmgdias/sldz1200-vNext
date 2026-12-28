"""Pitch lock between the kicks: how much do the jumps damage voices, synths, claps and hats, and how much better could it be? See docs/pitch-lock.md, "Between the kicks".

    python between.py FOLDER [COUNT] [PERCENT,PERCENT...]     a table, with COUNT songs (40) of FOLDER at these tempo changes (6,12)
    python between.py SONG PERCENT                            20 s of SONG as sound files in ../out/pitchlock, one for each method

    original   the DSP's own jumps
    D          method D with the learned kick, as in version 1.1.008; with VN_IMAGE, SC's compiled code of that build in the sound files
    search     the proposal: looks for the cheapest sequence of jumps instead of taking the first one that is good enough

A jump is a cross-fade between two places. Its flaw is the difference of the two pieces, weighted with the smaller share of the fade, against the level of the 150 ms around it: 0 dB
is as loud as the music itself, and two pieces that have nothing in common give about -8 dB. It is measured in three bands. Above -10 dB counts as a flaw here; no listening test
stands behind this limit. What is quieter than -70 dB counts as silence, where nothing can be heard. The songs are only read.
"""
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")               # every process has a song of its own; with more threads they get in each other's way
from concurrent.futures import ProcessPoolExecutor  # noqa: E402

import numpy as np  # noqa: E402

import pitchlock  # noqa: E402
import real_songs  # noqa: E402
from pitchlock import FS, WINDOWS, means, mono  # noqa: E402
from real_songs import bandpass, reference  # noqa: E402

BANDS = ((35, 300), (300, 2000), (2000, 12000))
STEP, FADE, BODY, AROUND = 32, 4, 825, np.ones(825) / 825        # at 1/8 of the sampling rate: 5.8 ms; steps of a fade; 150 ms
FAR = 1e9


def ramp(n):
    return np.minimum(np.arange(1, n + 1), n - np.arange(1, n + 1)) / n


def search(x, speed, n, kicks, paths=2, every=2, apart=2, jump=.02, late=.004, treble=1.):
    """The state is the lag, the place in the song minus the time; it is constant between two jumps. At every second step, jumps from the `paths` cheapest lags to all others are
    compared, bass and middle each against its own level. For the treble the waves never match, so there only its level under the fade counts: jump where it is quiet. A kick must be
    heard within 2 ms of its place, and its first 150 ms are left alone"""
    m, drift = mono(x), speed / 2048 - 1
    low, mid = (means(bandpass(m, FS, *b), 8) for b in BANDS[:2])
    high = means(bandpass(m, FS, *BANDS[2]) ** 2, 8)
    level, level_high = [np.convolve(b * b, AROUND, "same") + 1 for b in (low, mid)], np.convolve(high, AROUND, "same") + 1
    reach = int(max(60, 860 * abs(drift) + 25))                  # during the first 150 ms of a kick the sound has to drift that far
    steps, length, size, near = n // (8 * STEP), FADE * STEP, 2 * reach + 1, np.array(kicks) / 8
    lags, w = np.arange(size), ramp(length)
    base = [int(round(i * STEP * drift)) - reach for i in range(steps + FADE + 1)]       # the smallest lag of each step
    away = late * ((lags - reach) / 12.) ** 2 / 16
    due, cost, came = {}, np.full((steps + FADE + 1, size), FAR), {}
    cost[0, reach] = 0
    for p in near:
        due.setdefault(int(p / (1 + drift) // STEP), []).append(p)

    def reached(i, lag, value, how):
        if 0 <= lag < size and value < cost[i, lag]:
            cost[i, lag], came[i, lag] = value, how
    for i in range(steps):
        d, now = cost[i], i * STEP
        stay, k = d + away, base[i + 1] - base[i]
        for p in due.get(i, ()):
            stay = stay + 30 * np.clip((np.abs(p - base[i] - lags - p / (1 + drift)) - 11) / 20, 0, 3)
        for lag in np.nonzero(d < FAR)[0]:
            reached(i + 1, lag - k, stay[lag], (i, lag, False))
        a = now + base[i]
        if i % every or i + FADE > steps or a < 0 or a + size + length >= len(low):
            continue
        place, body = a + lags, np.zeros(size, bool)
        for p in near[(near > a - BODY) & (near < a + size + length + 20)]:
            body |= (place + length > p - 20) & (place < p + BODY)
        free = [v[~body[v]] if (~body[v]).any() else v for v in (np.nonzero(d < FAR)[0], lags[::apart])]
        chosen = []
        for lag in free[0][np.argsort(d[free[0]])]:
            if all(abs(lag - c) > 6 for c in chosen):
                chosen.append(lag)
            if len(chosen) == paths:
                break
        to, at, k = free[1], min(max(now + base[i] + reach, 0), len(low) - 1), base[i + FADE] - base[i]
        pieces = [(WINDOWS(b[a:a + size + length - 1], length)[:, ::q], w[::q], q / (v[at] * length)) for b, v, q in zip((low, mid), level, (8, 4))]
        hiss = WINDOWS(high[a:a + size + length - 1], length) @ (w * w) / (level_high[at] * length)
        for lag in chosen:
            c = d[lag] + jump + FADE * away[to] + 3 * (body[to] | body[lag]) + treble * (hiss[to] + hiss[lag])
            for b, u, q in pieces:
                c = c + (((b[to] - b[lag]) * u) ** 2).sum(1) * q
            for target, value in zip(to, c):
                if abs(target - lag) >= 22:                      # at least 4 ms
                    reached(i + FADE, target - k, value, (i, lag, True))
    i, lag, jumps, out, offset = steps, int(np.argmin(cost[steps])), [], [], 0
    while i > 0:
        before = came[i, lag]
        if before[2]:
            jumps.append((before[0] * STEP * 8, (base[i] + lag) * 8))
        i, lag = before[:2]
    for s, to in reversed(jumps):                                # the exact place at the full sampling rate
        f, r, q = length * 8, s + offset, int(s + to)
        if q < 20 or max(r, q) + f + 40 > len(m):
            continue
        q = q - 12 + int(np.argmax(pitchlock.correlate(m[r:r + f], WINDOWS(m[q - 12:q + 12 + f], f))))
        out.append((s, r, q, f))
        offset = q - s
    return out


def methods(x, speed, n):
    kicks, usual = real_songs.learned(x), pitchlock.kicks
    pitchlock.kicks = lambda _: kicks
    try:
        song = pitchlock.Song(x)
    finally:
        pitchlock.kicks = usual
    return {"original": pitchlock.original(x, speed, n), "D": pitchlock.matched(song, speed, n, reach=150, step=440, near=330), "search": search(x, speed, n, kicks)}


def flaws(x, splices):
    """for every jump, in dB: bass, middle, treble"""
    out, m = [], mono(x)
    bands = [bandpass(m, FS, *b) for b in BANDS]
    sums = [np.cumsum(b * b) for b in bands]
    for s, r, q, f in splices:
        c = r + f // 2
        if c > 3300 and c + 3300 < len(m) and q + f < len(m):
            out.append([10 * np.log10((np.sum((ramp(f) * (b[r:r + f] - b[q:q + f])) ** 2) + 1) / ((v[c + 3300] - v[c - 3300]) / 6600 * f + 100 * f)) for b, v in zip(bands, sums)])
    return out


def measure(job):
    number, path, tempi = job
    got = real_songs.excerpt(path, number)
    if got is None:
        return None
    x, (on, share) = got[0][:real_songs.RING], reference(*got)
    if share < .8:
        return None
    out = []
    for percent in tempi:
        speed = round(2048 * (1 + percent / 100))
        n = int(17 * FS * 2048 / speed)
        out.append({name: (flaws(x, v), real_songs.judge(x, on, [j for j in v if j[0] + j[3] < n], speed / 2048, n), n / FS) for name, v in methods(x, speed, n).items()})
    return out


def table(folder, count="40", tempi="6,12"):
    tempi = [float(v) for v in tempi.split(",")]
    names = sorted(v for v in os.listdir(folder) if v.lower().endswith((".mp3", ".wav", ".flac", ".aif", ".aiff", ".m4a")))
    names = [names[i] for i in np.random.default_rng(2).permutation(len(names))[:int(count)]]
    with ProcessPoolExecutor(min(24, max((os.cpu_count() or 4) - 4, 1))) as pool:
        results = [r for r in pool.map(measure, [(i, os.path.join(folder, v), tempi) for i, v in enumerate(names)]) if r]
    if not results:
        sys.exit("no song with a steady kick drum")
    for i, percent in enumerate(tempi):
        print(f"{percent:+g} %, {len(results)} songs   jumps a second, flaws a second in bass / middle / treble, kicks damaged")
        for name in results[0][0]:
            got = [r[i][name] for r in results]
            f, kicks, seconds = np.concatenate([np.array(v[0]).reshape(-1, 3) for v in got]), np.concatenate([np.array(v[1], float).reshape(-1, 2) for v in got]), sum(v[2] for v in got)
            print(f"  {name:10} {len(f) / seconds:4.1f}   " + " / ".join(f"{v:.2f}" for v in np.sum(f > -10, 0) / seconds) + f"   {100 * np.mean(kicks[:, 1] > -10):4.1f} %")


def sounds(path, percent, name="between"):
    x = real_songs.excerpt(path, 1)[0][:real_songs.RING]
    speed = round(2048 * (1 + float(percent) / 100))
    n, folder = int(17 * FS * 2048 / speed), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "out", "pitchlock")
    os.makedirs(folder, exist_ok=True)
    made = methods(x, speed, n)
    if "VN_IMAGE" in os.environ:
        made["D"] = real_songs.firmware(x, float(percent), n / FS)
    for i, (method, v) in enumerate(made.items()):
        file = os.path.join(folder, f"{name} {float(percent):+g} {i + 1} {method}.wav")
        pitchlock.write_wav(file, pitchlock.play(x, [j for j in v if j[0] + j[3] < n], n))
        print(file)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    (table if os.path.isdir(sys.argv[1]) else sounds)(*sys.argv[1:])
