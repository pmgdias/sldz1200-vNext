/* SC processor: the exact tempo of a song on the card, and jumps by whole beats with TRIM - and +.

   The tempo. pitch.c learns the kick of the song and finds it up to three seconds ahead, always at the same point of the sound. Here a straight line is laid through these places,
   counted in half beats: its slope is the length of half a beat. After about 17 s of music that is exact to 0.01 beats per minute. The value of the tag, a whole number, is where it
   begins, and shows which of 64, 128 and 256 is meant. It may be wrong, so an even kick beside the grid counts more. Without a steady kick there is no result.
   Kicks are only compared with each other within a "section": when pitch.c learns a better pattern, all places move by the same few milliseconds. So every section has its own offset,
   but all have the same slope. The numbers come from tests with 60 songs, see docs/pitch-lock.md, "Exact tempo".

   The jump. The DSP goes to any sample if it is told to, and the player follows, as long as the music there is already in memory. Then nothing has to be loaded, and the beat goes on.
   beat_tick() takes the volume away for about 5 ms, because the two places are never exactly the same. By how much a jump was late is added to the next one.

   Everything runs in the main task, except beat_tick(), which is called every ms by the timer. */
#include "ui.h"

typedef long long s64;
#define LARGE __attribute__((section(".bss.large")))    /* zero after power-on */

/* original program, addresses in fw.ld */
u32 main_get_ticks(void);                               /* unit 2 ms */
int play_get_bpm(void);
void play_req_jump(int bank, int album, int track, int frame);
extern const struct tag { u32 song; int frame; u32 flags; } play_ring_tags[1500];     /* what is in memory. song: track, album from bit 12, card bit 24 */
extern volatile u32 play_track_id;                      /* the same for the current song */
extern volatile int play_position, play_ahead, play_behind;     /* in blocks of 588 samples */
extern volatile u8 dsp_program;                         /* 0 = the player */
extern u32 prop_values[];

/* memory of the DSP, by its own addresses, see analysis/notes/dsp_fx_engine.md */
#define DSP(a) (*(volatile u16 *)(0x40000 + 2 * (a)))
enum { PART = 0x8B, TARGET = 0xAA, SPEED = 0xAD, GAIN = 0xAE, COMMAND = 0xB4, POSITION = 0xB5, GAIN_NOW = 0xB7, RING_START = 0x7044 };
enum { SEEK = 0x200, PAUSED = 0x400 };                  /* COMMAND */

#define RING 882000
#define BLOCK_SIZE 588
#define SONG 0x1FFFFFF
#define P_LOOP 0x23
#define HALF_MINUTE 1323000                             /* samples: this divided by the beats per minute is half a beat */
#define NEAR 441                                        /* 10 ms: a kick that is farther from the grid is something else */
#define PLACES 8192                                     /* half beats of a song */
#define ENOUGH 25                                       /* blocks that have to be in memory behind the target of a jump: 0.33 s */

struct sums { int n; s64 k, r, kk, kr, rr; };           /* k = half beats, r = samples beside the grid */

static struct {
    u32 song, medium;                                   /* which song this is, as in the tags; 0 = none */
    u32 id, kind;                                       /* the same as the player has it, and the kind of medium */
    int size;                                           /* half a beat in samples as assumed; 0 = not known */
    int half;                                           /* as measured, in 1/256 samples */
    int sure;                                           /* 1 = good enough for a jump and to correct a wrong tag, 2 = exact to 0.01 */
    int kept;                                           /* the last result with sure = 2; 0 = none */
    int bpm, tag;                                       /* in 0.01, for the display; the value of the tag that belongs to it */
    u8 started, fresh, doubt, finished;                 /* fresh: a new section; doubt: the tag is not to be believed */
    int misses, attempts;
    int k, x;                                           /* the last kick, */
    int first_k, first_x;                               /* and the first one of this section */
    int low, high;                                      /* half beats covered */
    int gap[8], gaps, before;                           /* distances of the last kicks, which decide without a tag */
    struct sums now, all;                               /* this section; the ones before, without their offsets */
    int sections;
    u32 heard, last;                                    /* for how long this song has been listened to, only for the tempo */
    u32 seen[PLACES / 32];                              /* half beats that have been counted. In a loop, the same kicks come again and again */
} b LARGE;

static struct { u32 song, medium; int half; } results[64] LARGE;        /* songs of the last hours: these do not have to be measured again */
static int next_result LARGE;

enum { ORDERED, FADING, MOVED };
volatile u8 beat_busy __attribute__((section(".bss.fast")));       /* asked for every ms: internal RAM */
static volatile struct { u8 state, ticks; u16 gain; int distance, to, late; } move LARGE;
static struct { int beats; u32 until, lit; } wish LARGE;                 /* beats 0 = none. until: then it is given up. lit: so long the display shows the last one */

static int absolute(int v) { return v < 0 ? -v : v; }

/* ---- the tempo */

static void open_section(void)
{
    static const struct sums zero;
    b.now = zero;
    b.fresh = 1;
}

static void clear(void)
{
    static const struct sums zero;
    int i;
    b.all = zero;
    b.sections = b.started = b.misses = b.sure = 0;
    for (i = 0; i < PLACES / 32; i++)
        b.seen[i] = 0;
    open_section();
}

/* adds the open section to t, each value as its distance from the mean of the section */
static void add_section(struct sums *t)
{
    const struct sums *s = &b.now;
    if (s->n < 2)
        return;
    t->n += s->n;
    t->kk += s->kk - s->k * s->k / s->n;
    t->kr += s->kr - s->k * s->r / s->n;
    t->rr += s->rr - s->r * s->r / s->n;
}

static void close_section(void)
{
    b.sections += b.now.n > 1;
    add_section(&b.all);
    open_section();
}

/* beats per minute in the tag of this song, 0 = not there or not known yet */
static int tagged(void)
{
    return b.song && song_bpm.medium == b.medium && (song_bpm.track | 0x1000000) == (int)b.song ? song_bpm.value : 0;
}

/* half a beat, so that the tempo is that of the tag or of the original's detector, and not half or double */
static int folded(int half)
{
    int usual = b.doubt ? 0 : tagged();
    if (!usual)
        usual = play_get_bpm();
    if (!usual)
        return half;
    usual = (HALF_MINUTE << 8) / usual;
    while (half > usual + usual / 3)
        half >>= 1;
    while (half < usual - usual / 3)
        half <<= 1;
    return half;
}

/* The tag is shown at once, because it is exact in most songs. The first measurement comes after a few seconds and may be up to 0.06 beside, so until the final one
   only a difference of 0.1 counts: otherwise the last digit would change with every kick */
static void publish(void)
{
    int i, v, whole;
    if (b.tag != tagged()) {
        b.tag = tagged();
        b.bpm = 100 * b.tag;
    }
    if (!b.kept && !b.sure)
        return;
    i = folded(b.kept ? b.kept : b.half);
    v = ((s64)HALF_MINUTE * 25600 + i / 2) / i;
    whole = (v + 50) / 100 * 100;
    if (absolute(v - whole) < (b.kept ? 2 : 10))         /* 0.01 is as exact as it gets, and nearly all songs have a whole number */
        v = whole;
    if (b.kept || absolute(v - b.bpm) >= 10)
        b.bpm = v;
}

static void measure(void)
{
    struct sums t = b.all;
    int d, m = b.sections + (b.now.n > 1), i;
    s64 v;
    add_section(&t);
    b.half = b.size << 8;
    b.sure = 0;
    if (t.n < 6 || t.kk < 700)                          /* 700: eight half beats in a row, and a little more */
        return;
    d = (t.kr << 8) / t.kk;
    b.half += d;
    if (t.n < 8)
        return;
    v = (t.rr - (d * t.kr >> 8)) / (t.n - m > 2 ? t.n - m - 1 : 1);          /* mean square of what is left beside the line; */
    v = v < 25 ? 25 : v;                                /* less than 5 samples is not to be believed */
    if (v >= t.kk)
        return;
    b.sure = 1;                                         /* the length of half a beat is known to one sample, */
    if (16 * v >= t.kk || b.high - b.low < 80) {
        publish();
        return;
    }
    b.sure = 2;                                         /* or to a quarter of one. At 125 beats per minute that is 0.003 */
    if (!b.kept) {
        i = next_result++ & 63;
        results[i].song = b.song;
        results[i].medium = b.medium;
    }
    b.kept = b.half;
    for (i = 0; i < 64; i++)
        if (results[i].song == b.song && results[i].medium == b.medium)
            results[i].half = b.half;
    b.finished = b.high - b.low >= 120;
    publish();
}

static void count(int k, int x)
{
    s64 r;
    u32 *word = &b.seen[k >> 5], bit = 1u << (k & 31);
    b.k = k;
    b.x = x;
    if (*word & bit)
        return;
    *word |= bit;
    if (k < b.low)
        b.low = k;
    if (k > b.high)
        b.high = k;
    if (b.fresh) {
        b.first_k = k;
        b.first_x = x;
        b.fresh = 0;
    }
    k -= b.first_k;
    r = x - b.first_x - k * b.size;
    b.now.n++;
    b.now.k += k;
    b.now.r += r;
    b.now.kk += k * k;
    b.now.kr += k * r;
    b.now.rr += r * r;
    measure();
}

/* the usual distance of two kicks; *alike = how many of the last eight are like that */
static int usual_gap(int x, int *alike)
{
    int d = x - b.before, i, k, n, sum = 0, best = 0;
    if (b.before && d > 11000 && d < 60000)
        b.gap[b.gaps++ & 7] = d;
    b.before = x;
    *alike = 0;
    if (b.gaps < 8)
        return 0;
    for (i = 0; i < 8; i++) {
        for (n = k = d = 0; k < 8; k++)
            if (absolute(b.gap[i] - b.gap[k]) < 250) {
                n++;
                d += b.gap[k];
            }
        if (n > best) {
            best = n;
            sum = d;
        }
    }
    *alike = best;
    return sum / best;
}

/* called by pitch.c for every kick that it has recognised, with its place in memory */
void beat_kick(int place)
{
    int i = place % RING, x, d, n, off, gap, alike;
    const struct tag *t = &play_ring_tags[i / BLOCK_SIZE];
    if (!b.song || (t->song & SONG) != b.song)          /* already the next song */
        return;
    x = t->frame * BLOCK_SIZE + i % BLOCK_SIZE;
    gap = usual_gap(x, &alike);
    if (alike == 8 && b.size) {
        n = (2 * gap / b.size + 1) >> 1;
        if (absolute(gap - n * b.size) * 16 > b.size) { /* an even kick beside the grid */
            b.size = 0;
            b.doubt = 1;
        }
    }
    if (!b.size) {
        if (!b.doubt && tagged())
            b.size = HALF_MINUTE / tagged();
        else if (alike < 5)
            return;
        else {                                          /* 76 to 150 beats per minute, as in the original */
            while (gap > 34816)
                gap >>= 1;
            while (gap < 17640)
                gap <<= 1;
            b.size = gap >> 1;
        }
        clear();
        b.half = b.size << 8;
    }
    if (!b.started) {
        b.started = 1;
        b.low = b.high = PLACES / 2;
        count(PLACES / 2, x);
        return;
    }
    d = x - b.x;
    n = (int)(((s64)absolute(d) << 9) / b.half + 1) >> 1;
    n = d < 0 ? -n : n;
    off = absolute(d - (int)((s64)n * b.half >> 8));
    if (b.k + n < 0 || b.k + n >= PLACES)
        return;
    if (absolute(n) > 60 + 4 * (b.high - b.low))        /* so far away that the number may be wrong. In a section of its own that does no harm */
        close_section();
    if (off > (b.fresh ? b.half >> 10 : NEAR)) {
        if (++b.misses > 12) {
            if (++b.attempts > 1 || !tagged()) {
                b.doubt = 1;
                b.size = 0;
            }
            clear();
        }
        return;
    }
    if (b.misses)
        b.misses--;
    count(b.k + n, x);
}

/* called by pitch.c when another pattern is used from now on */
void beat_pattern(void)
{
    close_section();
    b.before = 0;
}

/* called by pitch.c when the new pitch lock is not in use: shall it listen to the music all the same? */
int beat_wanted(void)
{
    u32 now = main_get_ticks(), passed = now - b.last;
    if (!b.song || b.finished || b.heard > 60000 || prop_get(P_PLAY) != 1)          /* two minutes without a steady kick are enough */
        return 0;
    b.last = now;
    if (passed < 100)
        b.heard += passed;
    return 1;
}

/* beats per minute at normal speed in 0.01, from the tag until they are measured; 0 = neither */
int beat_bpm(void) { return b.bpm; }

/* which song is it? */
static void follow_song(void)
{
    u32 song = play_track_id, medium = prop_values[P_MEDIUM_ID], kind = prop_values[P_MEDIUM];
    int i;
    if (song == b.id && medium == b.medium && kind == b.kind) {         /* as nearly always */
        if (b.tag != tagged())
            publish();
        return;
    }
    b.id = song;
    b.kind = kind;
    song &= SONG;
    b.song = song = kind == 1 && song >> 24 && (song & 0xFFF) < BLOCK ? song : 0;
    b.medium = medium;
    b.size = b.kept = b.doubt = b.finished = b.attempts = b.gaps = b.before = b.heard = b.bpm = b.tag = 0;
    wish.beats = wish.lit = move.late = 0;
    clear();
    for (i = 0; i < 64; i++)
        if (song && results[i].song == song && results[i].medium == medium) {
            b.kept = results[i].half;
            b.finished = 1;
        }
    publish();
}

/* ---- the jump */

static int pointer(int a)                               /* two words that may change while they are read */
{
    int high, low;
    do {
        high = DSP(a);
        low = DSP(a + 1);
    } while (high != DSP(a));
    return high << 16 | low;
}

/* half a beat in 1/256 samples, as well as it is known; 0 = not at all */
static int half_beat(void)
{
    int v;
    if (b.kept || b.sure)
        return folded(b.kept ? b.kept : b.half);
    v = b.doubt || !tagged() ? play_get_bpm() : tagged();
    return v ? (HALF_MINUTE << 8) / v : 0;
}

/* how many beats TRIM jumps, 0 = not possible: no card, no tempo, or a loop is running */
int beat_size(void)
{
    return b.song && prop_get(P_LOOP) != 1 && (b.kept || b.sure || tagged() || play_get_bpm()) ? 2 << setting(SET_JUMP) : 0;
}

/* the jump that was just made or is about to be: beats, negative = back; 0 = none */
int beat_jumping(void)
{
    return (int)(wish.lit - main_get_ticks()) > 0 && beat_size() ? wish.beats : 0;
}

static void done(int waiting)
{
    wish.until = 0;
    wish.lit = waiting ? main_get_ticks() + 500 : main_get_ticks();
}

/* tries to do what the key has asked for. If the music at the target is not in memory yet, it is tried again in the next pass: later is as good, because it is still a whole number of beats */
static void try_jump(void)
{
    s64 way = (s64)half_beat() * 2 * wish.beats;
    int distance = (int)((way + 128) >> 8) + move.late, place, frame, rest, ahead, length = prop_get(P_LENGTH);
    const struct tag *t;

    if (beat_busy)
        return;
    if (!beat_size()) {
        done(0);
        return;
    }
    if (prop_get(P_PLAY) != 1 && DSP(COMMAND) & PAUSED) {               /* it stands still: the original goes there, to the nearest block */
        rest = play_position * BLOCK_SIZE + distance;
        frame = (rest + BLOCK_SIZE / 2) / BLOCK_SIZE;
        if (rest >= 0 && frame < length) {
            move.late = rest - frame * BLOCK_SIZE;
            play_req_jump(0, b.song >> 12 & 0xFFF, b.song & 0xFFF, frame);
            done(1);
        } else
            done(0);
        return;
    }
    if (DSP(COMMAND) & (PAUSED | SEEK) || DSP(PART) != 0x6220 || dsp_program)        /* just jumping, or a short loop because there is no music */
        return;
    place = (pointer(POSITION) - pointer(RING_START)) / 2;
    if (place < 0 || place >= RING)
        return;
    t = &play_ring_tags[place / BLOCK_SIZE];
    rest = t->frame * BLOCK_SIZE + place % BLOCK_SIZE + distance;
    if ((t->song & SONG) != b.song)
        return;
    frame = rest / BLOCK_SIZE;
    if (rest < 0 || frame + ENOUGH >= length) {         /* before the beginning or behind the end */
        done(0);
        return;
    }
    ahead = frame - play_position;
    if (ahead > play_ahead - ENOUGH || ahead < 2 - play_behind)
        return;
    t = &play_ring_tags[(place + distance + RING) % RING / BLOCK_SIZE];
    if ((t->song & SONG) != b.song || t->frame != frame || t->flags >> 28 & 1)
        return;
    move.distance = distance;
    move.late = 0;
    move.state = ORDERED;
    beat_busy = 1;
    done(1);
}

/* TRIM - or + on the main screen */
void beat_key(int forward)
{
    int beats = beat_size();
    if (!beats)
        return;
    wish.beats = forward ? beats : -beats;
    wish.until = main_get_ticks() + 1500;               /* 3 s */
    wish.lit = wish.until + 1;
    try_jump();
}

/* in every pass of the main loop */
void beat_step(void)
{
    follow_song();
    if (!wish.until)
        return;
    if ((int)(main_get_ticks() - wish.until) >= 0)
        done(0);
    else
        try_jump();
}

/* every ms while beat_busy is 1, in the interrupt of the timer. While the player moves the position itself, it is paused, and has set the volume to 0: then its order counts */
void beat_tick(void)
{
    int start, place, d;
    if (DSP(COMMAND) & PAUSED) {
        beat_busy = 0;
        return;
    }
    start = pointer(RING_START);
    place = (pointer(POSITION) - start) / 2;
    if (move.state == ORDERED) {
        move.gain = DSP(GAIN);
        DSP(GAIN) = 0;
        move.ticks = 0;
        move.state = FADING;
    } else if (move.state == FADING) {
        if (DSP(GAIN_NOW) && ++move.ticks < 20) {
            DSP(GAIN) = 0;                              /* a message of the platter may have turned it up again */
            return;
        }
        d = place + move.distance;
        d = d < 0 ? d + RING : d >= RING ? d - RING : d;
        move.to = d;
        d = start + 2 * d;
        DSP(TARGET) = d >> 16;
        DSP(TARGET + 1) = d;
        DSP(COMMAND) = DSP(COMMAND) | SEEK;
        move.ticks = 0;
        move.state = MOVED;
    } else if (++move.ticks == 1)
        DSP(GAIN) = move.gain;                          /* not earlier: the DSP needs up to 0.8 ms until it is there */
    else if (move.ticks == 5) {
        d = move.to + ((short)DSP(SPEED) * 441 >> 12) - place;          /* where it should be after 5 ms, and where it is */
        d = d > RING / 2 ? d - RING : d < -RING / 2 ? d + RING : d;
        if (absolute(d) < 200)
            move.late = d;
        beat_busy = 0;
    }
}
