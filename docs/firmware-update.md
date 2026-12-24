# Firmware update: files, procedure, recovery

How `DZ12MD.DAT` and `DZ12SC.DAT` get from an SD card into flash, what the boot loaders check, and what can go wrong.
Statements marked **[run]** were observed by executing the original boot loaders in an emulator
([`simulate_update.py`](../analysis/scripts/simulate_update.py) and the smaller tests it grew from);
**[code]** comes from reading the decompiled code; **[manual]** from the service manual AD0404041C0.

## In short

* The update files are plain flash images. There is **no checksum, signature or version check**. **[code]**
* Each processor flashes itself. MD reads both files from the SD card and streams SC's file over the serial link. **[run]**
* The first 64 KiB of a file, which hold a copy of the boot loader, are **ignored** as long as the file is larger than 64 KiB. The
  boot loader in flash is not touched, so a failed or bad update can be repeated. **[run]**
* **Danger:** a file of 65,536 bytes or less is written over the boot loader instead. A truncated file can therefore leave the unit
  unable to start or to be updated. **[run]**

## Doing an update

From the service manual, with the reasons found in the code:

1. Use an SD card of 64 MB or less, formatted in the unit. See [Which cards work](#which-cards-work).
2. Copy `DZ12MD.DAT` and `DZ12SC.DAT` to the root directory. Both must be present, with these names.
3. Switch on while holding CUE PADS 1, 2, 3 and 4. All four are needed; with three the unit starts normally. **[run]**
4. Do not switch off until all pads are lit. The simulated v2.3 update takes 104 seconds; the manual says about two minutes.
5. Switch off and on again. The boot loader waits; it does not restart by itself. **[run]**

### Which cards work

The boot loader has its own small FAT reader, separate from the one the player uses, and it is strict. Its mount routine was run on a range of
card layouts ([`emu_card.py`](../analysis/scripts/emu_card.py)): **[run]**

| Card format | Result |
|---|---|
| FAT12, formatted by the unit or to the SD standard | accepted |
| FAT12, formatted by Windows | **rejected** |
| FAT16 or FAT32 | **rejected** |
| more than 512 root entries, or one FAT copy | rejected |

SD cards above 64 MB are normally formatted as FAT16, which explains the size limit in the manual. Windows writes boot code right after the
`FAT12` label in the boot sector; the loader compares the label as a zero-terminated string, so the extra bytes make it fail. That explains why
the manual insists on formatting in the unit.

If no small card is available, a larger one can be prepared with a volume the loader accepts:

```sh
cd analysis/scripts
python make_card_image.py card.img --mb 64
python simulate_update.py --card card.img      # expect PASS after 1-2 minutes
```

Write `card.img` to the card with a raw image writer such as balenaEtcher or Win32 Disk Imager (this erases the card). Copying the image file onto the card is not enough. On a real turntable this worked with a card of
128 MB that had been refused before: CUE PADS 1 and 2 lit, CUE PAD 3 flashing. SDHC and SDXC cards (above 2 GB) postdate this unit and
should not be expected to work. `--card` also accepts a dump of a real card, to find out why it is refused.

### What the pads mean

| Lights | Panel notes | Meaning |
|---|---|---|
| CUE 1 | `35` | update mode entered |
| CUE 2 | `3D` | MD answered |
| CUE 3 | `45` | MD found both files on the card |
| CUE 4 | `4D` | SC received its complete file |
| SAMPLE 1, 2 | `36`, `3E` | SC flash written and accepted |
| SAMPLE 3, 4 | `46`, `4E` | MD flash written |

A pad that **keeps flashing** marks the step that failed. CUE 3 flashing means the card or the files could not be read, usually because of the
card format. SC has not erased anything at that point, and normally MD has not either. **[run]** But if the card takes longer than about 6 seconds to answer, SC gives up while MD still finds the files and writes its own
flash. So wait two minutes before switching off. **[run]** Owners have reported flashing with a 512 MB card
([source](sources.md)).

## The two files

| | `DZ12MD.DAT` | `DZ12SC.DAT` |
|---|---|---|
| Size | 452,656 | 1,577,440 |
| SHA-256 | `44d39b54...e51c66f` | `6a98b20c...81212ebb` |
| Processor | MD, the "Media" DSC25 (IC34) | SC, the "Scratch" DSC25 (IC14) |
| Flash chip | IC38 | IC23 |
| Loaded at | flash `0x00100000` | flash `0x00100000` |

These are the files of the public v2.3 update.

A file is an image of the flash chip from its first byte:

| Offset | Contents | Written by an update? |
|---|---|---|
| `0x00000-0x0FFFF` | boot loader, padded with `0xFF` | no (yes if the file is 64 KiB or smaller) |
| `0x10000-end` | application | yes |

Whole sectors are erased: `0x10000-0x6FFFF` (6 sectors) for MD and `0x10000-0x18FFFF` (24 sectors) for SC with the v2.3 files. **[run]**

Limits: MD accepts up to 2,031,616 bytes (`0x1F0000`), SC up to 2,097,152 (`0x200000`). **[code]**

### Compressed `.SLD` variant

The boot loaders look for `DZ12MD.SLD` and `DZ12SC.SLD` first and use them in place of the `.DAT` files. None are known to have been
released. If a file (whatever its name) starts with `SLIDE`, it is expanded before flashing:

| Offset | Size | Contents |
|---|---|---|
| 0 | 5 | `SLIDE` |
| 5 | 1 | `4` or `8`: variant |
| 6 | 2 | not read |
| 8 | 3 | uncompressed size, big-endian |
| 11 | | LZSS data |

Both variants are classic LZSS: a flag byte (least significant bit first, 1 = literal), then literals or two-byte matches into a
zero-filled ring buffer.

| | Ring | Write position starts at | Match position | Match length |
|---|---|---|---|---|
| `SLIDE4` | 4096 | `0xFEE` | `b0 \| (b1 & 0xF0) << 4` | `(b1 & 0x0F) + 3` |
| `SLIDE8` | 8192 | `0x1FF6` | `b0 \| (b1 & 0xF8) << 5` | `(b1 & 0x07) + 3` |

[`sldtool.py`](../analysis/scripts/sldtool.py) packs and unpacks them; the firmware's own decoder reproduces its output exactly.
Compressed, the v2.3 files shrink to about half (MD) and under a third (SC), and the simulated update drops to 53 seconds. **[run]**

## What happens inside

At every power-on SC asks the panel processor which buttons are held, then talks to MD. All messages use the link described in
[protocols](protocols.md). The boot protocol has one-byte codes:

| Code | From | Meaning |
|---|---|---|
| `0A` | SC, answered by MD | hello; SC retries up to 10 times, one second apart |
| `09` | SC | normal start: both sides start their application |
| `00` | SC | update: power up the SD card and look for the files |
| `02` / `01` | MD | files found / not found |
| `03` | SC | begin |
| `04` + block (32-bit) | SC | send block *n* |
| `03` + block (32-bit) + up to 512 bytes | MD | the block |
| `05` / `08` | MD | end of file / read error |
| `06` + note + state | MD | progress light |
| `07` / `08` | MD | MD flash written / failed |

SC repeats a block request that is not answered within a second. Block numbers are checked; block contents are not. The whole file is
collected in SDRAM, expanded if necessary, and only then is flash erased. MD does the same with its own file after serving SC.

### Flash programming

Three chips are supported, recognised by their ID codes:

| Chip | Manufacturer / device ID | Boot sectors |
|---|---|---|
| MBM29LV160T | `04` / `22C4` | at the top |
| MBM29LV160B | `04` / `2249` | at the bottom |
| MX29LV160B | `C2` / `2249` | at the bottom |

Words equal to `0xFFFF` are skipped. The routine returns the number of bytes written; it does not read the flash back afterwards.

**Eight lit pads do not prove that the firmware is good.** Read errors of the card are ignored: the loader uses the previous sector again, flashes the result and reports success. **[run]** If the unit behaves strangely after
an update, repeat it with a freshly written card.

## Recovery

| Situation | Can the update be repeated? |
|---|---|
| Card missing or refused, or files missing | Yes. |
| Power lost while the application is being written | Yes. The boot loader is intact on both sides; hold CUE PADS 1-4 again. |
| A modified application crashes | Yes, for the same reason: the update check runs before the application. |
| File of 64 KiB or less was used | Not if it was interrupted or did not contain a working boot loader. The flash chip must then be programmed another way. |

This follows from the code and the emulated flash operations. On hardware, only a complete update has been tried. [Going back to the original firmware](rollback.md) describes the way back step by step.

MD's last 64 KB of flash (`002f0000-002fffff`) hold keys that belong to the individual unit. They are not in the update files, and the updater cannot reach them.

## Trying modified files

Because nothing is checked, any image of the right shape is accepted. Before using one on the turntable:

```sh
cd analysis/scripts
python simulate_update.py --md my/DZ12MD.DAT --sc my/DZ12SC.DAT
```

This runs both original boot loaders against each other with your files, shows the conversation and the lights, and compares the
resulting flash contents with the files. It fails when the boot loader would be touched. It cannot tell whether the new application works.

Practical rules:

* Keep the file larger than 64 KiB and the application at offset `0x10000`.
* Leave the first 64 KiB as they are. They are not flashed, but a wrong start is one mistake less.
* Change one processor at a time, using the original file for the other. Both files must be on the card.
* Finished changes with their own build script and tests are in [`mod/`](../mod/README.md); see [Changing the firmware](modifying.md).
