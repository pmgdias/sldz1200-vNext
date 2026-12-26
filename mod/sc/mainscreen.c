/* SC processor: the main screen with artist and title, for the card, and with the time box as progress bar, for the card and audio CDs.

   The original screen goes on doing its work; this file changes the picture before it is shown. With the card selected, artist and title take the place of the
   word TRACK and the large track number, and the number moves below CUE BANK. With CD selected everything is as before, except that CUE BANK is two rows higher
   for both (constants in ../hooks.py).

   The time box drains from left to right: what has been played is dark with bright digits. The scale from S to E below it gives way to marks for the cue pads
   and the loop. An MP3 disc keeps the original display, because the lengths of its songs are not known in advance.

   Everything runs in the main task and must not wait. The variables share the buffer of the browser: only one of the two screens is open at a time. */
#include "ui.h"

/* original program, addresses in fw.ld */
int media_command(void *request);                       /* question to MD, 0 = answered */
int play_get_bpm(void);
u32 main_get_ticks(void);                               /* unit 2 ms */
extern u32 media_selected;
extern u32 prop_values[];
extern u8 ui_main_wait_shown, ui_main_bar;              /* ui_main_bar: what is drawn as the progress bar, 1 = scale from S to E */
extern u16 ui_main_track, ui_main_tracks, ui_main_ready, ui_main_remain;    /* the numbers as last drawn; ready 1 = there are numbers; remain 1 = REMAIN */
struct font { u16 width, height, unused, strips; const u8 *dots; u32 widths, zero; };
extern const struct font lcd_font_table[16];

#define TEXT 65
#define HOLD 1000                                       /* 2 s: a long text stands still before it runs */
#define STEP 50                                         /* 0.1 s, */
#define SPEED 1                                         /* one dot. The display is slow: faster text leaves a trail */
#define SETTLE 100                                      /* 0.2 s: with a held track key MD is not asked about every song */
enum { ARTIST, TITLE };
enum { D_NUMBER = 1, D_ARTIST = 2, D_TITLE = 4, D_ALL = 7, D_BOX = 8, D_MARKS = 16 };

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
    char text[2][TEXT];
};
extern struct state lcd_bmp_file;                       /* 2110 bytes */
#define s lcd_bmp_file
_Static_assert(sizeof(struct state) <= FREE, "the variables do not fit into the buffer");

static int length(const char *t) { int n = 0; while (t[n]) n++; return n; }
static int same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }
static int reached(u32 time) { return (int)(main_get_ticks() - time) >= 0; }

/* ---- drawing */

static void clear(int x0, int y0, int x1, int y1)
{
    short r[4] = { x0, y0, x1, y1 };
    lcd_fill_rect(r, 0);
}

/* One line of text whose left end is at x; only the columns l to r are touched. y = top row of the capitals. font 0 = the small one, otherwise its number + 1 */
static void line(int x, int y, const char *t, int font, int l, int r)
{
    const struct font *f = &lcd_font_table[font ? font - 1 : 0];
    int w = font ? f->width : SMALL_WIDTH, first = font == 1 ? 1 : 0, rows = font == 1 ? 12 : font ? 8 : 7, i, j;
    if (font == 1)                                      /* 8 x 16: the capitals begin in the third row */
        y--;
    for (; *t && x <= r; t++, x += w) {
        if (x + w <= l)
            continue;
        for (j = 0; j < rows; j++) {
            u32 bits = font ? f->dots[(*t - ' ') * f->height + first + j] : (small_glyph(*t) >> (24 - 4 * j) & 15) << 4;
            u8 *to = lcd_base_layer[y + j];
            for (i = 0; bits & 0xFF; i++, bits <<= 1)
                if (bits & 0x80 && x + i >= l && x + i <= r)
                    to[x + i] = 1;
        }
    }
}

struct place { u8 y, end, font, width, left, right; };
/* The columns are inside a circle with a radius of 61 dots, which is taken as the visible part of the display */
static const struct place places[3] = { { 22, 30, 4, 6, 19, 108 }, { 32, 42, 1, 8, 12, 115 }, { 22, 30, 0, SMALL_WIDTH, 37, 108 } };       /* the last one: artist beside REM */
static const struct place *place(int which) { return &places[which == ARTIST && ui_main_remain == 1 ? 2 : which]; }

/* how far a text has to run until it looks as at the beginning; 0 = it fits */
static int cycle(int which)
{
    const struct place *p = place(which);
    int n = length(s.text[which]);
    return n * p->width - 1 > p->right - p->left + 1 ? (n + 5) * p->width : 0;
}

static void draw_text(int which)
{
    const struct place *p = place(which);
    const char *t = s.text[which];
    int c = cycle(which), x;
    clear(0, p->y - 3 * (which == ARTIST), 127, p->end);        /* rows 19 to 30, 31 to 42. The messages of the original, like PLEASE WAIT, begin in row 43 */
    if (which == TITLE)
        clear(0, 31, 127, 31);
    if (which == ARTIST && ui_main_remain == 1)
        line(19, p->y, "REM", 0, 19, 33);
    if (c) {
        x = p->left - s.shift[which];
        line(x, p->y, t, p->font, p->left, p->right);
        line(x + c, p->y, t, p->font, p->left, p->right);
    } else
        line((p->left + p->right + 2 - length(t) * p->width) / 2, p->y, t, p->font, p->left, p->right);
}

static char *number(char *to, int v, int digits)
{
    int d = digits;
    while (d--)
        to[d] = '0' + v % 10, v /= 10;
    return to + digits;
}

/* 06/09, but 6/123: the display is narrow here */
static void draw_number(void)
{
    char t[12], *p = t;
    int track = song_of(s.track >> 12, s.track) + 1, tracks = s.total, y = tracks > 999 ? 114 : 115;       /* a long number needs a wider row of the round display */
    clear(40, 114, 87, 121);
    if (s.track < 0 || tracks <= 0 || tracks > 9999 || track > tracks)
        return;
    p = number(p, track, track > 999 ? 4 : track > 99 ? 3 : track > 9 || tracks < 100 ? 2 : 1);
    *p++ = '/';
    p = number(p, tracks, tracks > 999 ? 4 : tracks > 99 ? 3 : 2);
    *p = 0;
    line(64 - length(t) * SMALL_WIDTH / 2, y, t, 0, 40, 87);
}

/* ---- the time box as progress bar */

#define LEFT 6                                          /* first column of the part that drains; a frame of one dot around it always stays bright */
#define WIDE 116
#define TOP 45
#define HIGH 23
enum { P_LOOP = 0x23, P_LOOP_IN = 0x24, P_LOOP_OUT = 0x27, P_PADS = 0x2B, P_LAST = 0x36 };      /* a point: album, track, position */

/* column of a place in the song, 0 to WIDE - 1. Songs are shorter than 450,000 frames, so nothing overflows */
static int column(u32 frame)
{
    u32 length = prop_get(P_LENGTH);
    return frame >= length ? WIDE - 1 : frame * WIDE / length;
}

/* column of a point, -1 = not set or in another song */
static int point(int id)
{
    u32 frame = prop_get(id + 2);
    if (frame >= 0xFFFFFF || prop_get(id) != prop_get(P_ALBUM) || prop_get(id + 1) != prop_get(P_TRACK))
        return -1;
    return column(frame);
}

/* The first row of the box never contains a part of a digit, so it tells for every column whether it is dark already. The original always fills whole fields when
   a digit changes. So nothing has to be undone before it draws: only the columns that it has filled, or that have been reached, are changed here. */
FAST static void drain(int dark)
{
    int x, y;
    for (x = 0; x < WIDE; x++) {
        u8 *p = &lcd_base_layer[TOP][LEFT + x];
        if (!*p != (x < dark))
            for (y = 0; y < HIGH; y++, p += 128)
                *p ^= 1;
    }
}

/* in place of the scale: marks for loop and cue pads, the numbers of the pads below. If two numbers would touch, only the left one is shown */
static void draw_marks(void)
{
    static const u16 digits[4] = { 0x2C97, 0x62A7, 0x628E, 0x5BC9 };        /* 1 to 4: five rows of three dots, top left in bit 14 */
    int in = point(P_LOOP_IN), out = point(P_LOOP_OUT), pads[4], x, i, j, next = 0;
    clear(LEFT - 1, 70, LEFT + WIDE, 80);
    if (in >= 0)
        for (x = in; x <= out; x++)
            lcd_base_layer[70][LEFT + x] = lcd_base_layer[71][LEFT + x] = 1;
    for (i = 0; i < 4; i++)
        pads[i] = point(P_PADS + 3 * i);
    for (x = 0; x < WIDE; x++)
        for (i = 0; i < 4; i++) {
            if (pads[i] != x)
                continue;
            lcd_base_layer[70][LEFT + x] = lcd_base_layer[71][LEFT + x] = 1;
            if (x < next)
                continue;
            next = x + 4;
            for (j = 0; j < 15; j++)
                if (digits[i] >> (14 - j) & 1)
                    lcd_base_layer[73 + j / 3][LEFT + x - 1 + j % 3] = 1;
        }
}

/* What has changed? In every pass, and again when the original has drawn. So it runs from internal RAM and does not call prop_get: the other tasks take their turns
   meanwhile, and make a loss of time four times as long */
FAST static void follow_box(void)
{
    const u32 *value = prop_values;
    int box = ui_main_ready == 1 && ui_main_bar == 1 && !ui_main_wait_shown && value[P_MEDIUM] <= 1 && (int)value[P_LENGTH] > 0, dark, i;
    u32 points = value[P_ALBUM] << 12 ^ value[P_TRACK];
    if (box != s.box) {
        s.box = box;
        s.redraw |= D_BOX | D_MARKS;
        if (!box) {                                     /* a message, or another medium. Only what lies outside of the original scale is left behind */
            clear(LEFT - 1, 70, LEFT + WIDE, 71);
            clear(LEFT - 1, 72, 11, 77);
            clear(116, 72, LEFT + WIDE, 77);
        }
    }
    if (!box)
        return;
    points = points * 31 + value[P_LENGTH];
    for (i = P_LOOP_IN; i <= P_LAST; i++)
        points = points * 31 + value[i];
    if (points != s.points) {
        s.points = points;
        s.redraw |= D_MARKS;
        s.frame = -1;                                   /* perhaps another length */
    }
    if (value[P_FRAME] != s.frame) {
        s.frame = value[P_FRAME];
        dark = column(s.frame);
        if (dark != s.dark) {
            s.dark = dark;
            s.redraw |= D_BOX;
        }
    }
}

static int time_shown(void)                             /* 0 = a message like PLEASE WAIT is in the place of the time box. It begins one row higher */
{
    return lcd_base_layer[TOP - 1][64] && !lcd_base_layer[TOP - 2][64];
}

FAST static int triangle(void)                          /* the original has drawn its scale or moved the triangle below it */
{
    int x;
    for (x = 0; x < 128; x++)
        if (lcd_base_layer[80][x])
            return 1;
    return 0;
}

static void paint(void)
{
    if (!s.layout)
        s.redraw &= D_BOX | D_MARKS;                    /* CD: the rest of the picture belongs to the original */
    if (s.box && s.redraw & D_MARKS)
        draw_marks();
    if (s.box && s.redraw & D_BOX && time_shown()) {
        clear(0, 81, 0, 81);                            /* reserves the picture. This dot is outside of the round display */
        drain(s.dark);
    }
    if (s.redraw & D_ARTIST)
        draw_text(ARTIST);
    if (s.redraw & D_TITLE)
        draw_text(TITLE);
    if (s.redraw & D_NUMBER)
        draw_number();
    s.redraw = 0;
}

/* Called by the original main screen instead of lcd_update when it has drawn something, and when it shows PLEASE WAIT. What it has drawn into the rows of
   artist and title is painted over before anybody sees it. */
void vn_main_update(void)
{
    int open = prop_get(M_OPEN) == MAIN;
    if (open) {
        follow_box();
        s.redraw |= D_BOX | (triangle() ? D_MARKS : 0);
    }
    if (open && !s.layout)
        paint();
    if (open && s.layout) {
        u16 now[5] = { ui_main_track, ui_main_tracks, ui_main_ready, ui_main_remain, ui_main_bar };
        int i;
        for (i = 0; i < 5; i++)
            if (s.seen[i] != now[i]) {
                s.seen[i] = now[i];
                s.redraw |= D_ALL;
            }
        paint();
    }
    lcd_update();
}

/* ---- texts */

static void restart(int which)
{
    s.shift[which] = 0;
    s.hold[which] = main_get_ticks() + HOLD;
}

/* BPM:128 */
static void take_bpm(const char *t)
{
    if (t[0] != 'B' || t[1] != 'P' || t[2] != 'M' || t[3] != ':')
        return;
    song_bpm.medium = prop_get(P_MEDIUM_ID);
    song_bpm.track = s.track;
    song_bpm.value = (t[4] - '0') * 100 + (t[5] - '0') * 10 + t[6] - '0';
}

/* The original asks its beat detector here, on every pass of the main loop, and corrects the answer by the tempo. The value from the tag goes first, if it belongs to the
   song that plays. Without the main screen nobody asks MD for the next song: then the detector is used until the main screen is open again. */
int vn_bpm(void)
{
    if (song_bpm.value && prop_get(P_MEDIUM) == 1 && (u32)prop_get(P_MEDIUM_ID) == song_bpm.medium
        && ((prop_get(P_ALBUM) & 0xFFF) << 12 | (prop_get(P_TRACK) & 0xFFF)) == song_bpm.track)
        return song_bpm.value;
    return play_get_bpm();
}

/* Asks MD for 32 characters. Not more than one question in a pass of the main loop, because the keys and the platter wait for it */
static void ask(void)
{
    char answer[36];
    struct { u32 code, track; char *text; u32 part, result; } request = { 0x0A, media_selected + s.track, answer, s.part, 0 };
    int which = s.part < 3 ? ARTIST : TITLE, second = !(s.part & 1), i;
    char *to = s.text[which] + 32 * second;

    for (i = 0; i < 36; i++)
        answer[i] = 0;
    if (media_command(&request)) {                      /* MD is silent. It is not asked again, because that takes seconds */
        s.part = 0;
        return;
    }
    if ((u8)answer[0] == 0xFF) {                        /* not known yet */
        s.due = main_get_ticks() + SETTLE;
        if (++s.tries < 20)
            return;
        answer[0] = 0;
    }
    if (s.part == 5) {
        s.part = 0;
        take_bpm(answer);
        return;
    }
    for (i = 0; i < 32 && answer[i]; i++) {
        char c = answer[i];
        to[i] = c >= 'a' && c <= 'z' ? c - 32 : c < ' ' || c > '~' ? '_' : c;
    }
    to[i] = 0;
    s.part += i == 32 || second ? 1 : 2;                /* the second half only if the first one is full */
    if (s.part < 5)
        return;                                         /* 5: the names are complete */
    if (same(s.text[ARTIST], s.text[TITLE]))            /* an MD program that does not know the question answers with the title every time */
        s.text[ARTIST][0] = 0;
    restart(ARTIST);
    restart(TITLE);
    s.redraw |= D_ARTIST | D_TITLE;
}

static void forget(u32 delay)
{
    s.track = -1;
    s.part = s.tries = 0;
    song_bpm.value = 0;
    s.due = main_get_ticks() + delay;
    s.text[ARTIST][0] = s.text[TITLE][0] = 0;
    s.redraw |= D_ALL;
}

/* before every pass of the original screen: which song is it, and does a text run? */
static void follow(void)
{
    int track = -1, i;
    if (ui_main_ready == 1 && prop_get(P_MEDIUM) == 1 && prop_get(P_TRACKS) > 0)
        track = (prop_get(P_ALBUM) & 0xFFF) << 12 | (prop_get(P_TRACK) & 0xFFF);
    if (track != s.track) {
        forget(s.track < 0 ? 0 : SETTLE);
        s.track = track;
        s.part = track >= 0;
        s.total = track >= 0 ? songs_on_card() : 0;
    }
    if (s.part && reached(s.due))
        ask();
    if (s.part || !reached(s.step))
        return;
    s.step = main_get_ticks() + STEP;
    for (i = 0; i < 2; i++) {
        int c = cycle(i);
        if (!c || !reached(s.hold[i]))
            continue;
        s.shift[i] += SPEED;
        if (s.shift[i] >= c)
            restart(i);
        s.redraw |= i == ARTIST ? D_ARTIST : D_TITLE;
    }
}

static void begin(void)
{
    int i;
    s.layout = prop_get(P_SD) == 1;
    s.redraw = s.box = s.dark = 0;
    s.points = 0;
    s.frame = -1;
    forget(0);
    s.step = 0;
    s.shift[0] = s.shift[1] = 0;
    for (i = 0; i < 5; i++)
        s.seen[i] = 0xFFFE;
}

/* screen 11 */
int vn_main_screen(u32 id, u32 value)
{
    int r;
    u32 event = id & 0xFFFF;

    if (event == K_EXECUTE && (value & 0xFF) && !(value >> 8 & 0xFF) && !ui_main_wait_shown && browser_can_open()) {
        prop_set(BY_SCREEN | M_OPEN, BROWSER);
        return 0;
    }
    if (event == M_OPEN)
        begin();
    if (event == M_CLOSE || !s.layout) {
        r = ui_main_screen(id, value);
        if (event == M_LOOP) {
            follow_box();
            if (s.redraw & (D_BOX | D_MARKS)) {
                paint();
                lcd_update();
            }
        }
        if (event != P_SD || value != 1)
            return r;
    } else {
        if (event == M_TITLE)                           /* the original would show the title once, in place of the progress bar */
            return 0;
        if (event == M_LOOP)
            follow();
        r = ui_main_screen(id, value);
        if (event == M_LOOP)
            follow_box();
        if (event == P_REMAIN)
            s.redraw |= D_ALL;
        else if (event == P_MEDIUM || event == P_MEDIUM_ID || event == M_READY || event == P_TRACKS)
            forget(0);                                  /* perhaps another card */
        else if (event == M_LOOP && s.redraw) {
            paint();
            lcd_update();
        }
        if (event != P_SD || value == 1)
            return r;
    }
    begin();                                            /* PLAY SELECT: draw everything again, as the original does after PLEASE WAIT */
    ui_main_screen(M_CLOSE, MAIN);
    ui_main_screen(M_OPEN, MAIN);
    return r;
}
