# SL-DZ1200 vNext

Modified firmware for the Technics SL-DZ1200, and documentation of how the original works. New code is added to Panasonic's v2.3 programs; everything else in them stays as it is. Panasonic's source code and its
documentation of the firmware are not available. What is known comes from analysing the two public update files.

* **Current version:** 1.1.014, only simulated so far. The last one reported from a real turntable is 1.1.008, on 27 December 2026. All versions are in the [changelog](../CHANGELOG.md).
* **[1.1.008](#new-in-11008) runs on the turntable.** Its new pitch lock works well about 80 % of the time, but [not always](pitch-lock.md#where-the-original-is-still-in-charge).
* **Still only simulated:** [1.1.014](#new-in-11014), [1.1.013](#new-in-11013), [1.1.012](#new-in-11012), [1.1.011](#new-in-11011), [1.1.009](#new-in-11009) and [1.1.010](#new-in-11010), of which the last two are meant to change that, [1.1.007](#new-in-11007), and what is new in [1.1.005](#new-in-11005) and [1.1.006](#new-in-11006), except the new pitch lock, which works on the turntable. Everything up to 1.1.004 is in the table below.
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

## New in 1.1.014

As of 1 January 2027. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F53 | [Four more main screens](modifying.md#the-other-four-main-screens), LABEL, STICKER, LOW HORIZON and SKYLINE, with larger names that run along the round edge |
| | Without the beat jump and the screen CLASSIC, both no longer wanted |

## New in 1.1.013

As of 31 December 2026. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F52 | [Another main screen, HALO](modifying.md#main-screen-halo): a large time, long titles in two lines, and the song as a ring with cue pads, loop and a mark that turns like a record. The one before stayed in the menu as CLASSIC until 1.1.013 |

## New in 1.1.012

As of 30 December 2026. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F51 | [BPM with two digits](modifying.md#beats-per-minute) from the first second: the value of the tag times the tempo, corrected as soon as the measurement knows better |
| F47 | [Song browser](modifying.md#song-browser): BANK - and + jump to the previous and next first letter |
| F48 | [AIFF files](modifying.md#wav-files) with 16 or 24 bits, 44.1 or 48 kHz |

## New in 1.1.011

As of 29 December 2026. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F44 | The [key of the song](modifying.md#key-of-the-song) on the main screen, as it is heard at the present tempo |
| F45 | [BPM with two digits after the dot](modifying.md#beats-per-minute), measured while the song plays |
| F46 | [Beat jump](modifying.md#beat-jump) with TRIM - and +: 2, 4, 8 or 16 beats. Removed in 1.1.014 |

## New in 1.1.010

As of 28 December 2026. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F43 | With the [new pitch lock](modifying.md#new-pitch-lock), claps and hats are in time, too, missed kicks are filled in, and it stays in charge when the platter is pushed |

## New in 1.1.009

As of 28 December 2026. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F42 | The [new pitch lock](modifying.md#new-pitch-lock) sounds better between the kicks: 65 to 95 % fewer flaws in voices, synths, claps and hats |
| B8 | It takes over after 0.3 to 0.7 s when a song has been loaded, not after 3 to 5 |
| F39 | It works in loops, and goes on at once after cue pads and pushes |

## New in 1.1.008

As of 27 December 2026. Runs on the turntable: the new pitch lock works well about 80 % of the time, but not always.

| ID | What |
|---|---|
| F40, B7 | The [new pitch lock](modifying.md#new-pitch-lock) learns the kick of the song. With real music it now damages 0.6 to 4 % of the kicks, with 1.1.007 it was 22 to 32 % |

## New in 1.1.007

As of 27 December 2026. Works in the simulation, not tried on the turntable yet.

| ID | What |
|---|---|
| F28 | The [new pitch lock](modifying.md#new-pitch-lock) is on from the start, and ORIGINAL can be chosen in the menu. More kicks stay untouched |

## New in 1.1.006

As of 27 December 2026. The new pitch lock works on the turntable. The rest works in the simulation and has not been reported from the turntable yet.

| ID | What |
|---|---|
| B6, F28 | The [new pitch lock](modifying.md#new-pitch-lock) is in time. In 1.1.005 it was too slow for the turntable. Still off at first |
| F35 | [DIGITAL OUT](modifying.md#digital-output) for MP3 and WAV files from the card |
| F2 | [Damaged files](modifying.md#damaged-files) play on behind the damage |
| B2 | An old panel file on the card no longer hides newer cue points |
| F33 | Jumps within a song start a little earlier |

## New in 1.1.005

As of 27 December 2026. All of it is built and works in the simulation. From the turntable only the new pitch lock has been reported so far: in 1.1.005 it sounded worse than the original, in 1.1.006 it works. What was decided about it is in the [backlog](backlog.md#f12-f15-f19-f20-and-f28-decisions-for-11005), under the IDs in the first column.

| ID | Feature |
|---|---|
| F3 | Up to 4,995 songs on a card instead of 999 |
| F4 | exFAT, so that SDXC cards work as sold |
| F34 | [The time box is also the progress bar](modifying.md#time-box-as-progress-bar), with marks for cue pads and loop. For the card and audio CDs. Removed in 1.1.014 |
| F15 | [A page for new settings](modifying.md#settings-and-pitch-bend) in the FUNCTION menu |
| F12 | [Pitch bend](modifying.md#settings-and-pitch-bend) by 1, 2 or 4 % while TYPE - or + is held |
| F19, F20 | [Cue pads and loop for each song](modifying.md#cue-points-for-each-song), in a folder `SLDZ1200` on the card. The unit asks before it creates the folder. Only for cards above 2 GB. **The first feature that writes to the music card** |
| F28, F37 | [New pitch lock](modifying.md#new-pitch-lock), which is meant to leave kick drums whole. Off at first. **With 1.1.005 it should stay off;** it works from 1.1.006 on. The first change of a DSP program |

## Still to be tried on the turntable

The most important tests that are open. The complete list is in the [backlog](backlog.md#tests-on-the-turntable).

* What is new in 1.1.014: the four other main screens, and above all whether running names can be read (T36)
* What is new in 1.1.013: the main screen HALO (T35)
* What is new in 1.1.012: BANK keys in the song browser and AIFF files (T34)
* What is new in 1.1.011: how readable the row of BPM, key and tempo is (T32)
* The new pitch lock in 1.1.010 (T31), and its figures (T24), DIGITAL OUT (T25)
* Everything else that was new in 1.1.005 (T20 to T23), the cue points for each song with a card whose music exists elsewhere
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
