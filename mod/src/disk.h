#ifndef DISK_H
#define DISK_H
#include "fatfs/ff.h"
FRESULT disk_open_folder(DIR *d, FATFS *fs, DWORD cluster);
FRESULT disk_next(DIR *d, FILINFO *f, DWORD *cluster);
FRESULT disk_open_file(FIL *f, FATFS *fs, DWORD cluster, FSIZE_t size);
int disk_link_map(FIL *f, DWORD *map, UINT items);
extern FATFS card_fs;
#endif
