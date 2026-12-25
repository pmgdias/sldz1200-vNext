/* SC processor: the song browser. EXECUTE on the main screen opens a list of all songs on the card, and one of them can be loaded.

   Two entries in the original table of screens lead here (see ../hooks.py): number 11, the main screen, to notice EXECUTE, which has no function there, and
   number 15, an empty screen that the original never opens. Everything runs in the main task and must not wait. The code lies in flash.
   Its variables use the buffer of a screenshot function that nothing in the original program can reach. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

/* original program, addresses in fw.ld */
int prop_get(u32 id);
u32 prop_set(u32 id, u32 value);
int ui_main_screen(u32 id, u32 value);
void ui_claim_lcd_keys(int on);                         /* the four keys below the display no longer search and skip; given back when the screen closes */
void ui_key_repeat(u32 id);                             /* asks for the next repeat of a held key: after 1.25 s, then every 0.19 s */
void play_req_goto_track(int album, int track);
u32 media_get_track_title(int album, int track, char *text);    /* 33 bytes; question to MD */
void lcd_clear(void);                                   /* this and the next two reserve the picture until lcd_update */
void lcd_fill_rect(short *rect, int value);
void lcd_draw_text(int x, int y, const char *text, int font, u32 colours);
void lcd_update(void);
extern u8 lcd_base_layer[128][128];                     /* the picture, turned by the display angle; 1 = lit */
extern u8 lcd_overlay_layer[32][128];                   /* always next to the four keys; 0 = see-through, 0F = dark */
extern u8 ui_main_wait_shown;

enum { MAIN = 0x11, BROWSER = 0x15 };                   /* screens */
enum { P_PLAY = 0, P_STATE = 1, P_MEDIUM = 2, P_TRACK = 5, P_FRAME = 6, P_ANGLE = 0x0E, P_SD = 0x12, P_CD_PLAYER = 0x13, P_AUTO_CUE = 0x1D,
       P_ALBUMS = 0x56, P_TRACKS = 0x57, P_LENGTH = 0x58 };
enum { K_EXECUTE = 0x1010, K_PLUS = 0x1021, K_MINUS = 0x1022, K_NEXT = 0x1023, K_PREVIOUS = 0x1024 };
enum { M_OPEN = 0x3001, M_CLOSE = 0x3002, M_TIMEOUT = 0x300D, M_TICK = 0x300E, M_LOOP = 0x3011, M_READY = 0x400B };
#define BY_SCREEN 0x06000000
#define BY_CONTROL 0x02000000
#define SILENT 0x00010000
#define TIMEOUT 156                                     /* 15 s; unit 96 ms */
#define TICK 3
#define WIDTH 5                                         /* of a small character with its gap */
#define NAMES 46

struct name { short track; char text[33]; };            /* track -1 = empty */
struct state {
    u8 ask, angle, repeats, current_shown;
    short selected, count, current, shift;
    int seconds;                                        /* remaining time on the display */
    u8 left[128], right[128];                           /* first and last dot of every row that is inside the round window and clear of the key legend */
    struct name names[NAMES];
};
extern struct state lcd_bmp_file;                       /* 2110 bytes */
#define s lcd_bmp_file
_Static_assert(sizeof(struct state) <= 2110, "the variables do not fit into the buffer");

/* Characters 20 to 5F and 7B to 7E: seven rows of four dots each, top row in the highest digit */
static const u32 font[] = {
    0x0000000, 0x4444040, 0xaa00000, 0x5f5f500, 0x4ec6e40, 0x9124890, 0x4a4ba50, 0x4400000, 0x2444420, 0x4222240, 0x0a4e4a0, 0x044e440, 0x0000448, 0x000e000, 0x0000660, 0x1124480,
    0x6999960, 0x4c444e0, 0x69124f0, 0xf261960, 0x26af220, 0xf8e1960, 0x68e9960, 0xf122440, 0x6969960, 0x6997160, 0x0660660, 0x0440448, 0x0248420, 0x00f0f00, 0x0842480, 0x6912040,
    0x69bb860, 0x699f990, 0xe9e99e0, 0x6988960, 0xe9999e0, 0xf8e88f0, 0xf8e8880, 0x698b970, 0x99f9990, 0xe4444e0, 0x3111960, 0x9acca90, 0x88888f0, 0x9ff9990, 0x9ddbb90, 0x6999960,
    0xe99e880, 0x6999961, 0xe99ea90, 0x6942960, 0xe444440, 0x9999960, 0x9999660, 0x999ff90, 0x9966990, 0xaaa4440, 0xf1248f0, 0x6444460, 0x8842210, 0x6222260, 0x4a00000, 0x00000f0,
    0x24c4420, 0x4444440, 0x8464480, 0x05a0000,
};

static u32 glyph(char c)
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
        u32 g = glyph(*t);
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
                if (signs[k][i / 7] >> (6 - i % 7) & 1)
                    sign_dot(places[k][0], places[k][1], i % 7 - 3, i / 7 - 3);
        return;
    }
    for (k = 0; k < 2; k++) {
        const char *t = k ? "NO" : "YES";
        int w = length(t) * WIDTH - 1;
        for (x = 0; x < w; x++)
            for (y = 0; y < 6; y++)
                if (x % WIDTH < 4 && glyph(t[x / WIDTH]) >> (27 - 4 * y - x % WIDTH) & 1)
                    sign_dot(k ? 79 : 48, s.angle & 1 ? 18 : 19, x - w / 2, y - 3);
    }
}

/* ---- names */

static struct name *find(int track)
{
    struct name *n = &s.names[track % NAMES];
    return n->track == track ? n : 0;
}

static char *number(char *to, int v, int digits)
{
    int d = digits;
    while (d--)
        to[d] = '0' + v % 10, v /= 10;
    to[digits] = 0;
    return to + digits;
}

static char *short_number(char *to, int v) { return number(to, v, v > 99 ? 3 : v > 9 ? 2 : 1); }

static char *copy(char *to, const char *from) { while ((*to = *from++)) to++; return to; }

/* Asks MD for one name. Never more than one in a pass of the main loop: a few milliseconds, but the keys and the platter wait for it */
static void fetch(int track)
{
    struct name *n = &s.names[track % NAMES];
    char text[36];
    int i, c;
    text[0] = 0;
    media_get_track_title(0, track, text);
    text[32] = 0;
    for (i = 0; i < 32 && (c = (u8)text[i]); i++)
        n->text[i] = c >= 'a' && c <= 'z' ? c - 32 : c < ' ' || c > '~' ? '_' : c;
    n->text[i] = 0;
    if (i == 0)                                         /* no name or no answer. Is not asked again, because MD may need seconds to be silent */
        number(copy(n->text, "TRACK "), track + 1, 3);
    n->track = track;
}

/* ---- the list. Rows from the middle outwards; if the legend is above, everything is mirrored except the order of the names */

static const u8 rows[7] = { 26, 35, 44, 55, 66, 75, 84 };
static int turned(int y, int height) { return s.angle == 2 ? 128 - y - height : y; }
static int row_of(int i) { return s.angle == 2 ? turned(rows[6 - i], 7) : rows[i]; }

static void draw_name(int i)
{
    int track = s.selected + i - 3, y = row_of(i), x, n, k;
    struct name *e;
    char line[36];

    if (i == 3) {
        clear(0, y - 2, 127, y + 8);
        for (k = y - 2; k <= y + 8; k++)
            for (x = s.angle == 3 ? s.left[k] : 0; x <= (s.angle == 1 ? s.right[k] : 127); x++)
                lcd_base_layer[k][x] = 1;
    } else
        clear(0, y, 127, y + 6);
    if (track < 0 || track >= s.count)
        return;
    e = find(track);
    k = 0;
    if (track == s.current)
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
    p = short_number(line, s.selected + 1);
    *p++ = '/';
    short_number(p, s.count);
    clear(40, y, 87, y + 6);
    centred(y, line);
    lcd_update();
}

static void draw_list(void)
{
    int i, y;
    lcd_clear();
    legend();
    draw_time(time_row());
    centred(turned(15, 7), "ALL SONGS");
    y = turned(23, 1);
    for (i = s.left[y] > 21 ? s.left[y] + 3 : 24; i < 104 && i < s.right[y] - 2; i++)
        lcd_base_layer[y][i] = 1;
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

static void draw(void)
{
    s.angle = prop_get(P_ANGLE) & 3;
    s.current = prop_get(P_TRACK) & 0xFFF;
    s.seconds = remaining();
    measure();
    if (s.ask)
        draw_question();
    else
        draw_list();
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
    play_req_goto_track(0, s.selected);
    if (prop_get(P_AUTO_CUE) == 1)                      /* waits at the first sound */
        prop_set(BY_CONTROL | P_PLAY, 0);
    leave();
}

static void move(u32 key)
{
    int step = s.repeats > 10 ? 10 : 1, to = s.selected + (key == K_PLUS ? step : -step);
    ui_key_repeat(key);
    if (s.repeats < 255)
        s.repeats++;
    if (to < 0)
        to = 0;
    if (to >= s.count)
        to = s.count - 1;
    if (to == s.selected)
        return;
    s.selected = to;
    s.shift = 0;
    draw_names();
}

static void key(u32 id, u32 value)
{
    int first = (value >> 8 & 0xFF) == 0;               /* not a repeat */
    if ((value & 0xFF) == 0)
        return;
    prop_set(BY_SCREEN | M_TIMEOUT, TIMEOUT);
    if (first)
        s.repeats = 0;
    if (id == K_EXECUTE && first)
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
    else if (id == K_PREVIOUS && first)
        leave();
    else if (id == K_NEXT && first) {
        if (s.selected == prop_get(P_TRACK))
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
    if ((prop_get(P_TRACK) & 0xFFF) != s.current) {
        draw();
        return;
    }
    if (t != s.seconds) {
        s.seconds = t;
        draw_time(time_row());
        changed = 1;
    }
    if (!s.ask) {
        struct name *e = find(s.selected);
        if (e && length(e->text) + (s.selected == s.current) > 20) {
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
        int track = s.selected + order[i] - 3;
        if (track >= 0 && track < s.count && !find(track)) {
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
    int i;
    id &= 0xFFFF;
    switch (id) {
    case M_OPEN:
        ui_claim_lcd_keys(1);
        for (i = 0; i < NAMES; i++)
            s.names[i].track = -1;
        s.ask = s.repeats = 0;
        s.shift = 0;
        s.count = prop_get(P_TRACKS);
        i = prop_get(P_TRACK);
        s.selected = i >= 0 && i < s.count ? i : 0;
        draw();
        prop_set(BY_SCREEN | M_TIMEOUT, TIMEOUT);
        prop_set(BY_SCREEN | M_TICK, TICK);
        break;
    case M_CLOSE:
        prop_set(SILENT | M_TIMEOUT, 0);
        prop_set(SILENT | M_TICK, 0);
        break;
    case M_TIMEOUT:
        if (value == 0)
            leave();
        break;
    case M_TICK:
        if (value == 0)
            tick();
        break;
    case M_LOOP:
        if (!s.ask)
            next_name();
        break;
    case P_ANGLE:
        draw();
        break;
    case M_READY: case P_MEDIUM: case P_SD: case P_TRACKS:      /* another medium, or none */
        leave();
        break;
    default:
        if (id >= 0x1000 && id < 0x1030)
            key(id, value);
    }
    return 0;
}

/* screen 11: as before, and EXECUTE opens the browser if a card is selected and ready */
int vn_main_screen(u32 id, u32 value)
{
    int n;
    if ((id & 0xFFFF) == K_EXECUTE && (value & 0xFF) && !(value >> 8 & 0xFF) && !ui_main_wait_shown && prop_get(P_MEDIUM) == 1 && prop_get(M_READY) == 1
        && prop_get(P_ALBUMS) == 1 && (n = prop_get(P_TRACKS)) > 0 && n <= 999) {
        prop_set(BY_SCREEN | M_OPEN, BROWSER);
        return 0;
    }
    return ui_main_screen(id, value);
}
