# Backlog

Open bugs, tests and ideas for the modified firmware. Finished work is in the [changelog](../CHANGELOG.md); results from the turntable are in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit).

* **ID:** B = bug, T = test on the turntable, F = feature, D = development tool. Numbers are never used again.
* **Priority:** 1 = next, 2 = later, 3 = perhaps.
* **Status:** open, in work, simulated (solved, but only seen in the simulation), confirmed (seen on the turntable), done (development tools), dropped.

## Bugs

| ID | Priority | Status | Bug | More |
|---|---|---|---|---|
| B2 | 2 | simulated | An old panel file on the card hides newer cue points. Defect of the original. Done in 1.1.006: MD hands the file out only if it belongs to the songs that are on the card now | [Defects of the original](settings.md#defects-of-the-original) |
| B3 | 3 | open | MP3 discs of equal length share their cue points. Defect of the original | [Defects of the original](settings.md#defects-of-the-original) |
| B4 | 3 | open | A change in the last moment before a medium is removed can be lost. Defect of the original | same |
| B5 | 3 | open | While a card is being started, MD answers other questions up to 0.75 s late (the limit is 0.5 s). SC repeats them, so nothing is lost. If a card with many songs is exchanged just while it is being started, a request for audio is accepted up to 1.8 s late. Since version 1.0, only seen in the simulation **[run]**. Counted for 1.1.006: 5 answers of more than 0.5 s in 100 runs of 15 s with random card changes, the same as in 1.1.005. Not worth a change of the lock, which could do more harm | lock in `mount()`, [`commands.c`](../mod/src/commands.c) |
| B7 | 1 | simulated | The new pitch lock took too many sounds for kicks when it started in the middle of music, for example at a cue point. In 1.1.006 and 1.1.007, not in 1.1.005: `begin()` set the sum of the last 28 levels to 0 although these levels were not 0. Done in 1.1.008; the part `middle` of [`test_pitch.py`](../mod/test/test_pitch.py) shows it. To be tried: T29 | [Real music](pitch-lock.md#real-music) |
| B8 | 1 | simulated | The new pitch lock is not always in charge. The owner reports with 1.1.008 that it works beautifully about 80 % of the time, but not consistently. In the simulation, the original makes the jumps for 3 to 5.4 s after a jump to a new place at 320 kbps, because the new one waits for 1.5 s of music ahead, and for about a second after a correction by hand of more than 7 to 11 %. Whether this is what the owner hears is not known. Done in 1.1.009: 0.3 to 0.7 s after a jump to a new place, 0.6 s with a correction by hand. To be tried: T31 | [Where the original is still in charge](pitch-lock.md#where-the-original-is-still-in-charge) |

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
| T19 | 1 | open | [Time box as progress bar](modifying.md#time-box-as-progress-bar) of 1.1.005: a song and an audio CD, search in both directions, remaining time, cue pads and a loop | the time stays readable at the edge between dark and bright; marks and numbers are inside the round window; the last 30 seconds flash |
| T20 | 1 | open | [Settings page and pitch bend](modifying.md#settings-and-pitch-bend) of 1.1.005: open the page, change PITCH BEND, hold TYPE - and + while a song plays, switch off and on | the page is readable; the tempo changes at once and comes back; the setting is kept |
| T21 | 1 | open | An exFAT card in 1.1.005, best a new SDXC card with songs in folders | songs, folders, titles and playing as with FAT32 |
| T22 | 2 | open | A card with more than 999 songs, 1.1.005 or later: how long until it is ready, browser, number on the main screen, from song 999 to 1,000. The owner has tested a card with 1,500 songs (31 December 2026). Missing: the result of each of these points, and the version | all songs can be chosen; the pause between 999 and 1,000 is written down |
| T23 | 1 | open | [Cue points for each song](modifying.md#cue-points-for-each-song) of 1.1.005, **with a card whose music exists elsewhere**: YES, set pads and a loop in two songs, change between them, switch off and on, then check the card in a PC (`chkdsk E:` without `/f`) | every song has its own points; the PC finds no errors; all songs are still there |
| T24 | 2 | open | [New pitch lock](modifying.md#new-pitch-lock) of 1.1.006 with PITCH LOCK: NEW (TEST). Confirmed on 27 December 2026: it "works beautifully". Missing: an audio CD, and the figures, best together with T4. After some time on the main screen, open the measurement page and write down the last row: `LOOP` and `MAX` (the first number counts the main screen, too), `JUMPS` and `LATE`, `NEW` and `LOAD` | `LATE 0`, `NEW` above 90 %; keys and display as quick as before |
| T25 | 1 | open | [DIGITAL OUT](modifying.md#digital-output) of 1.1.006: a card with MP3 and WAV files, connected to a mixer or recorder with a coaxial digital input; then a disc, if possible with the original output as a comparison | the same sound as on LINE OUT, with pads; nothing changes on LINE OUT |
| T26 | 2 | open | [Damaged file](modifying.md#damaged-files) in 1.1.006: a copy of an MP3 file in which a few KB in the middle were overwritten on a PC | a short silence, then the song goes on; no TRACK ERROR, no bang |
| T27 | 2 | open | Cueing in 1.1.006: cue pads and jumps within a song of 320 kbps, compared with 1.1.005 | at least as quick as before |
| T31 | 1 | open | [New pitch lock](modifying.md#new-pitch-lock) of 1.1.010 (or 1.1.009), best with the songs in which 1.1.008 was not good, at about +6 and -6 %: listen to voices, synths and hats between the kicks, and whether claps and hats are in time; load a song while another one plays; loops of 1 and 4 beats; push and brake the platter; move the tempo slider. Compare NEW with ORIGINAL, and read `NEW`, `LOAD` and `LATE` on the [measurement page](modifying.md#measurement-page) | clearly fewer flaws than with 1.1.008; the same quality right after loading and in loops; `NEW` near 100 %, `LATE 0`; keys and display as quick as before |
| T29 | 2 | open | [New pitch lock](modifying.md#new-pitch-lock) of 1.1.008 with real music, best songs in which kicks still sounded weak or doubled with 1.1.006 or 1.1.007: play them at about +6 and -6 %, start one at a cue point in the middle, and compare NEW with ORIGINAL | Better with 1.1.009, see T31. First report on 27 December 2026: works beautifully about 80 % of the time, not consistently (B8). Missing: when it fails (song, tempo, after loading, in a loop, after a nudge), and `NEW` and `LATE` at that moment. `NEW 100% LOAD 12%` was reported later, without saying how it sounded. Passed if the kicks sound whole and steady; `LATE 0`; keys and display as quick as before |
| T28 | 1 | open | [New pitch lock](modifying.md#new-pitch-lock) of 1.1.007, also possible with 1.1.008: after the update, look at PITCH LOCK on the settings page; play the songs that were used with 1.1.006; choose ORIGINAL, switch off and on, then NEW again | the page shows NEW without having been touched; it sounds at least as good as in 1.1.006; ORIGINAL is kept |
| T32 | 1 | open | The new row of the main screen in 1.1.011, best with 1.1.012: [BPM with two digits](modifying.md#beats-per-minute) and the [key](modifying.md#key-of-the-song), from the usual distance and at all four display angles; a song of which the tempo is known exactly; tempo slider and all ranges; a song without a key in its tag; the two new lines of the settings page | everything can be read; with 1.1.012 the two digits are there at once and follow the tempo slider, and a wrong tag is corrected after a few seconds (with 1.1.011 they come after about 17 s); the key follows the tempo; keys and display do not become slower, also with PITCH LOCK off |
| T33 | 1 | open | [Beat jump](modifying.md#beat-jump) of 1.1.011, together with a second deck or a metronome: TRIM + and - with 16, 8 and 4 beats, with PITCH LOCK on and off, soon after each other, near the beginning and the end of a song, in a loop, in pause | the beat goes on; no click and no gap; the second deck stays together with it after ten jumps |
| T34 | 1 | open | New in 1.1.012. Song browser: BANK + and - in ALL SONGS, in a folder and in the list of folders, also held, while a song plays; then BANK - and + on the main screen. [AIFF files](modifying.md#wav-files) with 16 and 24 bits, best also 48 kHz: play, search, cue pads, +16 % with the measurement page open, in turns with MP3 files | the browser goes from letter to letter without a dropout, and the cue bank stays as it was; on the main screen the keys choose the cue bank as before. AIFF files sound clean, both channels in the right place; `SPEED` stays above 1.16 |
| T35 | 1 | open | [Halo](#f52-halo-as-the-main-screen), the new main screen of F52, as soon as a version with it is installed: a song, a WAV file and an audio CD; read everything from the usual distance and at all four display angles; cue pads, a loop, a beat jump, remaining time, the last 30 seconds; a card with more than 999 songs; take the card out and put it back; then CLASSIC in the menu and back | the small letters (REC, AUTO, REM and the size of the jump, 5 dots high) can be read; the platter mark leaves no trail; nothing is cut by the round frame; keys and platter react as quickly as before; no dropouts |
| T30 | 2 | open | Relay play between the two decks of the owner, with the firmware they have now. The first step for F41. Connect the CONTROL jacks with a 3.5 mm stereo cable while both are off. MODE to TURNTABLE and Auto Cue on, best an audio CD in each. Deck 2 waits at its cue point; on deck 1 a track plays to its end. Then the other way round | the waiting deck starts by itself, in both directions. Written down: the length of the gap, and what each deck shows below DZ1200 when it is switched on |

## Features

| ID | Priority | Status | Idea | Effort |
|---|---|---|---|---|
| F1 | 2 | simulated | Titles from ID3 tags instead of file names | main screen: done in 1.1.002 with F9; song browser: F10 |
| F2 | 2 | simulated | [Going on behind damaged places](modifying.md#damaged-files) in a file, with silence in between. To be tried: T26 | done in 1.1.006 |
| F3 | 1 | simulated | Up to 4,995 songs on a card, see [decisions](#f12-f15-f19-f20-and-f28-decisions-for-11005). To be tried: T22 | done in 1.1.005 |
| F4 | 1 | simulated | exFAT, so that SDXC cards work as sold. Check the patent terms before giving it to anyone else. To be tried: T21 | done in 1.1.005 |
| F5 | 3 | open | SD-Audio on 2 GB cards | one instruction |
| F9 | 1 | confirmed | Artist and title on the main screen, track number below CUE BANK, see [layout](#f9-artist-and-title-on-the-main-screen). Looks right on the unit; the rest is T9 | done in 1.1.002 |
| F10 | 3 | open | Titles from ID3 tags in the song browser, too. All tags would have to be read before sorting, or the list would stay in the order of the file names | medium |
| F6 | 3 | open | Saving sample pads and panel data to large cards. Writes to cards; there is an unfinished [draft](../mod/drafts/README.md) | large |
| F12 | 1 | simulated | [Pitch bend](modifying.md#settings-and-pitch-bend) with TYPE - and +, see [decisions](#f12-f15-f19-f20-and-f28-decisions-for-11005). To be tried: T20 | done in 1.1.005 |
| F13 | 3 | open | Check of the update card by the running firmware, before the update is started. Also finds a cut-off file, which could destroy the boot loader ([C5](../SL-DZ1200-feature-proposals.md#c5-safer-updates)) | small to medium |
| F14 | 3 | open | Checksum of the installed firmware at start-up, for MD and SC ([C5](../SL-DZ1200-feature-proposals.md#c5-safer-updates)) | small |
| F15 | 1 | simulated | Memory and [menu](modifying.md#settings-and-pitch-bend) for new settings, see [decisions](#f12-f15-f19-f20-and-f28-decisions-for-11005). To be tried: T20 | done in 1.1.005 |
| F16 | 1 | confirmed | BPM from the ID3 tag instead of the measured value. The value appears on the unit; the rest is T13 ([C1](../SL-DZ1200-feature-proposals.md#c1-bpm-from-the-tag)) | done in 1.1.003 |
| F17 | 2 | open | Tempo ranges 33 and 50 % for MP3, with an upper limit that depends on the bit rate. At 320 kbps the unit delivers 1.34 to 1.36 times real time: +33 % (1.33) has no margin, +50 % (1.5) is not possible. Lower bit rates still have to be measured (T14). WAV files need no decoder: with 16 bits and 44.1 kHz they arrive 5.8 times as fast as needed, and 1.93 times was the lowest value in the test of those with 24 bits and with 48 kHz. So for them both ranges are possible ([A1](../SL-DZ1200-feature-proposals.md#a1-wider-tempo-ranges)) | small to medium |
| F18 | 2 | open | Selectable cue behaviour, stutter cue. Needs F15 ([B3](../SL-DZ1200-feature-proposals.md#b3-selectable-cue-behaviour-and-stutter-cue)) | small |
| F19 | 1 | simulated | Safe writing to the music card, only above 2 GB, see [decisions](#f12-f15-f19-f20-and-f28-decisions-for-11005). To be tried: T23 | done in 1.1.005 |
| F20 | 1 | simulated | [Cue points and loops for each song](modifying.md#cue-points-for-each-song), see [decisions](#f12-f15-f19-f20-and-f28-decisions-for-11005). To be tried: T23 | done in 1.1.005 |
| F21 | 2 | open | Slip mode, first for as long as the audio is in memory (about 8 s) ([B2](../SL-DZ1200-feature-proposals.md#b2-slip-mode)) | medium |
| F22 | 2 | open | Loop editing: move the end, halve, double. Needs loop points finer than 1/75 s, and a correction of the up to 0.5 ms that the original adds to every pass ([B1](../SL-DZ1200-feature-proposals.md#b1-loop-editing)) | medium |
| F23 | 2 | open | Sampler screen: overview of the pads, loading a single pad from the song browser ([E2, stage 1](../SL-DZ1200-feature-proposals.md#e2-sampler-screen-with-loading-of-single-pads)) | medium to large |
| F24 | 3 | open | Sampler: kits, recordings that survive power-off, audition, editing with a waveform. Needs F23, and F19 or F6 ([E2, stage 2](../SL-DZ1200-feature-proposals.md#e2-sampler-screen-with-loading-of-single-pads)) | large |
| F25 | 2 | confirmed | WAV files as songs. The first card measured is fast enough (1066 KB/s, 205 are needed at +16 %), and a WAV file plays cleanly on the unit; the rest is T12 ([A4](../SL-DZ1200-feature-proposals.md#a4-more-formats)) | 16 bits, 44.1 kHz: done in 1.1.003 |
| F26 | 3 | open | M3U playlists in the song browser, shown like the folders ([C2](../SL-DZ1200-feature-proposals.md#c2-playlists-and-play-history)) | medium |
| F27 | 3 | open | Play history on the card. Needs F19 ([C2](../SL-DZ1200-feature-proposals.md#c2-playlists-and-play-history)) | small |
| F28 | 1 | simulated | [New pitch lock](modifying.md#new-pitch-lock), method D. Works on the turntable in 1.1.006; in 1.1.005 it came too late. Figures are missing (T24). Since 1.1.007 it is called NEW and is on from the start, ORIGINAL stays in the menu (decided by the owner on 27 December 2026), and jumps are shorter. Since 1.1.008 it learns the kick of the song (F40). To be tried: T28, T29 | done in 1.1.007 |
| F29 | 3 | open | AAC and M4A files. Files that use PNS cannot be decoded ([A4](../SL-DZ1200-feature-proposals.md#a4-more-formats)) | medium to large |
| F30 | 3 | open | Key shift. Needs new DSP code; after F28 ([D2](../SL-DZ1200-feature-proposals.md#d2-key-shift)) | large |
| F33 | 3 | open | Faster reading from the card. Not needed for playing. The first step, a smaller read after a jump, is done in 1.1.006 and simulated (T27). The card uses four data lines (seen on the unit), so for more speed the copying has to become faster. Causes and possible changes: [Reading speed of the SD card](card-speed.md) | medium |
| F34 | 1 | simulated | [Track progress](modifying.md#time-box-as-progress-bar) in the time box, see [layout](#f34-time-box-as-progress-bar). To be tried: T19 | done in 1.1.005 |
| F35 | 2 | simulated | [DIGITAL OUT](modifying.md#digital-output) for MP3 and WAV files from the card. For SD-Audio it stays off, as Panasonic intended. The first step for F36: it shows whether the output works on this unit. To be tried: T25 | done in 1.1.006 |
| F36 | 3 | open | Music and sample pads on separate outputs, both in stereo, chosen in the menu: the same on both (default), or music on LINE OUT and pads on DIGITAL OUT, or the other way round, see [settings](#f36-separate-outputs). The headphones always follow LINE OUT. Needs F15 for the menu, F35, new code in SC's DSP program, and a mixer with a coaxial digital input. **Open: whether the DSP has enough time and memory left.** See [Outputs](../analysis/notes/sc_misc.md#outputs) | medium to large |
| F37 | 1 | simulated | More RAM for SC's new code: a smaller heap. Needed for F28, which needs about 35 KB (estimated from the prototype): 33 KB for 3 s of the song in mono at 1/8 of the sampling rate, the rest for the lists of kicks and attacks. All variables of the new code share the 2,110 bytes at `018a2fd0`, which are nearly used up. The original reserves 192 KB for its heap (`018ccb40-018fcb3f`), but only the EEPROM self-test (4 bytes) and `sprintf` (a short text at a time) were found to use it. With 32 KB, as in the development builds from 1.1.005-k on, `018d4b40-018fcb3f` becomes free: 160 KB. One word in flash, the start value of `_memory_size` at `001107ac`: `00030000` becomes `00008000`. Checked with the complete program in the simulator, [`emu_heap.py`](../analysis/scripts/emu_heap.py): in 36 scenarios, among them saving and loading pads and panel data, the original uses at most 48 bytes of the heap and never touches the freed part, nor the internal RAM `4000-7bff`. With rubbish in both places it behaves exactly as before **[run]**. 231 of 841 functions did not run, mostly unused ones; for them there is only the search for addresses. On the turntable, the new pitch lock works with this memory (1.1.006). Missing there: saving and loading pads (T6). See [heap](../analysis/notes/sc_misc.md#11-kernel-and-c-library-in-this-range) | done in 1.1.005 |
| F38 | 3 | open | Shorter start. The main screen appears after about 8 s: 5 s of animation, then DZ1200 with the version for 3 s (1.7 s in the original) **[run]**. The times are single instructions in `ui_startup_screen`, in steps of 96 ms: `0093d67c` and `0093d510` (7, each of the first five pictures), `0093d52c` (12 hex, the last picture), `0093d5c0` (20 hex, DZ1200; already changed by the new firmware). **Open: how early MD answers on the unit.** The version is asked for right after the animation, and without an answer in time `NO ANSWER FROM MD` appears. The time that the version stays readable should not become much shorter | small |
| F39 | 1 | simulated | New pitch lock in loops and after cue pads: what is known about the music stays when the platter jumps to a place that has been analysed already, and the pattern of the kick is always kept. In the simulation it is in charge for 97 to 100 % of the time in loops from half a beat to 4 beats. To be tried: T31 | done in 1.1.009 |
| F40 | 1 | simulated | New pitch lock with real music: a detector that learns the kick of the song, see [Real music](pitch-lock.md#real-music). Measured with 529 songs of the owner. Left for later: breakbeats and other music without a steady kick, and the few songs in which the wrong sound is learned. To be tried: T29 | done in 1.1.008 |
| F41 | 2 | open | Deck sync: two decks connected with a cable at their CONTROL jacks keep their beats together, see [deck sync](#f41-deck-sync). In three steps: start on the beat, match the tempo, hold the beats together. Both decks need the new firmware. First T30 | large |
| F42 | 1 | simulated | New pitch lock: better sound between the kicks. Looks for the cheapest sequence of jumps from kick to kick, and compares bass, middle and treble separately. Asked for by the owner on 27 December 2026. In the simulation with 68 real songs 65 to 95 % fewer flaws in voices, synths and hats, at the same load, see [Between the kicks](pitch-lock.md#between-the-kicks). To be tried: T31 | done in 1.1.009 |
| F43 | 1 | simulated | New pitch lock: claps and hats in time, short fades, missed kicks filled in, in charge while the platter is pushed. Asked for by the owner on 28 December 2026 as "more improvements on the pitch lock". See [Claps and hats in time](pitch-lock.md#claps-and-hats-in-time). To be tried: T31 | done in 1.1.010 |
| F44 | 1 | simulated | Musical key of the song on the main screen, dark letters on a light box, from the tag, see [details](#f44-to-f46-key-exact-bpm-and-beat-jump). To be tried: T32 | done in 1.1.011 |
| F45 | 1 | simulated | Exact BPM with two digits after the dot, such as `125.30`, measured with the kick detector of F40, see [details](#f44-to-f46-key-exact-bpm-and-beat-jump). To be tried: T32 | done in 1.1.011 |
| F46 | 1 | simulated | Beat jump with TRIM - and +, with an indicator on the main screen, see [details](#f44-to-f46-key-exact-bpm-and-beat-jump). To be tried: T33 | done in 1.1.011 |
| F47 | 2 | simulated | [Song browser](modifying.md#song-browser): BANK - and + jump to the previous and next first letter, in the list of folders, too. To be tried: T34. The list goes folder by folder, so in ALL SONGS a letter comes again in every folder. MD looks for the place, because SC knows only the names around the selected one. The original ignores the two keys while the browser is open **[run]** | done in 1.1.012 |
| F48 | 2 | simulated | [AIFF files](modifying.md#wav-files) as songs (`.aif`, `.aiff`): 16 or 24 bits, 44.1 or 48 kHz, as with WAV files. AIFF-C only if it is not compressed. A card that already contains such files changes its track numbers and its identity, and cue points stored in the unit for the whole card are not found any more. To be tried: T34 | done in 1.1.012 |
| F49 | 3 | open | FLAC files as songs: 16 or 24 bits, 44.1 or 48 kHz. **Open: whether MD's ARM processor (54 MHz) is fast enough.** It has to deliver more than 1.16 times real time for +16 %. For comparison: WAV files with 24 bits and with 48 kHz, which are only converted, reach 1.93 on the unit. So the first step is a decoder alone, measured in the simulation and then with the decoder test of the [measurement page](modifying.md#measurement-page). The rest only if that is fast enough: jumps within a song (the blocks differ in size), artist, title, BPM and key from FLAC's own kind of tag, damaged files. MD has room: about 1.5 MB of flash and 0.8 MB of RAM are free in 1.1.010. The card is no limit, because the files are smaller than WAV files. The same change of track numbers as with F48 | large |
| F50 | 3 | open | Store the measured tempo of F45 with the song in `POINTS.DAT`, where 32 bytes for every song are still unused. Then the two digits are there at once the next time. The unit would write to the card once for every new song, not only after changes of cue points, so the owner has to decide. Not for now (owner, 29 December 2026), perhaps later. Less useful since F51. Every change there needs `test_storage.py` | small |
| F51 | 1 | simulated | BPM with two digits from the first moment: the value of the tag times the tempo, corrected as soon as the measurement knows better. Asked for by the owner on 29 December 2026. To be tried: T32, see [details](#f44-to-f46-key-exact-bpm-and-beat-jump) | done in 1.1.012 |
| F52 | 1 | open | Halo as the main screen: large time in the middle, artist and title above it, the song as a ring around everything, a mark that turns with the platter. Shows everything that the main screen of 1.1.012 shows. Chosen by the owner on 31 December 2026 for the next version, see [plan](#f52-halo-as-the-main-screen). To be tried: T35 | medium to large |

Details: [Possible next steps](modifying.md#possible-next-steps) for F2 to F6 and F10, [feature proposals](../SL-DZ1200-feature-proposals.md) for F12 to F30. The IDs in brackets are those of the proposals and have nothing to do with the numbers of this page. What was dropped is listed [there](../SL-DZ1200-feature-proposals.md#5-dropped-or-already-there), too.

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

### F12, F15, F19, F20 and F28: decisions for 1.1.005

Version 1.1.005 contains all features of priority 1 that were open: F4, F12, F15, F19, F28 and F34. F20 comes with them as the first use of F19, F3 was added later, and F37 is needed for F28. Decided by the owner on 26 December 2026:

| ID | Decision |
|---|---|
| F3 | Left to the recommendation: one long list, inside in blocks of 999 songs. Folders stay a matter of the browser and do not become albums, because the unit has no key for them. A card with up to 999 songs keeps its numbers and its stored points |
| F12 | TYPE - and + slow the song down and speed it up while they are held. In the original they do nothing on the main screen unless VINYL SIM or DYNAMIC FX is on **[run]**. With an effect on they keep choosing its type, and there is no pitch bend |
| F15 | The new settings follow AUTO CUE LEVEL and CONTRAST in the FUNCTION menu (hold DISPLAY ANGLE/FUNCTION for two seconds) |
| F19 | The unit creates the folder `SLDZ1200` and its files itself. It asks when a card without the folder is inserted, with YES and NO, and asks again at the next insertion after NO |
| F20 | The cue pads and the loop always follow the song; a song without stored points starts with empty pads. A pad can then no longer jump to another song. The old behaviour stays available in the menu |
| F20 | The ten places of the cue bank stay as they are, for the whole card, so jumping to another song is still possible with them |
| F28 | Built in, but the original method stays active until the new one is switched on in the menu. The free time of SC's processor is shown on the unit. Changed on 27 December 2026, after the test on the turntable: the new one is on from the start |

Added while building, not decided by the owner: a pitch bend of 2 %, adjustable in the menu; storing only on cards above 2 GB, because the original's own file system for sample pads would otherwise give away clusters that are in use.

To watch out for:

* Creating files changes the file system of the music card, FAT32 and exFAT. The first trials on the unit need a card with copies.
* After NO, with a write-protected card or a full one, the cue points work as in the original.
* A cue pad starts at once only when its 6 s of audio are in SC's memory. After a song change, four pads need 24 s of audio besides the song that is playing. At 320 kbps (1.36 times real time) that takes about a minute (estimated).
* The word for the new settings is all ones after INITIALIZE, which has to mean the default for every setting.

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

### F41: deck sync

Idea of the owner, who has two SL-DZ1200, on 27 December 2026. Nothing has been built or tried. What follows was read from the code, the owner's manual and the schematics of the service manual.

The leading deck sends a short pulse at every beat. The other one compares the pulses with its own beats and changes its speed a little until they match. The cable is the one for relay play, a 3.5 mm stereo cable without an adapter. Steps, each of them useful alone:

1. **Start on the beat:** after PLAY, the deck starts at the next beat of the other one.
2. **Match the tempo** to the other deck.
3. **Hold the beats together** while both play.

What is there already:

* **Pulse:** for relay play, SC sends `90 25 7F` to the panel processor (property `4009`). This is probably what makes the pulse, but it is not proven. The other deck reports a pulse as code 25, switch `4008`, see [key codes](protocols.md#key-codes). So a first version may need no new code in the panel processor.
* **Beats:** the detector of F40 puts 96 to 98 % of the kicks within 2 ms of the right place **[run]**, and it knows them before they are played.
* **Speed:** `vn_tempo` in [`settings.c`](../mod/sc/settings.c), made for the pitch bend, can also make small corrections.

To watch out for:

* The panel processor looks at the CONTROL jack only every 12 ms. That is too coarse for a single beat, so many have to be averaged. More exact: an interrupt in the [panel patch](protocols.md#panel-patch). The two pins, P83 and P84, have their own (INT1 and INT2), and the patch does not use them.
* A deck that is paused at a cue point in TURNTABLE mode starts at every pulse, as in relay play. That has to be prevented. While it plays, the original ignores the pulses.
* The detector runs only with PITCH LOCK on and set to NEW, and not while the platter is moved by hand. Sync needs it with PITCH LOCK off, too.
* The BPM alone is not enough. Rounded to a whole number, it can be wrong by up to half a beat after a minute.
* Without a steady kick there is nothing to compare. The detector also does not know which beat is the first of a bar.
* Sync has to let go while the platter is moved by hand.
* The jack is connected to the 3.3 V supply through diodes. Never feed 5 V into it.

Open: how long the pulse is and whether one can be sent at every beat, how to choose the leading deck, which key switches sync on, and which firmware the second deck has.

### F44 to F46: key, exact BPM and beat jump

Chosen by the owner from a list of ideas on 29 December 2026, together with F47 to F49. Done in 1.1.011, only simulated so far. Left for later, if the owner wants it: storing the measured tempo on the card (F50).

**Layout:** chosen for all three from mockups on 29 December 2026. Rows and columns are counted from 0 at the top left of the 128 x 128 picture; everything not listed stays where it is.

| Rows | Columns | Contents |
|---|---|---|
| 82 to 93 | 10 to 32 | whole BPM in font 15 (8 x 12), cells from columns 9, 17 and 25. A 1 as the first of three digits is one dot further right. Below 100 BPM the first cell stays empty (not in the mockups) |
| 81 to 85 | 35 to 45 | the word BPM, 3 x 5 dots per letter |
| 92 to 93 | 35 to 36 | dot of the BPM |
| 87 to 92 | 38 to 46 | the two digits after it, in the small font of the song browser |
| 82 to 92 | 52 to 72 | light box with the key, always filled. These columns are for three characters; two need 55 to 69, one 58 to 66 |
| 84 to 90 | from 54, 57 or 60 | the key in font 3 (6 x 8), dark, with 2 dots of light around the letters |
| 82 to 93 | 77 to 109 | tempo in font 15, tighter than today: cells of the digits from columns 83, 91 and 102, dot at 100 to 101 (rows 92 to 93). A 1 as tens digit is one dot further right. The digits keep their places, only the sign moves: 6 columns wide, it ends at column 90 without tens, at 85 before a 1, otherwise at 82 |
| 82 to 93 | 77 to 109 | the same with RANGE at 8 %, where the original shows two digits after the dot (not in the mockups): cells from columns 83, 94 and 102, dot at 92 to 93, sign up to column 82. As wide as `-50.0` |
| 82 to 88 | 111 to 117 | `%` of the original, one dot further right |
| 95 to 103 | 20 to 37 | REC, one row higher than today |
| 95 to 103 | 43 to 64 | box with the size of the jump, `<16>` in the small font of the song browser. For about a second after a key it is filled and shows `+16` or `-16` |
| 95 to 103 | 70 to 108 | AUTO CUE, one row higher than today |

Checked with the mockups, 66 ways to write a key at five tempos: at least 4 dots stay free on both sides of the key box, and everything is inside the visible circle. How readable it is can only be seen on the turntable.

To watch out for:

* The original draws the tempo with 8 dots for every character, also for the dot. So the new spacing has to be drawn by the new code. The time for that has not been measured.
* A filled REC or AUTO CUE box means "on". The key box is always filled, like the label MP3 of the original.

Chosen while writing the code, not confirmed by the owner:

* While a loop runs there is no beat jump. The jump box disappears then, and REC and AUTO CUE stay in place. In the mockup they moved.
* A song without a key in the tag has no key box. With CD selected the row stays as in the original.
* The key is the one that is heard. `Gm` or `6A` can be chosen on the settings page, `Gm` at first.
* The jump has 16 beats at first; 2, 4 and 8 can be chosen there, too.

**F44, key:**

* It is in the ID3 tag (`TKEY`), which MD already reads for artist, title and BPM. All 529 test songs of the owner have it, written like `Gm`, `Dbm` or `D#m`. Other programs may write `8A` there.
* With PITCH LOCK off, the key moves with the tempo, by a semitone for about 6 %. At +16 % it is 2.6 semitones higher, at -16 % 3.0 lower. With PITCH LOCK on it stays.

**F45, exact BPM:**

* The tags do not help: all 529 songs have whole numbers there. The original also measures whole numbers only.
* The detector of F40 puts 96 to 98 % of the kicks within 2 ms of the right place **[run]**. With that scatter and an exact tempo, two digits after the dot need about 30 s of music (calculated). The list of kicks covers only 5.9 s, so the measurement has to be continued from one list to the next.
* Until then, 1.1.011 shows the whole number from the tag without a dot. Changed by the owner on 29 December 2026 (F51): the tag times the tempo at once, with two digits. The first measurement, which comes after 3 to 5 s in most songs, replaces it if it differs by 0.1 or more; the final one always. With the kicks of 180 real songs (50 s each, 80 of them not used before), 167 are right at once and 178 in the end. Of the 12 that are corrected, 10 are right after 3 to 18 s, the other two after about 40 **[run]**. Without a value in the tag, the whole number of the original stays until then.
* Measured with the kicks that 1.1.010 finds in 100 real songs, 50 s of each: 92 show digits, 91 of them exact to 0.01, one is 0.02 beside. They come after 17 s in most songs, 48 at most. The other 8 show none in that time, because there is no steady kick or none was learned **[run]**.
* The result is remembered for the last 64 songs until the unit is switched off, see F50.
* With PITCH LOCK off the detector runs only until the tempo is known. F41 could use it in the same way. SC's internal RAM is nearly full: about 250 bytes are left.
* Without a steady kick, the tag or the original's measurement remains.
* It also helps F41 and F22, for which a whole number is not exact enough.

**F46, beat jump:**

* TRIM - and + do nothing on the main screen, also with a loop **[run]**. (An earlier note said that they move the points of a loop. That was wrong.) F22 may want the same keys for loops.
* Forward, a jump is only immediate within the music in memory, normally more than 8 s. 16 beats at 125 BPM are 7.7 s. If the music is not there, the jump is made as soon as it is, within 3 s, otherwise not at all. After 16 beats the memory needs about 20 s at 320 kbps until the next 16 are possible (calculated).
* The original counts positions in 1/75 s, so it would land up to 7 ms beside the beat. The DSP can go to any sample. With its real program the jump is exact to about 10 samples (0.2 ms), with a pause of about 2 ms **[run]**. What is missing is added to the next jump.
* The new pitch lock should stay in charge after the jump, as it does after a cue pad since F39.

### F52: Halo as the main screen

Chosen by the owner on 31 December 2026 from several rounds of mockups, as the main screen of the next version. Nothing has been built yet. The mockup draws the exact dots: screen `halo` in the part `Deck` of the owner's canvas "SL-DZ1200 Orbit with plain rings". Its board "Halo in fifteen situations" shows the special cases.

**Layout.** Rows are counted from 0 at the top of the 128 x 128 picture, everything is centred, radii are measured from the middle (63.5, 63.5).

| Rows | Contents | Height of the letters |
|---|---|---|
| 21 to 28 | song number and number of songs, `02/07`. If that is wider than 42 dots, as with 1,000 songs or more, the number of songs is smaller; room for `9999/9999` | 7 dots, 5 for the smaller part |
| 30 to 36 | artist. Without one, the title gets these rows, too | 7 |
| 39 to 50 | title; if the large letters are too wide, the small ones | 10 or 7 |
| 53 to 76 | minutes and seconds. From ten minutes on narrower digits, rows 57 to 76 | 24, 20 |
| 53 to 76, on the right of it | CD or SD on a light plate (53 to 61), REM with remaining time (63 to 67), frames (70 to 76) | 7, 5, 7 |
| 79 to 87 | BPM with two digits, key on a light plate, tempo | 7 |
| 89 to 97 | REC, size of the beat jump, AUTO: framed, or filled while they are on | 5 |
| 100 to 106 | BANK and its number | 7 |

| Radius | Contents |
|---|---|
| 47.5 to 50 | the loop, as a bar from its beginning to its end |
| 51 to 57 | the song, clockwise from the top. What is left is a full bar, what has been played a line of 1.5 dots. A bar of 3 dots across it shows the place |
| 49 to 57 | cue pads: light discs with dark numbers of 3 x 5 dots. One that is pressed grows by a dot for a moment |
| 58.5 to 61.5 | the platter mark, 9 % of a turn, once around in 1.8 s of music. It moves at every half beat |

**Decided by the owner:** Halo becomes the main screen; everything that 1.1.012 shows stays; no line around the platter mark; room for 9999 songs; it has to fit into the processor time and memory of the unit.

**Recommended, the owner has not decided yet:**

* The present screen stays in the menu, MAIN SCREEN: HALO or CLASSIC, with HALO at first. As with the new pitch lock, there is a way back without another update if something cannot be read.
* MP3 discs keep the present screen, because the lengths of their songs are not known in advance and the ring would stay empty. Audio CDs get Halo.
* Full bar with the platter mark on, artist and title from the tag as today. The mockup also offers 48 equal bars, no mark, and the file name.

**How it can be built** (tried with the original main screen in the simulator **[run]**, not with new firmware):

* The original keeps running for keys and states, but draws into a hidden buffer. All its drawing goes through the pointer `lcd_draw_buffer` (`018a2fc0`), so the pointer is changed before `ui_main_screen` and set back behind it. Then not a single dot reaches the visible picture while a song plays, at REMAIN, tempo, REC, AUTO CUE and a new song.
* The position (property 6) stands still while the original has its turn. Otherwise it goes on drawing its time box in the hidden buffer: in 4 s of music 600,000 dots and 308 requests for a new picture, with this trick 74,000 and 14.
* Halo draws only what changes: 2.3 ms for each picture, 2.7 at most. With 6 pictures a second and 19.5 ms for turning and sending each of them, that makes 13 % of the processor; the present screen takes 32 %. Not included: calculating the positions, waiting for the display, and what is left of the original's drawing.

| Memory of SC | Free in 1.1.012 | Needed |
|---|---|---|
| flash up to the next sector | 12,720 bytes | letters 2,300, table for one eighth of the ring about 1,000, code 5,000 to 7,000 (estimated) |
| internal RAM | 248 bytes | 236 for the two drawing loops |
| end of the former heap | 33,796 bytes | 16,384 for the hidden buffer |

**To watch out for:**

* A whole picture takes 117,000 instructions, and the test allows 60,000 for one pass of the main loop, because keys and platter wait for it. So it has to be drawn in at least two passes. An update takes 25,500 at most.
* When the screen is opened or a medium is removed, the original also writes to the visible picture directly (`lcd_clear`, `lcd_load_background`). Halo has to draw everything again after that.
* Messages: NO SD CARD, PLEASE WAIT, REPLACED OLD PANEL DATA and others come from the original. The mockup has a place only for PLEASE WAIT. Safest: as long as there are no numbers to show, the original's picture stays visible.
* Internal RAM is full afterwards. If Halo needs more fast code, the loops of the present screen (536 bytes) have to share their place with it.
* The letters of the mockup lack some signs that occur in names, for example `"`, `;`, `=`, `@`, `[`, `]` and `~`. They come from the fonts Tiny5, Jersey 10 and Archivo. Their licence (SIL OFL) allows this use, but its text has to be added to the repository.
* `REM`, REC, AUTO and the size of the jump are only 5 dots high, and the display is slow. Only the turntable can show whether they can be read and whether the mark leaves a trail.
* T9, T19 and the first part of T32 are about the present screen. With Halo they only matter for CLASSIC.

**Steps:**

1. The mockup's screen and letters go into the repository as the model, with a script that makes the tables for SC from them.
2. Hidden buffer and frozen position, with the present screen unchanged on top. All tests have to give the same pictures as before.
3. `halo.c` draws the new screen; what [`mainscreen.c`](../mod/sc/mainscreen.c) knows about names, BPM, key, jump, pads and loop is used by both.
4. The setting MAIN SCREEN, if the owner wants it.
5. Tests: a new one compares Halo dot by dot with the model in all situations; the others run with CLASSIC, too; `test_whole.py` measures the time and checks that the new pitch lock still gets enough of it.
6. Build of the next version, after the owner has seen the list of open items.

## Development tools

| ID | Priority | Status | Task |
|---|---|---|---|
| D1 | 2 | done | Pictures of the card messages (`NO MP3 FILES ON THIS CARD`, `NO FILE SYSTEM`, `READ ERROR`): [`pictures.py`](../mod/test/pictures.py), with the complete SC and MD programs |
| D2 | 3 | done | Pictures of the menus and of a playing track: also [`pictures.py`](../mod/test/pictures.py) |
| D3 | 1 | confirmed | Measurements on the turntable: a page with buffer level, decode time and read errors, a decoder stress test and a card speed test ([E1](../SL-DZ1200-feature-proposals.md#e1-measurement-page-and-decoder-stress-test)). Done in 1.1.003, see [measurement page](modifying.md#measurement-page); page, decoder test and card test work on the unit. The remaining numbers come from T14, and F17 depends on them |
| D5 | 1 | done | Tests in real time. Until 1.1.005 they only counted instructions, and so nobody saw that the new pitch lock was too slow. [`clocks.py`](../mod/test/clocks.py) knows the clocks of every instruction and access, [`test_whole.py`](../mod/test/test_whole.py) runs the complete SC program with them. The waiting times of the memory are partly estimated; `LOOP` from T24 will show how good they are |

## Keeping it up to date

* New item: next free number in its table. For a bug, write down the version, what was done and what happened.
* Only a report from the turntable makes a bug or test "confirmed". Record the report in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit) first.
* Remove a bug or feature when it is confirmed and in the changelog, and a test when its result is recorded.
