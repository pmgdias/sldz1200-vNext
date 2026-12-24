# md_app: internal-RAM code, start-up, SD host transfers

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

Image `md_app` (DZ12MD.DAT). This part covers three address ranges:

| Range | Copied from flash | Contents |
|---|---|---|
| 000001f0-00002fcc | 001347c0 | Speed-critical code run from internal RAM: file-system reads, string helpers, file transfer to the SC, DSP audio hand-over, memcpy/memset, kernel interrupt entry and dispatcher |
| 00110000-00110254, 001341e0-00134798 | runs in flash | Entry point, RAM set-up, hardware initialisation |
| 00900000-00902988 | 00137820 | Flash device tables, first half of the SD host driver |

Addresses, register values and error masks are hexadecimal unless a unit follows. Conventions: "shows" means the code or an emulator run proves it. "Inferred" marks interpretation. Addresses are `md_app` unless another image is named. Names are the ones in `md_iram.csv`. Service manual = SL-DZ1200 service manual, pin tables 17.2/17.3 and the parts list.

## 1. Start-up sequence

The boot loader jumps to `_c_int00` (00110000). I ran this path in an emulator from the entry point to the first task switch, with internal RAM filled with junk; the order below is what executed.

1. SVC mode, IRQ and FIQ masked. `startup_init_stacks` (001101e0) sets the exception stacks.
2. System mode, stack top 0xE0. `startup_hw_init` (001341f4) runs from flash, see section 2.
3. `startup_clear_ram` (00110060): 0004-7FFF by CPU, then 262144 x 32 bytes = 8 MiB of SDRAM with the SDRAM controller's block buffer.
4. `startup_auto_init` (00110100): TI `.cinit` records at 00110260.
5. `startup_copy_code` (00110170): 0x3060 bytes to 000001f0 and 0x37010 bytes to 00900000.
6. `kernel_start` (009366d0): installs vectors, initialises kernel objects and timer 0, then dispatches.

| Stack | Range | Note |
|---|---|---|
| Start-up (System mode) | 0A0-0DF | Also carries the whole kernel initialisation; deepest use seen is 32 bytes |
| Undefined / FIQ / IRQ | 0E0-11F / 120-15F / 160-19F | The IRQ stack is never used, see section 3 |
| Supervisor | 1A0-1DF | `swi` handler 009362e8 |
| IRQ scratch | 1E0-1EF | Four words during interrupt entry |

Vectors after start-up (read back in the emulator): Undefined, Prefetch Abort and Data Abort all go to 00936730, which starts the watchdog and spins. **Any CPU fault therefore resets the MD chip at once, with no message.** SWI goes to 009362e8, IRQ to 00002e5c, FIQ to 00002e30.

## 2. Hardware initialisation (001341f4)

Every register write was traced in the emulator for both states of the board strap.

### 2.1 Board strap: GIO30


* High: production unit. The service manual lists the pin as "not used (H)" on MD and "for soft debugging (H)" on SC.
* Low: development board. Inferred to be TI's DSC25 evaluation board or something close to it, because both chips then use the same 16 MiB SDRAM set-up, the size on TI's EVM.

`md_app 0093323c` returns 1 on the development board. Among other things it disables receiving files from the SC (0091f298).

### 2.2 Clocks

27 MHz crystal (service manual). The PLL words are read as frequency = 27 MHz x M / N, with M = bits 8-4 and N = bits 1-0 (0 means 4).

| Register | md_boot, sc_boot, md_app | sc_app | Result |
|---|---|---|---|
| 30880, ARM | 0063 (6/3) | 0021 (2/1) | **54 MHz** in all four |
| 30882, DSP | 0072 (7/2) | 0072 | 94.5 MHz |
| 30884, SDRAM | 0093 (9/3) | 0031 (3/1) | 81 MHz in all four |
| 30884, GIO30 low (apps only) | 00B0 (11/4) | 00B0 | 74.25 MHz |


Consequences:

* Timer 0 counts 54000 per kernel tick: 1 ms (00936450).
* MD-SC serial link: divisor 11, 281250 baud (00931818), assuming the usual divide by 16.
* SC to panel processor: 31250 baud (sc_app 0093fec4), which a 16 MHz M16C reaches exactly.

Lock procedure: bypass all PLLs (3088E = 7), write the words, wait 54000 counts of timer 3 (2 ms at the 27 MHz bypass clock), poll the lock bits (bit 15) up to 10000 times, remove the bypass. **The code carries on even if a PLL never locks.**

Module clocks. 30894 = 7FA1: known bits are 0 timer 0, 3 timer 3, 4 watchdog, 5 GPIO, 13-14 DSP. 30896 = 0010: bits 0-1 UART0/1, 3 serial 1, 5-7 DSP; bit 4 unknown.

### 2.3 SDRAM

Mode register 309A6; the layout matches TI's DM270 (eCos header) and the fitted chips.

| Bits | Meaning | MD boot | MD app | SC boot | SC app | Apps, GIO30 low |
|---|---|---|---|---|---|---|
| value | | 1800 | 9800 | 1900 | 9900 | 1900 |
| 15 | write recovery 2 clocks | 0 | 1 | 0 | 1 | 0 |
| 14 | 0 = 32-bit bus | 0 | 0 | 0 | 0 | 0 |
| 12 | 4 banks | 1 | 1 | 1 | 1 | 1 |
| 11 | unknown, always 1 | 1 | 1 | 1 | 1 | 1 |
| 10 | CAS latency 3 (0 = 2) | 0 | 0 | 0 | 0 | 0 |
| 9-8 | 0 = 2K rows x 256, 1 = 4K x 256 | 0 | 0 | 1 | 1 | 1 |

* **MD has 8 MiB**: one 64 Mbit x32 chip (IC36). Three things agree: the geometry field, the 8 MiB cleared at start-up, and the parts list.
* SC has 16 MiB: two 64 Mbit x16 chips (IC24, IC25).
* Command sequence: DQM high, about 1000 loop passes, precharge, two refreshes, mode set, normal operation.
* 309A8 = B140: refresh on, interval (40h+1) x 8 = 520 SDRAM clocks = 6.4 us. Bits 12-10 = 4 route DMA channel 2 to the DSP. Bits 15-13 are 5 on MD and 1 on SC; 009250e0 changes 5 to 1 before CD DMA, and SC copies memory with the same DMA engine, so 1 is probably "external bus DMA" (inferred).

`startup_in_sdram` (001341e0) skips this step if the code already runs from SDRAM.

### 2.4 External bus

Timing fields follow the DM270: the first register holds clocks minus 1, the second set-up clocks. Times are at 54 MHz.

| Chip select | Registers | Values | Cycle | Strobe | Set-up |
|---|---|---|---|---|---|
| CS0, flash | 30A00/02 | 4467, 0220 | 8 clocks, 148 ns | 5, 93 ns | 2 |
| CS3 | 30A0E/10 | 559D, 5662 | 14, 259 ns | 6, 111 ns | 6 |
| CS4 | 30A12/14 | 559D, 5662 | 14, 259 ns | 6, 111 ns | 6 |
| CS4, GIO30 low | 30A12/14 | 88CE, 7AA6 | 15, 278 ns | 9, 167 ns | 10 |

Bit 14 of the second register = 16-bit bus. Devices as used by the code, pins from the service manual:

| Address | Pin | Device |
|---|---|---|
| 00100000 | FLSH_CE | 16 Mbit flash |
| 05100000 | CE0 | MN5772 SD host |
| 06900000 | CE1 | CD drive, ATA registers at +10h to +2Ch |

CS3 = CE0 and CS4 = CE1 is inferred: the slower CS4 setting has a 167 ns strobe, just over ATA PIO mode 0's 165 ns minimum.

### 2.5 GPIO on MD

DIR0 = DF9F, DIR1 = 7FFC (1 = input). Everything is driven high except GIO17.

| Pin | Direction | Use |
|---|---|---|
| GIO0 | in | Disc detect |
| GIO1 | in | MN5772 interrupt (INT19), enabled by 00906e9c |
| GIO5 | out | To SC: low = CD shutter may close (0093320c) |
| GIO6 | out | To SC: low = reading (009331dc) |
| GIO7 | in | From SC: low = cancel the SD load (00933258) |
| GIO16 | out | Clock for the MN5772 |
| GIO17 | out | MN5772 reset, held low from here until 0092b20c |
| GIO18 | in, later out | CD drive reset, pulsed low by 00925e08 |
| GIO28 | in | Debug input (00933274) |
| GIO30 | in | Board strap |

**Correction to the brief:** 30592 is not an interrupt-edge register. It is a pin function select. MD writes 13F, which is exactly GIO8-13 (DSP serial port) plus GIO16 (clock output), the same bits as DM270's FSEL0. 30594 is its second half; sc_app 00937204 uses it for the LCD contrast PWM.

### 2.6 Values whose meaning is unknown

30886 = 1, 30892 = 1, 30898/9A/9C = 38h each; 30940/42/48 = 40h/20h/10h (md_boot: 20h/10h/10h; sc_app on a development board: 30948 = 20h); 309AA = 2, 309B8 = 100h, 309BC = 1 (SDRAM priorities on DM270).

## 3. Kernel code in internal RAM

TOPPERS/JSP, ARM port, built with TI's compiler.

* `irq_handler` (00002e5c) moves to the **interrupted task's stack** straight away, so every task stack must have room for the interrupt handlers. The absolute stack addresses Ghidra shows in this function are wrong for that reason.
* Leaving the outermost interrupt with `reqflg` set goes through `ret_int` to `dispatch`.
* `dispatch` (00002f84) contains the dispatcher loop at 00002f9c. With no ready task it opens the interrupt window with `swi 2`, `swi 1`.
* Trap numbers (table 00936304): 1 mask IRQ, 2 unmask IRQ, 3 mask FIQ, 4 unmask FIQ, 5 read the caller's status register, 6 write it.
* `fiq_handler` exists but no source is routed to FIQ.

## 4. FFS file system, hot path

The library identifies itself at 00d8b7e8: "FFS Ver 0.21 2-24-2000 Copyright(c) 1998-2000 Hiroyuki Ohnuki". It follows DOS conventions: error codes, FindFirst/FindNext block, 8.3 names, Shift-JIS aware.

Configuration (0091e210): 1 drive (A:), 20 open files, 20 sector buffers. **FAT12 and FAT16 only**, 512-byte sectors, first partition only (0091dc00). No long names.

### Structures

Volume block, 0x8C bytes, 00d88618:

| Offset | Size | Meaning |
|---|---|---|
| 00 | 1 | Drive |
| 02 | 1 | Bit 7 FAT12, 6 FAT16, 1 write protected, 0 not mounted or changed |
| 03 | 1 | Open files |
| 04 | 2 | Bytes per sector |
| 06 | 1 | Sectors per cluster |
| 08 | 2 | Reserved sectors |
| 0A | 1 | FAT copies |
| 0C | 2 | Root directory entries |
| 10 | 4 | Total sectors |
| 16 | 2 | Sectors per FAT |
| 18, 1C | 4, 11 | Serial number, label |
| 2C, 30, 34 | 4 each | First sector of FAT, root directory, data |
| 44 | 4 | Clusters + 2 |
| 48, 4C | 4, 64 | Current directory cluster and path |

Open file, 0x40 bytes, table at 00d88930:

| Offset | Size | Meaning |
|---|---|---|
| 00 | 1 | Drive, FF = free |
| 02 | 2 | Bit 0 read, 1 write, 2 raw directory, 3 directory handle, 8 data was read, 9 data changed, 15 time stamp pending |
| 08, 13 | 11, 1 | Name, attributes |
| 1E, 20 | 2 each | Time, date |
| 24, 28, 2C | 4 each | First cluster, size, position |
| 30, 34, 38 | 4, 4, 2 | Directory cluster, sector and offset of the entry |
| 3C | 4 | Handle |

Sector buffer, 0x20C bytes, 00d88e30: +0 next, +4 drive (FF = free), +5 flags (bits 7-6 kind: 1 FAT, 2 directory, 3 data; bit 1 dirty, bit 0 valid), +8 sector, +C data.

Find block: see the comment of `ffs_find_next`.

### Behaviour, confirmed by emulation on synthetic FAT12 and FAT16 volumes

* `ffs_read` transfers whole sectors directly into the caller's buffer, one request per run inside a cluster. Only partial sectors go through the cache.
* `ffs_file_locate` starts from the first cluster on every call. Reading a large file in small pieces costs time that grows with the position.
* `ffs_find_next` in a subdirectory starts at the second entry, so "." is never returned but ".." is.
* A failed or finished search fills the first 21 bytes of the find block with FF.

Error codes in `ffs_errno`: 4 too many files, 5 access denied, 6 bad handle, 0C bad open mode, 0D bad argument, 12 no more files, 13 write protected, 15 not ready, 1A not FAT or corrupt chain, 22 card changed (hex).

## 5. File transfers between SC and SD card

Panel data (cue points and so on) and sample pads live on the card under `A:\PRIVATE\MEIGROUP\AVCN\DZ1200\`. The SC opens a file with link commands (first byte 10h, dispatcher 00922350); the bulk data does not use the UART but the **DSP-to-DSP serial link**, disguised as audio sectors.

| Command | Handler | Effect |
|---|---|---|
| 10 15 | 00921e44, `usr_xfer_send_file` | MD sends n bytes of the open file |
| 10 16 | 00921ed4 | Load the DSP program that can receive (00132b5c) |
| 10 17 | 00921f38, 0091f298 | MD receives n bytes and writes them to the open file |
| 10 1A | 00922058 | Back to the normal DSP program |

Block format: 2352 bytes (one CD sector), of which the first 2048 are data, plus two header words.

| Direction | Word 0 | Word 1 |
|---|---|---|
| MD to SC | 0 | Bytes in this block, or a negative error |
| SC to MD | sequence number x 5A5Ah, counting from 1 | 0 or more; -119 cancels |

The receiver drops a block with the wrong sequence number without asking for it again; the transfer then ends by time-out, 10 s without a valid block (0091f298, 5000 ticks of 2 ms).

Two tasks share the work. The link task moves data between DSP and memory; task 2 (`usr_xfer_worker`, 00001800) moves it between memory and card. They exchange two 65532-byte buffers (`usr_xfer_buf`) under semaphore 5.

* Receive: `usr_rx_state` 0 idle, 1 requested, 2 writing, 3 finished. Buffer states 0 free, 1 full, 2 last.
* Send: `usr_tx_active` = 1 until all bytes are read, F800h bytes per read. The SC can cancel by pulling GIO7 low.

Error codes: -2 read error or short read, -3 write error or bad request, -4 card full or list full, -8 no card, -11 write protected, -100 no file open, -104 file not found, -119 cancelled by the SC during a transfer, -400 cancelled by the SC while a file was being opened (00920630).

### File names

* `xxxxxxxx.PNL`: panel data for the CD whose 32-bit ID is those 8 hex digits. `DZOWNPNL.PNL`: panel data for the SD card itself. Up to 3000 entries (`usr_pnl_table`). 00920c3c labels the two kinds "CD_ID" and "SD_ID".
* `NNNxxxxx.SPD`: sample pad set 001-999 with a 5-character label, as in the owner's manual. A 125-byte bitmap of used numbers goes to the SC (00920f90).

## 6. Audio path to the DSP

All audio leaves the MD as 2352-byte sectors of 588 stereo samples at 44.1 kHz, 75 per second, whatever the source. MP3 and AAC frames at other rates are converted by the DSP; this is inferred from the samples the ARM expects per frame for 44.1/48/32 kHz sources: MP3 1152/1058/1586 (00132ca8), AAC 1024/940/1410 (00134194).

### DSP programs

| Section table | Build | Loaded for | How sectors reach the DSP |
|---|---|---|---|
| 0011a3d4 | dsc25mp3.cdb, 6 Aug 2003 | Default (mode 0), CD audio, sending files | Pull: the DSP reads the ring in SDRAM itself |
| 00124230 | dsc25mp3.cdb, 6 Aug 2003, second build | MP3 (mode 1) | Push: the ARM copies each sector |
| 0012ce94 | dsc25aac.cdb, 22 Aug 2003 | AAC (mode 2) | Push |
| 00132b5c | lab10.cdb, 29 May 2003 | Receiving files from the SC | Has a receive ring of 8 blocks |

### Mailbox words

ARM address = 40000h + 2 x DSP address. 32-bit values have the high halfword first. The DSP side was checked in the disassembled DSP programs. The command words 40100-40180 are specific to the MD's DSP programs; the SC's DSP uses the same addresses for other things. The ring words 40200-40214 have the same layout on both chips, and both ARM programs contain identical code for them (md_app 00931958-00931b4c, sc_app 009390f8-009392ec).

Decoder command block (the DSP copies words 80-BA in one go):

| ARM | DSP | Writer | Meaning |
|---|---|---|---|
| 40104 | 82 | ARM | 0Ah = start. 2 and 5 exist in the DSP code but md_app never sends them |
| 40108, 4010C | 84, 86 | ARM | Input buffer: offset from 00900000, size in bytes |
| 40110, 40114 | 88, 8A | ARM | Start (always 0) and end offset of the compressed frame |
| 40118, 4011C | 8C, 8E | ARM | PCM output buffer: offset, size in bytes |
| 40176 | BB | DSP | 1 = decode error |
| 40178 | BC | DSP | Bytes of PCM written (the ARM reads only the low half, 4017A) |
| 4017C | BE | both | Doorbell: ARM writes 0, DSP answers 1 |
| 4017E | BF | DSP | Output steps done. Complete at 2 for MP3 (two granules), 1 for AAC |
| 40180 | C0 | DSP | 777h = program is running |

Sector ring, ARM to DSP:

| ARM | DSP | Meaning |
|---|---|---|
| 40200, 40202 | 100, 101 | Ring start in SDRAM as a halfword offset from 00900000 (md_app: 00cfa890, room for 75 sectors) |
| 40204 | 102 | DSP address of the header table, 4 words per sector. **0 = push mode** |
| 40206 | 103 | Entries: 56 pull program, 225 receive program, 32 push mode |
| 40208, 4020A | 104, 105 | Read and write index |

Receive ring, DSP to ARM, only in program 00132b5c:

| ARM | DSP | Meaning |
|---|---|---|
| 4020C, 4020E | 106, 107 | DSP address of data blocks (4C4h) and header table (4A4h) |
| 40210 | 108 | Blocks: 8 |
| 40212, 40214 | 109, 10A | Read index (ARM), write index (DSP) |

Push hand-over, set by the decoder programs:

| ARM | DSP | Meaning |
|---|---|---|
| 40220 | 110 | DSP address of the full/empty flag |
| 40222 | 111 | DSP address of the 1176-word frame buffer |
| 40224 | 112 | DSP address of the 4-word header |

### Sector header

| Word 0 bits | Meaning |
|---|---|
| 31 | Silent sector, inserted after an error or as filler |
| 30-28 | Error class: 1 read failed, 2 bad frame, 3 decoder or drive failure (codes 10, 20, 30 set through 0092d388 and in 00924480) |
| 27-26 | Source sampling rate: 0 = 44.1, 2 = 32, 3 = 48 kHz |
| 24 | Source is the SD card |
| 23-12 | Group or playlist |
| 11-0 | Track |

Word 1 is the sector number within the track. How the SC uses these bits belongs to the SC analysis; its own rate code (sc_app mailbox word 401ac) uses the same values 0, 2 and 3.

### Push mode, step by step

1. A decoder loop in task 2 (0092c278 AAC, 0092b94c MP3 from SD, 0092dc94 MP3 from CD) copies a frame to SDRAM, fills in the command block and sets `dsp_out_pending`.
2. `dsp_out_tick` (000028a4) runs every 1 ms from the timer interrupt. When the DSP has finished and at least 4 ring slots are free, `dsp_pcm_collect` cuts the PCM into sectors.
3. If the DSP's frame flag is 0, `dsp_frame_feed` copies header and sector and sets the flag to 1.
4. The DSP sends the sector in 16-word packets and clears the flag.

If a frame is still pending after 500 ms, the ARM reloads the DSP program (0092edb4).

### Seek index

`dec_frame_index_get` looks up the file offset of a frame in a direct-mapped table of 131072 slots. Raising the generation number (00b13750) empties it instantly. The search functions step back to the nearest known frame, without limit for CD, at most 256 frames for SD.

## 7. SD host (MN5772), transfer half

The other half of this driver (card start-up, multi-block reads, command helpers) is described in `md_sd.md`; names of shared variables follow that file. The controller at 05100000 is a Toshiba/TMIO-type SD host with 16-bit registers at twice the usual offsets; register names are in the CSV. Command register: bits 5-0 index, bit 6 application command, bit 7 security engine operation that is not sent to the card.

Command sequences, traced in the emulator:

| Function | Sequence |
|---|---|
| `sd_write_sectors` | CMD25, data, CMD13, CMD16(4), CMD55, ACMD22, CMD16(512); up to 3 attempts |
| `sd_write_single`, `sd_read_single` | CMD24 / CMD17; unused |
| `sd_fetch_sd_status` | CMD16(64), CMD55, ACMD13, CMD13, CMD16(512) |
| `sd_fetch_scr` | CMD16(8), CMD55, ACMD51, CMD13, CMD16(512) |
| `sd_recover` | CMD13, then CMD12 if the card is in state 5 or 6 |
| `sd_secure_write_blocks`, `sd_secure_read_blocks` | CMD55, ACMD25 / ACMD18, data, CMD13 |

* **Standard-capacity cards only.** Addresses are sent in bytes (sector x 512) and card start-up neither uses CMD8 nor announces high-capacity support (00908f60). SDHC cards cannot work with this driver, whatever the file system.
* Data is moved by the CPU, 16 bits at a time. Multi-block transfers poll a flag set by the interrupt handler; small reads are done inside the interrupt handler.
* Time limits: 500 ms per command and per read block, 2000 ms per write block, 1500 ms for card start-up.
* Request block: +0 operation (1000h read, 2000h write), +2 status, +4 bytes done.
* After each write to an SD card, ACMD22 checks how many blocks really arrived.
* The driver supports two card slots (`sd_select_port`), but nothing calls it.

`sd_error` bits (hex): 1 index, 2 CRC, 4 end bit, 8 time-out, 10/20 FIFO overrun/underrun, 40 write protected, 100 controller hung, 200 bad parameter, 800 error in the card status (mask F9FF0008), 1000 blocks missing, 2000 no card answered, C000 illegal access. The mask leaves out WP_VIOLATION and CARD_IS_LOCKED, so those two are not reported.

## 8. Flash tables (00900000-0090028f)

Data, not code: two sector maps and three device entries (MBM29LV160T, MBM29LV160B, MX29LV160B), all 2 MiB. `md_app 00930aec` reads the chip ID and compares it with these entries; 00930c54 uses the sector map when it rewrites the block at 002f0000. Any other flash chip is refused. 00900290 is a one-instruction endless loop that nothing calls.

## 9. Bugs and surprises

1. **Stale audio at the end of MP3/AAC tracks** (`dsp_pcm_collect`, 00002880). The last sector is padded with (588 - n) bytes of silence instead of samples. In the emulator, 300 valid samples were followed by 72 zeros and 216 samples of the previous sector, about 5 ms. The fix is a shift left by 2 on the length.
3. **Endless wait in the interrupt handler** (`sd_pio_transfer_block`, 00900834 and 009008f0). After the last block it waits for "data end" with no limit. A card pulled at that moment could hang the MD chip (inferred; the unlimited loop itself is proved).
4. **Overflow of the panel list** (`usr_pnl_list_add`, 00001d80). `DZOWNPNL.PNL` skips the "list full" check and can write entry 3000 over the start of the sample pad table. Needs 3000 panel files.
5. `sd_acmd49_change_secure_area` calls a clear-bits helper with FFF7h, so the time-out bit it means to clear is the only one kept.
6. The saved card status is cut to 16 bits when switching ports (unused feature).
7. Sample pad files with a base name shorter than 8 characters show part of ".SPD" in their label.
8. Dead code: `ffs_ptr_to_linear` and `ffs_linear_to_ptr` are empty conversions from the library's DOS days; many character-class helpers, the single-block SD functions and the second card slot are never used.

## 10. Corrections for the shared analysis

* These are not functions and should be merged into their parents: 00001000 (into 00000cd4), 00002000 (into 00001ecc), 00002c24, 00002c34, 00002c44, 00002c68, 00002c74 (into 00002bc8).
* 00002de0 is `memmove`; the earlier name `iram_memcpy2` hid that.
* 30592/30594 are pin function selects (section 2.5).
* There is a little Thumb code: the three vector installers at 009362c4 (SWI), 009363d0 (FIQ) and 00936400 (IRQ). The repeated `46c04778 e92d4000 ...` words between modules are unused Thumb-to-ARM entry stubs from the compiler.

## 11. How this was checked

Scripts are in `work/md_iram/`: `t_boot.py` (entry point to first dispatch), `t_hw.py` (register writes, memmove), `t_fat.py` and `t_find.py` (FFS on synthetic volumes), `t_ctype.py`, `t_names.py`, `t_pcm.py` (sector cutting, DSP hand-over), `t_sd.py`, `t_sd2.py`, `t_misc.py` (SD commands and quirks), `pll.py`. The SD tests use a simple model of the controller, not the real chip.

## Open questions

* Meaning of the registers in section 2.6, bit 11 of the SDRAM mode, and value 5 for DMA channel 1.
* Whether CS3 and CS4 really map to CE0 and CE1 as inferred.
* Exact role of security engine operations 88h and 8Ah.
* INFO2 bit 7 of the SD host: the polling in `sd_acmd49_change_secure_area` depends on it.
* DSP sub-commands 2 and 5 (word 82h): possibly pause and stop, unused here.
* Whether the end-of-track fault is audible, which depends on what the SC does with the last sector.
