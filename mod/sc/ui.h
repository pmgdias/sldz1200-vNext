/* Shared by the new screens of SC: functions, variables and numbers of the original program (addresses in fw.ld). */
#ifndef VNEXT_UI_H
#define VNEXT_UI_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

int prop_get(u32 id);
u32 prop_set(u32 id, u32 value);
int ui_main_screen(u32 id, u32 value);
void ui_claim_lcd_keys(int on);                         /* the four keys below the display no longer search and skip; given back when the screen closes */
void ui_key_repeat(u32 id);                             /* asks for the next repeat of a held key: after 1.25 s, then every 0.19 s */
void play_req_goto_track(int album, int track);
u32 media_get_track_title(int album, int track, char *text);    /* 33 bytes; question to MD */
int media_get_track_count(int album);                   /* question to MD, FFFFFF = no answer */
void lcd_clear(void);                                   /* this and the next two reserve the picture until lcd_update */
void lcd_fill_rect(short *rect, int value);
void lcd_draw_text(int x, int y, const char *text, int font, u32 colours);
void lcd_update(void);
extern u8 lcd_base_layer[128][128];                     /* the picture, turned by the display angle; 1 = lit */
extern u8 lcd_overlay_layer[32][128];                   /* always next to the four keys; 0 = see-through, 0F = dark */

enum { MAIN = 0x11, BROWSER = 0x15 };                   /* screens */
enum { P_PLAY = 0, P_STATE = 1, P_MEDIUM = 2, P_MEDIUM_ID = 3, P_ALBUM = 4, P_TRACK = 5, P_FRAME = 6, P_REMAIN = 7, P_ANGLE = 0x0E, P_SD = 0x12, P_CD_PLAYER = 0x13, P_AUTO_CUE = 0x1D,
       P_ALBUMS = 0x56, P_TRACKS = 0x57, P_LENGTH = 0x58 };
#define FREE 2020                                       /* bytes of lcd_bmp_file for the screen that is open; behind them are song_points and song_bpm, see link.ld */
struct bpm { u32 medium; int track; u32 value, key; };  /* from the tag; 0 = not there. track with album in bits 12-23. key: 1 to 12 = C, Db ... B major, 13 to 24 = minor */
extern struct bpm song_bpm;

enum { K_PAD = 0x1007, K_EXECUTE = 0x1010, K_BANK_PLUS = 0x1014, K_BANK_MINUS = 0x1015, K_PLUS = 0x1021, K_MINUS = 0x1022, K_NEXT = 0x1023, K_PREVIOUS = 0x1024 };
enum { M_OPEN = 0x3001, M_CLOSE = 0x3002, M_TITLE = 0x300F, M_TIMEOUT = 0x300D, M_TICK = 0x300E, M_HELD = 0x3010, M_LOOP = 0x3011, M_READY = 0x400B };
#define FAST __attribute__((section(".fast"), noinline))        /* runs from internal RAM: 1 clock for an instruction instead of about 20 from flash. Copied when the DSP is started, see pitch.c */
#define FAST_CLASSIC __attribute__((section(".fast.classic"), noinline))      /* the same, but only while this main screen is open. Both share one place, see link.ld */
#define FAST_HALO __attribute__((section(".fast.halo"), noinline))
#define BY_SCREEN 0x06000000
#define BY_CONTROL 0x02000000
#define SILENT 0x00010000

/* A card with more than 999 songs is divided into albums of 999, because the original has tables of this size. The user sees one list with numbers from 0 on */
#define BLOCK 999
static inline int song_of(int album, int track) { return (album & 0xFFF) * BLOCK + (track & 0xFFF); }
static inline int word_of(int song) { return song / BLOCK << 12 | song % BLOCK; }

/* browser.c */
int songs_on_card(void);                                /* asks MD if there is more than one album; 0 = not known */
#define SMALL_WIDTH 5                                   /* of a small character with its gap */
u32 small_glyph(char c);                                /* capitals and signs: seven rows of four dots each, top row in the highest digit */
int browser_can_open(void);
/* for the measurement page, which is a part of the browser: */
void *window_memory(void);                              /* 1,600 bytes */
void window_open(const char *title);                    /* empty picture with title and key legend */
void window_line(int i, const char *text);              /* row 0 to 6: centred, small; clears the row first */
void window_close(void);

/* settings.c */
enum { SET_BEND, SET_POINTS, SET_LOCK, SET_JUMP, SET_KEY, SET_SCREEN };      /* lines of the pages */
u32 setting(int i);                                     /* SET_POINTS: 1 = the points belong to the song, 0 = to the card. SET_LOCK: 1 = the new pitch lock, 0 = that of the original.
                                                           SET_JUMP: 0 to 3 = 2, 4, 8, 16 beats. SET_KEY: 1 = Gm, 0 = 6A. SET_SCREEN: 1 = HALO, 0 = CLASSIC */

/* points.c */
enum { PAGE_QUESTION = 1, PAGE_NOT_CREATED, PAGE_NOT_SAVED };
int points_page(void);
void points_answer(int yes);

/* beat.c */
void beat_step(void);
extern volatile u8 beat_busy;                           /* 1 = beat_tick has something to do, */
void beat_tick(void);                                   /* in the interrupt of the timer */
void beat_kick(int place);
void beat_pattern(void);
int beat_wanted(void);
int beat_bpm(void);                                     /* exact tempo of the song in 0.01 beats per minute, 0 = not measured yet */
int beat_size(void);                                    /* of a jump, 0 = not possible */
int beat_jumping(void);                                 /* beats of the jump that is being made or was just made; negative = back */
void beat_key(int forward);

/* output.c */
void output_step(void);

/* pitch.c */
void pitch_step(void);
int pitch_figures(int *late);
int pitch_share(int *load);
void loop_pass(void);
int loop_figures(int *longest);

/* figures.c */
extern const u8 figures_signs[4][7];                    /* for the key legend */
void figures_open(void);
void figures_event(u32 id, u32 value);

#endif
