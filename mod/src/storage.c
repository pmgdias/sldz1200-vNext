/* What the unit remembers on the card: cue pads and loop of every song, in SLDZ1200/POINTS.DAT.

   The file is created once, after the user has said YES, while the card is being loaded and nothing plays. This is the only time when the file system is changed. From
   then on only single blocks inside of this file are written, and the card driver refuses everything else.

   A song is recognised by its audio, not by its name: tags, name and folder can be changed on a PC. Its key is made from the length of the audio data and three pieces
   of it. The key leads to a bucket. Every bucket exists twice, in two blocks of 512 bytes with a number that counts up and a checksum. The older one is
   overwritten. So if the power fails, or the card is pulled out, the state before is still there. If a bucket is full, the points that were stored first are given up.

   Only for cards above 2 GB. On smaller ones the original's own file system for sample pads is at home. It keeps parts of the FAT in memory, does not notice when somebody
   else takes clusters, and would give them away a second time.

   SC asks and stores with command 0A, see commands.c and ../sc/points.c. Everything runs in task 1, except for storage_open. */
#include "vnext.h"
#include "disk.h"

#define BUCKETS 2048
#define SONGS 7                         /* in a bucket: 14,336 in all */
#define POINTS 6                        /* cue pads 1 to 4, beginning and end of the loop; in 1/75 s, FFFFFF = not set */
#define NONE 0xFFFFFF
#define FILE_SIZE (2 * BUCKETS * 512)
#define RUNS 64

struct song { u32 key[2], point[POINTS], reserved[8]; };
struct block { char magic[4]; u16 version, unused; u32 number, bucket, reserved[11], sum; struct song song[SONGS]; };
_Static_assert(sizeof(struct block) == 512, "a block is a sector");

enum { NOT_POSSIBLE, MISSING, READY, LOCKED, FAILED };  /* state, as SC gets it */
static u8 state;
static u32 wanted;                      /* SC has asked for the file on the card with this number; 0 = no */
static DWORD map[2 * RUNS];             /* clusters of the file, as disk_link_map writes them */
static struct block copy[2];
static u32 known, known_points[POINTS]; /* the song that SC has asked for last, as word + 1; 0 = none */
static u32 looking;                     /* the song it waits for */
static struct { u32 word, have, point[POINTS], write; } incoming;
static const TCHAR folder[] = { '/','S','L','D','Z','1','2','0','0',0 };
static const TCHAR path[] = { '/','S','L','D','Z','1','2','0','0','/','P','O','I','N','T','S','.','D','A','T',0 };

/* ---- the file */

static int find_file(void)
{
    static FIL f;
    FRESULT r = f_open(&f, path, FA_READ);
    if (r == FR_NO_FILE || r == FR_NO_PATH)
        return card_writable() ? MISSING : LOCKED;
    if (r != FR_OK)
        return FAILED;
    if (f_size(&f) != FILE_SIZE || !disk_link_map(&f, map, 2 * RUNS))
        return FAILED;                                  /* something else has this name: leave it alone */
    return READY;
}

static void create(void)
{
    static FIL f;
    FRESULT r;
    card_allow(0, card_sectors());
    r = f_mkdir(folder);
    if (r == FR_OK || r == FR_EXIST) {
        r = f_open(&f, path, FA_CREATE_NEW | FA_WRITE);
        if (r == FR_OK) {
            r = f_expand(&f, FILE_SIZE, 1);             /* in one piece. Its contents are what was there before; blocks without the right checksum count as empty */
            if (f_close(&f) != FR_OK || r != FR_OK)
                f_unlink(path);
        }
    }
    card_allow(0, 0);
}

void storage_close(void)
{
    state = NOT_POSSIBLE;
    known = looking = incoming.have = incoming.write = 0;
}

void storage_open(void)
{
    storage_close();
    if (!card_is_high_capacity()) {
        wanted = 0;
        return;
    }
    state = find_file();
    if (wanted && wanted == card_ident() && state == MISSING) {
        create();
        library_mount();                                /* nothing that FatFs still knows from writing counts: look at the card */
        state = find_file();
        if (state == MISSING)
            state = FAILED;
    }
    wanted = 0;
}

/* sector of a block of the file, 0 = there is none */
static u32 sector_of(u32 block)
{
    u32 cluster = block / card_fs.csize;
    const DWORD *m = map + 1;
    for (; *m; m += 2) {
        if (cluster < m[0])
            return card_fs.database + (m[1] + cluster - 2) * card_fs.csize + block % card_fs.csize;
        cluster -= m[0];
    }
    return 0;
}

/* ---- blocks */

static u32 checksum(const struct block *b)              /* CRC-32 of everything except the sum itself */
{
    const u8 *p = (const u8 *)b;
    u32 c = 0xFFFFFFFF, i, k;
    for (i = 0; i < 512; i++) {
        if (i >= 60 && i < 64)
            continue;
        c ^= p[i];
        for (k = 0; k < 8; k++)
            c = c >> 1 ^ (c & 1 ? 0xEDB88320 : 0);
    }
    return ~c;
}
_Static_assert(__builtin_offsetof(struct block, sum) == 60, "place of the checksum");

static int good(const struct block *b, u32 bucket)
{
    return b->magic[0] == 'D' && b->magic[1] == 'Z' && b->magic[2] == 'P' && b->magic[3] == 'T' && b->version == 1 && b->bucket == bucket && b->sum == checksum(b);
}

/* reads both copies; the newer good one, -1 = the bucket is empty, -2 = cannot be read */
static int read_bucket(u32 bucket)
{
    int i, ok[2];
    for (i = 0; i < 2; i++) {
        u32 s = sector_of(2 * bucket + i);
        if (!s || card_read(s, &copy[i], 1))
            return -2;
        ok[i] = good(&copy[i], bucket);
    }
    if (ok[0] && ok[1])
        return (int)(copy[1].number - copy[0].number) > 0;
    return ok[0] ? 0 : ok[1] ? 1 : -1;
}

/* ---- songs */

/* 1 = done, 0 = the song cannot be read or is not examined yet */
static int make_key(struct track *t, u32 *key)
{
    static u32 piece[64];
    struct reader *r;
    u32 size, i, k, a = 2166136261u, b = 0x9E3779B9;
    if (!track_examine(t, main_get_ticks_2ms() + 100) || t->length <= BAD_TRACK || t->end <= t->start)
        return 0;
    size = t->end - t->start;
    r = examiner_open(t);
    for (i = 1; i <= 3; i++) {
        u32 n = reader_read(r, t->start + size / 4 * i, piece, sizeof piece);
        if (n != sizeof piece && n != size - size / 4 * i)
            return 0;
        for (k = 0; k < n; k++) {
            a = (a ^ ((u8 *)piece)[k]) * 16777619;
            b = (b << 5 | b >> 27) + ((u8 *)piece)[k];
        }
    }
    key[0] = a ^ size;
    key[1] = b + size * 31;
    return 1;
}

static int place(const struct block *b, const u32 *key)
{
    int i;
    for (i = 0; i < SONGS; i++)
        if (b->song[i].key[0] == key[0] && b->song[i].key[1] == key[1])
            return i;
    return -1;
}

static void look(u32 word)
{
    u32 key[2], i;
    int c, n;
    if (!make_key(&tracks[song_of(word)], key))
        return;                                         /* SC asks again */
    c = read_bucket(key[0] % BUCKETS);
    if (c == -2)
        return;
    n = c < 0 ? -1 : place(&copy[c], key);
    for (i = 0; i < POINTS; i++)
        known_points[i] = n < 0 ? NONE : copy[c].song[n].point[i];
    known = word + 1;
    looking = 0;
}

static int store(void)
{
    static struct block old, back;
    u32 key[2], bucket, s, i, set = 0;
    int c, n, to;
    if (!make_key(&tracks[song_of(incoming.word)], key))
        return -1;
    bucket = key[0] % BUCKETS;
    c = read_bucket(bucket);
    if (c == -2)
        return -1;
    memset(&old, 0, sizeof old);
    if (c >= 0)
        old = copy[c];
    to = c < 0 ? 0 : !c;                                /* the older one, or the damaged one */
    n = c < 0 ? -1 : place(&old, key);
    for (i = 0; i < POINTS; i++)
        set |= incoming.point[i] != NONE;
    if (n < 0 && !set)
        return 0;                                       /* nothing to remember, nothing to forget */
    for (i = n < 0 ? SONGS - 1 : n; i > 0; i--)         /* to the front; the last one is what was stored first */
        old.song[i] = old.song[i - 1];
    memset(&old.song[0], 0, sizeof old.song[0]);
    old.song[0].key[0] = key[0];
    old.song[0].key[1] = key[1];
    memcpy(old.song[0].point, incoming.point, sizeof incoming.point);
    old.magic[0] = 'D', old.magic[1] = 'Z', old.magic[2] = 'P', old.magic[3] = 'T';
    old.version = 1;
    old.number++;
    old.bucket = bucket;
    old.sum = checksum(&old);
    s = sector_of(2 * bucket + to);
    if (!s)
        return -1;
    card_allow(s, 1);
    i = card_write(s, &old, 1);
    card_allow(0, 0);
    if (i || card_read(s, &back, 1) || memcmp(&back, &old, 512))
        return -1;
    memcpy(known_points, incoming.point, sizeof known_points);
    known = incoming.word + 1;
    return 0;
}

/* ---- SC. Answers of 32 bytes: 'S', 1, state. For the points: 'P', 1, 1 = known, then six numbers of 24 bits, low byte first */

enum { STATE = 0x20, CREATE, LOOK, POINT = 0x28, STORE = 0x2E };

void storage_answer(u32 code, u32 word, u32 value, u8 *p)
{
    u32 i;
    memset(p, 0, 32);
    p[0] = 'S';
    p[1] = 1;
    p[2] = state;
    if (code == CREATE && state == MISSING && sda_state >= 4 && !sda_request) {
        wanted = card_ident();
        sda_state = 0;                                  /* as after the unit's own files have been used; otherwise the request is dropped */
        sda_request_remount();
    } else if (code == LOOK) {
        p[0] = 'P';
        p[2] = state == READY && known == word + 1;
        for (i = 0; i < POINTS && p[2]; i++) {
            p[3 + 3 * i] = known_points[i];
            p[4 + 3 * i] = known_points[i] >> 8;
            p[5 + 3 * i] = known_points[i] >> 16;
        }
        looking = p[2] ? 0 : word + 1;
    } else if (code >= POINT && code < POINT + POINTS && !incoming.write) {
        if (incoming.word != word)
            incoming.have = 0;
        incoming.word = word;
        incoming.point[code - POINT] = value & NONE;
        incoming.have |= 1 << (code - POINT);
    } else if (code == STORE && state == READY && incoming.word == word && incoming.have == (1 << POINTS) - 1)
        incoming.write = 1;
}

void storage_work(void)
{
    if (!looking && !incoming.write)
        return;
    lock();
    if (vn.active && !vn.message && state == READY) {
        if (incoming.write && song_of(incoming.word) < vn.tracks && store())
            state = FAILED;
        if (looking && song_of(looking - 1) < vn.tracks)
            look(looking - 1);
    }
    looking = 0;
    if (incoming.write)
        incoming.write = incoming.have = 0;
    unlock();
}
