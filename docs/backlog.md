# Backlog

Open bugs, tests and ideas for the modified firmware. Finished work is in the [changelog](../CHANGELOG.md); results from the turntable are in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit).

* **ID:** B = bug, T = test on the turntable, F = feature, D = development tool. Numbers are never used again.
* **Priority:** 1 = next, 2 = later, 3 = perhaps.
* **Status:** open, in work, simulated (solved, but only seen in the simulation), confirmed (seen on the turntable), dropped.

## Bugs

| ID | Priority | Status | Bug | More |
|---|---|---|---|---|
| B2 | 2 | open | An old panel file on the card hides newer cue points. Defect of the original; small effort | [Defects of the original](settings.md#defects-of-the-original) |
| B3 | 3 | open | MP3 discs of equal length share their cue points. Defect of the original | same |
| B4 | 3 | open | A change in the last moment before a medium is removed can be lost. Defect of the original | same |
| B5 | 3 | open | While a card is being started, MD answers other questions up to 0.75 s late (the limit is 0.5 s). SC repeats them, so nothing is lost. If a card with many songs is exchanged just while it is being started, a request for audio is accepted up to 1.8 s late. Since version 1.0, only seen in the simulation **[run]** | lock in `mount()`, [`commands.c`](../mod/src/commands.c) |

## Tests on the turntable

Order and procedure: [Trying it on the turntable, in small steps](modifying.md#trying-it-on-the-turntable-in-small-steps).

| ID | Priority | Status | Test | Passed if |
|---|---|---|---|---|
| T1 | 1 | open | Going back to the original firmware | the unit works normally and shows nothing below DZ1200 |
| T4 | 1 | open | Long playing at 320 kbps, also with tempo +16 %. Ten minutes went well on the measurement page (see T14), tempo not reported; +16 % plays cleanly, duration not reported. Missing: ten minutes or more at +16 % | no dropouts |
| T5 | 2 | open | CD functions: audio CD and MP3 disc | they work as with the original |
| T6 | 2 | open | Saving and loading sample pads with a card up to 2 GB | the pads come back unchanged |
| T7 | 2 | open | An SD-Audio card, if there is one | it plays as with the original |
| T9 | 1 | open | [Artist and title](modifying.md#artist-and-title) of 1.1.003: songs with and without tags, a long title, remaining time, changing to CD and back. Confirmed: both look right on the round display. Missing: a long running title, a song without a tag, remaining time, CD and back | both lines and the small track number are readable and not cut by the round frame; running text is not blurred; no dropouts when the song changes |
| T11 | 3 | open | A WAV file from a PC as a sample pad, on a card up to 2 GB, with [the right name and format](files-on-card.md#pad-sound-swv). The size of its audio data must be divisible by 4, otherwise editing can freeze the unit | the pad plays the file |
| T12 | 1 | open | [WAV files](modifying.md#wav-files) of 1.1.003: 16 bits and 44.1 kHz, also at +16 %, with cue points and in turns with MP3 files | clean sound, both channels in the right place, no dropouts; `BUF` stays well above 0 on the measurement page. First report: clean sound, both channels right, `BUF 9.6 MIN 8.4`, `SPEED 6.0 MIN 5.78`. Still missing: +16 %, cue points and changes to MP3 |
| T13 | 2 | open | [BPM from the tag](modifying.md#beats-per-minute) in 1.1.003: a song with a value in its tag, also with changed tempo, and one without. Confirmed: the value appears. Missing: changed tempo, a song without a value | the value of the tag appears at once and follows the tempo; without one the unit measures as before |
| T14 | 1 | open | [Measurement page](modifying.md#measurement-page) of 1.1.003: decoder test with a song of 320 kbps, card test, and the lines while such a song plays at +16 %. A first decoder test gave [13.5 ms, 20 at most, card 1028 KB/s](modifying.md#what-is-known-from-the-real-unit), the card test 1066 KB/s in order and 1064 scattered. Ten minutes of 320 kbps: `SPEED 1.36 MIN 1.34`, `BUF 8.6 MIN 8.4`, no errors. Missing: the tempo that was set, and the same for 128, 192 and 256 kbps | the numbers are written down; `SPEED` stays above 1.16 |
| T15 | 1 | open | [Folders in the song browser](modifying.md#song-browser) of 1.1.004: from the songs to the folders with the left key, open one, load a song from it, back again, ALL SONGS | names are readable; the right songs are in every folder; the chosen song starts; no dropouts |
| T16 | 1 | open | [Pitch lock and scratching](modifying.md#pitch-lock-and-scratching) of 1.1.004: PITCH LOCK on, tempo about +6 %, scratch, let go; then only nudge the platter | scratching sounds like a record; no click when it begins or ends; the pitch is right again about half a second after letting go; it stays the same when nudging |
| T17 | 1 | open | [WAV files](modifying.md#wav-files) with 24 bits and with 48 kHz in 1.1.004, most of all both together at +16 %, with the measurement page open | clean sound, right pitch and length, no dropouts; `SPEED` stays above 1.16 |
| T18 | 2 | open | Card test of the [measurement page](modifying.md#measurement-page) in 1.1.004: what the first line says about the data lines | `CARD, 4 LINES` or `CARD, 1 LINE` is written down; decides about F33 |

## Features

| ID | Priority | Status | Idea | Effort |
|---|---|---|---|---|
| F1 | 2 | simulated | Titles from ID3 tags instead of file names | main screen: done in 1.1.002 with F9; song browser: F10 |
| F2 | 2 | open | Skipping damaged places in a file | small to medium |
| F3 | 2 | open | More than 999 tracks, folders as albums | medium |
| F4 | 1 | open | exFAT, so that SDXC cards work as sold. More than switching on the option of FatFs: the new code opens files and folders by their first cluster and follows the FAT, but exFAT has no entries there for files in one piece, and its folder entries look different ([`disk.c`](../mod/src/disk.c), [`library.c`](../mod/src/library.c)). The tests need exFAT card images. Check the patent terms before distributing it | medium |
| F5 | 3 | open | SD-Audio on 2 GB cards | one instruction |
| F8 | 1 | simulated | Folders in the song browser. Track numbers, and with them the stored cue points, stay the same. To be tried: T15 | done in 1.1.004 |
| F9 | 1 | confirmed | Artist and title on the main screen, track number below CUE BANK, see [layout](#f9-artist-and-title-on-the-main-screen). Looks right on the unit; the rest is T9 | done in 1.1.002 |
| F10 | 3 | open | Titles from ID3 tags in the song browser, too. All tags would have to be read before sorting, or the list would stay in the order of the file names | medium |
| F6 | 3 | open | Saving sample pads and panel data to large cards. Writes to cards; there is an unfinished [draft](../mod/drafts/README.md) | large |
| F11 | 1 | simulated | Pitch lock switches off while scratching and on again at normal speed. To be tried: T16 ([B5](../SL-DZ1200-feature-proposals.md#b5-pitch-lock-off-while-scratching)) | done in 1.1.004 |
| F12 | 1 | open | Pitch bend with two keys. Open: which keys ([B4](../SL-DZ1200-feature-proposals.md#b4-pitch-bend-with-keys)) | small |
| F13 | 3 | open | Check of the update card by the running firmware, before the update is started. Also finds a cut-off file, which could destroy the boot loader ([C5](../SL-DZ1200-feature-proposals.md#c5-safer-updates)) | small to medium |
| F14 | 3 | open | Checksum of the installed firmware at start-up, for MD and SC ([C5](../SL-DZ1200-feature-proposals.md#c5-safer-updates)) | small |
| F15 | 1 | open | Memory and menu for new settings, in the unused word of the settings memory (EEPROM `1FFC`) ([C4](../SL-DZ1200-feature-proposals.md#c4-memory-for-new-settings)) | small |
| F16 | 1 | confirmed | BPM from the ID3 tag instead of the measured value. The value appears on the unit; the rest is T13 ([C1](../SL-DZ1200-feature-proposals.md#c1-bpm-from-the-tag)) | done in 1.1.003 |
| F17 | 2 | open | Tempo ranges 33 and 50 % for MP3, with an upper limit that depends on the bit rate. At 320 kbps the unit delivers 1.34 to 1.36 times real time: +33 % (1.33) has no margin, +50 % (1.5) is not possible. Lower bit rates still have to be measured (T14). WAV files need no decoder and arrive 5.8 times as fast as needed, so for them both ranges are possible ([A1](../SL-DZ1200-feature-proposals.md#a1-wider-tempo-ranges)) | small to medium |
| F18 | 2 | open | Selectable cue behaviour, stutter cue. Needs F15 ([B3](../SL-DZ1200-feature-proposals.md#b3-selectable-cue-behaviour-and-stutter-cue)) | small |
| F19 | 1 | open | Safe writing to the music card. Decided by the owner on 25 December 2026: the firmware may write to it, in a folder `SLDZ1200`. Proposed: only inside files of fixed size that are already there. **Open: how the folder and its files get onto the card,** and what is stored first; alone, this feature shows nothing new ([C6](../SL-DZ1200-feature-proposals.md#c6-safe-writing-to-the-music-card)) | medium |
| F20 | 2 | open | Cue points and loops for each song. Needs F19. **Open: what the cue pads do when the song changes;** today they can jump to another song ([A2](../SL-DZ1200-feature-proposals.md#a2-cue-points-and-loops-for-each-song)) | medium |
| F21 | 2 | open | Slip mode, first for as long as the audio is in memory (about 8 s) ([B2](../SL-DZ1200-feature-proposals.md#b2-slip-mode)) | medium |
| F22 | 2 | open | Loop editing: move the end, halve, double. Needs loop points finer than 1/75 s, and a correction of the up to 0.5 ms that the original adds to every pass ([B1](../SL-DZ1200-feature-proposals.md#b1-loop-editing)) | medium |
| F23 | 2 | open | Sampler screen: overview of the pads, loading a single pad from the song browser ([E2, stage 1](../SL-DZ1200-feature-proposals.md#e2-sampler-screen-with-loading-of-single-pads)) | medium to large |
| F24 | 3 | open | Sampler: kits, recordings that survive power-off, audition, editing with a waveform. Needs F23, and F19 or F6 ([E2, stage 2](../SL-DZ1200-feature-proposals.md#e2-sampler-screen-with-loading-of-single-pads)) | large |
| F25 | 2 | confirmed | WAV files as songs. The first card measured is fast enough (1066 KB/s, 205 are needed at +16 %), and a WAV file plays cleanly on the unit; the rest is T12 ([A4](../SL-DZ1200-feature-proposals.md#a4-more-formats)) | 16 bits, 44.1 kHz: done in 1.1.003 |
| F26 | 3 | open | M3U playlists in the song browser. After F8 ([C2](../SL-DZ1200-feature-proposals.md#c2-playlists-and-play-history)) | medium |
| F27 | 3 | open | Play history on the card. Needs F19 ([C2](../SL-DZ1200-feature-proposals.md#c2-playlists-and-play-history)) | small |
| F28 | 1 | open | Better sound with pitch lock, [method D](pitch-lock.md): SC looks ahead, jumps only where the wave repeats itself, and puts every kick at its exact place just before it begins. In the simulation 4 % of the kicks are damaged instead of 40 to 55 %, and they land within 3 to 4 ms **[run]**; the owner wants less than 10. Hats and claps still move by 18 to 19 ms. **First step: measure how much time SC's ARM processor has left;** then the [change of the DSP program](pitch-lock.md#how-it-could-be-built), 34 words, the first one in this project ([D1](../SL-DZ1200-feature-proposals.md#d1-better-sound-with-pitch-lock)) | small for the measurement, then large |
| F29 | 3 | open | AAC and M4A files. Files that use PNS cannot be decoded ([A4](../SL-DZ1200-feature-proposals.md#a4-more-formats)) | medium to large |
| F30 | 3 | open | Key shift. Needs new DSP code; after F28 ([D2](../SL-DZ1200-feature-proposals.md#d2-key-shift)) | large |
| F31 | 1 | simulated | WAV files with 24 bits: the lowest 8 bits are left out. To be tried: T17. See [WAV files](modifying.md#wav-files) | done in 1.1.004 |
| F32 | 1 | simulated | WAV files with 48 kHz, converted to 44.1 kHz by new code in MD, also with 24 bits. A filter with 12 factors, much better than the [linear interpolation](../analysis/notes/dsp_aac.md#9-output) of the original for MP3. **Open: the speed on the real unit,** 1.4 times real time is calculated for 24 bits. To be tried: T17 | done in 1.1.004 |
| F33 | 3 | open | Faster reading from the card. Not needed for playing; the first step, a smaller read after a jump, shortens cueing. Causes and possible changes: [Reading speed of the SD card](card-speed.md) | small for the first steps, then medium |
| F34 | 1 | open | Track progress: the time box on the main screen becomes the progress bar, with marks for the cue pads and the loop below it, see [layout](#f34-time-box-as-progress-bar). Chosen by the owner on 26 December 2026 for the next release, for the card and audio CDs. Changes SC only | small to medium |
| F35 | 2 | open | DIGITAL OUT for MP3 and WAV files from the card. The original switches this output on for a disc and off for every card. For SD-Audio it stays off, as Panasonic intended, so SC must tell the two kinds of card apart. The first step for F36: it shows whether the output works on this unit. See [Outputs](../analysis/notes/sc_misc.md#outputs) | small |
| F36 | 3 | open | Music and sample pads on separate outputs, both in stereo, chosen in the menu: the same on both (default), or music on LINE OUT and pads on DIGITAL OUT, or the other way round, see [settings](#f36-separate-outputs). The headphones always follow LINE OUT. Needs F15 for the menu, F35, new code in SC's DSP program, and a mixer with a coaxial digital input. **Open: whether the DSP has enough time and memory left.** See [Outputs](../analysis/notes/sc_misc.md#outputs) | medium to large |

Details: [Possible next steps](modifying.md#possible-next-steps) for F2 to F6 and F10, [feature proposals](../SL-DZ1200-feature-proposals.md) for F11 to F30. The IDs in brackets are those of the proposals and have nothing to do with the numbers of this page. What was dropped is listed [there](../SL-DZ1200-feature-proposals.md#5-dropped-or-already-there), too.

### F9: artist and title on the main screen

Chosen from several mockups on 25 December 2026. Rows are counted from 0 at the top of the 128 x 128 picture; everything not listed stays where it is.

| Rows | Contents | Font |
|---|---|---|
| 22 to 28 | artist, centred; about 15 characters fit, a longer one scrolls. With remaining time, `REM` on the left and the artist in the small font | 3 (6 x 8), capitals |
| 32 to 41 | title, centred; about 13 characters fit, a longer one scrolls | 0 (8 x 16), capitals; the letters start 2 rows below the top of the character |
| 106 to 112 | CUE BANK, 2 rows higher than in the original | as in the original |
| 115 to 121 | track number and number of tracks, `06/09`, centred | the small one of the song browser |

The word TRACK and the large track number disappear. Decided:

* Artist and title come from the ID3 tag, and from the file name (`Artist - Title`) if the tag is missing.
* With CD selected the original layout stays, except for the position of CUE BANK.
* The original's own running title is switched off for the card. The indicator for card access lies in the corners and does not touch the new lines.
* From 100 tracks on, the number has no leading zeros: `6/123`.

### F34: time box as progress bar

Chosen from five mockups on 26 December 2026. Rows and columns are counted from 0 at the top left of the 128 x 128 picture; everything not listed stays where it is.

| Rows | Columns | Contents |
|---|---|---|
| 44 to 68 | 5 to 122 | the time box. What has been played is dark with bright digits, what is left stays bright with dark digits, so the box drains from left to right. A frame of one dot always stays bright |
| 45 to 67 | 6 to 121 | the part that is inverted: 116 steps, one every 3.2 s in a song of 6:15. The original scale has 88 |
| 70 to 71 | same scale | one dot wide for every cue pad, a line from the beginning to the end of the loop |
| 73 to 77 | same scale | numbers 1 to 4 of the cue pads, 3 x 5 dots, centred below their marks |

The scale from S to E with its triangle (rows 70 to 80) disappears. Decided:

* It is used for the card and for audio CDs. An MP3 disc keeps the original display, because the lengths of its songs are not known in advance.
* If two cue points are too close for two numbers (less than about 13 s apart in a song of 6:15), both marks stay and only the first number is shown.

As in the mockup:

* The box also drains from left to right when the remaining time is shown.
* The digits flash in the last 30 seconds, as in the original.
* Only cue points and loops in the current song are shown. The original main screen does not show them at all **[run]**.

To watch out for:

* The original draws only the digits that have changed. So the inversion has to be undone before the original draws, and done again before the picture is shown (`vn_main_update` in [`mainscreen.c`](../mod/sc/mainscreen.c)).
* PLEASE WAIT and NO SD CARD appear in the same rows and must not be inverted.
* A simple loop, byte by byte, takes up to 26,900 instructions for every picture (prototype in the emulator); the test allows 60,000 for one pass of the main loop. Whole words should need about a quarter (estimated).
* With CD selected, `vn_main_update` changes nothing so far (`layout` is 0). The time box has to work there without artist and title.
* Only the turntable can show whether the digit at the edge, half bright and half dark, can be read well.

### F36: separate outputs

Settings requested by the owner on 26 December 2026:

| Setting | LINE OUT (RCA) | DIGITAL OUT |
|---|---|---|
| **same on both (default)** | music and pads | music and pads |
| music / sampler | music | pads |
| sampler / music | pads | music |

What follows from the circuit:

* The headphones always carry the same signal as LINE OUT. With sampler / music, only the pads can be heard in them.
* DIGITAL OUT stays off for SD-Audio (F35). With such a card the unit has to use the default, whatever is set, or the music or the pads would be heard nowhere.

Open: the text in the menu, and whether the setting may be changed while a song is playing.

## Development tools

| ID | Priority | Status | Task |
|---|---|---|---|
| D1 | 2 | open | Capture the card messages (`NO MP3 FILES ON THIS CARD`, `NO FILE SYSTEM`, `READ ERROR`) as pictures in the emulator |
| D2 | 3 | open | Capture the menus and a playing track. `scscreen.py` replaces the player and the panel today |
| D3 | 1 | confirmed | Measurements on the turntable: a page with buffer level, decode time and read errors, a decoder stress test and a card speed test ([E1](../SL-DZ1200-feature-proposals.md#e1-measurement-page-and-decoder-stress-test)). Done in 1.1.003, see [measurement page](modifying.md#measurement-page); page, decoder test and card test work on the unit. The remaining numbers come from T14, and F17 depends on them |
| D4 | 1 | simulated | Show on the measurement page whether the card uses one data line or four. Decides which changes of F33 make sense ([why](card-speed.md#open-question-one-data-line-or-four)). Done in 1.1.004; to be tried: T18 |

## Keeping it up to date

* New item: next free number in its table. For a bug, write down the version, what was done and what happened.
* Only a report from the turntable makes a bug or test "confirmed". Record the report in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit) first.
* Remove a bug or feature when it is confirmed and in the changelog, and a test when its result is recorded.
