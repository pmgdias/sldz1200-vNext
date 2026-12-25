/* WAV files: 16 bits, 44.1 kHz, stereo or mono. Nothing has to be decoded: the samples go to SC in the blocks in which the original sends an audio CD. */
#include "vnext.h"

#define MAX_CHUNKS 64
#define PAIRS 588                       /* samples per channel in a block of 1/75 s */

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
    u32 size, fmt = wav_chunk(r, t->size, "fmt ", &size), n, block;

    t->length = BAD_TRACK;
    if (!fmt || size < 16)
        return;
    n = size < sizeof f ? 16 : sizeof f;
    if (reader_read(r, fmt, f, n) < n)
        return;
    if (f[0] == 0xFE && f[1] == 0xFF && n == sizeof f)  /* "extensible": the real format is in the additional part */
        memcpy(f, f + 24, 2);
    if (f[0] != 1 || f[1] || (f[2] != 1 && f[2] != 2) || f[3] || le32(f + 4) != 44100 || f[14] != 16 || f[15])
        return;
    block = 2 * PAIRS * f[2];
    t->start = wav_chunk(r, t->size, "data", &size);
    if (!t->start)
        return;
    if (size == 0 || size > t->size - t->start)         /* a recording that was broken off, or a file that was cut off */
        size = t->size - t->start;
    size -= size % (2 * f[2]);
    t->end = t->start + size;
    t->wav = f[2];
    t->kbps = f[2] * 1411 / 2;
    if (size > block)                                   /* two blocks at least */
        t->length = (size + block - 1) / block;
}

/* A request from SC, in task 2. The track has been examined and can be played */
void wav_stream(u32 track, u32 first, u32 count)
{
    struct track *t = &tracks[track];
    u32 size = 2 * PAIRS * t->wav, i, k, n, pos;

    audio_begin();
    for (i = 0; i < count; i++) {
        u16 *to = audio_slot();
        if (!to)
            return;
        n = 0;
        if (first + i < t->length) {
            pos = t->start + (first + i) * size;
            n = t->end - pos < size ? t->end - pos : size;
            lock();
            k = vn.active ? play_continue(t, pos, to, n) : 0;
            unlock();
            if (k < n) {                                /* as with an MP3 file: TRACK ERROR */
                sdplay_send_silence(track, first + i, count - i);
                return;
            }
        }
        memset((u8 *)to + n, 0, size - n);
        if (t->wav == 1)
            for (k = PAIRS; k--;)
                to[2 * k] = to[2 * k + 1] = to[k];
        audio_send(track, first + i);
    }
}
