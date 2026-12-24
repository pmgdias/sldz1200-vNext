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

DRESULT disk_ioctl(BYTE drive, BYTE cmd, void *buf) { return RES_OK; }

/* cluster 0 = root folder */
FRESULT disk_open_folder(DIR *d, FATFS *fs, DWORD cluster)
{
    memset(d, 0, sizeof *d);
    d->obj.fs = fs;
    d->obj.id = fs->id;
    d->obj.sclust = cluster;
    return dir_sdi(d, 0);
}

FRESULT disk_next(DIR *d, FILINFO *f, DWORD *cluster)
{
    FATFS *fs;
    FRESULT r = validate(&d->obj, &fs);
    DEF_NAMEBUFF

    f->fname[0] = 0;
    if (r != FR_OK)
        return r;
    INIT_NAMEBUFF(fs);
    r = DIR_READ_FILE(d);
    if (r == FR_OK) {
        get_fileinfo(d, f);
        *cluster = ld_clust(fs, d->dir);
        r = dir_next(d, 0);
    }
    if (r == FR_NO_FILE)
        r = FR_OK;
    return r;
}

FRESULT disk_open_file(FIL *f, FATFS *fs, DWORD cluster, FSIZE_t size)
{
    memset(f, 0, sizeof *f);
    f->obj.fs = fs;
    f->obj.id = fs->id;
    f->obj.sclust = cluster;
    f->obj.objsize = size;
    f->flag = FA_READ;
    return FR_OK;
}

/* Lists the runs of clusters of a file in the form that FatFs uses for fast seeking. The library's own function (f_lseek with CREATE_LINKMAP) never ends
   if the chain runs in a circle on a damaged card; this one stops at the size of the file. Returns 0 if there are more runs than fit into the map. */
int disk_link_map(FIL *f, DWORD *map, UINT items)
{
    FATFS *fs = f->obj.fs;
    DWORD size = fs->csize * 512, left = f->obj.objsize / size + (f->obj.objsize % size != 0), c = f->obj.sclust, used = 1;

    f->cltbl = 0;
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
