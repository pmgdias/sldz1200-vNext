/* Artist, title, beats per minute and musical key of a song for the main screen of SC: from the ID3 tag. If artist or title are missing there, from the name of the file. */
#include "vnext.h"

#define MAX_FRAMES 200                  /* parts of a tag that are looked at */
#define MAX_SLOW 16384                  /* a tag with "unsynchronisation" has to be read byte by byte: no further than this */

static struct { const struct track *track; char artist[NAME_SIZE], title[NAME_SIZE], bpm[NAME_SIZE], key[NAME_SIZE]; } now;     /* the last song that was asked for */

void tags_forget(void) { now.track = 0; }

static u32 be32(const u8 *p) { return p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
static u32 be28(const u8 *p) { return p[0] << 21 | p[1] << 14 | p[2] << 7 | p[3]; }

/* ---- writing a text */

struct text { char *to; u32 n; };

static void put(struct text *t, u32 c)
{
    if ((c >= 0x300 && c <= 0x36F) || c == 0xFEFF || (c >= 0xDC00 && c <= 0xDFFF))      /* accents on their own, byte order mark, second half of a pair */
        return;
    c = c < 0x20 ? ' ' : plain(c);
    if (t->n < NAME_SIZE - 1 && (c != ' ' || t->n))
        t->to[t->n++] = c;
}

/* Without spaces at the end. Nothing remains of a name in a script that the display does not have: then the name of the file is better */
static void finish(struct text *t)
{
    u32 i;
    while (t->n && t->to[t->n - 1] == ' ')
        t->n--;
    for (i = 0; i < t->n && (t->to[i] == '_' || t->to[i] == ' '); i++)
        ;
    if (i == t->n)
        t->n = 0;
    t->to[t->n] = 0;
}

static u32 windows(u32 c) { return c == 0x91 || c == 0x92 ? '\'' : c == 0x93 || c == 0x94 ? '"' : c == 0x96 || c == 0x97 ? '-' : c; }  /* what Latin-1 tags really contain */

/* ---- ID3v2 */

struct input {
    struct reader *r;
    u32 pos, end, left;                 /* left = bytes of this part that have not been used */
    u8 unsync, last;                    /* unsync: a 0 behind every FF does not belong to the data */
};

static int next(struct input *in)
{
    u8 b;
    if (!in->left || in->pos >= in->end || reader_read(in->r, in->pos, &b, 1) < 1)
        return -1;
    in->pos++;
    if (in->unsync && in->last == 0xFF && b == 0) {
        in->last = 0;
        return next(in);
    }
    in->last = b;
    in->left--;
    return b;
}

/* one character, -1 = end. code: 0 Latin-1, 1 UTF-16 low byte first, 2 high byte first, 3 UTF-8 */
static int character(struct input *in, int code)
{
    int c = next(in), d, more;
    if (c < 0 || code == 0)
        return c < 0 ? c : (int)windows(c);
    if (code < 3) {
        d = next(in);
        return d < 0 ? -1 : code == 1 ? d << 8 | c : c << 8 | d;
    }
    if (c < 0xC0)
        return c;
    more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
    c &= 0x3F >> more;
    while (more--) {
        if ((d = next(in)) < 0)
            return -1;
        c = c << 6 | (d & 0x3F);
    }
    return c;
}

static void read_text(struct input *in, int version, char *to)
{
    struct text t = { to, 0 };
    int code = next(in), c, another = 0;
    if (code < 0 || code > 3)
        return;
    if (code == 1) {                                    /* the first two bytes tell the order */
        c = character(in, 1);
        if (c == 0xFFFE)
            code = 2;
        else if (c != 0xFEFF && c > 0)
            put(&t, c);
    }
    while (t.n < NAME_SIZE - 1 && (c = character(in, code)) >= 0) {
        if (c == 0) {                                   /* version 4: more than one artist */
            if (version < 4)
                break;
            another = 1;
            continue;
        }
        if (another && t.n && c != 0xFEFF) {
            put(&t, ',');
            put(&t, ' ');
        }
        if (c != 0xFEFF)
            another = 0;
        put(&t, c);
    }
    finish(&t);
}

static int is_id(const u8 *p, int n)
{
    while (n--)
        if (!((p[n] >= 'A' && p[n] <= 'Z') || (p[n] >= '0' && p[n] <= '9')))
            return 0;
    return 1;
}

/* Size of a part in version 4: seven bits per byte. Some programs, above all older versions of iTunes, write eight: then no part begins behind it */
static u32 size4(struct input *in, const u8 *f)
{
    u32 a = be28(f + 4), b = be32(f + 4);
    u8 id[4];
    if ((f[4] | f[5] | f[6] | f[7]) & 0x80)
        return b;
    if (a != b && in->pos + a + 4 <= in->end && reader_read(in->r, in->pos + a, id, 4) == 4 && id[0] && !is_id(id, 4)
        && in->pos + b <= in->end && (in->pos + b + 4 > in->end || (reader_read(in->r, in->pos + b, id, 4) == 4 && (!id[0] || is_id(id, 4)))))
        return b;
    return a;
}

static void read_id3v2(struct reader *r, u32 start)
{
    struct input in = { r, start + 10, 0, 0, 0, 0 };
    u8 f[10];
    int version, head, i, c, count;
    u32 size, begin, whole;                             /* whole: unsynchronisation of the complete tag, the sizes do not count the extra bytes */

    if (reader_read(r, start, f, 10) < 10 || f[0] != 'I' || f[1] != 'D' || f[2] != '3' || ((f[6] | f[7] | f[8] | f[9]) & 0x80))
        return;
    version = f[3];
    if (version < 2 || version > 4 || (version == 2 && (f[5] & 0x40)))
        return;
    in.end = in.pos + be28(f + 6);
    in.unsync = whole = version < 4 && (f[5] & 0x80);
    if (f[5] & 0x40) {                                  /* additional header */
        in.left = 4;
        for (i = 0; i < 4; i++)
            f[i] = next(&in);
        size = version == 3 ? be32(f) : be28(f) - 4;
        if (size > 64)
            return;
        for (in.left = size; next(&in) >= 0;)
            ;
    }
    head = version == 2 ? 6 : 10;
    for (count = 0; count < MAX_FRAMES && !(now.artist[0] && now.title[0] && now.bpm[0] && now.key[0]); count++) {
        char *to = 0;
        in.left = head;
        for (i = 0; i < head; i++) {
            if ((c = next(&in)) < 0)
                return;
            f[i] = c;
        }
        if (!is_id(f, version == 2 ? 3 : 4))            /* the rest is empty */
            return;
        size = version == 2 ? be32(f + 2) & 0xFFFFFF : version == 3 ? be32(f + 4) : size4(&in, f);
        if (size > in.end - in.pos)
            return;
        if (version == 2 ? !memcmp(f, "TP1", 3) : !memcmp(f, "TPE1", 4))
            to = now.artist;
        else if (version == 2 ? !memcmp(f, "TT2", 3) : !memcmp(f, "TIT2", 4))
            to = now.title;
        else if (version == 2 ? !memcmp(f, "TBP", 3) : !memcmp(f, "TBPM", 4))
            to = now.bpm;
        else if (version == 2 ? !memcmp(f, "TKE", 3) : !memcmp(f, "TKEY", 4))
            to = now.key;
        begin = in.pos;
        in.left = size;
        if (to && !to[0] && (version == 2 || !(f[9] & (version == 3 ? 0xC0 : 0x0C)))) {     /* neither compressed nor encrypted */
            u32 end = in.end;
            if (version > 2 && (f[9] & (version == 3 ? 0x20 : 0x40)))                       /* number of a group */
                next(&in);
            if (version == 4) {
                if (f[9] & 1)                           /* length without unsynchronisation */
                    for (i = 0; i < 4; i++)
                        next(&in);
                in.unsync = f[9] >> 1 & 1;
                in.end = begin + size;
            }
            read_text(&in, version, to);
            in.end = end;
        }
        if (whole) {
            if (in.pos + in.left > start + MAX_SLOW)
                return;
            while (next(&in) >= 0)
                ;
        } else {
            in.pos = begin + size;
            in.unsync = in.last = 0;
        }
    }
}

/* ---- ID3v1: the last 128 bytes */

static void read_id3v1(struct reader *r, u32 size)
{
    u8 b[64];
    char *to[2] = { now.title, now.artist };
    u32 i, k;
    if (size < 128 || reader_read(r, size - 128, b, 63) < 63 || memcmp(b, "TAG", 3))
        return;
    for (k = 0; k < 2; k++) {
        struct text t = { to[k], 0 };
        if (to[k][0])
            continue;
        for (i = 0; i < 30 && b[3 + 30 * k + i]; i++)
            put(&t, windows(b[3 + 30 * k + i]));
        finish(&t);
    }
}

/* ---- name of the file */

static const char *dash(const char *s)
{
    for (; *s; s++)
        if (s[0] == ' ' && s[1] == '-' && s[2] == ' ')
            return s;
    return 0;
}

static int digit(char c) { return c >= '0' && c <= '9'; }

/* the number at the beginning, -1 = none; *n = its digits */
static int leading(const char *s, int *n)
{
    int v = 0;
    for (*n = 0; digit(*s) && *n < 4; s++, ++*n)
        v = 10 * v + *s - '0';
    return *n ? v : -1;
}

/* Leaves out the number of the song in front: "01 - ", "1. ", "03) ", "07 ", "05-". Names of artists can also begin with a number, like 50 Cent or 311.
   So "12 " only counts if the file before begins with 11. */
static const char *without_number(const char *s, const struct track *t)
{
    const char *p;
    int n, before, v = leading(s, &n), follows = t > tracks && leading(t[-1].title, &before) == v - 1 && before == n;
    p = s + n;
    if (n == 0 || n > 3)
        return s;
    if (!((p[0] == '.' && !digit(p[1])) || p[0] == ')' || (((s[0] == '0' && n > 1) || (follows && v > 0)) && (p[0] == ' ' || p[0] == '-'))
          || (dash(p) == p && (n < 3 || dash(p + 3)))))
        return s;
    while (*p == ' ' || *p == '.' || *p == ')' || *p == '-')
        p++;
    return *p ? p : s;
}

/* "Artist - Title" */
static void use_file_name(const struct track *t)
{
    static char name[sizeof t->title + sizeof t->more + 1];
    const char *s, *d;
    struct text a = { now.artist, 0 }, b = { now.title, 0 };
    u32 i, spaces = 0;

    memcpy(name, t->title, sizeof name - 1);            /* title and more lie one behind the other */
    for (i = 0; name[i]; i++)
        spaces |= name[i] == ' ';
    if (!spaces)
        for (i = 0; name[i]; i++)
            if (name[i] == '_')
                name[i] = ' ';
    s = without_number(name, t);
    d = dash(s);
    if (d && d > s) {
        if (!now.artist[0]) {
            while (s < d)
                put(&a, (u8)*s++);
            finish(&a);
        }
        s = d + 3;
    }
    if (!now.title[0]) {
        while (*s)
            put(&b, (u8)*s++);
        finish(&b);
    }
}

/* The card must be locked. Reads a few KB at the first question about a song */
static void look_at(const struct track *t)
{
    struct reader *r;
    u32 start = 0, size;
    if (now.track == t)
        return;
    r = examiner_open(t);
    now.track = t;
    now.artist[0] = now.title[0] = now.bpm[0] = now.key[0] = 0;
    if (t->wav && !(start = wav_chunk(r, t->size, "id3 ", &size)))
        start = wav_chunk(r, t->size, "ID3 ", &size);
    if (start || !t->wav)
        read_id3v2(r, start);
    if (!t->wav && (!now.artist[0] || !now.title[0]))
        read_id3v1(r, t->size);
    if (!now.artist[0] || !now.title[0])
        use_file_name(t);
}

/* artist or title, up to NAME_SIZE - 1 characters */
const char *track_name(const struct track *t, int artist)
{
    look_at(t);
    return artist ? now.artist : now.title;
}

/* "128", or "127.95" from some programs. What makes no sense counts as missing. SC shows 300 at most, with the tempo */
u32 track_bpm(const struct track *t)
{
    const char *s = now.bpm;
    u32 v = 0;
    look_at(t);
    while (digit(*s) && v < 1000)
        v = 10 * v + *s++ - '0';
    if ((*s == '.' || *s == ',') && s[1] >= '5' && s[1] <= '9')
        v++;
    return v >= 40 && v <= 250 ? v : 0;
}

/* Musical key as a number: 0 to 11 = C, Db ... B major, 12 to 23 = the same in minor, -1 = not in the tag. Programs write it as Gm, G minor, F# or Dbmaj, or with the numbers
   of the circle of fifths: 6A and 6B (Camelot), 11m and 11d (Open Key) */
int track_key(const struct track *t)
{
    static const u8 notes[7] = { 9, 11, 0, 2, 4, 5, 7 };                /* A to G */
    const char *s = now.key;
    int n, v, minor;
    look_at(t);
    v = leading(s, &n);
    if (v >= 1 && v <= 12) {
        char c = s[n] & 0xDF;
        if (c == 'A' || c == 'B')
            return (7 * v + (c == 'A' ? 1 : 4)) % 12 + (c == 'A') * 12;
        return c == 'M' || c == 'D' ? (7 * v + (c == 'M' ? 2 : 5)) % 12 + (c == 'M') * 12 : -1;
    }
    v = (s[0] & 0xDF) - 'A';
    if (v < 0 || v > 6)
        return -1;
    v = notes[v];
    if (*++s == '#')
        v++, s++;
    else if (*s == 'b')
        v += 11, s++;
    while (*s == ' ')
        s++;
    minor = (s[0] == 'm' || s[0] == 'M') && (s[1] & 0xDF) != 'A' && !(s[0] == 'M' && !s[1]);       /* Gm, Gmin, G minor; but G major, Gmaj, GM */
    return *s && (*s & 0xDF) != 'M' ? -1 : v % 12 + minor * 12;
}
