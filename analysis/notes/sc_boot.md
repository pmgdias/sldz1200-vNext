# sc_boot: the SC boot loader

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

The SC boot loader occupies the first 64 KiB of the SC flash (00100000-0010FFFF). At power-on it either starts the application at 00110000, installs new firmware that the MD processor reads from the SD card, or runs a factory program from a test card. Names are the ones in `sc_boot.csv`; addresses without a program name are `sc_boot` run-time addresses.

Evidence labels:

* no label: the code shows it
* **[emu]** checked by running the unmodified loader in an emulator (see "How this was checked")
* **[SM]** taken from the SL-DZ1200 service manual; the code only shows the pin, code or number
* **(inferred)** my reading, not proven

## Corrections to the shared brief

1. **The UARTs are the other way round on SC.** UART0 (30300) is the link to the UI processor, UART1 (30380) is the link to MD. The code proves it (000007b4 writes packets to 30380, 00000ed4 writes lamp messages to 30300) and the pin list agrees: RXD0/TXD0 = UI microcomputer, RXD1/TXD1 = MD DSC25 [SM].
2. **The 34/35/36/3C/... messages are lamp commands on UART0**, in MIDI form (`90 code 7F` = on, `90 code 00` = off).
3. **The block at 30A80 is the DSC25's own MMC/SD host.** It has the same register order as the DM320 block at 30480. It is not the SD host for the front card slot (that one belongs to MD).
4. **There is no checksum, signature, version or model check anywhere in the loader**, neither for update files nor for the application it starts.

## Memory use

| Address | Use |
|---|---|
| 00100000-001035EF | start-up, card, FAT, update protocol, clock code; runs from flash |
| 001035F0 | `.cinit` table, five records of zeros |
| 00103630-00106005 | image of the RAM code, copied to 00000004 (29D6 bytes) |
| 00106006-0010FFFF | FF in v2.3 |
| 00000004-000029D9 | vectors, UART, flash, unpack and main code; runs from RAM, so the flash can be rewritten |
| 000029E0-000039DF | stacks: system 2 KiB, then undefined, FIQ, IRQ, SVC 512 bytes each |
| 000039E0-00007D6B | buffers and variables (see CSV) |
| 00900000 | received file, or the factory program |
| 00B00000 | copy of a compressed file while it is unpacked |
| 00D00000, 00D01800, 00D05800, 00D05A14 | FAT table, root directory, file handle and buffer, DMA bounce buffer (factory card only) |

## Start-up

`_c_int00` (00100000): stacks, system mode, `hw_bus_init`, `clk_init`, `gpio_init`, clear internal RAM, `.cinit`, copy code to RAM, `boot_main`.

* **Clocks** (001031c8): PLL values 0063 / 0072 / 0093. With "27 MHz x high digit / low digit" these are 54, 94.5 and 81 MHz (inferred; sc_app writes 0021 / 0072 / 0031, which give the same three frequencies). All dividers use the constant 54 (000020cc).
* **GPIO** (00102b18): outputs are GIO3, 14, 16, 18, 22, 23, 25, 31. **GIO3 low takes the UI processor out of reset** [SM]. Turntable motor (GIO14), CD shutter (22, 25) and LCD contrast (23) go high; reverse (16), free wheel (18) and DAC latch (31) go low [SM names].
* **Interrupts** (0000212c): the controller's entry table is at 00000020 (word n+1 = priority level n). The loader swaps levels so that UART1 is level 0, UART0 level 1 and timer 0 level 12.
* **Timer 0**: 2 ms tick in `tmr_ticks` (00007d68).
* **SDRAM is not set up on a normal start.** `sdram_init` (00102c84) runs only for an update or the factory card, and clears only the first 8 of 16 MiB.

### Polling time-outs are twice what the code says

`tmr_delay_ms(ms)` (000020e0) waits until the tick counter has passed start + ms/2, so `tmr_delay_ms(2)` in a polling loop takes 4 ms. Times in this document are the real ones [emu].

### SWI numbers

| SWI | Effect |
|---|---|
| 0 / 1 | IRQ on / off |
| 2 / 3 | FIQ on / off (unused) |
| 4 | restore interrupt priorities 30540 = 0100, 3054C = 0D0C, jump to **00110000** (application) |
| 5 | jump to **00900000** (factory program); priorities are not restored |

`svc_dispatch` (000001c0) does not check the number; anything above 5 jumps into code. All six were run [emu].

## The start-up decision

```
boot_main (00001c40)
  timer, UART0 (UI), UART1 (MD)
  if GIO4 or GIO5 is low:                       factory path
      sdram_init
      if DZ12SCFL.DAT loads from the test card: swi 5   -> 00900000
  lamps of CUE PADS 1-4 and SAMPLE PADS 1-4 off
  up to 50 times: r = uilink_poll_update_keys   1 s each
      r = 1: UI processor answered              -> normal start
      r = 2: and CUE PADS 1-4 are held          -> update
  link_ping_md                                  up to 10 x 2 s
      no answer: blink CUE PAD 1 (CUE PAD 2 if an update was asked for) for ever
  normal start: send 09, wait 100 ms, swi 4     -> 00110000
  update: see below, never returns
```

A normal start takes about 1.1 s in the loader [emu]. If the UI processor never answers, the loader carries on after 50 s as a normal start [emu].

**What 00103458 polls:** the UI processor. It sends `90 26 7F` ("report all switches", the same request sc_app uses at 009373cc and 00937670) and listens for 1 s. The echo `90 26 7F` proves that the UI processor is alive. `90 37 7F`, `90 38 7F`, `90 39 7F` and `90 3A 7F` report CUE PADS 1-4 as held; all four must arrive in the same second. Three of four give a normal start [emu].

**MD must be alive for SC to start.** Without the answer to the ping the application is never entered.

**The update keys must be seen within about 5 s.** MD waits that long for the ping (md_boot 0010036c) and then starts its application. A later normal start still works: 0A is also a command of the MD application ("get name"), and its 37-byte answer happens to begin with 0A, which is all SC looks at. A later update request fails: the MD application answers 00 with a packet that SC ignores, and CUE PAD 3 blinks after 8 s. Tested with a UI processor that answers after 8 s and the real MD dispatcher (md_app 00931ca0) [emu].

### State at hand-over to the application [emu]

SVC mode, IRQ and FIQ off, r0 = 00110000. Still active: timer 0 (2 ms), UART0 at 31250 baud, UART1 at 281250 baud, interrupts 0, 12 and 13 enabled in the controller (30524 = 3001), entry table base 20. GPIO and clocks as above. SDRAM is **not** initialised. MD has been told to start 100 ms earlier.

## Link to the UI processor (UART0)

31250 baud, 8N1, MIDI-style messages. Transmit is polled, one byte at a time, about 1 ms per message.

| Code | Meaning as lamp (to UI) | sc_app lamp number |
|---|---|---|
| 35, 3D, 45, 4D | CUE PAD 1-4 | 0E-11 |
| 36, 3E, 46, 4E | SAMPLE PAD 1-4 | 0A-0D |
| 34 | SAMPLE EDIT "START" lamp | 12 |
| 3C | SAMPLE EDIT "END" lamp | 13 |

| Code | Meaning from UI |
|---|---|
| 26 | end of the switch report |
| 37, 38, 39, 3A | CUE PAD 1-4 button |

The codes are identified through sc_app: lamp table 00237498, button table 00237324, cue pad code 009125d4, sample pad code 0091241c. SAMPLE EDIT (0092f190) lights lamp 12 for its START line, 13 for END and both for LEVEL, as the owner's manual describes. The lamp sequence in the service manual (section 11.2) matches too.

The receiver (00000bf4) accepts running status, 2- and 3-byte messages and F0..F7 blocks up to 255 bytes. The block transmitter (00000fd0) is never called.

## Link to MD (UART1)

281250 baud, 8N1. One packet:

```
80 n            n = number of 7-bit groups, if n < 80h
90 n_lo n_hi    otherwise (7 bits each)
n groups        payload bits, least significant first; only header bytes have bit 7 set
```

Example: payload `0A` is sent as `80 02 0A 00`. A 517-byte data message becomes 594 bytes, 21 ms on the wire. Payload limit is 2048 bytes. There is no checksum and no sequence number at this level [emu: 42 round trips of 1 to 2048 bytes].

### Messages of the update protocol

Byte 0 of the payload is the code. MD addresses are in `md_boot`. The applications reuse the same packet format with a different command set.

| Code | Direction | Payload | Meaning |
|---|---|---|---|
| 0A | SC to MD, MD to SC | 1 byte | ping and its echo |
| 09 | SC to MD | 1 | normal start: MD starts its application |
| 00 | SC to MD | 1 | update wanted |
| 01 | MD to SC | 1 | no: card, FAT12 or one of the files missing |
| 02 | MD to SC | 1 | yes: both files found |
| 03 | SC to MD | 1 | start of transfer |
| 04 | SC to MD | 5 | request block, 32-bit index, low byte first |
| 03 | MD to SC | 5 + n | block index and n data bytes (512, fewer in the last block) |
| 05 | MD to SC | 1 | end of file |
| 06 | MD to SC | 1 | MD is writing its flash; SC ignores it |
| 07 | MD to SC | 1 | MD flash written |
| 08 | MD to SC | 1 | MD failed. Only understood while SC waits for the result, **not during the transfer** |

### Update sequence

Run with both real boot loaders connected to each other; only MD's card driver was replaced [emu].

| Step | SC | MD (md_boot) | Lamps |
|---|---|---|---|
| 1 | CUE PADS 1-4 held at power-on | waits for 0A, 5 s (0010036c) | CUE PAD 1 on |
| 2 | sends 0A, up to 10 times, 2 s each | echoes 0A | CUE PAD 2 on |
| 3 | sends 00, waits up to 8 s | resets the card interface (2.1 s), looks for DZ12MD.SLD or .DAT and DZ12SC.SLD or .DAT, answers 02 or 01 (001003f4) | CUE PAD 3 on |
| 4 | clears SDRAM, sends 03, then 04 for every block; 2 s time-out per request, at most 6596 requests | sends blocks, then 05 (001005d8) | START on while waiting, END on when a block arrives; CUE PAD 4 on at the end |
| 5 | unpacks a .SLD file, erases and programs | loads DZ12MD, erases and programs itself, sends 06 while working (00004fd0) | START toggles per sector, END every 16 KiB |
| 6 | SC flash done | | SAMPLE PADS 1 and 2 on |
| 7 | waits for 07 or 08 without limit | sends 07 or 08 (000053b4) | START blinks 1 s / 1 s, then SAMPLE PADS 3 and 4 on |
| 8 | endless loop; switch the unit off | endless loop | |

The limit of 6596 requests is 4096 blocks (2 MiB) + 2500 repeats. DZ12SC.DAT v2.3 needs 3082 requests. A lost block is asked for again after 2 s. If an answer comes later than that, every following block is transferred twice, which works but uses up requests [emu].

### Error display

The last lamp blinks, 1 s on and 1 s off, until power-off. The lamps before it stay on.

| Blinking | Meaning |
|---|---|
| CUE PAD 1 | normal start, MD does not answer |
| CUE PAD 2 | update, MD does not answer |
| CUE PAD 3 | MD refused (01), did not reply within 8 s, or had already left its boot loader |
| CUE PAD 4 | transfer failed, **or** unpacked file larger than 2 MiB, **or** unknown flash chip |
| START, with SAMPLE PADS 1 and 2 on | SC is done, MD has not reported yet |
| nothing, SAMPLE PADS 3 and 4 dark | MD reported failure (08) |

**All eight pads lit does not prove that the firmware is good.** Card read errors are ignored on the MD side (md_boot 00002da0 drops the result of 000025d8). With the card failing in the middle of the SC file, MD sent the last good sector again and again, SC and MD both flashed the damaged data, and all lamps came on as for a success [emu]. The boot loaders survive this, so the update can be repeated.

## File format and size rules

* If the file starts with `SLIDE`, it is unpacked (LZSS, `sld_unpack` 000015e0): byte 5 = `4` or `8`, bytes 6-7 ignored, bytes 8-10 unpacked size (high byte first), stream from byte 11. Type 4: 4096-byte window, matches of 3-18 bytes. Type 8: 8192-byte window, 3-10 bytes. The repository's `sldtool.py` produces both and the loader unpacks them correctly [emu].
* Any other content is taken as a raw image.
* The size after unpacking decides what is written (00001dd0-00001e44):

| Size | Written | From |
|---|---|---|
| 0 | nothing, reported as success [emu] | |
| 1 - 10000h | **boot area**, from 00100000 | file offset 0 |
| 10001h - 200000h | application, from 00110000 | file offset 10000h; **the first 64 KiB of the file are ignored** |
| above 200000h | nothing, error | |

So a normal update never touches the boot loader, although DZ12SC.DAT contains one. A unit keeps the loader it was shipped with (inferred), which may differ from the one described here.

## Flash driver

16-bit AMD command set at 00100000, byte addresses AAAA/5554. Known chips (`flash_device_table` 0000293c):

| Manufacturer / device | Name in table | Layout |
|---|---|---|
| 0004 / 22C4 | MBM29LV160T | 31 x 64K, 32K, 8K, 8K, 16K |
| 0004 / 2249 | MBM29LV160B | 16K, 8K, 8K, 32K, 31 x 64K |
| 00C2 / 2249 | MX29LV160B | as MBM29LV160B |

An MX29LV160**T** (00C2 / 22C4) is not in the table and is refused [emu].

Sectors erased, by unpacked file size [emu, all rows]. Offsets are relative to 00100000:

| Size | Bottom-boot chip | Top-boot chip |
|---|---|---|
| 1 - 4000h | 00000-03FFF | 00000-0FFFF |
| 4001h - 6000h | 00000-05FFF | 00000-0FFFF |
| 6001h - 8000h | 00000-07FFF | 00000-0FFFF |
| 8001h - 10000h | 00000-0FFFF | 00000-0FFFF |
| 10001h - 1F0000h | 64K sectors from 10000 up to the one holding the last byte | same |
| 1F0001h - 200000h | 10000-1FFFFF | 10000 up to the small sector holding the last byte |

**DZ12SC.DAT v2.3** (1811E0h bytes): erases 24 sectors, flash 00110000-0028FFFF, and programs 755,227 halfwords (FFFF is skipped). After the run the flash matched the file; the boot area and everything from 00290000 up were unchanged [emu].

* All sectors are erased first, then programming runs upwards from the lowest address.
* Nothing is read back. "Success" only means that the chip was recognised and the size fitted.
* The ready check (000016c8) compares two reads and has no time limit: a sector that never finishes hangs the loader.
* An odd size programs one extra byte.

## Power failure or card removal during an update

| Moment | Result |
|---|---|
| before CUE PAD 4 lights | nothing has been erased on either side; harmless |
| after that, files larger than 64 KiB | application incomplete, **boot loader intact**. The unit looks dead on a normal start, because the loader jumps to 00110000 without any check. Holding CUE PADS 1-4 at power-on with the card inserted repeats the update from the beginning. Simulated: power cut after 20,000 halfwords, normal start jumps into the broken application, second update succeeds [emu] |
| after that, SC file of 64 KiB or less | the boot loader itself is erased. The next power-on fails at once [emu]; recovery needs a programmer or JTAG |
| one processor finished, the other not | mixed versions; no code compares them. Repeat the update |
| card pulled out or unreadable during the transfer | damaged firmware on both sides, reported as success (see above). Repeat the update |

The repeat works because everything the update needs is in the two boot loaders and the UI processor, none of which a normal update rewrites. MD's loader has the same structure and size rule (md_boot 00005288), with an upper limit of 1F0000h.

**The two sides can end up with different versions without a power failure.** md_boot 00005288 ignores the result of its transfer routine 001005d8. If SC never starts the transfer, MD gives up waiting for 03 and rewrites its own flash anyway. Simulated with a card that takes 7 s to initialise: SC stopped with CUE PAD 3 blinking, MD installed its new firmware [emu]. If SC stops in the middle of the transfer, MD repeats the last block for ever and leaves its flash alone.

## Factory loader (DZ12SCFL.DAT)

`boot_factory_strap` (00001fdc) reads GIO4 and GIO5 (30588 bits 4, 5); either one low selects this path. GIO4 is "process inspection setup" and GIO5 a signal from MD [SM]. md_boot has the same test and loads DZ12MDFL.DAT, but from the normal card slot (0000541c).

**Device:** an MMC or SD card in SPI mode on SC's own card pins. The service manual lists them as "SD card ... (for test)": SD_DATA0-3, SD_CLK, SD_CMD, GIO21 = card inserted when low, GIO20 = write protect. The front slot is wired to MD, so this needs a card on SC's test pins. Whether a socket is fitted cannot be seen from the code.

Steps [emu, with a synthetic card image]:

1. `sdram_init`, `mmc_host_init` (card clock source 4.5 MHz), 100 ms pause
2. Card detect. No card: the normal start continues, a fraction of a second later than usual
3. CMD0, then CMD1 up to 100 times, 6 ms apart. No ACMD41, so only cards that accept CMD1 in SPI mode work
4. Partition table, boot sector, first FAT, root directory
5. `DZ12SCFL.DAT` to 00900000, then `swi 5`: jump to its first word, in SVC mode with IRQ off, SDRAM ready

If anything fails the loader continues with the normal start. The program is not checked, only its length. All this happens before SC talks to the UI processor or to MD.

### Card format limits

The same FAT code is in md_boot (000026f0), so these limits also apply to the **normal update card**:

* a partition table is required; only the first entry is used
* the text `FAT12   ` at offset 36h of the boot sector, **followed by a zero byte** at 3Eh. Cards whose boot sector has boot code at 3Eh are rejected
* 512-byte sectors, 2 FATs, at most 512 root entries, 1 reserved sector (assumed)
* file in the root directory, not in one of the last 16 entries

This probably explains the service manual's rules "64 MB or less" and "format the card in this unit".

### Command words (30A98) and errors

| Word | Command |
|---|---|
| C280 | CMD0 with 80 start clocks |
| 8281 | CMD1 |
| A291 / A211 | CMD17 read block, polled / DMA |
| AA98 / AA18 | CMD24 write block, polled / DMA (never used) |

Driver errors: -2 status bit 8, -3 response CRC, -4 read CRC, -5 write CRC, -6 time-out, -7 read time-out, -8 card not in idle state, -9 write protected. `mmc_request` (001003dc) returns them translated by `mmc_error_map`, plus 07 bad command, 2F protected, 30 no card, FB busy. Each sector is tried 4 times, each wait is limited to 5 s.

## Bugs and dead code

| Where | What |
|---|---|
| 001021e8 | root directory is read one sector too early: the last 16 of 512 entries are never seen. An entry at 495 is found, at 496 not [emu] |
| 00100cbc | the retry limit is an uninitialised stack word; it always holds C280h left by the previous call. After 100 failed CMD1 the function still reports success [emu] |
| 00101e94 callers | sector read errors are ignored everywhere in the FAT code |
| 000015e0 | `SLIDE` with a type other than 4 or 8 returns stack garbage as the size (00B00000 here, so it ends as "too large") [emu] |
| 00001dcc | the unpack result is ignored. A type 4 or 8 file with size field 0 is flashed **as it is**; if it is 64 KiB or smaller it overwrites the boot loader [emu] |
| 000010c8, 00001354 | the input length is not checked; a truncated .SLD is unpacked with garbage and flashed |
| 00000594 | the announced packet length is not checked against the 2056-byte buffer; a data byte without header after a packet reports the old packet again [emu] |
| 000000ac | clearing the FIFO after a receive error writes 8000 to RFCR, which also resets the trigger level from 16 bytes to 1 (register layout as on the DM270) |
| 000007b4 | a byte is silently dropped if the transmit FIFO stays full |

Never called: 0000042c, 00000470, 00000fd0, 00101f24, 001028a0, 001029dc and the write commands of `mmc_request`. The copies of the UART1 registers at 000069ec-000069f4 are written on receive errors and never read. The loader does not use the watchdog.

0000270c is listed as a function by Ghidra but is the sector map of the top-boot chip.

## Consequences for modified firmware

* A changed image can be flashed as it is; there is nothing to recalculate.
* The file must be larger than 64 KiB. Its first 64 KiB are not written but must be present. **Never put a DZ12SC file of 64 KiB or less on an update card** unless replacing the boot loader is the intention.
* **A truncated DZ12SC.DAT is dangerous.** Below 64 KiB it is taken for a boot loader image. Cut shorter than the loader's 6006h bytes it normally destroys the loader, and the lamps still report success [emu]. Check the file size on the card before an update.
* Both DZ12MD and DZ12SC must be on the card, even if only one changed. A .SLD file is preferred over a .DAT file of the same name.
* The application starts at file offset 10000h (00110000) and must set up SDRAM itself.
* 448 KiB of SC flash (00290000-002FFFFF) lie outside the sectors used by v2.3. The loader erases them only if a larger file needs them.

## How this was checked

The experiments ran the original code from the reset vector with models of timer, interrupt controller, UARTs, flash chip, MMC host, UI processor and MD.

| Script | Covers |
|---|---|
| `sc_boot_emu.py` | board model used by the others |
| `t_normal.py`, `t_handover.py` | normal start, register state at the jump |
| `t_fail.py`, `t_late_ui.py`, `t_late_ui2.py`, `t_mdapp_ping.py` | missing or late UI and MD, refused update, MD application answering the ping |
| `t_update.py` | full update with the real DZ12SC.DAT |
| `t_pair.py`, `t_mismatch.py` | md_boot and sc_boot connected to each other; slow card |
| `t_sizes.py`, `t_sld.py`, `t_truncated.py` | size rules, all flash chips, compressed, damaged and truncated files |
| `t_power.py`, `t_retry.py`, `t_cardout.py` | power failure, lost and late blocks, MD failure, card failing during the transfer |
| `t_jig.py`, `t_jig2.py` | factory card |
| `t_swi.py`, `t_misc.py`, `t_misc2.py` | SWI table, packet format, parsers, error tables |

The models do not cover real erase and programming times, electrical behaviour, or the UI processor's own firmware. Real updates take about 2 minutes [SM]; the transfer alone is about 80-90 s in the emulator.

## Open questions

1. What DZ12SCFL.DAT is. The name and the path suggest a factory flash or test program; no copy is known.
2. How the factory jig pulls GIO4 or GIO5 low, and whether SC's test card pins reach a connector.
3. Write-protect polarity on GIO20: the code treats high as protected, the service manual says low. It does not matter here, because the loader never writes.
4. Exact names of bits 3-5 of 30A80, bit 7 of 30A98 and bit 8 of 30A84 on the DSC25. The descriptions come from how the code uses them and from the DM320.
5. Registers 30886, 30892, 30898-3089C and 30940-30948 are written with fixed values of unknown meaning.
6. How long the UI processor needs to start on real hardware, i.e. how much of MD's 5 s window is left for an update request.
7. Whether units in the field have the same boot loader as the one inside DZ12SC.DAT v2.3.
