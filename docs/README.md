# SL-DZ1200 firmware documentation

What is known about the v2.3 firmware of the Technics SL-DZ1200, found by analysing the two public update files. Panasonic's own documentation of the firmware is not available. Nothing here was measured on a real
unit unless a page says so.

## Changing the firmware

| Page | Contents |
|---|---|
| [Changing the firmware](modifying.md) | 320 kbps, plain MP3 files from the SD card, large cards: what exists, how it works, how to build, test and try it |
| [Going back to the original firmware](rollback.md) | how to return to v2.3 at any time, and what must never be done. **Read this first** |
| [Firmware update](firmware-update.md) | the update procedure from the inside: files, cards, pads, flash, recovery |
| [Reading speed of the SD card](card-speed.md) | what limits the new card driver, and what could make it faster |
| [Better pitch lock](pitch-lock.md) | why pitch lock damages kick drums today, and a method that places them exactly |
| [Backlog](backlog.md) | open bugs, tests on the turntable and ideas, with priority and status |

## How the unit works

| Page | Contents |
|---|---|
| [Overview](overview.md) | the three processors and what is in the files |
| [Memory map](memory-map.md) | address space, registers, pins, flash layout |
| [Real-time kernel](kernel.md) | tasks, semaphores, time, rules for new code |
| [Serial protocols](protocols.md) | panel link and the link between the two main processors |
| [MP3 playback](mp3-playback.md) | bit-rate limit, player, decoder |
| [DSP programs](dsp.md) | playback, effects, decoders |
| [Files on a card](files-on-card.md) | formats of sample pads and panel data |
| [Display, fonts and pictures](graphics.md) | layers, picture and font formats |
| [Screens and menus](screens.md) | menus, their pitfalls, places for new code in SC |
| [Settings and cue points](settings.md) | what is stored in the unit, and how |
| [Service functions](service-functions.md) | key combinations and self-test from the manuals |
| [Sources](sources.md) | manuals, data sheets and other projects that helped |

Marks used on the pages: **[run]** = the original program was executed in an emulator and did this; **[code]** = read from the decompiled code; **[manual]** = from the service or owner's manual.

## Tools

* [`analysis/`](../analysis/README.md): scripts that take the update files apart, and tables with names for functions and variables
* [`mod/`](../mod/README.md): source code, build script and tests of the modified firmware

## What is not covered

* The details: the [working notes](../analysis/notes/README.md) of the analysis go much deeper, region by region, and the name tables in [`analysis/symbols/`](../analysis/symbols) have a comment for every function
  and variable that was identified.
* The parts for SD-Audio's copy protection. Where they are is noted in the tables; how they work is not described, and no keys were looked at.
* The program of the panel processor. Only the [patch](protocols.md#panel-patch) that SC loads into it is in the update files.
