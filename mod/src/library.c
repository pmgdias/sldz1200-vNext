/* Finds the MP3, WAV and AIFF files of a card and puts them into one list: folder by folder, names in alphabetical order.
   SC treats the card like SD-Audio, that is as one album, so there is no album level. */
#include "vnext.h"
#include "disk.h"

#define MAX_FOLDERS 1000                /* folders waiting to be read */

struct track tracks[MAX_TRACKS];
FATFS card_fs;

struct folder { char name[32], parent[32]; struct place at; };
static struct folder folders[MAX_FOLDERS];              /* used as a stack: the next folder to read is the last entry */
struct group groups[MAX_SEEN];                          /* folders that contain songs, in the order of the songs */
u32 group_count;
static u32 seen[MAX_SEEN];                              /* folders found so far: on a damaged card a folder can contain itself */

static char lower(char c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

static int compare(const char *a, const char *b)
{
    int i;
    for (i = 0; i < 32; i++) {
        int d = (u8)lower(a[i]) - (u8)lower(b[i]);
        if (d || !a[i])
            return d;
    }
    return 0;
}

/* SC's font has no accented letters: write the plain letter, and _ for everything unknown */
char plain(u32 c)
{
    static const char latin[] = "AAAAAAACEEEEIIIIDNOOOOOxOUUUUYTsaaaaaaaceeeeiiiidnooooo/ouuuuyty";     /* U+00C0 to U+00FF */
    static const char central[] = "AaAaAaCcCcCcCcDdDdEeEeEeEeEeGgGgGgGgHhHhIiIiIiIiIiIiJjKkkLlLlLlLlLlNnNnNnnNnOoOoOoOoRrRrRrSsSsSsSsTtTtTtUuUuUuUuUuUuWwYyYZzZzZzs";    /* U+0100 to U+017F */
    _Static_assert(sizeof latin == 65 && sizeof central == 129, "one letter for every character");
    if (c >= 0x20 && c < 0x7F)
        return c;
    if (c >= 0xC0 && c <= 0xFF)
        return latin[c - 0xC0];
    if (c >= 0x100 && c <= 0x17F)
        return central[c - 0x100];
    if (c == 0xA0)
        return ' ';
    if (c == 0x201C || c == 0x201D)
        return '"';
    if (c == 0x2018 || c == 0x2019 || c == 0xB4)
        return '\'';
    if (c == 0x2013 || c == 0x2014)
        return '-';
    return '_';
}

static void copy_name(char *to, u32 size, const TCHAR *from, u32 length)
{
    u32 i, n = 0;
    for (i = 0; i < length && n < size; i++)
        if (from[i] < 0x300 || from[i] > 0x36F)         /* accents written as separate characters (macOS) are dropped */
            to[n++] = plain(from[i]);
    while (n < size)
        to[n++] = 0;
}

/* the length of own if the name ends with it, else 0 */
static u32 ends_with(const TCHAR *s, u32 n, const char *own)
{
    u32 i, k = strlen(own);
    for (i = 0; i < k && n > k; i++)
        if (s[n - k + i] != (u8)own[i] && s[n - k + i] + 32 != (u8)own[i])
            return 0;
    return n > k ? k : 0;
}

/* how many characters of the name are the ending of a song, 0 = it is none */
static u32 ending(const TCHAR *s, u32 n, u8 *wav)
{
    u32 k = ends_with(s, n, ".mp3");
    *wav = !k;
    return k ? k : (k = ends_with(s, n, ".wav")) ? k : (k = ends_with(s, n, ".aif")) ? k : ends_with(s, n, ".aiff");
}

/* Sorts the entries from first on by name; entries are size bytes long and start with a 32-byte name. Equal names keep their order.
   Only the numbers are moved while sorting (Shell sort), because the entries lie in slow memory; then every entry is moved once. */
static void sort(char *base, u32 size, u32 first, u32 count, int down)
{
    static u16 order[MAX_TRACKS > MAX_FOLDERS ? MAX_TRACKS : MAX_FOLDERS];
    static u32 held[sizeof(struct track) / 4];
    u32 n = count - first, gap, i, j, k;

    base += first * size;
    for (i = 0; i < n; i++)
        order[i] = i;
    for (gap = 301; gap; gap /= 3)
        for (i = gap; i < n; i++) {
            u32 e = order[i];
            for (j = i; j >= gap; j -= gap) {
                u32 f = order[j - gap];
                int d = compare(base + f * size, base + e * size);
                if (d == 0)
                    d = f - e;
                if (down ? d > 0 : d < 0)
                    break;
                order[j] = f;
            }
            order[j] = e;
        }
    for (i = 0; i < n; i++) {                           /* order[i] = entry that belongs to place i */
        if (order[i] == i)
            continue;
        memcpy(held, base + i * size, size);
        for (j = i; (k = order[j]) != i; j = k) {
            memcpy(base + j * size, base + k * size, size);
            order[j] = j;
        }
        memcpy(base + j * size, held, size);
        order[j] = j;
    }
}

static int is_folder(const TCHAR *name, const char *own)
{
    while (*own && (*name == (u8)*own || *name == (u8)lower(*own)))
        name++, own++;
    return *own == 0 && *name == 0;
}

static int skipped(const FILINFO *f)
{
    if ((f->fattrib & (AM_HID | AM_SYS)) || f->fname[0] == '.')     /* also the "._name.mp3" files of macOS */
        return 1;
    return (f->fattrib & AM_DIR) && (is_folder(f->fname, "SD_AUDIO") || is_folder(f->fname, "PRIVATE"));    /* SD-Audio, the unit's own files */
}

int library_mount(void)
{
    static const TCHAR root[] = {0};
    memset(&card_fs, 0, sizeof card_fs);
    return f_mount(&card_fs, root, 1);
}

int library_has_sd_audio(void)
{
    static const TCHAR name[] = {'/','S','D','_','A','U','D','I','O','/','S','D','_','A','U','D','I','O','.','P','L','M',0};
    static FILINFO f;
    return f_stat(name, &f) == FR_OK;
}

static int is_new(u32 cluster, u32 *count)
{
    u32 i;
    for (i = 0; i < *count; i++)
        if (seen[i] == cluster)
            return 0;
    if (i == MAX_SEEN)
        return 0;
    seen[(*count)++] = cluster;
    return 1;
}

/* the name of a folder for the browser. If it lies in another one, that one is added, because names like CD 1 say little: CD 1 (ALBUM) */
static void add_group(const struct folder *f, u32 first, u32 count)
{
    struct group *g = &groups[group_count++];
    u32 n = 0, i;
    memset(g, 0, sizeof *g);
    g->first = first;
    g->count = count;
    while (n < 32 && f->name[n])
        g->name[n] = f->name[n], n++;
    if (!f->parent[0] || n > 25)                        /* no room for anything useful */
        return;
    g->name[n++] = ' ';
    g->name[n++] = '(';
    for (i = 0; n < 31 && i < 32 && f->parent[i]; i++)
        g->name[n++] = f->parent[i];
    g->name[n] = ')';
}

/* the folder of a song */
u32 library_group_of(u32 track)
{
    u32 i = 0;
    while (i + 1 < group_count && groups[i + 1].first <= track)
        i++;
    return i;
}

static char letter(u32 i, u32 how) { return lower(how & LETTER_FOLDERS ? groups[i].name[0] : tracks[i].title[0]); }

/* From song or folder n to the next place where the first letter changes, or back to the last one before n. n = there is none */
u32 library_letter(u32 n, u32 how)
{
    u32 first = 0, end = how & LETTER_FOLDERS ? group_count : vn.tracks, i = n;
    if (how & LETTER_INSIDE) {
        const struct group *g = &groups[library_group_of(n)];
        first = g->first;
        end = first + g->count;
    }
    if (how & LETTER_NEXT) {
        do
            i++;
        while (i < end && letter(i, how) == letter(i - 1, how));
        return i < end ? i : n;
    }
    if (i > first)
        do
            i--;
        while (i > first && letter(i, how) == letter(i - 1, how));
    return i;
}

/* A card with thousands of songs takes several seconds, and SC asks questions meanwhile. So the others get their turn now and then. Not with a small card: there the
   original driver would come in between, which starts the card in its own way */
static void breathe(void)
{
    static u32 entries;
    if ((++entries & 63) || !card_is_high_capacity())
        return;
    unlock();
    dly_tsk(1);
    lock();
}

int library_scan(void)
{
    static DIR dir;
    static FILINFO f;
    static struct folder own;                           /* the one that is being read; its place on the stack is used again for the folders in it */
    static const char top[] = "NO FOLDER";
    u32 n = 0, depth = 1, count = 0, i, k;
    struct place at;
    u8 wav;

    group_count = 0;
    memset(&folders[0], 0, sizeof folders[0]);          /* cluster 0 = root folder */
    is_new(0, &count);
    if (card_fs.fs_type == FS_FAT32 || card_fs.fs_type == FS_EXFAT)
        is_new(card_fs.dirbase, &count);
    while (depth && n < MAX_TRACKS && card_errors < MAX_ERRORS) {
        u32 first_track = n, first_folder;
        own = folders[--depth];
        if (disk_open_folder(&dir, &card_fs, &own.at) != FR_OK)
            continue;
        first_folder = depth;
        while (disk_next(&dir, &f, &at) == FR_OK && f.fname[0]) {
            breathe();
            for (i = 0; f.fname[i]; i++)
                ;
            if (skipped(&f))
                continue;
            if (f.fattrib & AM_DIR) {
                if (depth < MAX_FOLDERS && is_new(at.cluster, &count)) {
                    copy_name(folders[depth].name, sizeof folders[0].name, f.fname, i);
                    memcpy(folders[depth].parent, own.name, sizeof own.name);       /* empty for the root folder */
                    folders[depth++].at = at;
                }
            } else if (n < MAX_TRACKS && (k = ending(f.fname, i, &wav)) && f.fsize >= 1024 && f.fsize < 0xFFFFFFFF && at.cluster) {
                memset(&tracks[n], 0, sizeof tracks[n]);
                copy_name(tracks[n].title, sizeof tracks[0].title + sizeof tracks[0].more, f.fname, i - k);
                tracks[n].wav = wav;
                tracks[n].cluster = at.cluster;
                tracks[n].flat = at.flat;
                tracks[n++].size = at.size;
            }
        }
        sort((char *)tracks, sizeof tracks[0], first_track, n, 0);
        sort((char *)folders, sizeof folders[0], first_folder, depth, 1);       /* last one on the stack comes first */
        if (n > first_track) {
            if (!own.name[0])
                memcpy(own.name, top, sizeof top);
            add_group(&own, first_track, n - first_track);
        }
    }
    return n;
}
