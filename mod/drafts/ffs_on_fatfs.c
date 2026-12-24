/* The functions of the original FFS file system that the rest of the MD program calls, served by FatFs (md_ffs.md, section 8).
   Same arguments and results as the originals: 0 or a DOS error code. FatFs needs FF_FS_READONLY 0, FF_USE_LFN 1 and FF_LFN_UNICODE 1 as in mod/.
   Not locked: the caller of every function has to hold the semaphore of the card (one line in each function where this is added to mod/). */
#include "fatfs/ff.h"
#include "fatfs/diskio.h"
#include "board.h"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define SLOTS 2                                     /* the file service uses one file at a time, the service functions one more */
#define ENOUGH 0x4000000u                           /* 64 MB: stop counting free space here */

FATFS ffs_fs;                                       /* in mod/: card_fs, shared with the MP3 player */
static struct { int handle; u8 folder; FIL file; } slot[SLOTS];
static int last_handle;
static DIR find_dir;                                /* one search at a time */
static u8 find_mask[11], find_attr;

static int dos(FRESULT r)
{
    switch (r) {
    case FR_OK: return 0;
    case FR_NO_FILE: return 2;
    case FR_NO_PATH: case FR_INVALID_NAME: return 3;
    case FR_WRITE_PROTECTED: return 0x13;
    case FR_NOT_READY: return 0x15;
    case FR_NO_FILESYSTEM: return 0x1A;
    case FR_DISK_ERR: return 0x1F;
    default: return 5;
    }
}

/* "A:\DIR\NAME.EXT" without the drive, as FatFs wants it; n = number of characters to take */
static const TCHAR *path_of(const char *p, u32 n)
{
    static TCHAR buf[2][80];
    static u8 turn;
    TCHAR *t = buf[turn ^= 1];
    u32 i = p[0] && p[1] == ':' ? 2 : 0, k = 0;
    while (i < n && p[i] && k < 79)
        t[k++] = (u8)p[i++];
    t[k] = 0;
    return t;
}

static int slot_of(int handle)
{
    int i;
    for (i = 0; i < SLOTS; i++)
        if (handle && slot[i].handle == handle)
            return i;
    return -1;
}

static int slot_free(void)
{
    int i;
    for (i = 0; i < SLOTS && slot[i].handle; i++)
        ;
    return i < SLOTS ? i : -1;
}

int vffs_init(void)                                 /* 00917fd0 */
{
    static const TCHAR root[] = {0};
    int i;
    for (i = 0; i < SLOTS; i++)
        slot[i].handle = 0;
    f_mount(&ffs_fs, root, 1);                      /* an error shows up again at the next call */
    return 1;
}

int vffs_reset(void)                                /* 0091ca10 */
{
    card_start();
    return vffs_init();
}

int vffs_open(const char *path, u32 mode, int *handle)          /* 0091a518 */
{
    static DIR dir;
    int i = slot_free();
    FRESULT r;
    if (i < 0)
        return 4;
    mode &= 0xFF;
    slot[i].folder = mode == 0xC;
    if (mode == 0xC) {
        r = f_opendir(&dir, path_of(path, 80));     /* only the question "is this a folder?" */
        if (r == FR_OK)
            f_closedir(&dir);
    } else if (mode <= 2)
        r = f_open(&slot[i].file, path_of(path, 80), mode == 0 ? FA_READ : mode == 1 ? FA_WRITE : FA_READ | FA_WRITE);
    else
        return 0xC;
    if (r == FR_OK)
        *handle = slot[i].handle = ++last_handle;
    return dos(r);
}

int vffs_creat(const char *path, u32 attr, int *handle)         /* 0091a0dc; all callers pass attr 0 */
{
    int i = slot_free();
    FRESULT r;
    if (i < 0)
        return 4;
    slot[i].folder = 0;
    r = f_open(&slot[i].file, path_of(path, 80), FA_CREATE_ALWAYS | FA_READ | FA_WRITE);
    if (r == FR_OK)
        *handle = slot[i].handle = ++last_handle;
    return dos(r);
}

int vffs_read(int handle, void *buf, u32 n, u16 *done)          /* 000006c8 */
{
    int i = slot_of(handle);
    UINT k = 0;
    FRESULT r;
    if (i < 0 || slot[i].folder)
        return i < 0 ? 6 : 5;
    r = f_read(&slot[i].file, buf, n & 0xFFFF, &k);
    *done = k;
    return dos(r);
}

int vffs_write(int handle, const void *buf, u32 n, u16 *done)   /* 0091a794 */
{
    int i = slot_of(handle);
    UINT k = 0;
    FRESULT r;
    if (i < 0 || slot[i].folder)
        return i < 0 ? 6 : 5;
    r = f_write(&slot[i].file, buf, n & 0xFFFF, &k);            /* full card: FR_OK and a short count, like the original */
    *done = k;
    return dos(r);
}

int vffs_lseek(int handle, int whence, int offset, int *pos)    /* 0091b690 */
{
    int i = slot_of(handle), at;
    FRESULT r;
    if (i < 0 || slot[i].folder)
        return i < 0 ? 6 : 5;
    if (whence > 2)
        return 1;
    at = offset + (whence == 1 ? (int)f_tell(&slot[i].file) : whence == 2 ? (int)f_size(&slot[i].file) : 0);
    r = f_lseek(&slot[i].file, at < 0 ? 0 : at);
    if (pos)
        *pos = f_tell(&slot[i].file);
    return dos(r);
}

int vffs_close(int handle)                          /* 0091b140 */
{
    int i = slot_of(handle);
    FRESULT r = FR_OK;
    if (i < 0)
        return 6;
    if (!slot[i].folder)
        r = f_close(&slot[i].file);
    slot[i].handle = 0;
    return dos(r);
}

int vffs_unlink(const char *path)                   /* 00919be4 */
{
    static FILINFO f;
    const TCHAR *p = path_of(path, 80);
    FRESULT r = f_stat(p, &f);
    if (r == FR_OK && (f.fattrib & AM_DIR))
        return 5;                                   /* f_unlink would remove an empty folder */
    return dos(r == FR_OK ? f_unlink(p) : r);
}

int vffs_mkdir(const char *path) { return dos(f_mkdir(path_of(path, 80))); }                                   /* 0091c578 */
int vffs_rename(const char *a, const char *b) { return dos(f_rename(path_of(a, 80), path_of(b, 80))); }        /* 0091bac0 */

/* "NAME.EXT" or a pattern as 11 characters; * becomes ? to the end of its part */
static void to83(u8 *to, const TCHAR *s)
{
    u32 i = 0, end = 8;
    for (; i < 11; i++)
        to[i] = ' ';
    for (i = 0; *s; s++) {
        TCHAR c = *s >= 'a' && *s <= 'z' ? *s - 32 : *s;
        if (c == '.')
            i = 8, end = 11;
        else if (c == '*')
            while (i < end)
                to[i++] = '?';
        else if (i < end)
            to[i++] = c;
    }
}

/* The name as the original shows it. FatFs gives a file whose 8.3 name contains a blank or lower case a long name as well; that one is right if it has
   the form 8.3, otherwise only the short name (SONGOF~1.MP3) fits. */
static const TCHAR *name_of(const FILINFO *f)
{
    u32 i, base = 0, ext = 0, dot = 0;
    if (!f->altname[0])
        return f->fname;
    for (i = 0; f->fname[i]; i++) {
        if (f->fname[i] > 0x7E || (f->fname[i] == '.' && dot++))
            return f->altname;
        if (f->fname[i] != '.')
            *(dot ? &ext : &base) += 1;
    }
    return base && base <= 8 && ext <= 3 ? f->fname : f->altname;
}

int vffs_find_next(u8 *b)                           /* 00000cd4 */
{
    static FILINFO f;
    u8 name[11];
    for (;;) {
        FRESULT r = f_readdir(&find_dir, &f);
        const TCHAR *s = name_of(&f);
        u32 i;
        if (r != FR_OK)
            return dos(r);
        if (!f.fname[0])
            return 0x12;
        if (f.fattrib & ~find_attr & (AM_HID | AM_SYS | AM_DIR))
            continue;
        to83(name, s);
        for (i = 0; i < 11 && (find_mask[i] == '?' || find_mask[i] == name[i]); i++)
            ;
        if (i < 11)
            continue;
        b[0x15] = f.fattrib;
        *(u16 *)(b + 0x16) = f.ftime;
        *(u16 *)(b + 0x18) = f.fdate;
        *(u32 *)(b + 0x1C) = f.fsize;
        for (i = 0; i < 12 && s[i]; i++)
            b[0x20 + i] = s[i] >= 'a' && s[i] <= 'z' ? s[i] - 32 : s[i];
        b[0x20 + i] = 0;
        return 0;
    }
}

int vffs_find_first(const char *pattern, int attr, u8 *b)       /* 0091d08c */
{
    u32 i, cut = 0;
    FRESULT r;
    for (i = 0; pattern[i]; i++)
        if (pattern[i] == '\\')
            cut = i;
    find_attr = attr;
    to83(find_mask, path_of(pattern + (cut ? cut + 1 : pattern[1] == ':' ? 2 : 0), 80));
    r = f_opendir(&find_dir, path_of(pattern, cut));
    return r == FR_OK ? vffs_find_next(b) : dos(r);
}

/* 0091ca78. The caller multiplies clusters x sectors x bytes in 32 bits and wants to know whether at most 6 MB fit. FatFs would read the whole FAT if the
   card's FSINFO sector is not filled in (7600 sectors for 32 GB), so count only until there is enough. */
u32 vffs_get_free(int drive, u16 *bps, u32 *nfree, u32 *total)
{
    static u32 fat[1024];
    static const TCHAR root[] = {0};
    FATFS *fs;
    DWORD n = 0;
    u32 size, limit, s, i;
    if (!ffs_fs.fs_type && f_mount(&ffs_fs, root, 1) != FR_OK)
        return 0xFFFF;
    size = ffs_fs.csize * 512u;
    limit = ENOUGH / size;
    if (ffs_fs.free_clst <= ffs_fs.n_fatent - 2 || ffs_fs.fs_type == FS_FAT12) {
        if (f_getfree(root, &n, &fs) != FR_OK)
            return 0xFFFF;
    } else {
        for (s = 0; s < ffs_fs.fsize && n < limit; s += 8) {
            u32 k = ffs_fs.fsize - s < 8 ? ffs_fs.fsize - s : 8;
            if (disk_read(0, (u8 *)fat, ffs_fs.fatbase + s, k) != RES_OK)
                return 0xFFFF;
            if (ffs_fs.fs_type == FS_FAT32) {
                for (i = 0; i < k * 128 && s * 128 + i < ffs_fs.n_fatent; i++)
                    n += (fat[i] & 0x0FFFFFFF) == 0;
            } else
                for (i = 0; i < k * 256 && s * 256 + i < ffs_fs.n_fatent; i++)
                    n += ((u16 *)fat)[i] == 0;
        }
    }
    if (n > limit)
        n = limit;
    if (bps)
        *bps = 512;
    if (nfree)
        *nfree = n;
    if (total)
        *total = ffs_fs.n_fatent - 2 < limit ? ffs_fs.n_fatent - 2 : limit;
    return ffs_fs.csize;
}
