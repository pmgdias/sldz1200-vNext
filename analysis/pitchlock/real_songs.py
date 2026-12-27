"""Pitch lock with real music: what happens to the kick drums of finished songs? See docs/pitch-lock.md, "Real music".

    python real_songs.py FOLDER [COUNT] [random]

takes COUNT songs (60) of FOLDER, which is only read, and one excerpt of 20 s from each: where the beat is strongest, or with "random" anywhere. Prints one line for each method:

    original   the DSP's own jumps
    D          method D with the detector of version 1.1.007, as in pitchlock.py
    learned    method D with the detector below, which learns the kick of the song
    firmware   SC's compiled code, only if VN_IMAGE names the DZ12MD.DAT of a build

A finished song has no separate kick drum, so the reference has to be found first: reference() averages the song's own kick on the beat grid of the whole song and looks for it
everywhere. In machine-made music these places are within 0.4 ms of the grid. Excerpts with a kick on less than 80 % of the beats are left out: there is no reference for them.
"""
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import pitchlock
from pitchlock import FS, WINDOWS, means, mono

HERE = os.path.dirname(os.path.abspath(__file__))
SIZE, RING, KICK = 22 * FS, 882000, 6615                         # excerpt; samples in the unit's memory; what is compared of a kick, 150 ms
F8 = FS / 8
TEMPI = (3, -3, 6, -6)


def bandpass(x, fs, lo, hi):
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return np.fft.irfft(np.fft.rfft(x) / (1 + (f / hi) ** 8) / (1 + (lo / np.maximum(f, 1e-3)) ** 8), len(x))


# ---------------------------------------------------------------- the reference

def excerpt(path, seed=None):
    """(samples, beats per minute of the whole song); None if it is too short"""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-f", "s16le", "-ac", "2", "-ar", str(FS), "-"], check=True, capture_output=True).stdout
    x = np.frombuffer(raw, "<i2").reshape(-1, 2)
    if len(x) < 3 * SIZE:
        return None
    low = bandpass(means(mono(x), 8), F8, 35, 300)
    e = np.convolve(np.sqrt(means(low * low, 16) + 1), np.ones(3) / 3, "same")
    new, rate = np.maximum(np.r_[np.zeros(4), e[4:] - e[:-4]], 0), F8 / 16
    size = 1 << int(np.ceil(np.log2(len(new)))) + 2
    spectrum, bpm = np.abs(np.fft.rfft(new - new.mean(), size)), np.arange(85, 175, .005)
    tempo = bpm[np.argmax(sum(w * np.interp(bpm / 60 * k, np.arange(len(spectrum)) * rate / size, spectrum) for k, w in ((1, 1), (2, 1), (4, .5))))]
    if seed is None:
        c = np.cumsum(np.r_[0, new])
        w = int(20 * rate)
        s = c[w:] - c[:-w]
        a = int(.03 * len(s))
        at = (a + int(np.argmax(s[a:int(.95 * len(s))]))) * 128
    else:
        at = int(np.random.default_rng(seed).uniform(.05, .9) * (len(x) - SIZE))
    at = min(at, len(x) - SIZE)
    return x[at:at + SIZE], float(tempo)


def reference(x, bpm):
    """(samples where the kicks begin, share of the beats that have one)"""
    m = means(mono(x), 8)
    low, click, y = bandpass(m, F8, 35, 130), bandpass(m, F8, 700, 2500), bandpass(m, F8, 35, 300)
    beat = 60 / bpm * F8
    grid = (np.arange(int(len(m) / beat) - 1) * beat).astype(int)

    def level(c, i, n):
        return np.sqrt((c[np.clip(i + n, 0, len(m))] - c[np.clip(i, 0, len(m))]) / n + 1)

    def on_the_beat(v, n):                                       # how much the level jumps up at each place of a beat, on average
        c, i = np.cumsum(np.r_[0, v * v]), np.arange(len(m))
        jump = np.maximum(level(c, i, n) - level(c, i - n, n), 0)
        f = np.stack([jump[g:g + int(beat)] for g in grid]).mean(0)
        return np.convolve(np.r_[f[-20:], f, f[:20]], np.ones(41) / 41, "same")[20:-20]

    def likeness(v, t):
        size = 1 << int(np.ceil(np.log2(len(v) + len(t))))
        p = np.fft.irfft(np.fft.rfft(v, size) * np.conj(np.fft.rfft(t, size)), size)[:len(v) - len(t) + 1]
        c = np.cumsum(np.r_[0, v * v])
        return p / np.sqrt((c[len(t):] - c[:-len(t)] + 1) * (t @ t)), p / (t @ t)
    a, b = on_the_beat(low, int(.03 * F8)), on_the_beat(click, int(.01 * F8))
    phase, pre, n = int(np.argmax(a / a.max() + .5 * b / b.max())), int(.005 * F8), int(.13 * F8)
    on = [g + phase - pre for g in grid if g + phase - pre > 80 and g + phase + n + 80 < len(y)]
    s = np.stack([y[p:p + pre + n] for p in on])
    s /= np.linalg.norm(s, axis=1)[:, None] + 1
    pattern = y[on[int(np.argmax(np.median(s @ s.T, 1)))]:][:pre + n]
    for _ in range(4):                                           # the mean of those that are most alike
        best = []
        for p in on:
            r, g = likeness(y[p - 80:p + pre + n + 80], pattern)
            k = int(np.argmax(r))
            best.append((r[k], g[k], p + k - 80))
        usual = np.median([v[0] for v in best])
        good = [y[p:p + pre + n] for r, g, p in best if r >= usual and g > .4]
        if len(good) > 3:
            pattern = np.mean(good, 0)
    r, g = likeness(y, pattern)
    v, gap, found, i = np.where((r > .8) & (g > .5), r, 0), int(.09 * F8), [], 0
    while i < len(v):
        if v[i] > 0 and v[i] >= v[max(i - gap, 0):i + gap].max():
            found.append(i)
            i += gap
        else:
            i += 1
    k = np.array(found, int)
    inner = k[(k > 1000) & (k < len(m) - 1000)]
    if len(inner) < 4:
        return k * 8, 0.
    share = float(np.mean([np.min(np.abs(k - p)) < .02 * F8 for p in on]))
    # where the kick begins: the level between 100 and 600 Hz jumps up, and below 130 Hz it is high after that
    mid = bandpass(m, F8, 100, 600)
    c, cl, span = np.cumsum(np.r_[0, mid * mid]), np.cumsum(np.r_[0, low * low]), np.arange(-int(.115 * F8), int(.05 * F8))
    short, long = int(.008 * F8), int(.02 * F8)
    jump = np.mean([level(c, p + span, short) - level(c, p + span - long, long) for p in inner], 0)
    return (k + int(span[np.argmax(np.maximum(jump, 0) * np.mean([level(cl, p + span, int(.06 * F8)) for p in inner], 0))])) * 8, share


# ---------------------------------------------------------------- a detector that learns the kick of the song

def slow(x, fc, fs):
    """low pass of first order"""
    a, s, out = 1 - np.exp(-2 * np.pi * fc / fs), 0., np.empty(len(x))
    for i, v in enumerate(x.tolist()):
        s += a * (v - s)
        out[i] = s
    return out


def rises(m8):
    """(places, sizes) in steps of 32 samples: where the level between 100 and 600 Hz jumps up, the next 10 ms against the last 20. A kick sweeps through this band, a bass note does not"""
    m = m8
    for _ in range(2):
        m = m - slow(m, 100, F8)
    for _ in range(2):
        m = slow(m, 600, F8)
    e = means(m * m, 4)
    c, i, n, found, k = np.cumsum(np.r_[0., e]), np.arange(len(e)), len(e), [], 0
    jump = np.sqrt((c[np.minimum(i + 14, n)] - c[i]) / 14) - np.sqrt((c[i] - c[np.maximum(i - 28, 0)]) / 28)
    while k < n:
        if jump[k] > 0 and jump[k] >= jump[max(k - 44, 0):k + 44].max():
            found.append(k)
            k += 44
        else:
            k += 1
    return np.array(found, int), jump


def learned(x, pre=7, n=128, same=.8, hit=.7, lags=10, gap=120):
    """samples where the kicks begin. Goes through the song as the unit does: first it knows 3 s, then half a second more each time.

    The rises of the last 4 s are compared with each other, below 400 Hz. The largest group of rises that are alike, counted by their size, is the kick; its mean is the pattern.
    From then on the pattern is searched everywhere, and the exact place comes from a comparison with the first kick. Once a second it looks for a clearly better pattern"""
    m8 = means(mono(x), 8)
    y = slow(slow(means(m8, 4), 400, FS / 32), 400, FS / 32)
    f, jump = rises(m8)
    usable, out, pattern, first, begin, last, tried, decided, front = f[(f > pre + 16) & (f < len(y) - n - 60)], [], None, None, 0, 0, 0, 0, 4134

    def like(v, t):
        w = WINDOWS(v, n)
        return w @ t / np.sqrt((np.einsum("ij,ij->i", w, w) + 1) * (t @ t + 1)), w @ t / (t @ t + 1)
    while decided < len(y) - n - 60:
        if pattern is not None and front - last > 4134:          # not heard for 3 s
            pattern = None
        if pattern is None or front - tried >= 1378:
            tried, c = front, usable[(usable > front - 5512) & (usable < front - n - 60)]
            if len(c) > 2:
                c = c[jump[c] > .4 * np.sort(jump[c])[-3:].mean()]
            if len(c) > 2:
                value, lag = np.zeros((len(c), len(c))), np.zeros((len(c), len(c)), int)
                for i, p in enumerate(c):
                    for j, q in enumerate(c):
                        r = like(y[q - pre - lags:q - pre + n + lags], y[p - pre:p - pre + n])[0]
                        lag[i, j] = int(np.argmax(r)) - lags
                        value[i, j] = r.max()
                group = value > same
                size = (group * jump[c]).sum(1) * (group.sum(1) > 2)
                i = int(np.argmax(size))
                better = size[i] > 0
                if better and pattern is not None:
                    known = np.array([like(y[p - pre - 12:p - pre + n + 12], pattern)[0].max() > hit for p in c])
                    better = not known[i] and size[i] > 1.3 * (known * jump[c]).sum()
                if better:
                    members = np.nonzero(group[i])[0]
                    pattern = np.mean([y[c[j] - pre + lag[i, j]:][:n] for j in members], 0)
                    begin, first, last = int(np.median([pre - lag[i, j] for j in members])) * 32, None, front
        end = min(front, len(y)) - n - 60
        if end > decided and pattern is not None:
            a = max(decided - gap, 0)
            r, g = like(y[a:end + n + 60], pattern)
            v, before = np.where((r > hit) & (g > .4) & (g < 3), r, 0), -gap
            for i in np.nonzero(v[:end - a])[0]:
                if a + i >= decided and v[i] >= v[max(i - gap, 0):i + gap // 2].max() and i - before > gap // 2:
                    p, before, last = (a + i) * 32, i, front
                    if first is None:
                        first = p
                    else:
                        t, lo = m8[first // 8:first // 8 + 128], max(p // 8 - 6, 0)
                        w = WINDOWS(m8[lo:lo + 140], 128)
                        p = (lo + int(np.argmax(w @ t / np.sqrt(np.einsum("ij,ij->i", w, w) + 1)))) * 8
                    out.append(p + begin - 100)                  # the filters are about 2 ms late
        elif end > decided:                                      # nothing learned yet: the largest rises
            out += [int(i) * 32 - 100 for i in f[(f >= decided) & (f < end)] if jump[i] > .7 * np.median(np.sort(jump[f[np.abs(f - i) < 2756]])[-3:])]
        decided, front = max(end, decided), front + 689
    return sorted(out)


# ---------------------------------------------------------------- measuring

def judge(x, on, splices, ratio, n):
    """for each kick: (ms from its exact place, or nan if it is missing; error of its first 150 ms in dB, between 35 and 300 Hz, where the kick is the loudest)"""
    low = np.stack([bandpass(x[:, c].astype(float), FS, 35, 300) for c in (0, 1)], 1)
    a, b, pieces, t, rise, off, out = low.sum(1), pitchlock.play(low, splices, n).sum(1), [], 0, 0, 0, []
    for s, r, q, f in splices + [(10 ** 9, 0, 0, 1)]:
        pieces.append((t, rise, s, f, off))
        t, rise, off = s, f, q - s
    for p in on:
        if not 4 * FS <= p <= 16.2 * FS or p / ratio + KICK + 3000 > n:
            continue
        loudest, i = max(((min((p - off - t) / rise if rise and p - off < t + rise else 1, 1 - (p - off - s) / f if p - off >= s else 1), p - off)
                          for t, rise, s, f, off in pieces if t <= p - off < s + f), default=(0, 0))
        r = a[p - 100:p + KICK]
        e = b[i - 100:i + KICK] - r if loudest > .5 else r
        out.append(((i - p / ratio) / 44.1 if loudest > .5 else np.nan, 10 * np.log10((e @ e + 1) / (r @ r + 1))))
    return out


def firmware(x, percent, seconds):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "mod", "test"))
    import test_pitch
    return test_pitch.Deck(x, percent).play(seconds).splices


def measure(job):
    number, path, anywhere = job
    got = excerpt(path, number if anywhere else None)
    if got is None:
        return None
    x = got[0][:RING]
    on, share = reference(*got)
    if share < .8:
        return None
    percent = TEMPI[number % 4]
    speed = round(2048 * (1 + percent / 100))
    ratio, out = speed / 2048, {}
    n = int(17 * FS / ratio)
    methods = {"original": lambda: pitchlock.original(x, speed, n), "D": lambda: pitchlock.matched(pitchlock.Song(x[:20 * FS]), speed, n, reach=150)}

    def with_learned():
        usual, places = pitchlock.kicks, learned(x[:20 * FS])
        pitchlock.kicks = lambda _: places
        try:
            return pitchlock.matched(pitchlock.Song(x[:20 * FS]), speed, n, reach=150)
        finally:
            pitchlock.kicks = usual
    methods["learned"] = with_learned
    if "VN_IMAGE" in os.environ:
        methods["firmware"] = lambda: firmware(x, percent, n / FS)
    for name, method in methods.items():
        out[name] = judge(x, on, [v for v in method() if v[0] + v[3] < n], ratio, n)
    return out


def main(folder, count="60", where="strong"):
    names = sorted(v for v in os.listdir(folder) if v.lower().endswith((".mp3", ".wav", ".flac", ".aif", ".aiff", ".m4a")))
    names = [names[i] for i in np.random.default_rng(1).permutation(len(names))[:int(count)]]
    with ProcessPoolExecutor(min(24, max((os.cpu_count() or 4) - 4, 1))) as pool:
        results = [r for r in pool.map(measure, [(i, os.path.join(folder, v), where == "random") for i, v in enumerate(names)]) if r]
    if not results:
        sys.exit("no song with a steady kick drum")
    print(f"{len(results)} of {len(names)} songs have a steady kick there, {sum(len(r['original']) for r in results)} kicks, tempo changes of 3 and 6 %")
    for name in results[0]:
        songs = [np.array(r[name], float).reshape(-1, 2) for r in results if len(r[name]) > 5]
        k, away = np.concatenate(songs), np.concatenate([np.abs(s[:, 0] - np.nanmedian(s[:, 0])) for s in songs if not np.all(np.isnan(s[:, 0]))])
        print(f"  {name:9} damaged {100 * np.mean(k[:, 1] > -10):5.1f} %   untouched {100 * np.mean(k[:, 1] < -30):5.1f} %   missing {100 * np.mean(np.isnan(k[:, 0])):4.1f} %   "
              f"more than 5 ms away {100 * np.nanmean(away > 5):5.1f} %   songs with more than 10 % damaged {100 * np.mean([np.mean(s[:, 1] > -10) > .1 for s in songs]):3.0f} %")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(*sys.argv[1:4])
