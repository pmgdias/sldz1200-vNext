/* Figures for the measurement page of SC (../sc/figures.c): how fast the decoder and the card are on the real unit. The simulation cannot tell that.

   While music plays, the times are taken along the way. The two tests run in task 2 in the gaps between the requests of SC, a piece at a time, so a request never waits
   for long. They only read from the card. Times are taken from the 2 ms counter: averages are exact, a single value is not. */
#include "vnext.h"
#include "disk.h"

enum { PLAYING, DECODER, DECODER_DONE, NO_MP3, CARD, CARD_DONE, FAILED };       /* what the figures belong to; ../sc/figures.c has the same list */
#define TEST_SECONDS 30                 /* of music */
#define PIECE 300                       /* ms; task 1 waits up to 500 ms for task 2 */
#define SLOTS 4                         /* so many blocks must be free, or the original does not take a finished frame from the decoder (000028a4) */
#define READS 64                        /* of 32 KB, for each half of the card test */
#define SECTORS 64

struct mean { u32 sum, count, max; };
static u8 state;
static struct mean decoding, reading;   /* ms per frame, ms per 32 KB */
static u32 read_bytes;                  /* in KB */
static u32 speed_blocks, speed_ms, speed_min;           /* delivery of requests */
static u32 errors_before, retries_before;
static u32 fed;                         /* time when the decoder got its last frame, 0 = not known */
static u32 now(void) { return main_get_ticks_2ms(); }

static void add(struct mean *m, u32 ms)
{
    m->sum += ms;
    m->count++;
    if (ms > m->max)
        m->max = ms;
}

/* ---- while music plays */

/* Before a frame is handed over: waits for the one before, as the original does right afterwards, and takes its time. If it is finished already, nobody knows since when */
void measure_wait(void)
{
    u32 full = 0;
    if (fed && dsp_out_pending) {
        while (dsp_out_pending && now() - fed < 50)     /* longer than any frame takes; for a decoder that is stuck there is the time limit of the original */
            full |= dsp_tx_ring_free_slots() < SLOTS;   /* then the decoder is not to blame */
        if (!full && !dsp_out_pending)
            add(&decoding, 2 * (now() - fed));
    }
    fed = 0;
}

void measure_fed(void) { fed = now() | 1; }

/* the reader of the song that plays has filled its window */
void measure_read(u32 bytes, u32 since)
{
    add(&reading, 2 * (now() - since));
    read_bytes += bytes >> 10;
}

/* a request has been served completely. Short ones say little: finding the place and the first frames take most of the time */
void measure_request(u32 blocks, u32 since)
{
    u32 ms = 2 * (now() - since), speed;
    if (blocks < 75 || state != PLAYING || !ms)
        return;
    speed = blocks * 4000 / (3 * ms);
    speed_blocks += blocks;
    speed_ms += ms;
    if (!speed_min || speed < speed_min)
        speed_min = speed;
}

static void reset(void)
{
    state = PLAYING;
    memset(&decoding, 0, sizeof decoding);
    memset(&reading, 0, sizeof reading);
    read_bytes = speed_blocks = speed_ms = speed_min = 0;
    errors_before = card_errors;
    retries_before = card_retries;
}

/* ---- the tests. SC asks for them in task 1, they run in task 2 */

static volatile u8 wanted, start;       /* DECODER, CARD or PLAYING = none; start: task 2 has not begun with it yet. Only task 2 changes the variables of a test */
static u32 test_track, test_from;       /* song (with album, as SC writes it) and place, in 1/75 s */
static u32 frame, first_frame, frames, position, test_ms;        /* decoder */
static u8 opened, found;                /* found: position is valid */
static struct mean ordered, scattered;
static u32 reads;

/* a piece of the decoder test: decodes one frame after the other, as fast as possible, and throws the sound away */
static void decode_piece(void)
{
    static u32 buffer[1444 / 4];
    struct track *t = &tracks[song_of(test_track)];
    u32 since, n = 0, bad = 0;
    u8 h[4];

    if (t->length <= BAD_TRACK || t->wav || vn.message) {
        state = NO_MP3;
        return;
    }
    if (!opened || cdmp3_track_word != (SD_ALBUM << 12 | test_track)) {        /* first piece, or SC has asked for audio in between */
        cd_open_track = 0xFFFF;
        cdmp3_prepare(SD_ALBUM | test_track >> 12, test_track & 0xFFF);
        if (!cdmp3_data_end || cdmp3_dsp_begin()) {
            state = FAILED;
            return;
        }
        opened = 1;
    }
    if (!found) {
        u32 rest, last = t->length > 75 * TEST_SECONDS ? t->length - 75 * TEST_SECONDS : 0;
        first_frame = frame = mp3_sector_to_frame(test_from < last ? test_from : last, &rest);
        frames = mp3_sector_to_frame(75 * TEST_SECONDS, &rest);
        lock();
        position = !vn.active ? 0xFFFFFFFF : frame ? play_frame_offset(frame) : t->start;
        unlock();
        found = frame == 0 || position != 0;                                    /* 0: the index does not reach that far yet. The first frame can really lie at 0 */
        if (position == 0xFFFFFFFF)
            state = FAILED;
        return;
    }
    cdmp3_first_frame = cdmp3_last_frame = 0xFFFFFFFF;                          /* no frame is wanted: the original throws the sound away */
    since = now();
    while (frame - first_frame < frames && position + 4 <= t->end && !sdplay_req_active && !start && 2 * (now() - since) < PIECE) {
        u32 odd = cdmp3_carry != 0;
        lock();
        n = vn.active && play_read(position, h, 4) == 4 ? frame_length(h) : 0;
        bad = !n || n > sizeof buffer - 2 || play_read(position + odd, buffer, n - odd) < n - odd;
        unlock();
        if (bad || vn_cdmp3_dsp_feed(frame, (u8 *)buffer, n - odd))
            break;
        position += n;
        frame++;
    }
    measure_wait();
    bad |= dsp_out_wait_done() != 0;
    test_ms += 2 * (now() - since);
    if (bad && frame - first_frame < 100)
        state = FAILED;
    else if (bad || frame - first_frame >= frames || position + 4 > t->end)
        state = DECODER_DONE;
    if (state != DECODER)
        cdmp3_track_word = 0xFFFFFFFF;                                          /* the player opens its track again */
}

/* a piece of the card test: one read of 32 KB, first in order from the start of the files, then all over the card */
static void read_piece(void)
{
    static u32 buffer[SECTORS * 128], random;
    u32 begin = 0, size = card_sectors(), sector, since;
    int r;

    if (card_fs.fs_type && card_fs.n_fatent > 2) {
        begin = card_fs.database;
        size = (card_fs.n_fatent - 2) * card_fs.csize;
    }
    if (size < 2 * READS * SECTORS || reads == 2 * READS) {
        state = reads ? CARD_DONE : FAILED;
        return;
    }
    if (reads < READS)
        sector = begin + reads * SECTORS;
    else {
        random = random * 1103515245 + 12345;
        sector = begin + (random >> 8) % (size / SECTORS) * SECTORS;
    }
    lock();
    since = now();
    r = vn.active ? card_read(sector, buffer, SECTORS) : -1;
    if (r == 0)
        add(reads < READS ? &ordered : &scattered, 2 * (now() - since));
    unlock();
    reads++;
    if (r && card_errors - errors_before >= MAX_ERRORS)
        state = FAILED;
}

/* called in task 2 while SC wants nothing. 1 = a test is running */
int measure_step(void)
{
    if (start) {
        if (state == DECODER)
            cdmp3_track_word = 0xFFFFFFFF;              /* broken off */
        reset();
        memset(&ordered, 0, sizeof ordered);
        memset(&scattered, 0, sizeof scattered);
        position = opened = found = test_ms = reads = frame = first_frame = 0;
        state = wanted;
        start = 0;
    }
    if (state == DECODER)
        decode_piece();
    else if (state == CARD)
        read_piece();
    else
        return 0;
    return 1;
}

/* the card has changed or is gone */
void measure_forget(void)
{
    wanted = PLAYING;
    start = 0;
    reset();
}

/* ---- questions of SC, in task 1. code: 10 figures, 11 begin again, 12 decoder test, 13 card test. The answer has 32 bytes: 16 numbers, low byte first */
static u8 *put(u8 *p, u32 v)
{
    if (v > 0xFFFF)
        v = 0xFFFF;
    p[0] = v;
    p[1] = v >> 8;
    return p + 2;
}

static u32 kb_per_s(const struct mean *m) { return m->sum ? m->count * (SECTORS / 2 * 1000) / m->sum : 0; }

void measure_answer(u32 code, u32 track, u32 from, u8 *p)
{
    const struct track *t;
    u32 done, percent, speed;

    if (code >= 0x11 && code <= 0x13) {
        test_track = track;
        test_from = from;
        wanted = code == 0x12 ? DECODER : code == 0x13 ? CARD : PLAYING;
        if (wanted == PLAYING && state != DECODER && state != CARD)
            reset();                                    /* at once, also while SC gets audio */
        else
            start = 1;
    }
    t = &tracks[song_of(wanted == PLAYING ? track : test_track)];
    done = start ? 0 : frame - first_frame;
    percent = start ? 0 : wanted == CARD ? reads * 100 / (2 * READS) : wanted == DECODER && frames ? done * 100 / frames : 0;
    if (wanted == DECODER)                              /* playing time of the frames / time they took */
        speed = test_ms ? (u32)((unsigned long long)done * samples_per_frame(t) * 1000 / (441 * test_ms)) : 0;
    else
        speed = speed_ms ? speed_blocks * 4000 / (3 * speed_ms) : 0;
    p[0] = 'M';
    p[1] = start ? wanted : state;
    p = put(p + 2, percent);
    p = put(p, t->length > BAD_TRACK ? t->kbps : 0);    /* 0 = variable */
    *p++ = t->rate;
    *p++ = t->wav | t->big << 4;                        /* 0 = MP3 */
    p = put(p, speed);
    p = put(p, wanted == DECODER ? 0 : speed_min);
    p = put(p, decoding.count ? decoding.sum * 10 / decoding.count : 0);
    p = put(p, decoding.max);
    if (wanted == CARD) {
        p = put(p, kb_per_s(&ordered));
        p = put(p, ordered.max);
        p = put(p, kb_per_s(&scattered));
        p = put(p, scattered.max);
    } else {
        p = put(p, reading.sum ? read_bytes * 1000 / reading.sum : 0);
        p = put(p, reading.max);
        p = put(put(p, 0), 0);
    }
    p = put(p, card_errors - errors_before);
    p = put(p, card_retries - retries_before);
    put(put(p, card_lines()), 0);
}
