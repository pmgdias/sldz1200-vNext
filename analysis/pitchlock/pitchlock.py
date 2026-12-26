"""Pitch lock of the SL-DZ1200: a model of the original and the proposals of docs/pitch-lock.md.

    python pitchlock.py SONG PERCENT [START SECONDS]

writes one minute of SONG to ../out/pitchlock, as the turntable would play it with pitch lock at this tempo: as today and with proposals C and D. Reads everything that
ffmpeg reads.

All methods work as the DSP does: they play the 16-bit samples at normal speed and cross over to another place from time to time. They differ only in when they do that, and
where they go. So each method is a list of splices (s, r, q, f): at sample s of the output the sound fades within f samples from sample r of the song to sample q.
Speeds are those of the DSP: 2048 = normal.
"""
import os
import subprocess
import sys
import wave

import numpy as np

FS = 44100
WINDOWS = np.lib.stride_tricks.sliding_window_view
TABLE = [round(35280 / max(k, 4)) for k in range(17)]            # DSP 29A7: shortest piece for a speed that differs by k / 32


def positions(speed, n):
    """where the platter is at each sample of the output"""
    return np.arange(n + 1, dtype=np.int64) * speed >> 11


def mono(x):
    return x.astype(float).sum(1) * .5


def means(m, q):
    n = len(m) // q
    return m[:n * q].reshape(-1, q).mean(1)


# ---------------------------------------------------------------- the original, and what is possible without new DSP code

def original(x, speed, n, table=TABLE, fade_log2=10):
    """play_keylock_sample (DSP 624F): after the shortest piece, jumps to the platter where the two waves cross with slopes of the same sign, at the latest after 1.5 x the
    shortest piece. compare.py --dsp checks this against the program itself"""
    fade, shortest = 1 << fade_log2, table[min(abs(speed - 2048) >> 6, 16)]
    longest, pos = shortest + (shortest >> 1), positions(speed, n)
    m = (x[:, 0].astype(int) >> 2) + (x[:, 1].astype(int) >> 2)
    out, t, rd = [], 0, 0                                        # output and song where the program began to count the piece
    while True:
        i = np.arange(max(t + shortest - 2, t), min(t + longest + 8, n))
        s = t + longest
        if len(i) > 2:
            a, b = m[pos[i]], m[rd + i - t]                      # at the platter, in the sound
            up_a, up_b, d = np.diff(a >> 1) >= 0, np.diff(b >> 1) >= 0, b - a
            hit = np.nonzero((up_a == up_b) & np.where(d[:-1] > 0, d[1:] <= 0, d[1:] >= 0))[0]
            if len(hit):
                s = min(s, i[hit[0] + 1])
        if s + 1 >= n:
            return out
        out.append((int(s) + 1, int(rd + s - t) + 1, int(pos[s]) + 1, fade))
        t, rd = int(s) + fade, int(pos[s]) + fade


# ---------------------------------------------------------------- look-ahead: attacks and kicks

def attacks(x, q=64):
    """samples where any sound begins: the mean change from sample to sample rises to more than twice that of the last 12 ms"""
    e = means(np.abs(np.diff(mono(x), prepend=0)), q)
    c = np.cumsum(np.r_[np.zeros(9), e])
    on = (e > 2.2 * (c[8:8 + len(e)] - c[:len(e)]) / 8 + 1) & (e > .1 * np.maximum.accumulate(e))
    return np.nonzero(on & ~np.r_[False, on[:-1]])[0] * q


def kicks(x, share=.7, q=32):
    """samples where a kick begins: how much the level below about 400 Hz jumps up, compared with the strongest jumps of 2 s. A bass note jumps less than a kick"""
    y, a, s1, s2 = means(mono(x), q), 1 - np.exp(-2 * np.pi * 400 * q / FS), 0., 0.
    for i, v in enumerate(y.tolist()):
        s1 += a * (v - s1)
        s2 += a * (s1 - s2)
        y[i] = s2
    e = np.sqrt(np.convolve(y * y, np.ones(9) / 9, "full")[:len(y)])                     # 6.5 ms
    after = WINDOWS(np.r_[e, np.full(80, e[-1])], 45)[:len(e)].max(1)                    # loudest of the next 33 ms
    c = np.cumsum(np.r_[np.zeros(29), e])
    before = (c[28:28 + len(e)] - c[:len(e)]) / 28                                       # mean of the last 20 ms
    jump, found, i = after - before, [], 0
    while i < len(e):
        if jump[i] > 0 and after[i] > 1.25 * before[i] + 1 and jump[i] >= jump[max(i - 30, 0):i + 60].max():
            found.append(i)
            i += 90
        else:
            i += 1
    on, out = attacks(x), []
    for i in found:
        top = np.median(sorted(jump[k] for k in found if abs(k - i) < 2756)[-3:])
        near = on[(on > i * q - 500) & (on < i * q + 1500)]
        if jump[i] > share * top:
            out.append(int(near[np.argmin(np.abs(near - i * q - 300))]) if len(near) else i * q + 100)
    return out


# ---------------------------------------------------------------- the proposals

class Song:
    """a song and what is known about it in advance"""

    def __init__(self, x):
        self.x, self.m = x, mono(x)
        self.m8, self.kicks = means(self.m, 8), kicks(x)
        z = [(p - 260, p + 900, .8) for p in attacks(x)]                                 # from, to, how bad a splice is there
        z += [(p - 200, p + 1300, .95) for p in self.kicks] + [(p - 200, p + 6600, .6) for p in self.kicks]
        self.zones = np.array(sorted(z), float).reshape(-1, 3)

    def penalty(self, r, q, f):
        """for touching, skipping or repeating an attack or the body of a kick"""
        z = self.zones
        return z[(z[:, 0] < max(r, q) + f) & (z[:, 1] > min(r, q)), 2].max(initial=0)

    def likeness(self, r, lo, hi, f):
        """correlation of the sound from r on with each place between lo and hi, at 1/8 of the sampling rate: (places, values)"""
        k, a = f // 8, self.m8[r // 8:r // 8 + f // 8]
        lo = max(lo // 8, 0)
        hi = min(hi // 8, len(self.m8) - k - 2)
        if hi <= lo or len(a) < k:
            return None
        b = WINDOWS(self.m8[lo:hi + k], k)
        return (lo + np.arange(len(b))) * 8 + r % 8, correlate(a, b)

    def refine(self, r, q, reach, f):
        """best place within q +- reach, at the full sampling rate"""
        lo = max(q - reach, 0)
        return lo + int(np.argmax(correlate(self.m[r:r + f], WINDOWS(self.m[lo:q + reach + f], f))))


def correlate(a, b):
    return b @ a / np.sqrt((a @ a + 1e-3) * (np.einsum("ij,ij->i", b, b) + 1e-3))


def moments(song, speed, n, fade=1024, limit=1000):
    """B: jumps to the platter as the original does, but chooses the moment. Needs no new DSP code"""
    pos, out, t, rd, s, way = positions(speed, n + 20000), [], 0, 0, 0, 1 if speed > 2048 else -1
    while s < n - 3 * fade:
        s += 110
        r, q = rd + s - t, int(pos[s])
        late = (q - r) * way
        if s - t < 1300 or late < 180:
            continue
        k = fade // 8
        c = correlate(song.m8[r // 8:r // 8 + k], song.m8[q // 8:q // 8 + k][None])[0]
        if c - song.penalty(r, q, fade) >= .985 - .75 * min(late / limit, 1) ** 3 or late > limit * 1.4:
            out.append((s, r, q, fade))
            t, rd = s + fade, q + fade
            s = t
    return out


def matched(song, speed, n, anchor=True, tolerance=88, reach=450, limit=800, fade=1024, cut=256, step=220, near=110):
    """D: splices where the wave repeats itself, away from attacks. The last splice before each kick puts the kick at its exact place, +-tolerance; if no place in front of it
    is good enough, a short cut right before the kick does. With anchor=False this is C: the kicks come where they happen to. step, near: distance of the moments that are
    tried, normally and before a kick. 440 and 330 give the same quality with half the work"""
    pos, out, t, rd, s, way = positions(speed, n + 20000), [], 0, 0, 0, 1 if speed > 2048 else -1
    drift = abs(speed - 2048) / 2048
    aim = way * min(5512 * drift, .6 * reach)                                            # land ahead of the platter by half of what will be lost until the next splice
    marks = [(p, int(np.searchsorted(pos, p))) for p in song.kicks if p > 4000] if anchor else []
    while s < n - 3 * fade:
        s += step
        while marks and marks[0][1] <= max(s, t):
            marks.pop(0)
        last = None
        if marks:
            p, due = marks[0]
            last = min(due, t + p - rd) - 40 - cut                                       # after this it is too late
            if s >= last - 5000:
                if abs(rd + due - t - p) <= tolerance:                                   # it is in place already
                    s = due
                    continue
                best = .5, last, p - due + last, cut
                for i in range(max(t + 200, min(s, last)), last + cut - fade, near):
                    r, q = rd + i - t, p - due + i
                    if q < tolerance or max(q + tolerance, r) + fade + 16 >= len(song.x):
                        continue
                    places, c = song.likeness(r, q - tolerance, q + tolerance, fade)
                    c -= .12 * ((np.arange(len(c)) * 8 - tolerance) / tolerance) ** 2    # rather in the middle
                    k = int(np.argmax(c))
                    q = min(max(int(places[k]), q - tolerance), q + tolerance)
                    value = c[k] - song.penalty(r, q, fade)
                    if value > best[0]:
                        best = value, i, q, fade
                _, i, q, f = best
                if i > t:
                    r = rd + i - t
                    if f == fade:
                        q = song.refine(r, q, 10, f)
                    out.append((i, r, q, f))
                    t, rd = i + f, q + f
                s = max(due, t)
                continue
        r = rd + s - t
        off = r - int(pos[s])
        late = -off * way
        if s - t < 1300 or (last is not None and s + fade + 400 > last - 2000 and late < limit):
            continue
        need = min(max((late + .3 * reach) / (limit + .3 * reach), 0), 1)
        lo, hi = (max(off + 180, -reach), reach) if way > 0 else (-reach, min(off - 180, reach))       # a jump of at least 4 ms, and against the drift
        if need < .15 or hi - lo < 40:
            continue
        found = song.likeness(r, int(pos[s]) + lo, int(pos[s]) + hi, fade)
        if found is None:
            break
        places, c = found
        k = int(np.argmax(c - .3 * ((places - r % 8 - pos[s] - aim) / reach) ** 2))
        middle = (fade - 512) // 2
        q = song.refine(r + middle, int(places[k]) + middle, 10, 512) - middle
        if c[k] - song.penalty(r, q, fade) >= .985 - .75 * need ** 3 or late > limit * 1.6:
            out.append((s, r, q, fade))
            t, rd = s + fade, q + fade
            s = t
    return out


def play(x, splices, n):
    """the output, with the linear cross-fade of the DSP"""
    x, out, t, rd = x.astype(float), np.zeros((n, 2)), 0, 0
    for s, r, q, f in splices:
        if s + f > n:
            break
        assert r == rd + s - t, "a piece does not begin where the last one ended"
        w = (np.arange(f) + 1)[:, None] / f
        out[t:s] = x[rd:r]
        out[s:s + f] = x[r:r + f] * (1 - w) + x[q:q + f] * w
        t, rd = s + f, q + f
    m = min(n - t, len(x) - rd)
    out[t:t + m] = x[rd:rd + m]
    return out


def write_wav(path, y):
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(FS)
        w.writeframes(np.clip(np.round(y), -32768, 32767).astype("<i2").tobytes())


def main(path, percent, start="0"):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", start, "-t", "60", "-i", path, "-f", "s16le", "-ac", "2", "-ar", str(FS), "-"], check=True, capture_output=True).stdout
    x = np.frombuffer(raw, "<i2").reshape(-1, 2)
    speed, song = round(2048 * (1 + float(percent) / 100)), Song(x)
    n = int(len(x) * 2048 / speed) - 12000
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "out", "pitchlock")
    os.makedirs(folder, exist_ok=True)
    print(len(song.kicks), "kicks found")
    for name, splices in (("original", original(x, speed, n)), ("C", matched(song, speed, n, anchor=False)), ("D", matched(song, speed, n))):
        out = os.path.normpath(os.path.join(folder, f"{os.path.splitext(os.path.basename(path))[0]}_{float(percent):+g}_{name}.wav"))
        write_wav(out, play(x, splices, n)[:n - 4000])
        print(out, len(splices), "splices")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:4])
