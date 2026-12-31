/* What the two main screens have in common. mainscreen.c finds out what there is to show and draws CLASSIC, halo.c draws HALO. */
#ifndef VNEXT_MAINSCREEN_H
#define VNEXT_MAINSCREEN_H

#include "ui.h"

u32 main_get_ticks(void);                               /* unit 2 ms */
extern u8 ui_main_wait_shown, ui_main_bar;              /* ui_main_bar: what is drawn as the progress bar, 1 = scale from S to E */
extern u16 ui_main_track, ui_main_tracks, ui_main_ready, ui_main_remain;    /* the numbers as last drawn; ready 1 = there are numbers; remain 1 = REMAIN */
extern u32 prop_values[];

#define TEXT 65
enum { ARTIST, TITLE };
enum { D_NUMBER = 1, D_ARTIST = 2, D_TITLE = 4, D_ALL = 7, D_BOX = 8, D_MARKS = 16, D_BPM = 32, D_TEMPO = 64, D_KEYS = 128 };
enum { P_LOOP = 0x23, P_LOOP_IN = 0x24, P_LOOP_OUT = 0x27, P_PADS = 0x2B, P_LAST = 0x36 };      /* a point: album, track, position */
enum { P_TEMPO = 0x08, P_RESET = 0x09, P_BPM = 0x0A, P_RANGE = 0x0B, P_PITCH_LOCK = 0x0C, P_PAD_STATE = 0x14,
       P_BANK = 0x37, P_BANKS = 0x3A, P_CUE_AUTO = 0x5F, P_AUTO_POINT = 0x6B, P_READY = 0x400D };     /* cue bank in use, position of its first point; 1 = CUE goes to the auto cue point, its position */
#define NORMAL 10000                                    /* tempo in 0.01 % */

/* halo.c: what is shown. The values are compared with the ones that were drawn last */
enum { V_NUMBER, V_TOTAL, V_SECONDS, V_FRAMES, V_TIME, V_BPM, V_KEY, V_TEMPO, V_BOXES, V_BANK, V_PAGE, V_PLACE, V_LOOP, V_PADS, V_MARK = V_PADS + 4, VALUES };
struct halo {
    u8 wanted;                                          /* 1 = the main screen is HALO */
    u8 on;                                              /* 1 = it can be seen, 0 = the picture of the original, for example with a message */
    u8 asked;                                           /* 1 = the original wants its picture to be shown */
    u8 busy;                                            /* 1 = the original is having its turn */
    u8 fresh;                                           /* 1 = everything has to be drawn */
    u8 pressed;                                         /* number of the cue pad that was pressed, 0 = none */
    u8 parts;                                           /* 1 = a name is too long, its parts take turns */
    u8 sign[9];                                         /* the letter that is being drawn, if it is one of the song browser */
    u16 todo;                                           /* what is still to be drawn, see halo.c */
    u32 due, since, until;                              /* times: next picture, the names are there, the cue pad gets small again */
    int shown[VALUES];
};

struct state {
    u8 layout;                                          /* 1 = card, new picture */
    u8 redraw;                                          /* D_... */
    u8 part, tries;                                     /* next question to MD, 0 = none; 1, 2 artist, 3, 4 title, 5 beats per minute */
    int track;                                          /* with album; -1 = none */
    int total;                                          /* songs on the card */
    u32 due, step;                                      /* times */
    u32 hold[2];
    short shift[2];
    u16 seen[5];                                        /* what the original has drawn since the last time */
    u8 box, dark;                                       /* 1 = the time box is the progress bar; how many of its columns are dark */
    u32 points;                                         /* changes with every cue pad, the loop, the song and its length */
    u32 frame;                                          /* the place in the song that belongs to "dark" */
    int bpm;                                            /* as shown: in 0.01, or a whole number with the lowest bit set */
    u8 tag;                                             /* the key that "key" was calculated from */
    signed char key, jump;                              /* as shown: number of the key + 1; beats, negative = back, + 64 while the key is lit */
    char text[2][TEXT];
    struct halo halo;
};
extern struct state lcd_bmp_file;                       /* 2110 bytes */
#define s lcd_bmp_file
_Static_assert(sizeof(struct state) <= FREE, "the variables do not fit into the buffer");

static inline int reached(u32 time) { return (int)(main_get_ticks() - time) >= 0; }

/* mainscreen.c */
int tempo(void);                                        /* in 0.01 %, 10000 = normal */
int point(int id, int wide);                            /* place of a point if the song were wide steps long, -1 = not set or in another song */
void key_name(char *t);                                 /* s.key as Gm or 6A, "" = not known */
void follow_row(void);
char *number(char *to, int v, int digits);              /* returns the end */

/* halo.c */
void halo_begin(void);
int halo_original(u32 id, u32 value);                   /* the original main screen, with its drawing hidden */
void halo_update(void);                                 /* the original wants its picture to be shown */
void halo_pass(void);                                   /* after every pass of the original */

#endif
