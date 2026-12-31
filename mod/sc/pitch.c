/* SC processor: a better PITCH LOCK (method D of docs/pitch-lock.md). The FUNCTION menu can bring back the original's.

   With pitch lock the DSP plays at normal speed and has to jump to the place of the platter from time to time. The original jumps blindly and hits about half of all kick
   drums. Here the ARM processor listens ahead in the audio that is already in memory, and looks for the sequence of jumps that will be heard least, see "planning". Every kick is
   heard at its exact place, and whole.

   Four parts:
   - listen_64(): in the main loop. Makes coarse copies of the next three seconds, for bass, middle and treble, and finds places where a kick may begin.
   - detect(): in the main loop. Learns the kick of the song and finds it everywhere, see "which sounds are kicks".
   - plan(): in the main loop. Decides on the jumps up to the next kick, about half a second in advance.
   - vn_tick(): in the interrupt of the 1 ms timer. Gives a jump to the DSP when the sound has arrived there.

   beat.c measures the tempo of the song from the kicks. If this pitch lock is not in use, only the first two parts run, until the tempo is known ("quiet").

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
extern int play_ahead, play_behind;                     /* blocks of 588 samples that are ready from the platter on, and before it */

/* memory of the DSP, by its own addresses */
#define DSP(a) (*(volatile u16 *)(0x40000 + 2 * (a)))
enum { SPEED = 0xBF, LOCK = 0xAC, POSITION = 0xB5, JUMP = 0xC4, TABLE = 0x29A7, READ = 0x7042, RING_START = 0x7044, FADE_AT = 0x70AD, SHORTEST = 0x70AC, FADE_BITS = 0x70B0, COUNT = 0x70B1 };
#define PATCHED 0x626A
#define STUB 0x6BC0

#define RING 882000
#define SECOND 44100
#define FADE 1024                                       /* samples of a jump, */
#define SHORT 512                                       /* and of a short one */
#define TOLERANCE 48                                    /* 1.1 ms: a kick that is so near to its place costs nothing */
#define LIMIT 2600                                      /* 59 ms: farther from the platter the sound never is, unless something has gone wrong */
#define LEAD 1800                                       /* 40 ms: jumps have to be ready so long before */
#define MARGIN 60                                       /* the timer comes every 44 samples */

#define READY 0x50495443
#define COARSE 32768                                    /* one value for 8 samples: 5.9 s */
#define LOW 8192                                        /* one value for 32 samples (a "step"): 5.9 s */
#define TREBLE 2048                                     /* one value for 128 samples: 5.9 s */
#define STRIKES 1024                                    /* one value for 256 samples: 5.9 s */
#define LEVELS 512                                      /* one value for 512 samples: 5.9 s */
#define RISES 128                                       /* steps: 93 ms */
#define FOUND 128
#define KICKS 64
#define AGAIN 1000                                      /* ms until the next attempt after a late jump, twice as long every time, */
#define LONGEST 16000                                   /* up to this */
#define TURN 14                                         /* ms between two turns. Short ones waste time on starting: with passes of 9 ms, as with the main screen HALO, the kick was never learned */
#define MOST 11                                         /* ms in one pass of the main loop. The original lets the player keep its turn for 50 ms after a key */

struct jump { int s, from, to, fade; };                 /* at time s, from the place "from" to the place "to" */

static struct {
    u32 ready;                                          /* READY = the code has been copied to internal RAM */
    u16 late, done;                                     /* for the measurement page; test_pitch.py reads the first one here */
    volatile u8 on;                                     /* the timer may work */
    volatile u8 synced, lost;                           /* lost: a jump came too late, the plans have to be made again */
    volatile u8 taken;                                  /* 1 = the jumps are planned here, 0 = the DSP makes them as in the original */
    volatile u8 alone;                                  /* the main loop keeps its turn */
    u8 changed;                                         /* the music in memory is not the one that was analysed */
    u8 quiet;                                           /* 1 = only listening, for the tempo: the DSP goes on as in the original */
    u8 state;                                           /* of the plans, see plan() */
    volatile u32 ms;                                    /* counted by the timer */
    u32 ended, resume, since;                           /* end of the last pass; when to try again; when the jumps were taken over */
    int due;                                            /* time that is still due from the last passes, in thirds of a millisecond */
    int hold;                                           /* how long to wait after the next late jump */
    int mark, mark_platter;                             /* front and platter when the listening began */
    u32 asked, worked;                                  /* for the measurement page: ms at the last question, ms spent here */
    volatile u32 planned;                               /* and ms with taken = 1 */
    int now;                                            /* time, */
    int sound, platter;                                 /* and the two places at this time */
    int t, rd;                                          /* the last planned jump ends at this time and place */
    int front;                                          /* analysed up to here */
    int last_sample, speed;
    int low1, low2, band1, band2, band3, band4, below;  /* filters: below 400 Hz, from 100 to 600 Hz, and below 300 Hz */
    u32 after, earlier;                                 /* sums of energy[]: of the last 14 steps, and of the 28 before them */
    u32 level_low, level_mid, level_high;               /* sums for levels[], which are not complete yet */
    int strike, struck, strongest;                      /* the last strong attack in the treble, its place in units of 64 samples, and the strongest one of the last seconds, 16 times */
    int found, kicks;                                   /* numbers of entries so far */
    int start, next_rise;                               /* the first step after the beginning; the first one where a rise may be */
    int least, risen;                                   /* a kick rises more than this; the last step that did */
    int kept;                                           /* 1 = the pattern is from another place: it counts when it has been heard twice */
    int learned, tried, heard;                          /* 1 = there is a pattern; steps when a better one was looked for, and when a kick was heard last */
    int in_vain;                                        /* attempts to learn one, 2 at most */
    int active, fresh;                                  /* 1 = the kicks come from the pattern; until then their number in fresh_kick[] */
    int scan, pending, pending_value, hit;              /* the pattern has been compared up to here; the best place so far; a place that is decided. -1 = none */
    int blocked;                                        /* the last kick */
    int reference;                                      /* 1 = the first kick has been stored */
    int choices, one_of, other;                         /* learning: these two are compared next. choices = 0: not learning */
    volatile struct jump queue[4];                      /* "from" within the ring */
    volatile u32 put, got;
    volatile int busy;                                  /* ticks until the last jump is over */
    u16 table[17];                                      /* original_table: the DSP's own jumps */
} v FASTDATA;
static s16 one[388] FASTDATA, two[456] FASTDATA;        /* pieces that are compared */
static u32 energy[64] FASTDATA;                         /* from 100 to 600 Hz, for every step */
static u32 loud[16] FASTDATA;                           /* how loud the treble is, the last ones */
static s16 rises[RISES] FASTDATA;                       /* how much its level jumps up there */
static s16 coarse[COARSE] LARGE;
static s16 low[LOW] LARGE;                              /* below 400 Hz */
static s16 mid[LOW] LARGE;                              /* above 300 Hz, half as large */
static u32 treble[TREBLE] LARGE;                        /* how loud it is there under a fade that begins here, */
static u32 treble_short[TREBLE] LARGE;                  /* and under a short one */
static u8 strikes[STRIKES] LARGE;                       /* how strong an attack in the treble begins here, a clap or a hat: square, 255 = as strong as the strongest one */
static struct level { u32 low, mid, high; } levels[LEVELS] LARGE;             /* sums of squares */
static struct { int at, jump; } found[FOUND] LARGE;     /* places where a kick may begin, in steps */
static int kick[KICKS] LARGE;                           /* places of the kicks */
static int fresh_kick[KICKS] LARGE;                     /* the same with a new pattern, until it has been compared with everything in front of the platter */
static u32 rising[LOW / 32] LARGE;                      /* one bit for every step: a kick may begin 3 to 11 steps later */
static struct { int at, jump, known; u32 alike; } choice[8] LARGE;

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

/* a / b for results below 65536: 60 clocks with the call, the function of the library needs more than 1,000 from flash */
FAST __attribute__((noinline)) static u32 ratio(u32 a, u32 b)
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

/* how much louder is the treble in the four pieces of 64 samples up to n than in the ten before them? The loudest place within 17 ms counts */
SMALL static void struck(int n)
{
    int k, d;
    u32 sum = 0, after = 0;
    if (!(n & 3))
        strikes[n >> 2 & (STRIKES - 1)] = 0;
    for (k = 0; k < 14; k++) {
        if (k == 4) {
            after = sum;
            sum = 0;
        }
        sum += loud[(n - k) & 15];
    }
    d = root(after << 4) - root(sum * 205 >> 5);
    v.strongest -= v.strongest >> 11;
    if (d > v.strike) {
        v.strike = d;
        v.struck = n - 3;
    } else if (v.strike && n - 3 - v.struck > 12) {
        if (v.strike << 4 > v.strongest)
            v.strongest = v.strike << 4;
        k = ratio(v.strike << 12, v.strongest);
        if (k > 76)
            strikes[v.struck >> 2 & (STRIKES - 1)] = k > 255 ? 255 : k * k >> 8;
        v.strike = 0;
    }
}

/* 64 samples: eight coarse values, two steps, one value for the treble */
FAST static void listen_64(void)
{
    int k, i, sum, change = 0, before = v.last_sample, place = v.front, n;
    const u32 *p = samples(place), *end = (const u32 *)play_ring_audio + RING;
    s16 *to = &coarse[(place >> 3) & (COARSE - 1)];
    static s16 c[8] FASTDATA;                           /* the stack would be slower */
    u32 heard;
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
        y = v.low2 >> 4;
        low[n & (LOW - 1)] = y;
        v.level_low += y * y >> 6;
        sum = 0;
        for (i = 0; i < 4; i++) {                       /* two high passes of 100 Hz and two low passes of 600 Hz */
            y = c[4 * k + i] << 4;
            v.below += (y - v.below) * 74 >> 8;
            if (!i) {
                int m = (y - v.below) >> 5;
                mid[n & (LOW - 1)] = m;
                v.level_mid += m * m >> 6;
            }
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
    /* how much the sound changes from sample to sample is a measure for the treble. Weighted as in unlike() */
    change >>= 6;
    if (change > 8191)
        change = 8191;
    n = place >> 6;
    loud[n & 15] = heard = change * change >> 6;
    v.level_high += heard;
    if (n & 1) {
        heard = 0;
        for (k = 0, i = 1; k < 8; k++, i += 8 * k)      /* 1, 9, 25 ... 225 */
            heard += (loud[(n - k) & 15] + loud[(n + 1 + k) & 15]) * i;
        treble[(n - 15) >> 1 & (TREBLE - 1)] = heard >> 6;
        heard = 0;
        for (k = 0, i = 4; k < 4; k++, i += 32 * k)     /* 4, 36, 100, 196 */
            heard += (loud[(n - k) & 15] + loud[(n - 7 + k) & 15]) * i;
        treble_short[(n - 7) >> 1 & (TREBLE - 1)] = heard >> 5;
    }
    struck(n);
    if ((n & 7) == 7) {
        n = place >> 9 & (LEVELS - 1);
        levels[n].low = v.level_low;
        levels[n].mid = v.level_mid;
        levels[n].high = v.level_high;
        v.level_low = v.level_mid = v.level_high = 0;
    }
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

/* ---- comparing */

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

/* the exact place within 34 samples of "to", with n samples from the middle of the fade: first at a quarter of the sampling rate, then the five places around the best one */
FAST static int refine(int from, int to, int fade)
{
    int value, i, n = fade == FADE ? 384 : 256;
    from += (fade - n) >> 1;
    to += (fade - n) >> 1;
    mono(one, from, n);
    mono(two, to - 34, n + 68);
    for (i = 0; i < (n + 68) >> 2; i++) {
        if (i < n >> 2)
            one[i] = (one[4 * i] + one[4 * i + 1] + one[4 * i + 2] + one[4 * i + 3]) >> 2;
        two[i] = (two[4 * i] + two[4 * i + 1] + two[4 * i + 2] + two[4 * i + 3]) >> 2;
    }
    two[i] = 0;
    scale(one, n >> 2, two, i + 1, 11);
    to += 4 * align(n >> 2, 18, &value) - 34;
    mono(one, from, n);
    mono(two, to - 2, n + 5);
    scale(one, n, two, n + 5, 10);
    return to - 2 + align(n, 5, &value) - ((fade - n) >> 1);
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
    v.active = v.fresh = v.reference = v.kept = 0;      /* the plans go on with the kicks that are known, see complete() */
    v.pending = v.hit = -1;
    v.blocked = v.scan - 1000;
    v.heard = v.front >> 5;
}

/* one more kick. If the last ones came at regular intervals, and now one or more of them seem to be missing, these are filled in: a loud sound may hide a kick. If there is none in the
   music, nothing is lost */
RARE static void put_kick(int at)
{
    int gap = at - kick[(v.kicks - 1) & (KICKS - 1)], beat = 0, most = 0, n = 0, i, k, d[8];
    for (k = v.kicks - 1; n < 8 && k > 0 && k > v.kicks - 16; k--) {
        int x = kick[k & (KICKS - 1)] - kick[(k - 1) & (KICKS - 1)];
        if (x > 11000 && x < 60000)
            d[n++] = x;
    }
    for (i = 0; i < n; i++) {
        int alike = 0;
        for (k = 0; k < n; k++)
            alike += absolute(d[i] - d[k]) < 90;        /* 2 ms */
        if (alike > most) {
            most = alike;
            beat = d[i];
        }
    }
    if (most >= 4 && most * 2 >= n && gap > beat * 3 / 2 && gap < beat * 17 / 2) {
        n = ratio(gap + beat / 2, beat);
        if (absolute(gap - n * beat) < 90 + 20 * n)
            for (k = at - gap, gap = ratio(gap, n); n > 1; n--)
                kick[v.kicks++ & (KICKS - 1)] = k += gap;
    }
    kick[v.kicks++ & (KICKS - 1)] = at;
    beat_kick(at);
}

/* a new pattern has been compared with everything that is known: from now on, its kicks count */
RARE static void complete(void)
{
    int k;
    forget(v.platter);
    beat_pattern();
    for (k = v.fresh > KICKS ? v.fresh - KICKS : 0; k < v.fresh; k++)
        if (fresh_kick[k & (KICKS - 1)] > v.platter)
            put_kick(fresh_kick[k & (KICKS - 1)]);
    v.active = 1;
    v.kept = 0;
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
        put_kick(at);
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
    else if (v.learned && !v.active && (!v.kept || v.fresh > 1))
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
            v.learned = v.active = v.least = v.in_vain = v.kept = 0;
            without_pattern();
        }
        return choose();
    } else
        return 0;
    return 1;
}

/* ---- planning

   The sound may jump to any place where it is near enough to the platter, as long as every kick is heard at its exact place and its first 150 ms are left alone. So from one kick to
   the next there are many possible sequences of jumps, and the plan looks for the one that will be heard least. What it calls "way" is the place in the music minus the time; between
   two jumps it does not change. The ways are 64 samples apart, a "column", and there is a cost for each of them.

   Every 512 samples ("round") the cost of the cheapest way is taken, and what it would cost to jump from there to each of the others: how different the two sounds are that will be
   faded into each other. For the bass and the middle that is the difference itself, each compared with its own level around, or else the bass would decide alone. The waves of the
   treble never match, so there only its loudness under the fade counts: the jump goes where it is quiet. It costs a little, too, to be away from the platter. When the next kick has
   been reached, the cheapest way there is followed back. Without a kick within 0.75 s, half a second is calculated and the first 0.3 s of it are used.

   A jump takes 23 ms, or 12 if that is better. Claps and hats should be in time, too, but the ear forgives them more than a kick: at a strong attack in the treble it costs the more to
   be away from the platter, the farther it is.

   To follow only the cheapest way at every round is as good as following all of them. The numbers come from tests with real songs, see docs/pitch-lock.md, "Between the kicks". */

#define ROUND 512
#define ROUNDS 72
#define JUMPS 128
#define COLUMNS 64                                      /* the columns repeat after so many: at most this many are in use at a time */
#define FAR 65535
#define ONE 4096                                        /* cost 1: a difference as loud as the music itself */
#define BODY 6615                                       /* 150 ms of a kick are left alone, */
#define FRONT 160                                       /* and what comes right before it */
#define FARTHEST 1400
#define START 5300                                      /* 0.12 s: a plan begins so much later than now, at least. Then there is enough time to make it */
#define EARLIER 20000                                   /* 0.45 s: so long before it is needed, a plan is made, */
#define ORDER 9000                                      /* and 0.2 s before, a jump is ordered */

static struct {
    int s, place, way;                                  /* the plan begins at this time, with the platter at this place, and with the sound on this way (column 0) */
    int speed, reach, far;                              /* jumps go at most "reach" away from the platter. A way that is "far" from it is given up */
    int round, rounds, used;                            /* the next one to be calculated; how many there are; so many are used */
    int left, right;                                    /* columns in use */
    int next, exact, jumps;                             /* numbers in jump[]: the next one to be ordered, the next one whose exact place has to be found, and the end */
    int last;                                           /* the way after the last one */
    int until;                                          /* here the next plan begins */
} plans FASTDATA;
static u16 costs[3][COLUMNS] FASTDATA;                  /* of every way now, and of those that begin one or two rounds later */
#define cost costs[0]
#define landing (costs + 1)
static u32 landed[ROUNDS + 3][2] LARGE;               /* one bit: at this round, the way in this column begins with a jump, */
static u32 quick[ROUNDS + 3][2] LARGE;                  /* with a short one, */
static s16 origin[ROUNDS + 3][2] LARGE;                 /* from this column: [0] for the long ones, [1] for the short ones */
static struct { int s, way, fade; } jump[JUMPS] LARGE;

/* not more than a few seconds away, so 32 bits are enough */
SMALL static int platter_at(int s) { return v.platter + ((s - v.now) * v.speed >> 11); }
SMALL static int plan_at(int s) { return plans.place + ((s - plans.s) * plans.speed >> 11); }       /* the same as it was when the plan was made */
FAST static int samples_heard(int n)                    /* while the platter moves on by n samples: n * 2048 / speed */
{
    int m = ratio((u32)(n < 0 ? -n : n) << 5, v.speed) << 6;                            /* below 90,000 samples: two steps, so that nothing overflows */
    m += ratio((((u32)(n < 0 ? -n : n) << 5) - (u32)(m >> 6) * v.speed) << 6, v.speed);
    return n < 0 ? -m : m;
}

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

/* how different are the sounds a and b (bass), c and d (middle)? One value for 32 samples. Sum of the squares, weighted with the square of the smaller share of a fade over 32 values:
   1, 9, 25 ... 225. It goes from both ends to the middle, eight times. Of the bass, every second value is enough. A quarter of the time that all of this takes is spent here */
SMALL static u32 unlike(const s16 *a, const s16 *b, const s16 *c, const s16 *d)
{
    u32 all = 0;
    asm("mov r7, #60\n"                                 /* from the value at the front to the last but one, */
        "mov r8, #62\n"                                 /* and to the last one */
        "mov r9, #1\n"
        ".macro one_value x, y, at\n"
        "ldrsh r5, [\\x, \\at]\n"
        "ldrsh r6, [\\y, \\at]\n"
        "sub r5, r5, r6\n"
        "mla r10, r5, r5, r10\n"
        ".endm\n"
        "1:\n"
        "mov r10, #0\n"
        "one_value %1, %2, r7\n"
        "one_value %3, %4, #2\n"
        "one_value %3, %4, r7\n"
        "one_value %3, %4, r8\n"
        "ldrsh r5, [%1], #4\n"
        "ldrsh r6, [%2], #4\n"
        "sub r5, r5, r6\n"
        "mla r10, r5, r5, r10\n"
        "ldrsh r5, [%3], #4\n"
        "ldrsh r6, [%4], #4\n"
        "sub r5, r5, r6\n"
        "mla r10, r5, r5, r10\n"
        "mul r6, r9, r9\n"
        "mla %0, r10, r6, %0\n"
        "sub r7, r7, #8\n"
        "sub r8, r8, #8\n"
        "add r9, r9, #2\n"
        "cmp r9, #17\n"
        "blt 1b\n"
        ".purgem one_value" : "+&r"(all), "+r"(a), "+r"(b), "+r"(c), "+r"(d) : : "r5", "r6", "r7", "r8", "r9", "r10", "cc", "memory");
    return all;
}

/* the same for a short fade, over 16 values. Bass: the first one, the last but one, the third one and so on */
SMALL static u32 unlike_short(const s16 *a, const s16 *b, const s16 *c, const s16 *d)
{
    u32 all = 0;
    asm("mov r7, #0\n"
        "mov r8, #30\n"
        "mov r9, #1\n"
        ".macro one_value x, y, at\n"
        "ldrsh r5, [\\x, \\at]\n"
        "ldrsh r6, [\\y, \\at]\n"
        "sub r5, r5, r6\n"
        "mla r10, r5, r5, r10\n"
        ".endm\n"
        "1:\n"
        "mov r10, #0\n"
        "tst r9, #2\n"
        "moveq r11, r7\n"
        "movne r11, r8\n"
        "one_value %1, %2, r11\n"
        "one_value %3, %4, r7\n"
        "one_value %3, %4, r8\n"
        "mul r6, r9, r9\n"
        "mla %0, r10, r6, %0\n"
        "add r7, r7, #2\n"
        "sub r8, r8, #2\n"
        "add r9, r9, #2\n"
        "cmp r9, #17\n"
        "blt 1b\n"
        ".purgem one_value" : "+&r"(all) : "r"(a), "r"(b), "r"(c), "r"(d) : "r5", "r6", "r7", "r8", "r9", "r10", "r11", "cc", "memory");
    return all;
}

/* n values from place "at", so that a level of 1 becomes 90 with full = 10,692,000. The largest ones are cut off: then the sums in unlike() fit into 32 bits */
FAST static void even(s16 *to, const s16 *from, int at, int n, u32 level, u32 full)
{
    u32 r = root(level);
    int by = ratio(full, r < 232 ? 232 : r);        /* level = sum of 208 squares / 64 */
    for (; n; n--) {
        int x = from[at++ & (LOW - 1)] * by >> 16;
        *to++ = x > 500 ? 500 : x < -500 ? -500 : x;
    }
}

/* what the parts of a round have in common. In internal RAM: the stack would be five times as slow */
static struct {
    int place;                                          /* of column 0 */
    int middle;                                         /* the platter is "middle" / 64 columns away from column 0. For jumps: at the end of the fade */
    u32 shut[2];                                        /* one bit: a jump from or to this column would touch a kick */
    int best, start, shift;                             /* the cheapest column; the column where one[] and two[] begin; see treble */
    u32 least, by;                                      /* what a jump from there costs at least; see treble */
} here FASTDATA;

/* the columns before the first one and behind the last one do not count any more, and all others cost a little for being away from the platter. Finds the cheapest one that may be left */
FAST static void columns(int left, int right, int round)
{
    u16 *now = landing[round & 1];
    int c, k, off, nearest = left;
    u32 lowest = FAR, *begins = landed[round];
    for (c = plans.left; c < left; c++)
        cost[c & (COLUMNS - 1)] = FAR;
    for (c = plans.right; c > right; c--)
        cost[c & (COLUMNS - 1)] = FAR;
    plans.left = left;
    plans.right = right;
    here.least = FAR;
    for (c = left, off = c * 64 - here.middle; c <= right; c++, off += 64) {
        u32 m = cost[k = c & (COLUMNS - 1)], x = now[k];
        now[k] = FAR;
        if (x < m) {
            m = x;
            begins[k >> 5] |= 1u << (k & 31);
        } else if (m == FAR)
            continue;
        m += off * off * 11 >> 16;
        k = absolute(off) - plans.reach;
        if (k > 0)                                      /* here it gets tight: soon it may be too late for a jump, because a kick is in the way */
            m += k * 4;
        if (m >= FAR)
            m = FAR - 1;
        k = c & (COLUMNS - 1);
        cost[k] = m;
        if (m < lowest) {
            lowest = m;
            nearest = c;
        }
        if (m < here.least && !(here.shut[k >> 5] >> (k & 31) & 1)) {
            here.least = m;
            here.best = c;
        }
    }
    if (lowest > 16000 && lowest < FAR) {               /* there is a limit: only the differences count */
        here.least -= here.least < FAR ? lowest : 0;
        for (k = 0; k < 3; k++)
            for (c = 0; c < COLUMNS; c++)
                if (costs[k][c] != FAR)
                    costs[k][c] = costs[k][c] > lowest ? costs[k][c] - lowest : 0;
        lowest = 0;
    }
    if (lowest < FAR && absolute(nearest * 64 - here.middle) * 4 > plans.reach * 5) {   /* too far away: then even the body of a kick has to be touched */
        here.best = nearest;
        here.least = lowest;
        here.shut[0] = here.shut[1] = 0;
    }
}

/* what it costs to jump from the cheapest column to those from c on, up to the last one, with a long fade or a short one */
FAST static void jumps(int c, int last, int brief)
{
    const s16 *b = one + (here.best - here.start) * 2, *d = two + (here.best - here.start) * 2;
    const u32 *loud = brief ? treble_short : treble;
    u16 *then = landing[(plans.round + brief) & 1];     /* it lands two rounds later, or in the next one */
    for (; c <= last; c++) {
        int k = c & (COLUMNS - 1), off = c - here.best;
        u32 m;
        if ((off < 3 && off > -3) || here.shut[k >> 5] >> (k & 31) & 1)                 /* at least 4 ms */
            continue;
        m = here.least + ((loud[(here.place + c * 64) >> 7 & (TREBLE - 1)] >> here.shift) * here.by >> 16);
        if (m >= cost[k])                               /* this way is cheaper already: there is no need to compare */
            continue;
        off = (c - here.start) * 2;
        m += brief ? unlike_short(one + off, b, two + off, d) >> 14 : unlike(one + off, b, two + off, d) >> 15;
        off = c * 64 - here.middle;
        m += off * off * 11 >> 15;
        if (m >= then[k])
            continue;
        then[k] = m;
        if (brief)
            quick[plans.round + 1][k >> 5] |= 1u << (k & 31);
    }
}

/* the ways that are more than "free" samples away from "middle" cost more, the farther the more, also if they just begin with a fade */
FAST static void punish(int middle, int free, u32 strength)
{
    int c, i;
    for (c = plans.left; c <= plans.right; c++) {
        int away = absolute(c * 64 - middle) - free;
        u32 by;
        if (away <= 0)
            continue;
        by = away > 212 && !strength ? 45000 : !strength ? away * away : away > 520 ? strength * 9 : (away * away >> 6) * strength * 146 >> 16;
        for (i = 0; i < 3; i++) {
            u16 *to = &costs[i][c & (COLUMNS - 1)];
            if (*to != FAR)
                *to = *to + by < FAR ? *to + by : FAR - 1;
        }
    }
}

/* one round */
FAST static void search(void)
{
    int s = plans.s + plans.round * ROUND, platter = plan_at(s), place = s + plans.way, middle = platter - place, i, k;
    int left = (middle - plans.far + 63) >> 6, right = (middle + plans.far) >> 6;
    here.place = place;
    here.middle = middle;
    here.shut[0] = here.shut[1] = 0;
    for (k = v.kicks - 1; k >= 0 && k >= v.kicks - KICKS; k--) {
        int from = kick[k & (KICKS - 1)] - place, c = ((from - FRONT - FADE) >> 6) + 1, last = (from + BODY - 1) >> 6;
        if (!v.active && k + 1 < v.kicks) {             /* only guessed, because there is no pattern: if they are close together, some place has to be left between them */
            int part = (kick[(k + 1) & (KICKS - 1)] - place - from) * 3 >> 3;
            if (part < BODY)
                last = (from + part) >> 6;
        }
        if (c > right)
            continue;
        if (last < left)
            break;
        for (c = c < left ? left : c; c <= last && c <= right; c++)
            here.shut[c >> 5 & 1] |= 1u << (c & 31);
    }
    columns(left, right, plans.round);
    if (here.least < FAR && plans.round + 2 < plans.rounds) {
        int ahead = SHORT * (plans.speed - 2048) >> 11, best = here.best, from, to, near, end, brief = plans.round & 1;
        u32 bass = 0, rest = 0, high = 0, least = here.least;
        const struct level *l;
        middle += ahead;                                /* where the platter is at the end of a short fade, */
        near = (middle - plans.reach / 2 + 63) >> 6;    /* which only goes to places near the platter, */
        end = (middle + plans.reach / 2) >> 6;
        from = brief ? near : (middle + ahead - plans.reach + 63) >> 6; /* and of a long one. That is only tried in every second round: as good, and half the work */
        to = brief ? end : (middle + ahead + plans.reach) >> 6;
        for (i = -6; i <= 6; i++) {                      /* 75 ms before and behind the platter */
            l = &levels[((platter >> 9) + i) & (LEVELS - 1)];
            bass += l->low;
            rest += l->mid;
            high += l->high;
        }
        here.start = from < best ? from : best;
        k = ((to > best ? to : best) - here.start) * 2 + 32;
        even(one, low, (place >> 5) + here.start * 2, k, bass, 15120000);              /* the bass counts twice */
        even(two, mid, (place >> 5) + here.start * 2, k, rest, 10692000);
        if (high < 8192)
            high = 8192;
        for (k = 0; high >> k >= 65536; k++)
            ;
        here.shift = k;
        here.by = ratio(1664 << 16, high >> k);         /* the mean level is 1/104 of the sum; as loud as that, without a pause, costs a sixth */
        i = (place + best * 64) >> 7 & (TREBLE - 1);
        if (!brief) {
            here.middle = middle + ahead;
            here.least = least + ONE / 50 + ((treble[i] >> k) * here.by >> 16);
            jumps(from, to, 0);
            origin[plans.round + 2][0] = best;
        }
        here.middle = middle;
        here.least = least + ONE / 25 + ((treble_short[i] >> k) * here.by >> 16);
        jumps(near, end, 1);
        origin[plans.round + 1][1] = best;
    }
    for (k = v.kicks - 1; k >= 0 && k >= v.kicks - KICKS; k--) {        /* a kick that the platter reaches in this round: there the sound has to be at the same place */
        int away = kick[k & (KICKS - 1)] - platter;
        if (away < 0)
            break;
        if (away < ROUND * plans.speed >> 11)           /* of two kicks without a pause between them, both are a little beside their place */
            punish(away - samples_heard(away) + platter - place, TOLERANCE, v.active ? 0 : 3000);           /* if it is only guessed, it is not worth everything */
    }
    k = 0;                                              /* strong attacks in the treble */
    for (i = platter >> 8; i <= (platter + (ROUND * plans.speed >> 11) - 1) >> 8; i++)
        if (strikes[i & (STRIKES - 1)] > k)
            k = strikes[i & (STRIKES - 1)];
    if (k)
        punish(platter - place, 66, k);
    plans.round++;
}

FAST static void fill(void *to, u32 value, int n)
{
    u32 *p = to;
    for (; n; n--)
        *p++ = value;
}

/* does the memory still contain the music that has been analysed? The player may have replaced it, for example behind the end of a loop */
RARE static int same(int place)
{
    s16 x[64];
    int i, k;
    place &= ~63;
    mono(x, place, 64);
    for (i = 0; i < 64; i += 8) {
        int sum = 0;
        for (k = 0; k < 8; k++)
            sum += x[i + k];
        if (absolute((sum >> 3) - coarse[((place + i) >> 3) & (COARSE - 1)]) > 1)
            return 0;
    }
    return 1;
}

/* up to this place all kicks are known */
SMALL static int known(void) { return v.active ? (v.scan - 61) * 32 : v.front - 58 * 32; }

/* up to this place of the platter it is possible to plan */
SMALL static int limit(void)
{
    int all = v.front - 3584, kicks = known() - FARTHEST - FRONT - FADE;
    return all < kicks ? all : kicks;
}

/* 0 = not enough is known */
RARE static int begin_plan(void)
{
    int s = plans.until, k, rounds, next = 0, after = 0, off, first = plans.next == plans.jumps, reach = absolute(v.speed - 2048) * 31 / 8 + 230;
    if (s < v.now + START)
        s = v.now + START;
    if (first && s < v.t)
        s = v.t;
    plans.s = s;
    plans.place = platter_at(s);
    plans.way = first ? v.rd - v.t : plans.last;
    plans.speed = v.speed;
    plans.reach = reach = reach < 552 ? 552 : reach > FARTHEST ? FARTHEST : reach;
    rounds = limit() < plans.place ? 0 : samples_heard(limit() - plans.place) / ROUND;
    for (k = v.kicks - 1; k >= 0 && k >= v.kicks - KICKS; k--) {        /* the next kick, not nearer than 0.12 s */
        int away = kick[k & (KICKS - 1)] - plans.place;
        if (away < 5300)
            break;
        after = next;
        next = away;
    }
    if (after && after - next < 11000 && after < 32000 && plans.place + after < limit())       /* two that follow each other so soon belong together */
        next = after;
    k = next && next < 40000 ? samples_heard(next) / ROUND + 2 : 1000;
    if (k <= 64 && k <= rounds)
        rounds = plans.used = k;
    else if (rounds >= 64) {
        rounds = 43;
        plans.used = 26;
    } else if (s > v.now + START + 4000 || rounds < 10)                 /* wait: more will be known soon */
        return 0;
    else {
        rounds = rounds > 43 ? 43 : rounds;
        plans.used = rounds * 3 / 5;
    }
    plans.rounds = rounds;
    plans.round = 0;
    plans.until = s + plans.used * ROUND;
    if (!same(plan_at(s + 1500)) || !same(plan_at(s + rounds * ROUND / 2)) || !same(plan_at(s + rounds * ROUND))) {
        v.changed = 1;
        return 0;
    }
    off = absolute(plans.place - s - plans.way);
    if (off > 1900) {                                   /* very far away: to the platter, by the shortest way */
        plans.next = plans.exact = plans.jumps;
        if (s < v.t)
            s = v.t;
        order(s, platter_at(s), FADE);
        plans.until = v.t;
        return 1;
    }
    plans.far = 1984;                                   /* as far as the columns reach */
    fill(costs, 0xFFFFFFFF, sizeof costs / 4);
    fill(landed, 0, sizeof landed / 4);
    fill(quick, 0, sizeof quick / 4);
    cost[0] = 0;
    plans.left = plans.right = 0;
    v.state = 1;
    return 1;
}

/* follows the cheapest way back and writes down its jumps */
RARE static void follow(void)
{
    int c, best = plans.left, i, n = 0, number = 0, pass;
    for (c = best; c <= plans.right; c++)
        if (cost[c & (COLUMNS - 1)] < cost[best & (COLUMNS - 1)])
            best = c;
    for (pass = 0; pass < 2; pass++) {                  /* first only their number */
        for (i = plans.rounds - 1, c = best; i > 1; ) {
            int k = c & (COLUMNS - 1), s, fast = quick[i][k >> 5] >> (k & 31) & 1, from = origin[i][fast];
            if (!(landed[i][k >> 5] >> (k & 31) & 1)) {
                i--;
                continue;
            }
            i -= 2 - fast;
            if (i < plans.used) {
                if (!pass)
                    n++;
                else {
                    s = plans.s + i * ROUND;
                    k = (plans.jumps + --n) & (JUMPS - 1);
                    jump[k].s = s;
                    jump[k].way = plans.way + c * 64;
                    jump[k].fade = fast ? SHORT : FADE;
                    if (plans.until < s + jump[k].fade)
                        plans.until = s + jump[k].fade;
                }
            }
            c = from;
        }
        if (!pass)
            number = n;
    }
    plans.jumps += number;
    plans.last = plans.way;
    v.state = 2;
}

/* the jumps that have not been ordered yet do not count any more: a new plan, as soon as possible */
SMALL static void drop(void)
{
    plans.exact = plans.jumps = plans.next;
    plans.until = 0;
    v.state = 0;
}

/* one step; 0 = nothing to do for the moment */
FAST static int plan(void)
{
    int s, k = plans.next & (JUMPS - 1);
    if (v.state != 1 && plans.until && absolute(platter_at(plans.until) - plan_at(plans.until)) > 200) {
        drop();                                         /* the tempo has changed */
        return 1;
    }
    s = jump[k].s;
    if (plans.next < plans.exact && v.put - v.got < 3 && s < v.now + ORDER) {
        if (s < v.now + LEAD / 2 || s < v.t) {          /* too late */
            drop();
            return 1;
        }
        order(s, s + jump[k].way, jump[k].fade);
        plans.next++;
        return 1;
    }
    if (v.state == 1) {
        search();
        if (plans.round == plans.rounds)
            follow();
        return 1;
    }
    if (v.state) {
        if (plans.exact == plans.jumps)
            v.state = 0;
        else {
            k = plans.exact++ & (JUMPS - 1);
            s = jump[k].s;
            plans.last = jump[k].way = refine(s + plans.last, s + jump[k].way, jump[k].fade) - s;
        }
        return 1;
    }
    return plans.until < v.now + EARLIER && begin_plan();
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
RARE static void give_back(void)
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
RARE static void too_late(void)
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
        if (past > 20000) {                             /* the player has jumped forward: look() will see it, too */
            v.synced = 0;
            return;
        }
        if (past > 400) {
            too_late();
            return;
        }
        if (past >= -22) {
            DSP(FADE_BITS) = j->fade == FADE ? 10 : 9;
            DSP(FADE_AT) = SECOND - j->fade;
            DSP(JUMP) = 2 * wrapped(j->to - j->from);
            DSP(COUNT) = SECOND - j->fade;
            v.busy = j->fade / 44 + 3;
            return;
        }
    }
    if (DSP(COUNT) > 8000 && DSP(COUNT) < 20000) {
        if (absolute(wrapped((pointer(READ) - pointer(POSITION)) / 2)) < LIMIT)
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
    if (beat_busy)
        beat_tick();
}

/* ---- the main loop */

RARE static void leave(void)
{
    v.on = v.synced = 0;
    give_back();
}

/* starts from nothing. Only the kick of the song is kept: if it is heard again, it does not have to be learned */
RARE static void begin(void)
{
    int i, start = pointer(RING_START), back = play_behind > 12 ? 6000 : play_behind > 1 ? (play_behind - 1) * 588 : 0;
    v.on = v.synced = v.lost = v.changed = 0;
    give_back();
    v.busy = v.state = v.found = v.kicks = v.low1 = v.low2 = v.band1 = v.band2 = v.band3 = v.band4 = v.below = v.level_low = v.level_mid = v.level_high = v.strike = v.strongest = 0;
    v.after = v.earlier = v.active = v.fresh = v.choices = v.next_rise = v.risen = v.in_vain = 0;
    v.kept = v.learned = v.learned && v.reference;
    if (!v.kept)
        v.reference = v.least = 0;
    v.pending = v.hit = -1;
    v.put = v.got = 0;
    plans.next = plans.exact = plans.jumps = plans.until = 0;
    for (i = 0; i < 64; i++)
        energy[i] = 0;
    for (i = 0; i < RISES; i++)
        rises[i] = 0;
    v.platter = wrapped((pointer(POSITION) - start) / 2) + RING;
    v.sound = v.quiet ? v.platter : v.platter + wrapped((pointer(READ) - pointer(POSITION)) / 2);               /* without pitch lock, READ is an old value */
    v.now = v.t = 0;
    v.rd = v.sound;
    v.front = ((v.sound < v.platter ? v.sound : v.platter) - back + 63) & ~63;          /* a little of what is over: in a loop, its beginning */
    v.start = v.scan = v.tried = v.heard = v.front >> 5;
    v.blocked = v.scan - 1000;
    v.mark = v.front;
    v.mark_platter = v.platter;
    v.last_sample = 0;
    v.resume = v.ms;
    v.hold = AGAIN;
    v.synced = 1;
    v.on = 1;
}

/* the sound is somewhere else than planned, because a jump was missed or the DSP has made one. What is known about the music stays */
RARE static void again(int sound, int platter)
{
    v.synced = 0;
    v.now += samples_heard(platter - v.platter);
    v.sound = sound;
    v.platter = platter;
    v.t = v.now;
    v.rd = sound;
    if (v.lost) {
        v.mark = v.front;
        v.mark_platter = platter;
    }
    v.put = v.got = v.busy = v.state = v.lost = 0;
    plans.next = plans.exact = plans.jumps = plans.until = 0;
    v.synced = 1;
}

/* The platter is at another place, or the new pitch lock was off for a while. If this music is known already, as in a loop, nothing has to be done again. 1 = so it is */
RARE static int carry_on(void)
{
    int i, platter = v.platter + wrapped((pointer(POSITION) - pointer(RING_START)) / 2 - v.platter % RING);
    if (v.changed || platter < v.start * 32 || platter < v.front - 235000 || platter > v.front - 4096)
        return 0;
    for (i = 256; i < 16000 && platter + i + 64 < v.front; i += 2500)
        if (!same(platter + i))
            return 0;
    v.platter = platter;
    v.now += 100;
    again(platter + wrapped((pointer(READ) - pointer(POSITION)) / 2), platter);
    v.mark = v.front;
    v.mark_platter = platter;
    v.on = 1;
    return 1;
}

/* enough is known: from now on, the DSP does not jump by itself. If nothing gets planned all the same, it does so after half a second */
RARE static void take(void)
{
    int i;
    for (i = 0; i < 17; i++)
        DSP(TABLE + i) = 22050;
    plans.next = plans.exact = plans.jumps = plans.until = 0;
    v.since = v.ms;
    v.taken = 1;
}

/* where sound and platter are now; 0 = not in the middle of a jump, and everything as planned */
FAST static int look(void)
{
    int start = pointer(RING_START), platter, sound, now;
    platter = v.platter + wrapped((pointer(POSITION) - start) / 2 - v.platter % RING);
    if (platter - v.platter > 20000 || platter < v.platter - 200 || v.changed) {        /* another place: loop, cue point, search, next track */
        if (!carry_on())
            begin();
        return 1;
    }
    if (v.quiet) {
        v.platter = platter;
        return 0;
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

/* Everything that is left to do, but not longer than a third of the time that has passed since the last time. What is lost by rounding is made up for in the next turn */
FAST static void work(void)
{
    u32 begun = v.ms, most;
    int i, front, jumping, steps = 0, due = v.due + (int)(begun - v.ended);
    if ((boost_main_until || boost_play_until) && begun - v.ended < 100)               /* A key: first the player, which may have to jump to a cue point. The plans reach further than that */
        return;
    most = due < 6 ? 1 : due > 3 * MOST ? MOST : due / 3;
    v.alone = 1;
    do {
        jumping = look();
        front = v.platter + (play_ahead < 230 ? play_ahead - 5 : 225) * 588 - 64;       /* 3 s */
        /* If there is more music in memory, it is better to listen a little longer. The rest takes about as long as the listening. So this has to be twice as fast as the music, or the plans will come too late */
        if (!v.quiet && !v.taken && !v.lost && limit() - v.platter > (v.front >= front ? 13000 : 26000) && absolute(v.sound - v.platter) < 700 && (int)(v.ms - v.resume) >= 0
            && (v.front >= front || v.front - v.mark > 2 * (v.platter - v.mark_platter)))
            take();
        if (v.taken && !jumping && plan())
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
    due -= 3 * (int)(v.ms - begun);
    v.due = due > 12 ? 12 : due < -6 ? -6 : due;
}

/* in every pass of the main loop */
void pitch_step(void)
{
    int speed, steady = platter_lock_count >= 41, locked = setting(SET_LOCK) && prop_get(0x0C) == 1 && DSP(LOCK), before = 0;
    if (v.ready != READY)
        return;
    speed = (s16)DSP(SPEED);
    if (v.quiet == locked) {                            /* the key was pressed, or the setting changed. What is known about the music stays, see carry_on() */
        if (v.on)
            leave();
        v.quiet = !locked;
        before = locked;
    }
    /* After a push by hand, the original needs half a second until it holds the tempo exactly again. Until then the speed varies a little. That is no reason to give up what is known: it
       is only made smoother. When somebody scratches, platter.c switches pitch lock off */
    v.speed = steady || !v.on ? speed : v.speed + ((speed - v.speed) >> 2);
    if ((locked ? platter_follow && speed >= 1700 && speed <= 2400 && (steady || v.on || v.front) : speed >= 900 && speed <= 3300 && beat_wanted()) && dsp_program == 0
        && !(DSP(0xB4) & 0x600) && DSP(0x8B) == 0x6220) {       /* not paused, no jump of the player, and not the short loop that is played when there is no audio */
        if (!v.on && v.front && carry_on()) {
            if (before)                                 /* it has been listening already, for the tempo: what it is ahead shows that it is fast enough, see take() in work() */
                v.mark = v.mark_platter;
        } else if (!v.on) {
            if (locked && !steady)
                return;
            begin();
        }
        if (v.ms - v.ended >= TURN)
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
