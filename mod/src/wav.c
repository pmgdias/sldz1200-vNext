/* WAV files: 16 or 24 bits, 44.1 or 48 kHz, stereo or mono. Nothing has to be decoded: the samples go to SC in the blocks in which the original sends an audio CD,
   16 bits and 44.1 kHz. Of 24 bits the lowest 8 are left out; 48 kHz is converted with the filter of ../make_filter.py. */
#include "vnext.h"
#include "filter48.h"

#define MAX_CHUNKS 64
#define PAIRS 588                       /* samples per channel in a block of 1/75 s */
#define PAIRS48 640                     /* the same at 48 kHz: a block always begins on a sample, so none depends on the one before */

static u32 le32(const u8 *p) { return p[3] << 24 | p[2] << 16 | p[1] << 8 | p[0]; }

/* Looks for a part of the file. Returns the position of its contents, 0 = not there; *size = its length as the file says, which can be wrong */
u32 wav_chunk(struct reader *r, u32 file_size, const char *name, u32 *size)
{
    u8 h[12];
    u32 pos = 12, i;
    if (reader_read(r, 0, h, 12) < 12 || memcmp(h, "RIFF", 4) || memcmp(h + 8, "WAVE", 4))
        return 0;
    for (i = 0; i < MAX_CHUNKS && reader_read(r, pos, h, 8) == 8; i++) {
        *size = le32(h + 4);
        pos += 8;
        if (!memcmp(h, name, 4))
            return pos;
        if (*size > file_size - pos)
            return 0;
        pos += *size + (*size & 1);
    }
    return 0;
}

/* fills in start, end and length like track_examine. A few reads at most */
void wav_examine(struct track *t)
{
    struct reader *r = examiner_open(t);
    u8 f[26];
    u32 size, fmt = wav_chunk(r, t->size, "fmt ", &size), n, hz, pair, block;

    t->length = BAD_TRACK;
    if (!fmt || size < 16)
        return;
    n = size < sizeof f ? 16 : sizeof f;
    if (reader_read(r, fmt, f, n) < n)
        return;
    if (f[0] == 0xFE && f[1] == 0xFF && n == sizeof f)  /* "extensible": the real format is in the additional part */
        memcpy(f, f + 24, 2);
    hz = le32(f + 4);
    if (f[0] != 1 || f[1] || (f[2] != 1 && f[2] != 2) || f[3] || (hz != 44100 && hz != 48000) || (f[14] != 16 && f[14] != 24) || f[15])
        return;
    pair = f[2] * f[14] / 8;
    if (f[14] == 24 && (f[12] != pair || f[13]))        /* 24 bits in four bytes */
        return;
    block = (hz == 48000 ? PAIRS48 : PAIRS) * pair;
    t->start = wav_chunk(r, t->size, "data", &size);
    if (!t->start)
        return;
    if (size == 0 || size > t->size - t->start)         /* a recording that was broken off, or a file that was cut off */
        size = t->size - t->start;
    size -= size % pair;
    t->end = t->start + size;
    t->wav = f[2];
    t->bytes = f[14] / 8;
    t->rate = hz == 48000;
    t->kbps = hz / 100 * pair * 8 / 10;
    if (size > block)                                   /* two blocks at least */
        t->length = (size + block - 1) / block;
}

/* ---- internal RAM. The original clears 00003250-00007fff when it starts and does not use it afterwards. What lies here is copied again for every request */
extern const u8 fast_start[], fast_end[], fast_convert[], fast_spread[], fast_pack[];           /* fast.S */
#define BEFORE 8                        /* samples in front of a block, of which the filter needs 5, */
#define BEHIND 8                        /* and behind it. Multiples of 4 for fast_spread */
struct fast {
    u8 code[0x200];
    int filter[sizeof filter48 / sizeof(int)];
    int samples[BEFORE + PAIRS48 + BEHIND][2];
};
#define FAST ((struct fast *)0x3400)
_Static_assert(0x3400 + sizeof(struct fast) <= 0x7400, "too large for the internal RAM");
typedef void convert_t(const int (*samples)[2], const int *filter, u32 *out);
typedef void spread_t(const u32 *pairs, int (*samples)[2], u32 count);
typedef void pack_t(const u32 *raw, u32 *pairs, u32 count);
#define fast(type, f) ((type *)(FAST->code + (f - fast_start)))

static void fast_load(void)
{
    memcpy(FAST->code, fast_start, fast_end - fast_start);
    memcpy(FAST->filter, filter48, sizeof filter48);
}

/* ---- playing */

/* Reads samples of a file as pairs of 16 bits, left in the lower half. Silence in front of the file and behind it. 0 = the card cannot be read there */
static int load(struct track *t, int first, u32 count, u32 *to)
{
    static u32 raw[(PAIRS48 * 6 + 12) / 4];
    u32 pair = t->wav * t->bytes, all = (t->end - t->start) / pair, n, k, i, size;

    for (; first < 0 && count; first++, count--)
        *to++ = 0;
    n = (u32)first >= all ? 0 : all - first < count ? all - first : count;
    size = n * pair;
    if (size) {
        lock();
        k = vn.active ? play_continue(t, t->start + first * pair, t->bytes == 2 ? to : raw, size) : 0;
        unlock();
        if (k < size)
            return 0;
    }
    if (t->bytes == 2) {
        if (t->wav == 1)
            for (i = n; i--;)
                to[i] = ((u16 *)to)[i] * 0x10001;
    } else if (t->wav == 2) {
        if (n)
            fast(pack_t, fast_pack)(raw, to, n);
    } else
        for (i = 0; i < n; i++)
            to[i] = (((u8 *)raw)[3 * i + 1] | ((u8 *)raw)[3 * i + 2] << 8) * 0x10001;
    for (i = n; i < count; i++)
        to[i] = 0;
    return 1;
}

/* one block of a file with 48 kHz. again = the block before was made by the last call */
static int load48(struct track *t, u32 block, int again, u32 *to)
{
    static u32 pairs[PAIRS48];
    int first = block * PAIRS48, i;

    if (again)
        memcpy(FAST->samples, FAST->samples + PAIRS48, sizeof FAST->samples[0] * (BEFORE + BEHIND));
    else {
        if (!load(t, first - BEFORE, BEFORE + BEHIND, pairs))
            return 0;
        fast(spread_t, fast_spread)(pairs, FAST->samples, BEFORE + BEHIND);
    }
    if (!load(t, first + BEHIND, PAIRS48, pairs))
        return 0;
    fast(spread_t, fast_spread)(pairs, FAST->samples + BEFORE + BEHIND, PAIRS48);
    for (i = 0; i < 4; i++)
        fast(convert_t, fast_convert)(FAST->samples + BEFORE - 5 + 160 * i, FAST->filter, to + 147 * i);
    return 1;
}

/* A request from SC, in task 2. The track has been examined and can be played */
void wav_stream(u32 track, u32 first, u32 count)         /* track: with album, as in SC's request */
{
    struct track *t = &tracks[song_of(track)];
    u32 i;

    if (t->rate || t->bytes == 3)
        fast_load();
    audio_begin();
    for (i = 0; i < count; i++) {
        u32 *to = (u32 *)audio_slot();
        if (!to)
            return;
        if (first + i >= t->length)
            memset(to, 0, 4 * PAIRS);
        else if (!(t->rate ? load48(t, first + i, i > 0, to) : load(t, (first + i) * PAIRS, PAIRS, to))) {      /* as with an MP3 file: TRACK ERROR */
            sdplay_send_silence(track, first + i, count - i);
            return;
        }
        audio_send(track, first + i);
    }
}
