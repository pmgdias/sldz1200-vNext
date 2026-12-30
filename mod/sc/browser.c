/* SC processor: the song browser. EXECUTE on the main screen opens a list of all songs on the card, and one of them can be loaded. If the songs lie in several
   folders, the key "back" leads from there to a list of the folders, and "load" opens one of them.

   It is number 15 in the original table of screens, an empty screen that the original never opens (see ../hooks.py). mainscreen.c opens it. Everything runs in
   the main task and must not wait. The code lies in flash. Its variables use the buffer of a screenshot function that nothing in the original program can
   reach; the main screen uses the same buffer while it is open. */
#include "ui.h"

#define TIMEOUT 156                                     /* 15 s; unit 96 ms */
#define TICK 3
#define WIDTH SMALL_WIDTH
#define NAMES 46

struct name { short track; char text[33]; };            /* track -1 = empty; from FOLDER on: lines of the list of folders */
struct state {
    u8 ask, angle, repeats, figures;                    /* figures: the measurement page is shown instead of the list */
    short selected, count, current, shift;              /* selected: a song, or in the list of folders a line. count = lines of the list */
    int seconds;                                        /* remaining time on the display */
    u8 left[128], right[128];                           /* first and last dot of every row that is inside the round window and clear of the key legend */
    struct name names[NAMES];
    short first;                                        /* song in the first line: 0, or the first one of a folder */
    short folders;                                      /* on the card; 0 = the list of folders is not offered */
    short folder;                                       /* that is open, by its line: 0 = all songs */
    short here;                                         /* line of the folder with the song that is loaded */
    u8 choosing;                                        /* the list of folders is shown */
    short total;                                        /* songs on the card */
    u8 page;                                            /* a question or message about the cue points (points.c) is shown instead of the list */
};
extern struct state lcd_bmp_file;                       /* 2110 bytes */
#define FOLDER 0x4000                                   /* line n of the list of folders. Line 0 = all songs, line n = folder n - 1 of MD */
int media_command(void *request);                       /* question to MD, 0 = answered */
extern u32 media_selected;
#define s lcd_bmp_file
_Static_assert(sizeof(struct state) <= FREE, "the variables do not fit into the buffer");

/* Characters 20 to 5F and 7B to 7E: seven rows of four dots each, top row in the highest digit */
static const u32 font[] = {
    0x0000000, 0x4444040, 0xaa00000, 0x5f5f500, 0x4ec6e40, 0x9124890, 0x4a4ba50, 0x4400000, 0x2444420, 0x4222240, 0x0a4e4a0, 0x044e440, 0x0000448, 0x000e000, 0x0000660, 0x1124480,
    0x6999960, 0x4c444e0, 0x69124f0, 0xf261960, 0x26af220, 0xf8e1960, 0x68e9960, 0xf122440, 0x6969960, 0x6997160, 0x0660660, 0x0440448, 0x0248420, 0x00f0f00, 0x0842480, 0x6912040,
    0x69bb860, 0x699f990, 0xe9e99e0, 0x6988960, 0xe9999e0, 0xf8e88f0, 0xf8e8880, 0x698b970, 0x99f9990, 0xe4444e0, 0x3111960, 0x9acca90, 0x88888f0, 0x9ff9990, 0x9ddbb90, 0x6999960,
    0xe99e880, 0x6999961, 0xe99ea90, 0x6942960, 0xe444440, 0x9999960, 0x9999660, 0x999ff90, 0x9966990, 0xaaa4440, 0xf1248f0, 0x6444460, 0x8842210, 0x6222260, 0x4a00000, 0x00000f0,
    0x24c4420, 0x4444440, 0x8464480, 0x05a0000,
};

u32 small_glyph(char c)
{
    int i = c >= '{' ? c - '{' + 64 : c - ' ';
    return i >= 0 && i < 68 ? font[i] : font[31];
}

static int length(const char *t) { int n = 0; while (t[n]) n++; return n; }
static int root(int v) { int r = 0; while ((r + 1) * (r + 1) <= v) r++; return r; }
static int least(int a, int b) { return a < b ? a : b; }

/* ---- small text in the picture; the area must have been filled before, which also reserves the picture */

static void small(int x, int y, const char *t, int n, int value)
{
    int i, j;
    for (; n-- > 0 && *t; t++, x += WIDTH) {
        u32 g = small_glyph(*t);
        for (j = 0; j < 7; j++)
            for (i = 0; i < 4; i++)
                if (g >> (27 - 4 * j - i) & 1 && x + i >= 0 && x + i < 128)
                    lcd_base_layer[y + j][x + i] = value;
    }
}

static void clear(int x0, int y0, int x1, int y1)
{
    short r[4] = { x0, y0, x1, y1 };
    lcd_fill_rect(r, 0);
}

/* number of characters that fit between the rows y and y + height - 1; *x = where the first one goes so that all together are centred */
static int room(int y, int height, int width, int *x)
{
    int i, l = 0, r = 127, n;
    for (i = y; i < y + height; i++) {
        if (s.left[i] > l)
            l = s.left[i];
        if (s.right[i] < r)
            r = s.right[i];
    }
    if (s.angle == 3)                                   /* a little distance to the legend */
        l += 3;
    if (s.angle == 1)
        r -= 2;
    n = (r - l + 1) / width;
    *x = l + (r - l + 1 - n * width) / 2;
    return n;
}

static void centred(int y, const char *t)
{
    int x, n = room(y, 7, WIDTH, &x), k = least(length(t), n);
    small(x + (n - k) * WIDTH / 2, y, t, k, 1);
}

/* ---- the round window and the key legend */

/* Which dots of a row can be used. The window is taken as a circle with a radius of 61 dots. The legend lies between the radii 48 and 61, up to 47 degrees to both
   sides of the direction of the keys, which is below, right, above or left for the four display angles. It only matters here if it is at the side. With YES and NO
   it is shorter and, at the side, reaches further in, because the words lie across it. */
static int inner(void) { return s.ask && (s.angle & 1) ? 44 : 48; }

static void measure(void)
{
    int y, in = inner() - 1;
    for (y = 0; y < 128; y++) {
        int dy = y < 64 ? 63 - y : y - 64, w = dy < 61 ? root(61 * 61 - dy * dy) : 0, side = w;
        if (dy <= 35)
            side = root(in * in - dy * dy);
        else if (dy <= 46)
            side = least(w, dy * 9 / 10 - 2);
        s.left[y] = 64 - (s.angle == 3 ? side : w);
        s.right[y] = 63 + (s.angle == 1 ? side : w);
    }
}

/* one dot of a sign in the legend; x, y = distance from its middle as the user sees it, (column, row) = middle in the overlay */
static void sign_dot(int column, int row, int x, int y)
{
    int c = x, r = y;
    if (s.angle == 1)
        c = -y, r = x;
    else if (s.angle == 2)
        c = -x, r = -y;
    else if (s.angle == 3)
        c = y, r = -x;
    c += column;
    r += row;
    if (r >= 0 && r < 32 && c >= 0 && c < 128)
        lcd_overlay_layer[r][c] = 0x0F;
}

static void legend(void)
{
    static const u8 signs[4][7] = { { 8, 24, 56, 127, 56, 24, 8 }, { 0, 8, 28, 62, 127, 0, 0 }, { 0, 127, 62, 28, 8, 0, 0 }, { 8, 12, 14, 127, 14, 12, 8 } };  /* back up down load; bit 6 = left */
    const u8 (*sign)[7] = s.figures ? figures_signs : signs;
    static const u8 places[4][2] = { { 33, 12 }, { 53, 20 }, { 74, 20 }, { 94, 12 } };
    int x, y, i, k, in = 2 * inner();

    for (y = 0; y < 32; y++)
        for (x = 0; x < 128; x++) {                     /* distances from the middle in half dots */
            int dx = x < 64 ? 127 - 2 * x : 2 * x - 127, dy = 2 * y + 65, d = dx * dx + dy * dy, gap;
            if (d < in * in || d > 122 * 122 || dx * 256 > dy * (s.ask ? 173 : 274))
                continue;
            gap = dx < 2;
            if (!s.ask) {                               /* 23.5 degrees */
                int e = dx * 235 - dy * 102;
                gap |= e > -300 && e < 300;
            }
            lcd_overlay_layer[y][x] = gap ? 0x0F : 1;
        }
    if (!s.ask) {
        for (k = 0; k < 4; k++)
            for (i = 0; i < 49; i++)
                if (sign[k][i / 7] >> (6 - i % 7) & 1)
                    sign_dot(places[k][0], places[k][1], i % 7 - 3, i / 7 - 3);
        return;
    }
    for (k = 0; k < 2; k++) {
        const char *t = k ? "NO" : "YES";
        int w = length(t) * WIDTH - 1;
        for (x = 0; x < w; x++)
            for (y = 0; y < 6; y++)
                if (x % WIDTH < 4 && small_glyph(t[x / WIDTH]) >> (27 - 4 * y - x % WIDTH) & 1)
                    sign_dot(k ? 79 : 48, s.angle & 1 ? 18 : 19, x - w / 2, y - 3);
    }
}

/* ---- names */

static struct name *find(int track)
{
    struct name *n = &s.names[track < 0 ? 0 : track % NAMES];
    return track >= 0 && n->track == track ? n : 0;
}

static char *number(char *to, int v, int digits)
{
    int d = digits;
    while (d--)
        to[d] = '0' + v % 10, v /= 10;
    to[digits] = 0;
    return to + digits;
}

static char *short_number(char *to, int v) { return number(to, v, v > 999 ? 4 : v > 99 ? 3 : v > 9 ? 2 : 1); }

static char *copy(char *to, const char *from) { while ((*to = *from++)) to++; return to; }

/* MD knows the folders of the card (../src/commands.c): 6 = numbers of folder n, 7 = numbers of the folder with song n, 8 = name of folder n,
   9 = where the first letter changes: forward, in this folder only, folders instead of songs */
enum { BY_NUMBER = 6, BY_SONG, NAME, LETTER, NEXT = 0x100, INSIDE = 0x200, FOLDERS = 0x400 };
static int ask_folder(int part, int n, void *answer)     /* n: a folder, or a song as album and track */
{
    struct { u32 code, track; void *text; u32 part, result; } request = { 0x0A, media_selected + n, answer, part, 0 };
    return media_command(&request) == 0;
}

/* line, first song and number of songs of a folder. Returns the number of folders, 0 = MD does not know any */
static int folder(int part, int n, int *line, int *first, int *count)
{
    u8 a[36];
    a[0] = 0;
    if (!ask_folder(part, part == BY_SONG ? word_of(n) : n, a) || a[0] != 'F' || a[1] != 1)
        return 0;
    *line = (a[4] | a[5] << 8) + 1;
    *first = a[6] | a[7] << 8;
    *count = a[8] | a[9] << 8;
    return a[2] | a[3] << 8;
}

/* Asks MD for one name. Never more than one in a pass of the main loop: a few milliseconds, but the keys and the platter wait for it */
static void fetch(int track)
{
    struct name *n = &s.names[track % NAMES];
    char text[36];
    int i, c;
    text[0] = 0;
    if (track == FOLDER)
        copy(text, "ALL SONGS");
    else if (track > FOLDER)
        ask_folder(NAME, track - FOLDER - 1, text);
    else
        media_get_track_title(track / BLOCK, track % BLOCK, text);
    text[32] = 0;
    for (i = 0; i < 32 && (c = (u8)text[i]); i++)
        n->text[i] = c >= 'a' && c <= 'z' ? c - 32 : c < ' ' || c > '~' ? '_' : c;
    n->text[i] = 0;
    if (i == 0)                                         /* no name or no answer. Is not asked again, because MD may need seconds to be silent */
        number(copy(n->text, track >= FOLDER ? "FOLDER " : "TRACK "), track >= FOLDER ? track - FOLDER : track + 1, track - FOLDER > 999 || (track < FOLDER && track > 998) ? 4 : 3);
    n->track = track;
}

/* ---- the list. Rows from the middle outwards; if the legend is above, everything is mirrored except the order of the names */

static const u8 rows[7] = { 26, 35, 44, 55, 66, 75, 84 };
/* the entry i lines below the selected one: number for find and fetch, -1 = the list ends before */
static int entry(int i)
{
    int line = s.selected + i - s.first;
    return line < 0 || line >= s.count ? -1 : s.choosing ? FOLDER + line : s.first + line;
}

static int turned(int y, int height) { return s.angle == 2 ? 128 - y - height : y; }
static int row_of(int i) { return s.angle == 2 ? turned(rows[6 - i], 7) : rows[i]; }

static void draw_name(int i)
{
    int track = entry(i - 3), y = row_of(i), x, n, k;
    struct name *e;
    char line[36];

    if (i == 3) {
        clear(0, y - 2, 127, y + 8);
        for (k = y - 2; k <= y + 8; k++)
            for (x = s.angle == 3 ? s.left[k] : 0; x <= (s.angle == 1 ? s.right[k] : 127); x++)
                lcd_base_layer[k][x] = 1;
    } else
        clear(0, y, 127, y + 6);
    if (track < 0)
        return;
    e = find(track);
    k = 0;
    if (track == (s.choosing ? FOLDER + s.here : s.current))
        line[k++] = '>';
    copy(line + k, e ? e->text : "...");
    n = room(y, 7, WIDTH, &x);
    k = 0;
    if (i == 3 && length(line) > n) {                   /* runs sideways: waits at both ends */
        int d = length(line) - n;
        if (s.shift >= d + 8)
            s.shift = 0;
        k = s.shift < 4 ? 0 : least(s.shift - 4, d);
    }
    small(x, y, line + k, n, i != 3);
}

static void draw_time(int y)
{
    char line[8];
    clear(40, y, 87, y + 6);
    number(line + 1, s.seconds / 60, 2);
    number(line + 4, s.seconds % 60, 2);
    line[0] = '-';
    line[3] = ':';
    centred(y, line);
}

static int time_row(void) { return s.ask ? s.angle == 2 ? 100 : 6 : turned(6, 7); }

static int remaining(void)
{
    int t = (prop_get(P_LENGTH) - prop_get(P_FRAME)) / 75;
    return t < 0 ? 0 : least(t, 99 * 60 + 59);
}

/* what changes when the selection moves. The rest stays, because main loop and keys wait for the drawing */
static void draw_names(void)
{
    char line[12], *p;
    int i, y = turned(97, 7);
    for (i = 0; i < 7; i++)
        draw_name(i);
    p = short_number(line, s.selected - s.first + 1);
    *p++ = '/';
    short_number(p, s.count);
    clear(40, y, 87, y + 6);
    centred(y, line);
    lcd_update();
}

static void draw_head(const char *title)
{
    int i, y;
    lcd_clear();
    legend();
    centred(turned(15, 7), title);
    y = turned(23, 1);
    for (i = s.left[y] > 21 ? s.left[y] + 3 : 24; i < 104 && i < s.right[y] - 2; i++)
        lcd_base_layer[y][i] = 1;
}

static void draw_list(void)
{
    if (!s.choosing && s.folder && !find(FOLDER + s.folder))        /* MD is asked before the picture is reserved */
        fetch(FOLDER + s.folder);
    draw_head(s.choosing ? "FOLDERS" : s.folder ? find(FOLDER + s.folder)->text : "ALL SONGS");
    draw_time(time_row());
    draw_names();
}

/* text in the larger font of the menus */
static void large(int y, const char *t, int lit)
{
    char line[36];
    int x, n = room(y, 8, 6, &x), k = least(length(t), n), i;
    for (i = 0; i < k; i++)
        line[i] = t[i];
    line[i] = 0;
    lcd_draw_text(x + (n - k) * 3, y, line, 3, lit ? 1 : 0x10000);
}

static void draw_question(void)
{
    int y = s.angle == 2 ? 8 : 0, x, k;
    char now[33];
    if (!find(s.current))                               /* MD is asked before the picture is reserved */
        fetch(s.current);
    copy(now, find(s.current)->text);                   /* both may want the same place in the memory of names */
    if (!find(s.selected))
        fetch(s.selected);
    lcd_clear();
    legend();
    draw_time(time_row());
    large(20 + y, "NOW PLAYING", 1);
    large(33 + y, now, 1);
    large(45 + y, "LOAD INSTEAD?", 1);
    for (k = 55 + y; k < 69 + y; k++)
        for (x = s.angle == 3 ? s.left[k] : 0; x <= (s.angle == 1 ? s.right[k] : 127); x++)
            lcd_base_layer[k][x] = 1;
    large(58 + y, find(s.selected)->text, 0);
    large(77 + y, "MUSIC WILL STOP", 1);
    lcd_update();
}

/* about the file for the cue points, see points.c */
static void draw_page(void)
{
    static const char *const text[3][7] = {
        { "", "SAVE CUE PADS AND", "LOOP FOR EACH SONG", "ON THIS CARD?", "THIS CREATES THE", "FOLDER SLDZ1200", "" },
        { "", "", "FOLDER NOT CREATED", "CARD FULL OR LOCKED?", "", "", "" },
        { "", "", "NOT SAVED", "POINTS OF THIS SONG", "ARE NOT ON THE CARD", "", "" },
    };
    int i;
    s.ask = s.page == PAGE_QUESTION;                    /* legend with YES and NO */
    window_open("CUE POINTS");
    for (i = 0; i < 7; i++)
        window_line(i, text[s.page - 1][i]);
    lcd_update();
}

static void draw(void)
{
    int first, count, line;
    if (s.page) {
        draw_page();
        return;
    }
    s.angle = prop_get(P_ANGLE) & 3;
    s.current = song_of(prop_get(P_ALBUM), prop_get(P_TRACK));
    if (s.choosing)
        s.here = folder(BY_SONG, s.current, &line, &first, &count) ? line : -1;
    s.seconds = remaining();
    measure();
    if (s.ask)
        draw_question();
    else
        draw_list();
}

/* ---- the measurement page (figures.c) uses the window, the legend and the memory of the names. The rows are those of the list */

void *window_memory(void) { _Static_assert(sizeof s.names >= 1600, "too little for figures.c"); return s.names; }

void window_open(const char *title)
{
    s.angle = prop_get(P_ANGLE) & 3;
    measure();
    draw_head(title);
}

void window_line(int i, const char *text)
{
    int y = row_of(i);
    clear(0, y, 127, y + 6);
    centred(y, text);
}

/* ---- events */

static void leave(void)
{
    if (prop_get(M_OPEN) == BROWSER)                    /* not if another screen has already been chosen */
        prop_set(BY_SCREEN | M_OPEN, MAIN);
}

/* like the track keys of the original (0090ee48, 00911904) */
static void load(void)
{
    if (prop_get(P_CD_PLAYER) == 1 && prop_get(P_STATE) == 0) {
        prop_set(BY_CONTROL | P_PLAY, 0);
        prop_set(BY_CONTROL | P_STATE, 1);
    }
    play_req_goto_track(s.selected / BLOCK, s.selected % BLOCK);
    if (prop_get(P_AUTO_CUE) == 1)                      /* waits at the first sound */
        prop_set(BY_CONTROL | P_PLAY, 0);
    leave();
}

/* back from the songs: the list of folders, or the main screen if there is no such list */
static void back(void)
{
    int line, first, count;
    if (s.choosing || !s.folders) {
        leave();
        return;
    }
    s.selected = s.folder ? s.folder : folder(BY_SONG, s.selected, &line, &first, &count) ? line : 0;
    s.choosing = 1;
    s.first = s.shift = 0;
    s.count = s.folders + 1;
    draw();
}

/* the songs of the selected folder. The song that is loaded is selected if it is one of them */
static void open_folder(void)
{
    int line = 0, first = 0, count = s.total, current = song_of(prop_get(P_ALBUM), prop_get(P_TRACK));
    if (s.selected && !folder(BY_NUMBER, s.selected - 1, &line, &first, &count))
        return;
    s.folder = line;
    s.choosing = 0;
    s.shift = 0;
    s.first = first;
    s.count = count;
    s.selected = current >= first && current < first + count ? current : first;
    draw();
}

static void select(int to)
{
    if (to < s.first)
        to = s.first;
    if (to >= s.first + s.count)
        to = s.first + s.count - 1;
    if (to == s.selected)
        return;
    s.selected = to;
    s.shift = 0;
    draw_names();
}

static void move(u32 key)
{
    int step = s.repeats > 40 && s.count > 999 ? 100 : s.repeats > 10 ? 10 : 1;
    ui_key_repeat(key);
    if (s.repeats < 255)
        s.repeats++;
    select(s.selected + (key == K_PLUS ? step : -step));
}

/* BANK - and +: to the last or next name with another first letter than the one before it. Only MD has all the names */
static void letter(u32 key)
{
    int next = key == K_BANK_PLUS ? NEXT : 0, n = s.selected - s.choosing;
    u8 a[36];
    ui_key_repeat(key);
    a[0] = 0;
    if (s.choosing && n + !!next < 1)                   /* the line ALL SONGS is no folder */
        select(!!next);
    else if (ask_folder(LETTER | next | (s.choosing ? FOLDERS : s.folder ? INSIDE : 0), s.choosing ? n : word_of(n), a) && a[0] == 'L' && a[1] == 1)
        select((a[2] | a[3] << 8) + s.choosing);
}

static void key(u32 id, u32 value)
{
    int first = (value >> 8 & 0xFF) == 0;               /* not a repeat */
    if ((value & 0xFF) == 0)
        return;
    prop_set(BY_SCREEN | M_TIMEOUT, TIMEOUT);
    if (first)
        s.repeats = 0;
    if (s.page) {
        if (!first || (id != K_MINUS && id != K_PLUS && id != K_EXECUTE))
            return;
        points_answer(id == K_MINUS && s.page == PAGE_QUESTION);
        leave();
    } else if (id == K_EXECUTE && first)
        leave();
    else if (s.ask) {
        if (id == K_MINUS && first)                     /* YES */
            load();
        else if (id == K_PLUS && first) {               /* NO */
            s.ask = 0;
            draw();
        }
    } else if (id == K_MINUS || id == K_PLUS)
        move(id);
    else if (id == K_BANK_MINUS || id == K_BANK_PLUS)
        letter(id);
    else if (id == K_PREVIOUS && first)
        back();
    else if (id == K_NEXT && first && s.choosing)
        open_folder();
    else if (id == K_NEXT && first) {
        if (s.selected == song_of(prop_get(P_ALBUM), prop_get(P_TRACK)))
            leave();                                    /* is loaded already */
        else if (prop_get(P_PLAY) == 1) {
            s.ask = 1;
            draw();
        } else
            load();
    }
}

/* every 0.3 s: remaining time, long name, and the mark if the next song has begun */
static void tick(void)
{
    int t = remaining(), changed = 0;
    prop_set(BY_SCREEN | M_TICK, TICK);
    if (song_of(prop_get(P_ALBUM), prop_get(P_TRACK)) != s.current) {
        draw();
        return;
    }
    if (t != s.seconds) {
        s.seconds = t;
        draw_time(time_row());
        changed = 1;
    }
    if (!s.ask) {
        struct name *e = find(entry(0));
        if (e && length(e->text) + (s.selected == (s.choosing ? s.here : s.current)) > 20) {
            s.shift++;
            draw_name(3);
            changed = 1;
        }
    }
    if (changed)
        lcd_update();
}

/* the first name on the display that is missing, from the middle outwards */
static void next_name(void)
{
    static const u8 order[7] = { 3, 4, 2, 5, 1, 6, 0 };
    int i;
    for (i = 0; i < 7; i++) {
        int track = entry(order[i] - 3);
        if (track >= 0 && !find(track)) {
            fetch(track);
            draw_name(order[i]);
            lcd_update();
            return;
        }
    }
}

/* screen 15 */
int vn_browse_screen(u32 id, u32 value)
{
    int i, line, first, count;
    id &= 0xFFFF;
    if (s.figures && id != M_OPEN && id != M_CLOSE && id != M_READY && id != P_MEDIUM && id != P_SD && id != P_TRACKS) {
        figures_event(id, value);
        return 0;
    }
    switch (id) {
    case M_OPEN:
        if (value != BROWSER)                           /* still meant for the screen before, if two changes follow each other quickly */
            break;
        s.figures = 0;
        s.page = points_page();
        ui_claim_lcd_keys(1);
        for (i = 0; i < NAMES; i++)
            s.names[i].track = -1;
        s.ask = s.repeats = 0;
        s.shift = s.first = s.folder = s.choosing = 0;
        s.count = s.total = songs_on_card();
        i = song_of(prop_get(P_ALBUM), prop_get(P_TRACK));
        s.selected = i >= 0 && i < s.count ? i : 0;
        s.folders = folder(BY_SONG, s.selected, &line, &first, &count);
        if (s.folders < 2)                              /* a single folder is the same as all songs */
            s.folders = 0;
        draw();
        prop_set(BY_SCREEN | M_TIMEOUT, TIMEOUT);
        prop_set(BY_SCREEN | M_TICK, TICK);
        break;
    case M_CLOSE:
        if (s.figures)
            figures_event(M_CLOSE, 0);
        prop_set(SILENT | M_TIMEOUT, 0);
        prop_set(SILENT | M_TICK, 0);
        break;
    case M_TIMEOUT:
        if (value == 0) {
            points_answer(0);
            leave();
        }
        break;
    case M_TICK:
        if (value == 0 && !s.page)
            tick();
        break;
    case M_LOOP:
        if (!s.ask && !s.page)
            next_name();
        break;
    case M_HELD:                                        /* EXECUTE is still held since it has opened the browser */
        if (value == K_EXECUTE && !s.ask && !s.page) {
            prop_set(SILENT | M_TIMEOUT, 0);
            s.figures = 1;
            figures_open();
        }
        break;
    case P_ANGLE:
        draw();
        break;
    case P_TRACKS:
        if (prop_get(P_ALBUMS) > 1)                     /* the next song belongs to the next album */
            break;
        /* fall through */
    case M_READY: case P_MEDIUM: case P_SD:             /* another medium, or none */
        leave();
        break;
    default:
        if (id >= 0x1000 && id < 0x1030)
            key(id, value);
    }
    return 0;
}

void window_close(void) { leave(); }

int songs_on_card(void)
{
    int albums = prop_get(P_ALBUMS), n = prop_get(P_TRACKS);
    if (albums > 1 && albums < 16)
        n = (albums - 1) * BLOCK + (media_get_track_count(albums - 1) & 0xFFFFFF);
    return n > 0 && n < 16 * BLOCK ? n : 0;
}

/* a card is selected and ready */
int browser_can_open(void)
{
    int n = prop_get(P_ALBUMS);
    return prop_get(P_MEDIUM) == 1 && prop_get(M_READY) == 1 && n > 0 && n < 16 && (n = prop_get(P_TRACKS)) > 0 && n <= BLOCK && songs_on_card();
}
