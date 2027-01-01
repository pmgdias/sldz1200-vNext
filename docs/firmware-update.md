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

1. Use an SD card of 64 MB or less, formatted in the unit, or prepare a [larger one](#cards-from-128-mb-to-2-gb). See [Which cards work](#which-cards-work).
2. Copy `DZ12MD.DAT` and `DZ12SC.DAT` to the root directory. Both must be present, with these names. Take the card out of the PC, put it in again and compare size and checksum of both copies with the originals; for the modified firmware they are in
   `version.txt`. On Windows, `certutil -hashfile E:\DZ12MD.DAT SHA256` prints the checksum. A file that was cut off while copying can destroy the boot loader, see [above](#in-short).
3. Switch on while holding CUE PADS 1, 2, 3 and 4. All four are needed; with three the unit starts normally. **[run]**
4. Do not switch off until all pads are lit. The simulated v2.3 update takes 104 seconds; the manual says about two minutes.
5. Switch off, take the card out and switch on again. The boot loader waits; it does not restart by itself. **[run]** From version 1.1 on, the modified firmware shows [its version](modifying.md#which-firmware-is-running) below DZ1200.

### Which cards work

The boot loader has its own small FAT reader, separate from the one the player uses, and it is strict. Its mount routine was run on a range of
card layouts ([`emu_card.py`](../analysis/scripts/emu_card.py)): **[run]**

| Card format | Result |
|---|---|
| FAT12, formatted by the unit or to the SD standard | accepted |
| FAT12, formatted by Windows | **rejected** |
| FAT16 or FAT32, that is every usual format of a card above 64 MB | **rejected** |
| more than 512 root entries, or one FAT copy | rejected |

SD cards above 64 MB are normally formatted as FAT16, which explains the size limit in the manual. Windows writes boot code right after the
`FAT12` label in the boot sector; the loader compares the label as a zero-terminated string, so the extra bytes make it fail. That explains why
the manual insists on formatting in the unit.

The unit itself also formats a card above 64 MB as FAT16, so SD FORMAT does not help. On a real turntable, a card of 128 MB was refused: CUE PADS 1 and 2 lit, CUE PAD 3 flashing.

### Cards from 128 MB to 2 GB

A larger card can be prepared with a small volume that the loader accepts. `mod/build.py` makes a card image with such a volume for every version: `update-card.img` lies beside the modified files, and beside the original ones in `stock/`.
From the first version after 1.1.013 on, a card written with the image of the modified files is called `DZ1200_` and the version, for example `DZ1200_1114` for 1.1.014: a card's name has room for 11 characters and no dots. The image in `stock/` has no name.
The name does not change when only the two `.DAT` files are replaced later.

Write it to the card with a raw image writer such as balenaEtcher or Win32 Disk Imager. Copying the image file onto the card is not enough. **The program overwrites whatever drive is selected.** First take all other cards and USB drives out of the PC, and
check the size that the program shows: about 120 MB for a card of 128 MB.

Afterwards the card must not be formatted, neither on a PC nor in the unit. Files can be added and replaced as usual, so the next version needs no image writer, only the two `.DAT` files copied to the card. **[run]** To use the full size of the card again,
format it with the [SD Memory Card Formatter](https://www.sdcard.org/downloads/formatter/).

For other files, [`make_card_image.py`](../analysis/scripts/make_card_image.py) makes the image. Without `--md` and `--sc` it takes the original files:

```sh
cd analysis/scripts
python make_card_image.py card.img --mb 64 --md my/DZ12MD.DAT --sc my/DZ12SC.DAT
python simulate_update.py --card card.img --card-mb 128 --md my/DZ12MD.DAT --sc my/DZ12SC.DAT      # expect PASS after a minute
```

With `--card-mb`, the loader's own card driver runs as well, against a model of the SD controller and of the card. It accepted this image on cards of 128 MB and 2 GB, and all files arrived complete. **[run]** On a real turntable the update worked after this
image had been provided for the card of 128 MB that had been refused before.
SDHC and SDXC cards (above 2 GB) do not work: the loader cannot start them. **[run]** `--card` also accepts a dump of a real card, to find out why it is refused.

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
* When you try something new, change one processor at a time and use the original file for the other. Both files must be on the card. The versions in `mod/` belong together from 1.1 on: always install both of their files.
* Finished changes with their own build script and tests are in [`mod/`](../mod/README.md); see [Changing the firmware](modifying.md).
