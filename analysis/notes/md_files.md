# MD application: the unit's own files on the SD card

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Range: `md_app` 0091b878-009229e0 (135 functions), names in `md_files.csv`. The polled SD driver (00928de4-0092b358) lies outside this range but is
described here, because it is what the file system talks to.

How to read this file:

* Addresses are `md_app` unless they start with `sc_app`. Addresses, offsets and command codes are hexadecimal, sizes and times decimal.
* **[E]** = the firmware's own code was run in an emulator (real file system, real SD driver, modelled SD host and card) and did what is described. Contents of
  the card were checked with an independent FAT reader. Times marked [E] assume 13.5 MHz SD clock and 0.3 us per register access; they are good to a factor of about 2.
* Statements without a mark were read from the code. "Inferred" goes beyond the code. [SM] = service manual.

## 1. In short

* Files are reached through link command 10 (30 sub-commands), the FFS file system and a polled SD driver of its own. SD-Audio uses a different driver
  and a different file system on the same controller. A few flags keep the two apart; there is no lock (section 5).
* "Present", "SD-Audio" and "empty" are three separate decisions in three places (section 6). A third kind of card, plain MP3, fits in at one spot: the literal
  at **00907cd0** (section 7).
  FFS itself also needs FAT32 code (see the FFS notes), and the SD-Audio driver must not be started on such a card, because it never returns (`md_sd.md`, bug 1).
* None of the files contains a firmware version. Going back to stock v2.3 is safe for all of them (section 11).

## 2. Structure

| Range | Contents |
|---|---|
| 0091b878-0091d950 | FFS library, second half: DOS-like calls (rename, mkdir, rmdir, find first, free space, date text). Many have no caller |
| 0091d9c8-0091e530 | FFS porting layer: block device requests, boot sector, tables, error mapping, clock stubs |
| 0091ea80-009214f4 | file service: names, lists, create, open, read, delete, transfers, session |
| 0092152c-00922290 | one handler per sub-command: unpack arguments, call the service, send the reply |
| 00922350 | dispatcher for command 10, runs in task 1 |
| 009228c4, 009229a0 | write and position calls on the single open file; the other wrappers are at 00922a54-00922fc4 |

Only **one file can be open at a time** (`usr_file_handle` 00d4f13c), although FFS has 20 handles.

## 3. Files on the card

Folder: `\PRIVATE\MEIGROUP\AVCN\DZ1200\` in the first partition. Missing directories are created by the first "create" command **[E]**.

| File | Contents | Size |
|---|---|---|
| `NNNxxxxx.SPD` | sample pad set NNN (001-999), 5-character label | 48 |
| `NNNSPAD1.SWV` - `NNNSPAD4.SWV` | audio of the four pads of set NNN, a WAV file | 44 or 56 + audio |
| `DZOWNPNL.PNL` | panel data for the music on this card | 224 |
| `xxxxxxxx.PNL` | panel data for a disc; name = 32-bit disc ID, 8 hex digits | 224 |
| `TEST.TET` | service test "SD SAVE/LOAD" [SM]: 256 words 0-255, deleted afterwards | 1024 |

[SM] places TEST.TET in the root directory; the code puts it in the folder above **[E]**.

`A:IMMUNITY.TST` belongs to 0091b308, a self-test that nothing calls: it writes 2560 halfwords 0-2559 to the root directory, reads them back and returns the number of differences.

Name rules (all **[E]**):

* 8.3 names, stored in upper case. Allowed: letters, digits, blank, half-width katakana, Shift-JIS pairs and ``$&#%`'()-@^_{}~!``. Others (`*`, `?`, `.`) give -1.
* MD turns zero bytes of a label into `_`. The default label is `_____`.
  label editor offers only `A-Z 0-9 _` (`sc_app` 0023874c). Renaming on a PC can: keep all 5 label characters and fill up with `_`.
* If two files have the same number, the first one found wins.
* All files get date and time 0, because `ffs_clock_hook` (00d8b758) is 0.

### 3.1 `.SPD`, built by `sc_app` 00916120, checked by 00917100

| Offset | Type | Meaning |
|---|---|---|
| 00 | 16 bytes | `DZ1200 SPAD DATA` |
| 10, 14, 18, 1C | s32 | level of pads 1-4 in dB, -24 to 24, clamped when loaded; default -3 |
| 20, 24, 28, 2C | u32 | play mode of pads 1-4: 0 one shot & replay, 1 one shot & stop (default), 2 loop |

### 3.2 `.SWV`, built by `sc_app` 009161e4, checked by 009171d8 and 00917258

16-bit stereo, 44.1 kHz, little-endian. The reader accepts exactly two layouts:

| Offset | Layout A | Layout B |
|---|---|---|
| 00 | `RIFF`, size | the same |
| 08 | `WAVE`, `fmt `, then decimal 16, 1 (PCM), 2 channels, 44100, 176400, 4, 16 bits | the same |
| 24 | `data`, size, audio from 2C | text `1200`, size 4, value 1 |
| 30 | | `data`, size, audio from 38 |

* The RIFF size is not checked. The 28 bytes from 08 must match exactly (else -7), then `data` or `1200` must follow at once (else -102).
* Layout B marks audio recorded on the unit (flag 012eaaf4, set by 00929608 and kept through save and load). Nothing else depends on it.
* All pads of a bank share 5,644,800 bytes, 32 s (`sc_app` 00929a7c). A larger file gives -107.
* So a normal 44-byte-header WAV made on a PC should load as a pad if it is named `NNNSPADn.SWV` and a valid `.SPD` with the same number exists (read from the code, not tried).

### 3.3 `.PNL`, built by `sc_app` 00916734, checked by 00917e58, applied by 00917f4c

| Offset | Type | Meaning |
|---|---|---|
| 00 | 16 bytes | `DZ1200 PANELINFO` |
| 10 | u32 | low half: 16-bit sum of the bytes 14-DF. High half: 1 = sum present. **If the high half is 0 the sum is not checked** |
| 14 | u32 | medium: 0 audio CD, 1 SD card, 2 MP3 disc (property 2) |
| 18 | u32 | ID of the medium (property 3, answer to command 0C; for SD: tracks << 22, seconds) |
| 1C-1F | u8 | properties 1D auto cue on, 1E auto cue level (0-7), 1C direction, 1F vinyl simulator on |
| 20-22 | u8 | properties 20 simulator type, 21 dynamic effect on, 22 effect type |
| 24, 2C | point | loop in, loop out |
| 34 + 8n | point | cue pads 1-4 |
| 54 + 8n | point | cue bank 1-10 |
| A4 + 4n | u32 | MP3 file position for cue pads 1-4 (n = 0-3), cue bank 1-10 (4-13) and loop in (14); 0 = unknown |

A point is {u16 album, u16 track, u32 CD frame}. The data are applied only if medium **and** ID equal those of the present medium; a point is dropped if its album
does not exist, or its track on a medium with one album. The names of properties 1C, 1F-22 come from `dsp_fx_effects.md`.

The MP3 positions are the answers to **command 11**, which `protocols.md` lists as not understood: 009242bc -> 0092f500 returns the byte offset, in the MP3 file, of the frame 20 CD frames (0.27 s)
before the given position, or 0 if it was never decoded. SC asks only for MP3 discs and positions of 1 s or more (`sc_app` 00906ae0) and hands the offset back with command 0D.

## 4. File service, command 10

Request {10, sub, arguments}, reply {10, sub, u16 result, data}, all little-endian; `x` = ignored byte. The dispatcher first waits while a newly inserted card is
being processed. Each handler blocks the link until it has finished. Unknown sub-commands (10, 11, 1D, above 20) get no answer.

| Sub | Arguments | Work (service function) | SC waits (ms x tries) | Time [E] |
|---|---|---|---|---|
| 00 | x, kind, u16 index, u32 size | create numbered file (009201f4) | 40000 x 3 | 0.5-0.6 s, mostly counting free space |
| 01 | x, kind, u16 index | open numbered file (00920d04) | 30000 x 3 | 20 ms |
| 02 | - | card present? 1 / 0 | 500 or 2000 | 0 |
| 03 | u16 index, u16 pad, u32 size | create pad audio (0091f674) | 40000 x 3 | 2 ms |
| 04 | u16 index, u16 pad | open pad audio (00920820) | 30000 x 3 | |
| 05 | - | close (00921320) | 10000 x 3 | 4 ms |
| 06 | x, kind, u16 index | label, 6 bytes (00920f2c) | 40000 | |
| 07 | x, kind, char[5] | label for the next 00 (009203e4) | 5000 | 0 |
| 08 | x, kind | bitmap, 125 bytes (00920f90) | 40000 | 5 ms + folder |
| 09 | u16 n | read, at most 2000 (00920594) | 6000 x 3 | |
| 0A | u16 n, data | write, at most 2000 (009228c4) | 10000 x 3 | 8 ms |
| 0B | x, kind, u16 index | delete; for a set also its 4 SWV files (0092112c) | 40000 | 90 ms |
| 0C | - | forget the folder lists (0091eadc) | 1000 | 0 |
| 0D | u32 medium, u32 id | find panel file: position or -1 (0091fd4c) | 40000 | |
| 0E | u32 medium, u32 id, u16 n | read panel file in one step (00920630) | 10000 | 40 ms |
| 0F | - | format (00921028) | 40000 | |
| 12 | u32 medium, u32 id | delete panel file (00920e2c) | 40000 | |
| 13 | u32 medium, u32 id, u32 size | create panel file (0091fe74) | 40000 | |
| 14 | u32 medium, u32 id | open panel file (00920994); unused by SC | 30000 | |
| 15 | u32 n | send n bytes through the DSP link (00001ecc) | | 225 KB/s |
| 16 / 1A | - | receiving DSP program on / off (009303ec) | 3000 x 3 | |
| 17 | u32 n | receive n bytes; reply has a u32 result (0091f298) | 10000 after the last block | |
| 18 | - | always 0; unused by SC | | |
| 19 | - | reset the DSP | 3000 x 3 | |
| 1B | u16 open | session, section 5; reply is only {10, 1B} | 5000 | 0.4 s / up to 1 s |
| 1C | - | read `DZOWNPNL.PNL` into the cache (0091eda4) | 30000 | |
| 1E, 1F, 20 | x, 3 (, u32 size) | create, open, delete TEST.TET | 6000 x 3, 5000 | |

`medium` 1 selects `DZOWNPNL.PNL`, 0 and 2 the disc file. `index` counts from 0, file numbers from 1. SC cuts bulk writes into pieces of 262,144 bytes, one command 17 each.

Results: 0 or a byte count, -1 not possible (also "another file is open"), -2 bad number, read error or no session, -3 create or write failed, -4 card full, -6 format failed, -8 no card, -11 write protected, -14 delete failed, -100 no
file open, -104 not found, -119 cancelled. SC adds -7 bad contents, -9 no answer to close, -20 no data, -102 bad WAV layout, -107 too large.

Command sequences used by SC:

* Save a set (`sc_app` 009163ac): 07, 0B, 00, 0A (48 bytes), 05, 16; per pad 03, 0A (header), 17 ..., 05; 19, 1A. After an error the set is deleted again.
* Load a set (009175e8): 01, 09, 05; per pad 04, 09 (36), 09 (4), 09 (4 or 16), 05 to add up the sizes; then the same again with 15 before 05.
* Save panel data (00916edc): 12, 13, 0A, 05, for the SD card also 1C. Load (00918714): 0E.

What the user sees with difficult cards **[E]**:

| Card | 02 | Reading | Saving |
|---|---|---|---|
| write protected | 1 | works | -11 |
| space below the file size | 1 | works | -4 |
| no room for the folder itself, or root directory full | 1 | empty | -3 FAILED, not "card full" |
| not formatted | 1 | empty | -3 |
| FAT32, standard capacity | 1 | looks empty | -3; nothing is written |
| SDHC, stock firmware | 1 | polled driver alone: -104 after 5 s. In the complete firmware MD stops answering, see below | |

**An SDHC card silences the stock MD.** The SD-Audio driver never returns from starting such a card (`md_sd.md`, bug 1), and task 1 then waits for task 2 for ever. With the mount replaced by an endless wait
and all other code original **[E]**:

| Situation | Commands that get no answer any more |
|---|---|
| card inserted while SD is selected | all of group 10: the dispatcher waits for `usr_req_card_changed` (00922370) |
| card present at power-up, SD selected | from the first 1B 1 on (wait at 00921404) |
| CD selected | from the first 0E for a disc on (00920630 waits in the same way) |


## 5. Who may use the card

One controller, one card, two drivers:

| | polled driver + FFS | SD-Audio driver + its own FAT code |
|---|---|---|
| Used for | this service, format, service tests | SD-Audio playback |
| Tasks | 1 (commands), 2 (bulk transfer, 0091ee7c) | 2 (mount), 4 (reading) |
| Bus | 1 bit, busy waiting | 4 bits, interrupts |
| Protection | none | semaphore 4 |

Each driver starts the card from CMD0 and gets a new card address. **Afterwards the other one cannot talk to the card** until it starts it again **[E]**.

| Flag | Meaning |
|---|---|
| `usr_session_open` 00d271d5 | 1 = the polled side owns the card. Cleared by every SD-Audio mount or unmount (0091effc(0)) and by a card change |
| `usr_req_stop_sda` 00d271c4 | task 1 asks task 2 to release the card; task 2 clears it when done |
| `usr_req_card_changed` 00d271c5 | new card; task 1 holds back all commands until task 2 has handled it |
| `sda_enabled` 00a3dc81, `sda_request` 00a3dc8a | SD selected as source; pending request 1 mount, 2 unmount, 3 load track |

**Opening a session** (1B 1, 00921380): set `usr_req_stop_sda` and wait. Task 2 (00001800) calls 00907494. If SD-Audio was mounted this closes the player and, oddly, mounts it once more. Then task 1 forgets the lists, starts the
card with the polled driver, mounts FFS (`ffs_reset` 0091ca10) and sets `usr_session_open`.

**Closing** (1B 0): stop card playback, request an SD-Audio mount if SD is the selected source, wait at most 1 s for status "ready" or "no card".

While SD-Audio plays, SC needs no card access for panel data: `DZOWNPNL.PNL` is read into RAM (00d27338) just before each SD-Audio mount, and commands 0D, 0E, 09 and 14 with medium 1 use that copy.

Rules for new code:

1. Do not call FFS from two tasks at once. It keeps paths, errors and positions in static RAM. The stock code is safe only because SC sends one command at a time. Semaphores 3 and 7-16 are free (`md_kernel.md`).
2. After using the card with any other driver call **0092acbc(1)**. The polled driver then starts the card again by itself at the next read **[E]**.
3. `usr_pnl_read`, a failed open for writing, mkdir or delete, and closing after a write error call `ffs_init` (00917fd0). This **invalidates every open FFS handle**, also those of new code.
4. After an error send or call close (`usr_close`). Otherwise all further opens fail, even in a new session **[E]**.
5. Seven functions raise task 1 to priority 2 (0091f674, 0091fc50, 0091fe74, 009201f4, 00920a8c, 00920e2c, 0092112c). They do so only around the create, delete or folder search itself. The driver never yields, so no other task runs meanwhile: some ms for a create, about 4 ms per directory sector for a search (a folder with 5000 files has over 300).

## 6. When is a card "present", "SD-Audio" or "empty"?

### 6.1 Power and detection

* The SD controller MN5772 is reset once at start-up: GIO17 low for 0.1 s, then 1 s wait (0092b20c, called by 00930444 before the link to SC works). Its clock is GIO16, a clock output (GIO_FSEL = 013F). The code never
  switches a card supply.
* The write-protect switch (bit 7) is read only at that moment.
* Every change sets two flags: 00d8df99 for the polled driver, 00d8df98 for SD-Audio (never tested).

There are two tests, and they can disagree:

| Function | Test | Used by |
|---|---|---|
| 0092ada4 | state word **equals** 80000000 | command 10 02 and the whole file service |
| 0092b358 | live bit 5 | SD-Audio, command 00 |


### 6.2 After insertion

1. 0091f148 (main loop) sees change flag 1 and a present card: stops playback, drops the cached panel file and the session, sets `usr_req_card_changed`.
2. Task 2: if SD is the selected source (`sda_enabled`, 1 after power-up), requests unmount and then mount. Otherwise nothing more happens until a file command arrives.
3. Next `sda_manager_poll` with request 1: DSP program, **0091ee7c** (start card with the polled driver, mount FFS, cache `DZOWNPNL.PNL`, 0.4 s), then **00906e9c** (SD-Audio mount, up to 2 tries).
4. Result 0 gives state 4 (mounted), anything else state 2.


| MD answers | Meaning in MD | Display |
|---|---|---|
| command 00 (SD) = 2 | bit 5 is 0, or state 1 | NO SD CARD |
| 1 | mount or unmount pending, or idle | busy, asks again |
| 3 | track being loaded | busy |
| 0 and command 07 = 1 | SD-Audio card with at least one AAC or MP3 track | normal |
| 0 and command 07 = 0 | mount failed (state 2) | NO SD AUDIO TRACK |

* An open lid counts as "no card" whatever MD says (`sc_app` 00909164, property 4007).
* "Not SD-Audio", "empty", "damaged" and "FAT32" are therefore the same thing for the user: a present card whose SD-Audio mount failed.
* While CD is selected, SC asks 10 02 every 0.6 s instead of command 00 (`sc_app` 00909be8).
* After status 0, SC reads 0C, 07, 09 for each playlist, 0B and the titles 08 and 0A (`sc_app` 00908778, 00908490).

## 7. Adding a third case: plain MP3 files

SC needs no change to accept the medium: report status 0, a playlist count above 0 and matching answers to 08, 09, 0A, 0B, 0C. SC treats playlists like the albums of an MP3 disc
(`sc_app` 00908778 loops over all of them), but the stock MD never reports more than 1, so test several folders.

**Where to decide.** All three calls of `sda_mount_and_index` load their target from one literal, **00907cd0**. Point it to a new function and every mount and unmount passes through new code:

| Call at | Situation | New code should |
|---|---|---|
| 009071fc | card gone | drop the MP3 list, then call 00906e9c as before |
| 00907378 | unmount (source change, session) | close files, set the plain flag to 0, return 0 **without** calling 00906e9c if the card was plain |
| 009073f0 | mount, right after 0091ee7c | look at the card, see below |

At 009073f0 the polled driver has usually just started the card and FFS is mounted. Suggested order:

1. Call `ffs_reset` if 0091ee7c skipped its work (it does nothing when `usr_pnl_own_checked` 00d271d4 is already 1) or if the SD-Audio driver ran since.
2. `ffs_find_first("A:\\SD_AUDIO\\SD_AUDIO.TKM", 0, block)` = 0: SD-Audio card, call 00906e9c.
3. Otherwise scan for `*.MP3`. If any: remember "plain", return 0 (the state becomes 4). If none: return -1 (state 2, "NO SD AUDIO TRACK").

For an SDHC card step 2 must never reach 00906e9c, because the SD-Audio driver waits for such a card for ever (`md_sd.md`, bug 1).

**What else must know the plain flag:** the answers 08, 09, 0A, 0B, 0C and the track load (request 3 -> 00907068 -> 0092d4c8). `sda_manager_poll` clears `usr_session_open` after the mount (0090740c).
Set it back to 1 afterwards for a plain card, or command 0E for a disc will first run an unmount.

**Reading during playback.** Commands for medium 1 do not touch the card. SC opens a session before SAVE and LOAD; the unmount call then tells the MP3 reader to stop. Give the reader its own FFS handle (not 00d4f13c) and guard FFS with one free semaphore.


**Speed.** One polled read costs about 4 ms plus 1-2 ms per sector: 250-500 KB/s for long reads **[E]**, 40 KB/s are needed at 320 kbps. The time hardly depends on the SD clock, because the driver looks for data only
once per 2 ms tick (0092a190). It keeps the CPU busy meanwhile; tasks of equal priority still get their 1 ms slices.

### FFS calls for new code

| Function | Signature | Notes |
|---|---|---|
| 0091ca10 | `int ffs_reset(void)` | start card and mount; result is always 1, check with the next call |
| 0091a518 | `int open(char *path, int mode, int *handle)` | mode 0 read, 1 write, 2 both, 0C directory |
| 0091a0dc | `int create(char *path, int attr, int *handle)` | |
| 000006c8 | `int ffs_read(int handle, void *buf, uint n, ushort *done)` | n at most 65535 |
| 0091a794 | `int write(int handle, void *buf, uint n, ushort *done)` | |
| 0091b690 | `int lseek(int handle, int whence, int offset, int *pos)` | whence 0 start, 1 current |
| 0091b140 | `int close(int handle)` | |
| 0091d08c, 00000cd4 | `ffs_find_first(char *pattern, int attr, uchar *block)`, `ffs_find_next(uchar *block)` | attr 10 includes directories |

All return 0 or a DOS error (`ffs_errno`). They block, never yield, and may be called from tasks 1 or 2 only one at a time. No long file names.

## 8. Interface between file system and driver

FFS calls `ffs_dev_read` / `ffs_dev_write` (0091e094, 0091dad8) with {+0 drive, +2 result, +4 count, +8 buffer, +0C sector relative to the partition}. They add `ffs_partition_start` (00d88600) and call
**0092a9c4(req)**. `ffs_dev_command` 0091d9c8(op, sector, count, buf) builds the same request from arguments.

| Offset | Type | Field |
|---|---|---|
| 00 | u16 | command |
| 04 | u32 | absolute sector number, always 512-byte sectors |
| 08 | u16 | number of sectors, at most 65535 |
| 0C | ptr | buffer, at least 2-byte aligned |

| Command | Work |
|---|---|
| 0 | reset the controller (0092b0f4), start the card (0092987c), read CID, CSD, SCR and SD status (0092a6a8, result ignored), clear change flag 1 |
| 3 | read. If change flag 1 is set, start the card first (without 0092a6a8). CMD18 with automatic stop |
| 4 | write, CMD25 with automatic stop. Does not look at the change flag |
| 0C | capacity in bytes, u32 stored at *buf; 30 if the change flag is set |
| 0D | 0 same card, 30 card changed |

Any other command gives FD.

| Driver code | Cause | Command result | DOS error |
|---|---|---|---|
| 64, 65, 66 | no answer to ACMD41, FIFO error, wrong voltage | FD | 1F |
| 67, 68 | no response, data time-out | 04 | 1F |
| 69 | data CRC | 43 | 1F |
| 6A | no end of transfer | 02 | 1E |
| 6C | CMD55 refused | 07 | 16 |
| 6D, 6E | card type not supported | 30 | 15 |
| 6F | write protected | 2F | 13 |
| C8-DA | error bits in the card status | FD, FE, FF, 42, or 03 for write protection | 1F, 1D for 03 |
| 12C | card stays in the wrong state, 1000 polls | 01 | 1F |
| 12D | not ready after 400 x ACMD41 | FD | 1F |
| change flag | | 30 | 15 |

There are no retries in the driver. FFS retries the MBR and boot sector twice, only after "changed" (0091dc00).

it is used as partition start instead of the MBR entry. The FAT type comes from the text at +36; **a FAT32 volume passes as FAT12** and then looks empty.

## 9. Card start-up and cards above 2 GB

### 9.1 Start-up, command by command (0092987c, 0092a6a8) [E]

Clock: divider 20 = /128 during identification, 0 = /2 afterwards. The input clock is probably 27 MHz (inferred: GIO_FSEL selects a clock output, and a DSC24 divides the 54 MHz ARM clock by 2 after reset), giving 211 kHz and 13.5 MHz.

| Step | Command | Argument | Remarks |
|---|---|---|---|
| 1 | controller reset | | 0, 2 ms, 7, 12 ms; 512-byte blocks, 1 bit |
| 2 | | | 100 ms wait, clock on |
| 3 | CMD0 | 0 | 100 ms inside the command, 100 ms after it |
| 4 | CMD55 | 0 | no answer: treat as MMC (CMD0, then CMD1 with 00FFC000) |
| 5 | ACMD41 | **00100000** | repeated with CMD55 every 12 ms, at most 400 times (4.8 s). Needs OCR bits 23:15 all set |
| 6 | CMD2, CMD3 | 0 | card address |
| 7 | | | clock /2 |
| 8 | CMD10, CMD9 | address | CID, CSD |
| 9 | CMD7, CMD16 | address, 200 | |
| 10 | CMD55 + ACMD51 | 0 | SCR, 8 bytes |
| 11 | CMD55 + ACMD6 | **0** | 1-bit bus, for every card |
| 12 | CMD55 + ACMD13 | 0 | SD status, 64 bytes; card type above 1 gives an error that nobody checks |

From step 8 on a CMD13 precedes CMD10, CMD9, CMD7 and every CMD55. Total 372 ms; no card 434 ms; a card that never gets ready 5128 ms, result FD.

A read is CMD13, block count, CMD18 with **sector x 512**, 256 halfwords per block by hand, wait for the end flag. Writing is the same with CMD25.

### 9.2 Everything that assumes a small card

| Place | Assumption |
|---|---|
| 009298b8 | no CMD8 |
| 00929a14 | CMD8 is not in the command table; sending it gives D1 |
| 009297ac | ACMD41 without the high-capacity bit; bit 30 of the answer is ignored |
| 00929340, 00929270 | byte addresses, 32 bits: overflow from sector 800000 (4 GB). The same in the unused 00928f28, 00928fc4, 00929678 |
| 0092a448 | capacity from a version 1 CSD |
| 0092aa30, 0092ad68 | capacity in bytes, 32 bits: wraps at 4 GB |
| 00133998 | geometry table ends at 2 GB; harmless |
| 0091dc00 | FAT12 and FAT16 only, clusters up to 32 KB |
| 0091c080, 0091ca78 | 16-bit first cluster; free cluster count cut to 16 bits (0091cafc) |
| 00922fc4 | free and total space in bytes, 32 bits (00923014-00923030). From 4 GB free space on, the size checks in 0091f674, 0091f924, 0091fe74 and 009201f4 see a wrong number |
| 00928b1c | formats at most 2 GB, from the wrapped capacity. After a change of the driver alone, a larger card could get a volume that is much too small |

Sector numbers in FFS are 32 bits wide. No free-space or capacity figure is ever sent to SC.

### 9.3 Tested change for SDHC and SDXC [E]

| Address | Old | New |
|---|---|---|
| 00929a70 | `e3e00000` mvn r0,#0 | `e3a00003` mov r0,#3: commands missing in the table get a plain 48-bit response |
| 009298b8 | bl 0092a93c | bl *cmd8* |
| 009297ac | moveq r5,#0x100000 | bleq *ocr* |
| 0092992c | bl 00929780 | bl *ready* |
| 00929340, 00929270 | `e1dcc1b4` ldrh r12,[r12,#0x14] | `e1dcc0be` ldrh r12,[r12,#0xe] |
| 0092a8f8 | bl 0092a448 | bl *capacity* |

The unused halfword 00d8e436 (card record +0E) holds the address unit: 512 or 1.

```c
/* cmd8: r0 = 4999, r4 = ctx (00d8df9c). Must keep r4 and r5 */
sdp_delay(4999);                                    /* 0092a93c */
*(ushort *)(ctx + 0x2a) = 8; *(uint *)(ctx + 0x24) = 0x1AA; *(ushort *)(ctx + 0x28) = 0;
ocr_arg = sdp_command(ctx) == 0 ? 0x40100000 : 0x00100000;      /* 0092a230 */

/* ocr: puts ocr_arg into r5, may use r0-r3 and r12 only. This one has to be assembler */

int ready(uchar *ctx) {                             /* around the ACMD41 loop */
    int r = sdp_wait_ready(ctx);                    /* 00929780 */
    if (r == 0) *(ushort *)0x00d8e436 = (*(ushort *)(ctx + 2) & 0x4000) ? 1 : 512;
    return r;
}

int capacity(uint *card, ushort *csd) {             /* csd[n] = CSD bits 16n+23 : 16n+8 */
    if ((csd[7] >> 6 & 3) != 1) return old_capacity(card, csd);     /* 0092a448 */
    card[1] = (((csd[3] & 0x3FFF) << 8 | csd[2] >> 8) + 1) << 10;
    ((ushort *)card)[10] = 512;
    return 1;
}
```

Results with the modelled cards: SD 1.x 119 MB, SD 2.0 1 GB, 1.9 GB (1024-byte blocks) unchanged; SDHC 8 and 32 GB, SDXC 64 GB start in 372 ms, right capacity, reading and writing beyond 4 GB correct; no card as before. With this change the stock file service also works on an SDHC
card whose first partition is FAT16 of up to 2 GB, even when the partition starts at 6 GB. The machine code is in `work/md_files/t6_sdhc.py`. **Not tried on a real card.** The model answers ACMD41 like an SDHC card: it becomes ready only after CMD8 and with the high-capacity bit.

Main risk on real hardware: this driver writes bare command numbers and leaves the response type to the controller (bits 10:8 of 05100000 = 0). The MN5772 is older than CMD8 and may not expect a response to it. Controllers of the TMIO
family accept an explicit type; for CMD8 that would be 0408 in the command register (general knowledge about the family, not from this firmware). In that case write the registers directly instead of calling 0092a230.

Block or rewrite "format" (0F) at the same time, see 9.2.

## 10. Bugs and surprises

1. Card-detect glitch, section 6.1.
2. Set names shorter than 8 characters, section 3.
3. A file left open blocks the service until 05 is sent, section 5.
4. When the card is too full for the folder itself, the user reads FAILED instead of SD CARD FULL (0091f794 maps every mkdir error to -3).
5. Deleting `DZOWNPNL.PNL` (12 with medium 1) fails with -104 unless the file is in the cache.
6. An empty folder is searched again by every 0D, because "no file" and "not searched" are both -1 (0091fc50).
7. Free space is counted by reading the whole FAT after every `ffs_init`: 0.5 s with 240 FAT sectors.
8. The read command has no limit: n above 2012 overwrites the start of the transfer buffer (00d27c14). SC never asks for more than 2000.
9. Every unmount mounts SD-Audio again (also in `md_sd.md`).
10. SC repeats a read (09) or write (0A) whose answer is late up to three times. Packets have no sequence number, so a repeated write is stored twice and a repeated read skips data.
11. Unused: 30 of the 135 functions have no caller and 6 more are only called by those, among them directory reading, attributes, close-all, change directory, drive formatting (its hook always fails) and the clock function, which reads uninitialised stack.

## 11. Stored data and going back to stock

| Data | How validity is decided | Depends on firmware version |
|---|---|---|
| `.SPD` | 16-byte text | no |
| `.SWV` | WAV header | no |
| `.PNL` | text, checksum if marked as present, same medium and ID | no; files without checksum are accepted |

This part stores nothing in flash or EEPROM, and SC and MD do not compare versions here.

* Files written by a modified firmware remain readable by v2.3 if names, sizes and layouts stay as above.
* If a new firmware returns another ID for SD cards (command 0C), v2.3 ignores the panel data saved with it, without an error.
* A FAT32 card of standard capacity shows no files under v2.3 and cannot be saved to, but it is not damaged; only the format command writes to it **[E]**.
* The update card itself must still meet the boot loader's rules (FAT12, `md_boot.md`), whatever the application can read.

## 12. Corrections to other notes

* `protocols.md`: the argument called `own` is the medium, 0 audio CD, 1 SD, 2 MP3 disc. Command 11 is explained in section 3.3.
* `md_kernel.md` 4.1: of the "seven save functions", 0091fc50 and 00920a8c only search the folder.
* [SM]: TEST.TET is not in the root directory.

## 13. Tests

`work/md_files/`: `mf_emu.py` (host, card, clock, two tasks, FAT writer and reader), `t1_start.py` (start-up trace), `t2_cards.py` (card types), `t3_detect.py` and `t9_glitch.py` (detection), `t4_files.py` (all commands), `t5_edge.py`

## 14. Open questions

* Real SDHC cards in this unit: whether the MN5772 delivers the response to CMD8 with response type bits 0 (section 9.3), and signal quality at the assumed 13.5 MHz. Both need hardware.
* Input clock of the MN5772: 27 MHz is inferred. A measurement on GIO16 would settle it.
* How often the card-detect bit really glitches, for example while the controller is being reset by one driver and sampled by the other task.
* Whether the MN5772 buffers one block or two. This decides between about 250 and 500 KB/s.

## Corrections by the second reader

* **00907378** (wrong): Section 7, table of the three mount calls: 00907378 is 'unmount (source change, session)'; new code should 'close files, set the plain flag to 0, return 0 without calling 00906e9c if the card was plain'.
  **Correct:** With SD selected, a freshly inserted card also arrives at 00907378 first, before 0091ee7c and before the call at 009073f0. The plain flag is still 0 then, so code written to this table calls 00906e9c on a card nobody has looked at. An SDHC card then hangs task 2 for ever. Safe rule: at 00907378 call 00906e9c only if the original code itself mounted the card now in the slot, otherwise return 0. State 0 is already set at 0090733c and the return value is ignored. (mod/src/commands.c, as saved at 12:58, already guards against this; the notes do not.)
* **0092acbc** (wrong): Section 5, rule 2: 'After using the card with any other driver call 0092acbc(1). The polled driver then starts the card again by itself at the next read [E].'
  **Correct:** Do not use 0092acbc(1) for this. The flag it sets (00d8df99) is the one the main loop takes for 'new card inserted'. Unless a driver command 0 or 3 clears it before task 1 makes its next pass, the firmware stops SD playback, clears usr_session_open, drops the panel cache, and unmounts and mounts the card again. Called from task 2 (mount hook, MP3 reader) this can repeat endlessly. It is harmless only in task 1 when the read follows at once. Use driver command 0 instead (0091d9c8(0,0,0,0), or ffs_reset 0091ca10): it restarts the card and leaves the flag clear. The same handling is triggered after a format, because 00928b1c calls 0092acbc(1).
* **0091eb1c** (wrong): Section 5: usr_req_stop_sda - 'task 2 clears it when done'; rule 1: 'The stock code is safe only because SC sends one command at a time.'
  **Correct:** The hand-over has a hole. Task 2 also clears usr_req_stop_sda without releasing the card: 0091ee7c calls usr_dir_cache_reset 0091eadc, which writes 0 at 0091eb1c. A 10 1B 1 that waited in the dispatcher during a card change sets the flag just before that. Task 1 then goes on, and both tasks run the polled driver at the same time on one controller and one context (00d8df9c). Window: SD selected, card just inserted (usr_pnl_own_checked = 0). New code must not rely on this flag alone. Replacing the store at 0091eb1c by a no-operation closed the hole in the model.
* **00907198** (overstated): Section 6.1, bug: after one bad card-detect sample the file service says 'no card' until the card is taken out, 'while SD-Audio goes on [E]'.
  **Correct:** True only if the bad sample is taken by task 1. If it falls into task 2's poll, the same poll also tests the raw bit: SD-Audio closes the player and goes to state 1, and command 00 answers 2 (no card). It stays there although the card is back, because no change flag is set. Only re-inserting the card or a new mount request (source selected again, session closed) recovers it. The two-word fix in 0092ada4 does not cure this half.
* **00922cc4** (wrong): Section 4, results: '-1 not possible (also "another file is open"), -2 bad number, read error or no session'.
  **Correct:** With another file still open only 03 answers -1. Opening, deleting and one-step reading (01, 04, 0B, 0E, 12, 14, 1C, 1F, 20) answer -104, as if the file did not exist. The creating commands (00, 13, 1E) answer -3 and also run ffs_init, which destroys the open handle; 0E does so too. 'Bad number' is -2 only for the open commands (01, 04, 1F); creating gives -3, deleting -104.
* **sc_app 0090999c** (wrong): Section 6.3: after status 0 SC reads 0C, 07, 09 for each playlist, 0B 'and the titles 08 and 0A'. Section 7 asks for matching answers to 08.
  **Correct:** SC never sends command 08. It asks for track titles only (0A). A new playlist or folder title would never be fetched. SC also sends 0D (album 0, track 0) right after 07, so the track-load path runs before the first 09.
* **00a3dc81** (overstated): Section 4, table 'An SDHC card silences the stock MD': rows 'card present at power-up, SD selected' and 'CD selected: from the first 0E for a disc on'.
  **Correct:** At power-up the position of the PLAY SELECT switch does not matter: MD starts with sda_enabled = 1 and begins the SD mount in its first main-loop passes, before SC can select CD. With an SDHC card in the slot at power-up task 2 therefore hangs also with CD selected. Task 2 runs the disc side as well (009248b4, 00924c30), so discs do not play either. The row 'CD selected' holds only for a card put in later. This matters for the way back to v2.3.
* **0092a1dc** (wrong): Section 8, driver codes: '64, 65, 66 | no answer to ACMD41, FIFO error, wrong voltage'.
  **Correct:** A FIFO error (overflow, underflow, illegal access) is code 64 as well. 65 is never returned by this driver. 66 is wrong voltage. 67 is not only 'no response' but also the time-out while waiting to write a block.
* **00d8df99** (wrong): sdp_changed: 'Makes driver command 0D answer 30 and command 3 start the card again; cleared by both'.
  **Correct:** Command 0D only reports the flag and does not clear it. It is cleared by commands 0 and 3. Command 4 (write) neither tests nor clears it. The comment should also say that the main loop (0091f148) treats this flag as 'new card'.
* **0091eea4** (overstated): Section 5: 'DZOWNPNL.PNL is read into RAM (00d27338) just before each SD-Audio mount'.
  **Correct:** Only before the first mount after a card was inserted, or after the file was created or deleted. While 00d271d4 is 1, 0091ee7c does nothing: after a closed session or a source change the polled driver has not started the card and FFS is not freshly mounted when 009073f0 is reached.
* **009073f4** (overstated): Section 6.2, step 4: 'Result 0 gives state 4 (mounted), anything else state 2.'
  **Correct:** Only the low 8 bits of the result are tested. A replacement for 00906e9c that returns an error such as 0100h or A000h counts as mounted. Return 0 or -1 only.
* **00922370** (overstated): Section 5, flag table: usr_req_card_changed - 'task 1 holds back all commands until task 2 has handled it'.
  **Correct:** Only the commands of group 10 wait for this flag. The media commands (00 status, 01 select and so on) are still answered, as long as no 10 xx command is already waiting in the dispatcher.
