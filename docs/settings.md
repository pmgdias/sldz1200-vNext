# Settings and cue points

What SC remembers, where it keeps it, and how its program handles settings internally. **[run]** = tried with the original code and a simulated memory chip. All numbers are hexadecimal except sizes and counts.

## In short

* SC keeps cue points, loops and effect settings of the last **50 media** in an 8 KB memory chip (EEPROM, IC16).
* A medium is recognised only by its type and one number. For a card it is made of the number of tracks and the total playing time; for a disc, like the CDDB number, of the start times of the tracks, the length and the number of
  tracks. Two media with the same number share their cue points. **[run]**
* Merely inserting a medium uses one of the 50 places. The one unused for the longest time is given up. **[run]**
* If the card holds panel data for the medium ([`.PNL`](files-on-card.md#panel-data-pnl)), they win over the data in the unit.
* SAMPLE PADS 1 and 4 while switching on erase everything.

## The memory chip

| Address | Size | Contents |
|---|---|---|
| 0000 | 4 | used only by tests |
| 0004 | 2 | version of the layout: 2 |
| 0006 | 2 | 1 = saved at least once |
| 0008 | 50 | order of use: 0 = last used ... 49 = longest ago, FF = never |
| 003A | 50 x 6 | medium: 16 bits with type and switches, 32-bit number |
| 0166 | 50 x 156 | points of the medium |
| 1FF0 | 16 | contrast, display angle, auto cue, unused; 32 bits each |

The switches: bits 13-15 medium (0 audio CD, 1 card, 2 MP3 disc, 7 = place is free), 10-12 effect, 7-9 vinyl simulator, 4-6 auto cue level, 3 effect on, 2 simulator on, 1 instant change, 0 auto cue.

The points: loop in (10 bytes), loop out (6), cue pads 1 to 4 (10 each), cue bank 1 to 10 (10 each). A point is album (12 bits), track (12 bits) and position in 1/75 s (24 bits, FFFFFF = not set), high byte first, then for MP3
discs a place in the file as 32 bits, low byte first: that of the MP3 frame 20/75 s before the point.

There is no checksum and **no firmware version**, only the version of the layout. Older layouts (0 and 1) are converted once; a higher number than 2 counts as empty. Changes are written within the same pass of the main
loop, not when the unit is switched off.

## Properties

Everything the user can change is a numbered property. Writing one informs the panel, the player, the storage and the open screen.

| Function | Address in `sc_app` | |
|---|---|---|
| `prop_get(id)` | `00919da4` | value, FFFFFFFF for an unknown number |
| `prop_set(id, value)` | `00919e8c` | bits 24-31 of `id`: who writes; bits 16-23: 0 = inform if changed, 1 = never, 2 = always |

Only the main task may use them. Numbers of general interest:

| Number | Meaning | Number | Meaning |
|---|---|---|---|
| 00 | 1 = play | 13 | rear switch, 1 = CD PLAYER |
| 02, 03 | type and number of the medium | 1C | instant change |
| 04, 05, 06 | album, track, position | 1D, 1E | auto cue, level |
| 08, 09 | tempo in 0.01 % (10000 = normal), RESET | 1F, 20 | vinyl simulator, type |
| 0B, 0C | tempo range, PITCH LOCK | 21, 22 | effect, type |
| 0D, 0E | contrast, display angle | 23 to 29 | loop: running, in, out |
| 10, 11 | FREE WHEEL, reverse | 2B to 36 | cue pads |
| 12 | PLAY SELECT, 1 = SD | 38 to 55 | cue bank |

Numbers from 1000 are keys, 2000 lamps, 3000 screens and timers, 4000 switches and events.

## Defects of the original

All but the first one also exist with the [modified firmware](modifying.md).

* **An old panel file on the card hides newer cue points.** `DZOWNPNL.PNL` has the same name for every content of a card. After the music on the card has been changed on a PC, the number in the file no longer fits. SC then uses
  neither the file nor the data in the unit. Remedy: delete the panel data on the card or save them again. **[run]** Corrected in the modified firmware from version 1.1.006 on: MD then answers that there is no such file.
* MP3 discs of equal length share their cue points, because such a disc has only one track in its table of contents. **[run]**
* A change in the last moment before a medium is removed can be lost. **[run]**
