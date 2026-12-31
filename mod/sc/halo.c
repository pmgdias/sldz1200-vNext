/* SC processor: the main screen HALO. A large time, artist and title above it, and the song as a ring around everything. It shows whatever CLASSIC shows (mainscreen.c).
   The layout was chosen by the owner from mockups, see docs/backlog.md, F52.

   The original main screen goes on running, because it also looks after keys, media and messages, but it draws into a hidden picture: all its drawing goes through the pointer
   lcd_draw_buffer. While HALO is to be seen, the position in the song nearly stands still for it, or it would draw its time box again and again for nobody. As long as it has
   something else to say, like TRACK ERROR, its own picture is shown instead. Only if there is nothing to play, like NO SD CARD, HALO says it itself.

   Everything is drawn here, dot by dot, and only what has changed. The display is slow and one picture costs 20 ms of the processor, whatever has changed in it, so there are about
   five pictures in a second. */
#include "mainscreen.h"
#include "halo_dots.h"

#define PERIOD 90                                       /* 0.18 s between two pictures */
#define PAGE 1000                                       /* 2 s for each part of a long name */
#define ending_song (30 * 75)                           /* the last 30 seconds */
#define h s.halo

extern u8 *lcd_draw_buffer;                             /* where the functions of the original draw */
extern u8 ui_main_message;                              /* what the original shows in place of the time, 0 = nothing */
extern u8 ui_main_blank;                                /* 1 = no digits at the moment. Changes every 0.3 s while the player is not ready */
extern u8 ui_main_state;                                /* 0 = stopped: the original shows how many songs there are */
static u32 hidden[0x1000] __attribute__((section(".bss.large")));
static u16 ring_dots[RING_END] __attribute__((section(".bss.large")));         /* one eighth of a turn, see make_ring. Zero after power-on */
static const char *const nothing[8] = { [2] = "NO DISC", "NO CD AUDIO TRACK", "NO SD CARD", "NO SD AUDIO TRACK", 0, "PLEASE WAIT" };    /* by ui_main_message */

/* what is to be drawn */
enum { H_NAMES = 1, H_TIME = 2, H_FRAMES = 4, H_VALUES = 8, H_BOXES = 0x10, H_BANK = 0x20, H_RING = 0x40, H_MARK = 0x80, H_EVERYTHING = 0xFF, H_CLEAR = 0x100 };
#define H_LITTLE (H_FRAMES | H_MARK)

/* ---- the loops, from internal RAM */

FAST_HALO static void fill(u8 *p, int w, int rows, u32 v)       /* v = 0 or 1 */
{
    v |= v << 8;
    v |= v << 16;
    for (; rows > 0; rows--, p += 128) {
        u8 *q = p, *end = p + w;
        while (q < end && (u32)q & 3)
            *q++ = v;
        while (q + 4 <= end) {
            *(u32 *)q = v;
            q += 4;
        }
        while (q < end)
            *q++ = v;
    }
}

FAST_HALO static void copy(u32 *to, const u32 *from)            /* a whole picture */
{
    u32 *end = to + 0x1000;
    while (to < end)
        *to++ = *from++;
}

/* a letter: width, number of rows, rows. Only its own dots are touched */
FAST_HALO static void letter(u8 *p, const u8 *g, int v)
{
    int w = *g++, rows = *g++, i;
    for (; rows--; p += 128)
        for (i = 0; i < w; i += 8) {
            u32 bits = *g++ << 24;
            u8 *q = p + i;
            for (; bits; bits <<= 1, q++)
                if ((int)bits < 0)
                    *q = v;
        }
}

/* Dots of the ring: "in" for the count steps of a turn from start on, "out" for the others. 2 = as it is */
FAST_HALO static void ring(const u16 *p, const u16 *end, u32 start, u32 count, u32 in, u32 out)
{
    u8 *lower = &lcd_base_layer[64][64], *upper = lower - 128;
    for (; p < end; p++) {
        u32 e = *p, j = (e >> 11) + 33, i = e >> 5 & 63, a = (e & 31) - start, b = 63 - (e & 31) - start, v;
        u32 down = j << 7, side = i << 7;
#define DOT(place, angle) \
        v = ((angle) & 255) < count ? in : out; \
        if (v < 2) \
            *(place) = v;
        DOT(upper - down + i, a)                        /* clockwise from the top, one eighth after the other. A dot between two of them belongs to the later one */
        DOT(upper - side + j, b)
        DOT(lower + side + j, a + 64)
        DOT(lower + down + i, b + 64)
        DOT(lower + down - 1 - i, a + 128)
        DOT(lower + side - 1 - j, b + 128)
        DOT(upper - side - 1 - j, a + 192)
        DOT(upper - down - 1 - i, b + 192)
#undef DOT
    }
}

/* ---- letters and areas */

static const struct letters font_narrow = { 0, 0, SMALL_WIDTH, 1, 0, 0 };       /* the letters of the song browser, 4 x 7 dots */

static const u8 *glyph(const struct letters *f, char c)
{
    u32 i = (u8)c - f->first;
    if (!f->at) {
        u32 dots = small_glyph(c);
        h.sign[0] = 4;
        h.sign[1] = 7;
        for (i = 0; i < 7; i++)
            h.sign[2 + i] = (dots >> (24 - 4 * i) & 15) << 4;
        return h.sign;
    }
    return i < f->count && f->at[i] ? f->dots + f->at[i] : 0;
}

static int advance(const struct letters *f, char c)     /* from one letter to the next */
{
    const u8 *g;
    if (c == ' ' || !f->at)
        return f->space;
    g = glyph(f, c);
    return g ? *g + f->gap : 0;
}

static int width(const struct letters *f, const char *t)
{
    int w = 0;
    while (*t)
        w += advance(f, *t++);
    return w ? w - f->gap : 0;
}

/* returns the column behind the gap after the last letter. cell > 0: every digit takes this width, so that nothing moves when they change */
static int put(const struct letters *f, int x, int y, const char *t, int v, int cell)
{
    for (; *t; t++) {
        const u8 *g = glyph(f, *t);
        int digit = cell && *t >= '0' && *t <= '9';
        if (g)
            letter(&lcd_base_layer[y][x + (digit ? (cell - *g) / 2 : 0)], g, v);
        x += digit ? cell + f->gap : advance(f, *t);
    }
    return x;
}

/* the time from ten minutes on: digits of the title, twice as large, 14 dots for each */
static void put_large(int x, int y, const char *t, int v)
{
    for (; *t; t++) {
        const u8 *g = glyph(&font_m, *t);
        int w = *g++, n = *g++, i;
        u8 large[4] = { 2 * w, 1 };
        if (*t != ':')
            x += 7 - w;
        for (i = 0; i < 2 * n; i++) {
            u32 dots = g[i / 2], k, wide = 0;
            for (k = 0; k < 8; k++)
                wide |= (dots >> k & 1) * 3 << 2 * k;
            large[2] = wide >> 8;
            large[3] = wide;
            letter(&lcd_base_layer[y + i][x], large, v);
        }
        x += *t == ':' ? 2 * w + 2 : 9 + w;
    }
}

static void put_middle(const struct letters *f, int y, const char *t) { put(f, 64 - (width(f, t) + 1) / 2, y, t, 1, 0); }
static void area(int x, int y, int w, int rows, int v) { fill(&lcd_base_layer[y][x], w, rows, v); }
static int half(int y) { return chord[y < 64 ? 63 - y : y - 64]; }      /* of the row y, as far as it belongs to the text */

static void rows(int y, int end, int v)                 /* without touching the ring */
{
    for (; y <= end; y++)
        area(64 - half(y), y, 2 * half(y), 1, v);
}

static int digits(int v) { return v > 999 ? 4 : v > 99 ? 3 : 2; }

/* ---- the rows of the text */

/* Song number: 02/07, but 7/123. Up to 9999/9999: the number of all songs, or both, get smaller if there is no room */
static void draw_number(int y)
{
    char now[6], all[6] = "/";
    const struct letters *f = &font_s, *g = &font_s;
    int n = h.shown[V_NUMBER], total = h.shown[V_TOTAL], lower = 0;
    if (n <= 0 || total <= 0 || total > 9999 || n > total)
        return;
    number(now, n, n < 10 && total > 99 ? 1 : digits(n));
    number(all + 1, total, digits(total));
    if (width(f, now) + 1 + width(g, all) > 2 * half(y)) {
        g = &font_t;
        lower = 2;
        y += y == 21;                                   /* there is a row to spare */
        if (width(f, now) + 1 + width(g, all) > 2 * half(y)) {
            f = g;
            lower = 0;
            y++;
        }
    }
    put(g, put(f, 64 - (width(f, now) + width(g, all) + 2) / 2, y, now, 1, 0), y + lower, all, 1, 0);
}

/* Names. A long one is broken into lines, and if they are too many, into parts that take turns. The display is too slow for running text. */

static const char *skip(const char *t)
{
    while (*t == ' ')
        t++;
    return t;
}

/* the end of what fits into the line whose letters begin in row y */
static const char *line_end(const struct letters *f, const char *t, int y)
{
    const char *last = 0;
    int w = 0, room = 2 * (half(y) < half(y + 6) ? half(y) : half(y + 6));
    for (; *t; t++) {
        w += advance(f, *t);
        if (*t != ' ' && w - f->gap > room)
            return last ? last : t;
        if (*t == ' ' || *t == '_')
            last = t + 1;
    }
    return t;
}

static const char *part_end(const struct letters *f, const char *t, int y, int lines)
{
    for (; lines--; y += 8)
        t = line_end(f, skip(t), y);
    return t;
}

/* Returns how many parts a name has, and where one of them begins. The last one is filled up from the end, so that no single word is left over */
static int parts(const struct letters *f, const char *t, int y, int lines, int which, const char **begin)
{
    const char *before = t, *end, *p;
    int n = 0;
    while (end = part_end(f, t, y, lines), *end) {
        if (n++ == which)
            *begin = t;
        before = t;
        t = skip(end);
    }
    for (p = t; n && p > before; t = p) {
        do
            p--;
        while (p > before && p[-1] != ' ' && p[-1] != '_');
        if (*part_end(f, p, y, lines))
            break;
    }
    if (n <= which)
        *begin = t;
    return n + 1;
}

static void draw_name(const char *t, int y, int lines)
{
    const struct letters *f = &font_s;
    int n = parts(f, t, y, lines, 0, &t), narrow = n > 1 ? parts(&font_narrow, t, y, lines, 0, &t) : n, k;
    if (narrow < n) {
        f = &font_narrow;
        n = narrow;
    }
    if (n > 1)
        h.parts = 1;
    k = h.shown[V_PAGE] % (n + (n > 1));                /* the first part stays twice as long, because it says most */
    parts(f, t, y, lines, k ? k - 1 : 0, &t);
    for (; lines--; y += 8) {
        char line[TEXT], *p = line;
        const char *end = line_end(f, t = skip(t), y);
        while (t < end)
            *p++ = *t++;
        while (p > line && p[-1] == ' ')
            p--;
        *p = 0;
        put_middle(f, y, line);
    }
}

static void draw_names(void)
{
    char track[10] = "TRACK ";
    int n = h.shown[V_NUMBER], large, two = 0, y;
    const char *artist = s.layout && n >= 0 ? s.text[ARTIST] : "", *title = n < 0 ? nothing[-n] : s.layout ? s.text[TITLE] : track, *p;
    large = width(&font_m, title) <= 2 * half(*artist ? 39 : 35);
    y = *artist ? 42 : 37;
    number(track + 6, n, digits(n));
    for (p = title; *p; p++)
        if (*p != ' ' && !glyph(&font_m, *p))
            large = 0;
    if (!large)
        two = *line_end(&font_s, title, y) && *line_end(&font_narrow, title, y);
    h.parts = 0;
    rows(20, 50, 0);
    draw_number(two ? 20 : 21);
    draw_name(artist, two ? 28 : large ? 30 : 32, 1);   /* the lower, the wider is the round display */
    if (large)
        put_middle(&font_m, *artist ? 39 : 35, title);
    else if (two)
        draw_name(title, 36, 2);
    else
        draw_name(title, y, 1);
}

enum { T_LIGHT = 1, T_REMAIN = 2, T_CARD = 4, T_BLANK = 8, T_NOTHING = 16 };    /* V_TIME. T_NOTHING: there is nothing to play */
#define COLUMN 92                                       /* right of the time: CD or SD, REM, frames */

static void draw_frames(void)
{
    char t[4];
    int v = !(h.shown[V_TIME] & T_LIGHT);
    area(COLUMN, 69, 11, 7, !v);
    number(t, h.shown[V_FRAMES], 2);
    if (!(h.shown[V_TIME] & (T_BLANK | T_NOTHING)))
        put(&font_s, COLUMN, 69, t, v, 5);
}

static void draw_time(void)
{
    int time = h.shown[V_SECONDS], what = h.shown[V_TIME], v = !(what & T_LIGHT);
    char t[8], *p = number(t, time / 60, time < 600 ? 1 : 2);
    *p++ = ':';
    number(p, time % 60, 2);
    rows(51, 76, !v);
    if (what & T_NOTHING)
        put(&font_l, 21, 52, "-:--", 1, 0);
    else if (what & T_BLANK)
        ;
    else if (time < 600)
        put(&font_l, 21, 52, t, v, 19);
    else
        put_large(21, 56, t, v);
    area(COLUMN, 52, 12, 9, v);
    put(&font_s, COLUMN + 1, 53, what & T_CARD ? "SD" : "CD", !v, 0);
    if (what & T_REMAIN)
        put(&font_t, COLUMN, 62, "REM", v, 0);
    draw_frames();
}

static void draw_values(void)                           /* BPM on the left, tempo on the right, the key between them */
{
    char t[10], *p = t, key[4];
    int v = h.shown[V_BPM], whole = v >> 1, x = 23, end = 105, d = h.shown[V_TEMPO] >> 1, w, k;
    const struct letters *f = &font_s;
    rows(78, 86, 0);
    if (!(v & 1))
        whole /= 100;
    if (whole >= 37 && whole <= 300) {                  /* the limits of the original */
        p = number(p, whole, whole > 99 ? 3 : 2);
        if (!(v & 1)) {
            *p++ = '.';
            number(p, (v >> 1) % 100, 2);
        }
        x = put(&font_s, x, 79, t, 1, 5) - 1;
    }
    key_name(key);
    k = *key ? width(&font_s, key) + 2 : 0;
    p = t;
    if (d)
        *p++ = d < 0 ? '-' : '+';
    if (d < 0)
        d = -d;
    if (h.shown[V_TEMPO] & 1) {                         /* two digits after the dot only in the smallest range */
        p = number(p, d / 100, d < 1000 ? 1 : 2);
        *p++ = '.';
        p = number(p, d % 100, 2);
    } else {
        p = number(p, d / 1000 * 10 + d / 100 % 10, d < 1000 ? 1 : 2);
        *p++ = '.';
        p = number(p, d / 10 % 10, 1);
    }
    *p++ = '%';
    *p = 0;
    for (w = 0, p = t; *p; p++)
        w += *p >= '0' && *p <= '9' ? 6 : advance(f, *p);
    if (k && end - w + 1 - x < k + 2) {                 /* a long key, such as Ebm */
        f = &font_t;
        w = width(f, t) + 1;
    }
    end -= w - 1;
    put(f, end, f == &font_s ? 79 : 80, t, 1, f == &font_s ? 5 : 0);
    if (k) {
        x += (end - x - k) / 2;
        area(x, 78, k, 9, 1);
        put(&font_s, x + 1, 79, key, 0, 0);
    }
}

static void draw_boxes(void)                            /* REC, size of the beat jump, AUTO CUE: filled while they are on */
{
    int what = h.shown[V_BOXES], jump = (signed char)(what >> 8), beats = jump < 0 ? -jump : jump, x = 65, i;
    char size[5], *p = size;
    const char *t[3] = { "REC", size, "AUTO" };
    int on[3] = { what & 1, beats > 63, what >> 1 & 1 };
    beats &= 63;
    if (beats) {
        *p++ = !on[1] ? '<' : jump < 0 ? '-' : '+';
        p = number(p, beats, beats > 9 ? 2 : 1);
        if (!on[1])
            *p++ = '>';
    }
    *p = 0;
    rows(88, 96, 0);
    for (i = 0; i < 3; i++)
        if (*t[i])
            x -= width(&font_t, t[i]) + 6;
    x = 64 + (x - 64) / 2;
    for (i = 0; i < 3; i++) {
        int w = width(&font_t, t[i]) + 4;
        if (!*t[i])
            continue;
        area(x, 88, w, 9, 1);
        if (!on[i])
            area(x + 1, 89, w - 2, 7, 0);
        put(&font_t, x + 2, 90, t[i], !on[i], 0);
        x += w + 2;
    }
}

static void draw_bank(void)                             /* on a light plate if a cue point is stored there. AT = CUE goes to the auto cue point */
{
    int v = h.shown[V_BANK], used = v & 1, x;
    char t[4] = "AT";
    if (v >> 1)
        number(t, v >> 1, v >> 1 > 9 ? 2 : 1);
    rows(98, 106, 0);
    x = put(&font_s, 64 - (width(&font_s, "BANK") + 4 + width(&font_s, t) + 1) / 2, 99, "BANK", 1, 0) + 3;
    if (used)
        area(x - 1, 98, width(&font_s, t) + 2, 9, 1);
    put(&font_s, x, 99, t, !used, 0);
}

/* ---- the ring */

/* The dots of each zone, row by row: 5 bits for the long way from the middle minus 33, 6 bits for the short way, 5 bits for the angle */
static void make_ring(void)
{
    u16 *to[4] = { ring_dots + RING_LOOP, ring_dots + RING_LINE, ring_dots + RING_BAR, ring_dots + RING_MARK };
    int z, i, j, k;
    for (j = 33; j < 62; j++)
        for (i = k = 0; i <= j; i++) {
            u32 x = 2 * i + 1, y = 2 * j + 1, d = x * x + y * y;
            while (k < 31 && x << 16 >= ring_angles[k] * y)
                k++;
            for (z = 0; z < 4; z++)
                if (d >= ring_radii[2 * z] && d < ring_radii[2 * z + 1])
                    *to[z]++ = (j - 33) << 11 | i << 5 | k;
        }
}

static void span(int x, int end, int y, int v)          /* the columns x to end of a row, without the area of the text */
{
    int in = y < 17 || y > 110 ? 0 : half(y), left = end < 63 - in ? end : 63 - in, right = x > 64 + in ? x : 64 + in;
    if (left >= x)
        area(x, y, left - x + 1, 1, v);
    if (right <= end)
        area(right, y, end - right + 1, 1, v);
}

static void draw_pad(int i)
{
    /* half the width of every row outwards from the middle: the disc, and the dark edge around it */
    static const u8 disc[2][6] = { { 4, 4, 3, 3, 1 }, { 5, 5, 4, 4, 3, 1 } }, edge[2][7] = { { 5, 5, 5, 4, 4, 2 }, { 6, 6, 6, 6, 5, 4, 3 } };
    static const u16 numbers[4] = { 0x2C97, 0x62A7, 0x628E, 0x5BC9 };       /* 1 to 4: five rows of three dots, top left in bit 14 */
    int v = h.shown[V_PADS + i], angle = v & 255, large = v >> 8, f = angle & 63, quarter = angle >> 6, x, y, k;
    if (v < 0)
        return;
    x = quarter & 1 ? places[64 - f] : places[f];
    y = quarter & 1 ? places[f] : places[64 - f];
    x = quarter < 2 ? 64 + x : 63 - x;
    y = quarter == 1 || quarter == 2 ? 64 + y : 63 - y;
    for (k = -5 - large; k <= 5 + large; k++) {
        int n = edge[large][k < 0 ? -k : k];
        span(x - n, x + n, y + k, 0);
    }
    for (k = -4 - large; k <= 4 + large; k++) {
        int n = disc[large][k < 0 ? -k : k];
        span(x - n, x + n, y + k, 1);
    }
    for (k = 0; k < 15; k++)
        if (numbers[i] >> (14 - k) & 1)
            lcd_base_layer[y - 2 + k / 3][x - 1 + k % 3] = 0;
}

static void draw_ring(void)
{
    const u16 *d = ring_dots;
    int place = h.shown[V_PLACE], loop = h.shown[V_LOOP], i;
    for (i = 0; i < 128; i++)
        span(0, 127, i, 0);
    ring(d + RING_LINE, d + RING_BAR, 0, 256, 1, 2);    /* a thin line for what has been played, */
    if (place >= 0) {                                   /* otherwise there is no song, or its length is not known */
        ring(d + RING_BAR, d + RING_MARK, place, 256 - place, 1, 2);    /* the whole width for what is left, */
        ring(d + RING_LINE, d + RING_MARK, place - 3, 7, 0, 2);         /* and a bar across it at the place in the song */
        ring(d + RING_LINE, d + RING_MARK, place - 1, 3, 1, 2);
    }
    for (i = 0; i < 4; i++)
        draw_pad(i);
    if (loop >= 0)                                      /* last, or a cue pad would hide a short loop */
        ring(d + RING_LOOP, d + RING_LINE, loop & 255, (loop >> 8) + 1, 1, 2);
}

static void draw_mark(void) { ring(ring_dots + RING_MARK, ring_dots + RING_END, h.shown[V_MARK] - 11, h.shown[V_MARK] < 0 ? 0 : 23, 1, 0); }

/* ---- what is there to show? */

static void look(int *now)
{
    int card = s.layout, none = ui_main_message, frame = prop_get(P_FRAME), length = prop_get(P_LENGTH), left, time, i, v, in, out;
    if (length < 0 || none)                             /* none: there is nothing to play. The numbers of the last song are still there */
        length = 0;
    if (frame < 0)
        frame = 0;
    left = length > frame ? length - frame : 0;
    time = prop_get(P_REMAIN) == 1 ? left : frame;
    if (time > 449999)                                  /* 99:59, as in the original */
        time = 449999;
    now[V_NUMBER] = none ? -none : !card ? prop_get(P_TRACK) + 1 : s.track < 0 ? 0 : song_of(s.track >> 12, s.track) + 1;
    now[V_TOTAL] = card ? s.total : prop_get(P_TRACKS);
    now[V_SECONDS] = time / 75;
    now[V_FRAMES] = time - now[V_SECONDS] * 75;
    now[V_TIME] = (prop_get(P_PLAY) == 1 && left > 0 && left <= ending_song && left % 75 >= 38 ? T_LIGHT : 0) | (prop_get(P_REMAIN) == 1 ? T_REMAIN : 0) | (card ? T_CARD : 0)
        | (none ? T_NOTHING : ui_main_blank && !prop_get(P_READY) ? T_BLANK : 0);

    if (card)
        follow_row();                                   /* finds s.bpm, s.key and s.jump */
    else {
        s.bpm = prop_get(P_BPM) << 1 | 1;
        s.key = s.jump = 0;
    }
    now[V_BPM] = s.bpm;
    now[V_KEY] = s.key;
    now[V_TEMPO] = (tempo() - NORMAL) * 2 | (prop_get(P_RANGE) == 0);
    v = (u8)s.jump << 8 | (prop_get(P_AUTO_CUE) == 1) << 1;
    for (i = 0; i < 4; i++)
        v |= prop_get(P_PAD_STATE + i) == 4;            /* a sample pad records */
    now[V_BOXES] = v;
    if (prop_get(P_CUE_AUTO))
        v = prop_get(P_AUTO_POINT) != -1;
    else {
        i = prop_get(P_BANK) & 0xFF;
        v = (i + 1) << 1 | (prop_get(P_BANKS + 3 * i) != -1);
    }
    now[V_BANK] = v;
    now[V_PAGE] = h.parts ? (main_get_ticks() - h.since) / PAGE : 0;

    now[V_PLACE] = !length ? -1 : frame >= length ? 255 : (int)((u32)frame * 256 / length);
    now[V_MARK] = none ? -1 : frame % 135 * 256 / 135;  /* once around in 1.8 s, as a record at 33 1/3 */
    for (i = 0; i < 4; i++) {
        v = length ? point(P_PADS + 3 * i, 256) : -1;
        now[V_PADS + i] = v >= 0 && h.pressed == i + 1 && !reached(h.until) ? v | 256 : v;
    }
    in = point(P_LOOP_IN, 256);
    out = point(P_LOOP_OUT, 256);
    if (in > 253)                                       /* a very short one is made a little longer */
        in = 253;
    now[V_LOOP] = !length || in < 0 || out < in ? -1 : (out - in < 2 ? 2 : out - in) << 8 | in;
}

static void compare(void)
{
    static const u16 draws[VALUES] = { [V_NUMBER] = H_NAMES, [V_TOTAL] = H_NAMES, [V_SECONDS] = H_TIME, [V_FRAMES] = H_FRAMES, [V_TIME] = H_TIME, [V_BPM] = H_VALUES, [V_KEY] = H_VALUES,
        [V_TEMPO] = H_VALUES, [V_BOXES] = H_BOXES, [V_BANK] = H_BANK, [V_PAGE] = H_NAMES, [V_PLACE] = H_RING, [V_LOOP] = H_RING, [V_PADS] = H_RING, H_RING, H_RING, H_RING, [V_MARK] = H_MARK };
    int now[VALUES], i;
    look(now);
    if (s.redraw & (D_ARTIST | D_TITLE)) {
        h.since = main_get_ticks();
        now[V_PAGE] = 0;
        h.todo |= H_NAMES;
    }
    s.redraw = 0;
    for (i = 0; i < VALUES; i++)
        if (now[i] != h.shown[i]) {
            h.shown[i] = now[i];
            h.todo |= draws[i];
        }
    if (h.fresh) {
        h.fresh = 0;
        h.todo = H_EVERYTHING | H_CLEAR;
    }
}

/* Draws what has changed. A whole picture would take too long for one pass of the main loop, because keys and platter wait for it: then the rest follows in the next ones */
static void paint(void)
{
    short r[4] = { 0, 81, 0, 81 };
    lcd_fill_rect(r, 0);                                /* reserves the picture. This dot lies in the hidden one */
    if (h.todo & H_CLEAR) {
        area(0, 0, 128, 128, 0);
        h.todo &= ~H_CLEAR;
        return;
    }
    if (h.todo & H_RING) {
        draw_ring();
        h.todo &= ~H_RING;
        h.todo |= H_MARK;
        if (h.todo & ~H_LITTLE)
            return;
    }
    if (h.todo & H_NAMES) {
        draw_names();
        h.todo &= ~H_NAMES;
        if (h.todo & ~H_LITTLE)
            return;
    }
    if (h.todo & H_TIME)
        draw_time();
    else if (h.todo & H_FRAMES)
        draw_frames();
    if (h.todo & H_VALUES)
        draw_values();
    if (h.todo & H_BOXES)
        draw_boxes();
    if (h.todo & H_BANK)
        draw_bank();
    if (h.todo & H_MARK)
        draw_mark();
    h.todo = 0;
    h.due = main_get_ticks() + PERIOD;
    lcd_update();
}

/* ---- together with the original */

void halo_begin(void)
{
    h.on = h.asked = h.busy = h.fresh = h.pressed = h.parts = 0;
    h.todo = 0;
    h.due = main_get_ticks();
    if (!ring_dots[RING_LINE])
        make_ring();
}

int halo_original(u32 id, u32 value)
{
    u32 event = id & 0xFFFF, frame = prop_values[P_FRAME];
    int still = event == M_LOOP && h.on, r;
    lcd_draw_buffer = event == M_OPEN || event == M_CLOSE ? lcd_base_layer[0] : (u8 *)hidden;           /* the next screen draws where it can be seen */
    if (still)
        prop_values[P_FRAME] = frame & ~255;            /* a step every 3.4 s, so that its picture is not wrong if it is needed */
    h.busy = 1;
    r = ui_main_screen(id, value);
    h.busy = 0;
    if (still)
        prop_values[P_FRAME] = frame;
    if (event == M_CLOSE)
        return r;
    if (lcd_draw_buffer != (u8 *)hidden) {              /* it has begun a new picture. lcd_clear always takes the visible one */
        copy(hidden, (u32 *)lcd_base_layer);
        area(0, 0, 128, 128, 0);                        /* or it can be seen until HALO is ready, 0.3 s if the card is asked meanwhile */
        lcd_draw_buffer = (u8 *)hidden;
        h.asked = 1;
        h.fresh = h.on;
        h.todo = 0;
    }
    return r;
}

static void show_original(void)
{
    short r[4] = { 0, 81, 0, 81 };
    lcd_fill_rect(r, 0);
    if (lcd_draw_buffer == (u8 *)hidden)                /* the mark for FREE WHEEL sets the pointer back. A message that comes right after it stands in the visible picture already */
        copy((u32 *)lcd_base_layer, hidden);
    h.asked = 0;
    lcd_update();
}

/* in place of lcd_update: from inside of the original, or because PLEASE WAIT has been drawn. Then nothing else happens for a while */
void halo_update(void)
{
    h.asked = 1;
    if (h.busy)
        return;
    h.on = 0;
    show_original();
}

void halo_pass(void)
{
    int medium = prop_get(P_MEDIUM), on;
    if (ui_main_message)
        on = ui_main_message < 8 && nothing[ui_main_message];
    else
        on = ui_main_ready == 1 && ui_main_state && (medium == 0 || medium == 1);
    on = on && !ui_main_wait_shown;
    if (on != h.on) {
        h.on = h.fresh = on;
        h.todo = 0;
        h.asked = 1;
        h.due = main_get_ticks();
    }
    if (!on) {
        if (h.asked)
            show_original();
        return;
    }
    h.asked = 0;
    if (!h.todo) {
        if (!reached(h.due))
            return;
        compare();
    }
    if (h.todo)
        paint();
}
