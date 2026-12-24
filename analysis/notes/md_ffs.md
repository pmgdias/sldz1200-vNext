# MD application: the FFS file system (and the second half of the SD-Audio library's FAT code)

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Range: `md_app` 00914fdc-0091b877 (96 functions), names in `md_ffs.csv`. The rest of FFS is named in `md_files.csv` (0091b878-0091e530) and `md_iram.csv` (000001f0-00001698) but described here too.

How to read this file:

* Addresses are `md_app`. Addresses, error codes, offsets and attributes are hexadecimal; sizes, counts and times are decimal.
* **[run]** = the firmware's own code was run in an emulator and did what is described. The card contents were checked with an independent FAT reader. Statements without a mark were read from the code. "Inferred" goes beyond the code.
* The range contains **two unrelated libraries**. 00914fdc-009178d8 belongs to SD-Audio (error codes A0xx, section 10). FFS starts at 00917d8c.

## 1. In short

| Question | Answer |
|---|---|
| What is FFS used for? | Only the unit's own files on the card (sample pads, panel data, test file) and three service functions. SD-Audio has its own FAT code; plain MP3 files use neither |
| How large is its interface? | **16 functions and not a single variable.** 12 of them are enough for sample pads and panel data [run] |
| Can it be replaced without touching the callers? | **Yes, tested.** 14 small functions over FatFs gave the same replies and data as the original for a complete session, on FAT12, FAT16 and FAT32 cards up to 64 GB [run]. Section 8 |
| What limits it to FAT12/FAT16 and 2 GB? | Nine functions that know the layout of a FAT (section 7). Sector numbers are 32 bits everywhere else |
| Can FAT32 be added inside FFS? | Yes. With eight of the nine replaced by models (the ninth only counts free space), all other original code read and wrote a 32 GB FAT32 volume correctly [run]. Section 7.3 says why replacing FFS at its interface is the better way |
| Can new code scan folders and read files with it? | Yes, on cards up to 2 GB, 8.3 names only: section 4 |
| Biggest trap | **`ffs_write` sets the file size to position + count.** Changing bytes in the middle of a file cuts off the rest (section 5) |

## 2. Where everything is

| Range | Contents |
|---|---|
| 000001f0-000016bf | FFS: reading, directory search, string helpers. Runs in internal RAM, copied from flash 001347c0 at start-up |
| 00917d8c-0091b877 | FFS: mount, paths, buffers, FAT, create, open, write, close, delete, seek |
| 0091b878-0091e53b | FFS: rename, folders, find first, free space, dates; porting layer 0091d9c8-0091e530 |
| 00d885f0-00d8d350 | all of its RAM, 19.8 KB |
| 00914fdc-0091721f, 009178d8 | SD-Audio library, second half of its FAT code |

Free space: 000016c0-000017ff (320 bytes of internal RAM), 00917220-009178d7 (1,720), 009178ec-00917d8b (1,184) and 0091e53c-0091ea7f (1,348) hold 276 entry stubs for 16-bit code (`bx pc`, `nop`, then a jump to the
real function). The program has no 16-bit code and nothing refers to them.

FFS calls only three things outside itself: `sdp_block_request` (0092a9c4, the polled SD driver), `memcpy` (00936138) and the division helpers (00936794, 00936964) [run]. The unused self-test also calls `memset`.

## 3. The interface

All functions return 0 or a DOS error code (section 9), unless stated. They need a valid stack and nothing else: no interrupt, no kernel service.

| Address | Prototype | Notes |
|---|---|---|
| 0091ca10 | `int ffs_reset(void)` | starts the card with the polled driver, then `ffs_init`. 0.38 s. **Always 1**, even without a card |
| 00917fd0 | `int ffs_init(void)` | builds all tables, mounts A:. Drops open files, buffers (unwritten ones too) and current directory. **Always 1** |
| 0091a518 | `int ffs_open(char *path, uint mode, int *handle)` | mode 0 read, 1 write, 2 both, C directory, D directory with deleted entries. The file must exist |
| 0091a0dc | `int ffs_creat(char *path, uint attr, int *handle)` | new file, or existing file cut to 0 bytes; opened for reading and writing. attr: 1, 2, 4, 20 or 0 |
| 000006c8 | `int ffs_read(int handle, void *buf, uint count, ushort *done)` | count is used as 16 bits: at most 65535. End of file: returns 0, `*done` < count |
| 0091a794 | `int ffs_write(int handle, void *buf, uint count, ushort *done)` | at most 65535. Full card: returns 0, `*done` < count. count 0 cuts the file at the current position |
| 0091b690 | `int ffs_lseek(int handle, int whence, int offset, int *pos)` | whence 0 start, 1 current, 2 end. pos may be 0 |
| 0091b140 | `int ffs_close(int handle)` | writes size and last sector. After an error the handle stays open |
| 00919be4 | `int ffs_unlink(char *path)` | files only |
| 0091bac0 | `int ffs_rename(char *old, char *new)` | also moves files to another folder; the new name needs its full path |
| 0091c578 | `int ffs_mkdir(char *path)` | one level; 5 if it exists |
| 0091b878 | `int ffs_rmdir(char *path)` | must be empty |
| 0091d08c | `int ffs_find_first(char *pattern, int attr, uchar *block)` | first match; 12 = nothing found |
| 00000cd4 | `int ffs_find_next(uchar *block)` | next match; 12 = end |
| 0091ca78 | `uint ffs_get_free(int drive, ushort *bps, uint *free, uint *total)` | returns sectors per cluster, FFFF on error; drive 0 = A: |
| 0091b4b8 | `int ffs_set_attr(char *path, uint attr)` | directory and label bit must stay as they are |
| 0091cf40 | `int ffs_get_attr(char *path, ushort *attr)` | |
| 0091d9c8 | `int ffs_dev_command(int op, uint sector, uint count, void *buf)` | raw sectors, see `md_files.md` section 8 |

Paths: `A:\DIR\NAME.EXT`. The drive may be missing. The separator is the backslash only; a slash gives error 3 [run]. Lower case is accepted. Parts longer than 8.3 are cut without an error; a long file name on the card is found only under its short
name (`SONGOF~1.MP3`). A directory path may have 63 characters. `A:` and `A:\` name the root directory for mode C [run].

**Find block**, 30 bytes, one per search, memory of the caller:

| Offset | Meaning |
|---|---|
| 00-14 | state of the search with a checksum; do not touch |
| 15 | attributes: 1 read-only, 2 hidden, 4 system, 8 label, 10 directory, 20 archive |
| 16, 18 | DOS time and date, ushort |
| 1C | size, uint |
| 20 | name, `NAME.EXT` in upper case with a zero, 13 bytes |

The state is completely in the block, so searches can be nested and files can be read in between [run]. Every call follows the cluster chain of the folder again from the start, which only matters for very large folders.

`attr` of `ffs_find_first`: 0 = ordinary files (archive and read-only included), +2 hidden, +4 system, +10 folders as well; exactly 8 = only the volume label. With +10, `..` of a subfolder is returned, `.` is not [run]. Pattern `*.MP3` works, `*` alone finds
only names without an extension [run].

**Reserved names.** NULL, CON, AUX, PRN, CLOCK$, CLOCK, AUX1, AUX2 and COM1-COM4 cannot be created, with any extension (error 3). Such a file made on a PC can be opened. The list (00d8b828) lacks NUL and LPT1.

## 4. Using it from new code

```c
uchar b[0x30];  int h, r;  ushort got;

ffs_reset();                                              /* once after any other driver used the card */
r = ffs_find_first("A:\\MUSIC\\*.MP3", 0, b);             /* also the test whether the card is usable  */
while (r == 0) {                                          /* name at b+20h, size at b+1Ch              */
    ...
    r = ffs_find_next(b);
}                                                         /* r = 12h: end; anything else: error        */

if (ffs_open("A:\\MUSIC\\TRACK01.MP3", 0, &h) == 0) {
    ffs_lseek(h, 0, pos, 0);                              /* costs nothing, the read does the work     */
    r = ffs_read(h, buf, 0x8000, &got);
    ffs_close(h);
}
```

**What must be true before the first call**

1. `main_init_system` and the card detection (0092ad3c) have run. FFS itself needs no other preparation: `ffs_reset` sets every table and variable it uses.
2. The card belongs to the polled driver. SD-Audio uses the same controller with another driver; the hand-over is described in `md_files.md` section 5. After SD-Audio or any other driver has used the card, call `ffs_reset`.
3. The buffer address must be even (the driver copies halfwords).

**Who may call it, and what it blocks.** Any task, never an interrupt handler. FFS calls no kernel function and does not wait for anything: the driver polls the controller and keeps the CPU busy until the transfer is done. Other tasks of the same priority get their
1 ms time slices.

**Not re-entrant, no locking.** Paths, the work file entry, the block request, the error variables and the 20 sector buffers exist once in static RAM. Two tasks inside FFS at the same time will corrupt each other's work and can write to the wrong sector (inferred from the shared variables). The original firmware
avoids this only because SC sends one command at a time. New code needs one semaphore around **every** call, also the original ones: hook them at the addresses of section 8. One call can hold the semaphore for up to 0.5 s (table below).

**Limits**

| What | Limit |
|---|---|
| Open files | 20 in total; error 4 for the next. Handles count up from 1 after every `ffs_init` and are never 0 [run] |
| Bytes per read or write | 65535. Good size: 32768, starting at a multiple of 512 |
| Position | below 2 GB, signed |
| Sector buffers | 20 x 512 bytes, least recently used first, for FAT, folders and partial sectors |
| Stack | 436 bytes with the driver, found for `ffs_write` [run]. Allow 600, plus what interrupts need |
| Volume | first partition only, 512-byte sectors, clusters of 512 bytes to 32 KB, FAT12 or FAT16 |

**Cost of a call** (32 KB clusters, 100 files per folder) [run]:

| Call | Instructions | Card requests |
|---|---|---|
| `ffs_find_first` in a folder with 100 files | 30,000 | 0-8 |
| `ffs_find_next` | 1,400-1,700 per directory entry looked at | 1 per 16 entries |
| `ffs_open` | about 500 per entry in front of the file | 1 per 16 entries not in a buffer |
| `ffs_read`, 65535 bytes | 7,000 | 1 per cluster touched, +1 for a partial first or last sector |
| `ffs_get_free`, first time | 4.2 million | 80 for a FAT of 239 sectors: 0.5 s. Later calls: none |
| `ffs_creat` | 54,000 | 2 |
| `ffs_mkdir` | 65,000 | 38 (clears a whole cluster, 2 sectors at a time) |
| `ffs_reset` | 1,800 | 2, plus the card start-up: 0.38 s |

A long file name takes extra entries: a folder with 1000 long names has about 4000 entries, that is 250 requests or 1 to 1.5 s for a scan.

**Seeking.** `ffs_lseek` only stores the position. Every `ffs_read` and `ffs_write` then follows the cluster chain **from the first cluster**, 107 instructions per cluster [run], and reads the FAT sectors that are not in the buffers:

| File, cluster size | Position | Instructions per call | Extra FAT requests |
|---|---|---|---|
| 10 MB, 32 KB | end | 34,000 | 0 |
| 100 MB, 32 KB | end | 341,000 | 0 |
| 200 MB, 32 KB | end | 686,000 | 26 |
| 100 MB, 4 KB | middle | 1,372,000 | 51 |
| 100 MB, 4 KB | end | 2,743,000 | 101 |

The extra requests appear on **every** call once the chain needs more than about 20 FAT sectors (5,120 clusters in FAT16), because the buffers are then always replaced before they are needed again. For MP3 files on cards with 16 or 32 KB clusters none of this matters. For
sequential reading of large files on cards with small clusters, read big pieces or keep an own list of the clusters.

**Speed** with the original SD driver, in KB/s, for one or two block buffers in the SD controller (which of the two is true is not known) [run, time model of `md_files.md`]:

| Cluster | 2 KB per call | 16 KB | 32 KB | 65,024 bytes |
|---|---|---|---|---|
| 4 KB | 199 / 310 | 222 / 394 | 222 / 397 | 220 / 392 |
| 8 KB | 200 / 332 | 235 / 443 | 235 / 443 | 233 / 434 |
| 16 KB | 200 / 332 | 242 / 469 | 242 / 469 | 240 / 459 |
| 32 KB | 200 / 332 | 242 / 469 | 246 / 483 | 244 / 473 |

Writing: about 245 KB/s. The driver is the limit, not FFS: it needs 1 to 2 ms per sector and about 4 ms per request. FFS never joins neighbouring clusters, so small clusters cost more requests. A 320 kbps stream needs 40 KB/s. While it reads,
the driver uses all the CPU time of its task.

## 5. Behaviour that is easy to get wrong

All [run], except where noted.

1. **Writing always ends the file.** 0091ab98 stores position + count as the new size without looking at the old one. Writing 5 bytes at 600 into a file of 100,000 bytes leaves a file of 605 bytes that still owns its 13 clusters. Appending to it afterwards builds a new chain
   behind the first cluster and 12 clusters are lost for good. Safe uses: write a new file from start to end, or append at the end of a file. The firmware only does the first.
2. **A full card is not an error.** `ffs_write` returns 0 and a smaller `*done`. Always compare.
3. **The card shows size 0 until `ffs_close`.** Data and FAT are written by `ffs_write`, the size only by `ffs_close`. If the card is pulled out before, the file is empty and its clusters are lost.
4. **The result of `ffs_reset` and `ffs_init` says nothing.** Without a card they return 1. The next call that takes a path tries to mount again and reports the error.
5. **Reading, writing, seeking and closing do not notice a changed card.** Only calls with a path do (0091e1bc). After a swap an open handle reads the other card's sectors without an error, because the driver starts the new card at the first read. If the file had been written before,
   the following `ffs_close` then puts its directory entry **onto the other card** (two sectors overwritten in the test). A write directly after the swap fails with 1F. Calls with a path give 22 until everything is closed or `ffs_init` is called. New code should drop its handles as soon as
   the card-change flag is set.
6. **No protection of open files.** Only delete, rename, rmdir and set_attr look for open files (error 5). `ffs_creat` empties a file that is open somewhere else.
7. **`ffs_init` invalidates all handles**, and the file service calls it after every failed create, delete, mkdir, rename and after a write error. New code that keeps a file open must expect error 6 and open it again.
8. `ffs_creat` with all 20 handles in use returns 4 but has already created the new file or emptied the existing one.
9. A write behind the end of the file leaves the old contents of the clusters, that is parts of deleted files, in the gap.
10. A damaged chain that ends early gives a short read without an error; one that runs into a free entry gives 1A. `ffs_creat` on a file with a damaged chain fails with 1A every time. `ffs_unlink` also returns 1A, but the entry is gone, so delete first and then create.
11. All new files get date and time 0, because `ffs_clock_hook` (00d8b758) is 0. A function there that returns DOS date << 16 | time would give real time stamps (read from the code).
12. There are no retries. `ffs_error_hook` (00d8b75c), meant for a "retry?" question to the user, is 0.

## 6. How it works inside

```
open creat read write close lseek unlink rename mkdir rmdir find_first find_next get_free set_attr
  |  ffs_select_drive (card changed? current directory)      ffs_file_from_handle
  |  ffs_path_lookup -> ffs_parse_component -> ffs_dir_lookup -> ffs_dir_scan_sectors
  |  ffs_fat_get_entry, _set_entry, _find_free, _append_run, _free_chain, _flush
  |  ffs_buf_read, ffs_buf_write, ffs_buf_flush ...           20 sector buffers
  +- ffs_disk_io (0091875c)                                   sectors relative to the partition
       ffs_dev_read, ffs_dev_write, ffs_dev_read_boot         + ffs_partition_start
         sdp_block_request (0092a9c4)                         absolute sectors
```

**Volume block** (8C bytes, one, 00d88618)

| Offset | Type | Meaning |
|---|---|---|
| 00 | uchar | drive, 0 = A: |
| 02 | uchar | bit 7 FAT12, bit 6 FAT16, bit 1 write protected, bit 0 card changed: mount again at the next path |
| 03 | uchar | number of open files |
| 04, 06 | ushort, uchar | bytes per sector, sectors per cluster |
| 08, 0A, 0C | ushort, uchar, uint | reserved sectors, FAT copies, root directory entries |
| 10, 14, 16 | uint, uchar, ushort | sectors of the volume, media byte, sectors per FAT |
| 18, 1C | uint, char[11] | serial number, label |
| 2C, 30, 34, 38 | uint | first sector of FAT 1, root directory, data; end |
| 3C | uint | free clusters, FFFFFFFF = not counted yet |
| 40 | uint | where to look for the next free cluster |
| 44 | uint | clusters + 2 |
| 48, 4C | uint, char[64] | current directory: first cluster, path with 01 as separator (5C can be half of a Shift-JIS character) |

**File entry** (40 bytes, 20 of them, 00d88930)

| Offset | Type | Meaning |
|---|---|---|
| 00 | uchar | drive, FF = free |
| 02 | ushort | bit 0 may read, 1 may write, 3 directory, 2 with deleted entries, 9 data written, 15 directory entry must be written |
| 08, 13, 14 | char[11], uchar, uchar[10] | name, attributes, bytes C-15 of the directory entry |
| 1E, 20 | ushort | time, date |
| 24, 28, 2C | uint | first cluster, size, position |
| 30, 34, 38 | uint, uint, ushort | first cluster of the folder (0 = root), sector and offset of the directory entry |
| 3C | int | handle |

**Sector buffer** (20C bytes, 20 of them, 00d88e30): +0 next, +4 drive or FF, +5 bits 7-6 kind (1 FAT, 2 folder, 3 data), bit 1 not yet written, bit 0 valid; +8 sector, +C data.

**Order of writes.** `ffs_creat` writes the directory entry at once. `ffs_write` first takes all clusters it needs, writes both FAT copies, then the data; a partial last sector stays in a buffer. `ffs_close` writes the directory entry with the size, then all changed buffers.
`ffs_unlink` marks the entry first and frees the clusters afterwards, so an interruption only loses clusters. Two orders are less safe: `ffs_creat` on an existing file frees its clusters before it changes the entry, and `ffs_rename` to another folder writes the new entry before it
removes the old one. SC always deletes a file before it creates it again, which avoids the first case.

**Card change.** Calls with a path ask the driver (command D). "Changed" or "not known" with no open file: drop the buffers, mount. With open files: mount and compare BPB, serial number, label and FAT type with the old volume. Equal: go on, handles stay valid. Different: error 22 and the old
volume block is put back.

## 7. FAT12/FAT16 and 2 GB

### 7.1 Every place that assumes a small volume

| Function | Assumption | For FAT32 |
|---|---|---|
| 0091dc00 `ffs_dev_read_boot` | 16-bit FAT size (+16), type from the text at +36 when byte +26 is 29, else FAT12. **A FAT32 volume passes as FAT12** | read BPB32 |
| 00917d8c `ffs_mount_volume` | fixed root directory behind the FATs, 16-bit FAT size | root cluster, 32-bit FAT size |
| 00000354 `ffs_fat_get_entry` | 12- or 16-bit entries | 32-bit entries, 28 bits used |
| 009189c4 `ffs_dir_scan_sectors` | first cluster = 16 bits at +1A | add the high half at +14 |
| 00918c54 `ffs_dir_lookup` | root = fixed area | root = chain |
| 00000cd4 `ffs_find_next` | root = fixed area | root = chain |
| 00919638 `ffs_fat_set_entry` | 12- or 16-bit entries; sector number of the FAT cut to 16 bits | as above; keep the upper 4 bits |
| 00919f98 `ffs_file_to_dirent` | writes only the low half of the first cluster | high half at +14 |
| 0091ca78 `ffs_get_free` | reads the whole FAT as 12- or 16-bit entries; first FAT sector 16 bits | 32-bit entries or FSINFO |
| 00918b98 `ffs_mask_and_shift`, 00919d28 | cluster of at most 32 KB (16-bit arithmetic) | fine, FAT32 uses up to 32 KB on such cards |
| 0091c080 `ffs_dir_read` | 16-bit cluster, fixed root. No caller | - |
| 00922fc4 `usr_fs_get_space` (caller) | free space in bytes, 32 bits: wraps at 4 GB | let the replacement of `ffs_get_free` report at most 4 GB |

The 2 GB limit is not a check. It follows from FAT16 (65,524 clusters) and clusters of at most 32 KB. A volume with 64 KB clusters is refused with 1A at the mount; calls with a path then give 5 [run].

What FFS does with a FAT32 volume today: it mounts it as FAT12 with an empty root directory at the place of the first FAT. Listing gives 12 (empty), open 2, create and mkdir 5. It writes nothing [run], so the card is not damaged.

### 7.2 Adding FAT32 inside FFS

The first six rows are needed for reading, the next two for writing, the ninth for free space. With the first eight replaced by models in Python and **everything else original**, a 32 GB FAT32 volume (968,512 clusters) worked: list root and subfolders, open, read across a fragmented chain
up to sector 57,623,361, seek, create and write 300,000 bytes, nested mkdir, delete, rename [run, `t7_fat32.py`]. Everything between them carries cluster and sector numbers in 32 bits, and an unsuccessful search in the root leaves its last cluster in 00d8b748, so even a full root directory grows.

### 7.3 Which way to go

| | FAT32 inside FFS | FatFs behind the FFS calls |
|---|---|---|
| New code | nine functions that must keep the internal variables right (00d8b72c, 00d8b748, 00d8b74c, ffs_dirent) | 12 thin functions, section 8 |
| Risk | mistakes damage the card; the traps of section 5 stay | FatFs is widely used; `mod/` already contains it, read-only |
| Two file systems on one card at the same time | yes, FFS buffers and FatFs buffers do not know each other | no, one FatFs volume for player and file service |

**Recommendation: replace FFS at its interface, not inside.** For FAT12/FAT16 cards the original can stay behind the same hooks.

## 8. Specification for a replacement

### 8.1 Complete list of callers [run]

A complete session (create, write, bulk receive, read, bulk send, list, delete; 51 commands) entered FFS only at the 12 addresses marked "used". No code outside FFS read or wrote its RAM. The static search over all code and address words finds four more entry points.

| Function | Callers | Used by |
|---|---|---|
| `ffs_open` | 00922cc4 `usr_fs_open` (3 x: modes 0, 2, C); 00930030, 00930d7c | used; service |
| `ffs_creat` | 00922cc4 `usr_fs_open` | used |
| `ffs_read` | 00922b60 `usr_fs_read`, 00922e30 (dead); 00930030, 00930d7c | used; service |
| `ffs_write` | 009228c4 `usr_fwrite`, 00922c50 (dead) | used |
| `ffs_close` | 00922ea8 `usr_fs_close`; 00930030, 00930d7c | used; service |
| `ffs_unlink` | 00922ad4 `usr_fs_delete` | used |
| `ffs_mkdir` | 00922dec `usr_fs_mkdir` | used |
| `ffs_find_first` | 0091fc50 `usr_pnl_scan`, 00920a8c `usr_spd_scan`, 00922f58 (dead); 00930030, 00930dd8, 00930ea8 | used; service |
| `ffs_find_next` | 0091fc50, 00920a8c; 00930dd8 | used; service |
| `ffs_get_free` | 00922fc4 `usr_fs_get_space` | used |
| `ffs_init` | 00920630 `usr_pnl_read`, 00922a9c (dead), 00922ad4, 00922cc4, 00922dec, 00922ea8, 00922ef0 (dead) | used |
| `ffs_reset` | 0091ee7c `usr_before_sda_mount`, 0091fd4c `usr_pnl_find`, 00920630, 00920994 `usr_pnl_open`, 00921380 `usr_open_session` | used |
| `ffs_lseek` | 00930030; 009229a0, 009229e0, 00922a54 (all dead) | service only |
| `ffs_rename` | 00930d0c; 00922a9c (dead) | service only |
| `ffs_dev_command` | 00928b1c `fmt_format_card` (8 x) | format, command 0F |
| `ffs_set_attr` | 00922ef0 (dead) | nobody |

"Service" is link command 0F: 00930030 compares `DZ12MD.DAT` on the card with the flash, 00930d7c, 00930dd8, 00930ea8 and 00930d0c handle a factory key folder.

Calls come from task 1 (commands) and task 2 (bulk transfer in 00001800, `usr_before_sda_mount` 0091ee7c). Every path into FFS starts with `ffs_reset`: the file service calls it whenever its session flag 00d271d5 is not set, and a card change clears that flag.

### 8.2 What each function must do

The callers look at only four results: **0, 2 (not found), 13 (write protected), 15 (not ready)**. Every other value means "failed". C from read or write would be reported as "no file open" (-100); avoid it.

| Function | Must | Need not |
|---|---|---|
| `ffs_reset` | make the card and its volume usable after another driver used it; forget all handles | return anything useful |
| `ffs_init` | forget all handles, drop unwritten data, read the volume again. Is called after errors and at the start of command 0E, without `ffs_reset` | start the card |
| `ffs_open`, mode 0 | open an existing file for reading at position 0 and give a handle that is **not 0** (0 means "no file" in 00d4f13c) | |
| `ffs_open`, mode C | succeed if the path is a folder, fail if it is a file or missing. Is only used as "does this folder exist", followed by close. Must accept `A:` as the root | support reading the folder |
| `ffs_creat` | create or empty the file, attr is always 0 | |
| `ffs_read` | deliver up to 65535 bytes in order, 0 and a short `*done` at the end | seek |
| `ffs_write` | append up to 65535 bytes in order; on a full card 0 and a short `*done` | write anywhere but at the end |
| `ffs_close` | write everything. **Its result is ignored**, so an error here is lost | |
| `ffs_unlink` | delete a file; 2 if it does not exist (deleting a pad set tries all four `.SWV` files, present or not) | delete folders |
| `ffs_mkdir` | create one level | report "exists" in a special way: it is only called after mode C failed |
| `ffs_find_first`, `_next` | return 0 per match, attr 0, patterns `...\*.SPD` and `...\*.PNL`. The callers use **only the name at +20**: 8.3, upper case, with a zero. The block has 30 bytes, the caller's stack lies behind it | fill in size or date (service 00930030 reads +1C). Searches are never nested here |
| `ffs_get_free` | return sectors per cluster; `*bps`, `*free`, `*total`. The caller multiplies all three in 32 bits and asks only whether a file of at most 5.7 MB fits | be exact: any number below 4 GB that is right when space is short |

At most **one** file or folder is open at a time (00d4f13c); the service functions use one of their own. Paths arrive as `A:\PRIVATE\MEIGROUP\AVCN\DZ1200\NAME.EXT` or parts of it, without a backslash at the end.
Names can contain blanks and half-width katakana made elsewhere; the unit itself only produces A-Z, 0-9 and `_`.

### 8.3 Mapping to FatFs

| FFS | FatFs R0.16 | Watch out for |
|---|---|---|
| `ffs_open` 0 | `f_open(FA_READ)` | skip `A:`; the backslash is accepted as separator |
| `ffs_open` C | `f_opendir` + `f_closedir` | empty path = root |
| `ffs_creat` | `f_open(FA_CREATE_ALWAYS \| FA_WRITE)` | |
| `ffs_read`, `ffs_write`, `ffs_close` | `f_read`, `f_write`, `f_close` | same meaning of a short count, also on a full card |
| `ffs_unlink` | `f_unlink` | also deletes empty folders |
| `ffs_mkdir` | `f_mkdir` | |
| `ffs_find_*` | `f_opendir`, `f_readdir` and an own comparison | take `fname` if it has the form 8.3, else `altname`; keep the `DIR` in static RAM, it does not fit into the block |
| `ffs_get_free` | `f_getfree` | limit the result to less than 4 GB. **If the FSINFO sector is not filled in, FatFs reads the whole FAT**: 7,600 sectors on a 32 GB card. Better stop counting at 64 MB |
| `ffs_init` | `f_mount(fs, "", 1)` | |
| `ffs_reset` | start the card, then `f_mount` | |

Results: FR_OK 0; FR_NO_FILE 2; FR_NO_PATH, FR_INVALID_NAME 3; FR_WRITE_PROTECTED 13; FR_NOT_READY 15; FR_DISK_ERR 1F; FR_NO_FILESYSTEM 1A; everything else 5.

### 8.4 Where to hook

Every first instruction is a `stmdb sp!,{...}` and can be moved, so the original stays callable (the scheme of `mod/hooks.py`):

| Address | First word | Function | File offset in DZ12MD.DAT |
|---|---|---|---|
| 000006c8 | E92D4FF0 | `ffs_read` | 34C98 |
| 00000cd4 | E92D4FF0 | `ffs_find_next` | 352A4 |
| 00917fd0 | E92D4070 | `ffs_init` | 4F7F0 |
| 00919be4 | E92D40F0 | `ffs_unlink` | 51404 |
| 0091a0dc | E92D4FF0 | `ffs_creat` | 518FC |
| 0091a518 | E92D40F0 | `ffs_open` | 51D38 |
| 0091a794 | E92D4FF0 | `ffs_write` | 51FB4 |
| 0091b140 | E92D4070 | `ffs_close` | 52960 |
| 0091b690 | E92D4070 | `ffs_lseek` | 52EB0 |
| 0091bac0 | E92D4FF0 | `ffs_rename` | 532E0 |
| 0091c578 | E92D4FF0 | `ffs_mkdir` | 53D98 |
| 0091ca10 | E92D4000 | `ffs_reset` | 54230 |
| 0091ca78 | E92D4FF0 | `ffs_get_free` | 54298 |
| 0091d08c | E92D47F0 | `ffs_find_first` | 548AC |

* **The first two run in internal RAM.** Their file offset is address - 1F0 + 347C0. `offset()` in `mod/build.py` does not know this area and would give a wrong place.
* The original functions call each other: `ffs_reset` calls `ffs_init`, `ffs_find_first` calls `ffs_find_next`. If originals are kept for small cards, decide per call by a flag that is set in `ffs_reset` only.
* Instead of the entries one can change the address words that the file service loads: 0092304c write, 00923050 lseek, 00923054 rename, 00923058 init, 0092305c unlink, 00923060 read, 00923064 creat, 00923068 open, 0092306c mkdir, 00923070 close, 00923074 set_attr,
  00923078 find_first, 0092307c get_free, and 0092160c init, 00920c2c find_first, 00920c34 find_next, 0091fe44 and 00922330 reset. The service functions (0093xxxx) then keep using the original.

### 8.5 Around it

* Locking: section 4. If the MP3 player reads the same card through FatFs, both sides need the same semaphore.
* `usr_fs_close` ignores the result of `ffs_close`. A replacement can keep the error and return it from the next call, or SC reports a failed save as good.
* Command 0F (format) does not use the file system but raw sectors through `ffs_dev_command`. On a large card it must stay blocked (`md_files.md` 9.2).
* The write-protect switch must be reported before writing (`disk_status` with STA_PROTECT from bit 7 of 05100038), otherwise the user reads FAILED instead of the write-protect message.
* Without FFS its RAM (19.8 KB), its code (27.9 KB) and 5.6 KB of internal RAM are free.

### 8.6 The tested replacement

`work/md_ffs/dropin/ffs_on_fatfs.c` (295 lines) contains the 14 functions of 8.4; `board_stock.c` connects FatFs to a card. `t11_dropin.py` hooks them into the original program in the emulator and runs the command session of `md_files` and its script of difficult cards on both versions. Everything above the
hooks and the SD driver below them is original code; for SDHC the driver has the change of `md_files.md` 9.3.

| Card | Replies and data compared with the original on FAT16 | Volume checked afterwards |
|---|---|---|
| FAT16 122 MB, FAT12 15 MB, FAT32 1 GB (standard capacity) | same | clean |
| FAT32 32 GB SDHC, with and without a filled-in FSINFO sector | same | clean |
| FAT32 64 GB SDXC, 64 KB clusters | same | clean |
| write protected, full, root directory full, no file system, card pulled out and put back | same | - |

"Clean" = both FAT copies equal, no lost or shared clusters, chain lengths fit the sizes, FSINFO right. During the session not one instruction of the old library ran. Cost: 9 KB of code (FatFs with writing instead of read-only 6.3 KB, the functions 2.7 KB), 6.3 KB of RAM, stack 424 bytes. Creating a set on an empty 64 GB card takes
1.2 s, because each new folder clears a 64 KB cluster; SC waits 40 s.

One difference remains: a label with a **blank** gets a second, short name (`001ABD~1.SPD`), which stock firmware would show. The unit's own editor cannot enter a blank.

Steps for `mod/` (not done or tested there):

1. `ffconf.h`: `FF_FS_READONLY 0`. `disk.c`: `disk_write`, `disk_status` as in `board_stock.c`; `sdcard.c`: a write function. Today that file has no write command on purpose, which makes damage to a card impossible. This safety ends here, so it deserves its own tests first.
2. Take `ffs_on_fatfs.c`, use the existing `card_fs` instead of `ffs_fs`, put `lock()` and `unlock()` around the body of every function.
3. `vffs_reset`: start the card only if it is not running or the change flag is set.
4. `hooks.py`: the 14 lines of 8.4; `build.py`: extend `offset()` for 000001f0-00002fcf.
5. Keep the refusal in `vn_sdp_block_request`: it blocks formatting large cards.
6. For FAT12/FAT16 cards the hooks can go on to the original functions; decide in `ffs_reset` only.

## 9. Error codes

`ffs_errno` (00d8b760, halfword) keeps the last one; 00d8b762 where, 00d8b763 drive, 00d8b764 sector. Every successful call clears them.

| Code | Meaning | Code | Meaning |
|---|---|---|---|
| 1 | whence not 0, 1, 2 | 12 | no more files |
| 2 | file not found | 13 | write protected |
| 3 | path not found, bad or reserved name | 15 | not ready: card changed |
| 4 | all 20 handles in use | 16 | command not known (formatting) |
| 5 | exists, wrong kind, read-only, open, folder not empty, no room for a new entry | 1A | not a usable volume, damaged chain |
| 6 | bad handle | 1B | sector not found |
| C | bad open mode | 1D | write error |
| D | null pointer; no partition table | 1E | read error: no end of transfer |
| F | bad drive | 1F | any other card error, no card |
| 10 | current directory | 22 | another card while files are open |
| 11 | rename to another drive | | |

A missing card gives 1F, not 15 [run], so the service reports it as a general failure if the card is pulled out during a transfer.

00d8b762: low nibble 1 device name, 2 drive table, 3 bad path, 4 FAT chain, 5 argument, 8 mount, 9 read, A write; bits 7-6 kind of sector (1 FAT, 2 folder, 3 data); bit 4 "fail" from the error hook.

## 10. SD-Audio library, second half of the FAT code (00914fdc-009178d8)

Structures, error codes and the reading path are in `md_sda.md` sections 2 and 7, the first half (mount, open, read, listing, rename) in `md_fat.md`. This part holds the remaining public functions. Each exists twice, for the user area (volume 00d4f14c, type 1) and the protected area (00d4f250, type 2, extra argument area number 0-15), around one common function.

| Common | User | Protected | Purpose |
|---|---|---|---|
| 00915f3c | **00916190** | **0091620c** | seek; whence 1 start, 2 current, 4 end |
| 00916c04 | **00916cb0** | **00916c50** | close |
| 00916e14 | **00916e54** | **00916ea0** | unmount |
| 00915430 | 00915734 | 0091577c | open a folder for listing |
| 00916ad4 | 00916b8c | 00916b10 | close a listing |
| 00915a68 | 00915ad0 | 00915b20 | total and free sectors |
| - | 00916ff0 | 00917060 | position |
| 00916f04 | 00916f74 | 00916fa0 | attributes (the folder bit is masked out) |
| 0091651c, 00916d10 | 00916728, 00916d8c | 009166d0, 00916dc8 | set and get current directory |
| 00915da4 | 00915eb8 | 00915e60 | delete |
| 00914fdc | 0091533c | 00915398 | shorten |
| 009167a0 | 009168e8 | 00916924 | set attributes |
| 00916398 | 00916448 | 00916498 | write back open files |

* Only the bold ones, `sda_fs_init` (00917190), `sda_fs_get_clock` (0091711c) and 00915d08 can be reached in the product. The other functions of this part have no caller that runs.
* **Everything that would change the card is a stub**: sector write 0090d144, FAT entry 0090d620, FAT write 0090ef4c and 0090ef44, free chain 0090f1b4, directory write 0090f434. The functions around them are complete and return 0. Delete, shorten, rename and
  set_attr therefore report success and do nothing [run]. Do not use them. The only function that really writes is "overwrite" (009144e4, `md_fat.md`).
* 0091698c would resize the protected area with a real card command. Nothing calls it; keep it that way.
* The library must never be started with an SDHC card in the slot (`md_sd.md`, bug 1): `sda_fs_init` does not return.

## 11. Bugs and leftovers

1. Overwriting shortens the file, then loses clusters (section 5, 1).
2. `usr_fs_close` (00922ea8) ignores errors of `ffs_close`: the last sector and the size may be missing although SC was told that the save worked.
3. A changed card is not noticed by read, write and close, which can damage the other card (section 5, 5).
4. `ffs_creat` can empty an open file (section 5, 6), reports "no handle" after it has done so, and cannot replace a damaged file (section 5, 10).
5. `ffs_new_handle` goes on searching behind the end of the table if a number is in use. Harmless: it only reads RAM.
6. 00915f3c reads the volume through a handle before testing the handle for 0; 00915430 keeps a listing occupied after error A032.
7. Unused in FFS: `ffs_selftest_unused` (0091b308), `ffs_set_ftime` (0091b5ec), and in the second half rmdir, dir_read, get_attr, close_all, chdir, format and the date texts. The self-test works and returns 0, leaves `IMMUNITY.TST` in the root directory and one handle open [run]. Its 5,120-byte buffer
   00d8bf3c-00d8d33b is free RAM.
8. `ffs_dev_verify` (00d8b72a) would add flag 80 to every block request; nothing evaluates it.

## 12. Stored data and going back to stock

FFS keeps nothing in flash or EEPROM and writes no version, signature or cache to the card: only standard FAT structures. Cards written by a replacement can be read by v2.3 if the volume is FAT12 or FAT16 with clusters up to 32 KB, the names are 8.3 and the file has a short name entry. A FAT32 card looks
empty to v2.3 and is not changed by it, except by the format command. Lost clusters (section 5) are harmless for both; a PC's disk check returns them.

## 13. Corrections to other notes

* `md_iram.md` section 4: 0 is never a handle; the "20 open files" include folders opened with mode C. FAT32 is not refused (already corrected in `md_files.md`).
* `md_files.md` section 7, table of FFS calls: whence 2 (from the end) also exists. `ffs_write` cannot change the middle of a file.
* `md_files.csv`, `ffs_get_free`: the cut to 16 bits has no effect, because FAT16 has at most 65,524 clusters. It would matter after adding FAT32.
* `md_sda.md` section 7 does not list the current directory in the volume structure: +6C sector and +70 offset of its entry, +72 first cluster of the folder above, +74 its own first cluster, +76 path[64].

## 14. Tests

`work/md_ffs/`: `ffsemu.py` (library on a synthetic card), `t1_basic.py`, `t2_formats.py` (which volumes are accepted), `t3_api.py` (modes, handles, seek, masks), `t4_seek.py` (cost), `t5_write.py`, `t6_media.py` (card change, bad sectors, damaged chains), `t7_fat32.py` (section 7.2), `t9_api2.py`
(overwriting, sharing, stack), `t10_entry.py` (entry points used by the running file service), `t11_dropin.py` (section 8.6, 10 minutes), `t12_scan.py` (nested scans), `t13_speed.py`, `t14_swap.py` (swapped cards, damaged files), `t15_more.py` (handles used up, gaps), `outside.py` (static search for users), `hooktable.py` (section 8.4), `make_csv.py`. The SD-Audio half was tested in `work/md_fat/`.

## 15. Open questions

* Real times. All figures assume the time model of `md_files.md` (13.5 MHz SD clock). Nothing here was tried on a turntable.
* Purpose of the constant 67CD returned by 00917110.
* Whether the file service ever runs in tasks 1 and 2 at the same time. In the code a bulk transfer blocks command 10 in task 1, so it should not; it was not provoked in the emulator.

## Corrections by the second reader

* **section 4, rule 3; ffs_read 000006c8, ffs_write 0091a794, sdp_fifo_copy 00929f54** (wrong): The buffer address must be even (the driver copies halfwords).
  **Correct:** An even buffer is not enough: buffer address + file position must be even, so with an even buffer the position must be even too. After a partial first sector FFS gives the driver buffer + (512 - position mod 512). If that address is odd, the data are silently wrong and the call still returns 0. The example in section 4 (ffs_lseek to pos, then ffs_read of 8000h bytes) fails for every odd pos, for example MP3 data behind an ID3 tag of odd length. ffs_write has the same rule.
* **sections 8.2 and 8.6; ffs_check_media 00918108** (wrong): Section 8.2 lists what each replaced function must do. The tested replacement gives the same replies and data; 'One difference remains: a label with a blank'.
  **Correct:** One duty is missing: calls with a path, and ffs_get_free, must ask the driver whether the card was changed (command 0D) and mount again. The original does this in 00918108. The specification does not mention it and ffs_on_fatfs.c does not do it, so after a card change without a new ffs_reset it writes with the layout of the old card. Fix this before the code goes into mod/. The test output also shows a second difference, after another driver has restarted the card.
* **section 5, item 5; ffs_mount_volume 00917d8c** (overstated): After a swap, calls with a path give 22 until everything is closed or ffs_init is called.
  **Correct:** This holds only if the two volumes differ in BPB, serial number, label or FAT type. Two cards of the same size formatted by the unit itself are equal in all of these (serial number always four blanks, label NO NAME). FFS then takes the second card for the first, keeps the old sector buffers and writes them to the new card, without error 22.
* **section 5, item 4; code comment in section 4; md_ffs.csv row 00917fd0; ffs_check_media 00918108** (wrong): Without a card ffs_reset and ffs_init return 1; the next call that takes a path tries to mount again and reports the error. ffs_find_first is 'also the test whether the card is usable'.
  **Correct:** After ffs_reset or ffs_init a failed mount is neither repeated nor reported. Without a card, after one failed read of sector 0 or of the boot sector, or without a partition table, the volume looks like an empty card: ffs_find_first gives 12, ffs_open 2, ffs_creat 5, and ffs_get_free returns 0 sectors per cluster instead of FFFF. Reliable test after ffs_reset: the word at 00d8865c (volume+44h) is 0 if the mount failed. Or set ffs_errno to 0 before the call and read it afterwards.
* **section 8.1, last paragraph; flag 00d271d5** (wrong): Every path into FFS starts with ffs_reset: the file service calls it whenever its session flag 00d271d5 is not set, and a card change clears that flag.
  **Correct:** Only commands 0D, 0E and 14 (0091fd4c, 00920630, 00920994) test the flag before using FFS, and command 1B with argument 1 always calls ffs_reset. Commands 00, 01, 03, 04, 0B, 13, 1E, 1F and 20 call FFS without looking at the flag. That an ffs_reset came before them depends on SC sending 1B first. After a card change the flag is cleared, but nothing in the file service calls ffs_reset for these commands.
* **section 3, first sentence; ffs_find_next 00000f70-00000f7c, ffs_dev_command 0091d9c8** (wrong): All functions return 0 or a DOS error code (section 9), unless stated.
  **Correct:** Two exceptions are not stated. In a subfolder ffs_find_next returns FFFFFFFF instead of an error code when the card cannot be read. If the driver answered 30 it returns 0, which means 'next match', with the old block, so a loop 'while (r == 0)' does not end. The real code is in ffs_errno (00d8b760). ffs_dev_command returns the driver's own code, for example 2F for write protected, not 13.
* **section 3, first paragraph, and section 4 ('does not wait for anything'); sdp_delay 0092a93c** (wrong): They need a valid stack and nothing else: no interrupt, no kernel service.
  **Correct:** They need the running timer interrupt. Card accesses wait in sdp_delay until the 2 ms counter 00d8e9c4 advances, and only the timer interrupt advances it. With interrupts locked, or before the timer runs, a call that reads or writes the card never returns.
* **section 4, 'Not re-entrant, no locking'; ffs_reset 0091ca10, ffs_find_first 0091d08c, ffs_open 0091a518** (wrong): One call can hold the semaphore for up to 0.5 s.
  **Correct:** ffs_reset takes 5.1 s with a card that never becomes ready, which is what an SDHC card does with the original driver. ffs_find_first and ffs_open take about 1.0 s in a folder with 4,000 entries when nothing matches. Locks and audio buffers have to allow for this.
* **sections 3, 6 and 8.2; md_ffs.csv rows 00d8b97c and 00d8b8b0** (wrong): 'Find block, 30 bytes', 'The block has 30 bytes', 'File entry (40 bytes, 20 of them)', CSV 'one scratch area of 600 bytes', although the rule at the top says that sizes are decimal.
  **Correct:** These numbers are hexadecimal: the find block has 48 bytes, a file entry 64 bytes, the shared scratch area 1,536 bytes. A find block of 30 bytes would be overrun by 15 bytes.
* **section 7.1; ffs_fat_get_entry 00000354, ffs_dir_count 0091cd6c, ffs_mask_and_shift 00918b98** (overstated): 'Every place that assumes a small volume': the row for 00000354 names only 12- or 16-bit entries; the row for 00918b98 says 'fine, FAT32 uses up to 32 KB on such cards'.
  **Correct:** The list is not complete. ffs_fat_get_entry also cuts the FAT sector number to 16 bits, like the write function; whoever only widens the entries reads wrong FAT sectors beyond 65535, for example on 64 GB with 4 KB clusters. ffs_dir_count (no caller) also treats the root as a fixed area. The 32 KB remark contradicts section 8.6, where the 64 GB card has 64 KB clusters, which FFS cannot handle.
* **section 3, 'Reserved names'; md_ffs.csv row 00d8b828** (wrong): The list lacks NUL and LPT1. CSV: 12 names; NUL and LPTn are missing.
  **Correct:** The list has 16 names: the twelve given plus LPT1, LPT2, LPT3 and LPT4. Of the two names only NUL is missing (the list has NULL).
* **section 9, first paragraph; ffs_errno 00d8b760** (wrong): Every successful call clears them.
  **Correct:** ffs_reset, ffs_init and ffs_dev_command do not. After a successful ffs_reset the code of an older error is still there. Set 00d8b760 to 0 first if it is to be read afterwards.
* **section 10; 0091711c, 00915d08** (overstated): Only the bold ones, sda_fs_init (00917190), sda_fs_get_clock (0091711c) and 00915d08 can be reached in the product.
  **Correct:** 0091711c and 00915d08 are never reached. 0091711c is called only by 0090d454, whose four callers all belong to write functions that never run. 00915d08 would run only for open mode bit 800h, which 00911554 refuses. The common functions 00915f3c, 00916c04 and 00916e14 are reached, although they are not bold.
* **section 6, volume block, offset 0C** (wrong): 08, 0A, 0C: ushort, uchar, uint; 0C is the number of root directory entries as uint.
  **Correct:** Offset 0C is a ushort. The halfword at 0E is not used.
* **00916e54** (wrong): Unmount the user area; called by sda_mount at the start of every mount.
  **Correct:** It is called in the middle: after the first mount of the user area and the look at SD_AUDIO.MKB, before the protected area is mounted.
