# MD application: MP3 player, decoder hand-over, link commands, service functions

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Covers `md_app` 00929544-00931ba8 (180 functions, names in `md_play.csv`): the MP3-disc player, the SD-Audio players, the seek index, the hand-over to the DSP,
task 2, the handlers of the link commands, the second half of the polled SD driver, service functions, and the UART link to SC. The parts next door are in
`md_cd.md` (drive, disc file reader `cdf_`, track list `mp3l_`, formatter, first half of the SD driver), `md_iram.md` (ring to SC, 1 ms tick), `md_sd.md` (SD-Audio).

How to read this file:

* Statements without a mark are shown by the code at the cited address. **[run]** = the firmware's own code was executed in an emulator with models of the reader, the DSP
  and the 1 ms tick (scripts in `work/md_play/`). *(inferred)* goes beyond the code. Nothing here was tried on a real unit.
* Addresses, register contents, masks and command codes are hexadecimal without prefix. Counts, sizes and times are decimal unless marked.
* A **sector** is 588 stereo samples at 44.1 kHz (2352 bytes, 1/75 s). All requests and positions use this unit, also for MP3. A **frame** is an MP3 frame.
* File offset in `DZ12MD.DAT` = address - 00900000 + 37820 for code at 009xxxxx.

## 1. Summary

* The MP3-disc player is `cdmp3_prepare` + `cdmp3_stream`. It runs completely inside task 2, one request at a time, and hands one MP3 frame after the other to the DSP.
* It touches the disc only through `cdf_open`, `cdf_seek`, `cdf_tell`, `cdf_read` and `cdf_read_tail`. **With these replaced, the unchanged player plays an MP3 file from a FAT16 card,
  read by the firmware's own FFS code, sample-exact and with correct SD headers [run].** The whole path from link command 05 to the DSP needed two patched words and a stub of
  six instructions [run]. Section 5 lists everything that has to change.
* The 192 kbps limit is one constant (0092f7c4) checked for the first 16 frames only. With the constant raised, 320 kbps passes through all ARM code correctly at 32, 44.1 and 48 kHz [run].
* There is **no completion interrupt** from the DSP. The 1 ms tick polls the mailbox. A frame that is not finished after 500 ms makes the ARM reload the DSP program. After that the player is
  **stuck until a track is opened again** [run]; section 5.6 has a repair.
* MD never checks decoding speed. The need for more than real time comes from the 20 s buffer in SC: about 1.3 times real time at +16 % tempo.
* The application contains **no update code**. The function that opens `DZ12MD.DAT` (00930030) only compares it with flash.

| Range | Prefix | Content |
|---|---|---|
| 00929544-0092b358 | `sdp_`, `usr_` | polled SD driver, second half; unused helpers |
| 0092b7ec-0092d9c0 | `sdmp3_`, `sdaac_`, `sdplay_`, `adts_` | SD-Audio playback |
| 0092dc2c-0092f500 | `cdmp3_`, `id3_`, `dsp_out_`, `dsp_switch_` | MP3-disc player, DSP hand-over |
| 0092f554-0092faa8 | `mp3_`, `dec_index_` | MP3 headers, seek index |
| 0092fdb8-00930ea8 | `media_`, `svc_`, `flash_` | task 2, link commands, service functions |
| 009311a8-00931b4c | `link_`, `dsp_` | UART link, ring to and from SC |

## 2. From SC to the loudspeaker: the request flow

```
SC  0D id [sector, hint]        open a track (no answer)
SC  00 id                       status: 3 while it is being opened, then 0
SC  05 id, first, count         stream sectors (no answer)
      |
task 1  link_poll_command 00931ca0 -> media_cmd_dispatch 00930600
          disc: cd_request_prepare 00923b0c / cd_request_seek_hint 00923b80 / cd_request_play 00923ec8    variables 00cfa821-00cfa85c, semaphore 2
          SD:   sda_select_track 00906a78 / sdplay_request 0092d6fc                                         variables 00d82324-00d82333, no lock
task 2  media_task 0092fdb8, endless loop
          cd_service 009248b4  -> 1. cdmp3_prepare  2. cdmp3_set_seek_hint  3. cdmp3_stream      (always in this order)
          sdplay_run_request 0092d544 -> sdmp3_stream / sdaac_stream
             cdmp3_stream 0092f34c -> cdmp3_decode_range 0092dc94 -> cdmp3_dsp_feed 0092f1c4 -> mailbox -> DSP
timer   dsp_out_tick 000028a4, every 1 ms: collects PCM, cuts sectors, fills the ring (32 slots), hands sectors to the DSP
DSP     serial link, 3.24 ms per sector -> SC
SC      play_rx_frame (sc_app 00002268) puts the sector into its 1500-sector ring
```

### 2.1 Commands (`media_cmd_dispatch` 00930600, `media_cmd_title` 00930488)

Argument 1 (`id`): bit 24 = SD (1) or disc (0), bits 23-12 album, bits 11-0 track, both from 0.

| Code | Answer | Disc | SD |
|---|---|---|---|
| 00 status | value | `cd_get_status` 00923d88. The answer 2 is also given once after a test mode change | `sda_get_status` 00907508 |
| 01 select | none | `sda_set_enabled(0)`, DSP reload request 00923d6c | `cd_stop_or_eject(0)`, `sda_set_enabled(1)` |
| 02 stop | none | `cd_stop_or_eject(argument 2 == 1)` | `sda_set_enabled(0)` |
| 03 type | value | 0 audio, 1 MP3, 2 none | `sda_get_disc_type`: always 0 |
| 05 stream | none | see below | see below |
| 07, 09, 0B, 0C | value | albums, tracks, length, identity | 009076a4, 00906ab8, 009069c4, 009075ec |
| 08, 0A | 32 bytes of text | 00924ed8, 00923c68 | 009076cc, 00906b04 |
| 0D open | none | see below | see below |
| 11 seek hint | value | `cdmp3_get_seek_hint` through 009242bc | not handled, answer 0 |

* **0D, disc**: if `id` differs from the last one (00d8d368): stop SD, ask task 2 to open the track. If argument 2 or 3 is not 0: argument 2 = sector, argument 3 = file offset, see 3.6.
* **05, disc**: argument 2 = first sector, argument 3 = count (16 bits). Opens the track itself **only if first is 0** and the track is new. A request for another track that is not open gives
  silent sectors with bit 31 (009247cc). A new 05 always cancels the running one first and waits for its end.
* **0D and 05, SD**: the same with 00d8d36c and `sda_select_track`; 05 then posts the request with `sdplay_request(track, first, count)`.
* SC asks for up to 150 sectors forward and 75 backward, 35 while searching (sc_app 00903ca4, 009040c8), and never fewer than 2 (sc_app 00909d40).

### 2.2 Time limits

| Where | Limit | Then |
|---|---|---|
| SC, first sector (sc_app 00909700) | 4 s; while MD holds the busy line the limit is moved to 100 ms after the last "busy" | request marked as failed (status ffff) |
| One decode command (`dsp_out_wait_done`) | 500 ms | DSP program reloaded, error class 30 |
| Free ring slot for filler sectors | 500 ms (250 x 2 ms) | request given up |
| Ring empty before a program change (`dsp_switch_mode`) | 500 ms | program is loaded anyway |
| Waiting for the disc (`cdf_read`) | none in the player | the drive layer reports an error after 0.8-5 s |
| Cancel | checked before every frame, and once before filler sectors are sent | **[run]** 25 ms with a 15 ms decoder. Filler sectors cannot be stopped: 150 of them take about 0.4 s |

The busy line (GIO6, low = busy) follows `cd_is_busy`, `sdplay_is_busy` and the ring (009305a0, 0092fdb8). While a request runs, the main loop sleeps 5 ms per pass (009305a0), which gives the CPU to task 2.

## 3. The MP3-disc player

### 3.1 Interface

| Function | Meaning |
|---|---|
| `uint cdmp3_prepare(uint album, uint track)` 0092f258 | Loads the MP3 program (mode 1) if needed, resets the ring (sectors still queued are lost), clears `dsp_out_*`, opens the file. Always returns 0; success = `cdmp3_data_end` 00c55f9c not 0 |
| `int cdmp3_stream(uint first, uint count)` 0092f34c | Delivers the sectors. Returns 0 or -1 when all are in the ring, so a little before the last ones have reached SC |
| `uint cdmp3_set_seek_hint(uint sector, uint offset)` 0092f2e8 | See 3.6. Only after `cdmp3_prepare` |
| `int cdmp3_get_seek_hint(uint sector)` 0092f500 | See 3.6 |

Rules: call them only from task 2. They use static buffers, so there is one open track. They block with `dly_tsk` and busy waiting. Semaphore 2 is not needed for them; `cd_service` takes it only to copy the request.

### 3.2 Units

`mp3_sector_to_frame` (0092f640): frame = sector x 588 / S, remainder = first sample in that frame.

| Source | S = output samples per frame | Frames per second | Look-back (00132cb0) | Silent frame |
|---|---|---|---|---|
| 44.1 kHz | 1152 | 38.28 | 8 | 00132f88, 626 bytes |
| 48 kHz | 1058 | 41.67 | 9 | 001331fc, 672 bytes |
| 32 kHz | 1586 | 27.78 | 5 | 00132cb8, 720 bytes |

The exact values would be 1058.4 and 1587.6; the DSP's resampler drops the rest. Playing time is therefore 0.04 % (48 kHz) or 0.1 % (32 kHz) shorter than the file says.
The number of sectors of a track is frames x S / 588.

### 3.3 Opening a track (`cdmp3_open` 0092eae4)

1. Clear counters, owner of the seek index = album x 1000 (hex) + track, `cdf_open`. Size 0 = error 10.
2. First 4 bytes: a frame header? If there is no sync: ID3v2, then RIFF, then again a header.
3. `mp3_set_format` (0092f8b0) accepts **MPEG-1 layer III only** and stores the sampling rate.
4. `cdmp3_parse_id3v1`, only if the title is still unknown (first byte ff): title, and 128 bytes off the end.
5. Proof: a second header must follow the first frame. If it is one byte early, the second frame becomes the start. Otherwise error 20.
6. Seek to the start. Result: `cdmp3_data_start` 00c55fa0, `cdmp3_data_end` 00c55f9c (file offsets).

**No Xing, Info, VBRI or LAME header is evaluated.** Such a frame is played as a normal silent frame 0. The length of a track is never calculated: command 0B answers ffffff for MP3 discs, and SC learns
the end from the first sector with bit 30.

What is accepted **[run]**:

| File | Result |
|---|---|
| plain MP3, with ID3v1, ID3v2.2/2.3/2.4 (also with footer, 2000 bytes of padding, 100 KB cover) | plays |
| RIFF `RMP3`; WAV with chunks `fmt `, `fact`, `data`; ID3v2 followed by a WAV | plays |
| frames with CRC | plays |
| two ID3v2 tags; a stray byte before the first frame or behind the tag | refused, error 20 |
| WAV with another chunk before `data` (LIST) | refused |
| WAV with an unknown chunk whose name begins with `d` or `f` | **endless loop, task 2 hangs** (0092e954) |
| MPEG-2 and 2.5 (16, 22.05, 24 kHz), layer II, free format | refused |
| file with one frame, or shorter than 128 bytes | refused |

Titles: only Latin-1 text (encoding byte 0), 32 characters. In ID3v2.3 the frame sizes are read like v2.4 sizes, so a frame of more than 127 bytes in front of `TIT2` hides the title. In v2.2 `TT1` counts as title too.

### 3.4 Decode loop (`cdmp3_decode_range` 0092dc94)

```
if data_end == 0: return -1
want  = max(first - (lookback + 2), 0)
n,pos = dec_index_search(want)          nearest known frame at or before want; frame 0 if nothing is known above frame 40
if no header at pos: forget the entry, n = 0, pos = data_start
while n + lookback + 2 < first:         A. scan: read 4 bytes, length from the header, index, seek
cdmp3_dsp_begin()                       B. decode command with an empty window = decoder reset
while n + 2 < first:                    C. read header and main data; keep the last 512 bytes of main data
if something was collected: feed(n - 1, silent frame whose last 512 bytes are the reservoir)
else if first == 0:         feed(-1, silent frame)
     then find the first frame that can be decoded; frames before it are replaced by silent frames, so the time stays right
while n <= last and pos < data_end:     D. read the frame, repair (below), feed(n, frame), index
```

* The frames n = first-2 and first-1 are decoded and thrown away. Cost per request: 1 reset, 1 carrier frame, 2 frames, and the partly used frames at both ends.
* The reservoir trick works because main data of an MP3 frame ends at the end of the frame: a silent frame can carry foreign bytes there. 512 bytes are enough, main_data_begin is at most 511.
* The decoder works one frame behind (measured by the DSP analysis), so the sound of frame n appears under number n+1. This is the same everywhere and does not disturb cue points. The last frame of a track is then not heard *(inferred)*.
* **Repair for LAME 3.93** (0092e240): if the reservoir bytes a frame asks for begin with `LAME3.93`, its main_data_begin is set to 0.
* Odd lengths: the DSP takes 16-bit words. `cdmp3_dsp_feed` adds ff, which is the first byte of the next sync word, and the next frame is read one byte lower in the buffer (`cdmp3_carry`). A replacement must keep one spare byte
  behind the data.
* There is **no resynchronisation**. One bad header ends the request with error 20, and everything behind the damaged place stays unreachable, because later requests have to scan through it **[run]**.
  Within the last 128 bytes of the file a bad header counts as the end. Tags longer than that behind the audio (APEv2, Lyrics3) are reported as an error **[run]**.
* Bit rate: `cdmp3_check_bitrate` counts frames 0-15 above the limit. The ninth ends the track with error 20 for good (`cdmp3_data_end` = 0).

### 3.5 What goes to SC

Output descriptor `dsp_out_*` (00c571b0-00c571c8), written by `cdmp3_set_output` (0092f04c) for each frame, used by `dsp_pcm_collect` (000026e8):

| Field | Meaning |
|---|---|
| 00c571b0 pending | 1 = frame given to the DSP and not collected yet. Written last |
| 00c571b4 / b6 first, end | samples to use |
| 00c571b8 | samples per frame |
| 00c571ba mode | 0 throw away, 2 first frame, 1 middle, 3 last (rounds up to a full sector) |
| 00c571bc | sectors made from this frame |
| 00c571c0 | PCM address |
| 00c571c4 / c8 | header word 0, number of the first sector |

Header word 0:

| Bits | Meaning |
|---|---|
| 31 | silence because of an error |
| 30 | silence behind the end of the track. Only the disc player sets it |
| 29-28 | error class: 1 read, 2 bad frame, 3 DSP. Never cleared until the next disc, so it also shows up together with bit 30 |
| 27-26 | 0 = 44.1, 2 = 32, 3 = 48 kHz (music sectors only) |
| 24 | SD |
| 23-0 | album, track |

Word 1 is the sector number. SC accepts a sector only if track and number are exactly the next expected ones; everything else is dropped (sc_app 00002268). That is why it does no harm that the player often sends the last two
sectors of a request twice, the second time as filler **[run]**.

End of a track **[run]**: 60 frames = 117.55 sectors: sectors 0-116 with music, then bit 30. The remaining 0.55 sector is lost.

SC looks at bit 30 **only for an MP3 disc** (sc_app 00903e78 compares the source type with 1). For SD it relies on the track length from command 0B.

### 3.6 Seek index

Three tables with 131072 entries, slot = frame & 1ffff, 1.25 MB in total:

| Address | Type | Content |
|---|---|---|
| 00b13750 | uint | owner of new entries: album x 1000 (hex) + track |
| 00b13754 | uint[] | owner of each entry |
| 00b93754 | ushort[] | frame >> 17, ffff = empty |
| 00bd3774 | uint[] | file offset (must be below 80000000) |

* `dec_index_put` (0092fa74) stores every frame that is scanned or decoded. An entry is valid only for its owner, so changing the track needs no clearing. The entries of the new track overwrite the old ones, so going back to a track
  starts from the beginning again **[run]**.
* `dec_index_clear` (0092f9a4) runs at every disc change and every SD-Audio track start. Only the ffff table is cleared, with the SDRAM controller's block fill (8192 x 32 bytes).
* The search (000029d8) steps back one frame at a time without limit; it stops at 40 and takes frame 0.
* Cost **[run]**: a jump 267 s into an unknown 192 kbps track read about 10,000 headers and all 130 disc groups (6.4 MB) in between. A second jump to the same place read none.
* **Hints**: command 11 returns the offset for a sector (minus 20). SC stores it with cue points and gives it back with 0D, which writes it into the index. A wrong hint is noticed if there is no frame header at that place **[run]**.
  A hint that points to a header of another frame is not noticed.
* 131072 frames are 57 minutes at 44.1 kHz. Longer files work, but the slots are shared.

### 3.7 Hand-over to the DSP

One command per frame, written by `dsp_set_*` and `dsp_start_decode` (009335fc-009336e8):

| ARM address | Value | When |
|---|---|---|
| 40108, 4010c | input buffer 00c53794 - 00900000, 800 (hex) | `cdmp3_dsp_begin` |
| 40118, 4011c | PCM buffer 00c53f94 - 00900000, S x 4 | `cdmp3_dsp_begin` |
| 40110, 40114 | 0, number of bytes (even) | every command; 0, 0 in `cdmp3_dsp_begin` |
| 40104, 40100, 4017c | 0a, 510, 0 | every command, in this order |

32-bit values are written high half first. The DSP polls 4017c, copies the block, sets 40100 = 0, 4017c = 1, 4017e = 0, and counts finished granules in 4017e.

* **Completion**: `dsp_out_tick` (000028a4, timer interrupt, every 1 ms) sees 4017e = 2, cuts the PCM into sectors and clears `dsp_out_pending`. It does so only when at least 4 of the 32 ring slots are free; this is how the ring slows down the
  decoder. The DSP pulses its interrupt line to the ARM (`dsp_mp3b.csv` 1825 ff.), but interrupt 11 is never enabled (`md_kernel.md` 4.4).
* **Decoder error** (40176 = 1): the frame becomes silence. SC is not told **[run]**. The decoder resets itself.
* **Time limit**: `dsp_out_wait_done` (0092edb4) waits by polling the 2 ms counter, not longer than 250 counts = **500 ms** (`docs/mp3-playback.md` says 250 ms). Then it reloads the program, waits 2 ms, re-arms the ring and returns -1.
* **After a time-out the player is stuck [run]**: `dsp_out_pending` stays 1. The current request ends without filler sectors, and every later request reloads the DSP twice, takes 1 s and sends nothing. Only `cdmp3_prepare` clears the flag, and SC
  sends 0D only for a different track.
* **Program change** (`dsp_switch_mode` 0092ef80): 0 CD audio, 1 MP3, 2 AAC. If the mode is already right, it only re-arms the ring and drops what is in it.

### 3.8 Buffers and state

| Address | Size | Content |
|---|---|---|
| 00c53774-00c53793 | 32 | carry flag, S, first and last frame with sample offsets, sector counter, track word, rate bits |
| 00c53794 | 2048 | DSP input |
| 00c53f94 | 8192 | DSP output, up to 6344 used |
| 00c55f94-00c55fa7 | 20 | title state, bit-rate mask and counter, end, start |
| 00c55fa8 | 4 | header work buffer |
| 00c55fac | 2044 | frame being read; the longest 320 kbps frame is 1441 bytes |
| 00c567a8 | 512 | reservoir window, tail of the last frame |
| 00c569a8 | 4692 | main data of a scanned frame |
| 00c57bfc | 1 | sampling rate index, shared with the SD-Audio MP3 player |

Needed before the first call: `dsp_ring_data` set (00931d58), main loop running flag 00d8e9c8 = 1 (otherwise the tick does nothing), DSP loaded once (start-up), `cdf_` ready (`md_cd.md` 11.2). Everything else is set by `cdmp3_prepare`.

## 4. How fast decoding has to be

* Playback uses 75 sectors per second x tempo. For MP3 and SD the manual allows +-16 %, so 87 sectors per second. The panel processor limits the range when SC reports "compressed audio" (message 90 28 7F, `sc_drv.md`); MD knows nothing about it.
* **MD does not check the speed.** It decodes as fast as it can until the ring is full. The only limits are the 500 ms per frame and the time limits of 2.2.
* SC keeps 1500 sectors (20 s). It starts after 150 sectors (2 s), and asks for more whenever 75 are missing. If MD is too slow, the buffer runs empty after minutes, not at once, and SC then repeats a short piece.
* Every request costs 4 to 5 additional frames: 43 commands for the 38.3 frames of a 75-sector request, 81 for the 76.6 frames of 150 sectors, 47 for 41.7 at 48 kHz **[run]**.

So the decoder must reach 1.16 x 43/38.3 = **1.3 times real time** for 75-sector requests at full tempo.

| 320 kbps, times from the model **[run]** | 150 sectors | 75 sectors | 35 sectors (search) |
|---|---|---|---|
| DSP at 55 % load (average measured for 320 kbps) | 1.51-1.56 x | 1.42-1.45 x | 1.23-1.29 x |
| DSP at 63 % load (peak) | 1.34-1.37 x | 1.25-1.29 x | 1.08-1.14 x |

The table is delivered sound divided by time for the complete request, with extra frames and the 1 ms polling, for all three sampling rates. It has to be above **1.16**. Not included is the ARM's own work: about 200 instructions in task 2 and 3700 accesses to SDRAM and
DSP memory per frame, roughly 1 ms *(estimate)*, partly while the DSP is busy. **320 kbps fits at +16 % with a margin of about 15-20 % for average music; if every frame were as heavy as the peak, only 0-10 % would be left.** The link (309 sectors per second) and the ring are no obstacle.

## 5. Playing plain MP3 files from the card

### 5.1 What can stay

`cdmp3_prepare` and `cdmp3_stream` with everything below them. The album number only passes through, so **`cdmp3_prepare(0x1000 | album, track)` makes all sectors carry the SD bit** and gives the file its own identity in the seek index **[run]**.
For such a number `mp3l_find_track` finds nothing, so titles from tags are dropped without harm; the new code must supply titles itself.

### 5.2 Reader

Two places to connect; both were or can be done without touching the player:

| | Replace | Notes |
|---|---|---|
| A **[run]** | `cdf_open`, `cdf_seek`, `cdf_tell`, `cdf_read` (`cdf_read_tail` is not reached with SD album numbers) | A branch at the entry of each function to new code that tests "SD file open" and otherwise continues with the original. New code should read ahead in blocks of 16-32 KB |
| B | `cdf_read_sectors` 00925f70 (`md_cd.md` 11.1) | Keeps the 8 x 48 KB cache and the read-ahead in task 3. `cdf_open` then needs start and size from the track list or a patch at 00926618 |

Behaviour the player relies on:

```c
uint cdf_open(uint album, uint track);   /* size in bytes, 0 = error 10; position 0 */
uint cdf_seek(uint pos);                 /* new position; pos >= size leaves the position unchanged */
uint cdf_tell(void);
uint cdf_read(void *buf, uint n);        /* number of bytes; 0 = error 10. Must return at least 4 for a header. buf can be at an odd address */
```

**Never pass the player's buffer on to `ffs_read`.** The player reads to odd addresses after every frame of odd length, FFS hands whole sectors directly to the caller's buffer, and the SD driver stores halfwords (`sdp_fifo_copy` 00929f54). In the test
87 of 489 card reads had an odd address **[run]**; the emulator does not mind, the real ARM would store such data in the wrong place. Read into an own word-aligned buffer and copy from there with `iram_memcpy` (00002bc8). A read-ahead buffer solves this at the same time.

Test A used the firmware's FFS functions `ffs_open` 0091a518(path, 0, &handle), `ffs_seek` 0091b690(handle, whence, pos, &pos), `ffs_read` 000006c8(handle, buf, n, &count) on a FAT16 volume with a fragmented file, after `ffs_init` 00917fd0. They need 320 bytes of stack above
the block device. Without read-ahead a 320 kbps file causes 80 single-sector requests per second; that works in the model but costs waiting time in the polled driver (section 8).

### 5.3 Patch points

Tested together **[run]**: command 05 with the SD bit -> 00930600 -> 0092d544 -> disc player -> FFS; three requests and one cancel.

| Address | File offset | Original | Change |
|---|---|---|---|
| 0092d5f0 | 64E10 | EBFFFEE1 `bl sdmp3_stream` | `bl` to new code: `cdmp3_stream` for plain files, else the original |
| 009240b0 | 5B8D0 | `cd_abort_requested`, 3 instructions | branch to new code: return 00cfa826 OR 00d82333, so that the SD cancel flag stops the disc player |
| 0092f7c4 | 66FE4 | E28EEBBB | E28EEA4E = limit 320 kbps |
| 0092fe3c | 6765C | EBFF5DDC `bl sda_idle_hook` | free hook: an empty function called on every pass of task 2, before the SD request is served. Right place for opening files |
| 009265e0, 00926308, 009261e0, 009263e4 | 5DE00, 5DB28, 5DA00, 5DC04 | first instruction | reader, variant A |

`sdplay_run_request` starts a stream only if `sda_get_status` returns 0, 00d82330 holds the requested track and 00d82332 = 1 (MP3). In the test these were set by hand and the file was opened with a direct call of `cdmp3_prepare`; new code has to do both in task 2
after `sda_select_track`.

Entry patches (reader and abort test): r12 is free at a function entry. The first instruction of `cdf_open`, `cdf_seek` and `cdf_read` is a `stmdb` and may be moved; `cdf_tell` and `cd_abort_requested` begin with a PC-relative load, so write them new.

```
at 009265e0:  b   open_hook                      ; same pattern for 00926308 (stmdb sp!,{r4-r7,lr}) and 009263e4 (stmdb sp!,{r4-r10,lr})
open_hook:    ldr r12,=card_file_open
              ldrb r12,[r12]
              cmp r12,#0
              bne card_open                      ; new C function, same arguments
              stmdb sp!,{r4-r6,lr}               ; the instruction that was replaced
              b   0x009265e4
```

```c
/* task 1, instead of sda_select_track */
void card_select(uint album, uint track) { want_album = album; want_track = track; want = 1; }     /* card_status() returns 3 while want is set */

/* task 2, hook at 0092fe3c; no stream is running here */
void card_task2_hook(void)
{
    if (!want) return;
    card_file_open = 1;                                    /* from now on cdf_* use the card */
    cdmp3_prepare(0x1000 | want_album, want_track);        /* calls card_open; success = *(uint *)0x00c55f9c != 0 */
    *(ushort *)0x00cfa842 = 0xffff;                        /* the disc player has lost its track */
    *(ushort *)0x00d82330 = want_track;  *(uchar *)0x00d82332 = 1;
    want = 0;
}
/* card_file_open = 0 again when a disc track is opened (command 0D or 05 without the SD bit) */
```

The sketch as a whole was not run; the parts marked [run] above were.

SD questions of SC are answered through these calls. Each is a single `bl` that can be redirected:

| Command | Call at (file offset) | Original | A version for plain files must return |
|---|---|---|---|
| 00 | 00930a54 (68274) | `sda_get_status` | 0 ready, 1 being read, 2 no card, 3 track being opened. Also called at 0092d578 and 0092d584 |
| 01, 02 | 009309d4 (681F4) for 01 with SD, 009309e8 (68208) for 01 with disc, 00930968 (68188) for 02 with SD | `sda_set_enabled` | 1 = start using the card, 0 = stop |
| 03 | 00930940 (68160) | type | 0 |
| 07 | 00930814 (68034) | number of playlists | number of folders |
| 08, 0A | 00930514, 009304d4 (67D34, 67CF4) | titles | pointer to 32 bytes; first byte ff = no title |
| 09 | 009307e0 (68000) | number of tracks | up to 999 |
| 0B | 00930798 (67FB8) | length in sectors | see 5.4; 0 = "ask again", SC tries 100 times |
| 0C | 00930760 (67F80) | `sda_get_totals` | number of tracks x 400000 (hex) + total playing time in seconds (009075b8; sc_app 00908490 uses bits 21-0 x 75). For a disc the answer is the disc identity |
| 0D, 05 | 00930738, 00930900 (67F58, 68120) | `sda_select_track(album, track)` | note the track and let task 2 open it |

The handlers run in task 1 and must answer within 500 ms (1.5 s with the busy line low). SC asks for the length of a track when it first needs it and remembers it (sc_app 00908420), for track 0 as soon as an album is chosen.

### 5.4 Traps

1. **Track length.** For SD, SC trusts command 0B. Too long: silence at the end; too short: the end is cut off; ffffff: the end is never found. Either calculate it (CBR: bytes / frame length; VBR: frame count from the Xing/Info header) or let SC
   evaluate bit 30 for SD too: sc_app 00903e78, `cmp r12,#1` / `bne` -> `cmp r12,#0` / `beq` (`DZ12SC.DAT` 1408E8: E35C0001 -> E35C0000, 1408EC: 1A000033 -> 0A000033; not tested).
2. **First jump far into a file.** SC sends no hints for SD (sc_app 00909ae4, 0090a1c8 test the medium). A cue point at 5 minutes in an unread 320 kbps file means scanning 11,500 headers, that is reading 12 MB. For CBR files the offset can be calculated,
   checked for a header (one byte more or less because of padding), and stored with `dec_index_put_for(id, frame, offset)` for `frame` = wanted frame - look-back - 2.
3. **Card change.** The same album and track number can mean another file. Call `dec_index_clear` from task 2.
4. **Two users of the state.** Disc and SD would share the static variables. The dispatcher already forgets the open track of the other medium (00d8d368, 00d8d36c), and SC sends 0D whenever track or medium change. To be safe, set the open track of `cd_service`
   (00cfa842) to ffff when a card file is opened, otherwise a late request for the disc track would be answered from the card file.
5. **One SD controller, two drivers.** The polled driver resets and re-masks the chip (0092b0f4, 0092a230), which breaks SD-Audio transfers in progress. Unmount SD-Audio before (`sda_unmount_now`, as 00921380 does).
6. **FFS has no lock.** The file service (command 10) calls it from task 1, the player would call it from task 2 or 3. The unit's own files must keep working: stop playback while the file service is active, or guard every FFS call with a semaphore.
   3 and 7-16 are free and start at 0, so release one once with `sig_sem`. Do not hold it while waiting for the DSP.
7. **Stack.** Task 2 has 4 KB, shared with interrupts. No large local buffers.

### 5.5 Improvements for files from a computer

| Problem | Smallest change |
|---|---|
| APEv2 or Lyrics3 tag at the end is reported as an error | 0092e338 (65B58): E2850080 -> E2850801: a bad header within the last 64 KB counts as the end **[run]** |
| WAV chunk `d...`/`f...` hangs task 2 | 0092e948 (66168): 1A000001 -> 1A000005: file is refused instead **[run]** |
| damaged frame, junk between frames, two tags, stray bytes | needs new code: search for the next header |
| MPEG-2 rates | needs new tables, 576-sample frames and a different completion count; not a small change |

### 5.6 Repair for the stuck decoder

`bl dsp_out_rearm` at 0092ede8 (66608) -> `bl` to new code that sets `dsp_out_pending` (00c571b0, halfword) to 0 and then jumps to 0092ed68. Afterwards a time-out costs one request, the rest of it is sent as flagged silence, and the next request works **[run]**.
This also helps discs.

## 6. SD-Audio players (0092b7ec-0092d9c0)

Same design with own variables (00d7484c-00d82335); structure only, the protected data arrive decrypted through `sda_stream_*` (`md_sd.md`).

| | MP3 disc | SD-Audio MP3 | SD-Audio AAC |
|---|---|---|---|
| Loop | 0092dc94 | 0092b94c | 0092c278 |
| Reader | `cdf_` | `sda_stream_open/seek/read` | same |
| Tags, second header check | yes | no | no |
| Look-back in the index | unlimited | 256 frames, then the track's own seek table 009056e4 | same |
| Start | reservoir carrier | reservoir carrier | 2 frames early, first command holds two ADTS frames |
| End of track | bit 30 | silent sectors without a flag | same |
| Bit-rate check | first 16 frames | first 16 frames, plus 00907068 when the track is opened | none |

`sda_manager_poll` loads a track (state 5) and calls `sdplay_open_track` (0092d4c8); `sdplay_run_request` (0092d544) serves the request in the same task. A request that arrives while the track is loading (status 3) stays pending. In every other case that does not fit it sends silence.

## 7. Task 2 (`media_task` 0092fdb8)

Every pass: SD state machine (12 ms), drive poll (96 ms), `cd_service`, hook, `sdplay_run_request`, DSP program switches requested by task 1 (00d8d360, 00d8d361), busy line, `usr_xfer_worker`. A stream request blocks all the others until it has ended, normally for 1 to 1.5 s:
card detection by task 1 goes on, but an inserted card is mounted only afterwards.

Task 1 waits for task 2 in `sdplay_stop`, `cd_stop_all`, `media_request_link_tx/rx` (up to 500 ms). Task 2 must therefore never wait for task 1.

## 8. Polled SD driver, second half (00929544-0092b358)

Block device below the FFS file system. Request `sdp_block_request` (0092a9c4): +0 operation (ushort), +4 sector, +8 count, +C buffer.

| Operation | Does |
|---|---|
| 0 | reset host and card, identify, read CID, CSD, SCR, SD status |
| 3, 4 | read, write; a read restarts the card first if it was changed |
| C | capacity in bytes, 32 bits |
| D | 0 = same card, 30 = changed |

* Start: 100 ms, CMD0, 100 ms, CMD55, up to 400 x ACMD41 every 10 ms, CMD2, CMD3. A change of the card clears nothing in FFS by itself; the flags 00d8df98/99 tell both file systems.
* Data go by CPU, 1-bit bus (ACMD6 is sent with 0). `sdp_delay` cannot wait less than the time to the next 2 ms tick, so a block that is not ready at the first look costs up to 2 ms. All waits are busy waits, time limit 40 s per block.
* Before every read the card is asked for its state (CMD13), so many small reads are expensive. Read 16 KB or more at once.
* Internal errors 64-6f and c8-da are the bits of the card status and of the controller; 0092a9c4 translates them for FFS (list in the CSV).

**Assumes a small card:**

| Address | What | For SDHC/SDXC |
|---|---|---|
| 0092987c | no CMD8 before CMD55 | send CMD8 (1aa); `sdp_response_type` 00929a14 refuses command 8 with d1 and must return 1 for it |
| 00929780 | ACMD41 argument 00100000 without bit 30 | 40100000 (or 40ff8000); keep OCR bit 30 of the answer as "block addressing". Without this an SDHC card stays busy and start-up fails after 4 s |
| 0092a448 | CSD version 1; 400000 (hex) sectors or more = "unknown" | CSD version 2: (C_SIZE + 1) x 1024 sectors |
| 0092a9c4 (C), 0092ad68 | sectors x 512 in 32 bits | wraps at 4 GB; used by the formatter |
| 00929218, 00929308, 00929678 | byte addresses | sector numbers |

The interrupt-driven SD-Audio driver has the same limits (`md_sd.md`).

## 9. Service functions (link command 0F, `svc_cmd_service` 009301a4)

| Arguments 1, 2 | Function | Sent by SC v2.3 |
|---|---|---|
| 1 | state of GIO28 | yes (sc_app 0090a010) |
| 2, 0 / 1 / 2 | code copy = flash; CD drive answers; SD host register can be written | yes, in the self-test (sc_app 0092b400) |
| 2, 0A | `DZ12MD.DAT` on the card = flash from 10000 on | no |
| 2, 0B | address lines of the CD connector, needs a test adapter *(inferred)* | no |
| 2, 62 / 63 | CD unit test: drive plays from the start, 35 or 90 % (mode of 3, n) / stops | yes |
| 3, n | test modes: 1 short play, 2-4 CD unit test, 0 off | yes |
| 4, 0 / 1 | key files: count / install | yes, in the self-test (sc_app 0092b354, 0092b278) |

* **ROM test**: 0092ffd8 compares 225,296 bytes in SDRAM with flash. A changed firmware passes as long as nothing in 00900000-0093700f is patched at run time.
* **File comparison** 00930030: would be useful after an update, since the updater does not verify. SC cannot start it; a modified SC or a serial link to MD could.

### Key provisioning (mechanism only)

A production step for the device data of SD-Audio. SC asks how many files `A:\CPRMKEY\*.KEY` exist (00930dd8) and then for the installation (0092ff58): the first file is read (at most 1024 bytes), flash sector 002f0000 is erased and programmed (00930c54), and the last letter of the file name
is replaced by `$` so that no file is used twice (00930d0c). There is no check of the contents in these functions. The data are handled as opaque bytes here.

**The sector 002f0000 is written once in the factory and is not part of the update files.** Erasing it would presumably end SD-Audio playback for good, and the update files could not restore it.

## 10. Link to SC (009311a8-00931818)

Interrupt 000031a0 fills a 4096-byte ring, `link_recv_packet` decodes, `link_send_packet` sends with busy waiting (28 bytes per ms). The length in a packet header is not checked against the 2056-byte buffer. The ring functions 00931958-00931b4c are the same code as in sc_app. In MD "tx" is towards SC;
`dsp_tx_ring_put_header` is for pull mode only, in push mode the header goes to `dsp_ring_set_header` (00002510).

## 11. Stored data, going back to the original firmware

* This part stores nothing except the key sector above. No version is compared anywhere in it, and MD does not refuse to work with another SC version.
* A modified `DZ12MD.DAT` must stay below 1F0000 bytes, so that the key sector is not touched. The stock updater enforces the same limit (`docs/firmware-update.md`).
* Going back = installing the original two files. New code behind the end of the original image stays in flash unused.
* Seek hints that SC stores with cue points belong to MP3 discs and are file offsets. They stay valid in both directions as long as frame numbers are counted the same way (frame 0 = first frame behind the tags). A changed start position would make old cue points slightly wrong.

## 12. Bugs, surprises, dead code

| Where | What |
|---|---|
| 0092edb4 | player stuck after one DSP time-out (3.7, 5.6) **[run]** |
| 0092e7fc | endless loop for some WAV files **[run]** |
| 0092e394 | ID3v2.3 sizes read as syncsafe: title lost **[run]** |
| 0092dc94 | no resynchronisation; damaged files end at the damage **[run]** |
| 0092f34c | last two sectors of a request often sent twice **[run]** |
| 00930030 | file stays open after a mismatch; harmless, because the command starts by initialising FFS again (00921380) |
| 0092add4-0092b0cc | 16 helper functions, none is called; 0092ae9c `usr_strlen2` really erases the string |
| 0092cafc, 0092d094, 0092f340 | return an address (000034bc) that nothing uses |
| 00929678, 00929ca4, 0092a3c4, 0092a3e4, 0092f97c, 0093142c, 009316d4, 0093176c | never called |

## 13. Corrections to earlier notes

* `docs/mp3-playback.md`: the DSP time limit is 500 ms, not 250.
* `docs/protocols.md`: command 11 returns the file offset of the MP3 frame 20 sectors before a position, 0D gives it back.
* `md_iram.md` 9.1 (old sound in the last sector of a track): the fault in `dsp_pcm_collect` exists, but the players never get there. Requests end on sector borders, and at the end of a track no frame is marked "last". 120 random requests, also across the end,
  never reached the padding code at 00002880 **[run]**. The missing piece is lost instead of padded (3.5).
* `md_iram.md`, header bits: bit 30 alone is "behind the end of the track", not part of the error class. The class is bits 29-28.
* Comments copied from sc_app are reversed for MD: `dsp_tx_ring_*` carries audio **to SC**, `dsp_rx_ring_*` sample pads from SC, `link_send_packet` sends to SC, `link_rx_push` is called by the UART0 interrupt, `dsp_tx_ring_is_empty` is used.

## 14. How this was checked

Scripts in `work/md_play/` (`mdemu.py` = harness): `t1`, `t2` requests at many positions, 64-320 kbps, 3 sampling rates, every sample compared; `t3` seeking and hints; `t4` 35 kinds of files; `t5` errors, end of track, DSP time-out; `t6` SD numbers and duration at 320 kbps;
`t7` ARM load; `t8` FAT16 card through FFS; `t9` complete command path with patches and cancel; `t10` repairs; `t11` buffer alignment, padding code. The DSP is a model that returns numbered samples after a given time, so decoding itself was not tested here. The SD controller is replaced at the block level.

## 15. Open questions

1. Real decoding time on the hardware, including SDRAM wait states. The loads of 55 and 63 % come from a DSP emulator.
2. Speed of the polled SD driver on a real card: the clock of the MN5772 is not known.
3. Does the MN5772 pass block addresses and CMD8 through unchanged? Expected for this controller family, not shown.
4. Why every decoded request looks back 8, 9 or 5 frames although 512 bytes can come from fewer frames at high bit rates; the values fit about 64-96 kbps *(inferred)*. At 32 kbps, 8 frames hold 550 bytes, still enough.
5. What address 000034bc was.

## Corrections by the second reader

* **md_app 0092fe3c (section 5.3, sketch card_select / card_task2_hook)** (wrong): The sketch opens the wanted track: the hook calls cdmp3_prepare(want_album, want_track), then writes want_track to 00d82330 and clears want.
  **Correct:** It loses a second selection that arrives while the first file is still being opened. Copy and clear the request before cdmp3_prepare, keep a separate 'opening' flag so that status answers 3, and write the copied number to 00d82330. cd_service does this for discs under semaphore 2. sdplay_run_request also compares only the track number, not the album.
* **md_app 00925f70 / 009248b4 (section 5.2, variant B)** (overstated): Variant B (replace only cdf_read_sectors) can be done without touching the player; the only extra need named is start and size for cdf_open.
  **Correct:** For card requests a cache flush is missing. After a cancelled request the groups that were being read stay marked as failed (state 3). cd_service calls cdf_flush (00926580) after an aborted stream, but sdplay_run_request (0092d544) does not. New code must call cdf_flush when cdmp3_stream returns with 00d82333 set.
* **md_app 00930514, 009304d4 (table in section 5.3, commands 08 and 0A)** (wrong): A version for plain files must return a pointer to 32 bytes; first byte ff = no title.
  **Correct:** ff means 'not known yet': SC stores nothing and asks again at every position update. For a file without a title return a first byte of 00, or better the file name.
* **md_app 00001800 (section 5.4, point 6)** (wrong): FFS has no lock. The file service (command 10) calls it from task 1.
  **Correct:** It is called from task 1 and from task 2. The data of sample pad files are read and written by usr_xfer_worker in task 2. A lock, or a player that reads from task 3, has to cover both.
* **sc_app 00909700 (table in section 2.2)** (wrong): SC, first sector: 4 s.
  **Correct:** The 4 s apply to the complete request, not to its first sector, if MD never signals busy.
* **sc_app 00904ea4 (sections 1 and 4)** (overstated): SC asks for more whenever 75 sectors are missing, so the decoder must reach 1.3 times real time for 75-sector requests at full tempo.
  **Correct:** For card and MP3 disc this holds only for reverse play. Playing forward, SC asks when 650 or fewer sectors are buffered ahead, for 125 to 150 sectors at a time. That needs about 1.23 to 1.25 times real time at +16 %. SC reads at most 800 sectors ahead, not 20 s.
* **md_app 0092f7c4 (sections 1 and 4)** (overstated): 320 kbps fits at +16 %, with a table said to hold for all three sampling rates.
  **Correct:** Exclude 320 kbps at 32 kHz. Two frames of 1440 bytes do not fit into the decoder's 2848-byte input buffer. Files whose frames are not filled with music data come out as garbage. Refuse this combination.
* **md_app 00929780, 0092a93c (section 8)** (wrong): ACMD41 is repeated every 10 ms, and start-up with an SDHC card fails after 4 s.
  **Correct:** The step is 12 ms. The 400 attempts take 4.8 s, and sdp_card_init returns after 5.1 s, all of it busy waiting.
