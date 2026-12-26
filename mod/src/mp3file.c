/* Reading MP3 files: where the audio starts and ends, how long it is, and where a given frame lies.
   Tags (ID3v1, ID3v2, APEv2) and the information frame of the encoder are hidden from the player, which therefore sees nothing but MP3 frames. */
#include "vnext.h"
#include "disk.h"

#define WINDOW 32768                    /* most bytes read from the card at a time */
#define FRAGMENTS 512
struct reader {
    FIL file;
    u32 window_pos, window_len, chunk;  /* chunk = bytes to read at a time */
    u32 failed;                         /* a read error has occurred */
    DWORD map[2 * FRAGMENTS];           /* cluster runs, so that seeking does not have to follow the FAT */
    u32 window[WINDOW / 4];
};
static struct reader player, examiner;  /* used by task 2 and task 1 */

int reader_open(struct reader *r, const struct track *t)
{
    struct place at = { t->cluster, t->size, t->flat };
    disk_open_file(&r->file, &card_fs, &at);
    r->window_len = r->failed = 0;
    r->chunk = WINDOW;
    disk_link_map(&r->file, r->map, 2 * FRAGMENTS);     /* works without the map, too, only slower */
    return 0;
}

/* returns the number of bytes, less than n at the end of the file or after an error */
u32 reader_read(struct reader *r, u32 pos, void *buf, u32 n)
{
    u8 *to = buf;
    u32 done = 0, since;
    while (done < n) {
        u32 o = pos - r->window_pos, k;
        if (o >= r->window_len) {
            UINT got = 0;
            if (pos >= r->file.obj.objsize)
                break;
            r->window_pos = pos & ~511;                 /* whole sectors go straight into the window */
            r->window_len = 0;
            since = main_get_ticks_2ms();
            if (f_lseek(&r->file, r->window_pos) != FR_OK || f_read(&r->file, r->window, r->chunk, &got) != FR_OK || got == 0) {
                r->file.err = 0;
                r->failed = 1;
                break;
            }
            r->window_len = got;
            if (r == &player && got == WINDOW)
                measure_read(got, since);
            continue;
        }
        k = r->window_len - o;
        if (k > n - done)
            k = n - done;
        memcpy(to + done, (u8 *)r->window + o, k);
        done += k;
        pos += k;
    }
    return done;
}

/* ---------------------------------------------------------------- frame headers */
static const u16 rates[16] = {0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0};
static const u16 hertz[4] = {44100, 48000, 32000, 0};
static const u16 samples[3] = {1152, 1058, 1586};       /* per frame, after the decoder's conversion to 44.1 kHz (table at 00132ca8) */

u32 samples_per_frame(const struct track *t) { return samples[t->rate]; }

/* length of the frame, 0 = not an MPEG-1 layer III header */
u32 frame_length(const u8 *h)
{
    u32 kbps = rates[h[2] >> 4], hz = hertz[h[2] >> 2 & 3];
    if (h[0] != 0xFF || (h[1] & 0xFE) != 0xFA || !kbps || !hz)
        return 0;
    return 144000 * kbps / hz + (h[2] >> 1 & 1);
}

/* The decoder works one frame behind and has an input buffer of 2848 bytes: two frames and 511 bytes of older data must fit.
   Only 320 kbps at 32 kHz (1440 bytes) is too long; it plays as noise. */
#define DECODER_LIMIT 1168

static int same_kind(const u8 *a, const u8 *b) { return ((a[2] ^ b[2]) & 0x0C) == 0; }          /* sampling rate */

/* does a frame start here, followed by another one? returns its length */
static u32 frame_at(struct reader *r, u32 pos, u32 end, u8 *h)
{
    u8 next[4];
    u32 n;
    if (reader_read(r, pos, h, 4) < 4 || !(n = frame_length(h)))
        return 0;
    if (pos + n + 4 > end)
        return pos + n <= end ? n : 0;                  /* the last frame has no successor */
    return reader_read(r, pos + n, next, 4) == 4 && frame_length(next) && same_kind(h, next) ? n : 0;
}

/* Goes on from pos to the first place where two frames follow each other: skips padding and rubbish. n = length of the first frame, 0 = there is none
   within 64 KB. MPEG-2 and 2.5 (16, 22.05, 24 kHz and less) are given up at once; the player cannot use them. */
static u32 find_frame(struct reader *r, u32 pos, u32 end, u8 *h, u32 *n)
{
    u32 limit = pos + 0x10000;
    *n = 0;
    if (reader_read(r, pos, h, 2) == 2 && h[0] == 0xFF && ((h[1] & 0xFE) == 0xF2 || (h[1] & 0xFE) == 0xE2))
        return pos;
    while (!(*n = frame_at(r, pos, end, h)) && !r->failed && ++pos < limit && pos + 4 <= end) {
        u32 o = pos - r->window_pos;
        while (o < r->window_len && ((u8 *)r->window)[o] != 0xFF)               /* every frame starts with FF */
            o++, pos++;
    }
    return pos;
}

static u32 be32(const u8 *p) { return p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
static u32 le32(const u8 *p) { return p[3] << 24 | p[2] << 16 | p[1] << 8 | p[0]; }

static u32 skip_id3v2(struct reader *r, u32 pos)
{
    u8 h[10];
    while (reader_read(r, pos, h, 10) == 10 && h[0] == 'I' && h[1] == 'D' && h[2] == '3' && !((h[6] | h[7] | h[8] | h[9]) & 0x80))
        pos += 10 + (h[6] << 21 | h[7] << 14 | h[8] << 7 | h[9]) + (h[5] & 0x10 ? 10 : 0);
    return pos;
}

static u32 cut_end_tags(struct reader *r, u32 end)
{
    u8 b[32];
    if (end > 128 && reader_read(r, end - 128, b, 3) == 3 && b[0] == 'T' && b[1] == 'A' && b[2] == 'G')
        end -= 128;
    if (end > 32 && reader_read(r, end - 32, b, 32) == 32 && be32(b) == 0x41504554 && be32(b + 4) == 0x41474558) {      /* APETAGEX */
        u32 n = le32(b + 12) + (b[23] & 0x80 ? 32 : 0);
        if (n < end)
            end -= n;
    }
    return end;
}

/* offset of frame n of a file with constant bit rate; the padding pattern of the encoder shifts it by a byte at most */
static u32 cbr_offset(struct reader *r, const struct track *t, u32 n)
{
    static const signed char order[5] = {0, 1, -1, 2, -2};
    u32 hz = hertz[t->rate], unit = 144000 * t->kbps, base, i;
    u8 h[4];
    base = t->start + n * (unit / hz) + (u32)(((unsigned long long)n * (unit % hz)) / hz);
    for (i = 0; i < 5; i++) {
        u32 p = base + order[i];
        if (p >= t->start && p < t->end && frame_at(r, p, t->end, h) && rates[h[2] >> 4] == t->kbps)
            return p;
    }
    return 0xFFFFFFFF;
}

/* Number of the last frame of a file with constant bit rate; frame "good" exists. Normally it follows from the size, but something else may come behind the
   music: tags of other kinds, padding, rubbish. t->end is set to the end of the last frame. */
static u32 last_cbr_frame(struct reader *r, struct track *t, u32 good)
{
    u32 bad = (u32)((unsigned long long)(t->end - t->start + 2) * hertz[t->rate] / (144000 * t->kbps));     /* + 2: padding of the frames */
    u32 pos, n = bad - 1;
    u8 h[4];
    while (bad - good > 1) {
        if (cbr_offset(r, t, n) != 0xFFFFFFFF)
            good = n;
        else
            bad = n;
        n = (good + bad) / 2;
    }
    pos = cbr_offset(r, t, good);
    if (pos != 0xFFFFFFFF && reader_read(r, pos, h, 4) == 4)
        t->end = pos + frame_length(h);
    return good;
}

/* ---------------------------------------------------------------- frames on their way to the decoder */
/* The decoder loses count when a frame contains much more than its music needs, as in digital silence at 320 kbps: 1000 bytes of filler. It then skips every
   second frame, and if the music starts on such a frame, it plays garbage until the next request. The original's own silent frames have 626 bytes at 44.1 kHz.
   So the filler is taken out here: the frame gets the lowest bit rate that has room for its own data at the beginning and for the last 511 bytes, which may
   already belong to the next frame (main_data_begin has 9 bits). Position in the file and playing time are not affected.
   Used for the card and for discs. data = the frame without its first byte if the frame before had an odd length; there must be a spare byte behind it. */
#define FILLER_LIMIT 900
static u32 feed(u32 frame, u8 *data, u32 bytes)
{
    static u32 buffer[1444 / 4];
    u8 *to = (u8 *)buffer, h[4];
    u32 odd = cdmp3_carry != 0, i, k, bit, used = 0, begin, own, head, side, parts, n;

    h[0] = odd ? 0xFF : data[0];
    for (i = 1; i < 4; i++)
        h[i] = data[i - odd];
    /* Shorter frames never had the problem (835 bytes, 256 kbps, are fine): the decoder gets them as from the original player. The same goes for frames with a
       checksum, because it covers the header. */
    if (bytes + odd <= FILLER_LIMIT || !(h[1] & 1) || frame_length(h) != bytes + odd)
        return orig_cdmp3_dsp_feed(frame, data, bytes);
    parts = (h[3] >> 6) == 3 ? 2 : 4;                   /* granules x channels */
    side = parts == 2 ? 17 : 32;
    bit = parts == 2 ? 18 : 20;
    head = 4 + side - odd;                              /* header and side information as they lie in data */
    begin = data[4 - odd] << 1 | data[5 - odd] >> 7;
    for (i = 0; i < parts; i++, bit += 59)              /* part2_3_length, 12 bits */
        for (k = bit; k < bit + 12; k++)
            used += (data[4 - odd + (k >> 3)] >> (7 - (k & 7)) & 1) << (bit + 11 - k);
    used = (used + 7) >> 3;
    own = used > begin ? used - begin : 0;
    h[2] &= 0x0D;                                       /* without bit rate and padding */
    for (i = 1; i < 15; i++) {
        h[2] = (h[2] & 0x0F) | i << 4;
        n = frame_length(h);
        if (n >= 4 + side + own + 511)
            break;
    }
    if (i == 15 || n >= bytes + odd)
        return orig_cdmp3_dsp_feed(frame, data, bytes);
    n -= odd;
    memcpy(to, data, head + own);
    to[2 - odd] = h[2];
    memcpy(to + head + own, data + bytes - (n - head - own), n - head - own);
    return orig_cdmp3_dsp_feed(frame, to, n);
}

u32 vn_cdmp3_dsp_feed(u32 frame, u8 *data, u32 bytes)
{
    u32 r;
    measure_wait();
    r = feed(frame, data, bytes);
    measure_fed();
    return r;
}

/* ---------------------------------------------------------------- examining a file */
static struct track *examined;          /* file that the reader "examiner" has open */

/* track_examine opens its own file again after this and goes on where it was */
struct reader *examiner_open(const struct track *t)
{
    examined = 0;
    reader_open(&examiner, t);
    examiner.chunk = 4096;
    return &examiner;
}

static void set_length(struct track *t)
{
    t->length = (u32)((unsigned long long)t->frames * samples[t->rate] / 588);
    if (t->length < 2)
        t->length = BAD_TRACK;
}

/* 1 = done (t->length is valid), 0 = time is up, call again */
int track_examine(struct track *t, u32 deadline)
{
    struct reader *r = &examiner;
    u8 h[4], tag[4], b[12];
    u32 pos, n, i, constant = 1, bytes = 0;

    if (t->length)
        return 1;
    if (t->wav) {
        wav_examine(t);
        return 1;
    }
    if (examined != t || !t->count_pos) {
        reader_open(r, t);
        examined = t;
    }
    if (!t->count_pos) {
        r->chunk = 4096;                                /* looks at a few places only */
        t->end = cut_end_tags(r, t->size);
        pos = find_frame(r, skip_id3v2(r, 0), t->end, h, &n);
        if (n == 0 || n > DECODER_LIMIT) {
            t->length = BAD_TRACK;
            return 1;
        }
        t->rate = h[2] >> 2 & 3;
        t->kbps = rates[h[2] >> 4];

        /* the first frame may only carry information about the file */
        reader_read(r, pos + 4 + ((h[3] >> 6) == 3 ? 17 : 32), tag, 4);
        if (be32(tag) == 0x58696E67) {                                                  /* Xing: variable bit rate */
            constant = 0;
            reader_read(r, pos + 8 + ((h[3] >> 6) == 3 ? 17 : 32), b, 12);
            if (b[3] & 1)
                t->frames = be32(b + 4);
            if ((b[3] & 3) == 3)
                bytes = be32(b + 8);
            i = pos;
            pos += n;
        } else if (be32(tag) == 0x56425249) {                                           /* VBRI */
            constant = 0;
            reader_read(r, pos + 36 + 10, b, 8);
            bytes = be32(b);
            t->frames = be32(b + 4);
            i = pos;
            pos += n;
        } else if (be32(tag) == 0x496E666F) {                                           /* Info: constant bit rate */
            pos += n;
            if (frame_at(r, pos, t->end, h))
                t->kbps = rates[h[2] >> 4];
        }
        t->start = pos;
        /* The header is wrong if the file has been cut off or put together from pieces: its size and the average length of a frame must fit. */
        if (t->frames && ((bytes && (bytes > t->end - i + 1500 || bytes + 1500 < t->end - i)) ||
                          t->frames > (t->end - pos) / 96 + 1 || t->frames < (t->end - pos) / 1441))
            t->frames = 0;
        if (constant) {                                 /* believe it only if samples from the whole file agree */
            u32 total = (t->end - t->start) / (144000 * t->kbps / hertz[t->rate] + 1);
            for (i = 1; i < 6 && constant; i++)
                constant = cbr_offset(r, t, total * i / 6) != 0xFFFFFFFF;
            if (constant) {
                t->frames = last_cbr_frame(r, t, total * 5 / 6) + 1;
                set_length(t);
                return 1;
            }
        }
        t->kbps = 0;
        if (t->frames) {
            set_length(t);
            return 1;
        }
        t->count_pos = t->start;                        /* variable bit rate without a frame count: go through the file */
    }
    r->chunk = WINDOW;
    while (t->count_pos + 4 <= t->end) {
        if (reader_read(r, t->count_pos, h, 4) < 4 || !(n = frame_length(h)) || t->count_pos + n > t->end)
            break;
        t->count_pos += n;
        if ((++t->frames & 63) == 0 && main_get_ticks_2ms() > deadline)
            return 0;
    }
    set_length(t);
    return 1;
}

/* ---------------------------------------------------------------- the file that is playing */
#define INDEX_STEP 16
#define INDEX_MAX 20000                 /* 320,000 frames, more than two hours */
#define INDEXES 16                      /* while a track is playing, SC also fetches the sound at cue points in other tracks: 4 pads, 10 in the cue bank */
struct index {                          /* for files with variable bit rate */
    const struct track *track;          /* 0 = free */
    u32 used;                           /* the smallest number has not been used for the longest time */
    u32 frames, pos;                    /* scanned so far; pos = 0: complete */
    u32 offset[INDEX_MAX];              /* file position of every 16th frame */
};
static struct index indexes[INDEXES], *map;
static struct track *playing;

void play_forget(void)
{
    u32 i;
    for (i = 0; i < INDEXES; i++)
        indexes[i].track = 0;
    playing = 0;
}

int play_open(struct track *t)
{
    static u32 uses;
    playing = t;
    if (!t->kbps) {
        u32 i, best = 0;
        for (i = 0; i < INDEXES; i++) {
            if (indexes[i].track == t) {
                best = i;
                break;
            }
            if (indexes[i].used < indexes[best].used)
                best = i;
        }
        map = &indexes[best];
        if (map->track != t) {
            map->track = t;
            map->frames = 0;
            map->pos = t->start;
        }
        map->used = ++uses;
    }
    return reader_open(&player, t);
}

u32 play_read(u32 pos, void *buf, u32 n) { return reader_read(&player, pos, buf, n); }

/* the same for a file that may not be the open one */
u32 play_continue(struct track *t, u32 pos, void *buf, u32 n)
{
    if (playing != t)
        play_open(t);
    return play_read(pos, buf, n);
}

/* continue the index up to frame n, for as long as the time limit allows */
static void index_up_to(u32 n, u32 deadline)
{
    u8 h[4];
    u32 k;
    while (map->pos && map->frames <= n) {
        if (map->pos + 4 > playing->end || map->frames >= INDEX_MAX * INDEX_STEP ||
            reader_read(&player, map->pos, h, 4) < 4 || !(k = frame_length(h))) {
            map->pos = 0;
            break;
        }
        if (map->frames % INDEX_STEP == 0)
            map->offset[map->frames / INDEX_STEP] = map->pos;
        map->frames++;
        map->pos += k;
        if ((map->frames & 63) == 0 && main_get_ticks_2ms() > deadline)
            break;
    }
}

/* 0 = not there yet, call again */
u32 play_frame_offset(u32 n)
{
    u8 h[4];
    u32 p, k, i;
    if (playing->kbps)
        return cbr_offset(&player, playing, n);
    index_up_to(n, main_get_ticks_2ms() + 10);
    if (n >= map->frames)
        return map->pos ? 0 : 0xFFFFFFFF;
    p = map->offset[n / INDEX_STEP];
    for (i = n % INDEX_STEP; i; i--) {
        if (reader_read(&player, p, h, 4) < 4 || !(k = frame_length(h)))
            return 0xFFFFFFFF;
        p += k;
    }
    return p;
}

int play_index_more(void)
{
    if (!playing || playing->kbps || !map->pos)
        return 0;
    index_up_to(0xFFFFFFFE, main_get_ticks_2ms() + 5);
    return 1;
}
