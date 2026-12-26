/* SC processor: a better PITCH LOCK (method D of docs/pitch-lock.md). Off until it is switched on in the FUNCTION menu.

   With pitch lock the DSP plays at normal speed and has to jump to the place of the platter from time to time. The original jumps blindly and hits about half of all kick
   drums. Here the ARM processor listens ahead in the audio that is already in memory, and chooses jumps where the wave repeats itself, away from attacks. The last jump
   before every kick puts this kick at its exact place.

   Three parts:
   - listen(): in the main loop, a small piece in every pass. Makes a coarse copy of the next three seconds and finds attacks and kicks in it.
   - plan(): in the main loop, one attempt in every pass. Decides where the next jump begins and how far it goes, up to a quarter of a second in advance.
   - vn_tick(): in the interrupt of the 1 ms timer. Gives a jump to the DSP when the sound has arrived there.
   If the plans come too late, the DSP jumps by itself after half a second, as in the original.

   What has to be fast runs from internal RAM (section .fast, see link.ld), because the processor waits about 20 clocks for every instruction from flash.

   Places in the audio are counted in samples since the start and never wrap ("place"); time is counted in samples that have been heard ("s"). The ring in memory has 882,000 samples. */
#include "ui.h"

typedef signed short s16;
#define FAST __attribute__((section(".fast"), noinline))        /* not merged into a function that runs from flash */
#define SMALL __attribute__((always_inline)) inline
#pragma GCC optimize ("O2")
#define FASTDATA __attribute__((section(".bss.fast")))  /* internal RAM */
#define LARGE __attribute__((section(".bss.large")))        /* the end of the heap, see hooks.py */

/* original program */
void tick_rotate_tasks(int exinf);
void dsp_load_sections(const u32 *table);
extern const u32 dsp_fx_sections[];
extern const s16 play_ring_audio[];
extern volatile u16 platter_follow;
extern volatile int platter_lock_count, platter_nominal_speed;
extern volatile u8 dsp_program;
extern int play_ahead;                                  /* blocks of 588 samples that are ready from the platter on */

/* memory of the DSP, by its own addresses */
#define DSP(a) (*(volatile u16 *)(0x40000 + 2 * (a)))
enum { SPEED = 0xBF, LOCK = 0xAC, POSITION = 0xB5, JUMP = 0xC4, TABLE = 0x29A7, READ = 0x7042, RING_START = 0x7044, FADE_AT = 0x70AD, SHORTEST = 0x70AC, FADE_BITS = 0x70B0, COUNT = 0x70B1 };
#define PATCHED 0x626A
#define STUB 0x6BC0

#define RING 882000
#define SECOND 44100
#define FADE 1024                                       /* samples of a normal jump, */
#define CUT 256                                         /* and of a short one right before a kick */
#define TOLERANCE 88                                    /* 2 ms: a kick that is nearer to its place than this is left alone */
#define REACH 450                                       /* a jump may land so far from the platter */
#define LIMIT 800
#define LEAD 1800                                       /* 40 ms: plans have to be ready so long before */
#define MARGIN 60                                       /* the timer comes every 44 samples */

#define READY 0x50495443
#define COARSE 32768                                    /* one value for 8 samples: 5.9 s */
#define LEVELS 8192                                     /* one value for 32 samples */
#define FOUND 64
#define ATTACKS 256

struct jump { int s, from, to, fade; };                 /* at time s, from the place "from" to the place "to" */

static struct {
    u32 ready;                                          /* READY = the code has been copied to internal RAM */
    volatile u8 on;                                     /* the timer may work */
    volatile u8 synced, lost;                           /* lost: a jump came too late, the plans have to be made again */
    u8 anchoring;
    u16 late, done;                                     /* for the measurement page */
    int now;                                            /* time, */
    int sound, platter;                                 /* and the two places at this time */
    int t, rd;                                          /* the last planned jump ends at this time and place */
    int s;                                              /* up to this time everything has been decided */
    int front;                                          /* analysed up to here */
    int last_sample, speed;
    int low1, low2;                                     /* filter of the level */
    u32 squares[9], square;                             /* of the last nine levels */
    int rough[8], roughest, was_attack;                 /* the last eight means of the change from sample to sample */
    int next_rise, next_level;                          /* the first levels that have not been looked at */
    int found, attacks;                                 /* numbers of entries so far */
    int best, best_to, best_from, best_s, best_fade, try_s, kick, due, last;
    volatile struct jump queue[4];
    volatile u32 put, got;
    volatile int busy;                                  /* ticks until the last jump is over */
    volatile u8 forced;                                 /* this jump was not planned */
    int refining;                                       /* 1 = the exact place for the best attempt is still to be found */
} v FASTDATA;
static s16 one[520] FASTDATA, two[560] FASTDATA;        /* pieces that are compared */
static s16 coarse[COARSE] LARGE;
static u16 level[LEVELS] LARGE;
static s16 rises[LEVELS] LARGE;
static u8 strong[LEVELS] LARGE;
static struct { int at, jump, place, kick; } found[FOUND] LARGE;
static int attack[ATTACKS] LARGE;

/* ---- arithmetic */

FAST static u32 root(u32 x)
{
    u32 r = 0, b = 1u << 30;
    while (b > x)
        b >>= 2;
    for (; b; b >>= 2) {
        if (x >= r + b) {
            x -= r + b;
            r = (r >> 1) + b;
        } else
            r >>= 1;
    }
    return r;
}

FAST static int product(const s16 *a, const s16 *b, int n)
{
    int sum = 0;
    for (n >>= 2; n; n--) {
        sum += *a++ * *b++;
        sum += *a++ * *b++;
        sum += *a++ * *b++;
        sum += *a++ * *b++;
    }
    return sum;
}

SMALL static int absolute(int x) { return x < 0 ? -x : x; }

/* shifts so that 128 (or 512) products of two values fit into 31 bits */
FAST static void scale(s16 *a, int n, s16 *b, int m, int bits)
{
    int i, top = 1, shift = 0;
    for (i = 0; i < n; i++)
        top |= absolute(a[i]);
    for (i = 0; i < m; i++)
        top |= absolute(b[i]);
    while (top >> shift >= 1 << bits)
        shift++;
    if (!shift)
        return;
    for (i = 0; i < n; i++)
        a[i] >>= shift;
    for (i = 0; i < m; i++)
        b[i] >>= shift;
}

/* likeness of two pieces, 32768 = the same */
SMALL static int likeness(int ab, u32 ra, u32 bb)
{
    u32 rb = root(bb), q;
    if (ab <= 0 || !ra || !rb)
        return 0;
    q = (u32)ab / ra;                                   /* at most rb */
    return q >= rb ? 32768 : (q << 15) / rb;
}

/* ---- listening ahead */

SMALL static const u32 *samples(int place)               /* both channels in one word */
{
    int i = place % RING;
    return (const u32 *)play_ring_audio + (i < 0 ? i + RING : i);
}

/* 64 samples: eight coarse values, two levels, one value for the attacks. The ring is a multiple of 64 only together with the 32 that remain, so the end is asked for every time */
FAST static void listen_64(void)
{
    int k, i, sum, change = 0, before = v.last_sample, place = v.front, n;
    const u32 *p = samples(place), *end = (const u32 *)play_ring_audio + RING;
    u32 mean;
    for (k = 0; k < 8; k++) {
        sum = 0;
        for (i = 0; i < 8; i++) {
            u32 w = *p++;
            int m = ((s16)w + ((int)w >> 16)) >> 1;
            if (p == end)
                p = (const u32 *)play_ring_audio;
            sum += m;
            change += absolute(m - before);
            before = m;
        }
        coarse[((place >> 3) + k) & (COARSE - 1)] = sum >> 3;
    }
    v.last_sample = before;
    for (k = 0; k < 2; k++) {                           /* level below about 400 Hz: two filters, then the root of the mean square of 6.5 ms */
        const s16 *c = &coarse[((place >> 3) + 4 * k) & (COARSE - 1)];
        int y = (c[0] + c[1] + c[2] + c[3]) << 2;       /* 16 times */
        v.low1 += (y - v.low1) * 215 >> 8;
        v.low2 += (v.low1 - v.low2) * 215 >> 8;
        y = v.low2 >> 4;
        n = (place >> 5) + k;
        v.square += (u32)(y * y) / 9 - v.squares[(u32)n % 9];
        v.squares[(u32)n % 9] = (u32)(y * y) / 9;
        level[n & (LEVELS - 1)] = root(v.square);
    }
    mean = 0;                                           /* attack: more than 2.2 times the change of the last 12 ms */
    for (k = 0; k < 8; k++)
        mean += v.rough[k];
    if (change > v.roughest)
        v.roughest = change;
    n = change * 80 > (int)(mean * 22) + 80 * 64 && change > v.roughest / 10;
    if (n && !v.was_attack)
        attack[(v.attacks++) & (ATTACKS - 1)] = place;
    v.was_attack = n;
    v.rough[place >> 6 & 7] = change;
    v.front = place + 64;
}

/* how much the level jumps up at i: the loudest of the next 33 ms against the mean of the last 20. Kept in rises[]; strong = more than a quarter above it */
FAST static void rise(int i)
{
    int k, top = 0, sum = 0;
    for (k = 0; k < 45; k++)
        if (level[(i + k) & (LEVELS - 1)] > top)
            top = level[(i + k) & (LEVELS - 1)];
    for (k = 1; k <= 28; k++)
        sum += level[(i - k) & (LEVELS - 1)];
    sum /= 28;
    rises[i & (LEVELS - 1)] = top - sum;
    strong[i & (LEVELS - 1)] = top * 4 > 5 * sum + 4;
}

/* A new possible kick: where does it begin, and which ones are kicks now? A kick is stronger than 0.7 times the usual ones of two seconds before and after */
FAST static void add_kick(int at, int jump)
{
    int k, i, m, first, place = at * 32 + 100, away = 1200;
    for (k = v.attacks - 1; k >= 0 && k >= v.attacks - ATTACKS; k--) {
        i = attack[k & (ATTACKS - 1)] - at * 32;
        if (i <= -500)
            break;
        if (i < 1500 && absolute(i - 300) < away) {
            away = absolute(i - 300);
            place = attack[k & (ATTACKS - 1)];
        }
    }
    k = v.found++;
    found[k & (FOUND - 1)].at = at;
    found[k & (FOUND - 1)].jump = jump;
    found[k & (FOUND - 1)].place = place;
    first = v.found > FOUND ? v.found - FOUND : 0;
    for (; k >= first && at - found[k & (FOUND - 1)].at < 2756; k--) {
        int top[3] = { 0, 0, 0 }, here = found[k & (FOUND - 1)].at;
        for (m = v.found - 1; m >= first && here - found[m & (FOUND - 1)].at < 2756; m--) {
            int j = found[m & (FOUND - 1)].jump;
            for (i = 0; i < 3; i++)
                if (j > top[i]) {
                    int x = top[i];
                    top[i] = j;
                    j = x;
                }
        }
        found[k & (FOUND - 1)].kick = found[k & (FOUND - 1)].jump * 10 > (top[2] ? top[1] : top[1] ? (top[0] + top[1]) / 2 : top[0]) * 7;
    }
}

/* the next possible kick: a jump that is not smaller than all others from 22 ms before to 43 ms behind it */
FAST static void look_for_kicks(void)
{
    int most = 20, end = (v.front >> 5) - 46;
    while (most-- && v.next_rise < end)
        rise(v.next_rise++);
    for (most = 40; most-- && v.next_level + 60 < v.next_rise; ) {
        int i = v.next_level++, k, j = rises[i & (LEVELS - 1)];
        if (j <= 0 || !strong[i & (LEVELS - 1)])
            continue;
        for (k = 1; k < 60 && rises[(i + k) & (LEVELS - 1)] <= j; k++)
            ;
        if (k < 60)
            continue;
        for (k = 1; k <= 30 && rises[(i - k) & (LEVELS - 1)] <= j; k++)
            ;
        if (k <= 30)
            continue;
        add_kick(i, j);
        v.next_level = i + 90;
    }
}

/* for touching, skipping or repeating an attack or the body of a kick; 32768 = 1 */
FAST static int penalty(int from, int to, int fade)
{
    int high = (from > to ? from : to) + fade, low = from < to ? from : to, k, worst = 0;
    for (k = v.found - 1; k >= 0 && k >= v.found - FOUND; k--) {
        int p = found[k & (FOUND - 1)].place;
        if (p + 8200 < low)
            break;
        if (!found[k & (FOUND - 1)].kick || p - 200 >= high)
            continue;
        if (p + 1300 > low)
            return 31130;
        if (p + 6600 > low)
            worst = 19660;
    }
    for (k = v.attacks - 1; k >= 0 && k >= v.attacks - ATTACKS; k--) {
        int p = attack[k & (ATTACKS - 1)];
        if (p + 900 <= low)
            break;
        if (p - 260 < high)
            return 26214;
    }
    return worst;
}

/* ---- comparing */

/* the best place between low and high for a jump from "from". middle = where it should land, spread = half the width of the preference, weight = its strength */
FAST static int search(int from, int low, int high, int middle, int spread, int weight, int *to)
{
    int n = FADE / 8, first = low >> 3, places = (high >> 3) - first, i, best = -100000, k;
    u32 ra, bb = 0;
    if (places <= 0)
        return best;
    if (places > (int)(sizeof two / 2) - n - 1)
        places = sizeof two / 2 - n - 1;
    for (i = 0; i < n; i++)
        one[i] = coarse[((from >> 3) + i) & (COARSE - 1)];
    for (i = 0; i < places + n; i++)
        two[i] = coarse[(first + i) & (COARSE - 1)];
    scale(one, n, two, places + n, 11);
    ra = root(product(one, one, n));
    for (i = 0; i < n; i++)
        bb += two[i] * two[i];
    for (i = 0; i < places; i++) {
        int place = (first + i) * 8 + (from & 7), off = (place - middle) * 256 / spread, c;
        c = likeness(product(one, two + i, n), ra, bb) - (off * off >> 8) * weight / 256;
        if (c > best) {
            best = c;
            *to = place;
        }
        k = two[i + n];
        bb += k * k - two[i] * two[i];
    }
    return best;
}

/* the exact place near "to", at the full sampling rate, with 512 samples from the middle of the fade */
FAST static int refine(int from, int to)
{
    int i, best = 0, value = -1, middle = (FADE - 512) / 2;
    const u32 *p = samples(from + middle), *end = (const u32 *)play_ring_audio + RING;
    u32 bb = 0, ra;
    for (i = 0; i < 512; i++) {
        u32 w = *p++;
        if (p == end)
            p = (const u32 *)play_ring_audio;
        one[i] = ((s16)w + ((int)w >> 16)) >> 1;
    }
    p = samples(to + middle - 10);
    for (i = 0; i < 533; i++) {
        u32 w = *p++;
        if (p == end)
            p = (const u32 *)play_ring_audio;
        two[i] = ((s16)w + ((int)w >> 16)) >> 1;
    }
    scale(one, 512, two, 533, 10);
    ra = root(product(one, one, 512));
    for (i = 0; i < 512; i++)
        bb += two[i] * two[i];
    for (i = 0; i < 21; i++) {
        int c = likeness(product(one, two + i, 512), ra, bb);
        if (c > value) {
            value = c;
            best = i;
        }
        bb += two[i + 512] * two[i + 512] - two[i] * two[i];
    }
    return to - 10 + best;
}

/* ---- planning */

/* not more than a few seconds away, so 32 bits are enough */
SMALL static int platter_at(int s) { return v.platter + ((s - v.now) * v.speed >> 11); }
SMALL static int time_of(int place) { return v.now + (place - v.platter) * 2048 / v.speed; }

FAST static void order(int s, int to, int fade)
{
    volatile struct jump *j = &v.queue[v.put & 3];
    j->s = s;
    j->from = v.rd + s - v.t;
    j->to = to;
    j->fade = fade;
    v.put++;
    v.t = s + fade;
    v.rd = to + fade;
}

SMALL static int cube(int x) { return (x * x >> 15) * x >> 15; }      /* 32768 = 1 */

FAST static void plan(void)
{
    int way = v.speed > 2048 ? 1 : -1, k = 0, p, off, late, need, from, to, c, low, high, aim, drift;

    if (v.put - v.got >= 3)
        return;
    if (v.refining) {                                   /* in a pass of its own, because it takes as long as a search */
        v.refining = 0;
        if (v.best_s > v.t && v.best_s > v.now + LEAD / 2) {
            to = v.best_to;
            if (v.best_fade == FADE)
                to = refine(v.rd + v.best_s - v.t, to);
            order(v.best_s, to, v.best_fade);
        }
        v.s = v.due > v.t ? v.due : v.t;
        return;
    }
    if (v.anchoring) {                                  /* the last jump before a kick: tries several moments */
        int i = v.try_s;
        if (i < v.last + CUT - FADE) {
            v.try_s += 330;
            from = v.rd + i - v.t;
            to = v.kick - v.due + i;
            if ((to > from ? to : from) + FADE + 200 > v.front)
                return;
            c = search(from, to - TOLERANCE, to + TOLERANCE, to, TOLERANCE, 3932, &k);
            if (k < to - TOLERANCE)
                k = to - TOLERANCE;
            if (k > to + TOLERANCE)
                k = to + TOLERANCE;
            c -= penalty(from, k, FADE);
            if (c > v.best) {
                v.best = c;
                v.best_s = i;
                v.best_to = k;
                v.best_fade = FADE;
            }
            return;
        }
        v.anchoring = 0;
        v.refining = 1;
        return;
    }
    if (v.s < v.now + LEAD)
        v.s = v.now + LEAD;
    if (v.s > v.now + LEAD + 9000)
        return;
    v.s += 440;
    c = platter_at(v.s > v.t ? v.s : v.t);
    for (k = v.found - 1, p = -1; k >= 0 && k >= v.found - FOUND && found[k & (FOUND - 1)].place > c; k--)
        if (found[k & (FOUND - 1)].kick)
            p = found[k & (FOUND - 1)].place;           /* the first one that the platter has not reached at that time */
    if (p >= 0) {
        v.kick = p;
        v.due = time_of(p);
        v.last = v.t + p - v.rd;
        v.last = (v.last < v.due ? v.last : v.due) - 40 - CUT - MARGIN;      /* after this it is too late */
        if (v.s >= v.last - 5000) {
            if (absolute(v.rd + v.due - v.t - p) <= TOLERANCE) {
                v.s = v.due;                            /* it is in place already */
                return;
            }
            v.best = 16384;
            v.best_s = v.last;
            v.best_to = p - v.due + v.last;
            v.best_fade = CUT;
            v.try_s = v.s < v.last ? v.s : v.last;
            if (v.try_s < v.t + 200)
                v.try_s = v.t + 200;
            v.anchoring = 1;
            return;
        }
    }
    from = v.rd + v.s - v.t;
    off = from - platter_at(v.s);
    late = -off * way;
    if (v.s - v.t < 1300 || (p >= 0 && v.s + FADE + 400 > v.last - 2000 && late < LIMIT))
        return;
    need = late + REACH * 3 / 10;
    need = need <= 0 ? 0 : need >= LIMIT + REACH * 3 / 10 ? 32768 : (need << 15) / (LIMIT + REACH * 3 / 10);
    low = way > 0 ? (off + 180 > -REACH ? off + 180 : -REACH) : -REACH;                 /* a jump of at least 4 ms, and against the drift */
    high = way > 0 ? REACH : (off - 180 < REACH ? off - 180 : REACH);
    if (need < 4915 || high - low < 40)
        return;
    drift = absolute(v.speed - 2048);
    aim = 5512 * drift / 2048;                          /* land ahead of the platter by half of what will be lost until the next jump */
    aim = way * (aim < REACH * 6 / 10 ? aim : REACH * 6 / 10);
    k = platter_at(v.s);
    if (k + high + FADE + 200 > v.front || from + FADE + 200 > v.front)
        return;
    c = search(from, k + low, k + high, k + aim, REACH, 9830, &to);
    /* the preference has only chosen the place; what counts now is the likeness alone */
    off = (to - k - aim) * 256 / REACH;
    c += (off * off >> 8) * 9830 / 256;
    c -= penalty(from, to, FADE);
    if (c >= 32276 - (24576 * cube(need) >> 15) || late > LIMIT * 16 / 10) {
        v.best_s = v.due = v.s;
        v.best_to = to;
        v.best_fade = FADE;
        v.refining = 1;
    }
}

/* ---- the timer */

SMALL static int nearest(int words, int place)           /* place in the audio of a pointer of the DSP, near the last one that is known */
{
    int d = words / 2 - place % RING;
    d %= RING;
    if (d > RING / 2)
        d -= RING;
    if (d < -RING / 2)
        d += RING;
    return place + d;
}

SMALL static int pointer(int a)                          /* two words that may change while they are read */
{
    int high, low;
    do {
        high = DSP(a);
        low = DSP(a + 1);
    } while (high != DSP(a));
    return high << 16 | low;
}

/* jumps to the platter at once, as the original does: the plans have come too late for some time */
FAST static void force(void)
{
    int away = nearest(pointer(READ) - pointer(RING_START), 0) - nearest(pointer(POSITION) - pointer(RING_START), 0);
    if (away > RING / 2)
        away -= RING;
    if (away < -RING / 2)
        away += RING;
    if (absolute(away) < LIMIT * 5 / 2) {               /* 45 ms */
        DSP(COUNT) = 4000;                              /* everything is fine. Without this, the DSP would jump by itself after half a second */
        return;
    }
    DSP(JUMP) = 0;
    DSP(FADE_BITS) = 10;
    DSP(FADE_AT) = SECOND - FADE;
    DSP(COUNT) = SECOND - FADE;
    v.busy = FADE / 44 + 3;
    v.forced = v.lost = 1;
    v.synced = 0;
    v.late++;
}

FAST static void tick(void)
{
    if (!v.on)
        return;
    if (v.busy) {
        if (DSP(JUMP) && DSP(COUNT) < DSP(FADE_AT))     /* the DSP was just counting: once more */
            DSP(COUNT) = DSP(FADE_AT);
        if (--v.busy)
            return;
        if (!v.forced) {
            v.got++;
            v.done++;
        }
        v.forced = 0;
    }
    if (!v.synced)
        return;
    if (v.put != v.got) {
        volatile struct jump *j = &v.queue[v.got & 3];
        int at = nearest(pointer(READ) - pointer(RING_START), j->from), past = at - j->from;
        if (past > 400) {
            v.late++;                                   /* missed */
            v.lost = 1;
            v.synced = 0;
        } else if (past >= -22) {
            DSP(FADE_BITS) = j->fade == CUT ? 8 : 10;
            DSP(FADE_AT) = SECOND - j->fade;
            DSP(JUMP) = 2 * (j->to - j->from);
            DSP(COUNT) = SECOND - j->fade;
            v.busy = j->fade / 44 + 3;
            return;
        }
    }
    if (DSP(COUNT) > 8000 && DSP(COUNT) < 20000)
        force();
}

/* called instead of tick_rotate_tasks. Runs from flash, because the timer is already running before the code has been copied */
void vn_tick(int exinf)
{
    tick_rotate_tasks(exinf);
    if (v.ready == READY)
        tick();
}

/* ---- the main loop */

static const u16 original_table[17] = { 8820, 8820, 8820, 8820, 8820, 7056, 5880, 5040, 4410, 3920, 3528, 3207, 2940, 2714, 2520, 2352, 2205 };

static void leave(void)
{
    int i;
    v.on = v.synced = 0;
    for (i = 0; i < 17; i++)
        DSP(TABLE + i) = original_table[i];
    DSP(JUMP) = 0;
    DSP(FADE_BITS) = 10;
    DSP(FADE_AT) = SECOND - FADE;
}

static void begin(void)
{
    int i, start = pointer(RING_START);
    v.on = v.synced = v.lost = 0;
    v.forced = 0;
    v.busy = v.anchoring = v.refining = v.found = v.attacks = v.square = v.low1 = v.low2 = v.roughest = 0;
    v.put = v.got = 0;
    for (i = 0; i < 9; i++)
        v.squares[i] = 0;
    for (i = 0; i < 8; i++)
        v.rough[i] = 0;
    v.was_attack = 1;
    v.platter = (pointer(POSITION) - start) / 2 + RING;
    v.sound = nearest(pointer(READ) - start, v.platter);
    v.now = v.t = v.s = 0;
    v.rd = v.sound;
    v.front = (v.sound < v.platter ? v.sound : v.platter) + 2048 & ~63;
    v.next_rise = v.next_level = (v.front >> 5) + 32;
    v.last_sample = 0;
    for (i = 0; i < 17; i++)
        DSP(TABLE + i) = 22050;
    DSP(JUMP) = 0;
    v.synced = 1;
    v.on = 1;
}

/* the sound is somewhere else than planned, because a jump was missed or the DSP has made one. What is known about the music stays */
static void again(int sound, int platter)
{
    v.synced = 0;
    v.now += (platter - v.platter) * 2048 / v.speed;
    v.sound = sound;
    v.platter = platter;
    v.t = v.s = v.now;
    v.rd = sound;
    v.put = v.got = v.anchoring = v.refining = v.lost = 0;
    v.synced = 1;
}

/* in every pass of the main loop */
void pitch_step(void)
{
    int start, platter, sound, i, enough;
    if (v.ready != READY)
        return;
    v.speed = (s16)DSP(SPEED);
    if (!setting(SET_LOCK) && prop_get(0x0C) == 1 && dsp_program == 0 && DSP(LOCK) && platter_follow && platter_lock_count >= 41 && v.speed >= 1700 && v.speed <= 2400
        && !(DSP(0xB4) & 0x600) && DSP(0x8B) == 0x6220) {       /* not paused, no jump of the player, and not the short loop that is played when there is no audio */
        if (!v.on) {
            begin();
            return;
        }
    } else {
        if (v.on)
            leave();
        return;
    }
    start = pointer(RING_START);
    platter = nearest(pointer(POSITION) - start, v.platter);
    if (platter - v.platter > 20000 || platter < v.platter - 200) {     /* another place: cue point, search, next track */
        begin();
        return;
    }
    if (v.busy)
        return;                                         /* during a jump there are two sounds. The next pass will do */
    sound = nearest(pointer(READ) - start, v.sound);
    i = v.put == v.got ? v.t + sound - v.rd : v.queue[v.got & 3].s + sound - v.queue[v.got & 3].from;
    if (v.lost || absolute(i - v.now - (platter - v.platter) * 2048 / v.speed) > 300) {
        if (!v.busy)                                    /* it may have begun in between */
            again(sound, platter);
        return;
    }
    v.now = i;
    v.sound = sound;
    v.platter = platter;
    enough = platter + (play_ahead < 230 ? play_ahead - 5 : 225) * 588;
    for (i = 0; i < 8 && v.front + 64 < enough; i++)    /* 700 of these pieces are played in a second */
        listen_64();
    look_for_kicks();
    if (i < 8 && v.front - platter > SECOND)            /* one thing at a time: keys and display wait for this */
        plan();
}

/* how long one pass of the main loop takes: keys, display and platter are served once in every pass. For the measurement page */
u32 main_get_ticks(void);                               /* unit 2 ms */
static struct { u32 begun, last, passes, longest; } loop LARGE;

void loop_pass(void)
{
    u32 now = main_get_ticks();
    if (now - loop.last > loop.longest)
        loop.longest = now - loop.last;
    loop.last = now;
    loop.passes++;
}

/* mean in 0.1 ms, longest one in ms, since the last question */
int loop_figures(int *longest)
{
    int mean = loop.passes ? (loop.last - loop.begun) * 20 / loop.passes : 0;
    *longest = loop.longest * 2;
    loop.begun = loop.last;
    loop.passes = loop.longest = 0;
    return mean;
}

int pitch_figures(int *late)                            /* jumps since the last question, and those that came too late; -1 = not in use */
{
    int n = v.done;
    *late = v.late;
    v.done = v.late = 0;
    return v.on ? n : -1;
}

/* ---- the program of the DSP. Called instead of dsp_load_sections, before the DSP is started. Where a new piece begins, the changed program looks whether the ARM processor
   has written a jump (word C4). If so, the piece begins that far from the sound, otherwise at the platter, as before. See analysis/pitchlock/compare.py */
extern u8 fast_load[], fast_start[], fast_end[];

void vn_dsp_load(const u32 *table)
{
    static const u16 stub[32] = {
        0xF7B8, 0x11F8, JUMP, 0xF84D, STUB + 29, 0x76F8, JUMP, 0, 0x56F8, 0x7042, 0xF600, 0x4EF8, 0x704A, 0x54F8, 0x7048, 0xF843, STUB + 21, 0x50F8, 0x704C, 0xF073, STUB + 29,
        0x56F8, 0x704A, 0x54F8, 0x7044, 0xF842, STUB + 31, 0x50F8, 0x704E, 0x4EF8, 0x704A, 0xFC00 };
    u32 *to = (u32 *)fast_start;
    const u32 *from = (const u32 *)fast_load;
    int i;
    v.ready = 0;
    v.on = 0;
    while (to < (u32 *)fast_end)
        *to++ = *from++;
    v.ready = READY;
    dsp_load_sections(table);
    if (table != dsp_fx_sections || DSP(PATCHED) != 0x4EF8 || DSP(PATCHED + 1) != 0x704A)
        return;
    for (i = 0; i < 32; i++)
        DSP(STUB + i) = stub[i];
    DSP(PATCHED) = 0xF074;                              /* CALL */
    DSP(PATCHED + 1) = STUB;
}
