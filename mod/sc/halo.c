/* SC processor: the main screens. HALO: a large time, artist and title above it, and the song as a ring around everything. LABEL, STICKER, LOW HORIZON and SKYLINE show the same
   in other places, with larger names that run if they are too long. All were chosen by the owner from mockups, see docs/backlog.md, F52 and F53.

   The original main screen goes on running, because it also looks after keys, media and messages, but it draws into a hidden picture: all its drawing goes through the pointer
   lcd_draw_buffer. While one of these screens is to be seen, the position in the song nearly stands still for it, or it would draw its time box again and again for nobody. As long as it has
   something else to say, like TRACK ERROR, its own picture is shown instead. Only if there is nothing to play, like NO SD CARD, they say it themselves.

   Everything is drawn here, dot by dot, and only what has changed. The display is slow and one picture costs 20 ms of the processor, whatever has changed in it, so there are about
   five pictures in a second, and nine while a name runs. */
#include "mainscreen.h"
#include "halo_dots.h"

#define PERIOD 90                                       /* 0.18 s between two pictures */
#define STEP 50                                         /* 0.1 s while a name runs: one dot further in every picture. Faster text leaves a trail */
#define STILL 20                                        /* pictures until a name begins to run, 2 s */
#define BETWEEN 40                                      /* dots between its end and its next beginning */
#define PAGE 1000                                       /* HALO: 2 s for each part of a long name */
#define HALF 82                                         /* LOW HORIZON: the song goes from -82 to 82 of 256 steps of a turn, 0 = at the top, */
#define GROUND 83                                       /* and this row is the horizon */
#define ending_song (30 * 75)                           /* the last 30 seconds */
#define h s.halo

extern u8 *lcd_draw_buffer;                             /* where the functions of the original draw */
extern u8 ui_main_message;                              /* what the original shows in place of the time, 0 = nothing */
extern u8 ui_main_blank;                                /* 1 = no digits at the moment. Changes every 0.3 s while the player is not ready */
extern u8 ui_main_state;                                /* 0 = stopped: the original shows how many songs there are */
static u32 hidden[0x1000] __attribute__((section(".bss.large")));
static u8 strip[18][128] __attribute__((section(".bss.large")));               /* a name that runs, before it is cut off. Row 0 and the last one stay empty */
static u16 ring_dots[RING_END] __attribute__((section(".bss.large")));         /* one eighth of a turn, see make_ring. Zero after power-on */
static const char *const nothing[8] = { [2] = "NO DISC", "NO CD AUDIO TRACK", "NO SD CARD", "NO SD AUDIO TRACK", 0, "PLEASE WAIT" };    /* by ui_main_message */

/* what is to be drawn */
enum { H_NAMES = 1, H_TIME = 2, H_FRAMES = 4, H_VALUES = 8, H_BOXES = 0x10, H_BANK = 0x20, H_RING = 0x40, H_MARK = 0x80, H_EVERYTHING = 0xFF, H_CLEAR = 0x100, H_ROLL = 0x200 };
#define H_LITTLE (H_FRAMES | H_MARK)

/* Where the parts of a screen are. artist, title, alone: first row of the two names, and of a title without an artist; top, end: the rows that are cleared for them and the number.
   number: row of the song number, 0 = along the upper edge. rule: first row of the song as a straight bar, 0 = a ring. time, values, boxes, bank: how many rows lower than on HALO,
   but time is its first row on LABEL and STICKER. See docs/modifying.md, "The other four main screens" */
static const struct face { u8 top, end, artist, title, alone, number, rule; signed char time, values, boxes, bank; } faces[FACES] = {
    [F_LABEL] = { 7, 50, 23, 36, 29, 0, 61, 73, 12, 14, 0 }, [F_STICKER] = { 7, 47, 21, 33, 27, 0, 79, 88, 0, 17, 0 },
    [F_LOW] = { 20, 55, 30, 41, 35, 21, 0, 5, 0, 11, 10 }, [F_SKYLINE] = { 80, 116, 81, 93, 87, 109, 72, -14, -50, -70, -89 } };
#define ROWS (&faces[h.face])
#define SMALL (h.face == F_LABEL || h.face == F_STICKER)    /* time, CD or SD and the cue bank share one row */

/* ---- the loops, from internal RAM */

FAST static void fill(u8 *p, int w, int rows, u32 v)            /* v = 0 or 1 */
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

FAST static void copy(u32 *to, const u32 *from, u32 *end)
{
    while (to < end)
        *to++ = *from++;
}

/* a letter: width, number of rows, rows. Only its own dots are touched */
FAST static void letter(u8 *p, const u8 *g, int v)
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
FAST static void ring(const u16 *p, const u16 *end, u32 start, u32 count, u32 in, u32 out)
{
    u8 *lower = &lcd_base_layer[64][64], *upper = lower - 128;
    for (; p < end; p++) {
        u32 e = *p, j = (e >> 11) + 33, i = e >> 5 & 63, a = (e & 31) - start, b = 63 - (e & 31) - start, v;
        u32 down = j << 7, side = i << 7;
        if (i == j)                                     /* a dot on the diagonal is drawn twice: both times as the later one */
            a++;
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

static const u8 *sign(const struct letters *f, char c)  /* one that is missing in the large letters is taken from the small ones */
{
    const u8 *g = glyph(f, c);
    return g ? g : glyph(&font_s, c);
}

static int advance(const struct letters *f, char c)     /* from one letter to the next */
{
    const u8 *g;
    if (c == ' ' || !f->at)
        return f->space;
    g = sign(f, c);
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

/* a letter twice as large, at most 8 dots wide */
static void twice(int x, int y, const u8 *g, int v)
{
    int w = *g++, n = *g++, i;
    u8 large[4] = { 2 * w, 1 };
    for (i = 0; i < 2 * n; i++) {
        u32 dots = g[i / 2], k, wide = 0;
        for (k = 0; k < 8; k++)
            wide |= (dots >> k & 1) * 3 << 2 * k;
        large[2] = wide >> 8;
        large[3] = wide;
        letter(&lcd_base_layer[y + i][x], large, v);
    }
}

/* the time from ten minutes on: digits of the title, twice as large, 14 dots for each */
static void put_large(int x, int y, const char *t, int v)
{
    for (; *t; t++) {
        const u8 *g = glyph(&font_m, *t);
        int w = *g;
        if (*t != ':')
            x += 7 - w;
        twice(x, y, g, v);
        x += *t == ':' ? 2 * w + 2 : 9 + w;
    }
}

static void put_middle(const struct letters *f, int y, const char *t) { put(f, 64 - (width(f, t) + 1) / 2, y, t, 1, 0); }
static void area(int x, int y, int w, int rows, int v) { fill(&lcd_base_layer[y][x], w, rows, v); }
static int least(int a, int b) { return a < b ? a : b; }

static int half(int y)                                  /* of the row y, as far as it belongs to the text */
{
    int n = y < 64 ? 63 - y : y - 64;
    return h.face == F_HALO || (h.face == F_LOW && y < GROUND) ? chord[n] : chord_free[n];        /* inside of the ring, or up to the path of the platter mark */
}


static void rows(int y, int end, int v)                 /* without touching the ring */
{
    for (; y <= end; y++)
        area(64 - half(y), y, 2 * half(y), 1, v);
}

static int digits(int v) { return v > 999 ? 4 : v > 99 ? 3 : 2; }

/* ---- the rows of the text */

/* along the upper edge, 52.5 dots from the middle. The letters stay upright, because turned ones could not be read with so few dots */
static void arch(const char *t)
{
    int x = 64 - (width(&font_s, t) + 1) / 2;
    for (; *t; x += advance(&font_s, *t++)) {
        const u8 *g = glyph(&font_s, *t);
        int d = 2 * x + *g - 127, r = 105;              /* in half dots */
        while (r * r + d * d > 105 * 105)
            r--;
        letter(&lcd_base_layer[(121 - r) >> 1][x], g, 1);
    }
}

/* Song number: 02/07, but 7/123. Up to 9999/9999: the number of all songs, or both, get smaller if there is no room */
static void draw_number(int y)
{
    char now[12], all[6] = "/", *end, *p = all;
    const struct letters *f = &font_s, *g = &font_s;
    int n = h.shown[V_NUMBER], total = h.shown[V_TOTAL], lower = 0;
    if (n <= 0 || total <= 0 || total > 9999 || n > total)
        return;
    end = number(now, n, n < 10 && total > 99 ? 1 : digits(n));
    number(all + 1, total, digits(total));
    if (SMALL || h.face == F_LOW) {
        while ((*end++ = *p++))
            ;
        if (SMALL)
            arch(now);
        else
            put_middle(&font_t, y, now);
        return;
    }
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

/* Names on HALO. A long one is broken into lines, and if they are too many, into parts that take turns */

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

static int space_for(int y, int cap) { return 2 * least(half(y), half(y + cap - 1)); }          /* letters with cap rows */

/* One name of the other screens in the rows from y on. rows: with the tails of the letters; the capitals have cap rows. If it is too long it runs to the left, its beginning follows
   behind its end, and it is cut off at the round edge, row by row */
static void roll(const struct letters *f, const char *t, int y, int cap, int rows)
{
    int w = width(f, t), room = space_for(y, cap), x = 64 - (w + 1) / 2, turns = 1, i;
    fill(strip[0], 128, 18, 0);
    if (w > room) {
        int gone = h.shown[V_PAGE] % (STILL + w + BETWEEN) - STILL;
        x = 64 - room / 2 - (gone > 0 ? gone : 0);
        turns = 2;
        h.parts = 1;
    }
    for (; turns--; x += w + BETWEEN) {                 /* only columns 7 to 120 are seen. What a letter has beyond them ends up in the columns 121 to 127 and 0 to 6 of the next row */
        const char *p = t;
        int at = x;
        for (; *p && at <= 120; at += advance(f, *p++)) {
            const u8 *g = sign(f, *p);
            if (g && at + *g > 7)
                letter(&strip[1][at], g, 1);
        }
    }
    for (i = 0; i < rows; i++) {
        int n = half(y + i), a = 64 - n, b = 64 + n;
        u8 *to = lcd_base_layer[y + i], *from = strip[1 + i];
        for (; a & 3; a++)
            to[a] = from[a];
        for (; b & 3; b--)
            to[b - 1] = from[b - 1];
        copy((u32 *)(to + a), (u32 *)(from + a), (u32 *)(to + b));
    }
}

static const char *artist_shown(void) { return s.layout && h.shown[V_NUMBER] >= 0 ? s.text[ARTIST] : ""; }

static const char *title_shown(char *track)             /* track: "TRACK ", with room for four digits */
{
    int n = h.shown[V_NUMBER];
    if (n < 0)
        return nothing[-n];
    if (s.layout)
        return s.text[TITLE];
    number(track + 6, n, digits(n));
    return track;
}

static void draw_large_names(void)
{
    char track[12] = "TRACK ";
    const char *artist = artist_shown(), *title = title_shown(track);
    const struct face *r = ROWS;
    const struct letters *f = &font_n;
    int y = *artist ? r->title : r->alone;
    h.parts = 0;
    if (h.shown[V_NUMBER] < 0 && width(f, title) > space_for(y, 14))      /* a message should not have to run */
        f = &font_m;
    if (*artist)
        roll(&font_m, artist, r->artist, 10, 12);
    roll(f, title, y, 14, 14);
}

static void draw_names(void)
{
    char track[12] = "TRACK ";
    int large, two = 0, y;
    const char *artist = artist_shown(), *title = title_shown(track), *p;
    if (h.face) {
        rows(ROWS->top, ROWS->end, 0);
        draw_number(ROWS->number);
        draw_large_names();
        return;
    }
    large = width(&font_m, title) <= 2 * half(*artist ? 39 : 35);
    y = *artist ? 42 : 37;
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

/* LABEL and STICKER: CD or SD, the cue bank below it, the time, 14 rows high, and REM and frames on its right */
static void draw_small_time(void)
{
    int y = ROWS->time, time = h.shown[V_SECONDS], what = h.shown[V_TIME], bank = h.shown[V_BANK], v = !(what & T_LIGHT), x, n;
    char t[8], b[4] = "AT", *p = number(t, time / 60, time < 600 ? 1 : 2);
    *p++ = ':';
    number(p, time % 60, 2);
    if (bank >> 1)
        number(b, bank >> 1, bank >> 1 > 9 ? 2 : 1);
    n = width(&font_t, b);
    rows(y - 1, y + 14, !v);
    x = 64 - (22 + n + 4 + 39 + 3 + 11) / 2;
    area(x, y - 1, 12, 9, v);
    put(&font_s, x + 1, y, what & T_CARD ? "SD" : "CD", !v, 0);
    x = put(&font_t, x, y + 9, "BANK", v, 0) + 2;
    if (bank & 1)
        area(x - 1, y + 8, n + 2, 7, v);
    put(&font_t, x, y + 9, b, v ^ (bank & 1), 0);
    x += n + 4;
    if (what & T_NOTHING)
        put(&font_d, x, y, "-:--", 1, 0);
    else if (!(what & T_BLANK))
        put(time < 600 ? &font_d : &font_m, x, time < 600 ? y : y + 2, t, v, time < 600 ? 11 : 7);
    x += 42;
    if (what & T_REMAIN)
        put(&font_t, x, y, "REM", v, 0);
    number(t, h.shown[V_FRAMES], 2);
    if (!(what & (T_BLANK | T_NOTHING)))
        put(&font_s, x, y + 7, t, v, 5);
}

static void draw_frames(void)
{
    char t[4];
    int y = ROWS->time;
    int v = !(h.shown[V_TIME] & T_LIGHT);
    area(COLUMN, y + 69, 11, 7, !v);
    number(t, h.shown[V_FRAMES], 2);
    if (!(h.shown[V_TIME] & (T_BLANK | T_NOTHING)))
        put(&font_s, COLUMN, y + 69, t, v, 5);
}

static void draw_time(void)
{
    int y = ROWS->time, time = h.shown[V_SECONDS], what = h.shown[V_TIME], v = !(what & T_LIGHT);
    char t[8], *p = number(t, time / 60, time < 600 ? 1 : 2);
    *p++ = ':';
    number(p, time % 60, 2);
    rows(y + 51, y + 76, !v);
    if (what & T_NOTHING)
        put(&font_l, 21, y + 52, "-:--", 1, 0);
    else if (what & T_BLANK)
        ;
    else if (time < 600)
        put(&font_l, 21, y + 52, t, v, 19);
    else
        put_large(21, y + 56, t, v);
    area(COLUMN, y + 52, 12, 9, v);
    put(&font_s, COLUMN + 1, y + 53, what & T_CARD ? "SD" : "CD", !v, 0);
    if (what & T_REMAIN)
        put(&font_t, COLUMN, y + 62, "REM", v, 0);
    draw_frames();
}

static void bpm_text(char *p)                            /* "" = not known */
{
    int v = h.shown[V_BPM], whole = v >> 1;
    if (!(v & 1))
        whole /= 100;
    *p = 0;
    if (whole < 37 || whole > 300)                      /* the limits of the original */
        return;
    p = number(p, whole, whole > 99 ? 3 : 2);
    if (!(v & 1)) {
        *p++ = '.';
        number(p, (v >> 1) % 100, 2);
    }
}

static void tempo_text(char *p)
{
    int d = h.shown[V_TEMPO] >> 1;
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
}

/* STICKER: whatever helps to choose what fits next, dark on a light plate, and the key twice as large */
static void draw_plate(void)
{
    char bpm[10], tempo[10], key[4], *p;
    int a, b, k, x;
    bpm_text(bpm);
    tempo_text(tempo);
    key_name(key);
    a = width(&font_m, bpm);
    b = width(&font_s, tempo);
    k = 2 * width(&font_s, key);
    x = a > b ? a : b;                                  /* the left half */
    rows(49, 68, 0);
    a = 64 - (x + (k ? k + 8 : 0) + 1) / 2;
    area(a - 5, 49, x + (k ? k + 8 : 0) + 10, 20, 1);
    put(&font_m, a + (x - width(&font_m, bpm)) / 2, 50, bpm, 0, 0);
    put(&font_s, a + (x - b) / 2, 61, tempo, 0, 0);
    if (k)
        area(a + x + 3, 49, 1, 20, 0);
    for (a += x + 8, p = key; *p; a += 2 * advance(&font_s, *p++))
        twice(a, 52, glyph(&font_s, *p), 0);
}

/* LOW HORIZON: BPM in larger letters. If all three are too wide for the round display, the tempo gets smaller, then BPM */
static void draw_facts(void)
{
    char bpm[10], tempo[10], key[4];
    const struct letters *f = &font_m, *g = &font_s;
    int k, w, x;
    bpm_text(bpm);
    tempo_text(tempo);
    key_name(key);
    k = *key ? width(&font_s, key) + 9 : 2;
    for (;;) {
        w = width(f, bpm) + 5 + k + width(g, tempo);
        if (w <= 90 || f == &font_s)
            break;
        f = g == &font_t ? &font_s : f;
        g = &font_t;
    }
    rows(87, 96, 0);
    x = 64 - (w + 1) / 2;
    put(f, x, f == &font_m ? 87 : 89, bpm, 1, 0);
    x += width(f, bpm) + 5;
    if (*key) {
        area(x, 88, k - 5, 9, 1);
        put(&font_s, x + 2, 89, key, 0, 0);
    }
    put(g, x + k, g == &font_s ? 89 : 90, tempo, 1, 0);
}

static void draw_values(void)                           /* BPM on the left, tempo on the right, the key between them */
{
    char t[10], *p, key[4];
    int x = 23, end = 105, w, k, y = ROWS->values;
    const struct letters *f = &font_s;
    rows(y + 78, y + 86, 0);
    bpm_text(t);
    if (*t)
        x = put(&font_s, x, y + 79, t, 1, 5) - 1;
    key_name(key);
    k = *key ? width(&font_s, key) + 2 : 0;
    tempo_text(t);
    for (w = 0, p = t; *p; p++)
        w += *p >= '0' && *p <= '9' ? 6 : advance(f, *p);
    if (k && end - w + 1 - x < k + 2) {                 /* a long key, such as Ebm */
        f = &font_t;
        w = width(f, t) + 1;
    }
    end -= w - 1;
    put(f, end, y + (f == &font_s ? 79 : 80), t, 1, f == &font_s ? 5 : 0);
    if (k) {
        x += (end - x - k) / 2;
        area(x, y + 78, k, 9, 1);
        put(&font_s, x + 1, y + 79, key, 0, 0);
    }
}

static void draw_boxes(void)                            /* REC and AUTO CUE: filled while they are on */
{
    static const char *const t[2] = { "REC", "AUTO" };
    int x = 43, y = ROWS->boxes, i;                     /* 18 and 22 dots wide, 2 between them */
    rows(y + 88, y + 96, 0);
    for (i = 0; i < 2; i++) {
        int w = width(&font_t, t[i]) + 4, on = h.shown[V_BOXES] >> i & 1;
        area(x, y + 88, w, 9, 1);
        if (!on)
            area(x + 1, y + 89, w - 2, 7, 0);
        put(&font_t, x + 2, y + 90, t[i], !on, 0);
        x += w + 2;
    }
}

static void draw_bank(void)                             /* on a light plate if a cue point is stored there. AT = CUE goes to the auto cue point */
{
    int v = h.shown[V_BANK], used = v & 1, x, y = ROWS->bank;
    char t[4] = "AT";
    if (v >> 1)
        number(t, v >> 1, v >> 1 > 9 ? 2 : 1);
    area(43, y + 98, 42, 9, 0);
    x = put(&font_s, 64 - (width(&font_s, "BANK") + 4 + width(&font_s, t) + 1) / 2, y + 99, "BANK", 1, 0) + 3;
    if (used)
        area(x - 1, y + 98, width(&font_s, t) + 2, 9, 1);
    put(&font_s, x, y + 99, t, !used, 0);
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
    if (h.face == F_LOW && y >= GROUND)                 /* nothing of a cue pad is seen below the horizon */
        return;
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
    int v = h.shown[V_PADS + i], angle = (v - (h.face == F_LOW ? HALF : 0)) & 255, large = v >> 8, f = angle & 63, quarter = angle >> 6, x, y, k;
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
    int place = h.shown[V_PLACE], loop = h.shown[V_LOOP], i, low = h.face == F_LOW, first = low ? -HALF : 0, all = low ? 2 * HALF : 256;
    for (i = 0; i < (low ? GROUND : 128); i++)
        span(0, 127, i, 0);
    ring(d + RING_LINE, d + RING_BAR, first, all, 1, 2);        /* a thin line for what has been played, */
    if (place >= 0) {                                   /* otherwise there is no song, or its length is not known */
        place += first;
        ring(d + RING_BAR, d + RING_MARK, place, first + all - place, 1, 2);    /* the whole width for what is left, */
        ring(d + RING_LINE, d + RING_MARK, place - 3, 7, 0, 2);         /* and a bar across it at the place in the song */
        ring(d + RING_LINE, d + RING_MARK, place - 1, 3, 1, 2);
    }
    for (i = 0; i < 4; i++)
        draw_pad(i);
    if (loop >= 0)                                      /* last, or a cue pad would hide a short loop */
        ring(d + RING_LOOP, d + RING_LINE, first + (loop & 255), (loop >> 8) + 1, 1, 2);
    if (low) {                                          /* the ring reaches below the horizon. BPM, key and tempo stand there and are drawn again */
        rows(GROUND + 1, 96, 0);
        rows(GROUND, GROUND, 1);
        h.todo |= H_VALUES;
    }
}

/* LABEL, STICKER and SKYLINE: the song as a straight bar. The cue pads stand on it, the loop lies below it. On LABEL it runs through the hole for the spindle, which is its middle */
static int column(int p)                                /* of 256 places in the song */
{
    return h.face == F_LABEL ? p < 128 ? 9 + (p * 47 >> 7) : 72 + ((p - 128) * 47 >> 7) : h.face == F_STICKER ? 11 + (p * 106 >> 8) : 9 + (p * 110 >> 8);
}

static void draw_rule(void)
{
    static const u8 hole[22] = { 10, 10, 0x1E, 0, 0x3F, 0, 0x7F, 0x80, 0xE1, 0xC0, 0xE1, 0xC0, 0xE1, 0xC0, 0xE1, 0xC0, 0x7F, 0x80, 0x3F, 0, 0x1E, 0 };
    int y = ROWS->rule, place = h.shown[V_PLACE], loop = h.shown[V_LOOP], first = column(0), end = column(255) + 1, x, i;
    char t[2] = "1";
    area(6, y - 9, 116, 17, 0);                         /* a pad that is pressed at the beginning of the song reaches into the path of the platter mark, which is drawn again */
    area(first, y + 2, end - first, 1, 1);              /* a thin line for what has been played, the whole width for what is left */
    if (place >= 0) {
        x = column(place);
        area(x, y, end - x, 5, 1);
    }
    if (h.face == F_LABEL) {
        area(56, y, 16, 5, 0);
        letter(&lcd_base_layer[y - 2][59], hole, 1);
    }
    if (place >= 0) {
        area(x - 2, y - 1, 5, 7, 0);
        area(x - 1, y - 1, 3, 7, 1);
    }
    for (i = 0; i < 4; i++, t[0]++) {
        int v = h.shown[V_PADS + i], large = v >> 8;
        if (v < 0)
            continue;
        x = column(v & 255);
        area(x, y - 2, 1, 3, 1);
        area(x - 2 - large, y - 9 + !large, 5 + 2 * large, 5 + 2 * large, large);      /* so the later one of two that are close together can be read */
        put(&font_t, x + 1 - (width(&font_t, t) + 1) / 2, y - 8, t, !large, 0);
    }
    if (loop >= 0) {
        x = column(loop & 255);
        i = column((loop & 255) + (loop >> 8)) - x + 1;
        area(x, y + 6, i < 3 ? 3 : i, 2, 1);
    }
}

static void draw_mark(void) { ring(ring_dots + RING_MARK, ring_dots + RING_END, h.shown[V_MARK] - 11, h.shown[V_MARK] < 0 ? 0 : 23, 1, 0); }

/* ---- what is there to show? */

static void look(int *now)
{
    int card = s.layout, none = ui_main_message, frame = prop_get(P_FRAME), length = prop_get(P_LENGTH), left, time, i, v, in, out, steps = h.face == F_LOW ? 2 * HALF : 256;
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
        follow_row();
    else {
        s.bpm = prop_get(P_BPM) << 1 | 1;
        s.key = 0;
    }
    now[V_BPM] = s.bpm;
    now[V_KEY] = s.key;
    now[V_TEMPO] = (tempo() - NORMAL) * 2 | (prop_get(P_RANGE) == 0);
    v = (prop_get(P_AUTO_CUE) == 1) << 1;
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
    now[V_PAGE] = !h.parts ? 0 : h.face ? h.shown[V_PAGE] + 1 : (int)((main_get_ticks() - h.since) / PAGE);

    now[V_PLACE] = !length ? -1 : frame >= length ? steps - 1 : (int)((u32)frame * steps / length);
    now[V_MARK] = none ? -1 : frame % 135 * 256 / 135;  /* once around in 1.8 s, as a record at 33 1/3 */
    for (i = 0; i < 4; i++) {
        v = length ? point(P_PADS + 3 * i, steps) : -1;
        if (v >= 0 && steps < 256)                      /* not below the horizon */
            v = v < 3 ? 3 : least(v, steps - 4);
        now[V_PADS + i] = v >= 0 && h.pressed == i + 1 && !reached(h.until) ? v | 256 : v;
    }
    in = point(P_LOOP_IN, steps);
    out = point(P_LOOP_OUT, steps);
    if (in > steps - 3)                                 /* a very short one is made a little longer */
        in = steps - 3;
    now[V_LOOP] = !length || in < 0 || out < in ? -1 : (out - in < 2 ? 2 : out - in) << 8 | in;
}

static void compare(void)
{
    static const u16 draws[VALUES] = { [V_NUMBER] = H_NAMES, [V_TOTAL] = H_NAMES, [V_SECONDS] = H_TIME, [V_FRAMES] = H_FRAMES, [V_TIME] = H_TIME, [V_BPM] = H_VALUES, [V_KEY] = H_VALUES,
        [V_TEMPO] = H_VALUES, [V_BOXES] = H_BOXES, [V_BANK] = H_BANK, [V_PAGE] = H_NAMES, [V_PLACE] = H_RING, [V_LOOP] = H_RING, [V_PADS] = H_RING, H_RING, H_RING, H_RING, [V_MARK] = H_MARK };
    int now[VALUES], i;
    look(now);
    if (s.names) {
        h.since = main_get_ticks();
        now[V_PAGE] = 0;
        h.todo |= H_NAMES;
    }
    s.names = 0;
    for (i = 0; i < VALUES; i++)
        if (now[i] != h.shown[i]) {
            h.shown[i] = now[i];
            h.todo |= i == V_PAGE && h.face ? H_ROLL : draws[i];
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
        if (ROWS->rule)
            draw_rule();
        else
            draw_ring();
        h.todo &= ~H_RING;
        h.todo |= H_MARK;
        if (h.todo & ~H_LITTLE)
            return;
    }
    if (h.todo & H_NAMES) {
        draw_names();
        h.todo &= ~(H_NAMES | H_ROLL);
        if (h.todo & ~H_LITTLE)
            return;
    }
    if (h.todo & H_ROLL)
        draw_large_names();
    if (SMALL && h.todo & (H_TIME | H_FRAMES | H_BANK)) {
        draw_small_time();
        h.todo &= ~(H_TIME | H_FRAMES | H_BANK);
    }
    if (h.todo & H_TIME)
        draw_time();
    else if (h.todo & H_FRAMES)
        draw_frames();
    if (h.todo & H_VALUES) {
        if (h.face == F_STICKER)
            draw_plate();
        else if (h.face == F_LOW)
            draw_facts();
        else
            draw_values();
    }
    if (h.todo & H_BOXES)
        draw_boxes();
    if (h.todo & H_BANK)
        draw_bank();
    if (h.todo & H_MARK)
        draw_mark();
    h.todo = 0;
    h.due = main_get_ticks() + (h.parts && h.face ? STEP : PERIOD);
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
        copy(hidden, (u32 *)lcd_base_layer, hidden + 0x1000);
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
        copy((u32 *)lcd_base_layer, hidden, (u32 *)lcd_base_layer + 0x1000);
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
