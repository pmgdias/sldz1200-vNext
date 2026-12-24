# MD application: SD card host driver and SD-Audio playback

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

Range: `md_app` 00902988-009092a4 (144 functions). Names are in `md_sd.csv`.

Evidence marks: **[E]** means the firmware's own code was run in an emulator against a register-level model of the SD
host and a card, or against made-up tables, and did what is described. Everything else with an address was read from
the code. Statements that start with "Inferred" go beyond the code.

## 1. What this region does

It holds the SD host driver and the player side of the SD-Audio library, plus the glue that connects both to the host
commands:

| Range | Layer | Prefix |
|---|---|---|
| 00907c5c, 00903584, 00907d28-00909024 | SD host interrupt, register primitives, one function per SD command | `sd_` |
| 00904300-0090607c | SD-Audio track tables, AOB file stream, seek, decrypted read | `sda_` |
| 00906130, 00906e9c | mount an SD-Audio card, build the track index | `sda_` |
| 009066f4-00907bf0 | reader task (task 4), 512 KB block cache, state machine, functions behind the host commands | `sda_` |

SD-Audio is only one of the two card sources. MP3/AAC files in ordinary folders go through a different, polled SD
driver (00928de4-0092b358) that uses the same host controller. The two are never active together: 00001800 and
00921380 unmount SD-Audio around work on the user files, and each driver resets the controller when it starts
(00908b78, 0092b0f4).

## 2. Tasks and data path

```
host command (SC, UART0) -> task 1: 00931ca0 -> 00930600 / 00930488     sets a request or reads tables
                            task 2: 0092fdb8 -> 00907160 every 12 ms    mount, unmount, load track
decoder in task 2 (0092b94c MP3, 0092c278 AAC) -> 00907960 stream read -> block cache (8 x 64 KB)
                                   miss -> mailbox 3 -> task 4: 009068c4 -> 00906738 -> 00905c50
```

* Semaphore 4 protects the player structure between task 2 (mount, load) and task 4 (read).
* 00906e9c enables the interrupt itself: IRQPORT (00030590) bit 1, acknowledge 8 in 00030506, enable bit 3 in
  00030526.
* Task 4 is the twin of task 3 (00925ffc), which does the same for user files with mailboxes 1 and 2.

## 3. SD host controller (TMIO type, base 05100000, native offsets doubled)

### 3.1 Registers used here

| Offset | Meaning as used |
|---|---|
| 00 | command: bits 5:0 index, bit 6 = ACMD, bit 7 = cipher-engine operation. Response type bits stay 0 |
| 04 | port select; here only written by the unused 009023e0 (0092b0f4 of the other driver sets 0), so always port 0 |
| 08, 0C | argument low, high |
| 10 | bit 0 stop transfer, bit 8 use block counter and stop automatically |
| 14 | block count |
| 18-34 | response: 18 = R1 bits 15:0, 1C = R1 bits 31:16; for 136-bit responses 18 = bits 23:8 ... 34 = bits 127:120 |
| 38 / 40 | status 0 / mask 0: 0 response end, 2 data end, 3 card removed, 4 inserted, 5 present, 7 write enabled, 8-10 same via DAT3 |
| 3C / 44 | status 1 / mask 1: 0 command index, 1 CRC, 2 end bit, 3 data time-out, 4 overflow, 5 underflow, 6 response time-out, 8 RXRDY, 9 TXRQ, 14 command busy, 15 illegal access |
| 48 | bits 7:0 divider (0 = /2, 1 = /4 ... 0x40 = /256), bit 8 clock on |
| 4C | block length |
| 50 | bits 3:0 card-detect time (0xA), bit 15 = 1-bit bus |
| 60 | data port (halfwords) |
| B0-BC | cipher-engine result, read by 00903f64 |
| 1C0 | soft reset, 0 then 7 |
| 1EC-1F8 | write protect, card detect and mask of card port 1 (never used here) |

Status bits are cleared by writing 0; mask bits are 1 = masked.

### 3.2 Interrupt (00907c5c -> 00903584)

   00b03db6, bits 0x343 are errors, latched in 00b03dbc.
2. Any of status 0 bits 0x31D or status 1 bits 0x807F: 009002a4 updates the error word, calls the card-removed
   call-back and finishes a transfer. Both call-backs registered by 00906130 are the empty function 009053d4.
3. RXRDY or TXRQ: if a block loop is running (00b13610 for reads, 00b13611 for writes) only the flag 00b1360e is set
   interrupt; for transfers without a block counter it then spins for data end without a time limit.

### 3.3 Command primitives

* 009080f4 sends a command without CPU data, 00907e80 one with data. Both wait up to 500 ms for "command busy" to
  clear and up to 500 ms for the response; a time-out sets error 0x100. 00907e80 also checks the card status and stops
  the transfer on error.
* 00907df8 latches the card status (R1) and sets error 0x800 for bits 31-27, 24-16 and 3 **[E]**. Bits 26
  (write-protect violation) and 25 (card locked) are not counted. With a non-zero argument "out of range" is ignored,
  needed at the end of multi-block reads.
* 009082e8 (CMD13) doubles as "wait for the end of the transfer", because it first waits for "command busy" to clear.
* 00907fe0 programs or cancels the block counter. 00908df0 switches the clock; it is off between operations.
  call-back but ignore it, so 00907d28, 00900294 and 00909c64 never run; the waiting function sets the flag itself.

### 3.4 Driver error word 00b13606 **[E]** for the first six rows

| Bit | Meaning |
|---|---|
| 0001 | command index error |
| 0002 | CRC error |
| 0004 | end bit error |
| 0008 | data or response time-out reported by the host |
| 0010, 0020 | FIFO overflow, underflow |
| 4000+8000 | illegal register access |
| 0040 | card write-protected (009005f4) |
| 0100 | software time-out |
| 0200 | bad parameter (return value only) |
| 0800 | card status error |
| 1000 | number of written blocks (ACMD22) differs from the request |
| 2000 | card start-up time-out |

Many tests use the mask 0xFFBF, i.e. "any error except write-protected".

### 3.5 Card state word (00903bd8)

Inverted status 0 bits 13:0, so bit 5 = no card, bit 7 = write-protected, bit 10 = DAT3 low; bit 14 = MMC, bit 15 = SD
memory card. The library treats bit 10, not bit 5, as "no card" (00906130, 0091698c, 00910454).

### 3.6 SD commands

| Function | Command | Notes |
|---|---|---|
| - | CMD0, CMD12 | sent directly by 009030a8 and 00900934 |
| 00908560 | CMD1 | MMC only, argument 0x00100000 |
| 009086f0 / 0090865c | CMD2 / CMD9 | CID to 00b13698, CSD to 00b136a8 |
| 009084c8 | CMD3 | SD: card supplies the address; MMC: 0x0100 is assigned |
| 00908764 / 009082e8 | CMD7 / CMD13 | |
| 00908274 | CMD16 | also sets register 4C |
| 00908b1c / 00908ac0 | CMD18 / CMD25 | byte address; single-block CMD17/CMD24 only occur in unused functions (00901214, 00900f10) |
| 009087a8 | CMD55 | |
| 009087ec | ACMD6 | 4-bit only if SCR bit 50 is set |
| 00908a80, 00908488, 0090861c | ACMD13, ACMD51, ACMD22 | SD Status, SCR, number of written blocks |
| 00908f60 | ACMD41 | argument 0x00100000, no HCS |
| 0090894c / 0090890c / 0090898c | ACMD18 / ACMD25 / ACMD38 | protected-area read, write, erase (write and erase unused) |
| 00908d24, 009041cc, 00903e74, 00903dc8 | ACMD43, 44, 46, 48 | see section 6 |

0090371c and 00903964 are generic "any ACMD with one data block" functions; nothing calls them.

This driver never writes to the card: the write entry points of its file system (009144e4, 0091453c) have no callers,
so CMD25, ACMD22, ACMD25 and ACMD38 are never sent.

## 4. Card start-up

### 4.1 Sequence (009036d4 -> 00902cd0, 009034d8 -> 009030a8) **[E]**

```
reset 1C0 = 0, 7; option low nibble = 0xA; clock /256; wait 2 ms
CMD0
CMD55, ACMD41 0x00100000   repeated until OCR bit 31
   (CMD55 unanswered -> card is treated as MMC: CMD1 0x00100000 repeated)
CMD2, CMD3 (until the address is not 0), CMD9, clock from TRAN_SPEED
CMD7, CMD16 512
SD only: ACMD6 0, ACMD51 (SCR), ACMD6 2 -> 4-bit if allowed, ACMD13 (SD Status)
```

With no card in the slot 009036d4 returns 0 without sending anything **[E]**; the caller has to look at the card state
word.

### 4.2 Clock divider (00908e44) **[E]**

Input is TRAN_SPEED (CSD bits 103:96): unit = bits 2:0, value code = bits 6:3.

| Unit | Value code | Register 48 | Divider |
|---|---|---|---|
| 100 Mbit/s | any | 100 | /2 |
| 10 Mbit/s | 5-15 (20 MHz and more) | 100 | /2 |
| 10 Mbit/s | 0-4 (10-15 MHz) | 101 | /4 |
| 1 Mbit/s | 11-15 / 6-10 / 0, 2-5 / 1 | 102 / 104 / 108 / 110 | /8 /16 /32 /64 |
| 100 kbit/s | 13-15 / 7-12 / 0-6 | 110 / 120 / 140 | /64 /128 /256 |
| reserved | any | 120 | /128 |

### 4.3 Capacity

009030a8 stores in 00b13680 the size of the whole card in 512-byte sectors: user area `(C_SIZE+1) * 2^(C_SIZE_MULT+2)
* BLOCK_LEN / 512` plus protected area `2^(C_SIZE_MULT+2) * SIZE_OF_PROTECTED_AREA`. The second term lacks the factor
BLOCK_LEN / 512, see bug 3 in section 13. BLOCK_LEN comes from WRITE_BL_LEN (READ_BL_LEN for MMC).

### 4.4 Which cards work

* Standard-capacity SD, 4-bit where the card allows it. Addresses are bytes (`lba * 512`), so 2 GB is the practical
  end.
* No CMD8, no HCS bit, no block addressing: SDHC and SDXC are not supported, and see bug 1.
* MMC is started in 1-bit mode by the driver, but 00906130 refuses anything that is not an SD memory card.

## 5. Sector read (00902d84)

`sd_read_sectors(buf, count, lba, mode, result)`; mode must be 0. Clock on, block count, CMD18, then for each block
wait up to 500 ms for the interrupt flag and copy 256 halfwords by PIO with the card-detect interrupts masked, then
CMD13. `result` is `{u16 type, u16 error, u32 bytes}`; the type (0x1000 read, 0x2000 write) is filled in by the
callers.

* Card or CRC errors: 00900934 recovers (CMD13, and CMD12 if the card is still in the data or receive state), up to 3
  tries **[E]**.
* Time-out: returns 0x100 at once after 500 ms, no retry, no recovery, and the SD clock stays on **[E]**.
* Callers: 0090d67c (all reads of the SD-Audio file system) and 0091405c. The write counterpart 00900bd8 is only
  reachable from unused functions.

## 8. Structures

**Track map** (0x2714 bytes; the loaded track is at 00b0169c) **[E]**

| Offset | Type | Meaning |
|---|---|---|
| 0000 | u16 | first TKI number |
| 0004 | u32 | number of parts (linked TKIs) |
| 0008 | u32 | total size in bytes |
| 000C | u16[999] | TKI number of each part |
| 07DC | u32[999] | first frame of each part |
| 1778 | u32[999] | first byte of each part |

**TKI cache** (0x814 bytes; 00ade6c4 for reading, 00b00e88 for time searches) **[E]**

| Offset | Type | Meaning |
|---|---|---|
| 000 | u16 | TKI number, FFFF = empty |
| 008, 00C, 010 | u32 | TKI fields 3C, 40, 28 |
| 014 | u32 | number of seek elements |
| 018, 01C, 020 | u32 | frames in first, last, middle elements |
| 024 | u32[252] | file offset of each element |
| 414 | u32[252] | first frame of each element |
| 80C | u32 | audio attribute (TKI bytes 10-13 as one number) |
| 810 | u16 | sampling rate in kHz, whole part (48, 44, 32, 24, 22, 16) |
| 812 | u16 | codec |

**AOB stream** (00ae6ed8): 00 u16 status (always 0), 02 u16 position of the chunk (1 first, 0 middle, 2 last), 04 u16
result, 24 data pointer, 28 buffer.

**Player** (00ade660): 00 u16 error, 02 u16 state (0 closed, 1 positioned, 2 reading, 3 end of track), 04 u16 first
TKI, 08 u32 position of the last seek, 0C u32 current position, 10 track map, 14 AOB stream.

(encrypted), 14 source, 18 length, 24 left-over pointer, 28 left-over count.

## 9. Opening, reading and seeking a track

* **Open** (00907068 -> 00905880): checks the format, builds the track map, loads the first TKI, opens its AOB.
  Accepted: AAC or MP3; 48, 44.1 or 32 kHz; bit-rate field 0xFF, or (channel field + 1) x bit-rate field from 32 to
  192 **[E]**. An unsupported track is not an error: the function returns 0 but the size stays 0, so nothing can be
  read.
  left-over data are kept for the next call. At the end of a part it loads the next linked TKI, its AOB file and its
* **Byte seek** (00905a48 mode 2 -> 00904d30): find the part, find the seek element, then walk frame headers in the
  raw file until the last frame that begins before the target **[E]**. Reading starts there and the caller discards
  the bytes in between. The walk reads headers from the file without decrypting, so frame headers are stored in the
  clear. Inferred: decryption has to begin on a frame.
* **Time to position** (009056e4): returns the nearest seek element before a frame (frame number and byte offset)
  **[E]**; the decoders use it to jump.

track, 11 bad mode or state.

File-system codes seen by 00904730: 0xA014 = end of file reached (the read is good), 0xA015 = already at the end,
0xA022 = accepted as harmless but never produced in this image, 0xA023 = sector beyond the volume, 0xA01D = mount
warning, 0xA037 = no card. A card status error (0x800) while scanning for frame headers is tolerated if the TKI has
more than 2 seek elements; normal reading checks the code again in 00904900 and fails.

## 10. Block cache and reader task

* 8 slots of 64 KB at 00a5e648; slot = block number & 7. State per slot in 00a3dcc4: 0 empty, 1 being filled, 2 valid,
  3 error. Block number in 00a3dcd4.
* Messages (8 x 16 bytes at 00a3dcf4): +0 kernel link, +4 block, +8 slot, +A command (0 read, 1 quit), +C result. Free
  messages wait in mailbox 4, requests in mailbox 3.
* Every seek or block change calls 009077f0: load the wanted block, then one neighbour, the next one or, if that is
  cached or past the end, the previous one **[E]**. The last case keeps data ready for playing backwards.
* Task 4 (009068c4) reads a block with 00906738: read on if the target is 0-64 KB ahead, else seek. Skipped data go to
  the 128 KB buffer 00a3e648.
* On a read error the slot is invalidated and 00907960 returns 0, so the next request tries again.

Stream functions for the decoders: 00907b34 open or rewind (returns the size), 009078d8 seek, 00907bf0 seek with an
ignored frame argument, 00907960 read.

## 11. State machine and host commands

### 11.1 States (00a3dc88) and requests (00a3dc8a) **[E]**

States: 0 idle, 1 no card, 2 mount failed, 4 mounted, 5 track loaded; 3 is never set.

| Condition | Action | New state |
|---|---|---|
| no card, state 0, 2, 4, 5 | clear cache, close player, reset tables, restart task 4 | 1 |
| request 1 (mount), state 0-2 | DSP mode 1 (0092ef80), reset the user-file side (0091ee7c), close, 00906e9c | 4, or 2 if it fails |
| request 1, state 4 | nothing, request cleared | 4 |
| request 1, state 5 | nothing, request stays pending (bug 7) | 5 |
| request 2 (unmount), state 1, 4, 5 | clear cache, close player, **00906e9c again** (complete mount) | 0 |
| request 3 (load), state 4, 5 | wait for the cache, close, 00907068 (one retry), start the decoder 0092d4c8 | 5, even if loading failed |
| wanted track (00a3dc86) differs from the loaded one (00a3dc90) | request 3 is raised automatically | |

### 11.2 Host commands that reach this part

First byte of the message; the first 32-bit argument holds bit 24 = source (1 = SD-Audio), bits 23:12 play list, bits
11:0 track index (00930600, 00930488, table 0013349c).

| Command | Function | Answer |
|---|---|---|
| 0 status | 00907508 | 0 ready (also after a failed mount), 1 busy or idle, 2 no card, 3 loading a track |
| 1 select source | 009074d4 | none; source bit 0 deselects SD-Audio |
| 2 stop source | 009074d4(0) | none |
| 3 type | 009069bc | always 0 |
| 5 play from frame | 00906a78, 0092d6fc | none |
| 7 number of play lists | 009076a4 | 1 if mounted, else 0 |
| 8 play list title | 009076cc | 32 bytes of text |
| 9 number of tracks | 00906ab8 | playable tracks; only play list 0 |
| A track title | 00906b04 | 32 bytes of text |
| B track length | 009069c4 | in CD frames, ms x 75 / 1000 |
| C totals | 009075ec | tracks << 22, seconds |
| D prepare track | 00906a78 | none |

Titles: Shift-JIS characters become two spaces, half-width katakana one space **[E]**. A missing title is 32 bytes of
0xFF. A track with codec above 1 reads `TRACK ERROR     TRACK ERROR   `.

## 12. Times, limits, RAM

| Value | Where |
|---|---|
| 500 ms | command busy, response, data end, each read block |
| 2000 ms | each written block, generic ACMD data |
| 1500 ms | card start-up, only checked between the outer steps of 009030a8 |
| 200 ms, 2 tries | mount retry (00906e9c) |
| 12 ms | period of 00907160 |
| 100 ms low, 1 s settling | GPIO17 at power-up (0092b20c via 009075a4); inferred: reset or supply of the SD part |
| 2, 10, 20 ms | polling steps for the cache, for busy slots, for the end of task 4 |
| 999 / 252 / 1 | TKIs / seek elements per TKI / play lists offered |

The tick is 1 ms: timer 0 counts 54,000 at 54 MHz (00936450, 009332a8).

| RAM | Use |
|---|---|
| 00a3dc80-00a3dd73 | player variables, slot tables, 8 messages |
| 00a3dd74, 00a3de78 | title buffer (260 bytes), playable track table (999 x s16) |
| 00a3e648-00a5e647 | 128 KB skip buffer |
| 00a5e648-00ade647 | 512 KB block cache |
| 00ade6c4, 00adeed8 | TKI cache, 16 KB scan buffer (32 KB reserved) |
| 00ae6ed8-00afef4f | AOB stream and buffer |
| 00b00e88, 00b0169c | second TKI cache, track map |
| 00b135f8-00b1374f | SD driver state |

## 13. Bugs and surprises

1. **A card that never gets ready blocks the library.** 00908f60 repeats CMD55 and ACMD41 until the ready bit or an
   error; the 1500 ms limit is not tested inside the loop. With a modelled card that stays busy it was still looping
   after 326 simulated seconds and ended only when the card was removed **[E]**. Inferred: SDHC cards do exactly this,
   because the host never sets HCS. Task 2 hangs holding semaphore 4 and the status stays 1 (busy). The other SD
   driver stops after 400 tries (00929780).
   count, returns 1 without touching the file **[E]**, and 00906130 gives up.
3. **The end of cards with 1024- or 2048-byte blocks (all 2 GB cards, some 1 GB cards) cannot be read in SD-Audio
   mode.** 009030a8 omits the factor BLOCK_LEN / 512 for the protected area; 0090f43c uses it when it subtracts that
   area again. The user area comes out too small by (1 - 512 / BLOCK_LEN) x protected area, and 0090d67c answers
   0xA023 for sectors beyond it. Example with 1024-byte blocks: 0x3C6000 instead of 0x3D0000 sectors, LBA 0x3C6000
   refused **[E]**. Cards with 512-byte blocks are not affected.
4. **A byte seek to exactly the start of a seek element fails** (00904d30, test at 00904dfc). All seven element starts
   of a test track gave player error 5, all other positions worked **[E]**. Task 4 seeks to multiples of 64 KB, so
   this hits a block only by chance, but then every time.
5. **Stack overflow in 0090600c.** It reserves 0x2718 bytes on every call; it runs in task 2, whose stack is 0x1000
   bytes (00d855f0-00d865f0). The registers saved by the function it calls land in the stack of task 4. This is harmless as long as
   task 4 waits near the top of its stack, which it does at that moment, and because the branch that would fill the 10
6. **Table errors go unnoticed.** 009043d4 and 00905144 return 13 for bad tables, their callers test for negative
   values or not at all. After a bad link the part count and size of the previous track stay in place **[E]**.
7. **A mount request while a track is loaded is never answered**; the status stays "busy" until an unmount or card
   removal **[E]**. The SC only sends command 1 when the source changes (`sc_app` 00909a8c), so this does not happen
   in normal use.
   and TKM read.
9. After a read time-out the SD clock is left on and the card gets no recovery commands (00902f98).
10. 00906b04 replaces characters in the TKM image itself, not only in its output.
11. Frame-number seeks (00904d30 mode 1) skip as many frames as the element's first frame number instead of the
    remainder: with 38 frames per element, asking for frame 43 gives frame 76 **[E]**. Only used with position 0.
12. Table 00134098 has 43.0544 frames/s for 44.1 kHz AAC; the correct value is 43.0664. The function using it is
    unused.

## 14. Unused code

A walk of the call graph from the task, interrupt and command tables does not reach these 25 functions:

* no call and no pointer: 009029e0, 00902b08, 009036c8, 0090371c, 00903964, 00903d04, 00903da0, 00903f20, 0090462c,
  00904638, 00904708, 009052c0, 009053e4, 00905ff0, 009066f4, 00906af0, 00907704, 00907710, 00908c70, 009091ac;
* called only from other unused code: 00903f10, 0090861c, 0090890c, 0090898c, 00908ac0.

00907d28 is passed as a call-back but never run. 009053d4, 009069b8 and 009075b4 are empty; 00907c78 always returns 1
and 009069bc always 0. The library is written for two card ports, MMC and card writing; this product uses port 0, SD
cards and reading only.

## 15. For a reimplementation

* SDHC support needs CMD8, HCS in ACMD41, block instead of byte addresses in 00908b1c and 00908ac0, CSD version 2 in
  009030a8 and 00903d04, and the version 2 rule for the protected-area size. The user-file driver needs the same.
* The smallest useful fixes: test 0090bff8 inside 00908f60; give 009054b8 the four-argument form; scale the protected
  area in 009030a8 by BLOCK_LEN / 512; at 00904dfc treat equality as "already there" and branch to 00904fdc.

## 16. Open questions

* Input clock of the SD host, hence the real SD clock. It must be 50 MHz or less for 25 MHz cards to be within limits
  at /2.
* Status 1 bit 7: used as "busy" only by the erase code (009029e0 and 009014a4).
* TKI field 28 and the source of file-system code 0xA022.
  need a test on hardware.
* Why 00906130 writes GPIO21 and 22, and what exactly GPIO17 switches.

Test scripts: `work/md_sd_emu.py` (host and card model, start-up, sector read) and `work/md_sd_emu2.py` to
`md_sd_emu10.py` (card variants, clock table, track tables, streaming and seeking, cache, formats, state machine,
