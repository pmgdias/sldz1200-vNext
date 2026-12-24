# MD application: CD drive, disc recognition, MP3 track list, disc file reader

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Covers `md_app` 009229e0-00929544 (152 functions, names in `md_cd.csv`): the player for audio CDs and MP3 discs up to the point where MP3 frames go to the
decoder, plus three smaller blocks that lie in the same range: file wrappers of the user-data store, the card formatter, and the first half of the polled SD
driver.

How to read this file:

* Statements without a mark are shown by the code at the cited address. "(emulated)" means the firmware's own code was run against a model of the drive and behaved
  that way; no statement was tested on a real unit. "(inferred)" goes beyond the code. "(OM)" is the owner's manual.
* Addresses are `md_app`, hexadecimal without prefix. Register contents, masks, command codes and structure offsets are hexadecimal too. Counts, sizes and times are
  decimal unless marked.
* A *position* is counted in 1/75 s (one CD frame, 588 samples), also for MP3. A *sector* is 2048 bytes on a data disc and 2352 on an audio CD.
* File offset in `DZ12MD.DAT` = address - 00900000 + 37820 for all code addresses given here.
* Functions named `cdmp3_`, `media_`, `svc_`, `dec_index_`, `sdplay_` belong to the neighbouring part and are described there (`md_play.csv`).

## 1. Summary

* The drive is a normal ATAPI CD-ROM drive, driven by polling. There is no interrupt and nothing time-critical in this layer.
* A disc with at least one audio track is an audio CD. Otherwise the **last data track** is searched for an ISO 9660 file system with `*.MP3` files. If there are none, the
  disc counts as "none".
* The search runs once per disc and fills a table in RAM: at most **999 albums, 999 tracks, 1998 entries** together. Folders without MP3 files are left out.
* The MP3 player reads files through `cdf_open`, `cdf_seek`, `cdf_tell`, `cdf_read` and `cdf_read_tail`. Below them is a cache of 8 x 48 KB that task 3 fills. Everything
  finally goes through one function, **`cdf_read_sectors` (00925f70)**.
* **With only that function replaced and a few variables set, the original player opened and played files from another source, at 128, 192 and (with the known
  one-instruction change of the limit) 320 kbps (emulated).** Section 11 is the specification for doing this with the SD card.
* SC never receives folder or file names, only the ID3 title of a track, and that only after the track has been opened once.
* The card formatter **hangs** on cards above 2 GB. This matters as soon as such cards are accepted at all.

## 2. Tasks and layers

| Task | Function | Part in this |
|---|---|---|
| 1 main | link handlers `media_cmd_dispatch` 00930600, `media_cmd_title` 00930488, `svc_cmd_service` 009301a4 | answer SC, store requests in flags; may wait for task 2 or 5 |
| 2 media | `media_task` 0092fdb8 calls `cd_service` (009248b4) every pass and `cd_poll_drive` (00924c30) every 96 ms | state machine, runs all play jobs |
| 3 read-ahead | `cdf_readahead_task` (00925ffc) | fills the cache; started after a successful scan, ended when the disc is forgotten |
| 5 load/eject | `cd_load_task` (009238e8) | one-shot: reads TOC and folders, or ejects |

All tasks have priority 3 and share the CPU in 1 ms slices. Tasks 2, 3 and 5 have stacks of 4 KB.

| Lock | Protects | Used by |
|---|---|---|
| semaphore 1 | the drive and the command buffer 00cf9ea8 | every command sequence. `cd_poll_drive` only tries (`pol_sem`) and skips the test when the drive is in use |
| semaphore 2 | request fields 00cfa832-00cfa85c and their flags | main task and task 2 |

Neither lock is held while data are decoded or sent. The disc code never touches the SD controller, and the SD code never touches the drive.

```
SC command --> media_cmd_dispatch --> cd_request_* --> flags --> task 2: cd_service
                                                   |-- audio CD: cd_play_audio --> atapi_read_audio --> DSP sector ring
                                                   '-- MP3 disc: cdmp3_prepare, cdmp3_stream --> cdmp3_decode_range
                                                                  |-- cdf_open / cdf_seek / cdf_read --> cache <-- task 3 --.
                                                                  '-- cdf_read_tail -------------------------------------. |
                                                                                                                          v v
                                                                                                    cdf_read_sectors --> atapi_read10
```

## 3. ATAPI driver (00924ee4-00925e74)

### 3.1 Registers

16-bit bus on chip enable 1; only the low byte is used except for data.

| Address | Register | Written by `atapi_send_packet` |
|---|---|---|
| 06900010 | data | the 6 words of the command |
| 06900012 | error / features | 0 (no DMA) |
| 06900014 | interrupt reason | 0 |
| 06900016 | sector number | 0 |
| 06900018, 1A | byte count low, high | largest data block the drive may offer |
| 0690001C | device | 0 |
| 0690001E | status / command | A0 |
| 0690002C | alternate status / control | 0A: interrupts off |

GIO18 is the hardware reset of the drive (`atapi_hw_reset`, low for 2-4 ms).

### 3.2 Command sequence and time limits

| Step | Polling | Limit | Result when exceeded |
|---|---|---|---|
| BSY = 0 before the command | 2 ms | 5 s | -2 |
| drive asks for the packet (DRQ, reason 1) | 1 ms, then 2 ms | 1 s | -2 |
| next data block or end of command | 2 ms | 5 s, restarted after every block | -3 |

The limits are 2500 or 500 passes of `dly_tsk(2)`, so they get longer when other tasks use the CPU.

Data come in blocks of at most the byte count, and the driver **counts one block per sector**. For READ(10) the limit is 2352, so the drive can offer only one 2048-byte
sector at a time. If the number of blocks differs from the number of sectors the result is -1.

Each block is copied by the external-bus DMA with interrupts locked (`atapi_read_data_block`). Because the status is looked at only every 2 ms, a data disc is read at most at
1000 KB/s, about 6.5 times normal speed (emulated).

### 3.3 Return values

| Value | Meaning |
|---|---|
| 0 or more | good |
| -1 | drive reports an error (CHECK CONDITION), or unexpected phase or block count |
| -2 | drive never became ready for the command |
| -3 | data phase timed out |
| -10 | aborted (`cd_abort`), only from `cdf_read_sectors` |

### 3.4 Commands used

| Code | Function | Packet bytes that matter | Used for |
|---|---|---|---|
| 00 | `atapi_test_unit_ready` | - | polling, self-test |
| 03 | `atapi_request_sense` | [4] = 12 | after a failed poll or audio read, after an eject, self-test; **not** after a failed READ(10) |
| 1B | `atapi_start_stop` | [4] = 2 | eject |
| 28 | `atapi_read10` | LBA [2-5], count [7-8] | files and folders |
| 2B | `atapi_seek` | | unused |
| 43 | `atapi_read_toc`, `atapi_read_full_toc` | format 0; format 2 from session 1; length 2048 | recognising a disc |
| 4E | `atapi_stop_play` | | service play |
| 55, 5A | `atapi_mode_select`, `atapi_mode_sense` | pages 1A and 01 | set-up, see below |
| A5 | `atapi_play_audio` | LBA [2-5], length [6-9] | service play |
| BB | `atapi_set_speed` | read and write speed [2-3], [4-5] | FFFF, 300 or 150 KB/s |
| BE | `atapi_read_audio` | [9] = 10, [10] = 0 | audio sectors, 2352 bytes |
| BE | `atapi_read_track_control` | [9] = 10, [10] = 2 | one sector with 16 bytes of Q channel, to read the pre-emphasis bit |

Set-up after start-up and after every scan (first two calls of `cd_poll_drive`, state in 00cfa816): page 1A with idle and standby bits and timers cleared, so the drive never spins
down by itself; page 01 with read retry count 32. Both are lost when `cd_play_audio` resets the drive, and are not sent again before the next scan.

## 4. Loading and ejecting

### 4.1 State variables

| Address | Name | Values |
|---|---|---|
| 00cfa81b | `cd_drive_state` | last poll: 0 none yet, 1 no disc (sense 2/3A), 2 any other error, 3 becoming ready (2/04/01) or disc changed (6/28/00), 4 ready |
| 00cfa81c | `cd_drive_state_seen` | value already acted on |
| 00cfa819 | `cd_load_step` | 0 nothing loaded, 1 scan running, 2 scan done, 3 eject running, 4 eject done, 5 disc loaded |
| 00cfa81a | `cd_eject_pending` | 1 from the eject command until task 2 has processed the end |
| 00cfa81d | `cd_status` | 0 ready, 1 loading, 2 no disc, 4 unknown |

### 4.2 Sequence (emulated)

1. `cd_init` runs before task 2 starts. A drive that does not answer within 2 s is never used again (00cfa815).
2. Every 96 ms `cd_poll_drive` tests the drive. State 3 gives status 1 (loading).
3. State 4 with load step 0 starts task 5: `cd_read_disc` (section 5). **The first scan after power-on starts with a fixed wait of 3 s** (00cfa817). With a disc that was ready
   1.1 s after power-on, the status became "ready" at 4.8 s.
4. When the scan is done, task 2 copies the audio limits, sets load step 5 and status 0. A disc without usable content also ends in status 0; the media type tells the difference.
5. Any other error state (2) during loading, such as an unreadable disc, also ends in status 0, with empty tables and media type 2.
6. Eject (link command 02 with argument 1): `cd_stop_or_eject` stops all jobs, waits until task 5 is free, starts it in step 3: speed 300 KB/s, START STOP UNIT with LoEj. If the drive answers
   4/53/00 (load or eject failed) it is reset. Then all tables are cleared.

The slow speed set before an eject stays for the next disc: MP3 discs go to full speed when the first track is opened, audio CDs with the third play request (00cfa814).

Two weaknesses (both emulated):

* **An eject during a folder scan blocks the main task until the scan has ended**, and with it every answer to SC: 20 s for 200 folders at 100 ms per command.
* A new scan needs load step 0, and only an eject command or a restart leads back there. If a disc disappears any other way the status becomes 2, but the next disc is reported as ready
  with the **old** tables.

## 5. Recognising a disc (`cd_read_disc`, 00926fe0)

1. READ TOC format 0 fills `toc_tracks` (00cf94a0) with start address and control bits of each track. Each track ends one sector before the next begins.
2. READ TOC format 2 gives the lead-out of every session. The track in front of each lead-out ends there, which removes the gap between sessions. The lead-out is calculated relative to
   the start of track 1.
3. `toc_calc_disc_id` (00926cb4) makes the identity number.
4. `toc_build_audio_list` (00926dc4) copies all tracks without the data bit (control bit 2) to `toc_audio_tracks` (00cf8a98).
5. Audio tracks found: the disc is an audio CD, done. Data tracks on it are ignored.
6. Otherwise `iso_scan` runs on the last data track, that is, on the last session of a multisession disc.

| Disc | Result (emulated) |
|---|---|
| ISO 9660 with MP3 files | MP3 disc |
| several data sessions | only the folders of the last session are searched; a normal multisession disc repeats the old files there |
| audio and data mixed, CD Extra | audio CD |
| data disc without MP3, not ISO 9660, or with an unreadable folder | type 2, no disc |

Track record, 14h bytes, the same for both tables:

| Offset | Field |
|---|---|
| +00 | first LBA |
| +04 | last LBA |
| +08 | first position in the play list (audio list only) |
| +0C | last position |
| +10 | ushort, ADR and control from the TOC |
| +12 | short, control from the Q channel of the first sector, -1 = not read yet |

Limits: audio is cut at LBA 360,000 (80 minutes); tracks that begin later are dropped.

The identity number is the CDDB formula: digit sum of all start times mod 255 in bits 31-24, length in seconds in bits 23-8, number of tracks in bits 7-0. A single-session MP3 disc
has one track, so its number depends only on the disc length in seconds, and two MP3 discs of equal length get the same number. If SC uses it to find stored cue points, they would be
mixed up (inferred).

## 6. ISO 9660 scan (`iso_scan`, 00926aa4)

1. Sector "track start + 16" must begin with `01 "CD001" 01`. Only this primary volume descriptor is read. **Joliet and Rock Ridge names are not used.**
2. The path table (little-endian copy, address at +8C, size at +84) is read, at most 40,960 bytes. This is the folder list.
3. For every folder, in path table order: read its first sector, take its size from the `.` record, skip `.` and `..`, walk through all records.
4. The first MP3 file of a folder adds an album entry, then the file is added. The root folder is called `ROOT`.
5. When a list is full the scan stops and what was found is used. When a sector cannot be read (10 attempts) the whole scan fails and the list is cleared.
6. Task 3 is started.

Each folder costs at least one READ(10) command for a single sector, so discs with many folders load slowly.

### 6.1 Which files are accepted (`iso_is_mp3_name`, 00926898)

A name of more than 4 characters that ends in `.MP3`, or contains `.MP3;` anywhere. M and P may be lower case. The content is not looked at.

| Name | Accepted (emulated) |
|---|---|
| `SONG.MP3;1`, `song one.mp3`, `SONG2.Mp3;1`, `.MP3;1` | yes |
| `X.MP3;12345`, `Z.MP3;1.TXT` | yes |
| `.MP3` | no |
| `Y.MP3.BAK;1`, `Q.MP33;1`, `MP3;1` | no |

Of the record's flags only "folder" is checked. Hidden and associated files and files of size 0 count as tracks; the parts of a multi-extent file count one by one.

### 6.2 Order

There is no sorting. Albums follow the path table, which ISO 9660 orders by depth, then by parent folder, then by name: all folders of the first level come before any of the second. Tracks
follow the folder records, which the standard wants sorted by name. That is why the owner's manual recommends names that start with 001, 002 and so on, and warns about folders within
folders (OM).

### 6.3 Limits (emulated)

| Limit | Value | What happens beyond |
|---|---|---|
| tracks on the disc | 999 | the rest is ignored |
| albums | 999 | the rest is ignored |
| entries (albums + tracks) | 1998 | the rest is ignored |
| path table | 40,960 bytes, e.g. 1024 folders with 31-character names | later folders are ignored |
| name | 32 characters stored, up to `;` | cut |

### 6.4 Bug: missing files in large folders

If the records of a folder fill a sector to the last byte, `iso_dir_advance` (0092676c) counts the folder offset 2048 too high and stops one sector early. With 44-byte records (11-character
names) a folder with 120 files showed only 91, one with 200 files 183 (emulated). In most folders no record ends exactly at a sector end, and nothing is lost.

## 7. Album and track list (`mp3l_`)

### 7.1 Layout

Header:

| Address | Type | Content |
|---|---|---|
| 00cd1184 | ushort | number of entries, at most 1998 |
| 00cd1186 | ushort | number of albums |
| 00cd1188 | ushort | number of tracks. **Not 0 makes the disc an MP3 disc** |
| 00cd118a | ushort | index of the album being filled |
| 00cd118c, 00cd11dc | 50h each | work entries |

Entries from **00cd122c**, 50h bytes each, up to 00cf828c:

| Offset | Type | Album entry | Track entry | Written by |
|---|---|---|---|---|
| +00 | char[32] | folder name (`ROOT` for the root), padded with zeros | file name without version | `mp3l_make_entry` |
| +20 | char[32] | FF | title: all FF until the track has been opened, then the ID3 title or all zeros | `mp3l_make_entry`, `mp3l_set_title` |
| +40 | uint | first sector of the folder (not used later) | first sector of the file | `mp3l_make_entry` |
| +44 | uint | 0 | size in bytes | `mp3l_make_entry` |
| +48 | ushort | number of tracks | index of its album entry (never read) | `mp3l_append` |
| +4A | uchar | 2 | 1 | `mp3l_make_entry`, `mp3l_add_album` |
| +4B | 5 bytes | 0 | 0 | |

An album entry is followed directly by its tracks. Lookups depend on that: entry of track *t* = entry of its album + 1 + *t*. Albums are found by counting type 2 entries from the start.
Strings of 32 characters have no terminating zero.

### 7.2 Access

| Function | Purpose | Called by |
|---|---|---|
| `mp3l_clear` 009277c4 | empty the list | scan start, `cdf_reset` |
| `mp3l_add_album` 009279b8, `mp3l_add_track` 00927960 | add an entry from `{uint sector, uint size, char *name, uchar name_length}`; 0, or -1 when full | `iso_scan` |
| `mp3l_find_album` 00927550, `mp3l_find_track` 009275f4 | index or -1 | the functions below |
| `mp3l_get_album_count` 00927a14, `mp3l_get_track_count` 009275cc | counts | link commands 07, 09 |
| `mp3l_get_title` 00927758 | pointer to the title field, or 0 | link command 0A, `cdmp3_open` |
| `mp3l_set_title` 009276ac | write the title | ID3 readers 0092e394, 0092e4c0, 0092e9f0 |
| `mp3l_get_extent` 00927780 | sector and size | `cdf_open`, `cdf_read_tail` |
| `mp3l_get_album_name` 00927a20 | pointer to the folder name | nobody |

There is no lock. The list is written only by task 5 while the status is "loading", and titles only by task 2.

`cdmp3_open` looks at the first byte of the title field: FF means "unknown", and only then the ID3 tags are read.

## 8. What SC gets

The first argument of a link command holds the album in bits 23-12 and the track in bits 11-0, both starting at 0; bit 24 = 0 selects the disc. All answers need status 0 and no eject in progress,
otherwise the value in the last column is returned.

| Command | Function | Audio CD | MP3 disc | Not ready |
|---|---|---|---|---|
| 00 status | `cd_get_status` 00923d88 | 0 ready, 1 loading, 2 no disc | also 3 while a track is being opened | |
| 03 type | `cd_get_media_type` 009239dc | 0 | 1 | 2 |
| 07 albums | `cd_get_album_count` 00924e84 | 1 | albums | 0 |
| 08 album title | `cd_get_album_title` 00924ed8 | 32 zeros | **32 zeros** | 32 zeros |
| 09 tracks | `cd_get_track_count` 00923c08 | tracks, whatever the album | tracks of the album | 0 |
| 0A title | `cd_get_track_title` 00923c68 | 32 zeros | title field: 32 x FF before the first opening | 32 zeros |
| 0B length | `cd_get_track_length` 00923a30 | in 1/75 s; track 999 = whole disc | **always FFFFFF** | 0 |
| 0C identity | `cd_get_disc_id` 00924e44 | number | number | 0 |
| 0D open | `cd_request_prepare` 00923b0c, `cd_request_seek_hint` 00923b80 | nothing | opens the track | nothing |
| 05 play | `cd_request_play` 00923ec8 | plays | plays; position 0 of a new track opens it first | silent sectors, bit 31 set |
| 11 seek hint | `cd_get_seek_hint` 009242bc | 0 | file offset | 0 |

A data disc without MP3 files answers type 2, 0 albums, 0 tracks and a track length of 4500 (one minute).

**Commands 11 and 0D belong together.** Command 11 (argument 2 = position) returns the byte offset of the MP3 frame at "position - 20". SC can keep it with a cue point and send it back with
0D (argument 2 = position, argument 3 = offset) when the track is opened again. MD puts it in its seek index, so the first jump to that cue point does not have to count all
frames from the beginning. For position 4000 (53 s) of a 320 kbps track the jump took 4 group reads with the hint and 44 without (emulated).

## 9. Disc file reader (`cdf_`, 00925f70-009265e0)

### 9.1 Functions

One open file, no handle. All except `cdf_read_sectors` run only in task 2.

```c
uint  cdf_open(int album, int track);       /* 009265e0: size in bytes, 0 = no such track; position 0, cache emptied */
uint  cdf_seek(uint pos);                   /* 00926308: new position; pos >= size is ignored and the old position returned */
uint  cdf_tell(void);                       /* 009261e0 */
uint  cdf_read(void *buf, uint n);          /* 009263e4: n, or 0 on error */
char *cdf_read_tail(int album, int track);  /* 0092636c: last 128 bytes of the file, 0 on error; not through the cache */
void  cdf_flush(void);                      /* 00926580: wait for all reads, empty the cache */
int   cdf_read_sectors(uint lba, uint count, void *buf);   /* 00925f70: 0, or -1 -2 -3 -10 */
```

What callers rely on or have to know:

* `cdf_read` waits (`dly_tsk(2)`) until the data are there. It has no time limit of its own.
* It returns **n even when the file ends earlier**; bytes beyond the end are not written.
* It returns 0 when fewer than 2 bytes are left.
* After an error it returns 0. Bytes in front of the bad group have been copied and the position has moved by that amount. Calling again reads the group again.
* `cdf_seek` does not wait, but starts the reading.
* The block size 00c57d64 must be 2048. It comes from the volume descriptor and is 0 after power-on; then every open ends in error code 10 (emulated).

### 9.2 Cache

| Item | Value |
|---|---|
| group | 24 sectors = 49,152 bytes |
| slots | 8, at 00c59984 + slot x DB00 (room for 24 sectors of 2336 bytes) |
| slot of a group | group number & 7 |
| state 00c57c3c[8] | 0 empty, 1 being read, 2 good, 3 failed |
| group number 00c57c44[8] | FFFFFFFF = none |

`cdf_prefetch` (0092628c) requests the current group, the **next** one and the **previous** one, in this order, if they are not in their slots. So the player is only one group ahead: when it enters a
group, the following one is requested. Older groups stay for jumps back.

| Bit rate | One group lasts | All 8 slots |
|---|---|---|
| 128 kbps | 3.1 s | 24.6 s |
| 192 kbps | 2.0 s | 16.4 s |
| 320 kbps | 1.2 s | 9.8 s |

Requests go to task 3 as 16-byte messages from a pool of 8 (00c57c64): +4 group, +8 slot, +A quit flag, +C result. Mailbox 1 carries requests, mailbox 2 free messages.

**Jumps.** To jump into a part of a track that was not played yet, `cdmp3_decode_range` reads the header of every frame from the last known one on, so all groups in between are read from the
disc. The cost grows with the bit rate: one minute of music is 0.96 MB at 128 kbps and 2.4 MB at 320 kbps, at best 1 and 2.4 s of reading.

### 9.3 Errors and late data

`cdf_read_sectors` tries 10 times when the drive reports an error, without a pause and without reading the sense data. Time-outs (-2, -3) and aborts (-10) are not repeated. The whole group of 24 sectors
fails together.

| Case | Result (emulated, 80 ms access time assumed) |
|---|---|
| sector fails 9 times, then succeeds | read succeeds after 0.9 s |
| sector cannot be read | `cdf_read` returns 0 after 0.8-0.9 s, and after about 1 s for every new attempt |
| drive stops in the middle of the data | 0 after 5.1 s |
| drive stays busy | 0 after 5 s |
| abort flag set during a read | 0 within 0.1 s; the rest of the data is read and thrown away |
| data simply come late | the player waits; nothing is lost until SC's own buffer runs empty |

A prefetched group that failed costs one failed `cdf_read` before it is read again.

What the player does with a failed read: it sets error code 10 and fills **the rest of the current play request** with silent sectors. The next request starts normally, so a single failed group can
silence several seconds, depending on how much SC asked for (emulated).

**Files at the very end of a disc:** task 3 always reads 24 sectors, also when the file ends earlier. If the disc has fewer readable sectors after the file, the drive reports an error and the last group,
up to 2 seconds of music, cannot be read. Recording programs normally add 150 empty sectors, so this is rare.

## 10. Audio CD playback (`cd_play_audio`, 00924480)

* Sectors go straight from the drive into the ring that the DSP sends to SC.
* As soon as 16 slots are free, up to 32 sectors are requested. If no 16 slots become free within 500 ms the job ends.
* Header word 0: the track the sector really belongs to, plus 04000000 if the track at the start of the request has pre-emphasis. Word 1: position in that track. With track 999: 999 and the
  position on the disc.
* A request may start before position 0 or run past the end of a track. It then plays on in the neighbour track, and the headers change accordingly (emulated).
* The part beyond the last track is sent as zeros with a normal header.

Errors (first two rows emulated):

| Condition | Reaction |
|---|---|
| read error | 10 repeats, then the whole piece of up to 32 sectors is replaced by silence with error code 10 and playback goes on |
| sense 3/02/00 (no seek complete) twice in a row | drive reset, wait 0.5 s, test every 100 ms for up to 10 s, wait another 3 s, go on without a gap in the numbering. If it does not recover: silence for the rest, code 30 |
| -2, command not accepted | silence for the rest, code 20 |
| -3, data time-out | silence for the rest, code 30 |

Silent error sectors carry bit 31 and the code in bits 30-24, for example 90000001. The code stays in 00cfa827 until the next scan, because nobody calls `cd_clear_error_code`; end-of-track sectors of MP3
files sent later still show it (60 instead of 40 in bits 31-24, emulated).

A new play request aborts the running one through 00cfa826 and waits for its end. This took 0.16 s in the model, one drive command.

## 11. Playing MP3 files from the SD card with this code

### 11.1 The place to connect

`cdf_read_sectors` (00925f70) is the only place where the MP3 path touches the drive: `cdf_readahead_task`, `cdf_read_tail`, `iso_scan` and `iso_read_dir_sector` call it. The sector number it gets is
simply "first sector of the file + n". A replacement can give it any meaning, for example (file number << 20) + sector within the file, which allows files up to 2 GB.

```c
int cdf_read_sectors(uint lba, uint count, void *buf);
```

| | |
|---|---|
| lba | list entry +40, plus the 2048-byte sector number inside the file |
| count | 24 from task 3; 1 or 2 from `cdf_read_tail` |
| buf | word aligned, count x 2048 bytes |
| returns | 0 good; negative = the whole group is bad |
| must do | deliver sectors beyond the end of the file without an error (any content) |
| must do | its own locking: it is called by task 3 and, while a track is opened, by task 2. Semaphores 3 and 7-16 are unused; they start at 0, so release one once before use |
| should do | repeat failed reads itself, because one failure silences the rest of the play request |
| should do | return -10 soon after `cd_abort` (00cfa826) becomes 1 |
| must not do | need more than the 4 KB stack of tasks 2 and 3 |

To keep discs working, the hook has to pass disc reads on to the original function.

**What was run (emulated, `work/md_cd/t_virtual.py`):** no disc in the drive; two albums with files of 128, 192 and 320 kbps; `cdf_read_sectors` replaced; DSP hand-over recorded instead of decoded.
Link commands 00, 03, 05, 07, 09, 0A, 0C, 0D and 11 all behaved as with a disc, ID3v2 and ID3v1 titles were found, and every frame arrived complete and in order, also after jumps. The 320 kbps file was
refused with error code 20 by the original firmware and played after changing the one instruction at 0092f7c4.

**Speed needed:** 320 kbps is 40 KB/s. In the model even a source that needed 1 s per 48 KB group stayed ahead of real time. Jumps are what a fast card would improve.

### 11.2 Set-up, in this order

The steps are the ones the test used. They must run while no play job is active, and not in task 3.

| Step | Call or value | Why |
|---|---|---|
| 1 | 00cfa81d = 1 | "loading": SC gets no list data while it changes |
| 2 | 00cfa815 = 1, or another way to stop `cd_poll_drive` | otherwise the empty drive turns the status to 2 within 100 ms (emulated) |
| 3 | `cdf_reset` 009261b8 | list empty, task 3 ended, seek index of the previous medium cleared |
| 4 | per folder `mp3l_add_album`, then per file `mp3l_add_track` | sector = virtual start sector, size in bytes, name |
| 5 | 00c57d64 = 2048 (ushort) | block size for `cdf_open` |
| 6 | 00cf8a90 = 0 (ushort) | no audio tracks, otherwise the medium counts as an audio CD |
| 7 | 00cf828c = identity number | answer to command 0C |
| 8 | `cdf_start_readahead` 00926a50 | task 3 must run; it must have ended before (step 3) |
| 9 | 00cfa819 = 5, 00cfa81b = 4, 00cfa81c = 4, 00cfa81a = 0 | "disc loaded" |
| 10 | 00cfa81d = 0 | ready |

When the card is removed: status 2, then `cdf_reset`. An eject command from SC does the same by itself and also sends eject to the drive.

A good place for the card scan is task 5: it is idle except while a disc is loaded or ejected, and `cd_status` = 1 covers the waiting time.

### 11.3 What needs a decision

* **Disc or SD towards SC.** In the test the card appeared as an MP3 disc (bit 24 of the arguments = 0). SC then needs no change in its MP3 handling, but it may also look at its own disc sensor (GIO2 of
  SC); that has to be checked on the SC side. Showing the files under "SD" means routing the SD branch of `media_cmd_dispatch` and `media_cmd_title` to these functions; SC then probably wants real track
  lengths, which MP3 discs never report.
* **One list.** The list, the cache and the player exist once. Disc and card at the same time need a second list (160 KB) or a new scan at every change. No reference to RAM above 00dcea00 was found,
  so about 3 MB are free (inferred).
* **SD controller.** The SD-Audio driver and the polled driver share it and exclude each other only through the user-data code (see `md_sd.md`). Reading MP3 files while SC loads or saves sample pads needs a common
  lock.
* **Long waits.** `cd_stop_all` and `cd_cancel_play` wait without limit until the running job ends. A card read that hangs also blocks the link to SC.
* `cd_stop_all`, `cd_cancel_play` and `cd_stop_or_eject` must not be called from task 2: they would wait for themselves.
* 999 is reserved as "whole disc" in track numbers, so more than 999 tracks per album cannot be addressed.

## 12. Small changes that help with discs

None of these was tried on a real unit.

| Change | Where | Effect and side effects |
|---|---|---|
| show file names | in `cd_get_track_title` (00923c68): if the first byte of the title is FF or 00, return the pointer minus 32 | file name until an ID3 title is known, and for files without one. Needs a few new instructions |
| same, one word | literal 00927a58: 00cd124c to 00cd122c | SC always gets the file name, at once and for every track (emulated). ID3 titles are no longer read, and files with an ID3v1 tag end with error code 20 in the last silent sectors |
| show folder names | `cd_get_album_title` (00924ed8): return `mp3l_get_album_name(album)` | today always blank. Whether SC displays album titles is not known |
| faster reading | 00925384: `mov r0,#2` (E3A00002) to `mov r0,#1` | doubles the highest read speed to 2000 KB/s (emulated), shortens jumps and loading; the 5 s time limit becomes 2.5 s |
| faster start | `cd_load_task`: skip the 3 s wait (flag 00cfa817, set to 1 in `cd_init`) | first disc 3 s earlier. Why the wait is there is not known |

## 13. Card formatter (009281fc-00928b1c)

Used by the file service (link command 10, through 00921c20 and 00921028). It follows the table of the SD file system specification:

| Card size, sectors up to | Sectors per cluster | Boundary unit |
|---|---|---|
| 16,224 (8 MB) | 16 | 16 |
| 129,792 (64 MB) | 32 | 32 |
| 519,168 (256 MB) | 32 | 64 |
| 2,076,672 (1 GB) | 32 | 128 |
| 4,153,344 (2 GB) | 64 | 128 |
| more | **0** | **0** |

It writes boot sector, partition table, zeros up to the partition, two FATs and 32 sectors of root directory, one sector per command. FAT12 is tried first; more than 4084 clusters switch to FAT16. The data
area starts on a boundary unit. The volume gets the OEM name `Technics`, no serial number (four spaces) and the label `NO NAME`. Example for 2,000,000 sectors (emulated): partition at 245, FAT16 with
245 sectors per FAT, data from sector 768.

`fmt_format_card` returns 0, 252 for an unsupported size, or a status of the polled driver.

**Above 2 GB it never returns:** with boundary unit 0 the loop in `fmt_calc_layout` (009283a8) has no end (emulated with 4,153,345 sectors and more). The original firmware cannot start such cards, so nobody
sees this. Once card start-up is extended, SAVE held for 5 s would freeze the unit. Because the size arrives as a 32-bit byte count, cards of 4 GB and more are seen modulo 4 GB: they
either hang or get a FAT16 partition that is too small.

## 14. Polled SD driver, first half (00928de4-00929468)

One function per card command. They fill the request block `sdp_request` (00d8df9c) and call `sdp_command` (0092a230). The second half, start-up included, is in the neighbouring part.

| Offset | Content |
|---|---|
| +00 | response, 8 halfwords |
| +10 | uint, driver status |
| +18 | data address |
| +1C | ushort, slot (always 0) |
| +20 | ushort, card state from the last CMD13: 3 stand-by, 4 transfer |
| +24 | uint, command argument |
| +28 | ushort, number of blocks |
| +2A | ushort, command; bit 6 set = application command |

| Function | Command |
|---|---|
| `sdp_send_status` 00928de4 | CMD13 |
| `sdp_goto_state` 00928e30 | CMD13, CMD7 |
| `sdp_write_single` 00928f28, `sdp_read_single` 00928fc4 | CMD24, CMD17; unused |
| `sdp_identify` 00929044 | CMD2, CMD3 |
| `sdp_app_cmd` 009290ac | CMD55 |
| `sdp_set_bus_width` 0092914c | ACMD6 |
| `sdp_set_block_len` 009291d8 | CMD16 |
| `sdp_write_blocks` 00929218, `sdp_read_blocks` 00929308 | CMD25, CMD18 |
| `sdp_read_scr` 009293d8 | ACMD51 |
| `sdp_read_sd_status` 00929468 | ACMD13 |

Driver status in this half: 0 good, 67 no answer, 6C CMD55 refused, 6F write protected (hexadecimal), 300 (decimal) card did not reach the state. `sdp_block_request` (0092a9c4) translates them for the file system.

## 15. File wrappers of the user-data store (009229e0-00922fc4)

`usr_fs_open`, `usr_fs_read`, `usr_fs_close`, `usr_fs_delete`, `usr_fs_mkdir`, `usr_fs_get_space` and some unused relatives wrap the FFS file system for exactly **one open file**.

| Status | Meaning |
|---|---|
| -1 | a file is open already, or other error |
| -2, -3, -5, -14, -15 | read, create folder, seek, delete, rename failed |
| -8 | no card |
| -11 | write protected |
| -12 | bad name |
| -100 | not open for this kind of access |
| -104 | not found |

An MP3 player must not use these functions: with only one handle it would collide with loading and saving sample pads. The FFS functions below them (`ffs_read` and so on) take a handle.

## 16. Places in this part that assume a small card

| Address | Assumption |
|---|---|
| 00928f28, 00928fc4, 00929218, 00929308 | command argument = sector x block length (byte address). Wrong for SDHC, wraps at 4 GB |
| 009283a8 | **endless loop** above 2 GB |
| 00928230, 00928308, 0092834c | size classes end at 2 GB; above it cluster size and boundary are 0 |
| 009286b0, 00928700 | sectors x 512 in 32 bits: wraps at 4 GB |
| 00928794, 00928624 | FAT12 and FAT16 only; FAT size, partition start and cluster count are 16-bit |
| 00928970 | partition types 01, 04 and 06 only |
| 00928b1c | card size as 32-bit byte count (`sdp_get_capacity_bytes` 0092ad68) |
| 00922fc4 | free and total space as 32-bit byte counts; callers 0091f674, 0091f924, 0091fe74 and 009201f4 use them to decide "card full" |

Card start-up (no CMD8, no high-capacity bit) and the CSD arithmetic are in the second half of the driver.

## 17. Stored data, going back to the original firmware

* Nothing in this part is stored permanently. The track list, the TOC and all settings of the drive are rebuilt at every start or for every disc.
* No version is checked anywhere in this part.
* The only thing written to a medium is a formatted card. It is a normal FAT12/FAT16 card and does not depend on the firmware version.
* A card that a changed firmware uses as FAT32 cannot be read or formatted by the original firmware. It has to be replaced by a card of 2 GB or less.

## 18. Bugs, dead code, surprises

* Files are lost in large folders under rare conditions (6.4).
* The next disc can get the tables of the previous one if that one left without an eject command (4.2).
* An eject during a long scan blocks the link to SC (4.2).
* Discs whose first track does not start at LBA 0: the last track ends too early by that offset, because lead-outs are calculated relative to track 1 (00926fe0). With a start at 33 the last 0.44 s are missing (emulated).
* The last group of the last file can be unreadable on discs without padding (9.3).
* The error code of the sector headers is not cleared until the next scan (10).
* Service play (00924220) uses the drive's own audio path, not the DSP: 1x speed from the start, 35 % or 90 % of the disc.
* Short-play service mode (00930aa8): the audio list is cut to the first and the last track with 5 s each; the total length keeps the full value (emulated).
* Unused: `usr_fs_seek`, `usr_fs_rewind`, `usr_fs_rename`, `usr_fs_putc`, `usr_fs_getc`, `usr_fs_set_attr`, `usr_fs_ret0`, `usr_fs_get_size`, `cd_wait_play_done`, `cd_clear_error_code`, `atapi_seek`,
  `cdf_reset_copy`, `cdf_size`, `iso_get_block_size`, `cdf_close`, `mp3l_get_album_name`, `sdp_write_single`, `sdp_read_single`.

## 19. Corrections to earlier notes

* The track list starts at **00cd122c**, not 00cd124c, and has 1998 (7CE) entries, not 7CD. The first field is the file name; offsets counted from 00cd124c are 20h too low.
* Link command 11 returns the file offset for a position, and the extra arguments of 0D give it back (`docs/protocols.md`: "not understood").
* Status 1 of link command 00 means "disc is being loaded" (`docs/protocols.md` lists only 0, 2 and 3).
* `md_sd.md` says that task 4 is the twin of task 3 "for user files": task 3 reads MP3 files from the disc.
* `md_play.csv`, 0092feb4: short play keeps the first and the last track, not the first two and the last.

## 20. Open questions

* How SC uses the identity number (section 5) and the file offsets of command 11, and what it shows for a title of 32 x FF.
* Whether SC accepts an "MP3 disc" while its own disc sensor reports an empty slot.
* Real access times of the drive, and with them the real cost of long jumps.
* Why the first scan waits 3 s.
* Flag 20h of the card (00929468): probably "secured mode", but the byte tested (1F) does not fit the SD specification, which has that bit in byte 0.

## 21. Test scripts (`work/md_cd/`)

| Script | Subject |
|---|---|
| `cdemu.py`, `sysemu.py` | drive model, ISO 9660 builder, scheduler; whole disc side with task 2 |
| `t_scan.py`, `t_limits.py` | file names, order, limits, defects |
| `t_read.py`, `t_err.py` | file reader, cache, errors |
| `t_query.py` | answers to SC for eight kinds of disc |
| `t_state.py`, `t_last.py` | loading, ejecting, audio playback, errors |
| `t_virtual.py`, `t_virtual2.py` | other data source, bit rates, seek hint, slow and failing reads |
| `t_names.py`, `t_fmt.py`, `t_misc2.py` | file names, formatter, short play and polling speed |

## Corrections by the second reader

* **md_app 0092f34c, 00924370 (sections 9.3, 10 and 11.1)** (overstated): A single failed group can silence several seconds; for audio CDs the piece is replaced by silence and playback goes on.
  **Correct:** That is only MD's side. SC stops the deck at the first sector with bit 31 and shows TRACK ERROR, for card, MP3 disc and audio CD. A replacement for cdf_read_sectors must repeat failed reads itself. Bit 31 should be sent only if playback really has to stop.
* **md_app 009279b8, 00927960, 00926aa4 (section 6.3)** (overstated): Limit of 999 tracks on the disc: the rest is ignored.
  **Correct:** If the first refused track is the first one of its folder, an album entry without tracks stays at the end of the list and is counted by command 07. SC gets stuck in such an album. Code that fills the list with mp3l_add_album and mp3l_add_track must check the track count before adding an album.
* **md_app 00923c68 (section 12, first row)** (wrong): If the title field starts with FF or 00, return the file name: SC shows the file name until an ID3 title is known.
  **Correct:** SC keeps the first answer that does not start with FF and does not ask again while the track stays current. After a jump it asks for the title before the track is opened, so the ID3 title would never appear. Replace only 00 by the file name and leave FF as it is.
* **md_app 00928624 (section 13, also md_cd.csv)** (wrong): More than 4084 clusters switch the formatter to FAT16.
  **Correct:** 4084 clusters already switch it; FAT12 is used up to 4083. The compared value is the highest cluster number, which is clusters + 1.
