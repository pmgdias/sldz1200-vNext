/* FatFs, compiled as part of this file, plus functions that open files and folders by their first cluster.
   The library itself is unchanged; see fatfs/LICENSE.txt. */
#include "vnext.h"
#include "fatfs/ff.c"
#include "fatfs/diskio.h"
#include "disk.h"

DSTATUS disk_status(BYTE drive) { return 0; }
DSTATUS disk_initialize(BYTE drive) { return 0; }       /* card_start has done it */

DRESULT disk_read(BYTE drive, BYTE *buf, LBA_t sector, UINT count)
{
    static u32 bounce[128];
    if (((u32)buf & 1) == 0)
        return card_read(sector, buf, count) ? RES_ERROR : RES_OK;
    for (; count; count--, sector++, buf += 512) {
        if (card_read(sector, bounce, 1))
            return RES_ERROR;
        memcpy(buf, bounce, 512);
    }
    return RES_OK;
}

/* only while storage.c creates its files: at other times the driver refuses */
DRESULT disk_write(BYTE drive, const BYTE *buf, LBA_t sector, UINT count)
{
    static u32 bounce[128];
    if (((u32)buf & 1) == 0)
        return card_write(sector, buf, count) ? RES_ERROR : RES_OK;
    for (; count; count--, sector++, buf += 512) {
        memcpy(bounce, buf, 512);
        if (card_write(sector, bounce, 1))
            return RES_ERROR;
    }
    return RES_OK;
}

DRESULT disk_ioctl(BYTE drive, BYTE cmd, void *buf) { return RES_OK; }

static void open_object(FFOBJID *o, FATFS *fs, const struct place *at)
{
    o->fs = fs;
    o->id = fs->id;
    o->sclust = at->cluster;
    o->objsize = at->size;
    o->stat = at->flat ? 2 : 0;
}

/* A folder of an exFAT card may have 256 MB, so on a damaged card, where its clusters run in a circle, the library would read for minutes. 2 MB is the limit of FAT32 */
#define FOLDER_LIMIT 0x200000
static int ends(DIR *d, FATFS *fs)
{
    DWORD c = d->clust, n = FOLDER_LIMIT / 512 / fs->csize + 1;
    if (fs->fs_type != FS_EXFAT || d->obj.stat == 2)
        return 1;
    while (n--) {
        c = get_fat(&d->obj, c);
        if (c < 2 || c >= fs->n_fatent)
            return 1;                                   /* the end, or an error that the library finds, too */
    }
    return 0;
}

/* cluster 0 = root folder */
FRESULT disk_open_folder(DIR *d, FATFS *fs, const struct place *at)
{
    FRESULT r;
    memset(d, 0, sizeof *d);
    open_object(&d->obj, fs, at);
    r = dir_sdi(d, 0);
    return r == FR_OK && !ends(d, fs) ? FR_INT_ERR : r;
}

FRESULT disk_next(DIR *d, FILINFO *f, struct place *at)
{
    FATFS *fs;
    FRESULT r = validate(&d->obj, &fs);
    DEF_NAMEBUFF

    f->fname[0] = 0;
    if (r != FR_OK)
        return r;
    INIT_NAMEBUFF(fs);
    r = DIR_READ_FILE(d);
    while (r == FR_INT_ERR && fs->fs_type == FS_EXFAT && dir_sdi(d, d->dptr + SZDIRE) == FR_OK)
        r = DIR_READ_FILE(d);                           /* A damaged entry, where the library gives up the folder. On other cards it goes on with the next one itself */
    if (r == FR_OK) {
        get_fileinfo(d, f);
        if (fs->fs_type == FS_EXFAT) {
            QWORD size = ld_64(fs->dirbuf + XDIR_FileSize);
            at->cluster = ld_32(fs->dirbuf + XDIR_FstClus);
            at->size = size >> 32 ? 0xFFFFFFFF : size;
            at->flat = (fs->dirbuf[XDIR_GenFlags] & 2) != 0;
        } else {
            at->cluster = ld_clust(fs, d->dir);
            at->size = f->fsize;
            at->flat = 0;
        }
        r = dir_next(d, 0);
    }
    if (r == FR_NO_FILE)
        r = FR_OK;
    return r;
}

FRESULT disk_open_file(FIL *f, FATFS *fs, const struct place *at)
{
    memset(f, 0, sizeof *f);
    open_object(&f->obj, fs, at);
    f->flag = FA_READ;
    return FR_OK;
}

/* Lists the runs of clusters of a file in the form that FatFs uses for fast seeking. The library's own function (f_lseek with CREATE_LINKMAP) never ends
   if the chain runs in a circle on a damaged card; this one stops at the size of the file. Returns 0 if there are more runs than fit into the map. */
int disk_link_map(FIL *f, DWORD *map, UINT items)
{
    FATFS *fs = f->obj.fs;
    DWORD size = fs->csize * 512, bytes = f->obj.objsize, left = bytes / size + (bytes % size != 0), c = f->obj.sclust, used = 1;      /* files are smaller than 4 GB */

    f->cltbl = 0;
    if (f->obj.stat == 2 && left && c >= 2 && left <= fs->n_fatent - c) {       /* one run */
        map[0] = 4;
        map[1] = left;
        map[2] = c;
        map[3] = 0;
        f->cltbl = map;
        return 1;
    }
    while (left && c >= 2 && c < fs->n_fatent) {
        DWORD first = c, n = 0;
        do {
            n++;
            c = --left ? get_fat(&f->obj, c) : 0;
        } while (left && c == first + n);
        if (used + 3 > items)
            return 0;
        map[used++] = n;
        map[used++] = first;
    }
    map[used] = 0;
    map[0] = used + 1;
    f->cltbl = map;
    return 1;
}
