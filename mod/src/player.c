/* Lets the original MP3 player of the disc side (cdmp3_*) play files from the card.

   The original player reaches its medium through a handful of file functions. They are replaced here by versions that serve either the disc, as before,
   or the card. Which one is decided by the album number in cdf_open: the card uses album numbers from 0x1000 on. This has a second benefit:
   the player puts album and track into the header of every audio block, and album bit 12 is just the bit that tells SC "this is from the SD card". */
#include "vnext.h"

struct vn vn;
static u32 file_pos, file_len;          /* position and size as the player sees them: 0 = first MP3 frame */
static struct track *file_track;
static char *tail_dummy;

/* Damaged places. The original player reads the header of every frame by itself, as 4 bytes, and then what follows. For a damaged place it gets the headers of silent frames instead
   (next_frame in mp3file.c) and zeros behind them. "at" and "file_pos" are places in the file; the player counts from the lengths of the frames, so its own places can be "shift" bytes
   lower after such a place */
static struct {
    u32 at;                             /* the last header */
    u32 shift;
    u32 hole;                           /* the frame is a made-up one and ends here; 0 = it is real */
    u32 known;                          /* bytes of music since the damaged place, */
    u32 muted;                          /* and 1 as long as the frames need older ones, which are lost: they would sound like a bang */
    u32 tail;                           /* silent frames behind the last good one */
    u8 mode;                            /* of the last good frame: mono or stereo */
    u8 silent;                          /* the frame that has been read is to be silent */
    u8 data[511];                       /* the last music data, zeros in a damaged place */
} fix;
#define TAIL 12                         /* With variable bit rate, nobody knows how many frames were in a damaged place, and SC reports an error if the song is shorter than announced */

void lock(void) { wai_sem(LOCK_SEM); }
void unlock(void) { sig_sem(LOCK_SEM); }

/* ---------------------------------------------------------------- file functions of the original player */
u32 vn_cdf_open(u32 album, u32 track)
{
    u32 song = song_of((album & 0xFFF) << 12 | track);
    DSP_WORD(0x6289) = 1;               /* decoder flag "MPEG-1: two granules per frame". The decoder uses it before it sets it for the first time;
                                           with a 0 left there after power-on it loses frames of files above 128 kbps */
    vn.from_sd = album >= SD_ALBUM;
    if (!vn.from_sd)
        return orig_cdf_open(album, track);
    file_pos = file_len = 0;
    file_track = 0;
    memset(&fix, 0, sizeof fix);
    if (!vn.active || song >= vn.tracks)
        return 0;
    lock();
    while (vn.active && !sdplay_cancel && !track_examine(&tracks[song], main_get_ticks_2ms() + 50)) {     /* normally done before: SC asks for the length first */
        unlock();
        dly_tsk(2);
        lock();
    }
    if (vn.active && tracks[song].length > BAD_TRACK) {
        file_track = &tracks[song];
        play_open(file_track);
        file_len = file_track->end - file_track->start + (file_track->kbps ? 0 : TAIL * 420);
    }
    unlock();
    return file_len;
}

u32 vn_cdf_seek(u32 pos)
{
    if (!vn.from_sd)
        return orig_cdf_seek(pos);
    pos += fix.shift;
    if (pos - fix.at >= 2000) {                         /* not within the last frame: another place */
        pos -= fix.shift;
        fix.shift = fix.hole = fix.muted = 0;
    }
    if (pos < file_len)
        file_pos = pos;
    return file_pos - fix.shift;
}

u32 vn_cdf_tell(void) { return vn.from_sd ? file_pos - fix.shift : cdf_pos; }

static u32 read_header(u8 *to)
{
    u32 n = 0, pos = file_track->start + file_pos, next, made;
    u8 h[4];
    lock();
    if (vn.active)
        n = play_frame(&pos, h, &next, &made);
    unlock();
    pos -= file_track->start;
    if (!n) {
        if (!vn.active || file_track->kbps || fix.tail >= TAIL)
            return 0;
        fix.tail++;
        h[0] = 0xFF;                                    /* 128 kbps, silent */
        h[1] = 0xFB;
        h[2] = 0x90 | file_track->rate << 2;
        h[3] = fix.mode;
        n = frame_length(h);
        next = pos + n + file_track->start;
        made = 1;
    } else {
        fix.mode = h[3];
        if (!made)
            fix.tail = 0;
    }
    fix.shift += pos - file_pos;
    fix.at = pos;
    fix.hole = fix.silent = 0;
    if (made) {
        fix.silent = 1;
        memset(fix.data, 0, sizeof fix.data);
        fix.hole = next - file_track->start;
        fix.known = 0;
        fix.muted = 1;
    }
    memcpy(to, h, 4);
    file_pos = pos + 4;
    return 4;
}

const u8 *damaged_frame(void) { return fix.silent ? fix.data : 0; }

/* The frames right behind a damaged place may need music data from the frames before it (up to 511 bytes). Until there is enough of it again they are silent, but their data are
   kept for the next ones */
static void mute(const u8 *body, u32 from, u32 n)
{
    u32 side = fix.mode >> 6 == 3 ? 17 : 32, size = sizeof fix.data;
    if (from == fix.at + 4) {                           /* a complete frame. Otherwise only its data, without its sound */
        if (n < side)
            return;
        if ((u32)(body[0] << 1 | body[1] >> 7) <= fix.known) {
            fix.muted = 0;
            return;
        }
        fix.silent = 1;
        body += side;
        n -= side;
    }
    fix.known += n;
    if (n < size) {
        memmove(fix.data, fix.data + n, size - n);
        memcpy(fix.data + size - n, body, n);
    } else
        memcpy(fix.data, body + n - size, size);
}

u32 vn_cdf_read(void *buf, u32 n)
{
    u32 k;
    if (!vn.from_sd)
        return orig_cdf_read(buf, n);
    if (n == 4 && file_pos + 4 <= file_len && read_header(buf))
        return 4;
    if (fix.hole && file_pos < fix.hole) {              /* a made-up frame */
        memset(buf, 0, n);
        file_pos = file_pos + n < fix.hole ? file_pos + n : fix.hole;
        return n;
    }
    if (n > file_len - file_pos)
        n = file_len - file_pos;
    lock();
    k = vn.active && n ? play_read(file_track->start + file_pos, buf, n) : 0;
    unlock();
    if (fix.muted)
        mute(buf, file_pos, k);
    file_pos += k;
    return k;
}

char *vn_cdf_read_tail(u32 album, u32 track) { return album >= SD_ALBUM ? tail_dummy : orig_cdf_read_tail(album, track); }

char *vn_mp3l_get_title(u32 album, u32 track)
{
    if (album < SD_ALBUM)
        return orig_mp3l_get_title(album, track);
    track = song_of((album & 0xFFF) << 12 | track);
    return track < vn.tracks ? tracks[track].title : 0;
}

int vn_mp3l_set_title(u32 album, u32 track, const char *text, int n)
{
    return album < SD_ALBUM ? orig_mp3l_set_title(album, track, text, n) : 0;
}

/* "Stop?" The player asks this before every frame. The disc driver asks it, too, and may be busy in another task while the player works for the card; a new request
   for the card must not break off the reading of a disc. The callers in the player are at 0092dc94 and 0092f34c, those in the disc driver below 00926000. */
u32 vn_cd_abort_requested(void)
{
    u32 caller = (u32)__builtin_return_address(0);
    if (!vn.streaming || caller < 0x0092dc94 || caller >= 0x00930000)
        return cd_abort;
    sdp_card_switch();                  /* keeps the knock filter up to date */
    return sdplay_cancel;
}

/* Finished audio for SC, one block after the other, as from an audio CD: the DSP only passes it on */
void audio_begin(void)
{
    cd_open_track = 0xFFFF;             /* another DSP program will be loaded: both players have to open their tracks again */
    cdmp3_track_word = 0xFFFFFFFF;
    dsp_switch_mode(0, 0);
    dsp_tx_ring_set_buffer(dsp_get_sector_ring());
}

/* where the next block goes, 0 = the request is to be broken off */
u16 *audio_slot(void)
{
    u32 t = main_get_ticks_2ms();
    while (!sdplay_cancel) {
        if (dsp_tx_ring_free_slots())
            return dsp_tx_ring_slot();
        if (main_get_ticks_2ms() - t > 250)
            break;
        dly_tsk(2);
    }
    return 0;
}

void audio_send(u32 word, u32 number)
{
    u32 header[2] = { SD_ALBUM << 12 | word | (number >= tracks[song_of(word)].length ? 0x40000000 : 0), number };     /* bit 30: behind the end of the track */
    dsp_tx_ring_put_header(header);
    dsp_tx_ring_commit();
}

/* Ordinary silence for a card that only shows a message. The original marks its silence as faulty, and SC would never take the card as ready to play.
   But if the card had music on it a moment ago and SC does not know yet that it has become unreadable, TRACK ERROR is the right answer. */
static void send_silence(u32 track, u32 first, u32 count)
{
    u16 *to;
    audio_begin();
    for (; count-- && (to = audio_slot()); first++) {
        memset(to, 0, 2352);
        audio_send(track, first);
    }
}

/* a request for a WAV file. 0 = it is none */
static int run_wav(u32 track, u32 first, u32 count)
{
    u32 song = song_of(track);
    struct track *t = &tracks[song];
    u32 since = main_get_ticks_2ms();
    if (song >= vn.tracks || !t->wav)
        return 0;
    lock();
    if (vn.active)
        track_examine(t, 0);            /* normally done before: SC asks for the length first */
    unlock();
    if (t->length > BAD_TRACK) {
        wav_stream(track, first, count);
        if (!sdplay_cancel)
            measure_request(count, since);
    } else
        sdplay_send_silence(track, first, count);
    return 1;
}

/* ---------------------------------------------------------------- requests from SC, called on every pass of task 2 */
void vn_sdplay_run_request(void)
{
    u32 word, since;
    if (!vn.active) {
        orig_sdplay_run_request();
        return;
    }
    if (!sdplay_req_active) {
        if (measure_step())
            return;
        if (vn.from_sd && file_track) {
            lock();
            if (vn.active)
                play_index_more();      /* variable bit rate: go on indexing while there is nothing else to do */
            unlock();
        }
        return;
    }
    if (sdplay_cancel) {
        sdplay_req_active = 0;
        return;
    }
    if (vn.message) {
        (vn.told ? send_silence : sdplay_send_silence)(sdplay_req_track, sdplay_req_first, sdplay_req_count);
        sdplay_req_active = 0;
        return;
    }
    if (run_wav(sdplay_req_track, sdplay_req_first, sdplay_req_count)) {
        sdplay_req_active = 0;
        return;
    }
    word = SD_ALBUM << 12 | sdplay_req_track;
    since = main_get_ticks_2ms();
    vn.streaming = 1;
    if (cdmp3_track_word != word || !file_track) {
        cd_open_track = 0xFFFF;         /* the disc player has to open its track again */
        cdmp3_prepare(SD_ALBUM | sdplay_req_track >> 12, sdplay_req_track & 0xFFF);
    }
    if (file_track && cdmp3_track_word == word && cdmp3_data_end) {
        u32 rest, first = mp3_sector_to_frame(sdplay_req_first, &rest), back = mp3_lookback_frames[mp3_rate_index] + 2;
        if (first > back + 40) {        /* the player itself would search from the last frame it knows, at worst from the start */
            u32 offset = 0;
            while (vn.active && !sdplay_cancel) {       /* a jump far ahead in a file with variable bit rate takes a moment */
                lock();
                offset = play_frame_offset(first - back);
                unlock();
                if (offset)
                    break;
                dly_tsk(1);
            }
            if (offset && offset != 0xFFFFFFFF)
                dec_index_put(first - back, offset - file_track->start);
        }
        cdmp3_stream(sdplay_req_first, sdplay_req_count);
        if (dsp_out_pending)            /* the decoder has not answered within 500 ms. The original player stays stuck then until a track is opened */
            cdmp3_track_word = 0xFFFFFFFF;
        else if (!sdplay_cancel)
            measure_request(sdplay_req_count, since);
    } else
        sdplay_send_silence(sdplay_req_track, sdplay_req_first, sdplay_req_count);
    vn.streaming = 0;
    sdplay_req_active = 0;
}
