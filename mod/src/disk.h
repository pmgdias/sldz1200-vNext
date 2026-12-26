#ifndef DISK_H
#define DISK_H
#include "fatfs/ff.h"
/* where a file or folder lies. flat = exFAT only: in one piece, and the FAT says nothing about it */
struct place { DWORD cluster, size; BYTE flat; };
FRESULT disk_open_folder(DIR *d, FATFS *fs, const struct place *at);
FRESULT disk_next(DIR *d, FILINFO *f, struct place *at);
FRESULT disk_open_file(FIL *f, FATFS *fs, const struct place *at);
int disk_link_map(FIL *f, DWORD *map, UINT items);
extern FATFS card_fs;
#endif
