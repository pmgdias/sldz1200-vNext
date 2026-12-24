# MD application: SD-Audio library, lower half

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Range: `md_app` 009092a4-0090e9e8 (111 functions). Names are in `md_sda.csv`. The upper half (SD commands, mounting, player, block cache)
is in `md_sd.md`; the rest of the file system (0090e9e8-00917190) belongs to the part `md_fat`.

**[E]** marks what was confirmed by running the firmware's own code in an emulator with made-up cards and tables. Everything else with an
address was read from the code. "Inferred" goes beyond the code. The content-protection code was never run and no key data were looked at;
section 4 describes its structure only.

## 1. What is here

| Range | Layer | Prefix |
|---|---|---|
| 009092a4-00909e04 | content stage: moves an audio object through the engine in the SD host chip | `sda_dec_` |
| 0090afb4-0090baa8 | play lists and track records (SD_AUDIO.PLM, SD_AUDIO.TKM) | `sda_plm_`, `sda_tki_` |
| 0090bd28-0090bf50 | one-line register functions of the engine | `sda_dec_` |
| 0090bf70-0090c134 | time limits, 512-byte copy loops, empty hooks | `sd_wait_`, `sd_pio_` |
| 0090c13c-0090d143 | 264 unused entry stubs: free space (section 2.4) | - |
| 0090d144-0090d454 | strings, paths, dates | `sda_` |
| 0090d580-0090e604 | FAT12/FAT16 layer: sector reads, FAT cache, cluster arithmetic, directory search | `sda_fs_`, `sda_fat_`, `sda_dir_` |

The code runs in task 2 (mount, load a track) and task 4 (read), both under semaphore 4. The three short interrupt functions
00909be0, 00909c74 and 00909ca0 are called by `sd_isr` (INT19).

## 2. For changing the firmware

### 2.1 This library can already read plain files from a card [E]

The file functions work on ordinary files. On a made-up 125 MB and a 1 GB FAT16 card they mounted the card, listed a folder and read two
MP3 files (300,001 and 100,000 bytes, one of them fragmented) byte for byte, sending only ordinary commands: CMD0, 2, 3, 7, 9, 13, 16, 18, 55 and
ACMD6, 13, 41, 51. Nothing from section 4 is needed, apart from 0090a778, which 00917190 calls and which only clears variables.

```c
void *vol, *fh;  ushort req[4];                      /* req: operation, error, uint bytes delivered */
00917190(0, 0);                                      /* card start-up, clears the library's state; 0 = good */
009109dc(&vol);                                      /* mount the user area: 0 or the warning A01Dh = good */
00911738(vol, &fh, "\\MP3\\TRACK01.MP3", 1);         /* open for reading                                   */
00916190(fh, pos, 1);                                /* seek, 1 = from the start; behind the end: A00Ch    */
00911fbc(fh, buf, n, 0, req);                        /* read; bytes in req+4                               */
00916cb0(fh);                                        /* close                                              */
00916e54(vol);                                       /* unmount; A009h while a file is still open          */
```

The interrupt INT19 (SD host) must be enabled before the first call; 00906e9c does it with IRQPORT (00030590) bit 1, acknowledge 8 in 00030506 and
bit 3 in 00030526. The functions block their task; call them from a task, not from an interrupt.

| Behaviour | Value |
|---|---|
| End of file | the read that reaches it returns 0, req error A014h and the short count; the next one returns A015h, 0 bytes **[E]** |
| File size, position | uint at fh+24h, fh+28h **[E]** |
| Open files | 5 per area; the sixth gives A004h **[E]**. A mounted SD-Audio card keeps 2 open (TKM, PLM) and uses 1 for the audio |
| Names | 8.3 only, path of at most 63 characters, starting with a backslash, either case. A long name gives A02Ch, a missing file A007h, a folder A006h, a longer path A017h **[E]** |
| Cost | 2.3 instructions per byte for reads of 16 KB, 3.0 for 2 KB; a 320 kbps stream needs about 0.1 million instructions per second **[E]** |

Of this part, that path runs only these functions **[E]**: 0090a6d0, 0090a778, the `sd_wait_` and `sd_init_wait_` functions, 0090c0c8, 0090c130, 0090c134, the string helpers
0090d14c-0090d3dc, 0090d67c, 0090e060, 0090e444, 0090e544, 0090e598 and 0090e604.

Four traps:

1. **Position and buffer address must be divisible by 4.** `sda_memcpy` (0090d300) copies words after making sure only that both addresses are
   even. An ARM7TDMI rotates such loads and rounds the address of such stores. With that behaviour modelled, reads with both values divisible
   by 4 were always right, and 6 of the other 15 combinations returned wrong data without any error **[E]**. The firmware's own reader
   (00904900) rounds the position down to 4 and skips the extra bytes.
2. **The listing function returns wrong names.** 00915734 opens a folder, 009138d0 returns one entry per call (path, uint size at +40h,
   attributes +44h, then year, month, day, hour, minute, second as ushorts; A030h = no more). But 0090f2fc keeps only the last character of the extension:
   `TRACK01.MP3` comes out as `\MP3\TRACK01.3` **[E]** (the branch at 0090f354 leaves the loop after one character). Nothing in the product
   uses it. New code should read the directory sectors itself, which also gives access to long names.
3. **One caller at a time.** The work buffer 00d50168, the volume structures and the time limit exist once. Hold semaphore 4 around every
   call. The library has empty lock hooks (0090c130, 0090c134), but only open, read and seek call them.
4. **One driver at a time.** The polled driver for the unit's own files uses the same controller and resets it when it starts
   (`md_sd.md`, section 1).

### 2.2 Cards above 2 GB: what stands in the way here

| Place | Assumption |
|---|---|
| 0090d67c, limit at volume+FCh | the area size comes from 0090f43c, which only knows CSD version 1. For SDHC and SDXC it yields 256 to 2048 sectors, everything above is refused with A023h **[E]** |
| 0090f43c, 009030a8 | protected-area size by the version 1 rule; for SDHC the result is 0 **[E]** |
| 0090e060, 0090e444, 0090e28c, 0090d628, 0090db44 | cluster numbers are 16 bits; FAT entries are 12 or 16 bits. There is no FAT32 code |
| 00910734 | a volume may have at most 4,194,304 sectors (2 GB) |
| 0090f62c, 009108a8 | a FAT32 boot sector is recognised but then treated as FAT16 with a one-sector FAT and no root directory; mounting fails with A01Ah **[E]** |
| 00917190 | an SDHC card must not get this far: the start-up loops on ACMD41 for ever (`md_sd.md`, bug 1) |

So this library cannot be stretched to large cards with a few patches. Inferred: the practical way is to leave it alone for SD-Audio cards and to
give plain files their own card start-up and FAT32 code, which decides first what kind of card is in the slot.

**2 GB cards already have a problem.** For cards with 1024-byte blocks (all 2 GB cards, some with 1 GB) the area size comes out too small.
`md_sd.md` (bug 3) says the last part cannot be read. In fact 00910734 compares the end of the volume with that size, and a card whose
volume fills the user area is **not mounted at all** (A01Ah) **[E]**. The same card with a volume 10 MB shorter works **[E]**.

Result of 009109dc: treat everything except 0 and A01Dh as a failure. After a failed mount the function reads address 24h through the null volume
pointer, and if it finds 0 there it answers A043h instead of the real code **[E]**.

### 2.3 Where to hook

Every call in this code loads its target from a word next to the caller's code (`mov lr,pc; ldr pc,[word]`). Changing the word redirects all calls that use
it, without touching instructions. File offsets are those of `DZ12MD.DAT`.

| Function | Word (file offset) | Used by |
|---|---|---|
| 00909e04 content stage | 00906688 (3DEA8) | player read, the only call |
| 00909ccc, 00909d64 reset, codec | 00906664 (3DE84), 0090667c (3DE9C) | player open, seek, close |
| 00909db8, 00909dc0 left-over | 00906680 (3DEA0), 0090668c (3DEAC) | player read |
| 0090baa8 load lists | 00907ca8 (3F4C8) | mount and index |
| 0090b8a8 list, 0090b4c0 track summary | 00907cac (3F4CC), 00907cb0 (3F4D0) | mount and index |
| 0090b544 time, 0090b594 title, 0090b6c0 format | 00907950 (3F170), 00907b2c (3F34C), 00907cb8 (3F4D8) | host commands B, A; load track |
| 00917190 start of the library | 009066a4 (3DEC4) | mount |
| 0090c130, 0090c134 lock hooks | 009118b4, 009121c8, 00916270 and 009118bc, 009121d0, 00916278 | open, read, seek |

source and length from the context and returns a pointer and a count (section 3.1). `md_sd.md` reports a whole track passing unchanged
with this function replaced by a copy.

### 2.4 Free space inside the image

The linker left entry stubs for Thumb callers in the image, but the program has no Thumb code. They fill 26 areas with 17,088 bytes. No
branch leads into them and no aligned word in the update file points at them (two independent searches of the file). The areas below are copied to RAM
at start-up with the rest of the program, so code written at the file offset runs at the address shown.

| Address | Bytes | File offset | Address | Bytes | File offset |
|---|---|---|---|---|---|
| 0090c13c-0090d143 | 4104 | 4395C | 009178ec-00917d8b | 1184 | 4F10C |
| 00923080-009238e7 | 2152 | 5A8A0 | 0092b37c-0092b7eb | 1136 | 62B9C |
| 00927a60-009281fb | 1948 | 5F280 | 0092d9e4-0092dc2b | 584 | 65204 |
| 00917220-009178d7 | 1720 | 4EA40 | 0092fafc-0092fd17 | 540 | 6731C |
| 0091e53c-0091ea7f | 1348 | 55D5C | 000016c0-000017ff (internal RAM) | 320 | 35C90 |

`work/md_sda/stubs2.py` prints the full list.

### 2.5 Going back to the original firmware

* **Nothing here stores anything.** All functions that would write to the card are stubs (0090d144, 0090d620, 0090d674, 0090db24) or are only
  reached from code that nothing calls (0090a530, 0090a49c). No version is written or checked. RAM is rebuilt from the card at every mount.
* **One thing must survive: the last 64 KB of the MD flash (002f0000-002fffff).** 0090ade8 reads the unit's own keys for SD-Audio from there. They are
  not part of the update file, so reinstalling the original firmware cannot bring them back. The normal update never touches this sector
  (`md_boot.md`, 7.2). A modified firmware must not use it for its own data and must not call the function that rewrites it (00930c54).
* 0090ade8 does not check what it reads. Inferred: with a damaged sector SD-Audio cards would no longer mount, while discs and the unit's own files
  would not be affected.

## 5. Play lists and tracks

0090baa8 copies both files into RAM. All numbers in them are big-endian.

**SD_AUDIO.PLM** at 00937080, at most D000h bytes

| Offset | Type | Meaning |
|---|---|---|
| 00F | uchar | number of play lists besides the default one |
| 020, 028 | ushort | default play list: tracks, entries |
| 02C | uint | total time in ms |
| 035, 037, 038 | uchar, uchar, char[200] | two character sets, title |
| 100, 104 | ushort, 60 x 4 | attributes and links to objects (probably pictures), unused |
| 200 | ushort[999] | entries: bits 9:0 track record, bits 15:14 = 0 for the start of a track, else a further part |
| 800 + n x 200 | | play list n = 1-99: +05 tracks, +08 ms, +11, +13 character sets, +14 title (200), +DC, +E0 links, +138 ushort[99] track numbers |

**SD_AUDIO.TKM** at 00944080: up to 999 records of 1024 bytes; record n is at 00943c80 + n x 400h. Used here: 0Ch time in ms; 11h bits 3:0 codec
(0 AAC, 1 MP3, 2 WMA); 12h bit rate; 13h bits 7:4 sampling rate, bits 3:1 channels; 25h, 27h character sets; 100h 256 bytes of text, code 1 =
title. `md_sd.md` 7.3 has the remaining fields.

**Results of the query functions [E]**

| Offset | 0090b4c0, 0090b594 (track) | 0090b8a8 (play list) |
|---|---|---|
| 0 | uint ms | uchar number of lists |
| 2 | | ushort tracks |
| 4 | uchar codec, bit rate, sampling rate, channels | uint total ms |
| 8 | uchar character sets (2) | uchar character sets (2) |
| 0C | uint title pointer or FFFFFFFF | uint title pointer or FFFFFFFF |
| 10 | | ushort title length |
| 14 | ushort title length | |

Results: 0 good, 4 no title, F7 title without an end, F9 no such record, FB bad list or track number, FD seek failed, FE read failed.

Only the default play list is offered to the host. Lists 1-99 would work, but 0090b8a8 must be called for a list first: it brings the track
numbers into native order. Before that 0090b0bc returns wrong tracks **[E]**.

## 6. Time limits

* 0090bfd0 sets a limit in ms, 0090bf74 tells whether to go on, 0090bf70 (empty) ends the wait. The card start-up has its own set: 0090c054,
  0090bff8, 0090bff4.
* The unit is 2 ms and the limit is rounded down, so a wait can end 2 to 3 ms early; 1 ms means no wait at all **[E]**.
* 0090bf74 also returns 0 when the card is gone, so every loop ends soon after the card is pulled.
* The loops do not call the kernel. With equal priorities the 1 ms round-robin still gives other tasks their turn, but the waiting task uses up its share.

## 7. FAT layer

**Volume structure**, 104h bytes: user area 00d4f14c, protected area 00d4f250

| Offset | Type | Meaning | Offset | Type | Meaning |
|---|---|---|---|---|---|
| 00 | ushort | 1 user, 2 protected | 60 | uint | first sector of the root directory |
| 02 | ushort | 1 not mounted, 2 mounted | 64 | uint | first data sector |
| 04 | uint | first sector of the partition | 68 | uint | end of the volume (exclusive) |
| 18 | ushort | bytes per sector (only 512) | B8 | ushort | FAT copy in RAM (1 or 2) |
| 1A | ushort | sectors per cluster | BA | ushort | place of this FAT in the FAT buffer, sectors |
| 24 | ushort | root directory entries | BC | ushort | clusters + 2 |
| 28, 34 | uint | sectors (short and long field) | E8 | uint | address of the complete FAT |
| 2E | ushort | sectors per FAT | EC | uint | cache control block 00d4f354 |
| 3C | ushort | 1 FAT16, 2 FAT12 | F0 | ushort | 1 sector cache, 2 complete FAT in RAM |
| 54 | uint | partition start | F6 | ushort | sectors per directory read: cluster size, at most 32 |
| 58, 5C | uint | first sector of FAT 1, FAT 2 | FA | ushort | number of the protected area |
| | | | FC | uint | size of the area, limit in 0090d67c |
| | | | 102 | ushort | 1 unusable, 2 warnings |

**FAT access.** The buffer 00d54368 has 128 KB, enough for the complete FAT of any FAT16 volume. Only when both areas are mounted and their FATs
do not fit together is it used as a cache of 256 sectors with replacement by age **[E]**. The user area then gets slots 0-253, the protected area
2-255. Mounting an SD-Audio card never has both areas mounted at once (00906130), so in this product the complete FAT is always in RAM: up to 256
sectors are read at the mount and none later. With the complete FAT in RAM a read error in FAT 1 is repaired from FAT 2 (009100bc); the cache reads
FAT 1 only and gives up **[E]**.

**Functions [E]**

| Function | Result |
|---|---|
| 0090e444 next cluster | cluster, FFFF end, FFF7 bad, FFFE invalid entry or read error, FFFD bad argument |
| 0090e598 cluster to sector | sector, FFFFFFFF if invalid |
| 0090d628 sector to cluster | cluster, FFFF if outside the data area |
| 0090e604 find a name in a directory | 0 found, A02A not found; reads up to 32 sectors at a time, follows the cluster chain |
| 0090d1f4 clean up a path | upper case, single backslashes, no blanks behind them, none at the end |
| 0090d7c4, 0090d9a4 is a name in use | 0 free, A018 or A009 open, A02F part of a listing |

**Error codes**

| Code | Meaning | Code | Meaning |
|---|---|---|---|
| A003 | volume not mounted | A018 | file or folder already open |
| A004 | no free handle | A01A | not a usable volume |
| A006 | is a folder | A01D | warning: no partition table, or FAT type corrected |
| A007 | file not found | A023 | sector beyond the area |
| A009 | in use | A02A | name not in this directory |
| A00C | bad argument | A02C | bad name |
| A014 | end of file reached | A02D | no cache slot |
| A015 | already at the end | A02F | part of an open listing |
| A016 | wrong area | A030 | end of a listing |
| A017 | path too long | A037 | no card |
| | | A041 | bad date |
| | | A043 | mount failed, see 2.2 |

## 8. RAM

| Address | Size | Use |
|---|---|---|
| 00937010-0093707f | | counters, conversion marks |
| 00937080, 00944080 | D000h, F9C00h | PLM and TKM images |
| 00b041d0, 00b091d0, 00b0e1d0 | 5000h each | left-over, input and output buffer |
| 00b131d0-00b135f3 | | content protection: slots, contexts, one block buffer |
| 00d4f140-00d4f34f | | random state, cache size, the two volumes |
| 00d4f354, 00d54368 | E00h, 20000h | FAT cache control, FAT buffer |
| 00d50168 | 4000h | work buffer, 32 sectors |
| 00d54264, 00d54168 | 3 x 54h each | open listings (user, protected) |
| 00d745d4, 00d74368 | 5 x 7Ch each | open files (user, protected) |

## 9. Bugs and surprises

1. `sda_memcpy` corrupts data for certain address combinations (2.1, trap 1).
2. The listing function loses all but the last character of the extension (2.1, trap 2).
3. A 2 GB card whose volume fills the user area cannot be mounted (2.2).
4. Errors while the TKM is loaded are lost unless they happen in the last 100 KB: with 250 records and an error in the first step 0090baa8 returned 0
   **[E]**. The tracks concerned then show whatever was in memory. 0090ba24 also accepts a read that is up to 511 bytes short.
5. A PLM shorter than A00h bytes counts as having 99 play lists **[E]**. Harmless, because only the default list is used.
6. The sector cache does not use the second FAT (section 7).
7. Engine errors turn into time-outs, and the flush always runs 10 times (3.3).
8. 0090aca4 tests the wrong field for "already processed", so the check never succeeds. Harmless: every mount starts from zero.
9. Dates: 31 days are accepted in every month. The library clock is never set, so a time stamp would be refused. Nothing writes, so it does not matter.

## 10. Unused code

No call and no pointer: 00909854, 00909bb8, 0090a21c, 0090a6e8, 0090b0b0, 0090b1c4, 0090b38c, 0090b724, 0090bd28, 0090bd54, 0090bd84, 0090bdd0, 0090bdf0,
0090be38, 0090be54, 0090bed0, 0090bee8, 0090bf00, 0090bf20, 0090bf38, 0090bf50, 0090c104, 0090c10c, 0090c128, 0090d3c4, 0090d77c, 0090db1c,
0090db2c, 0090e28c. Only called from unused code: 0090a49c, 0090a530, 0090d454, 0090d7c4, 0090d9a4.
Empty or constant: 0090a6e0, 0090ade0, 0090bf70, 0090bff4, 0090c120, 0090c130, 0090c134, 0090d144, 0090d620, 0090d674, 0090db24. 00909c64 is passed as a call-back
but never run.

## 11. Corrections to earlier notes

* `sda_strlen2` (0090d1a0) is a function that converts to upper case **[E]**; it is now `sda_strupr`.
* `md_sd.md`, bug 3: see 2.2, the effect is worse than described there.
* The file layer of this library can read plain MP3 or AAC files **[E]**. It remains true that nothing in the firmware uses it for that.

## 12. Open questions

* How fast the engine is; only the time limits are visible in the code.
* Meaning of the single error bits 343h, of bit 1 in register 16Ch and of registers 17Ch-19Ch.
* What protected area 8 was meant for.
* Whether real 2 GB cards fail as the modelled one does. This needs a test on the unit.

Test scripts in `work/md_sda/`: `t_plain.py` (plain files), `t_mount.py` (FAT32, 2 GB, unmount), `t_align.py` (alignment), `t_misc.py` (limits, cost, error event), `t_fat.py`,
`t_dir.py`, `t_str.py`, `t_plm.py`, `t_stream.py`, `t_csd.py` (area sizes), `stubs2.py` (free space), `pools.py` (hook words).

## Corrections by the second reader

* **009362c8** (wrong): Section 2.4: 'the program has no Thumb code. They fill 26 areas with 17,088 bytes. No branch leads into them'; stubs2.py 'prints the full list' of free space.
  **Correct:** Three of the 26 areas are live code: 009362c8-009362db, 009363d4-009363e7 and 00936404-00936417 (20 bytes each). They are the Thumb halves of install_swi_vector, install_fiq_vector and install_irq_vector, which run at every start. Overwriting them stops the application from starting. Free space is 23 areas, 17,028 bytes. The ten areas in the table of the notes are really free.
* **0090c130** (overstated): Section 2.1, trap 3: 'Hold semaphore 4 around every call.' Section 2.3 offers 0090c130/0090c134 as lock hooks.
  **Correct:** Not inside the mount or load functions. sda_manager_poll already holds semaphore 4 at all three calls of 00906e9c and around 00907068, and task 4 holds it while reading. The semaphore is not recursive (maximum 1), so a second wai_sem(4) there never returns. For the same reason the lock hooks must use a different, free semaphore (3 or 7-16), not 4.
* **00917190** (overstated): Section 2.1, code example: '00917190(0, 0); /* card start-up, clears the library's state; 0 = good */'.
  **Correct:** 0 is also returned when no card is in the slot, because the start-up is then skipped. Only the following 009109dc shows it, or a test with 0092b358 before the call.
