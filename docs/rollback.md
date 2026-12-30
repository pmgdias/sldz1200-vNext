# Going back to the original firmware

How to return from a modified firmware to Panasonic's v2.3, why this works even after a failed experiment, and the few things that could make it
impossible.

**[run]** marks what was tried with the original boot loaders in the [update simulator](../analysis/scripts/simulate_update.py). On a real turntable, updates to all versions from 1.0 to 1.1.003 have been done, but not yet the way back.

## In short

* Going back is an ordinary update with the two original files. It needs only the boot loaders, not a working firmware. **[run]**
* An update never writes the boot loaders, so a modified firmware that crashes, or a power cut in the middle, can be repaired with a second update. **[run]**
* The changes described in [Changing the firmware](modifying.md) are in the MD program, apart from the version on SC's start-up screen. SC's settings memory and the panel processor keep what they have.
* Two areas cannot be restored from the update files: the boot loaders, and the last 64 KB of MD's flash with this unit's own SD-Audio keys. Files made with
  `mod/build.py` do not reach either of them.

## Do this before the first modified update

1. **Keep the original files.** `mod/build.py` puts a copy into `mod/out/stock/`. Their SHA-256 sums:

   | File | Size | SHA-256 |
   |---|---|---|
   | `DZ12MD.DAT` | 452,656 | `44d39b542f57cdc263719b449199e9440989a6e1369e457af753bd625e51c66f` |
   | `DZ12SC.DAT` | 1,577,440 | `6a98b20ceb58ea24aae40bf35c5bcd7cd2979e13601941e7c40c293881212ebb` |

2. **Prepare the update card.** The boot loader is strict. Use a card of 64 MB or less that was formatted in the unit, or write `mod/out/stock/update-card.img` to a card from 128 MB to 2 GB with a raw image writer; this erases the card, or [whatever drive is selected](firmware-update.md#cards-from-128-mb-to-2-gb).
   Larger cards that are formatted in the usual way are refused. See [which cards work](firmware-update.md#which-cards-work).
   If the image is not there, make it again from the two files in `firmware/`: `python make_card_image.py card.img --mb 64` in `analysis/scripts`.
3. **Install the original v2.3 files once, with this card.** It changes nothing on a unit that already has v2.3, and it proves that your card, the pads and the
   procedure work, before anything depends on them. If your unit still has an older version, this step is the point of no return to it: only v2.3 is publicly
   available.

## Going back, step by step

1. Take any SDHC or SDXC card out of the unit, and keep such cards out from now on. With one in the slot, the original firmware hangs at power-up; discs do not play
   either, whatever PLAY SELECT is set to. Taking the card out ends it. **[run]**
2. Copy both files from `mod/out/stock/` to the root folder of a card that the updater has accepted before, or write `mod/out/stock/update-card.img` to the card, which [erases it](firmware-update.md#cards-from-128-mb-to-2-gb).
   [Compare the copies](firmware-update.md#doing-an-update) with the originals; the updater does not check them.
3. With the unit switched off, insert the card. Hold CUE PADS 1, 2, 3 and 4 and switch on.
4. Wait until all four cue pads **and** all four sample pads are lit, about two minutes. Then switch off, take the card out and switch on.

If a pad keeps flashing instead, see [what the pads mean](firmware-update.md#what-the-pads-mean).

To find out which firmware is installed, look at the display when the unit is switched on: from version 1.1 on, the modified firmware shows [its version](modifying.md#which-firmware-is-running) below DZ1200. The original and version 1.0 show nothing
there. To tell these two apart: only version 1.0 plays MP3 files from a card of up to 2 GB.

## What an update writes

| Flash of MD (IC38) | Contents | Written by an update |
|---|---|---|
| `00100000-0010FFFF` | boot loader | never, as long as the file is larger than 64 KB |
| `00110000-0016FFFF` | application | always, erased completely first |
| `00170000-` | empty in the original; new code goes here | only by a file that is long enough |
| `002F0000-002FFFFF` | **keys of this unit for SD-Audio**, written once in the factory | never: MD refuses files above 1F0000 bytes |

| Flash of SC (IC23) | Contents | Written by an update |
|---|---|---|
| `00100000-0010FFFF` | boot loader | never, as long as the file is larger than 64 KB |
| `00110000-0028FFFF` | application | always |
| the rest | empty | no |

After going back, about 22 KB of new code remain in MD's flash behind the original program. Nothing refers to them any more, and the next longer file erases them. In SC's flash nothing remains. **[run]**

### Settings and cards

| Data | After going back |
|---|---|
| [Settings and cue points](settings.md) (EEPROM on SC) | kept: the new code does not touch them. But SC remembers only the last 50 media, and each new content of an MP3 card takes one of these places. Cue points of a disc that has not been used for a long time can drop out |
| Sample pads and panel data on cards | unchanged: names and [formats](files-on-card.md) are the same |
| Cue points of cards with plain MP3 files | stay stored but are not used, because the original firmware does not recognise such a card |
| The cards themselves | unchanged: the new code contains no command that writes to a card |

## When something goes wrong

| Situation | Way out |
|---|---|
| Unit does not start, display stays dark, controls do not react | Repeat the update with the original files. The question "update or normal start?" is asked before either program runs. **[run]** |
| Power failed during an update, in either direction | Same. **[run]** |
| All pads lit, but the unit behaves strangely | Same, with a freshly written card. The updater ignores read errors of the card and still reports success. **[run]** |
| Cue pad 3 flashes | The card was not accepted or a file is missing. Normally nothing was changed, but **wait two minutes before switching off**: if the card is only very slow (more than about 6 seconds), MD may be writing its own part after all. **[run]** Then write `update-card.img` to the card and repeat; another card with the usual format would be refused as well. |
| Both the program and the update mode are dead | The boot loader is damaged. IC38 or IC23 must be programmed directly, for example with a flash programmer. The first 64 KB of the update files contain a boot loader. For MD, save the last 64 KB of the chip first. |

## Never do this

* **Never install a file of 65,536 bytes or less.** It is written over the boot loader. A file that was cut short while copying can have this effect.
* **Never run SD KEY WRITE in the service menu.** This factory function overwrites the 64 KB with the SD-Audio keys if it finds a suitable file on the card. No update
  brings them back.
* **Never switch off while the pads are still changing.** It can be repaired, but there is no reason to rely on it.

## How this was checked

[`rollback_test.py`](../analysis/scripts/rollback_test.py) starts from the original flash contents, does something to them with the original boot loaders, installs the
original files again and compares the result byte by byte. Where the power fails, a sector is left half erased or a word half written. All nine cases passed with the complete files, including the
modified files from `mod/`: **[run]**

| Case | Application afterwards | Boot loaders |
|---|---|---|
| complete modified update | original | untouched |
| power failure during the modified update: while MD is erased, while MD is written, while SC is written | original | untouched |
| power failure at the same moments on the way back | original | untouched |
| application area blank | original | untouched |
| application area filled with random data | original | untouched |

```sh
cd analysis/scripts
python rollback_test.py --md ../../mod/out/DZ12MD.DAT --sc ../../mod/out/DZ12SC.DAT --full      # one to two minutes
```

What the simulator cannot show: worn-out or faulty flash chips, bad contacts at the card slot, and units whose boot loader differs from the one in the update files.
Step 3 of the preparations above covers the last two.
