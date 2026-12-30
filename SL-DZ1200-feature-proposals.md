# SL-DZ1200 alternative firmware: feature proposals

- **Date:** 2026-12-25
- **Status:** Revision 3, checked against the project documentation
- **Scope:** Candidate features for the next development cycles of the alternative firmware for the Technics SL-DZ1200
- **Changes in revision 3:**
  - corrected with what the firmware analysis in [`docs/`](docs/README.md) already knows
  - proposals that cannot be done, or that already exist, moved to [section 5](#5-dropped-or-already-there)
  - new proposal C6, writing to the music card, on which several others depend
  - every remaining proposal has a number in the [backlog](docs/backlog.md)

## 1. Purpose

This document explains why each proposed feature is worth doing and what is known about how to build it. Priority and status are kept in the [backlog](docs/backlog.md), not here.

The IDs in this document (A1 to E2) are its own. The backlog also has numbers such as B2 or D1, and they mean something else.

**[run]** marks results from running the original programs in an emulator. Nothing marked this way has been confirmed on a turntable. Where a design is described without a mark, it is an idea that has not been tried.

## 2. Current state

| Feature | Stock behaviour it replaces | Since | Seen on the turntable |
|---|---|---|---|
| MP3 up to 320 kbps, constant or variable bit rate | up to 192 kbps | 1.0 | 320 kbps plays, also at +16 %; long playing at +16 % not reported |
| Ordinary MP3 files from the card | SD-Audio only | 1.0 | yes |
| SDHC and SDXC cards, formatted as FAT32 | up to 1 GB for SD-Audio, 2 GB for the unit's own files | 1.0 | yes, 64 GB |
| Version and card messages on the display | none; NO SD AUDIO TRACK | 1.1 | version yes, messages not reported |
| Song browser, opened with EXECUTE | track skipping only | 1.1.001 | yes, also loading while a song plays |
| Artist and title from ID3 tags or file names | large track number, title shown once | 1.1.002 | yes, looks right |
| WAV files, 16 bits and 44.1 kHz | none | 1.1.003 | yes |
| WAV files with 24 bits and with 48 kHz | none | 1.1.004 | yes, also at +16 %, at 1.93 times real time or more |
| Folders in the song browser | none | 1.1.004 | yes |
| AIFF files; BANK - and + jump by first letter in the song browser | none | 1.1.012 | not yet |
| Pitch lock steps aside while scratching | same pitch at every speed | 1.1.004 | yes |
| exFAT cards, up to 4,995 songs | FAT32 since 1.0; 999 songs | 1.1.005 | not yet |
| Time box as progress bar | scale with a triangle | 1.1.005 | not yet |
| Settings page, pitch bend with TYPE - and + | none | 1.1.005 | not yet |
| Cue pads and loop for each song, stored on the card | for the whole card, in the unit | 1.1.005 | not yet |
| New pitch lock, on from the start since 1.1.007, learns the kick of the song since 1.1.008, better sound between the kicks and in loops since 1.1.009, claps and hats in time since 1.1.010 | jumps without listening to the music | 1.1.005, in time since 1.1.006 | yes, works in 1.1.006 |

### 2.1 Hardware reference

Summary of what matters for the proposals. Details: [overview](docs/overview.md), [memory map](docs/memory-map.md), [protocols](docs/protocols.md).

| Area | Finding | Relevant to |
|---|---|---|
| Processors | SC and MD are TI TMS320DSC25 chips, each with an ARM processor and a DSP. MD reads disc and card and decodes. SC plays, scratches, runs effects, pads and display. The panel processor (UI, M30622) reads keys, tempo slider and platter | all |
| New code | Runs on the ARM processors of MD and SC. The DSP program of SC's player is changed in 34 words since 1.1.005 | B1, D1, D2 |
| Panel processor | Its own program is not in the update files. SC sends it a patch of 4,944 bytes at every start. The patch handles tempo slider, platter speed and the speed reference of the platter | A1, B4 |
| Memory of SC | 16 MB, about 95 % used by audio: 20 s playback buffer, cue buffers of 6 s for each point, 32 s of sample pads | A3, E2 |
| Memory of MD | 8 MB, about 1.5 MB free | C6, E1 |
| Settings memory | 8 KB EEPROM on SC. Full except for a few bytes; one 32-bit word of the settings block is unused and left alone by v2.3 | A2, C4 |
| Display | 128 x 128 dots, black or white, behind a round window. SC always sends the whole picture | E1, E2 |
| Audio output | One converter (PCM1734) and a digital output, fed by one stream from SC | E2 |
| Card | The original file code writes at most about 245 KB/s and reads at 250 to 500 KB/s **[run]**, for cards up to 2 GB. The new driver for large cards reads 1,066 KB/s on the real unit. It can write since 1.1.005, which has only been simulated | A4, C6, E2 |
| Platter | Speed arrives about every 12 ms. No touch sensor was found: a hand on the platter shows only as a change of speed | B2, B5 |

## 3. Summary

Value: high, medium, low. Effort: S, M, L. Both are estimates.

| ID | Feature | Value | Effort | Needs | Backlog |
|---|---|---|---|---|---|
| A1 | Wider tempo ranges for MP3, depending on bit rate | H | S to M | measurement with E1 | F17 |
| A2 | Cue points and loops stored for each song | H | M | | done in 1.1.005 |
| A4 | WAV files as songs | M | M | read speed, E1 | F25 |
| A4 | AAC and M4A, with limits | L | M to L | | F29 |
| B1 | Loop editing: move the end, halve, double | H | M | finer loop points | F22 |
| B2 | Slip mode | H | M | | F21 |
| B3 | Selectable cue behaviour, stutter cue | M | S | C4 | F18 |
| B4 | Pitch bend with keys | M | S | | done in 1.1.005 |
| B5 | Pitch lock off while scratching | H | S | | done in 1.1.004 |
| C1 | BPM from the tag | M | S | | F16 |
| C2 | M3U playlists | M | M | | F26 |
| C2 | Play history on the card | L | S | C6 | F27 |
| C4 | Memory for new settings | M | S | | done in 1.1.005 |
| C5 | Check of the update card, check of the installed firmware | H | S to M | | F13, F14 |
| C6 | Safe writing to the music card | H | M | | done in 1.1.005 |
| D1 | Better sound with pitch lock | H | L | free time on SC's ARM processor | done in 1.1.005; works on the turntable since 1.1.006, on from the start since 1.1.007, good with real music since 1.1.008 (simulated) |
| D2 | Key shift | L | L | new DSP code | F30 |
| E1 | Measurement page and decoder stress test | H | S to M | | D3 |
| E2 | Sampler screen, loading single pads from the browser | H | M to L | | F23, F24 |

## 4. Proposals

### Group A: Lift the remaining stock limits

#### A1. Wider tempo ranges

- **Stock behaviour:** ±8, ±16, ±33 and ±50 % for audio CD, but at most ±16 % for MP3 and SD.
- **Proposal:** Allow ±33 and ±50 % as far as the decoder can keep up.
- **What is known:**
  - The limit is not in the player. SC tells the panel processor "compressed audio" (message `90 28 7F`), and the panel then offers only 8 and 16 %.
  - At 320 kbps the decoder delivers about 1.5 times real time on average and about 1.35 times if every frame were as heavy as the peak **[run]**. +33 % needs 1.33 and +50 % needs 1.5. So +33 % is tight and +50 % has no margin.
  - Lower bit rates have more room: 43 % load at 128 kbps against 55 % at 320 kbps **[run]**.
  - Slower tempos need less decoding, so -33 and -50 % cost nothing.
  - SC has up to 10 s of audio in reserve. A decoder that is slightly too slow therefore fails only after a while, so tests have to be long.
- **Way to do it:** Send the other message, and let SC limit the upper end by bit rate, with limits taken from measurements on the turntable.
- **Risk:** Dropouts at high tempo if the limits are set too high.

#### A2. Cue points and loops for each song

- **Done in 1.1.005, only simulated:** [how it works](docs/modifying.md#cue-points-for-each-song).
- **Stock behaviour:** The unit remembers the points of 50 media, and a whole card counts as one medium: 4 cue pads, 10 places of the cue bank and one loop for all songs together. The card is recognised by its number of tracks and total playing time, and the points refer to track numbers. **After a song has been added or removed, the points are no longer found.**
- **Proposal:** Store points and BPM for each song on the card.
- **Notes:**
  - Recognise a song by the length of its audio and a checksum over part of it, both without the tags. The file size is not suitable, because editing a tag can change it.
  - Give the format a version number, so that it can grow.
  - Write when the user stores a point or the song changes, not continuously.
  - All of this depends on C6.
- **Decided on 26 December 2026:** Cue pads and loop follow the song, the cue bank stays for the whole card. Today a cue pad can jump to another song; this stays available as a setting (C4). See the [backlog](docs/backlog.md#f12-f15-f19-f20-and-f28-decisions-for-11005).

#### A4. More formats

**WAV (16 bit, 44.1 kHz):**

- No decoding, so all tempo ranges are possible as with a CD.
- Needs 176 KB/s, 205 KB/s at +16 % and 265 KB/s at +50 %. The read speed of the new card driver has to be measured first (E1).
- The original has no player for this. MD would have to hand the file to SC in the form it uses for audio CDs.

**AAC and M4A,** with limits that the decoder sets:

- It decodes MPEG-2 AAC Low Complexity and does not recognise frames marked as MPEG-4 **[run]**. New code could rewrite these headers.
- It lacks the MPEG-4 tool PNS **[run]**. Files that use it cannot be played correctly and would have to be refused.
- M4A files also need a reader for their sample tables.

MP3 with variable bit rate has worked since version 1.0: length headers, tags at both ends and an exact index for jumps.

### Group B: Performance features

#### B1. Loop editing

- **Stock behaviour:** LOOP IN, LOOP OUT and EXIT/RELOOP. An owner review criticises that the end cannot be adjusted.
- **Proposal:** Move the end with the platter or keys, halve and double the length. Later store loops with the song (A2).
- **To solve first:**
  - Loop points are stored in steps of 1/75 s. One beat at 128 BPM is 35.16 steps, so a loop of one beat is about 2 ms off in every pass and about 25 ms after 16 passes. Halving makes it worse. New loops need a position in samples.
  - The original adds 0.36 to 0.52 ms to every pass **[run]**. The amount depends only on the length, so it can probably be compensated by moving the end point.
- **Later:** Loops of a fixed number of beats. They need a reliable BPM value (C1).

#### B2. Slip mode

- **Stock behaviour:** Not available.
- **Proposal:** While the platter is moved by hand, a loop runs or reverse is engaged, a second position goes on at the current tempo. Afterwards playback continues there.
- **Notes:**
  - SC normally has more than 8 s of audio ahead in memory. A short slip therefore needs no second decoder and can be done in SC alone.
  - After a longer slip the audio has to be fetched first. The first version can simply end the slip there.
  - The DSP already fades out and in at a jump, in about 3 ms each **[run]**. An additional cross-fade is probably not needed.
  - Without a touch sensor, "released" has to mean "the platter is back at normal speed". SC detects this today after about 0.5 s, which may be too slow for slip and has to be tried.
- Works for the card first. On a disc, the search time of the drive is added.

#### B3. Selectable cue behaviour and stutter cue

- **Stock behaviour:** CUE works like stopping a record and placing the needle at a set point. Repeating a short piece in pause is not supported.
- **Proposal:** A setting for the behaviour of common CD players: set in pause, hold to listen, press while playing to go back and pause. Optionally repeat a short piece in pause.
- **Notes:** Mostly control logic in SC. The original behaviour stays the default. The setting is stored with C4.

#### B4. Pitch bend with keys

- **Done in 1.1.005, only simulated:** [how it works](docs/modifying.md#settings-and-pitch-bend).
- **Stock behaviour:** Pitch bend only by touching the platter.
- **Proposal:** Two keys that raise or lower the speed a little while they are held.
- **Notes:**
  - It adds something the platter cannot do. Once the platter runs steadily, SC ignores deviations between about -11 and +7 % in the ±16 % range and plays at exactly the set tempo **[run]**. Small corrections by hand have no lasting effect.
  - The bend can be added to the set tempo inside SC. Up to a few percent it stays within this window, so the platter does not interfere.
  - Decided on 26 December 2026: TYPE - and +. On the main screen they do nothing unless an effect is on **[run]**. The same is true of TRIM - and +, also with a loop.

#### B5. Pitch lock off while scratching

- **Stock behaviour:** With PITCH LOCK on, the pitch stays the same while scratching, and the normal scratch sound is lost.
- **Proposal:** Switch pitch lock off while the platter is away from its normal speed, and on again when it is back.
- **Done in 1.1.004, and works on the turntable.** A plain change turned out to be a loud click, so the sound pauses for 12 ms first; see [how it works](docs/modifying.md#pitch-lock-while-scratching).
- **Notes:**
  - Pitch lock is a single word that SC sends to its DSP, and SC already knows when the platter leaves the window around normal speed. No DSP code has to be changed.
  - Pitch lock always starts its pieces at the current play position, so there is no delay between the two ways of playing that would have to be compensated.
  - To check in the simulation: whether switching causes a click, and how long to wait before switching back.

### Group C: Quality of life

#### C1. BPM from the tag

- **Stock behaviour:** SC measures the BPM. It shows whole numbers and folds them into 76 to 150, so a song with 170 BPM appears as 85 **[run]**.
- **Proposal:** If the tag contains a BPM value, show that one, corrected by the tempo.
- **Notes:** The tag is already read for artist and title since 1.1.002, and the way from MD to SC exists.

#### C2. Playlists and play history

- **Playlists:** Read M3U and M3U8 files in the browser. A playlist can be shown in the same way as the folders since 1.1.004.
- **History:** Add every song that was played for a minimum time to a file on the card. No clock was found in the unit, so sessions are numbered. Depends on C6.

#### C4. Memory for new settings

- **Done in 1.1.005, only simulated:** [how it works](docs/modifying.md#settings-and-pitch-bend).
- **Proposal:** Keep new settings (cue behaviour, pitch bend, slip and so on) in the unused 32-bit word of the settings memory, and offer them in a menu.
- **Notes:**
  - It needs no writing to the card, and the settings survive going back to the original firmware, which keeps the word as it is.
  - After INITIALIZE all bits are 1. This has to mean "default".

#### C5. Safer updates

- **Stock behaviour:** The boot loader installs the files without checking them. It ignores read errors of the card and still reports success. A file of 64 KB or less, for example one that was cut off while copying, is written over the boot loader itself **[run]**. All other failed updates can be repeated.
- **Limit:** A check before erasing would have to be in the boot loader, which must not be changed. The same protection is possible around it:
  1. **Check of the update card** (F13). A function of the running firmware reads both files from the update card and compares size and checksum, before the user starts the update.
  2. **Check of the installed firmware** (F14). MD and SC compare their flash with a checksum at start-up and show the result next to the version.
- **Already there:** version and build code at start-up, `update-card.img`, a [documented way back](docs/rollback.md).
- **Before giving it to other owners:** The files contain Panasonic's program. A patch that is applied to the original files avoids distributing it.

#### C6. Safe writing to the music card

- **Done in 1.1.005, only simulated:** [how it works](docs/modifying.md#storing-on-the-card).
- **Why:** A2, the play history, a log for E1 and saving in E2 all need it. The new card driver contains no write command, on purpose, and the original file code only knows cards up to 2 GB.
- **Proposal:** Write only inside one file of fixed size that already exists on the card.
  - Creating it is a separate step, on a PC or once in the unit.
  - Later only its contents are overwritten. The file system, and with it the music, is not touched.
  - Every record exists twice, with a number and a checksum. If the power fails while writing, the older copy is still valid.
- **Risks:** An error in the driver can damage the card, so it needs the same tests as the read path, and its first trials on the turntable should use a card with copies. While a song plays, writing and reading share the card.
- **Difference to backlog F6:** That is saving sample pads and panel data as ordinary files on large cards, which needs a file system with full write support.
- **Decided on 25 December 2026:** The firmware may write to the music card, in a folder `SLDZ1200`. Decided on 26 December 2026: the unit creates the folder and its files itself, after a question when the card is inserted. Copying them from a PC would have been safer, because the firmware would then never change the file system.

### Group D: Larger projects

#### D1. Better sound with pitch lock

- **Done in 1.1.005, only simulated:** [how it works](docs/modifying.md#new-pitch-lock).
- **Stock behaviour:** The DSP plays pieces of 50 to 200 ms and cross-fades between them over 23 ms. It joins them where the two waveforms cross, without comparing them any further. Panasonic says itself that the result sounds unnatural to some degree. An owner also reports delay and distortion within the ±8 % range, which should be tried on the unit.
- **Proposal:** SC's ARM processor looks ahead in the audio, chooses places where the waveform repeats itself, and puts every kick drum at its exact place. This needs 34 words of changed DSP code, which this project has not done yet, and enough free time on the ARM processor. Methods, results and open questions: [Better pitch lock](docs/pitch-lock.md).
- **Tried in the simulation and dropped:** another length of the cross-fade does not help the kick drums. Pieces twice as long halve the damage, but the kicks then land within 16 to 18 ms instead of 7 to 10.

#### D2. Key shift

- **Proposal:** Change the key in steps of a semitone, without changing the tempo.
- **Notes:** With pitch lock the DSP reads its pieces at exactly normal speed and without interpolation, so this needs new DSP code. Useful only after D1.

### Group E: Selected additions

#### E1. Measurement page and decoder stress test

- **Purpose:** The simulation cannot tell how fast the decoder and the card are on the real unit. A1 and A4 depend on these numbers.
- **Proposal, first version:**
  - **One page during playback:** lowest level of the playback buffer, decode time per frame (average and maximum), sectors that could not be read, longest read time.
  - **Decoder stress test:** decode the selected song as fast as possible without playing it and show the result as a multiple of real time. This gives the limits for A1 directly.
  - **Card test:** read speed in KB/s, in sequence and at random places.
- **Notes:**
  - SC already keeps the buffer level, MD the number of read errors. MD can send its figures the same way as the version text.
  - The original waits for the decoder in steps of 1 ms. For useful times MD has to read its timer.
  - Part of the answer needs no new code: playing 320 kbps at +16 % for a long time (backlog T4).
  - The page can be a build option or be hidden behind a key combination.
- **Later, if needed:** platter values, a log file on the card (C6), and the place of the last fault. Today a fault restarts the chip without a trace.

#### E2. Sampler screen with loading of single pads

- **Purpose:** Turn the sampler from a recorder of the current song into a pad player that can take any sound from the card.
- **Stock behaviour:** Four pads with 32 s together, recorded from the current song. Up to two play together with it. They are saved and loaded only as a set of four, not while a song is playing, and are lost at power-off. The [file format](docs/files-on-card.md) is known: the sounds are WAV files with 16 bits, stereo, 44.1 kHz, so files from a PC should load if they have the right names (backlog T11).

**Stage 1: overview and loading (F23).** No writing to the card.

- An overview of the four pads: name, length, play mode, level, and seconds used and free.
- Choose a pad, choose a song or sound in the browser, and load it into this pad only. Ask before a filled pad is replaced.
- **Way to do it:** SC already fetches the sound at stored cue points in other songs while one is playing **[run]**. A pad could be filled in the same way. This would work on large cards and also for MP3 files, without the original file functions.
- **Expected time:** At 320 kbps the decoder has only about half of its speed to spare while a song plays, so 4 s for a pad would take 8 s or more. In pause it is much faster.
- **Memory:** 32 s in total remain the limit. Every pad takes up whole seconds. The original already closes gaps when a pad is erased.

**Stage 2 (F24).**

- Kits: a small record with four sounds and their settings, and recordings that survive power-off. Both need C6 or F6.
- Audition before loading. It will be heard at the main output too, because headphones and line output share one signal. Only DIGITAL OUT could carry a different one (backlog F36). It would use free pad memory.
- Editing with a picture of the waveform. Start, end and level are stored as values, and the sound stays complete.

**Controls** are open and must fit the browser. Starting points: SAMPLE EDIT for the overview, LOAD in S.PADS mode for the browser, EXECUTE to load.

**Precedents:** Akai's MPC browser has an audition with its own level. Roland's MV-8000 plays a sound while a key is held and asks before it replaces an assigned pad.

## 5. Dropped or already there

A3, C3 and D3 are dropped completely, and their IDs are not used again. Of the others, the rest is still in section 4.

| Proposal | Why |
|---|---|
| A3, more than 32 s of samples | SC's memory is full. More time for pads would shorten the cue buffers, which make cue points start at once. Loading and saving WAV files is part of E2 |
| B4, ±100 % range | The panel's message for the tempo can only express up to 63.99 %, and at 320 kbps the decoder reaches only 1.5 of the necessary 2 times real time |
| C1, title and artist | done in 1.1.002, seen on the turntable |
| C3, selectable auto cue level | exists: eight steps from -36 to -78 dB in the FUNCTION menu |
| C3, warning at the end of a song | exists: the last 30 s for card and audio CD, the last 7 s for MP3 discs |
| C4, settings as a text file on the card | not necessary, the unit has room for them |
| C5, check before erasing | would have to be in the boot loader, which must not be changed. Replaced by two other checks |
| D3, torque and start-up of the platter | No control for this was found. SC can switch motor, reverse and free wheel on and off, and the panel processor sets the speed reference. The rest seems to be fixed in the motor electronics |
| E1, six pages, memory figures | reduced to what other proposals need. The new code uses fixed memory, so there is nothing to watch |

## 6. Suggested order

1. **Tests that need no new code:** T4 and T9 in the backlog.
2. **Small and independent:** B5, B4, C5, C4, C1, E1.
3. **With numbers from the turntable:** A1; also B3.
4. **Card writing:** C6, then A2.
5. **Larger work:** B2, B1, E2 stage 1, WAV.
6. **Perhaps:** the rest.

The priorities that count now are those in the [backlog](docs/backlog.md#features). The owner changed them on 25 December 2026.

## 7. Questions

### Still open

| Question | How to answer it |
|---|---|
| How fast is the decoder on the real unit? | T4, then E1 |
| How fast does the new driver read from the card? | E1 |
| Which keys or combinations are free for slip and loops? (pitch bend: TYPE - and +) | analysis of the main screen's key handling |
| Does a WAV file from a PC load as a pad? | T11 |

### Answered since revision 2

| Question | Answer |
|---|---|
| Size and division of the memory | SC 16 MB, about 95 % audio buffers; MD 8 MB, about 1.5 MB free |
| Can the firmware write to the card? | Not to large cards; see C6 |
| May the firmware write to the music card? (C6) | Yes, in a folder `SLDZ1200` |
| How do the folder `SLDZ1200` and its files get onto the card? (C6) | The unit creates them, after a question |
| What should the cue pads do when the song changes? (A2) | They follow the song; the cue bank stays for the whole card |
| Display | 1 bit per dot; the whole picture of 2,048 bytes is sent every time. The time this takes is not known |
| Is the panel processor's program replaced? | No, but SC sends it a patch at every start |
| Update path and recovery | the original boot loader; can be repeated after a failure. See [firmware update](docs/firmware-update.md#recovery) |
| Links between the processors | 31,250 baud to the panel, 281,250 baud between SC and MD, audio on a line of its own. Enough for the figures of E1 |
| Format of the sample pad files | known, see [files on a card](docs/files-on-card.md) |
| Do headphones and line output carry the same signal? (was backlog T10) | Yes, by the circuit diagram; not tried on the unit. DIGITAL OUT could carry a different one, see [Outputs](analysis/notes/sc_misc.md#outputs) |

## 8. References

The project's own documentation takes precedence over these sources; its sources are listed in [docs/sources.md](docs/sources.md).

- Panasonic, "FAQs on Direct Digital Turntable SL-DZ1200" (questions): https://av.jpn.support.panasonic.com/support/global/cs/audio/faq/DZ1200_faq.html
- Panasonic, "FAQs on Direct Digital Turntable SL-DZ1200" (answers): https://av.jpn.support.panasonic.com/support/global/cs/audio/faq/answer.html
- SL-DZ1200 operating instructions (scan): https://archive.org/download/manualsonline-id-81f924c1-5357-41f0-aa63-d81244976940/81f924c1-5357-41f0-aa63-d81244976940.pdf
- SL-DZ1200PP/EB/EG/EP/GN service manual (transcription): https://manualzilla.com/doc/6001086/sl-dz1200pp-sl-dz1200eb-sl-dz1200eg-sl
- Same service manual on ManualsLib: https://www.manualslib.com/manual/859747/Technics.html
- SL-DZ1200 manual summary with tempo ranges, cue memory and sample time: https://www.notice-facile.com/en/manual/104411/panasonic+sldz1200-_f
- Retail specification listing (formats, bitrates, sampling rates): https://www.ecrater.com/p/1006766/technics-sldz1200
- Audiofanzine, Technics SL-DZ1200 owner reviews: https://en.audiofanzine.com/tabletop/technics/SL-DZ1200/

Design precedents cited in E2:

- Akai Pro, "Understanding the MPC's Browser": https://support.akaipro.com/en/support/solutions/articles/69000871930-akai-pro-mpc-series-understanding-the-mpc-s-browser
- Roland MV-8000 owner's manual, Quick Assign screen: https://www.manualslib.com/manual/142007/Roland-Mv-8000.html?page=363
