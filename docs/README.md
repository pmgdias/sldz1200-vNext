# SL-DZ1200 vNext

Modified firmware for the Technics SL-DZ1200, and documentation of how the original works. New code is added to Panasonic's v2.3 programs; everything else in them stays as it is. Panasonic's source code and its
documentation of the firmware are not available. What is known comes from analysing the two public update files.

* **Current version:** 1.1.004, running on a real turntable since 26 December 2026. All versions are in the [changelog](../CHANGELOG.md).
* **New, only simulated:** [1.1.006](#new-in-11006). It contains everything from [1.1.005](#new-in-11005), which has been running on the turntable since 26 December 2026, but of which only the new pitch lock has been tried there.
* **Before installing anything,** read [Going back to the original firmware](rollback.md). The way back works in the simulation, but has not been tried on the turntable yet.

The firmware files belong to Panasonic and are not part of this repository, and neither are finished builds. To [build the firmware](modifying.md#building) you need the two original v2.3 files.

## What version 1.1.004 can do

| Feature | Since | Seen on the turntable |
|---|---|---|
| MP3 up to 320 kbps, from disc and card. The original stops at 192 | 1.0 | card: yes, also at +16 %. Disc: not yet |
| Ordinary MP3 files from the SD card, not only SD-Audio | 1.0 | yes |
| SDHC and SDXC cards, formatted as FAT32 | 1.0 | yes, with a card of 64 GB |
| [Version on the start-up screen](modifying.md#which-firmware-is-running) | 1.1 | yes |
| [Message that says why a card cannot be played](modifying.md#what-the-display-says-about-a-card) | 1.1 | not yet |
| [Song browser](modifying.md#song-browser), opened with EXECUTE | 1.1.001, folders 1.1.004 | yes, also loading while a song plays |
| [Artist and title](modifying.md#artist-and-title) on the main screen | 1.1.002 | yes |
| [WAV files](modifying.md#wav-files) with 16 or 24 bits, 44.1 or 48 kHz | 1.1.003, 24 bits and 48 kHz 1.1.004 | yes |
| [BPM from the ID3 tag](modifying.md#beats-per-minute) | 1.1.003 | yes |
| [Measurement page](modifying.md#measurement-page): buffer, speed of decoder and card, read errors | 1.1.003 | yes |
| [Scratching with PITCH LOCK on](modifying.md#pitch-lock-and-scratching) sounds like a record | 1.1.004 | yes |

The most important limits: at most 999 songs on a card, no exFAT, and sample pads and panel data can only be saved to cards up to 2 GB. The rest is under [Limits of this version](modifying.md#limits-of-this-version).

## New in 1.1.006

As of 26 December 2026. Built, and works in the simulation. Not tried on the turntable yet.

| ID | What |
|---|---|
| B6, F28 | The [new pitch lock](modifying.md#new-pitch-lock) is in time. In 1.1.005 it was too slow for the turntable. Still off at first |
| F35 | [DIGITAL OUT](modifying.md#digital-output) for MP3 and WAV files from the card |
| F2 | [Damaged files](modifying.md#damaged-files) play on behind the damage |
| B2 | An old panel file on the card no longer hides newer cue points |
| F33 | Jumps within a song start a little earlier |

## New in 1.1.005

As of 26 December 2026. All of it is built and works in the simulation. On the turntable only the new pitch lock has been tried so far, and there it sounded worse than the original (corrected in 1.1.006). What was decided about it is in the [backlog](backlog.md#f12-f15-f19-f20-and-f28-decisions-for-11005), under the IDs in the first column.

| ID | Feature |
|---|---|
| F3 | Up to 4,995 songs on a card instead of 999 |
| F4 | exFAT, so that SDXC cards work as sold |
| F34 | [The time box is also the progress bar](modifying.md#time-box-as-progress-bar), with marks for cue pads and loop. For the card and audio CDs |
| F15 | [A page for new settings](modifying.md#settings-and-pitch-bend) in the FUNCTION menu |
| F12 | [Pitch bend](modifying.md#settings-and-pitch-bend) by 1, 2 or 4 % while TYPE - or + is held |
| F19, F20 | [Cue pads and loop for each song](modifying.md#cue-points-for-each-song), in a folder `SLDZ1200` on the card. The unit asks before it creates the folder. Only for cards above 2 GB. **The first feature that writes to the music card** |
| F28, F37 | [New pitch lock](modifying.md#new-pitch-lock), which is meant to leave kick drums whole. Off at first. **With 1.1.005 it should stay off** ([B6](backlog.md#bugs)). The first change of a DSP program |

## Still to be tried on the turntable

The most important tests that are open. The complete list is in the [backlog](backlog.md#tests-on-the-turntable).

* The new pitch lock in 1.1.006 (T24), DIGITAL OUT (T25)
* Everything else that was new in 1.1.005 (T19 to T23), the cue points for each song with a card whose music exists elsewhere
* Going back to the original firmware (T1)
* Ten minutes or more of 320 kbps at +16 % (T4)
* Audio CDs and MP3 discs (T5), sample pads (T6), SD-Audio cards (T7)
* The rest of the tests of artist and title (T9), WAV files (T12), BPM (T13) and the measurement page (T14)

## Documentation

Nothing on these pages was measured on a real unit unless a page says so.

### Changing the firmware

| Page | Contents |
|---|---|
| [Changing the firmware](modifying.md) | everything about the new firmware: what it does, how it works, how to build, test and try it, and what was seen on the turntable |
| [Going back to the original firmware](rollback.md) | how to return to v2.3 at any time, and what must never be done. **Read this first** |
| [Firmware update](firmware-update.md) | the update procedure from the inside: files, cards, pads, flash, recovery |
| [Reading speed of the SD card](card-speed.md) | what limits the new card driver, and what could make it faster |
| [Better pitch lock](pitch-lock.md) | why pitch lock damages kick drums today, and a method that places them exactly |
| [Backlog](backlog.md) | open bugs, tests on the turntable and ideas, with priority and status |
| [Feature proposals](../SL-DZ1200-feature-proposals.md) | the ideas behind the backlog in detail, with the reasons for and against |
| [Changelog](../CHANGELOG.md) | what is new in each version |

### How the unit works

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
