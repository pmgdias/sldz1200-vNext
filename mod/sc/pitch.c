/* SC processor: a better PITCH LOCK (method D of docs/pitch-lock.md). The FUNCTION menu can bring back the original's.

   With pitch lock the DSP plays at normal speed and has to jump to the place of the platter from time to time. The original jumps blindly and hits about half of all kick
   drums. Here the ARM processor listens ahead in the audio that is already in memory, and chooses jumps where the wave repeats itself, away from attacks. The last jump
   before every kick puts this kick at its exact place.

   Four parts:
   - listen_64(): in the main loop. Makes a coarse copy of the next three seconds and finds attacks, and places where a kick may begin.
   - detect(): in the main loop. Learns the kick of the song and finds it everywhere, see "which sounds are kicks".
   - plan(): in the main loop. Decides where the next jump begins and how far it goes, up to a quarter of a second in advance.
   - vn_tick(): in the interrupt of the 1 ms timer. Gives a jump to the DSP when the sound has arrived there.

   One pass of the main loop can take 25 ms and more, most of it for drawing, and in that time the four tasks take turns of 1 ms. So every pass does what is left to do, for up to a
   third of the time that everything else has taken, and not a fixed number of steps; and during this time the main loop keeps its turn. As long as nothing is known about the music,
   and for some seconds after a jump that came too late, the DSP jumps by itself exactly as in the original.

   What has to be fast runs from internal RAM (section .fast, see link.ld), because the processor waits about 20 clocks for every instruction from flash and 12 for every access to
   SDRAM, where the stack is. That includes the division of the compiler's library, which is in flash: use ratio() instead.

   Places in the audio are counted in samples since the start and never wrap ("place"); time is counted in samples that have been heard ("s"). The ring in memory has 882,000 samples. */
#include "ui.h"

typedef signed short s16;
#define SMALL __attribute__((always_inline)) inline
#define RARE __attribute__((noinline))                   /* stays in flash: internal RAM is nearly full */
#pragma GCC optimize ("O2")
#define FASTDATA __attribute__((section(".bss.fast")))  /* internal RAM */
#define LARGE __attribute__((section(".bss.large")))        /* the end of the heap, see hooks.py */

/* original program */
void tick_rotate_tasks(int exinf);                      /* every ms: the next task gets its turn; ends the two boosts */
extern volatile u32 boost_main_until, boost_play_until; /* after a key, the main loop or the player goes before the others until then; 0 = no */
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
#define REACH 150                                       /* 3.4 ms: a jump may land so far from the platter. With 450, as in 1.1.006, fewer kicks stay untouched, see docs/pitch-lock.md */
#define LIMIT 800
#define LEAD 1800                                       /* 40 ms: plans have to be ready so long before */
#define MARGIN 60                                       /* the timer comes every 44 samples */

#define READY 0x50495443
#define COARSE 32768                                    /* one value for 8 samples: 5.9 s */
#define LOW 8192                                        /* one value for 32 samples (a "step"): 5.9 s of the sound below 400 Hz */
#define RISES 128                                       /* steps: 93 ms */
#define FOUND 128
#define KICKS 64
#define ATTACKS 256
#define AGAIN 1000                                      /* ms until the next attempt after a late jump, twice as long every time, */
#define LONGEST 16000                                   /* up to this */
#define MOST 8                                          /* ms in one pass of the main loop. The original lets the player keep its turn for 50 ms after a key */

struct jump { int s, from, to, fade; };                 /* at time s, from the place "from" to the place "to" */

static struct {
    u32 ready;                                          /* READY = the code has been copied to internal RAM */
    u16 late, done;                                     /* for the measurement page; test_pitch.py reads the first one here */
    volatile u8 on;                                     /* the timer may work */
    volatile u8 synced, lost;                           /* lost: a jump came too late, the plans have to be made again */
    volatile u8 taken;                                  /* 1 = the jumps are planned here, 0 = the DSP makes them as in the original */
    volatile u8 alone;                                  /* the main loop keeps its turn */
    u8 anchoring;
    volatile u32 ms;                                    /* counted by the timer */
    u32 ended, resume, since;                           /* end of the last pass; when to try again; when the jumps were taken over */
    int hold;                                           /* how long to wait after the next late jump */
    int mark, mark_platter;                             /* front and platter when the listening began */
    u32 asked, worked;                                  /* for the measurement page: ms at the last question, ms spent here */
    volatile u32 planned;                               /* and ms with taken = 1 */
    int now;                                            /* time, */
    int sound, platter;                                 /* and the two places at this time */
    int t, rd;                                          /* the last planned jump ends at this time and place */
    int s;                                              /* up to this time everything has been decided */
    int front;                                          /* analysed up to here */
    int last_sample, speed;
    int low1, low2, band1, band2, band3, band4;         /* filters: below 400 Hz, and from 100 to 600 Hz */
    u32 after, earlier;                                 /* sums of energy[]: of the last 14 steps, and of the 28 before them */
    int rough[8], roughest, was_attack;                 /* the last eight means of the change from sample to sample */
    int found, attacks, kicks;                          /* numbers of entries so far */
    int start, next_rise;                               /* the first step after the beginning; the first one where a rise may be */
    int least, risen;                                   /* a kick rises more than this; the last step that did */
    int learned, tried, heard;                          /* 1 = there is a pattern; steps when a better one was looked for, and when a kick was heard last */
    int in_vain;                                        /* attempts to learn one, 2 at most */
    int active, fresh;                                  /* 1 = the kicks come from the pattern; until then their number in fresh_kick[] */
    int scan, pending, pending_value, hit;              /* the pattern has been compared up to here; the best place so far; a place that is decided. -1 = none */
    int blocked;                                        /* the last kick */
    int reference;                                      /* 1 = the first kick has been stored */
    int choices, one_of, other;                         /* learning: these two are compared next. choices = 0: not learning */
    int best, best_to, best_from, best_s, best_fade, try_s, kick, due, last;
    volatile struct jump queue[4];                      /* "from" within the ring */
    volatile u32 put, got;
    volatile int busy;                                  /* ticks until the last jump is over */
    u16 table[17];                                      /* original_table: the DSP's own jumps */
    int refining;                                       /* 1 = the exact place for the best attempt is still to be found */
} v FASTDATA;
static s16 one[520] FASTDATA, two[560] FASTDATA;        /* pieces that are compared */
static s16 half[352] FASTDATA;                          /* the same at half the rate */
static u32 energy[64] FASTDATA;                         /* from 100 to 600 Hz, for every step */
static s16 rises[RISES] FASTDATA;                       /* how much its level jumps up there */
static s16 coarse[COARSE] LARGE;
static s16 low[LOW] LARGE;
static struct { int at, jump; } found[FOUND] LARGE;     /* places where a kick may begin, in steps */
static int kick[KICKS] LARGE;                           /* places of the kicks */
static int fresh_kick[KICKS] LARGE;                     /* the same with a new pattern, until it has been compared with everything in front of the platter */
static u32 rising[LOW / 32] LARGE;                      /* one bit for every step: a kick may begin 3 to 11 steps later */
static struct { int at, jump, known; u32 alike; } choice[8] LARGE;
static int attack[ATTACKS] LARGE;

/* ---- arithmetic */

/* 60 clocks: one bit of the result after the other, three instructions for each */
FAST static u32 root(u32 x)
{
    u32 r = 1u << 30, t = 3u << 30;
    asm("cmp %0, %1\n\tsubcs %0, %0, %1\n\tadc %1, %2, %1, lsl #1\n"
        ".set bit, 2\n"
        ".rept 15\n"
        "cmp %0, %1, ror #bit\n"
        "subcs %0, %0, %1, ror #bit\n"
        "adc %1, %2, %1, lsl #1\n"
        ".set bit, bit + 2\n"
        ".endr" : "+&r"(x), "+&r"(r) : "r"(t) : "cc");
    return r & ~t;
}

/* a / b for results below 65536: 48 clocks, the function of the library needs more than 1,000 from flash */
SMALL static u32 ratio(u32 a, u32 b)
{
    u32 q = 0, t;
    asm(".set bit, 15\n"
        ".rept 16\n"
        "rsbs %2, %3, %0, lsr #bit\n"
        "subcs %0, %0, %3, lsl #bit\n"
        "adc %1, %1, %1\n"
        ".set bit, bit - 1\n"
        ".endr" : "+r"(a), "+r"(q), "=&r"(t) : "r"(b) : "cc");
    return q;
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
RARE static void without_pattern(void);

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
FAST static int likeness(int ab, u32 ra, u32 bb)
{
    u32 rb = root(bb), q;
    if (ab <= 0 || !ra || !rb)
        return 0;
    q = ratio(ab, ra);                                  /* at most rb */
    return q >= rb ? 32768 : ratio(q << 15, rb);
}

/* ---- listening ahead */

SMALL static const u32 *samples(int place)               /* both channels in one word */
{
    int i = place % RING;
    return (const u32 *)play_ring_audio + (i < 0 ? i + RING : i);
}

SMALL static void rise(int n);

/* the means of both channels */
FAST static void mono(s16 *to, int place, int n)
{
    const u32 *p = samples(place), *end = (const u32 *)play_ring_audio + RING;
    for (; n; n--) {
        u32 w = *p++;
        *to++ = (((int)(w << 16) >> 16) + ((int)w >> 16)) >> 1;
        if (p == end)
            p = (const u32 *)play_ring_audio;
    }
}

/* eight samples from SDRAM: adds up the means of both channels, and how much they change from one to the next. 8 clocks for a sample and the access */
SMALL static const u32 *eight(const u32 *p, int *sum, int *change, int *before)
{
    asm volatile(".macro one_sample now, last\n"
        "mov r7, \\now, lsl #16\n"
        "mov \\now, \\now, asr #16\n"
        "add \\now, \\now, r7, asr #16\n"
        "mov \\now, \\now, asr #1\n"
        "add %1, %1, \\now\n"
        "subs r7, \\now, \\last\n"
        "addpl %2, %2, r7\n"
        "submi %2, %2, r7\n"
        ".endm\n"
        ".rept 2\n"
        "ldmia %0!, {r3-r6}\n"
        "one_sample r3, %3\n"
        "one_sample r4, r3\n"
        "one_sample r5, r4\n"
        "one_sample r6, r5\n"
        "mov %3, r6\n"
        ".endr\n"
        ".purgem one_sample" : "+r"(p), "+r"(*sum), "+r"(*change), "+r"(*before) : : "r3", "r4", "r5", "r6", "r7", "cc", "memory");
    return p;
}

/* 64 samples: eight coarse values, two steps, one value for the attacks */
FAST static void listen_64(void)
{
    int k, i, sum, change = 0, before = v.last_sample, place = v.front, n;
    const u32 *p = samples(place), *end = (const u32 *)play_ring_audio + RING;
    s16 *to = &coarse[(place >> 3) & (COARSE - 1)];
    static s16 c[8] FASTDATA;                           /* the stack would be slower */
    u32 mean;
    int band1 = v.band1, band2 = v.band2, band3 = v.band3, band4 = v.band4;
    for (k = 0; k < 8; k++) {
        sum = 0;
        p = eight(p, &sum, &change, &before);           /* the ring can be divided by eight, but not by 64 */
        if (p == end)
            p = (const u32 *)play_ring_audio;
        *to++ = c[k] = sum >> 3;                        /* the place is a multiple of 64, so this never goes beyond the end */
    }
    v.last_sample = before;
    for (k = 0; k < 2; k++) {
        int y = (c[4 * k] + c[4 * k + 1] + c[4 * k + 2] + c[4 * k + 3]) << 2;               /* 16 times */
        v.low1 += (y - v.low1) * 215 >> 8;
        v.low2 += (v.low1 - v.low2) * 215 >> 8;
        n = (place >> 5) + k;
        low[n & (LOW - 1)] = v.low2 >> 4;
        sum = 0;
        for (i = 0; i < 4; i++) {                       /* two high passes of 100 Hz and two low passes of 600 Hz */
            y = c[4 * k + i] << 4;
            band1 += (y - band1) * 28 >> 8;
            y -= band1;
            band2 += (y - band2) * 28 >> 8;
            y -= band2;
            band3 += (y - band3) * 127 >> 8;
            band4 += (band3 - band4) * 127 >> 8;
            y = band4 >> 6;
            sum += y * y >> 2;
        }
        energy[n & 63] = sum;
        rise(n);
    }
    v.band1 = band1;
    v.band2 = band2;
    v.band3 = band3;
    v.band4 = band4;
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

/* A kick sweeps from about 500 down to 50 Hz, a bass note does not. So between 100 and 600 Hz the level of the next 10 ms jumps up most, compared with the last 20, where a kick
   begins. A place where it does so more than anywhere within 32 ms may be one */
SMALL static void rise(int n)                          /* a part of listen_64(), so that nothing has to be stored on the stack */
{
    int i = n - 13, k, j;
    u32 middle = energy[(n - 14) & 63], *word = &rising[(i - 11) >> 5 & (LOW / 32 - 1)], bit = 1u << ((i - 11) & 31);
    v.after += energy[n & 63] - middle;
    v.earlier += middle - energy[(n - 42) & 63];
    /* energy[] is empty at the beginning. That is no silence before the music, so the first places do not count */
    j = i < v.start + 42 || v.after * 2 <= v.earlier ? 0 : (int)(root(v.after / 14) - root(v.earlier / 28));
    rises[i & (RISES - 1)] = j;
    if (j > v.least)
        v.risen = i;
    *word = v.risen >= i - 8 ? *word | bit : *word & ~bit;
    i -= 44;
    j = rises[i & (RISES - 1)];
    if (j <= 0 || i < v.next_rise)
        return;
    for (k = 1; k <= 44; k++)
        if (rises[(i + k) & (RISES - 1)] > j || rises[(i - k) & (RISES - 1)] > j)
            return;
    found[v.found & (FOUND - 1)].at = i;
    found[v.found++ & (FOUND - 1)].jump = j;
    v.next_rise = i + 44;
    if (!v.active)
        without_pattern();
}

/* for touching, skipping or repeating an attack or the body of a kick; 32768 = 1 */
FAST static int penalty(int from, int to, int fade)
{
    int high = (from > to ? from : to) + fade, first = from < to ? from : to, k, worst = 0;
    for (k = v.kicks - 1; k >= 0 && k >= v.kicks - KICKS; k--) {
        int p = kick[k & (KICKS - 1)];
        if (p + 8200 < first)
            break;
        if (p - 200 >= high)
            continue;
        if (p + 1300 > first)
            return 31130;
        if (p + 6600 > first)
            worst = 19660;
    }
    for (k = v.attacks - 1; k >= 0 && k >= v.attacks - ATTACKS; k--) {
        int p = attack[k & (ATTACKS - 1)];
        if (p + 900 <= first)
            break;
        if (p - 260 < high)
            return 26214;
    }
    return worst;
}

/* ---- comparing */

/* the best place between low and high for a jump from "from". middle = where it should land, spread = half the width of the preference, weight = its strength.
   First every 16 samples with pieces at half the rate, then every 8 samples around the best one */
FAST static int search(int from, int low, int high, int middle, int spread, int weight, int *to)
{
    int n = FADE / 8, first = low >> 3, places = (high >> 3) - first, i, best = -100000, at = 0, end, c, k, inverse = ratio(256 << 12, spread);
    u32 ra, bb = 0;
    if (places <= 0)
        return best;
    if (places > (int)(sizeof two / 2) - n - 1)
        places = sizeof two / 2 - n - 1;
    k = (from >> 3) & (COARSE - 1);
    for (i = 0; i < n; i++)
        one[i] = coarse[(k + i) & (COARSE - 1)];
    k = first & (COARSE - 1);
    for (i = 0; i < places + n + 1; i++)
        two[i] = coarse[(k + i) & (COARSE - 1)];
    scale(one, n, two, places + n + 1, 11);
    middle -= from & 7;

    for (i = 0; i < n / 2; i++)
        half[i] = one[2 * i] + one[2 * i + 1];
    end = (places + n + 1) / 2;
    for (i = 0; i < end; i++)
        half[n / 2 + i] = two[2 * i] + two[2 * i + 1];
    ra = root(product(half, half, n / 2));
    for (i = 0; i < n / 2; i++)
        bb += half[n / 2 + i] * half[n / 2 + i];
    for (i = 0; 2 * i < places; i++) {
        int off = ((first + 2 * i) * 8 - middle) * inverse >> 12;
        c = likeness(product(half, half + n / 2 + i, n / 2), ra, bb) - (off * off >> 8) * weight / 256;
        if (c > best) {
            best = c;
            at = 2 * i;
        }
        k = half[n + i];
        c = half[n / 2 + i];
        bb += k * k - c * c;
    }

    best = -100000;
    ra = root(product(one, one, n));
    end = at + 2 < places ? at + 2 : places;
    for (i = at ? at - 1 : 0; i < end; i++) {
        int off = ((first + i) * 8 - middle) * inverse >> 12;
        c = likeness(product(one, two + i, n), ra, product(two + i, two + i, n)) - (off * off >> 8) * weight / 256;
        if (c > best) {
            best = c;
            *to = (first + i) * 8 + (from & 7);
        }
    }
    return best;
}

/* where in two[] is the sound most like the n values of one[]? Looks at the first "places" ones; both have to be scaled, and two[] needs n + places values */
FAST static int align(int n, int places, int *value)
{
    int i, best = 0, most = -1;
    u32 ra = root(product(one, one, n)), bb = product(two, two, n);
    for (i = 0; i < places; i++) {
        int c = likeness(product(one, two + i, n), ra, bb);
        if (c > most) {
            most = c;
            best = i;
        }
        bb += two[i + n] * two[i + n] - two[i] * two[i];
    }
    *value = most;
    return best;
}

/* the exact place near "to", at the full sampling rate, with 512 samples from the middle of the fade */
FAST static int refine(int from, int to)
{
    int value, middle = (FADE - 512) / 2;
    mono(one, from + middle, 512);
    mono(two, to + middle - 10, 533);
    scale(one, 512, two, 533, 10);
    return to - 10 + align(512, 21, &value);
}

/* ---- which sounds are kicks

   In most songs with a steady beat, all kicks are the same recording. So the places in found[] of the last four seconds are compared with each other, below 400 Hz. The largest group of
   equal ones, counted by how much the level jumps up, is the kick, and the strongest member the pattern. From then on the pattern is compared with the music at every second
   step. That also finds kicks behind a bass note, and always the same point of the kick, while a search for attacks may find a hat or a clap instead. Until a pattern is known, and in
   music without one, the largest rises count as kicks. The numbers come from tests with 529 songs, see docs/pitch-lock.md, "Real music". */

#define PATTERN 128                                     /* steps: 93 ms */
#define BEFORE 7                                        /* the pattern begins so many steps before the rise */
#define EARLY 100                                       /* samples: the filters are about 2 ms late */
#define SAME 27853                                      /* 0.85: two sounds are the same */
#define HEARD 22938                                     /* 0.7: the pattern is in the music */
#define PAUSE 100                                       /* steps: 73 ms until the next kick. In a fast breakbeat they follow each other after 86 */

static s16 pattern[PATTERN / 2] LARGE;                   /* means of two steps, as everything that is compared here: half the work, and as good */
static s16 reference[FADE / 8] LARGE;                   /* the first kick at 1/8 of the sampling rate */

FAST static void copy(s16 *to, const s16 *from, int at, int n)
{
    for (; n; n--)
        *to++ = from[at++ & (COARSE - 1)];
}

FAST static void pairs(s16 *to, int at, int n)
{
    for (; n; n--, at += 2)
        *to++ = (low[at & (LOW - 1)] + low[(at + 1) & (LOW - 1)]) >> 1;
}

/* the kicks behind the platter stay, those in front of it are looked for again */
RARE static void forget(int place)
{
    while (v.kicks && kick[(v.kicks - 1) & (KICKS - 1)] > place)
        v.kicks--;
}

/* the first entry of the last four seconds in found[] */
RARE static int recent(void)
{
    int k = v.found, from = (v.front >> 5) - 5512;
    while (k > 0 && k > v.found - FOUND && found[(k - 1) & (FOUND - 1)].at > from)
        k--;
    return k;
}

/* no pattern: a kick is a rise of more than 0.7 times the second largest one of four seconds */
RARE static void without_pattern(void)
{
    int k, first = recent(), most = 0, second = 0;
    for (k = first; k < v.found; k++) {
        int j = found[k & (FOUND - 1)].jump;
        if (j > most) {
            second = most;
            most = j;
        } else if (j > second)
            second = j;
    }
    forget(v.platter);
    for (k = first; k < v.found; k++) {
        int p = found[k & (FOUND - 1)].at * 32 - EARLY;
        if (p > v.platter && found[k & (FOUND - 1)].jump * 10 > (second ? second : most) * 7)
            kick[v.kicks++ & (KICKS - 1)] = p;
    }
}

/* the eight strongest places of the last four seconds, in their order. 0 = not worth comparing them */
RARE static int choose(void)
{
    int k, i, n = 0, now = v.front >> 5, top[3] = { 0, 0, 0 }, limit, known = 0, unknown = 0, weakest = -1;
    for (k = recent(); k < v.found; k++) {
        int at = found[k & (FOUND - 1)].at, jump = found[k & (FOUND - 1)].jump;
        if (at >= now - PATTERN - 14)
            break;
        if (n == 8) {                                   /* the weakest one goes */
            if (weakest < 0)
                for (weakest = 0, i = 1; i < 8; i++)
                    if (choice[i].jump < choice[weakest].jump)
                        weakest = i;
            if (choice[weakest].jump >= jump)
                continue;
            for (i = weakest; i < 7; i++) {
                choice[i].at = choice[i + 1].at;
                choice[i].jump = choice[i + 1].jump;
            }
            n = 7;
            weakest = -1;
        }
        choice[n].at = at;
        choice[n++].jump = jump;
    }
    for (k = 0; k < n; k++) {
        int j = choice[k].jump;
        for (i = 0; i < 3; i++)
            if (j > top[i]) {
                int x = top[i];
                top[i] = j;
                j = x;
            }
    }
    limit = (top[0] + top[1] + top[2]) * 2;
    for (k = i = 0; k < n; k++)
        if (choice[k].jump * 15 > limit) {
            int p = choice[k].at * 32, m;
            choice[i].at = choice[k].at;
            choice[i].jump = choice[k].jump;
            choice[i].alike = 1 << i;
            choice[i].known = 0;
            for (m = v.kicks - 1; v.active && m >= 0 && m >= v.kicks - KICKS && kick[m & (KICKS - 1)] > p - 700; m--)
                if (kick[m & (KICKS - 1)] < p + 700)
                    choice[i].known = 1;
            if (choice[i].known)
                known += choice[i].jump;
            else
                unknown += choice[i].jump;
            i++;
        }
    if (i < 3 || (v.active && unknown * 10 <= known * 13))                             /* the pattern explains most of what is there */
        return 0;
    v.choices = i;
    v.one_of = 0;
    v.other = 1;
    return 1;
}

/* all of them have been compared: is there a group of at least three? A new pattern has to be clearly better than the one in use */
RARE static void decide(void)
{
    int i, k, best = -1, most = 0, known = 0;
    for (i = 0; i < v.choices; i++) {
        int size = 0, n = 0;
        for (k = 0; k < v.choices; k++)
            if (choice[i].alike >> k & 1) {
                size += choice[k].jump;
                n++;
            }
        if (choice[i].known)
            known += choice[i].jump;
        if (n >= 3 && size > most) {
            most = size;
            best = i;
        }
    }
    v.choices = 0;
    if (best < 0 || (v.active && (choice[best].known || most * 10 <= known * 13)))
        return;
    pairs(pattern, choice[best].at - BEFORE, PATTERN / 2);
    v.least = choice[best].jump / 10;
    v.scan = v.platter >> 5;
    if (v.scan < v.start)
        v.scan = v.start;
    v.learned = 1;
    v.active = v.fresh = v.reference = 0;               /* the plans go on with the kicks that are known, see complete() */
    v.pending = v.hit = -1;
    v.blocked = v.scan - 1000;
    v.heard = v.front >> 5;
}

/* a new pattern has been compared with everything that is known: from now on, its kicks count */
RARE static void complete(void)
{
    int k;
    forget(v.platter);
    for (k = v.fresh > KICKS ? v.fresh - KICKS : 0; k < v.fresh; k++)
        if (fresh_kick[k & (KICKS - 1)] > v.platter)
            kick[v.kicks++ & (KICKS - 1)] = fresh_kick[k & (KICKS - 1)];
    v.active = 1;
    v.anchoring = v.refining = 0;
}

/* the next two of them */
FAST static void compare(void)
{
    int value;
    pairs(one, choice[v.one_of].at - BEFORE, 64);
    pairs(two, choice[v.other].at - BEFORE - 10, 75);
    scale(one, 64, two, 75, 11);
    align(64, 11, &value);
    if (value > SAME) {
        choice[v.one_of].alike |= 1 << v.other;
        choice[v.other].alike |= 1 << v.one_of;
    }
    if (++v.other == v.choices) {
        v.one_of++;
        v.other = v.one_of + 1;
        if (v.other == v.choices)
            decide();
    }
}

/* compares the pattern with 32 places, or up to a kick */
FAST static void scan(void)
{
    int i, p = v.scan, aa;
    u32 ra, bb;
    copy(one, pattern, 0, PATTERN / 2);
    pairs(two, p, PATTERN / 2 + 32);
    scale(one, PATTERN / 2, two, PATTERN / 2 + 32, 11);
    aa = product(one, one, PATTERN / 2);
    ra = root(aa);
    bb = product(two, two, PATTERN / 2);
    aa >>= 2;
    for (i = 0; i < 32; i++, p += 2) {
        int ab, c;
        if (v.pending >= 0 && p - v.pending > 60) {     /* nothing better came for 43 ms */
            v.hit = v.blocked = v.pending;
            v.pending = -1;
            break;
        }
        if (p - v.blocked > PAUSE && rising[p >> 5 & (LOW / 32 - 1)] >> (p & 31) & 1) {       /* a quarter of all places is left */
            ab = product(one, two + i, PATTERN / 2) >> 2;
            if (ab * 5 > aa * 2 && ab < aa * 3) {       /* between 0.4 and 3 times as loud */
                c = likeness(ab << 2, ra, bb);
                if (c > HEARD && (v.pending < 0 || c > v.pending_value)) {
                    v.pending = p;
                    v.pending_value = c;
                }
            }
        }
        bb += two[i + PATTERN / 2] * two[i + PATTERN / 2] - two[i] * two[i];
    }
    v.scan = p;
}

/* the exact place of a kick, from a comparison with the first one */
FAST static void add_kick(void)
{
    int at = v.hit * 4, value;
    if (!v.reference) {
        copy(reference, coarse, at, FADE / 8);
        v.reference = 1;
    } else {
        copy(one, reference, 0, FADE / 8);
        copy(two, coarse, at - 6, FADE / 8 + 13);
        scale(one, FADE / 8, two, FADE / 8 + 13, 11);
        at += align(FADE / 8, 13, &value) - 6;
    }
    at = at * 8 + BEFORE * 32 - EARLY;
    if (v.active)
        kick[v.kicks++ & (KICKS - 1)] = at;
    else
        fresh_kick[v.fresh++ & (KICKS - 1)] = at;
    v.heard = v.front >> 5;
    v.hit = -1;
}

/* one step of all this, about a millisecond at most; 0 = nothing to do. ahead = enough of the music is known. If not, listening goes before learning, or the plans would have to wait */
FAST static int detect(int ahead)
{
    int now = v.front >> 5;
    if (!ahead && !v.active)
        return 0;
    if (v.learned && v.hit >= 0)
        add_kick();
    else if (v.learned && now - v.scan >= PATTERN + 64)
        scan();
    else if (v.learned && !v.active)
        complete();
    else if (!ahead)
        return 0;
    else if (v.choices)
        compare();
    else if (now - v.start >= 2067 && now - v.tried >= (v.learned ? 689 : 344 << v.in_vain)) {          /* not before 1.5 s are known */
        v.tried = now;
        if (v.in_vain < 2)
            v.in_vain++;
        if (v.learned && now - v.heard > 4134) {        /* not heard for 3 s */
            v.learned = v.active = v.least = v.in_vain = 0;
            without_pattern();
        }
        return choose();
    } else
        return 0;
    return 1;
}

/* up to this place all kicks are known */
SMALL static int known(void) { return v.active ? (v.scan - 61) * 32 : v.front - 58 * 32; }

/* ---- planning */

/* not more than a few seconds away, so 32 bits are enough */
SMALL static int platter_at(int s) { return v.platter + ((s - v.now) * v.speed >> 11); }
FAST static int samples_heard(int n)                    /* while the platter moves on by n samples: n * 2048 / speed */
{
    int m = ratio((u32)(n < 0 ? -n : n) << 5, v.speed) << 6;                            /* below 90,000 samples: two steps, so that nothing overflows */
    m += ratio((((u32)(n < 0 ? -n : n) << 5) - (u32)(m >> 6) * v.speed) << 6, v.speed);
    return n < 0 ? -m : m;
}
SMALL static int time_of(int place) { return v.now + samples_heard(place - v.platter); }

FAST static void order(int s, int to, int fade)
{
    volatile struct jump *j = &v.queue[v.put & 3];
    j->s = s;
    j->from = (v.rd + s - v.t) % RING;
    j->to = to % RING;
    j->fade = fade;
    v.put++;
    v.t = s + fade;
    v.rd = to + fade;
}

SMALL static int cube(int x) { return (x * x >> 15) * x >> 15; }      /* 32768 = 1 */

/* one step; 0 = nothing to do for the moment */
FAST static int plan(void)
{
    int way = v.speed > 2048 ? 1 : -1, k = 0, p, off, late, need, from, to, c, low, high, aim, drift;

    if (v.put - v.got >= 3)
        return 0;
    if (v.refining) {                                   /* in a step of its own, because it takes as long as a search */
        v.refining = 0;
        if (v.best_s > v.t && v.best_s > v.now + LEAD / 2) {
            to = v.best_to;
            if (v.best_fade == FADE)
                to = refine(v.rd + v.best_s - v.t, to);
            order(v.best_s, to, v.best_fade);
        }
        v.s = v.due > v.t ? v.due : v.t;
        return 1;
    }
    if (v.anchoring) {                                  /* the last jump before a kick: tries several moments */
        int i = v.try_s;
        if (i < v.last + CUT - FADE) {
            v.try_s += 330;
            from = v.rd + i - v.t;
            to = v.kick - v.due + i;
            if ((to > from ? to : from) + FADE + 200 > v.front)
                return 1;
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
            return 1;
        }
        v.anchoring = 0;
        v.refining = 1;
        return 1;
    }
    if (v.s < v.now + LEAD)
        v.s = v.now + LEAD;
    if (v.s > v.now + LEAD + 9000)
        return 0;
    v.s += 440;
    c = platter_at(v.s > v.t ? v.s : v.t);
    for (k = v.kicks - 1, p = -1; k >= 0 && k >= v.kicks - KICKS && kick[k & (KICKS - 1)] > c; k--)
        p = kick[k & (KICKS - 1)];                      /* the first one that the platter has not reached at that time */
    if (p >= 0) {
        v.kick = p;
        v.due = time_of(p);
        v.last = v.t + p - v.rd;
        v.last = (v.last < v.due ? v.last : v.due) - 40 - CUT - MARGIN;      /* after this it is too late */
        if (v.s >= v.last - 5000) {
            if (absolute(v.rd + v.due - v.t - p) <= TOLERANCE) {
                v.s = v.due;                            /* it is in place already */
                return 1;
            }
            v.best = 16384;
            v.best_s = v.last;
            v.best_to = p - v.due + v.last;
            v.best_fade = CUT;
            v.try_s = v.s < v.last ? v.s : v.last;
            if (v.try_s < v.t + 200)
                v.try_s = v.t + 200;
            v.anchoring = 1;
            return 1;
        }
    }
    from = v.rd + v.s - v.t;
    off = from - platter_at(v.s);
    late = -off * way;
    if (v.s - v.t < 1300 || (p >= 0 && v.s + FADE + 400 > v.last - 2000 && late < LIMIT))
        return 1;
    need = late + REACH * 3 / 10;
    need = need <= 0 ? 0 : need >= LIMIT + REACH * 3 / 10 ? 32768 : (need << 15) / (LIMIT + REACH * 3 / 10);
    low = way > 0 ? (off + 180 > -REACH ? off + 180 : -REACH) : -REACH;                 /* a jump of at least 4 ms, and against the drift */
    high = way > 0 ? REACH : (off - 180 < REACH ? off - 180 : REACH);
    if (need < 4915 || high - low < 40)
        return 1;
    drift = absolute(v.speed - 2048);
    aim = 5512 * drift / 2048;                          /* land ahead of the platter by half of what will be lost until the next jump */
    aim = way * (aim < REACH * 6 / 10 ? aim : REACH * 6 / 10);
    k = platter_at(v.s);
    if (k + high + FADE + 200 > v.front || from + FADE + 200 > v.front)
        return 1;
    /* the best likeness there is would not be enough, because an attack is too near to every jump from here */
    k = penalty(from, from, FADE);
    if (32768 - k < 32276 - (24576 * cube(need) >> 15) && late <= LIMIT * 16 / 10)
        return 1;
    k = platter_at(v.s);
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
    return 1;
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

static const u16 original_table[17] = { 8820, 8820, 8820, 8820, 8820, 7056, 5880, 5040, 4410, 3920, 3528, 3207, 2940, 2714, 2520, 2352, 2205 };

/* the DSP jumps by itself again, as in the original: after so many samples, where the waves cross */
FAST static void give_back(void)
{
    int i;
    v.taken = 0;
    for (i = 0; i < 17; i++)
        DSP(TABLE + i) = v.table[i];
    DSP(JUMP) = 0;
    DSP(FADE_BITS) = 10;
    DSP(FADE_AT) = SECOND - FADE;
}

/* a jump was missed, or nothing was planned in time. The plans are thrown away in the main loop, see again() */
FAST static void too_late(void)
{
    give_back();
    v.late++;
    v.lost = 1;
    v.synced = 0;
    if (v.ms - v.since > 10000)                         /* it has gone well for long */
        v.hold = AGAIN;
    v.resume = v.ms + v.hold;
    v.hold = v.hold >= LONGEST ? LONGEST : 2 * v.hold;
}

SMALL static int wrapped(int d)                         /* distance of two places in the ring, the shorter way */
{
    return d > RING / 2 ? d - RING : d < -RING / 2 ? d + RING : d;
}

FAST static void tick(void)
{
    v.ms++;
    if (!v.on || !v.taken)
        return;
    v.planned++;
    if (v.busy) {
        if (DSP(JUMP) && DSP(COUNT) < DSP(FADE_AT))     /* the DSP was just counting: once more */
            DSP(COUNT) = DSP(FADE_AT);
        if (--v.busy)
            return;
        v.got++;
        v.done++;
    }
    if (!v.synced)
        return;
    if (v.put != v.got) {
        volatile struct jump *j = &v.queue[v.got & 3];
        int past = wrapped((pointer(READ) - pointer(RING_START)) / 2 - j->from);
        if (past > 400) {
            too_late();
            return;
        }
        if (past >= -22) {
            DSP(FADE_BITS) = j->fade == CUT ? 8 : 10;
            DSP(FADE_AT) = SECOND - j->fade;
            DSP(JUMP) = 2 * wrapped(j->to - j->from);
            DSP(COUNT) = SECOND - j->fade;
            v.busy = j->fade / 44 + 3;
            return;
        }
    }
    if (DSP(COUNT) > 8000 && DSP(COUNT) < 20000) {
        if (absolute(wrapped((pointer(READ) - pointer(POSITION)) / 2)) < LIMIT * 5 / 2)     /* 45 ms */
            DSP(COUNT) = 4000;                          /* everything is fine. Without this, the DSP would jump by itself after half a second */
        else
            too_late();
    }
}

/* called instead of tick_rotate_tasks. Runs from flash, because the timer is already running before the code has been copied */
void vn_tick(int exinf)
{
    int ready = v.ready == READY;
    if (!ready || !v.alone || boost_main_until || boost_play_until)
        tick_rotate_tasks(exinf);
    if (ready)
        tick();
}

/* ---- the main loop */

FAST static void leave(void)
{
    v.on = v.synced = 0;
    give_back();
}

FAST static void begin(void)
{
    int i, start = pointer(RING_START);
    v.on = v.synced = v.lost = 0;
    give_back();
    v.busy = v.anchoring = v.refining = v.found = v.attacks = v.kicks = v.low1 = v.low2 = v.band1 = v.band2 = v.band3 = v.band4 = v.roughest = 0;
    v.after = v.earlier = v.learned = v.active = v.reference = v.choices = v.next_rise = v.least = v.risen = v.in_vain = 0;
    v.pending = v.hit = -1;
    v.put = v.got = 0;
    for (i = 0; i < 8; i++)
        v.rough[i] = 0;
    for (i = 0; i < 64; i++)
        energy[i] = 0;
    for (i = 0; i < RISES; i++)
        rises[i] = 0;
    v.was_attack = 1;
    v.platter = wrapped((pointer(POSITION) - start) / 2) + RING;
    v.sound = v.platter + wrapped((pointer(READ) - pointer(POSITION)) / 2);
    v.now = v.t = v.s = 0;
    v.rd = v.sound;
    v.front = ((v.sound < v.platter ? v.sound : v.platter) + 2048) & ~63;
    v.start = v.scan = v.tried = v.front >> 5;
    v.mark = v.front;
    v.mark_platter = v.platter;
    v.last_sample = 0;
    v.resume = v.ms;
    v.hold = AGAIN;
    v.synced = 1;
    v.on = 1;
}

/* the sound is somewhere else than planned, because a jump was missed or the DSP has made one. What is known about the music stays */
FAST static void again(int sound, int platter)
{
    v.synced = 0;
    v.now += samples_heard(platter - v.platter);
    v.sound = sound;
    v.platter = platter;
    v.t = v.s = v.now;
    v.rd = sound;
    if (v.lost) {
        v.mark = v.front;
        v.mark_platter = platter;
    }
    v.put = v.got = v.busy = v.anchoring = v.refining = v.lost = 0;
    v.synced = 1;
}

/* enough is known: from now on, the DSP does not jump by itself. If nothing gets planned all the same, it does so after half a second */
FAST static void take(void)
{
    int i;
    for (i = 0; i < 17; i++)
        DSP(TABLE + i) = 22050;
    v.since = v.ms;
    v.taken = 1;
}

/* where sound and platter are now; 0 = not in the middle of a jump, and everything as planned */
FAST static int look(void)
{
    int start = pointer(RING_START), platter, sound, now;
    platter = v.platter + wrapped((pointer(POSITION) - start) / 2 - v.platter % RING);
    if (platter - v.platter > 20000 || platter < v.platter - 200) {     /* another place: cue point, search, next track */
        begin();
        return 1;
    }
    if (v.busy)
        return 1;                                       /* two sounds. The platter is only needed for listening, and it is near enough */
    sound = v.sound + wrapped((pointer(READ) - start) / 2 - v.sound % RING);
    now = v.put == v.got ? v.t + sound - v.rd : v.queue[v.got & 3].s + wrapped(sound % RING - v.queue[v.got & 3].from);
    if (v.lost || absolute(now - v.now - samples_heard(platter - v.platter)) > 300) {
        if (!v.busy)                                    /* it may have begun in between */
            again(sound, platter);
        return 1;
    }
    v.now = now;
    v.sound = sound;
    v.platter = platter;
    return 0;
}

/* everything that is left to do, but not longer than a third of the time that has passed since the last time */
FAST static void work(void)
{
    u32 begun = v.ms, most = (begun - v.ended) / 3;
    int i, front, jumping, steps = 0;
    if ((boost_main_until || boost_play_until) && begun - v.ended < 100)               /* A key: first the player, which may have to jump to a cue point. The plans reach further than that */
        return;
    most = most < 1 ? 1 : most > MOST ? MOST : most;
    v.alone = 1;
    do {
        jumping = look();
        front = v.platter + (play_ahead < 230 ? play_ahead - 5 : 225) * 588 - 64;       /* 3 s */
        /* The rest takes about as long as the listening. So this has to be twice as fast as the music, or the plans will come too late */
        if (!v.taken && !v.lost && v.front - v.platter > SECOND * 3 / 2 && known() - v.platter > SECOND && (int)(v.ms - v.resume) >= 0
            && (v.front >= front || v.front - v.mark > 2 * (v.platter - v.mark_platter)))
            take();
        if (v.taken && !jumping && v.front - v.platter > (v.front < front ? SECOND * 3 / 2 : SECOND) && known() - v.platter > SECOND * 3 / 4 && plan())
            continue;
        if (detect(v.front >= front || v.front - v.platter > SECOND * 2))
            continue;
        for (i = 0; i < 4 && v.front < front; i++)      /* 700 of these pieces are played in a second */
            listen_64();
        if (!i)
            break;
    } while (v.ms - begun < most && !boost_main_until && ++steps < 60);        /* 60: not more in any case, should the timer stand still */
    v.alone = 0;
    v.worked += v.ms - begun;
    v.ended = v.ms;
}

/* in every pass of the main loop */
void pitch_step(void)
{
    if (v.ready != READY)
        return;
    v.speed = (s16)DSP(SPEED);
    if (setting(SET_LOCK) && prop_get(0x0C) == 1 && dsp_program == 0 && DSP(LOCK) && platter_follow && platter_lock_count >= 41 && v.speed >= 1700 && v.speed <= 2400
        && !(DSP(0xB4) & 0x600) && DSP(0x8B) == 0x6220) {       /* not paused, no jump of the player, and not the short loop that is played when there is no audio */
        if (!v.on)
            begin();
        work();
    } else if (v.on)
        leave();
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

int pitch_figures(int *late)                            /* jumps since the last question, and those that came too late; -1 = not in use. late = 0: only whether it is */
{
    int n = v.done;
    if (!late)
        return v.on ? 0 : -1;
    *late = v.late;
    v.done = v.late = 0;
    return v.on ? n : -1;
}

/* since the last question, in %: how long the jumps were planned here, and how much of the time that took */
int pitch_share(int *load)
{
    u32 time = v.ms - v.asked, planned = v.planned, worked = v.worked;
    v.asked = v.ms;
    v.planned = v.worked = 0;
    if (!time || time > 1000000)                        /* the first question */
        time = planned = worked = 1;
    *load = worked * 100 / time;
    return planned * 100 / time;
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
    for (i = 0; i < 17; i++)
        v.table[i] = original_table[i];
    v.ready = READY;
    dsp_load_sections(table);
    if (table != dsp_fx_sections || DSP(PATCHED) != 0x4EF8 || DSP(PATCHED + 1) != 0x704A)
        return;
    for (i = 0; i < 32; i++)
        DSP(STUB + i) = stub[i];
    DSP(PATCHED) = 0xF074;                              /* CALL */
    DSP(PATCHED + 1) = STUB;
}
