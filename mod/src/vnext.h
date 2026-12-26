/* Plain MP3 files from the SD card for the SL-DZ1200: shared definitions of the new code. */
#ifndef VNEXT_H
#define VNEXT_H

#include <string.h>
#include "fw.h"

#define MAX_TRACKS 999                  /* SC has tables for 999 tracks */
#define MAX_ERRORS 4                    /* after so many read errors a card is not searched any further when it is mounted */
#define SD_ALBUM 0x1000                 /* added to the album number: track word bit 24, "SD card" */
#define LOCK_SEM 7                      /* kernel semaphore that the original program does not use */

struct track {
    char title[32];                     /* file name without .mp3 or .wav, plain ASCII */
    char more[64];                      /* the next characters of a long name */
    u32 cluster, size;                  /* position on the card */
    u32 start, end;                     /* MPEG audio without tags; end = 0: file not examined yet */
    u32 frames;                         /* MP3 frames, 0 = not known */
    u32 count_pos;                      /* frames are being counted: file position reached so far */
    u32 length;                         /* in 1/75 s, 0 = not known, BAD_TRACK = cannot be played */
    u16 kbps;                           /* constant bit rate, 0 = variable */
    u8 rate;                            /* sampling rate index: 0 = 44.1, 1 = 48, 2 = 32 kHz */
    u8 wav;                             /* 0 = MP3; WAV file: number of channels, 1 before it has been examined */
    u8 bytes;                           /* WAV file: 2 or 3 for each sample */
};
#define BAD_TRACK 1

struct vn {
    u8 active;                          /* a card with plain MP3 files is mounted */
    u8 streaming;                       /* the MP3 player reads from the card at the moment */
    u8 from_sd;                         /* the file functions refer to the card */
    u8 message;                         /* there is no music; the only "track" is a message for the display */
    u8 told;                            /* SC knows that: the list of tracks it has asked for last is the message */
    u16 tracks;
    u32 seconds;                        /* identity of the card for SC */
};
extern struct vn vn;
extern struct track tracks[MAX_TRACKS];

void lock(void);
void unlock(void);

/* sdcard.c */
int card_start(void);                   /* 0 = ready */
void card_describe(char *text, int error);  /* text for the display, for a result of card_start; 0 = read errors */
int card_ready(void);
int card_read(u32 sector, void *buf, u32 count);
int card_is_high_capacity(void);        /* 1 = SDHC or SDXC, as found by the last card_start */
int card_is_standard(void);             /* 1 = SD card up to 2 GB; both are 0 if the card did not get that far */
int card_lines(void);                   /* 1 or 4 data lines, 0 = no card */
u32 card_sectors(void);
extern u32 card_errors;                 /* reads that failed for good, */
extern u32 card_retries;                /* and attempts that had to be repeated */

/* library.c */
int library_mount(void);                /* 0 = file system readable, else the error code of FatFs */
int library_has_sd_audio(void);
int library_scan(void);                 /* number of MP3 and WAV files */
struct group { char name[32]; u16 first, count; };      /* a folder with songs: number of its first song, how many there are */
extern struct group groups[MAX_TRACKS];
extern u32 group_count;
u32 library_group_of(u32 track);
char plain(u32 c);                      /* Unicode to the characters of the display */

/* mp3file.c */
struct reader;
int reader_open(struct reader *r, const struct track *t);
u32 reader_read(struct reader *r, u32 pos, void *buf, u32 n);
struct reader *examiner_open(const struct track *t);        /* for a look into a file that may not be the one that plays */
int track_examine(struct track *t, u32 deadline);   /* fills in start, end, length; 0 = not finished yet, go on with another call.
                                                       With deadline 0 it never goes through a whole file */
void play_forget(void);                 /* the card has changed */
int play_open(struct track *t);
u32 play_read(u32 pos, void *buf, u32 n);
u32 play_continue(struct track *t, u32 pos, void *buf, u32 n);
u32 frame_length(const u8 *header);
u32 samples_per_frame(const struct track *t);
u32 vn_cdmp3_dsp_feed(u32 frame, u8 *data, u32 bytes);
u32 play_frame_offset(u32 frame);       /* file offset of a frame, 0 = not known yet, call again, 0xFFFFFFFF = behind the end */
int play_index_more(void);              /* one step of indexing in the background; 0 = nothing left to do */

/* player.c: audio that needs no decoder. Task 2 */
void audio_begin(void);
u16 *audio_slot(void);
void audio_send(u32 track, u32 number);

/* wav.c */
u32 wav_chunk(struct reader *r, u32 file_size, const char *name, u32 *size);
void wav_examine(struct track *t);
void wav_stream(u32 track, u32 first, u32 count);

/* measure.c */
void measure_wait(void);
void measure_fed(void);
void measure_read(u32 bytes, u32 since);                /* since = main_get_ticks_2ms() at the beginning */
void measure_request(u32 blocks, u32 since);
int measure_step(void);
void measure_forget(void);
void measure_answer(u32 code, u32 track, u32 from, u8 *p);

/* tags.c */
#define NAME_SIZE 65                    /* of artist and title, with the 0 at the end */
const char *track_name(const struct track *t, int artist);
u32 track_bpm(const struct track *t);   /* 0 = not in the tag */
void tags_forget(void);                 /* the card has changed */

#endif
