# MD application: SD-Audio library, its FAT file system (mount, open, read)

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Range: `md_app` 0090e9e8-00914fdc (84 functions). Names are in `md_fat.csv`. The layers below (sector reads, FAT access, directory search, strings) are in `md_sda.md`, the card
driver is in `md_sd.md`, the functions from 00914fdc on (seek, close, unmount, open a listing) are named in `md_ffs.csv`.

**[E]** marks what was confirmed by running the firmware's own code in an emulator on made-up cards. Everything else with an address was read from the code. "Inferred" goes
beyond the code. No content-protection code was run.

## 1. In short

* **This is not the file system for sample pads and panel data.** It serves SD-Audio playback only: 13 of its functions are called from outside, all by SD-Audio code (section 7).
  There is no card formatter here either.
* **FAT32 is recognised, never used.** The text `FAT32` leads to a parser that ignores the FAT32 fields, and the volume is then always refused. No part of the MD firmware reads, writes or
  formats FAT32 (section 2).
* **SDHC and SDXC cards fail at eight places**, listed in section 3 in the order in which they are met.
* **2 GB cards are refused because of a calculation error. One changed instruction cures it [E]** (section 4). This also concerns 2 GB cards formatted by the unit itself.
* **It is read-only.** Files can only be opened for reading, and the functions that would write directories or the FAT are empty stubs. So it cannot help with saving sample pads to large cards. The FFS functions that would have
  to be replaced for that are listed in `md_files.md` 7 and in the part `md_ffs`.

MD contains three separate FAT implementations and a formatter:

| Code | Used for | FAT types | Writes |
|---|---|---|---|
| 0090d144-00917190, this library | SD-Audio | 12, 16 | no |
| 000001f0-000016bc, 00917d8c-0091e544, FFS | the unit's own files (`md_files.md`) | 12, 16 | yes |
| `md_boot` 000026f0 | firmware update | 12 | no |

## 2. FAT32: exactly what exists

Two functions compare the text at offset 52h of the boot sector with `FAT32   `:

* **0090fbac** (boot sector check): the text replaces the condition "512 root directory entries". The check also accepts the signature byte 29h at its FAT32 place 42h and, if the 16-bit FAT size is 0, the low half of the 32-bit one at 24h.
* **0090ff24** (boot sector reader): the text selects the parser 0090f62c instead of 0090f7b8.

| FAT32 field | Offset | What the code does with it |
|---|---|---|
| reserved sectors, total sectors | 0E, 20 | used |
| FAT size, 32 bits | 24 | only tested for "low half not 0"; the volume gets **1 sector per FAT**, a constant (0090f62c) |
| root directory cluster | 2C | never read |
| FSInfo, backup boot sector | 30, 32 | never read |
| serial number, label | 43, 47 | copied to the volume structure, never used |

From there on the volume is treated as FAT16 (type 1). FAT 2 lies one sector behind FAT 1, the root directory has 0 entries, and the number of clusters, counted with this wrong layout, is cut to 16 bits.

**Result: always refused [E].**

* Normal case A01Ah: one FAT sector holds 256 entries, far too few for the clusters counted (00910734), or the volume is larger than 2 GB.
* About 1 size in 250 up to 2 GB slips through, when (clusters counted + 2) modulo 65536 is at most 258. The mount function 009109dc then sees 0 root entries and answers A043h. Inferred: this code was meant to
  say "FAT32 is not supported".
* If the check for A043h were removed, no file could be opened: every path ends in A007h, because the root directory is empty **[E]**.

**Who uses it:** only `sda_mount` (00906130). For the user every refusal looks the same: NO SD AUDIO TRACK. So a FAT32 card of standard capacity cannot play SD-Audio, and it must not be handed to this code.

## 3. Cards above 2 GB

What an SDHC or SDXC card meets, in this order:

| # | Obstacle | Where | Effect |
|---|---|---|---|
| 1 | no CMD8, no high-capacity bit in ACMD41 | 009030a8, 00908f60 | endless loop, MD stops answering (`md_sd.md`, bug 1) |
| 2 | size of the user area from a version 1 CSD | 0090f43c | (C_SIZE / 16384 + 1) x 4^(1 + C_SIZE mod 4) sectors, integer division: 4 to 1024 for cards up to 32 GB **[E]** |
| | the end too, and every sector read | 00910734, 0090d67c | A01Ah, A023h |
| 3 | byte address = sector x 512, 32 bits | 00908b1c (CMD18), 00908ac0 | wrong place; wraps at sector 800000h (4 GB) **[E]** |
| 4 | at most 400000h sectors | 00910734 | A01Ah **[E]** |
| 5 | FAT32 parser that is none | 0090f62c, 0090f998, 0090fa70, 009109dc | section 2 |
| 6 | 16-bit cluster numbers | volume +72h, +74h, +BCh; file +22h, +2Eh; 0090ec20, 009100bc, 00910208 and the functions in `md_sda.md` 2.2 | clusters above 65535 cannot be reached |
| 7 | root directory as a fixed area | 0090f998, 0090ec20, 00913294, 009139bc | the FAT32 root directory is a cluster chain |
| 8 | complete FAT in a 128 KB buffer | 009100bc, 00910310 | a 32 GB card with 32 KB clusters has 3.9 MB per FAT. A cache mode exists, but it gives up at a read error in FAT 1 |

Byte addresses are right for standard cards. The size rule also spoils cards of 2 GB and some of 1 GB, section 4. This library reports no free space to SC; its function for that (00915ad0) has no caller.

**Can it be extended?** Not sensibly. About 20 functions would have to change, most of them because of 16-bit cluster numbers, plus the driver. If SD-Audio on large cards is ever wanted, replace the six user-area functions of section 7
(8 words to change) by calls into the FatFs library of the modified firmware. What the protected area of an SDHC card needs was not examined.

## 4. 2 GB cards: the fault and its repair

`sda_fs_get_area_size` (0090f43c) computes *user area = card size reported by the driver - protected area*. The driver (009030a8) adds the protected area in other units, which is right only for cards with
512-byte blocks. With 1024-byte blocks (all 2 GB cards, some 1 GB cards) the user area comes out too small by half the size of the protected area, 10 MB in the tests. A volume that fills the card then ends "beyond the card" and is refused.

The function already contains the right formula, (C_SIZE + 1) x unit, but uses it for MMC cards only. Repair:

| Address | File offset in `DZ12MD.DAT` | Old | New |
|---|---|---|---|
| 0090f4e8 | 46D08 (bytes 02 00 57 E3 to 01 00 56 E3) | `e3570002` cmp r7,#2 (card is MMC) | `e3560001` cmp r6,#1 (user area wanted) |

**[E]**, through the original card driver with a modelled card, reading one file at the start and one in the very last cluster:

| Card | Original | Repaired |
|---|---|---|
| 128 MB, 1 GB, 512-byte blocks | mounts, both files right | the same |
| 1 GB, 1024-byte blocks | A01Ah | mounts, both files right |
| 2 GB, 1024-byte blocks | A01Ah | mounts, both files right |

Cards formatted by the unit's own formatter behave in the same way **[E]**. The protected area keeps its old size, which was right. The wrong total of the driver (00b13680) stays as it is; only this function
and the unused 0091698c read it. **Not tried on a real card.**

## 5. Mounting

`sda_mount` mounts the user area, unmounts it, mounts protected area 0, unmounts it, and mounts the user area again. The two are never mounted at the same time, although the library could do it **[E]**.

| Step | Function | Work |
|---|---|---|
| 1 | 00910454 | card type from the card state word, area size (0090f43c) |
| 2 | 00910554 | reset the volume structure, free its handles |
| 3 | 0090fe40, 0090fd54 | read sector 0, test partition entry 1 by reading its first sector. If that is no boot sector, the card counts as one volume from sector 0 |
| 4 | 0090ff24, 0090fbac, 0090f7b8 | read, check and unpack the boot sector |
| 5 | 0090f998, 0090fa70 | layout; FAT type from the number of clusters |
| 6 | 009103f0, 00910310, 00910208, 009100bc, 0091004c | load the FAT, copy 2 if copy 1 cannot be read **[E]** |
| 7 | 009107fc, 00910734 | limits |

The chain (009108a8) stops at A01Ah and at driver errors, not at other A0xx codes. **It never returns the warning A01Dh**: with a warning the result is 0 and bit 1 of +102h is set **[E]**. A037h (no card) does not
come out either; the next sector read fails and its error does.

Cost **[E]**: 7,000 instructions and 4 reads, among them one of up to 256 sectors for the FAT. A complete `sda_mount` on a 1 GB card read about 740 sectors through this library, before the lists are loaded.

### Which volumes are accepted [E]

| Volume | Result |
|---|---|
| FAT12, FAT16, clusters of 512 bytes to 32 KB, 2 FATs, 512 root entries | yes |
| wrong or zero type byte in the partition table; no 55AA in either sector | yes, not looked at |
| no partition table | yes |
| FAT type text wrong, unknown or empty | yes, the cluster count decides: below 4085 FAT12, else FAT16 |
| no signature 29h at 26h, sectors in the 16-bit field | yes |
| 400000h sectors with 32 KB clusters (2 GiB) | yes; one sector more: A01Ah |
| 1 FAT, or other than 512 root entries, or 64 KB clusters | A01Ah |
| volume only in the second partition entry | A01Ah |
| end of the volume beyond the user area | A01Ah |
| FAT32 | A01Ah, seldom A043h |
| both FATs unreadable | driver error, for example 0802h |

exFAT, the format of new SDXC cards, has 0 in the sector size field and is refused by the first test of 0090fbac (read from the code).

## 6. Structures

### 6.1 Volume, 104h bytes: user area 00d4f14c, protected area 00d4f250

| Offset | Type | Meaning | Offset | Type | Meaning |
|---|---|---|---|---|---|
| 00 | ushort | 1 user, 2 protected | 60, 64, 68 | uint | root directory, data, end (exclusive) |
| 02 | ushort | 1 not mounted, 2 mounted | 6C | uint | current directory: sector of its entry |
| 04 | uint | start of the partition | 70 | ushort | offset of that entry |
| 08 | 16 bytes | partition entry 1 | 72, 74 | ushort | first cluster of its parent, of itself |
| 18 | ushort | bytes per sector (512) | 76 | char[64] | its path; always `\` in this product |
| 1A | ushort | sectors per cluster | B8 | ushort | FAT copy in RAM, 1 or 2 |
| 1C, 1E | ushort | sectors per track, heads; unused | BA | ushort | place in the FAT buffer, sectors |
| 20, 22 | ushort | reserved sectors, number of FATs | BC, BE | ushort | clusters + 2; first cluster (2) |
| 24 | ushort | root directory entries | C2, E2, E4 | 32 bytes, ushort | changed FAT sectors, count, limit 200h; unused |
| 28 | uint | sectors, 16-bit field | E8 | uint | address of the complete FAT |
| 2C | ushort | media byte | EC | uint | FAT cache table 00d4f354 |
| 2E | ushort | sectors per FAT | F0 | ushort | 1 FAT sector cache, 2 complete FAT in RAM |
| 30 | uint | hidden sectors, unused | F4 | ushort | open files |
| 34 | uint | sectors, 32-bit field | F6 | ushort | read unit in sectors: cluster size, at most 32 |
| 38 | uint | serial number | F8 | ushort | bit 0 partition table used, 1 no signature 29h, 2 signature found |
| 3C | ushort | 1 FAT16, 2 FAT12, 8 undecided | FA | ushort | number of the protected area |
| 3E, 4A | char[12], char[9] | label, OEM name | FC | uint | size of the area, sectors |
| 53 | uchar | signature byte | 100 | ushort | card: 1 SD, 2 MMC |
| 54, 58, 5C | uint | partition, FAT 1, FAT 2 | 102 | ushort | bit 0 unusable, bit 1 warning |

### 6.2 File handle, 7Ch bytes: user 00d745d4, protected 00d74368, 5 each

| Offset | Type | Meaning | Offset | Type | Meaning |
|---|---|---|---|---|---|
| 00 | ushort | number 0-4, FFFFh free | 2C | ushort | open mode |
| 02 | ushort | 1 = directory entry to be written (never here) | 2E | ushort | current cluster; 1 = chain broken, FFFFh = end |
| 04 | uint | volume, 0 = free | 30 | ushort | cluster added by a write, unused |
| 08-21 | | name, attributes (13h), time (1Eh), date (20h) | 32 | ushort | protected area number |
| 22 | ushort | first cluster | 34, 38 | uint, ushort | sector and offset of the directory entry |
| 24, 28 | uint | **size, position** | 3A | char[64] | path in upper case |

## 7. What the rest of the firmware calls

These 13 entry points are all there is. To replace one, change the word that holds its address (`mov lr,pc; ldr pc,[word]`). File offsets are those of `DZ12MD.DAT`.

| Function | Word (file offset) | Caller | What the caller needs |
|---|---|---|---|
| 00917190 `sda_fs_init(insert_cb, remove_cb)` | 009066a4 (3DEC4) | 00906130 | 0. Starts the card and forgets all open files |
| 009109dc `sda_fs_mount_user(void **vol)` | 009066b8 (3DED8) | 00906130 | 0 or A01Dh; *vol not 0 |
| 00911fbc `sda_fs_read_user(file, buf, n, 0, req)` | 00905874 (3D094); 0090bd10 (43530) | 00904844, 009054b8; 0090ba24 | 0, bytes in req+4; at the end of the file req+2 = A014h |
| 00916190 `sda_fs_seek_user(file, pos, 1)` | 009057dc (3CFFC); 0090bd0c (4352C) | 009047a8, 009054b8; 0090ba24 | 0 |
| 00916e54 `sda_fs_unmount_user(vol)` | 009066d0 (3DEF0) | 00906130 | 0 |
| 00910a80 `sda_fs_mount_prot(void **vol, 0)` | 009066d4 (3DEF4) | 00906130 | 0 |
| 009117bc `sda_fs_open_prot(vol, void **file, path, 1, 0)` | 009066d8 (3DEF8) | 00906130 | 0 |
| 0091620c `sda_fs_seek_prot(file, 10h, 1)` | 009066dc (3DEFC) | 00906130 | 0 |
| 009120b8 `sda_fs_read_prot(file, buf, 3E70h, 0, req)` | 009066e0 (3DF00) | 00906130 | 0; req+4 / 16 = number of key records |
| 00916c50 `sda_fs_close_prot(file)` | 009066e4 (3DF04) | 00906130 | 0 |
| 00916ea0 `sda_fs_unmount_prot(vol, 0)` | 009066e8 (3DF08) | 00906130 | 0 |

The first row starts the card for both areas, the next six are the user area, the last six the protected area. Rules for a replacement:

1. **0090baa8 reads size and position straight from the TKM and PLM handles** (+24h, +28h). A new handle must keep these two uints there.
2. Up to three files are open at once: TKM, PLM and one audio file.
3. **Short arguments on the stack.** The TI compiler stores a `ushort` from the fifth argument on as a halfword and leaves the upper half of the word undefined (0090630c-0091631c passes the area of 009117bc like that).
   Two such arguments in a row share one word: 0090d144, 00910ef8, 00911108, 009112f0. In C for GCC declare the word as `uint` and mask it with FFFFh.
4. Results are 32-bit values such as 0000A014h, not negative numbers.
5. Task 2 mounts, task 4 reads, both under semaphore 4. The library's own lock hooks are empty. It never waits in the kernel: the card driver polls, with a limit of 500 ms per block (`md_sd.md` 12).

## 8. Open and read

* **Open** accepts only mode 1. Every mode with a bit of F06h is refused with A00Bh (00911554) **[E]**. The same file can be opened several times. Paths are changed to upper case and compared exactly, so an entry stored in lower case
  is not found **[E]**. A read error in a directory is also reported as A007h (00911108).
* **Read** splits a request at multiples of 16 KB (or of the cluster, if smaller) counted from the start of the file; each piece is one card command. Whole sectors go straight to the buffer, the rest through the work buffer 00d50168. Position and
  buffer must be divisible by 4 (`md_sda.md` 2.1, trap 1).
* **The position moves with every finished piece.** After an error a repeated call continues behind the good part. Seek before repeating (section 11, bug 2).
* **Damaged cluster chain:** with the complete FAT in RAM the other FAT copy is loaded once and the read goes on, unnoticed by the caller **[E]**. If that does not help: A025h. The handle then stays broken until a seek from the start or backwards **[E]**.
  A chain that ends too early is not repaired from the other copy **[E]**.

| Work [E] | Instructions | Card reads |
|---|---|---|
| mount the user area | 6,900 | 4 |
| open the 5th / 301st file of a folder | 6,400 / 17,700 | 2 of 16 KB |
| read 16 KB / 64 KB, aligned | 570 / 1,900 | 1 / 4 |
| read 64 KB from a position inside a sector | 18,900 | 5 |
| seek from the start to 399 MB, 32 KB clusters | 790,000 (65 per cluster) | 0 |

The figures leave out the card driver, which copies every halfword by hand. `open` needs 520 bytes of stack without the driver.

## 9. Functions nobody calls

On a normal mount and playback 42 of the 84 functions run **[E]**. 0090f62c runs only for FAT32 cards, 00911c90 only for damaged FATs. The other 40 never run.

| Function | State |
|---|---|
| 009138d0, 00913928 listing; 00913f84, 00913fd8 its position | work, but the extension is damaged (section 11, bug 3). 1,202 entries cost 1,204 reads of up to 16 KB **[E]** |
| 00914a54, 00914a9c remove directory; 00914ef0, 00914f40 rename or move | do all checks and report success, but **change nothing on the card [E]** |
| 009128d8, 009129a8 write | the handle needs a mode that open refuses. With the mode forced they report success and change nothing **[E]** |
| 0091318c, 009131ec join two files | refused with A00Bh by their own open call **[E]**. How they would work: link the chains of both files; in mode 2 the last partial cluster of the first file must be repeated at the start of the second |
| 009112f0, 00910ef8 create | behind the mode check |

The writing layer consists of stubs that return 0: 0090d144 (write sectors), 0090d620, 0090d674, 0090db24 (FAT), and here 0090ef34, 0090ef3c, 0090ef44, 0090ef4c, 0090f1b4, 0090f434, 0090f5e0, 0090f5e8. Inferred: Panasonic compiled a

`out` of the listing function: path char[64], +40h uint size, +44h ushorts attributes, year, month, day, hour, minute, second. Volume label, long-name and deleted entries are skipped.

## 10. Error codes

| Code | Meaning | Code | Meaning |
|---|---|---|---|
| A003 | volume not mounted | A01A | not a usable volume |
| A004 | all 5 file handles in use | A01D | warning, only inside the mount |
| A006 | directory, or write to a read-only file | A021 | fourth argument of read or write not 0 |
| A007 | file not found, or read error on the way | A023 | sector beyond the area |
| A008 | bad file handle | A025 | cluster chain ended or damaged while reading |
| A009 | files still open (mount, unmount) | A027 | open mode does not allow it; not a directory |
| A00B | bad open mode | A028 | position behind the end of the file |
| A00C | bad argument, position out of range | A029 | damaged chain: seek, directory, overwrite |
| A00E | card size 0 | A02A | no such entry (inside the library) |
| A00F | folder missing; directory to be removed not found | A02C | bad name |
| A010 | directory not empty | A02D | impossible geometry, no cache slot |
| A011 | name exists | A02E, A02F | listing of the other area; in use by a listing |
| A013 | more than 8 parts in a path | A030 | end of a listing |
| A014 | this read reaches the end of the file | A032 | folder has a bad first cluster |
| A015 | already at the end | A037 | no card, unknown card (inside the mount) |
| A016 | wrong area | A039, A040 | join: no cluster border; overlap differs |
| A017 | path of 64 characters or more | A041 | bad date |
| A018 | file already open | A043 | no root directory: FAT32 |

A033h occurs only in 00914fdc, in the next part. Values below 4000h are the driver's error word (`md_sd.md` 3.4), 4xxxh come from the content protection.

## 11. Bugs and surprises

1. **2 GB cards are refused**, section 4.
2. **A repeated read can deliver wrong data [E].** `sda_file_read` (00904844) tries three times with the same buffer. If the request spans two pieces and the second one fails once, the repetition starts 16 KB further on: it returns success and
   the full count, the buffer begins with the wrong data and the position is 16 KB too high. The driver repeats CRC and card errors by itself, so mainly a time-out leads to this. Cure: seek back before repeating.
3. **0090f2fc drops the extension** except for its last character: `TRACK01.MP3` is listed as `TRACK01.3` **[E]**.
   empty and the area is 0, so nothing follows.
5. After a failed first mount 009109dc reads the number of root entries from address 24h. That word is 000031a0 on the running unit, so the real error comes out **[E]**. In an emulator with empty RAM it turns into A043h.
6. A file with a size but first cluster 0 (damaged volume) is read from sector FFFFFFFFh without an error from this library **[E]**: 00911ab4 does not check the result of 0090e598.

## 12. Stored data and going back to stock

Nothing in this part writes to the card, to flash or to EEPROM, and no version is checked. The card is examined anew at every mount. The repair of section 4 changes no data; a 2 GB card that plays with it is simply refused again by the original firmware.

## 13. Corrections to earlier notes

* This range was expected to hold card formatting and the lower half of the unit's file system. The formatter is at 009281fc-00928b1c, and the unit's files use FFS.
* `md_sda.md` 2.1 and 2.2, `md_sd.md` 7.2: the mount function does not return A01Dh. Callers that accept it do no harm.
* `md_sda.md` 2.2: on the unit A043h does not replace the real error after a failed mount (bug 5). It means a FAT32 volume that passed the limits.
* `md_sda.md` 2.2 gives 256 to 2048 sectors as the area size of SDHC and SDXC cards. It depends on the lowest two bits of C_SIZE and can be as small as 4 (section 3).
* `md_sd.md` 15: the fix for 2 GB cards needs one instruction, at 0090f4e8.

## 14. Tests

`work/md_fat/`: `fsemu.py` (emulator, builder for FAT12/16/32 images), `t1_mount.py`, `t4_matrix.py` (which volumes), `t2_capacity.py`, `t3_fullchain.py` (sizes), `t19_fix2gb.py`, `t21_unitformat_fix.py` (repair), `t5_files.py`, `t7_faults.py`,
`t8_retry.py`, `t9_stack.py` (open and read), `t6_dir.py`, `t12_write.py`, `t14_names.py` (unused functions), `t10_fat32.py`, `t11_csd2.py`, `t17_checks.py` (FAT32, SDHC, return values), `t13_prot.py` (both areas), `t15_unitformat.py`, `t16_fmtlimit.py`
(formatter), `t18_coverage.py` (what runs), `t20_lookup.py`, `t22_recover.py` (damaged chain), `hooks.py` (words of section 7), `codes.py`, `reach.py`.

## 15. Open questions

* Do real 2 GB cards fail in the stock unit as modelled, and do they play with the repair? Needs the unit.
* What the protected area of an SDHC card would need (size rule in the SD Status, addressing). Not examined.
* The exact purpose of the stubs 0090ef34, 0090ef3c, 0090f5e0 (nobody calls them) and 0090f434.

## Corrections by the second reader

* **section 3, 'Can it be extended?'; sda_mount 00906130, sda_fs_init 00917190** (overstated): If SD-Audio on large cards is ever wanted, replace the six user-area functions of section 7 (8 words to change) by calls into the FatFs library.
  **Correct:** Eight words are not enough. sda_mount calls sda_fs_init first (word 009066a4, file offset 3DEC4). With an SDHC card that call never returns, because the card start sends ACMD41 without the high-capacity bit. This ninth word, or the card start in 009030a8, has to change too. sd_get_card_state must then report an SD card, because sda_mount tests it before the first mount.
* **00910734** (wrong): Refuses with A01Ah: ... more clusters than the FAT can hold.
  **Correct:** Not for FAT12: the function allows 768 clusters per FAT sector, but only 341 entries fit. A FAT12 volume whose FAT has half the needed size is accepted. For FAT16 it accepts two clusters more than the FAT has entries for.
* **0090fa70** (wrong): At exactly 4085 clusters the text in the boot sector decides, or 12 or 16 sectors per FAT.
  **Correct:** The text FAT12 does not decide: with exactly 4085 clusters it is overruled, and the volume becomes FAT16 with the warning A01Dh. FAT16 stays FAT16. Only with an unknown text does the FAT size count: 12 sectors give FAT12, 16 give FAT16, anything else A01Ah.
* **section 7, rule 5; sd_card_identify 009030a8** (wrong): It never waits in the kernel: the card driver polls, with a limit of 500 ms per block.
  **Correct:** This holds for mount, open, read, seek, close and unmount, but not for sda_fs_init: the card start calls dly_tsk(2). It therefore needs a task with dispatching enabled. The 500 ms limit does not cover the card start either.
* **00d4ff54** (wrong): Cleared by 00910554, otherwise unused.
  **Correct:** It is read. When the FAT cache has no free slot, 0090db44 takes a slot of the other volume only if its halfword in this array is 0. Nothing sets it to another value, so in effect every slot may be taken.
* **section 7, rule 3** (wrong): 0090630c-0091631c passes the area of 009117bc like that.
  **Correct:** The addresses are 00906304-0090631c.
