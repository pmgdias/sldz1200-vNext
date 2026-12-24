# MD boot loader (`md_boot`)

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

The whole program, 184 function entries, all named in `md_boot.csv`. Two of them are tables and six are fragments of
other functions; the comments say so. Addresses without a program name are `md_boot`.

Evidence marks:

* **[E]** the real boot loader code was run from reset in an emulator with a modelled SD card, SC partner, timer and
  flash chip, and did what is described. For the full update the real `DZ12MD.DAT` and `DZ12SC.DAT` were used. The
  analyst of sc_boot connected both real boot loaders to each other and found the same conversation (`sc_boot.md`).
* Everything else with an address was read from the code.
* Sentences that start with "Inferred" go beyond the code. "Manual" means the Technics service manual, which was used
  only as a cross-check.

Code that is identical in sc_boot has the same names there.

## 1. The short version

* After power-on MD waits up to 5 s for SC to say hello. SC then says either "start" (MD jumps to 00110000) or
  "update". MD never decides on its own to update.
* **Nothing validates an image.** No checksum, no size field, no model or version check, no verify after programming.
  Only two things are refused: an image above 0x1F0000 bytes and an unknown flash chip. SD read errors during the
  update are ignored and end up in flash, still reported as success **[E]**.
* An image above 64 KiB is written from flash offset 0x10000 on; its first 64 KiB (the boot loader copy) are skipped.
  **An image of 64 KiB or less is written over the boot loader** **[E]**.
* Power failure during a normal update destroys the application, not the boot loader. The update can be repeated
  **[E]**.
* The update card must be FAT12 (in practice 64 MB or less), standard capacity, with an empty boot sector code area.
* A second, hidden way in: with GPIO4 or GPIO5 low at power-on MD loads `DZ12MDFL.DAT` into RAM and runs it.

## 2. Memory map

| Address | Content |
|---|---|
| 00100000-00100C6F | start-up code and the update functions that run from flash |
| 00100C70 | `.cinit`, 6 records |
| 00100CC0-0010709D | load image of the code that runs in internal RAM (0x63DE bytes) |
| 0010709E-0010FFFF | empty (FF) |
| 00110000 | application |
| 00000004-00000023 | exception vectors |
| 00000024-00000093 | interrupt entry table, 28 priority levels |
| 00000094-000000AB | SWI jump table |
| 000000AC-00005D7F | code (SD, FAT, link, unpacker, flash, main) |
| 00005D80-000063E1 | constants |
| 000063F0-00006BEF | stack of the main program (2 KiB; an update with `.DAT` files used 744 bytes **[E]**) |
| 00006BF0-000073EF | 512-byte stacks: undefined, FIQ, IRQ, supervisor |
| 00900000 | image buffer, or the jig program |
| 00B00000 | copy of a packed image while unpacking |
| 00F00000-00F05A37 | FAT volume record, FAT, root directory, file record, sector buffer |
| 010B44D8-010B81FF | unpacker window, link buffers, SD state, update state, tick counter |

## 3. Start-up

`_c_int00` (00100000), IRQ and FIQ masked: stacks, bus (001001a0), clocks (001009e0), GPIO and SDRAM (001001d0,
001002c8), clear internal RAM, `.cinit`, copy code to internal RAM, `boot_main` (00005288). Clock values are explained
in `md_iram.md`; the code uses 54 MHz for timer and UART (000054dc).

GPIO after 001001d0: GPIO0 and GPIO17 low, all others high; outputs are GPIO 0, 13, 16, 17, 31.

### 3.1 `boot_main` (00005288)

```
clear 8 MiB SDRAM (000001bc)
interrupt controller and 2 ms timer (0000553c), SWI 0 = IRQ on, UART0 (00003a6c)

GPIO4 or GPIO5 low (000053f4)?  -> load DZ12MDFL.DAT (0000541c); loaded completely -> SWI 5
wait for 0A from SC, 5.0 s     (0010036c)  nothing           -> SWI 4
wait for 00 or 09, 2.0 s       (001003f4)  09 or nothing     -> SWI 4
                                           00, files missing -> answer 01, SWI 4
                                           00, files found   -> answer 02
send SC its file               (001005d8)  result ignored
load the MD file               (00100804)  cannot open       -> 08, stop
unpack if "SLIDE"              (0010091c)  result ignored
write flash                    (00004fd0)
07 (all bytes written) or 08, then an endless loop at 00005388: only power-off helps
```

SWI 4 with nobody talking came exactly 2500 ticks = 5.0 s after the timer start **[E]**, so a unit with a dead SC
starts the MD application 5 s late.

### 3.2 SWI calls


| SWI | Function | Effect |
|---|---|---|
| 0 | 000002d4 | IRQ on (clears I in the saved status register) |
| 1 | 000002e4 | IRQ off |
| 2 | 000002f4 | FIQ on, never used |
| 3 | 00000304 | FIQ off, never used |
| 4 | 00000314 | restore default interrupt priorities, jump to **00110000** |
| 5 | 00000350 | jump to **00900000**; the interrupt priorities are not restored |

SWI 4 and 5 leave through `mov pc,r0` from inside the SWI handler. The started program therefore begins in supervisor
mode with IRQ and FIQ masked (CPSR D3 **[E]**), SDRAM running (zeroed at the start, partly used since), timer 0 and
UART0 still running and their interrupts still enabled in 30524. The target addresses are the literals at 00000340 and
00000364. SWI 4 does not look at the application at all.

### 3.3 Interrupts and time

* 28 priority levels, entry address = 00000024 + 4 x level. 0000553c swaps INT0/INT1 with INT12/INT13, so UART1 is
  level 0, UART0 level 1 and timer 0 level 12. Only UART0 receive and timer 0 are enabled.
* Tick = 2 ms (timer 0: 54 MHz / 54 / 2000), counted in `tmr_ticks` (010b81fc).
* `tmr_delay_ms` (000054f0) waits ms/2 + 1 tick edges. In a polling loop `tmr_delay_ms(8)` costs 10 ms and
  `tmr_delay_ms(2)` 4 ms.
* `sd_delay_20us` (00004760) waits n/98 + 1 ticks. Inferred unit: 20 us steps minus 1, because the unused 00005708 has
  polling limits long (section 9.3).
* Undefined instructions are skipped, aborts are retried for ever (000056b0, 000056b4, 000056ac). The watchdog is not
  touched.

## 4. Jig loader

000053f4 reads GPIO4 and GPIO5 (30588 bits 5:4). If **either** reads 0, 0000541c runs **[E]** for all three
combinations:

1. GPIO17 low 100 ms, high, wait 2 s (reset of the SD host MN5772 according to the manual).
2. Mount the card, open `DZ12MDFL.DAT` in the root directory.
3. Read the whole file to 00900000. There is no size limit and no check of the content.
4. If every byte was read: SWI 5. Otherwise the normal start-up continues, about 2.6 s late.

The file is a plain binary for address 00900000 with its entry point at the first byte. The boot loader code stays in
internal RAM and can be called from it. This is the only way this program offers to run own code without writing flash.
SC has the same check with `DZ12SCFL.DAT` (sc_boot 00001fdc, 00002004).

The manual calls GPIO4 "Process inspection setup" on SC. It lists GPIO4 and GPIO5 of MD as lines to SC. Inferred: both
chips see the same two nets, so one jig switches both. md_app later drives GPIO5 as an output (0093320c). The jig
programs are not part of the update files.

## 5. Conversation with SC

### 5.1 Packets on UART0

281250 baud (divider 11, assuming 16x sampling). Same packet format as between the applications:

* header `80 n` or `90 n_lo n_hi`, n = number of 7-bit groups, then n groups, least significant bits first. Only
  header bytes have bit 7 set, so a receiver resynchronises at the next header.
* No checksum, no sequence number, at most 2048 data bytes when sending (00003f30).
* Receiver (00003c84): the announced length is not checked against the 2056-byte buffer.
* 4096-byte receive ring; bytes are dropped silently when it is full.

One-byte messages: 0A = `80 02 0A 00`, 00 = `80 02 00 00`, 09 = `80 02 09 00` **[E]**.

### 5.2 Messages (first data byte)

| Code | Direction | Data | Meaning |
|---|---|---|---|
| 0A | SC to MD | | hello; MD echoes it |
| 0A | MD to SC | | echo |
| 00 | SC to MD | | update: look for the files |
| 09 | SC to MD | | no update: start the application |
| 01 | MD to SC | | card or a file missing. **MD then starts its application** |
| 02 | MD to SC | | both files found |
| 03 | SC to MD | | begin sending the SC file |
| 04 | SC to MD | u32 block number, little-endian | request a block |
| 03 | MD to SC | u32 block number, 1-512 bytes | the block |
| 05 | MD to SC | | end of file |
| 06 | MD to SC | | progress while MD writes its own flash |
| 07 | MD to SC | | MD flash written |
| 08 | MD to SC | | failed: MD file cannot be opened, image too large, or unknown flash chip. Also sent if the SC file cannot be opened (001005d8), but then MD carries on with its own file |

Codes 0A, 00, 09, 03, 04 were checked against the sender in sc_boot (00102d30, 00102dfc, 00103180, 00102ea0). SC sends
00 only if the panel reports the four buttons 37h-3Ah held (sc_boot 00103458); the manual says CUE PADS 1 to 4 held at
power-on.

Normal update **[E]**:

```
SC 0A                  MD 0A
SC 00                  MD resets the SD host, mounts the card, looks for the files      MD 02
SC 03
SC 04 00000000         MD 03 00000000 + 512 bytes
SC 04 01000000         MD 03 01000000 + 512 bytes  ...
SC 04 n (past the end) MD 05
SC unpacks and writes  MD waits 0.5 s, loads, unpacks and writes its own file: 06 06 06 ...
its own flash          MD 07
```

### 5.3 Time limits on the MD side

| Wait | Code | Limit | Then |
|---|---|---|---|
| hello 0A | 0010036c | 500 x 10 ms = 5.0 s **[E]** | start application |
| 00 or 09 | 001003f4 | 500 x 4 ms = 2.0 s **[E]** | start application |
| 03 | 001005d8 | 2.0 s | **goes on and updates MD alone** **[E]** |
| 04 | 001005d8 | 2.0 s | repeats the last block, for ever **[E]** |
| UART FIFO | 00003ea4 | 4096 polls per byte | byte is dropped |
| flash erase or program | 00004d58 | none | hangs, no message **[E]** |

Time from 00 to the answer: 2.7 s with a good card, 2.5 s with no card, 7.2 s with a card that never gets ready such
as SDHC **[E]**. SC waits about 8 s (sc_boot 00102dfc).

The 5 s for the hello include everything SC does before it, mainly asking the panel processor for the buttons. If that

### 5.4 Sending the SC file (001005d8)

* The file is read strictly in order. The block number is only compared with the previous one: a different number means
  "next 512 bytes", the same number means "send again". SC cannot restart or skip.
* A lost request or a lost answer is repaired by this rule or by the 2 s repeat.
* If SC dies in the middle, MD repeats the last block for ever and never touches its own flash **[E]**.
* A packed file (`DZ12SC.SLD`) is sent packed; SC unpacks it **[E]**.
* The shipped file has 1577440 bytes = 3081 blocks. A full block is 594 bytes on the wire (21.1 ms), 65 s in total
  without any waiting. The manual says about 2 minutes for the whole update.

MD starts to load and write its own file right after 05, while SC is still writing its flash. It does not know whether
SC succeeded.

## 6. Files on the card

Names are searched in the root directory only, in this order (001003f4):

| For | First | Else |
|---|---|---|
| MD | `DZ12MD.SLD` | `DZ12MD.DAT` |
| SC | `DZ12SC.SLD` | `DZ12SC.DAT` |

**Both** an MD and an SC file must exist, otherwise the answer is 01. If `.SLD` and `.DAT` both exist, `.SLD` wins
**[E]**. The check only needs a directory entry with a valid start cluster.

An image is a copy of flash from 00100000. The extension does not matter afterwards: if the first five bytes are
`SLIDE`, the image is unpacked, also from a `.DAT` **[E]**; without them a `.SLD` is written as it is.

### 6.1 SLIDE header and packing (000046a0, 00004188, 00004414)

| Offset | Content |
|---|---|
| 0 | `SLIDE` |
| 5 | `4` or `8` |
| 6, 7 | not read (inferred: 7 is the top byte of a 32-bit size) |
| 8-10 | unpacked size, big-endian |
| 11 | LZSS data: flag byte (bit 0 first; 1 = literal, 0 = two-byte copy), then 8 items |

| | SLIDE4 | SLIDE8 |
|---|---|---|
| window, start position | 4096, FEE | 8192, 1FF6 |
| copy position | b0 + (b1 & F0) x 16 | b0 + (b1 & F8) x 32 |
| copy length | (b1 & 0F) + 3 | (b1 & 07) + 3 |

The window starts as zeros. Images packed with `analysis/scripts/sldtool.py` were flashed correctly **[E]**: the
452656-byte image becomes 240881 (SLIDE4) or 242956 bytes (SLIDE8). The decoder does not know where its input ends: a
truncated `.SLD` is "unpacked" to the full size and flashed as garbage with result 07 **[E]**. With another type byte
the size is an uninitialised value; in the emulator this ended in 08 without erasing. With a size field of 0 the packed
file itself is written to flash, over the boot loader if it is 64 KiB or smaller **[E]**.

## 7. Writing the flash (00004fd0)

### 7.1 Chips


|---|---|---|---|
| MBM29LV160T | 0004 | 22C4 | 31 x 64K, 32K, 8K, 8K, 16K |
| MBM29LV160B | 0004 | 2249 | 16K, 8K, 8K, 32K, 31 x 64K |
| MX29LV160B | 00C2 | 2249 | same as MBM29LV160B |

**[E]**. That matters when the flash chip is replaced.

### 7.2 What is written for which size

Size = size after unpacking (`boot_file_size`, 010b81f0). Offsets are flash offsets (address - 00100000).

| Image size | Erased | Programmed from |
|---|---|---|
| 1 to 0x10000 | sectors from 0 up to the one with the last byte. T chip: the 64K sector 0. B chip: 0 (16K), 4000 (8K), 6000 (8K), 8000 (32K) as needed | image offset 0 to flash offset 0: **the boot loader** |
| 0x10001 to 0x1F0000 | 64K sectors from 0x10000 up to the one with the last byte | image offset 0x10000 to flash offset 0x10000 |
| above 0x1F0000 | nothing | nothing, result 08 |

Checked with sizes 1, 1FF, 4000, 4001, 10000, 10001, 10002, 20000, 1F0000 and 1F0001 **[E]**.

* The shipped file (0x6E830 bytes) erases six sectors, 00110000-0016FFFF, and programs 00110000-0016E82F **[E]**.
* Sectors behind the new image keep their old content.
  (read by 0090ade8, written by 00930c54), which is not part of the update file. SC allows 0x200000 bytes (sc_boot
  00001c40).

### 7.3 Algorithm

Commands go to byte offsets AAAA and 5554 (word addresses 5555 and 2AAA), 16 bits wide, with IRQ off during each
sequence. All of this runs from internal RAM.

2. Find the sector that starts at the first offset and the sector that holds the last byte.
3. Erase all these sectors, one after the other: AA, 55, 80, AA, 55, 30 (00004e3c).
4. Program word by word: AA, 55, A0, data (00004d90). FFFF is skipped.
5. After each erase or word, read the address twice until both reads agree (00004d58). No time limit, no DQ5 test, no
   comparison with the data.
6. Reset command F0 at the end (00004d30).

Message 06 is sent before each sector, once after erasing, every 16 KiB and once after programming: 32 times for the
shipped file **[E]**. The calls pass a panel LED number (34h, 3Ch) and an on/off value that only sc_boot uses.

"Success" (07) means that the loop reached the end, not that the content was checked.

## 8. What can go wrong

### 8.1 Power failure

| Moment | State afterwards |
|---|---|
| before the first erase (hello, file check, SC transfer, loading) | MD unchanged |
| erase or programming, image above 64 KiB | boot loader intact, application incomplete |
| erase or programming, image of 64 KiB or less | boot loader incomplete, unit does not start |

With an incomplete application the next normal start jumps into it without any check and MD does not run **[E]**. The
update still works, also with a completely blank application area **[E]**, because the hello, the question and the
flash writer are all in the boot sector. SC decides about update mode in its own boot loader as well (sc_boot
00001c40), before its application is involved. So hold the four CUE PADS again and repeat.

The manual warns that switching off during writing can destroy the flash ROM. According to the code only the application
is at risk.

If the boot loader itself is lost there is no way back through this program: the jig loader is part of it.

### 8.2 Can the boot loader be overwritten?

* By a normal update file: no. The first 64 KiB of the image are never written.
* By an image of 1 to 65536 bytes (after unpacking): yes, without a warning. The application is not touched then. This
  is probably the intended way to replace the boot loader (inferred).
* A **truncated** `DZ12MD.DAT` therefore ends up in the boot sector. The shipped file begins with a complete copy of
  the boot loader, 0x709E (28830) bytes long, so the length decides **[E]**:
  * shorter than about 0x7000 bytes: **the boot loader is destroyed, and the result is still 07**. The only survivors
    were files cut exactly at a sector boundary (0x4000, 0x6000) on a B chip that held the same boot loader before;
  * 0x7000 to 0x709D bytes: MD still starts, but tables at the end are missing (0x7000 cuts off the flash chip table,
    so the next update cannot work);
  * 0x709E to 0x10000 bytes: the same boot loader is written again, nothing else happens;
  * more than 0x10000 bytes: only the first part of the application is replaced. Repeat the update with a good file.
* By the jig program: it can do anything.
* md_app contains a flash writer too, but only for the sector at 002F0000 (00930b8c-00930c54).

### 8.3 Wrong data without an error message

* SD read errors: 000025d8 returns -1, but 00002da0 ignores it. The sector buffer keeps the previous sector, which is
  used again. Two bad sectors gave 1024 wrong bytes in flash and result 07 **[E]**.
* A card with more than one reserved sector: the file check passes, all data is read one sector off, result 07
  **[E]**.
* The SC image under the name `DZ12MD.DAT` is accepted and flashed, result 07 **[E]**.

Nothing in the unit reveals a bad write.

### 8.4 Files above 6 MiB

Loading has no limit. The data runs over the FAT record at 00F00000 while the file is still being read. A 6.05 MiB file
ended in 08 with nothing erased **[E]**, but the result depends on the content.

## 9. SD card driver

Polled, one data line. md_app has a sibling of this driver for user files (00928de4-0092b358, see `md_sd.md`).

### 9.1 `sd_request` (000047b4)

`req` = {u16 op; +4 u32 sector; +8 u16 count; +C buffer}.

| Op | Action |
|---|---|
| 0 | reset host (00005738), start card (00000368), read card data (000032f4, result ignored) |
| 3 | read with CMD18 (00000f74); starts the card again first if `sd_media_changed` is set |
| 4 | write with CMD25 (000011cc); never requested |
| C | capacity in bytes, 32 bit |
| D | ready test |

### 9.2 Card start **[E]**

```
051001C0 = 0, 7   clock /128   100 ms
CMD0, 200 ms
CMD55 (no answer: treat as MMC, use CMD1 below)
ACMD41 00100000, repeated with CMD55 every 12 ms, up to 400 times, until OCR bit 31
CMD2, CMD3, clock /2
CMD10, CMD9, CMD7, CMD16 512, ACMD51, ACMD6 0 (1 bit), ACMD13
every sector: CMD13, CMD18 with block count 1 and automatic stop
```

Limits:

* No CMD8, no HCS bit, byte addresses: **SDHC and SDXC do not work**, 2 GB is the upper end.
* The OCR must show the full 2.7-3.6 V range (bits 23:15 all set), otherwise error 0x66.
* The clock is set to /2 without looking at the card's speed. One bit wide.

### 9.3 Waiting limits

| Wait | Limit |
|---|---|
| response (00001900) | 32768 polls |
| ACMD41 (00000500) | 400 tries, about 4.8 s |
| card state (00000cf4) | 1000 ticks, 2 s |
| data block ready (00002094) | 20000 ticks, 40 s |
| end of transfer (00002284) | 1000 ticks, 2 s |

### 9.4 Error codes

The driver code is stored in the command context (+10) and translated by `sd_request`. No code reaches SC; all
failures become message 01 or are ignored.

| Driver code | Cause | `sd_request` |
|---|---|---|
| 64, 66 | no answer to ACMD41, FIFO error; voltage range | FD |
| 67, 68 | no response; end bit error or data time-out | 04 |
| 69 | data CRC | 43 |
| 6A | no data end | 02 |
| 6C | CMD55 refused | 07 |
| 6E | card type not supported | 30 |
| 6F | write protected | 2F |
| C8, CA, CC | card status: out of range, block length, erase parameter | FE |
| CD, D7, D8 | write protection violation, register overwrite, erase skip | 03 |
| D0 | command CRC | 42 |
| D1 | illegal command | FF |
| C9, CB, CE, CF, D2-D6, D9-DB | other card status errors | FD |
| 12C | card state time-out | 01 |
| 12D | card never ready | FD |

### 9.5 Structures

`sd_ctx` (010b8120, 0x2C bytes)

| Offset | Content |
|---|---|
| 00 | u16 response[8]; entry n = register bits 16n+23 to 16n+8 for long responses, 0 and 1 = low and high half otherwise |
| 10 | result code |
| 18 | data pointer |
| 1C | u16 slot (always 0) |
| 1E, 20, 22 | u16 ready flag, card state, error bits from the last status |
| 24 | argument |
| 28 | u16 block count |
| 2A | u16 command: bits 5:0 index, bit 6 = ACMD |

`sd_card_info` (010b817c, 0x20 bytes)

| Offset | Content |
|---|---|
| 00 | class from `sd_chs_table`: 3 = FAT12 size, 4 = FAT16 size |
| 04 | capacity in 512-byte sectors |
| 08, 0A, 0B, 0C | u16 cylinders, u8 heads, u8 sectors per track, u16 sectors per cylinder |
| 10, 18 | erase unit values from MMC bit positions, not used |
| 14, 16 | u16 block length (512), u16 RCA |
| 19, 1A | u8 bus widths, u8 security version (from the SCR) |

## 10. FAT reader

Read only, one open file, root directory only.

| Requirement or limit | Where | If violated |
|---|---|---|
| Partition table: start sector of partition 1 from offset 1C6; type and signature not checked | 000026f0 | a card without a partition table works if those 4 bytes are 0 **[E]** |
| 512 bytes per sector, 2 FATs, at most 512 root entries | 000026f0 | mount fails, answer 01 **[E]** |
| Text `FAT12   ` at offset 36 **and a zero byte at offset 3E** | 000026f0 (strcmp) | mount fails, answer 01 **[E]** |
| Exactly 1 reserved sector (not checked) | 00002878, 000028fc | wrong data is flashed **[E]** |
| FAT of at most 12 sectors (buffer 0x1800 bytes; the test allows 0x1800 sectors) | 000026f0 | buffer overrun, harmless in practice: what lies behind is loaded later, and FAT12 needs no more than 12 |
| Root entry number 0-495 | 000028fc | file not found **[E]** |
| 1 to 128 sectors per cluster, any fragmentation | 00002634, 00002da0 | tested with 1, 32, 64, 128 **[E]** |
| Names exactly as stored (upper case 8.3) | 000029a0 | not found |

**FAT16 and FAT32 cards are refused** **[E]**. The SD card rules use FAT12 up to 64 MB; the left-over format table at
00005dcc says the same (partition type 1 below 0x20000 sectors, 6 above). Inferred: a larger standard-capacity card
works if its first partition is a FAT12 volume that meets the table above.

The zero byte at 3E is where boot code normally starts. Formatting programs on a PC usually put code there (general
the manual: use a card of 64 MB or less, and format it in the unit, not on a PC.

`fat_volume` (00f00000): +00 OEM name, +0C partition start, +10 bytes per sector, +12 sectors per cluster, +14 number
of FATs, +16 root entries, +18 sectors per FAT, +1A FAT entries, +1C total sectors, +20 first data sector, +24 FAT
(0x1800 bytes), +1824 root directory (0x4000 bytes).

`fat_file` (00f05824): +0 u16 cluster, +2 u16 offset in sector, +4 buffer, +8 u8 sector in cluster, +C size,
+10 position.

## 11. Bugs and left-overs

1. SD read errors are ignored (section 8.3).
2. Root directory is read one sector early (000028fc): the last 16 entries are invisible.
3. The result of `update_send_sc_file` is ignored: MD updates itself although SC never asked for its file.
4. FAT size limit compares sectors with a byte count (000026f0).
5. `fat_next_cluster` returns -1 on error, but 00002da0 stores it in a 16-bit unsigned field first, so the test never
   fires. End of chain is only recognised as FFF, not FF8-FFE. The file size normally stops the reader earlier.
6. If the first block request comes later than 2 s after 03, a packet with an uninitialised length is sent; in the
   emulator the length was too large and nothing went out.
7. The SDRAM clear (000001bc) runs after `.cinit` and wipes the initial values at 010b7d08-010b814d. No effect.
8. ACMD6, ACMD13 and ACMD51 report success if CMD55 fails (000009b0, 00000a6c, 00000b90).
9. The status check tests the CRC bit with 0xD0 instead of bit 23 (00001c84), so this error gets the wrong code.
10. An unknown flash chip is left in autoselect mode until power-off.
11. After a receive error the interrupt handler (000000ac) writes 8000 to the FIFO register, which also zeroes the
    trigger level that 00003a6c has set.

Never called: SDADTEST.WAV loader (00003140, 10 s of audio to 00f05a38), single-block read and write, erase, second
card slot (00003264), `fat_getc`, `fat_eof`, link reset and stop, media flags. Constants of a card formatter (strings
QUICK and NORMAL, tables, boot sector template, 00005d80-0000610b) are linked in without the code; only
`sd_chs_table` (00005e7c) is used.

`FUN_00005e7c` and `FUN_00006000` are tables, not code.

## 12. For somebody who changes the firmware

* Build a full flash image from 00100000 with the application at offset 0x10000, more than 64 KiB and at most 0x1F0000
  bytes. The first 64 KiB must be there but are not written.
* The application must do its own complete set-up; the boot loader leaves the state described in 3.2.
* Because nothing is checked, compare the file on the card with the original before starting. A `DZ12MD` file of 64 KiB
  or less must be a complete, tested boot loader.
* Useful improvements in an own boot loader: a checksum over the application before SWI 4, stop on a failed
  `fat_read_sector`, compare after programming, refuse images of 64 KiB or less unless they carry a mark.
* Test bench: `work/md_boot_emu.py` models the machine, `work/md_boot_t1.py` to `md_boot_t5.py` hold most scenarios
  behind the **[E]** marks. It can run a modified boot loader from reset before it goes near a real unit.

## 13. Open questions

* Which test point or connector pulls GPIO4 or GPIO5 low, and whether both chips really share these nets.
* What `DZ12MDFL.DAT` contained. The name (FL) and the missing size limit suggest a flash writer for production.
* Whether production used files of 64 KiB or less to replace the boot loader.
* Meaning of 30940, 30942, 30948 (001001a0) and of the single bits in the UART mode value AC00.
* 010b81e8, read by the unused 00004ce8, and flag 2 (010b814c).
* How the real chips behave without a reset between autoselect and the first erase command (the emulated chip accepts
  it, and so do evidently the fitted ones).
