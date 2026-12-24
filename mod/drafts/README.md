# Drafts

Nothing in this folder is part of the firmware, and `build.py` does not use it.

## `ffs_on_fatfs.c`: sample pads and panel data on large cards

Fourteen functions that take the place of the original file system for the unit's own files and pass the work on to FatFs. In a separate experiment the original program ran with them in an emulator: a complete session of
file commands gave the same answers and data as the original, on FAT12, FAT16 and FAT32 up to 64 GB.

**It writes to cards and is not finished.** Still missing:

| What | Why |
|---|---|
| Ask the driver whether the card has been changed (request 0D) in every function that takes a path, and in the one for free space, and mount again | **without it, data can get onto the wrong card** |
| The lock around every function | the MP3 player uses the same card and the same library |
| A write function in `src/sdcard.c` | there is deliberately none today |
| FatFs with writing: `FF_FS_READONLY 0` | about 6 KB more code |
| Hooks for 14 functions, two of them in internal RAM | `offset()` in `build.py` does not know that area |
| `vn_sdp_block_request` must no longer refuse large cards | it protects them today |

Exact behaviour of every function, first words and file offsets: [working notes](../../analysis/notes/md_ffs.md), section 8, and the corrections at their end.
