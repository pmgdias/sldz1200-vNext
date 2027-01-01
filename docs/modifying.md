# Changing the firmware

How to change the v2.3 firmware, shown with three changes that already exist as code in [`mod/`](../mod/README.md):

1. MP3 up to **320 kbps** instead of 192,
2. **ordinary MP3 files from the SD card**,
3. **cards larger than 2 GB** (SDHC and SDXC, with FAT32 or exFAT).

The display shows [which firmware is running](#which-firmware-is-running) when the unit is switched on.

> **Status: this page describes version 1.1.013, which has only been simulated, like 1.1.009 to 1.1.012. 1.1.008 and all versions from 1.0 to 1.1.006 have been running on a real turntable** (December 2026); 1.1.007 has not been reported. New in 1.1.009: the [new pitch lock](#new-pitch-lock) sounds better between the kicks, takes over sooner, and works in loops. New in 1.1.010: claps and hats are in time as well. New in 1.1.011: BPM with [two digits after the dot](#beats-per-minute), the [key of the song](#key-of-the-song), and a [beat jump](#beat-jump) with TRIM. New in 1.1.012: the two digits at once, [AIFF files](#wav-files), and BANK - and + in the [song browser](#song-browser). New in 1.1.013: another main screen, [HALO](#main-screen-halo). With 1.1.008 the new pitch lock works well there about 80 % of the time, but [not always](pitch-lock.md#where-the-original-is-still-in-charge). New in 1.1.008 is that the [new pitch lock](#new-pitch-lock) learns the kick of the song. New in 1.1.007 are shorter jumps of the [new pitch lock](#new-pitch-lock), and that it is on from the start. Of what was new in 1.1.005 and 1.1.006, only the [new pitch lock](#new-pitch-lock) has been reported so far: in 1.1.005 it sounded worse than the original, in 1.1.006 it works. The rest of these two versions has only been simulated. What was new in 1.1.004 works there: folders in the song browser, WAV files with 24 bits and with 48 kHz, and scratching with pitch lock. In 1.1.003 the [measurement page](#measurement-page) has given its first figures there; [WAV files](#wav-files) and songs of 320 kbps at +16 % play cleanly; the [song browser](#song-browser) and [artist and title](#artist-and-title) are readable, and [beats per minute](#beats-per-minute) from the tag appear. What was seen, and which points are still open, is listed under [What is known from the real unit](#what-is-known-from-the-real-unit).
> Everything else has only been simulated. The simulation runs the unit's real programs, not a rewrite of them. Read [Going back to the original firmware](rollback.md) before installing anything.

**[run]** marks results from the simulation.

## Can the firmware be compiled again?

No. Panasonic's source code is not available, and decompiled code cannot be turned back into a working program of this size. What works is adding: new code is compiled separately,
put into unused flash, and the original program is made to call it at a few places. More than 99 % of the original stays as it is.

This is possible because

* the updater accepts any file of the right shape, without checksum or signature ([details](firmware-update.md));
* MD's flash has 1.5 MB free behind the original program, and its SDRAM 3.3 MB;
* the program is copied from flash to SDRAM at start-up, so a changed instruction in the file is all it takes to redirect a function.

## What exists now

| | Original | Modified **[run]** |
|---|---|---|
| Highest MP3 bit rate, disc and card | 192 kbps | 320 kbps, constant or variable |
| Card formats | SD-Audio only | SD-Audio as before, or plain MP3 files |
| Card size | up to 1 GB for SD-Audio (2 GB fails because of an error), 2 GB for the unit's own files | 2 GB, 32 GB and 128 GB cards tested |
| File systems | FAT12, FAT16 | also FAT32 and exFAT |
| Songs on a card | 999 | 4,995 |
| WAV and AIFF files from the card | | 16 or 24 bits, 44.1 or 48 kHz |
| Scratching with pitch lock | same pitch at every speed | sounds like a record |
| Cue pads and loop | for the whole card | for each song, on cards above 2 GB |
| Main screen | one | HALO, with the song as a ring, or CLASSIC, the original with artist, title and key |
| Time box of CLASSIC | | also a progress bar |
| Pitch bend | by hand on the platter | also with two keys |
| BPM | whole number | two digits after the dot |
| Key of the song | | from the tag, also at another tempo |
| Jump by 2 to 16 beats | | with TRIM - and + |
| DIGITAL OUT | only for discs | also for MP3, WAV and AIFF files from the card |
| Damaged place in an MP3 file on the card | the song ends there | silence of the same length, then the song goes on |
| Track names on the display | from SD-Audio | file names |
| A card that cannot be played | NO SD AUDIO TRACK | says why, see [below](#what-the-display-says-about-a-card) |
| Start-up screen | DZ1200 | DZ1200 and the version |
| Discs up to 192 kbps, sample pads, panel data | | unchanged |
| SD-Audio | | goes to the original code, which is not changed. Playing it was not simulated, because its copy protection was left out |

All of this happens in `DZ12MD.DAT`. SC asks for the number of tracks, their lengths and titles, and then for audio, and does not care what kind of file is behind them. `DZ12SC.DAT` is changed for everything that has to do with display, keys and pitch lock.

### Which firmware is running

When the unit is switched on, DZ1200 appears after the animation. Below it the modified firmware shows two lines for three seconds: **[run]**

| Below DZ1200 | Meaning |
|---|---|
| `VNEXT` with the number, `FULL` and four characters | the full version |
| `VNEXT` with the number, `320K` and four characters | the version with the bit-rate change only |
| nothing | SC's file is not from version 1.1 or later. So the unit has the original firmware or version 1.0, or only `DZ12MD.DAT` was replaced. Version 1.0 plays MP3 files from a card, the original does not |
| `MD FILE NOT UPDATED` | only SC's file is new; MD still has the original or version 1.0. Copy both files again and repeat the update |
| `NO ANSWER FROM MD` | MD did not answer in time. Switch off, take out card and disc, and switch on again. Repeat the update only if the text comes back. It also appears if a card above 2 GB is in the slot and MD has the original program or the version with the bit-rate change only, and if EJECT is pressed during the start-up pictures while a disc is being read |

From version 1.1 on, **both** files on the update card have to be replaced.

The text is part of MD's file, because the new code runs there. The four characters tell builds apart; `version.txt` in the folder of the files contains the ones to expect. They do not prove that every byte arrived, and they say nothing about
SC's file. If something behaves strangely, repeat the update with a freshly written card.

### Song browser

From version 1.1.001 on, EXECUTE on the main screen opens a list of all songs on the card. The music goes on. **[run]**

| Key | In the list | While it asks LOAD INSTEAD? |
|---|---|---|
| EXECUTE | closes the browser | same |
| - and + below the display | up and down; hold to scroll, after ten steps ten songs at a time | YES and NO |
| BANK - and + | since 1.1.012: to the previous and next first letter; hold to go on | - |
| previous track | to the folders; closes the browser if there are none | - |
| next track | loads the selected song | - |

* The selected song is in the middle. `>` marks the one that is loaded, and the time on top is what remains of it.
* If a song is playing, the display asks before it loads another one, because the music stops. In pause it loads at once and stays in pause. With auto cue, the unit waits at the first sound, as after the track keys.
* It closes by itself after 15 seconds without a key, and when the card is removed or CD is selected. All other keys work as usual.
* It works for a card only. With a disc, EXECUTE does nothing, as before.
* Names are shown in capitals and with their first 32 characters.
* **Folders**, from version 1.1.004 on: if there are songs in more than one folder, "previous track" leads from the songs to a list of the folders, and "next track" opens the selected one. The first line, ALL SONGS, is the complete list, and `>` marks the folder of the loaded song.
  * A folder that lies in another one is shown with it: `CD 1 (ALBUM)`. Songs outside of all folders are under NO FOLDER. Folders without songs are not shown.
  * The folder only limits what the list shows. After the last song of a folder, the next one on the card plays, as before.
* **BANK - and +**, from version 1.1.012 on: BANK + goes to the next name that begins with another letter, BANK - to the first name with the present letter, and then to the letter before. They stay inside the open folder. In ALL SONGS the list goes folder by folder, so a letter comes again in every folder. The first character counts, so songs whose names begin with numbers are passed digit by digit.
* The key legend follows DISPLAY ANGLE. The keys keep their function in every position.

### Main screen HALO

From version 1.1.013 on, there are two main screens. **[run]** HALO is there after the update. The one of 1.1.012 is now called CLASSIC; MAIN SCREEN on the last page of the [settings](#settings-and-pitch-bend) changes between them. The layout of HALO was chosen by the owner from mockups.

* **In the middle the time, 24 dots high.** Above it song number, artist and title; below it BPM, key, tempo, REC, beat jump, AUTO CUE and cue bank. It shows whatever CLASSIC shows, and all keys do the same.
* **Around it the song as a ring,** clockwise from the top, with the cue pads and the loop. A mark on the edge goes around as a record does.
* **Long titles** are written in two lines. What does not fit then takes turns: the first part for four seconds, every other one for two. Nothing runs, because the display is slow. Of 529 songs of the owner, 74 % of the titles and 61 % of the artists can be read at once.
* **The digits blink** while a song is not ready to play, as in the original, and flash in the last 30 seconds.
* **The picture changes five to six times a second,** so the frames jump while a song plays. In pause they are exact.
* **Without a card or disc** the layout is the same: NO SD CARD stands in the place of the title, `-:--` in the place of the time, and the ring is only a thin line. So it is with NO DISC, NO SD AUDIO TRACK, NO CD AUDIO TRACK, and PLEASE WAIT while a card is being read. SD or CD, REM, tempo, REC, AUTO CUE and cue bank stay where they are.
* **As in the original** are TRACK ERROR, PLEASE WAIT while the sample pads are being moved in memory, and the number and time of all tracks while the unit is stopped. NOW LOADING and SD LID OPEN are screens of their own and have not changed.
* **Audio CDs** have HALO, too, with `TRACK 02` as the title, but without key and beat jump. **MP3 discs** keep the original screen, because the lengths of their songs are not known in advance.

| Rows | Contents | Height of the letters |
|---|---|---|
| 21 to 28 | song number and number of songs, `02/07`, but `7/123`. If both do not fit, the number of songs gets smaller, then both; room for `9999/9999` | 7 dots, or 5 |
| 30 to 36 | artist, two rows lower if the title is in small letters. Without an artist the title moves up | 7 |
| 39 to 48 | title in large letters, if it fits into one line; otherwise in small ones, rows 42 to 48 | 10 or 7 |
| 20 to 50 | a longer title: two lines, rows 36 to 42 and 44 to 50; the artist then stands in rows 28 to 34, the song number in 20 to 26 | 7 |
| 52 to 75 | minutes and seconds. From ten minutes on narrower digits, rows 56 to 75. Dark on light for half of every second in the last 30 seconds | 24, or 20 |
| 52 to 75, columns 92 to 106 | CD or SD on a light plate, REM with remaining time, frames | 7, 5, 7 |
| 78 to 86 | BPM on the left, tempo on the right, the key on a light plate between them | 7 |
| 88 to 96 | REC, size of the beat jump, AUTO: framed, or filled while they are on | 5 |
| 98 to 106 | BANK and its number, on a light plate if a cue point is stored there; `AT` if CUE goes to the auto cue point | 7 |

| Distance from the middle | Contents |
|---|---|
| 47.5 to 50 dots | the loop, a bar from its beginning to its end |
| 51 to 57 | the song, clockwise from the top. What is left is a full bar, what has been played a thin line, and a short bar across it shows the place |
| 49 to 57 | cue pads: light discs with their numbers. One that is pressed is larger for 1.6 seconds |
| 58.5 to 61.5 | the platter mark. It goes around once in 1.8 seconds of music, like a record at 33 1/3 |

The text stays within 47.5 dots of the middle, everything together within 61.5. How well it can be read, and whether the mark leaves a trail, can only be seen on the turntable.

### Artist and title

From version 1.1.002 on, the main screen shows artist and title of the song when the card is selected. **[run]** This and the next sections describe CLASSIC; the names, BPM, key and jumps themselves are the same in [HALO](#main-screen-halo).

* They come from the ID3 tag (versions 2.2, 2.3 and 2.4, otherwise version 1). What is missing there comes from the file name, if it has the form `Artist - Title.mp3`, with spaces around the first dash. Without such a dash, the
  name is the title and there is no artist.
* A track number at the beginning of the file name is left out: `01 - `, `1. `, `07 `. A number like `12 ` only counts if the file before begins with `11`, so `50 Cent` stays complete.
* Both are shown in capitals and with at most 64 characters. A text that does not fit stands still for two seconds and then runs, one dot every 0.1 s (two dots in 1.1.002). Accents are left out; a name in a script that the display does not have, such as Japanese, counts as missing.
* The track number is small and stands below CUE BANK. With remaining time, `REM` stands to the left of the artist.
* The song browser still shows and sorts file names.
* With CD selected, also for MP3 discs, the main screen is the original one, only CUE BANK is two rows higher.

### WAV files

From version 1.1.003 on, the card can also contain WAV files. **[run]** From version 1.1.012 on, the same is true for **AIFF files** (`.aif` and `.aiff`), see below. **[run]**

* They have to be uncompressed, with **16 or 24 bits and 44.1 or 48 kHz**, stereo or mono; before 1.1.004 only 16 bits and 44.1 kHz. Files with other sampling rates, 32 bits or floating point stay in the list and are skipped, like MPEG-2 files.
* SC plays 16 bits and 44.1 kHz. Of 24 bits the lowest 8 are left out. 48 kHz is converted: flat up to 15 kHz, 1.4 dB less at 18 kHz, false tones at least 58 dB below the music. The way in which the original converts MP3 files with 48 kHz leaves them only 22 dB below at 10 kHz. **[run]**
* They are in the same list as the MP3 files, sorted by name, and can be used in the same way: cue points, search, tempo up to ±16 %.
* Artist, title and beats per minute come from an ID3 tag in the file (a part named `id3 `), if there is one. Otherwise the file name counts. The older `LIST` information is not read.
* A WAV file needs 176 KB per second from the card, 205 KB at +16 %, and with 24 bits and 48 kHz 288 and 334; an MP3 file of 320 kbps needs 40. The first card that was measured in a real unit gave [1028 KB](#what-is-known-from-the-real-unit); the [measurement page](#measurement-page) shows it for others. A WAV file was delivered there at 5.8 to 6 times real time and sounded clean. In the test of the files with 24 bits and with 48 kHz it was 1.93 to 2.15 times.
* **If there were WAV files on a card before, its track numbers and its identity change.** Cue points that were stored for this card are not found any more. Cards without WAV files keep theirs.
* The same can happen once more with version 1.1.004 if there are files with 24 bits or 48 kHz on the card, because their playing time now counts. The track numbers do not change.

**AIFF files** are treated like WAV files: the same four formats, stereo or mono, and the same sound. What is different:

* AIFF-C files only play if they are not compressed: the kinds `NONE`, `twos` and `sowt`. Others, such as `ima4` or floating point, stay in the list and are skipped.
* Artist, title, BPM and key come from an ID3 tag in the file (a part named `ID3 `). The texts in the parts `NAME` and `AUTH` are not read; then the file name counts.
* The [measurement page](#measurement-page) shows `AIF`. In the simulation the most demanding kind, 24 bits with 48 kHz, arrives at 3.1 times real time, the same as a WAV file at 3.4. That WAV file reached 1.93 on the turntable, and 1.16 is needed for +16 %.
* **A card on which there were AIFF files before gets other track numbers and another identity,** as with WAV files.

### Beats per minute

From version 1.1.003 on, the main screen shows the BPM from the ID3 tag (`TBPM`), corrected by the tempo. **[run]** Without a value in the tag, the unit measures it as before.

**Two digits after the dot,** as in `125.30`, since version 1.1.011, for songs from the card. **[run]** The unit measures the tempo from the kicks while the song plays:

* **At first it shows the value of the tag times the tempo,** since 1.1.012 with two digits: 125 in the tag and +3.5 % give `129.38` at once. In 1.1.011 it was a whole number for about 17 seconds.
* If the tag is wrong by 0.1 or more, the measured value replaces it as soon as it is known, in most songs after 3 to 5 seconds of music. The final value follows after about 17 seconds and is exact to 0.01.
* With the kicks of 180 songs of the owner, 167 were right at once, and 178 in the end; 10 were corrected after 3 to 18 seconds and two after about 40, see [Exact tempo](pitch-lock.md#exact-tempo).
* **So two digits do not mean that the tempo was measured.** Measuring needs a steady kick, as in house and techno. Without one, the value of the tag stays, right or wrong.
* A song without a value in its tag shows the whole number of the original until the tempo has been measured.
* The last 64 songs are remembered until the unit is switched off: there the measured value is shown at once.
* If the value in the tag is wrong and the kicks come at even distances, the measured value counts.
* It also works with pitch lock off or with the original's. Then the unit listens to the music only until the tempo is known.

The whole number:

* The original folds what it measures into 76 to 150, so 170 appears as 85. The value from the tag is shown as it is.
* Whole numbers from 40 to 250 count; 127.95 becomes 128.
* While the browser or another screen is open, MD is not asked about the next song. Until the main screen is back, the measured value is used.

### Key of the song

From version 1.1.011 on, the main screen shows the musical key from the ID3 tag (`TKEY`) between BPM and tempo, dark on a light box. **[run]**

* It is the key that is **heard**: without pitch lock it moves with the tempo, by a semitone for about 6 %. `Gm` becomes `Abm` at +6 %. With PITCH LOCK on it stays.
* In the tag it can be written as `Gm`, `G minor`, `D#m`, `6A` or `11m`. The display always writes `Ebm`, not `D#m`. On the [settings page](#settings-and-pitch-bend) it can be changed to `6A` (Camelot).
* The unit does not find out the key by itself. Without a key in the tag there is no box.

### Beat jump

From version 1.1.011 on, **TRIM - and TRIM +** jump 16 beats back or forward on the main screen, while the song plays on in time. **[run]** In the original they do nothing there.

* The size stands between REC and AUTO CUE: `<16>`. 2, 4 and 8 can be chosen on the [settings page](#settings-and-pitch-bend). For a second after the key, the box is filled and shows `+16` or `-16`.
* **Forward, the music has to be in memory already.** At 320 kbps there are normally 8 to 9 seconds, and 16 beats at 125 BPM are 7.7. If it is not there yet, the box stays filled and the jump follows as soon as it is, always on the beat. After 3 seconds it is given up. After a jump by 16 beats it takes about 20 seconds until the next one forward is possible, with 8 beats two follow each other at once (calculated).
* It is as exact as the tempo is known: with the two digits after the dot within 1 ms, and ten jumps are no worse than one. Before that it uses what has been measured so far, or the whole number of the tag; if that is half a beat per minute wrong, 16 beats are 30 ms wrong.
* While a loop runs there is no jump, and none across the beginning or the end of a song. In pause it moves the place where the song stands, by the nearest 1/75 s.
* At the jump the sound fades out and in within about 5 ms, so that it does not click.

### Pitch lock and scratching

In the original, PITCH LOCK keeps the pitch at every speed, so scratching does not sound like a record. From version 1.1.004 on, pitch lock steps aside while the platter is moved by hand. **[run]**

* It goes off when the speed of the platter is more than 25 % of normal speed away from the tempo that is set, and comes back when the platter has run steadily for half a second. The lamp stays on.
* So the platter also sounds like a record while it starts and while it runs down. With INSTANT CHANGE the pitch is right from the beginning, as before.
* Smaller corrections by hand, the tempo slider and RESET (up to ±16 %) keep the pitch, as before.
* The sound pauses for about 12 ms when it goes off. A plain change would be a loud click, because pitch lock plays from a place that is up to 40 ms away.
* With PITCH LOCK off, nothing changes. There is no setting for the old behaviour yet.

### Time box as progress bar

From version 1.1.005 on, the box with the time also shows how much of the song has been played, for the card and for audio CDs. **[run]**

* What has been played is dark with bright digits, what is left stays bright. The box drains from left to right, also with remaining time.
* The scale from S to E below it is gone. In its place are a short mark with a number for every cue pad and a line for the loop, if they are in this song. If two pads are too close for two numbers, only the left one has its number.
* With an MP3 disc everything is as before, because the lengths of its songs are not known in advance.

### Settings and pitch bend

From version 1.1.005 on, the FUNCTION menu has a second page, and since 1.1.011 a third one. Hold DISPLAY ANGLE/FUNCTION for two seconds, go down to AUTO CUE LEVEL, and down once more. - and + change the value. **[run]**

| Setting | Values | |
|---|---|---|
| PITCH BEND | OFF, 1, **2**, 4 % | size of the pitch bend |
| CUE PADS, LOOP | WHOLE CARD, **EACH SONG** | see [below](#cue-points-for-each-song) |
| PITCH LOCK | ORIGINAL, **NEW** | see [below](#new-pitch-lock). In 1.1.005 and 1.1.006: **ORIGINAL**, NEW (TEST) |
| BEAT JUMP | 2, 4, 8, **16** BEATS | see [above](#beat-jump) |
| SONG KEY | 6A, **Gm** | how the [key](#key-of-the-song) is written |
| MAIN SCREEN | CLASSIC, **HALO** | see [above](#main-screen-halo), since 1.1.013 |

The settings survive switching off. The original firmware ignores and keeps them. Erasing everything with SAMPLE PADS 1 and 4 brings back the values in bold.

**Pitch bend:** hold TYPE - or TYPE + on the main screen or in the song browser. The song gets slower or faster by this amount and goes back to its tempo when the key is released, also with RESET on. While VINYL SIM or DYNAMIC FX is on, the two keys choose the type of the effect as before.

### Cue points for each song

From version 1.1.005 on, cue pads and loop can belong to the song instead of the card. **[run]** This needs a file on the card, so it is **the only function that writes to it**.

* **The question:** if a card above 2 GB does not have the file yet, SAVE CUE PADS AND LOOP FOR EACH SONG ON THIS CARD? appears after it was inserted, as soon as nothing plays. - is YES, + is NO. No answer for 15 seconds counts as NO, and the question comes again when the card is inserted the next time.
* After YES the unit creates `SLDZ1200/POINTS.DAT` (2 MB) and loads the card once more. This is the only time when it changes the file system.
* From then on a song brings its pads and loop with it, and changes are stored about a second after they were made. A song without any starts with empty pads.
* A song is recognised by its audio. Its name, folder and tags can be changed on a PC, songs can be added and removed, and the file can be copied to another card. If a song is encoded again, it counts as a new one.
* **A cue pad can no longer jump to another song.** The ten places of the cue bank still can: they stay as they are, for the whole card.
* After a change of the song, it takes a while until all pads start at once, because their sound has to be loaded: about a minute for four pads at 320 kbps while the song plays (estimated).
* The points for the whole card stay in the unit, untouched. They come back when the setting is changed to WHOLE CARD, and with the original firmware.
* On cards up to 2 GB everything is as in the original, because there the unit's own files are at home.
* `NOT SAVED` on the display: the card could not be written, for example because its switch is at LOCK. Until the card is inserted again, nothing more is stored.

What protects the music: the card driver accepts a write only for the one block that has just been prepared. Every block exists twice, with a number and a checksum, and the older one is overwritten. The power was cut after every single write in the simulation, and no song was lost or changed. **[run]** On a real card this has not been tried yet.

### New pitch lock

With PITCH LOCK the original jumps to the place of the platter several times a second without listening, and damages about half of all kick drums. The new one listens ahead, learns the kick of the song, puts every kick at its exact place, and looks for the jumps that are heard least in between. With real songs 0.6 to 4 % of the kicks are damaged since 1.1.008, and 22 to 32 % in 1.1.007. Since 1.1.009, voices, synths, claps and hats have 55 to 95 % fewer flaws, and since 1.1.010 strong claps and hats are in time, too. **[run]** Details: [Better pitch lock](pitch-lock.md).

* From version 1.1.007 on it is **on from the start**. PITCH LOCK: ORIGINAL on the [settings page](#settings-and-pitch-bend) brings back the original's, also while a song plays, and stays after switching off. In 1.1.005 and 1.1.006 it is off at first and called NEW (TEST).
* **After an update from 1.1.005 or 1.1.006 it is on,** whatever was chosen there. If you want the original's, choose ORIGINAL once more.
* It works between about -16 and +16 % while the platter runs steadily, and takes over 0.3 to 0.7 s after a song has been loaded or searched (1.1.008: 3 to 5 s at 320 kbps). Otherwise the original is used, also while the processor has too little time, and while the platter is pushed or braked to more than about 17 % beside normal speed (1.1.009: for 0.6 s after more than 7 to 11 % beside the tempo).
* **The kick:** to put it at its exact place, it needs a steady one to learn, as in house and techno. Three equal ones are enough. In other music it takes the strongest attacks of the bass for kicks. The better sound between the kicks does not depend on that. In a few songs it learns the wrong sound or none: 4 of 251 songs are worse than with 1.1.007, 142 clearly better. **[run]**
* **In loops** it works from 1.1.009 on, also in those of half a beat. Before, it started again at every pass, and in a loop of 1 beat it was never in charge. **[run]**
* **It works on the turntable from version 1.1.006 on** (reported on 27 December 2026, without figures from the measurement page). In 1.1.005 it came too late and sounded worse than the original, see [how it works](#the-new-pitch-lock).
* On the [measurement page](#measurement-page), the last row shows while a song plays how it is doing. `LATE` should stay at 0 and `NEW` near 100 %. If not, the original does the jumps for a while, so nothing worse than the original should be heard. If keys or display become slow, switch it off again.

### Digital output

From version 1.1.006 on, DIGITAL OUT also carries MP3 and WAV files from the card. It gives the same signal as LINE OUT, with sample pads and effects, at 44.1 kHz. **[run]** There is nothing to set.

* The original opens this output for discs and closes it for every card. For **SD-Audio** it stays closed, as Panasonic intended.
* Whether the output of this unit works at all has not been tried: nothing is known about it from the turntable, not even with a disc.

### Damaged files

From version 1.1.006 on, a song on the card goes on behind a damaged place. **[run]**

* **MP3:** up to 128 KB of damage in a row are replaced by silence of the same length, so cue points and the remaining time stay right. With variable bit rate, the time behind it can be off by a few hundredths of a second for every damaged place.
* **Unreadable places on the card,** in MP3 and WAV files: 4 KB are left out at first, more if the next ones cannot be read either. Every attempt takes about a second, so after a longer place the music can stop until the buffer is full again. After 16 failed attempts in a row the song ends with TRACK ERROR, as before.
* A frame that is damaged inside, but not at its beginning, is only noticed if the next one is damaged as well. Otherwise it can still be heard for 26 ms.

### Measurement page

The simulation cannot tell how fast the decoder and the card are on a real unit. This page shows it, from version 1.1.003 on. **[run]**

**Hold EXECUTE for two seconds** on the main screen, with a card selected. The song browser opens first, then the page. The keys below the display, from left to right:

| Key | Function |
|---|---|
| arrow | closes the page, and ends a test. EXECUTE does the same |
| D | decoder test: decodes 30 seconds of the current song as fast as possible, without sound. Only in pause |
| C | card test: 64 reads of 32 KB in order and 64 all over the card. Only in pause. Nothing is written. From version 1.1.004 on, the first line says how many data lines the card uses: `CARD, 4 LINES` or `CARD, 1 LINE` |
| R | begins to count again |

| Line | While a song plays |
|---|---|
| `320K 44.1K` | bit rate and sampling rate of the song; `VBR` = variable |
| `BUF 9.6 MIN 7.1` | seconds of audio that SC has in reserve, now and at the lowest. At 0 there is a dropout. The time after a jump and the end of the last song do not count |
| `SPEED 1.46 MIN 1.31` | how many times faster than normal the audio arrives, on average and for the slowest request. It must stay above 1.16 for +16 %. For a WAV file the card sets the limit: 6.0 was measured |
| `DECODE 14.2 MAX 17` | milliseconds for one MP3 frame. A frame lasts 26.1 at 44.1 kHz, 24 at 48 kHz and 36 at 32 kHz. Not for WAV files |
| `CARD 812 MAX 45` | KB per second while the card is read, and the longest read of 32 KB in milliseconds |
| `ERRORS 0 RETRY 0` | reads that failed for good, and attempts that were repeated |
| `LOOP 2.1 MAX 14 MS` | from version 1.1.005 on, in turns with the next two: how long SC needs for one pass of its main loop, which serves keys, display and platter. The first number after the page was opened also counts the time on the main screen, where a pass takes much longer |
| `JUMPS 9 LATE 0` | only with the [new pitch lock](#new-pitch-lock): its jumps in six seconds (four in 1.1.005), and those that came too late. The first number after the page was opened counts from the moment when the new pitch lock was switched on |
| `NEW 98% LOAD 15%` | from version 1.1.006 on, only with the new pitch lock: for how much of the time it was in charge, and how much of the processor's time it needed |

In the decoder test, `SPEED` is the speed of the decoder alone. While a song plays it is lower, because every request begins with a few additional frames. The clock counts in steps of 2 ms: averages are exact, single values are not.

### Limits of this version

* At most 4,995 tracks. They play as one list: folder by folder, alphabetically. Inside they are divided into albums of 999, because SC's tables have this size. SC does not load the next album in advance, so a short pause is possible there.
* Only MPEG-1 layer III (32, 44.1 and 48 kHz), like the original. 320 kbps at 32 kHz is refused, because two such frames do not fit into the decoder's memory.
* Files of 4 GB and more are left out, also on exFAT cards.
* **Sample pads and panel data cannot be saved to or loaded from SDHC and SDXC cards.** That part of the firmware has its own FAT12/FAT16 code. It works as before with cards up to 2 GB, but not if they are formatted as FAT32. SD FORMAT in the unit formats them correctly.
* Damage in a file is [replaced by silence](#damaged-files). A song only ends there if more than 128 KB in a row are damaged, or if the card fails completely.
* Of every file name, the first 32 characters count: the song browser shows them, and files are sorted by them.
* Files the player cannot use stay in the list, and SC skips them. **[run]** These are MPEG-2 files (24 kHz and less, common for speech) and files that only have the name of an MP3.
* A file with variable bit rate usually says in its first frame how long it is. If that is missing, the file has to be read once before it plays: about one second per 2 MB.
* The total time of a card with more than 40 files is an estimate, calculated from the size of the files. Track times are exact.

### Damaged cards

A card with a damaged file system must not hang the unit. The new code reads every folder only once, follows a file only as far as its size allows and gives up at once if the card refuses an address. It was tried with several
hundred cards with random damage. **[run]**

## Building

You need Python with the packages `unicorn` and `numpy`, the [Arm GNU toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) for `arm-none-eabi` (tested: 15.2), and the two original
files in `firmware/`.

```sh
cd mod
export ARMGCC=/path/to/bin/arm-none-eabi-                # or give the path with --gcc
python build.py                                          # writes the two files, update-card.img and version.txt to out/, and the originals to out/stock/
python build.py --only-bitrate --out out-bitrate         # the smallest change: one instruction for 320 kbps, and the version on the display
python test/run_all.py                                   # a few minutes, needs ffmpeg
cd ../analysis/scripts
python simulate_update.py --card ../../mod/out/update-card.img --card-mb 128      # expect PASS
```

`update-card.img` is for a raw image writer and makes an update card out of any SD card from 128 MB to 2 GB. Cards of this size are [refused by the updater](firmware-update.md#which-cards-work) if they are formatted in the usual way.

`build.py` stops if the original file is not v2.3, if a place to be changed does not contain the expected instruction, if an address in [`fw.ld`](../mod/src/fw.ld) does not agree with the
[name table](../analysis/symbols/md_app.csv), or if the result would touch the boot loader or be refused by the updater.

## How the changes work

### 320 kbps

A single constant: `0092f7c4` (file offset `0x66FE4`) changes from `E28EEBBB` to `E28EEA4E`. The decoder needs no change. See [MP3 playback](mp3-playback.md).

### Plain MP3 files

MD already contains a good MP3 player, but it only reads discs. It reaches its medium through a few small functions: open, seek, tell and read. The new code replaces them with versions that serve
either the disc or the card. The player itself and the decoder are unchanged.

```mermaid
flowchart LR
  SC["SC<br/>(original)"] -->|"questions, requests"| C["commands.c<br/>answers for the card"]
  C --> P["original MP3 player"]
  P -->|"open, seek, read"| F["player.c<br/>disc or card?"]
  F -->|disc| D["original disc reader"]
  F -->|card| M["mp3file.c<br/>tags, length, frame positions"]
  M --> L["FatFs"] --> S["sdcard.c<br/>SD, SDHC, SDXC"]
  P -->|frames| DSP["original decoder"] -->|audio| SC
```

What had to be solved beyond reading files:

| Problem | Solution |
|---|---|
| SC needs the exact length of every track in advance; for discs it does not | calculated from the file size, or from the Xing/VBRI header, or by counting frames |
| Tags at the start and end of files confuse the original player | the new code hides them; the player sees only MP3 frames |
| A jump into the middle of a file makes the original player read everything before it | the position is calculated (constant bit rate) or taken from an index that is built in the background (variable) |
| SC stops with TRACK ERROR if a track is shorter than announced | the last real frame is searched for, and a length header that does not fit the size of the file is ignored |
| While a track plays, SC also fetches the sound at stored cue points in other tracks | the index is kept for the last 16 files, so that changing between them takes a tenth of a second |
| The decoder can lose frames of files above 128 kbps right after power-on | the flag it reads too early is set for it ([details](mp3-playback.md#a-start-up-quirk-of-the-decoder)) |
| After one decoder time-out the original player stays stuck until a track is opened | the next request opens the track again |
| The decoder loses count in digital silence at 320 kbps, and the music after it can start garbled | the filler is taken out of such frames before the decoder gets them ([details](mp3-playback.md#silence-at-320-kbps)) |

### Large cards

SDHC and SDXC cards differ from older ones in three ways, and the original driver knows none of them:

* they must be asked with a new command (CMD8) before they start,
* the host must say that it can handle them (bit 30 of ACMD41),
* they count in blocks of 512 bytes instead of bytes.

The new driver does this and leaves older cards as they were. It writes only where [`storage.c`](../mod/src/storage.c) allows it for the moment. FAT32 and exFAT come from [FatFs](http://elm-chan.org/fsw/ff/), a free file-system library, compiled read-only.

**The original must never start such a card**: its SD-Audio code waits for it without a time limit, and MD stops answering until the card is taken out. The new code therefore looks at every card first. It passes on only cards up to 2 GB, and only
if they contain SD-Audio, if there are no MP3 files on them, or if it cannot read them itself.

The original never sends CMD8, and there is no manual for the SD controller. On a real unit the command works. If a controller should get stuck on it, the driver resets it and goes on without the command, so that small cards still start. **[run]**

### The version on the display

SC never sends command 08, "album title", and the original MD answers it with 32 zeros. The modified MD answers with its name. [`version.c`](../mod/sc/version.c) asks for it after SC has drawn DZ1200, and draws the answer below.
It has no variables and is called from one place. The 24 flash sectors that an update erases are the same as with the original file. The display is [round](graphics.md#display), so the text stays as far from
the edge as the lowest line of the original main screen.

### The song browser

[`browser.c`](../mod/sc/browser.c) is a [screen](screens.md#how-a-screen-is-programmed) like those of the original and runs in SC's main task. The two entries of the table of screens that it uses are its only connection to the original program.

| Problem | Solution |
|---|---|
| SC's main loop also serves the keys and the platter, so nothing may take long | one name is fetched from MD per pass, from the middle outwards; a step of the list draws only the names |
| MD needs time for the audio | command 0A is answered from memory; in the simulation a song plays without a gap while names are fetched **[run]** |
| SC's program has no free variables that are known to be safe | the 2,110 bytes at `018a2fd0` belong to a screenshot function that nothing calls. The new code uses 1,940 of them |
| the smallest font of the unit has 6 x 8 dots | an own font with 4 x 7 dots, capitals only |
| the legend has to stay next to the keys when the display is turned | it is drawn into the overlay layer, which is never turned |

For the folders, MD notes the first song and the number of songs of every folder while it searches the card ([`library.c`](../mod/src/library.c)). The browser asks for them with command 0A and three new values of its third argument, see
[`commands.c`](../mod/src/commands.c). An older MD program answers with nothing, and then there is no list of folders.

For BANK - and + the browser asks MD for the place where the first letter changes (value 9), because it knows only the names around the selected one. The original uses these keys only on the main screen; while the browser is open it ignores them **[run]**.

A song is loaded with `play_req_goto_track`, the function behind the track keys. Track numbers do not change, so stored cue points stay valid.

### Artist and title on the main screen

[`mainscreen.c`](../mod/sc/mainscreen.c) stands between the original main screen and the rest of the program. The original goes on drawing everything; the new code changes the picture before it is shown.

| Problem | Solution |
|---|---|
| the original draws its large number at every change of the song | it no longer calls `lcd_update` itself, but a new function that first paints the rows of artist and title. So the large number is never visible |
| a title has only 32 characters, and there is no question for an artist | command 0A has a third argument that the original always sends as 0. 1 to 4 stand for the halves of artist and title |
| the original shows the title once in place of the progress bar | the event that starts this (300F) does not reach it while the card is selected |
| reading a tag takes time | MD reads it at the first question about a song, which takes [a few milliseconds](../mod/test/test_names.py), and keeps the last one. SC sends one question per pass of its main loop, and none while songs are skipped quickly |
| pictures of 100 KB and more lie in front of the names in some tags | MD jumps over them. Only in tags with "unsynchronisation" every byte has to be read; there it gives up after 16 KB and uses the file name |
| PLAY SELECT changes the layout | the original's own events for closing and opening the screen are sent once more, as it does after PLEASE WAIT |

The variables lie in the same buffer as those of the song browser, because only one of the two screens is open at a time.

### The main screen HALO

[`halo.c`](../mod/sc/halo.c) draws it, dot by dot and only what has changed. What there is to show comes from the same functions as for CLASSIC ([`mainscreen.c`](../mod/sc/mainscreen.c)).

| Problem | Solution |
|---|---|
| the original main screen also looks after media, messages and keys, so it cannot be left out | it goes on running, but draws into a hidden picture: all its drawing goes through the pointer `lcd_draw_buffer` (`018a2fc0`). If it has something else to show, the hidden picture is copied to the visible one, except for the messages that HALO shows itself (`ui_main_message` 2 to 5 and 7) |
| it would draw its time box again and again for nobody | the position in the song nearly stands still for it, in steps of 3.4 s |
| when the screen is opened it draws directly into the visible picture | the new picture is copied to the hidden one, the visible one is cleared at once, and HALO draws everything again. Without the clearing the original could be seen for 0.3 s when the unit was switched on with a card |
| a whole picture takes too long for one pass of the main loop | it is drawn in several passes and shown when it is complete |
| internal RAM is full, but the drawing loops need it | those of HALO and CLASSIC share one place. The right ones are copied when the screen is opened |
| finding the angle of every dot of the ring takes long | a table for one eighth of a turn; the rest are mirror images. It is calculated once after the unit has been switched on, in about 50 ms, because it would take 1 KB of flash. The numbers for that come from [`make_halo.py`](../mod/make_halo.py) |
| a narrow 1 would move all other digits | every digit of time, BPM and tempo has a place of the same width |

In the simulation of the complete SC program, with the new pitch lock on, the display takes 18 % of the processor with HALO and 32 % with CLASSIC. One pass of the main loop takes 9 ms on average with HALO and 26 with CLASSIC, so keys are looked after more often. **[run]** The [new pitch lock](#the-new-pitch-lock) worked a little in every pass. With passes that short, too much of its time went into starting, and it never learned the kick. So it now takes its turn every 14 ms or later, about as often as with CLASSIC.

The letters are in [`halo_letters.txt`](../mod/sc/halo_letters.txt), one line for each. Three of the four fonts were made from free ones, see [their licence](../mod/sc/halo_letters_licence.txt).

### WAV files, beats per minute, measurements

A WAV file needs no decoder. [`wav.c`](../mod/src/wav.c) copies its samples into the same blocks in which the original sends an audio CD, with the DSP program for CDs. SC sees no difference. For a change between WAV and MP3 the DSP program has to be loaded again, as between CD and MP3.

For 24 bits and 48 kHz there is work to do for the ARM processor: a filter with 12 factors for every sample ([`make_filter.py`](../mod/make_filter.py)). From SDRAM that would take too long, so the inner loops
([`fast.S`](../mod/src/fast.S)), the factors and the samples of one block lie in internal RAM, in a part that the original only clears at start-up. The simulator reports it if anything else ever uses it. A block of 1/75 s has exactly 640 samples at 48 kHz, so
every block can be calculated from its place in the file.

In an AIFF file, every number has its high byte first. `wav.c` reads its samples in the same way and then exchanges the two bytes that are used. With 24 bits it begins one byte earlier, so that the first two bytes of a sample take the place of the second and third.
The music in an AIFF file normally begins at a place that is not a multiple of 4, and that also happens in WAV files with other parts in front. A plain copy then goes byte by byte: 24 bits with 48 kHz arrived at 2.4 instead of 3.1 times real time **[run]**.
So the file is read from the last multiple of 4 on, and a loop in internal RAM moves everything into its place.

For the beats per minute, one address in SC's program is changed: where it asks its beat detector, it now asks `vn_bpm` in [`mainscreen.c`](../mod/sc/mainscreen.c), which knows the value from the tag. The correction by the tempo is the original's.

The [measurement page](#measurement-page) consists of [`measure.c`](../mod/src/measure.c) in MD and [`figures.c`](../mod/sc/figures.c) in SC. While a song plays, MD takes the times along the way. The two tests run in task 2 while SC wants nothing, in pieces of at most 0.3 s, so that a request
is always served first. For the decoder test the frames are marked as "before the beginning of the request": the original then throws their sound away itself, and nothing reaches SC.

### Exact tempo, key and beat jump

| Problem | Solution |
|---|---|
| the tempo has to be known to 0.003 beats per minute | [`beat.c`](../mod/sc/beat.c) lays a line through the places of the kicks that the [new pitch lock](#the-new-pitch-lock) finds, see [Exact tempo](pitch-lock.md#exact-tempo). If pitch lock is off, `pitch.c` runs in a "quiet" mode: it listens, but leaves the DSP alone |
| the places in memory change with every jump and every song | every block in memory carries the number of its song and its place in it |
| the original counts places in 1/75 s, too coarse for a jump on the beat | the DSP can be sent to any sample. The original's player finds out by itself that the place has changed, as long as the music there is in memory |
| the sound before and behind the jump does not fit together | the interrupt of the 1 ms timer sets the volume to 0, gives the order when it has arrived there, and turns it up again a millisecond later |
| the DSP carries out the order up to 0.8 ms later | 5 ms later it is checked where the platter is. What is missing is added to the next jump, so that nothing adds up |
| the player moves the place itself, for example at a cue pad | it pauses the DSP first. Then the beat jump is left out |
| the original draws BPM, tempo, REC and AUTO CUE at other places | it goes on doing that when a value changes, and [`mainscreen.c`](../mod/sc/mainscreen.c) paints its own rows over it before the picture is shown, as with artist and title |

### Pitch lock while scratching

The panel processor sends the speed of the platter every 12 ms, and SC's interrupt passes it to `platter_speed_update`. [`platter.c`](../mod/sc/platter.c) comes in between.

| Problem | Solution |
|---|---|
| with pitch lock the DSP plays from a second place, so switching over jumps in the music | first the volume of the DSP is set to 0. The original does that itself when the platter changes its direction, and turns it up again with the next message |
| below half speed the DSP takes up to 90 ms to fade, which would swallow the beginning of a scratch | for the two messages in question the speed is at least half |
| the player may want silence itself, in a pause or without audio | its own variables decide about volume and highest speed; the new code only reads them |

SC's program and its DSP program were run together for this ([`test_pitchlock.py`](../mod/test/test_pitchlock.py)): the largest jump in the sound is smaller than that of the original's own fading. **[run]**

### More than 999 songs

SC keeps the lengths of the tracks of one album in a table of 999 entries, but it can play several albums one after the other. So MD presents songs 1,000 to 1,998 as the second album, and so on. Main screen and browser calculate one number from both. A card with up to 999 songs looks exactly as before, so cue points that were stored for it stay valid.

### Storing on the card

[`storage.c`](../mod/src/storage.c) in MD keeps the file, [`points.c`](../mod/sc/points.c) in SC exchanges the points when the song changes.

| Problem | Solution |
|---|---|
| the original's own file system for sample pads keeps parts of the FAT in memory and would give clusters away twice | only cards above 2 GB, which it cannot use anyway |
| the file system must not change while something plays | the file is created while the card is being loaded, and has its full size from the beginning |
| the power can fail at any time | two copies of every block; a new state is written over the older one and read back |
| a card can be exchanged between the question and the answer | the order counts only for the card with the same number |
| SC must get an answer within 500 ms | MD answers first and writes afterwards |
| SC's memory for cue points (EEPROM) would be written at every song | the function that stores settings is not called for these points while they belong to the song |

SC and MD talk about it with command 0A and the third argument 20 to 2E (hexadecimal). The song's key is made from the length of its audio data and three pieces of it.

### The new pitch lock

[`pitch.c`](../mod/sc/pitch.c). In the main loop, every 14 ms or later, it analyses the audio that is already in memory, up to three seconds ahead, and plans the next jumps. The interrupt of the 1 ms timer gives a jump to the DSP at the right moment. The DSP program is changed in
34 words when it is loaded: where a new piece begins, it looks whether a jump has been ordered. Without an order it does what it did before, so nothing changes while the new pitch lock is off.

**Why it came too late in version 1.1.005 (B6)** **[run]**. SC's complete program was run with the time that every instruction needs. Then one pass of the main loop takes 16 to 26 ms on the main screen, most of it for drawing, because the four tasks take turns of 1 ms. 1.1.005 analysed a fixed 0.5 s of music in 86 passes, so a pass must not take longer than 9 ms. It also spent a third of its time in the compiler's
function for division, which runs from flash at about 20 clocks for every instruction. All earlier tests had only counted instructions.

| Problem | Solution since 1.1.006 |
|---|---|
| a pass of the main loop can take 50 ms, or only 5 | at least 14 ms after its last turn (since 1.1.013) it does what is left to do, for up to a third of the time that everything else has taken, 11 ms at most (8 until 1.1.008). What it could not use is added to the next turn |
| the other tasks take their turns meanwhile, and get four fifths of that time | the main loop keeps its turn for these few ms. The original does the same for the player, for 50 ms after a key |
| comparing takes most of the time | since 1.1.009 with one value for 32 samples at every 64th place, only from the way that is cheapest at the moment, and not during the first 150 ms of a kick; the exact place is found afterwards, first at a quarter of the sampling rate. Less than half as many multiplications as before, although it compares bass and middle separately |
| SDRAM and flash are slow | code, the levels for finding kicks, and the pieces that are compared are in internal RAM; own function for division |
| finding the kicks takes time (since 1.1.008) | a comparison only where the level rises, with half the values; rare steps stay in flash. While the kick is being learned, the plans go on with the strongest attacks |
| something can still take too long | the original's own jumps stay switched on until the analysis is about half a second ahead (one and a half until 1.1.008) and has shown that it is twice as fast as the music. After a late jump they come back for 1 s, then 2, up to 16 |

**Going on after a jump (since 1.1.009).** When the platter jumps, as at the end of a loop, or after a push by hand, `carry_on()` looks whether the music there has been analysed already, and compares a few places with the audio in memory. If they are the same, it goes on at once. The player sometimes replaces audio in front of the platter, for example behind the end of a loop, so every plan checks that, too. After a jump to another place only the pattern of the kick is kept. It counts when it has been heard twice.

**After a push (since 1.1.010).** The original holds the tempo exactly only when the platter has run steadily for half a second. Until then its speed varies a little. The new pitch lock used to wait for that; now it goes on with a smoothed speed. While somebody scratches, `platter.c` switches pitch lock off, as before.

A key goes first: the analysis ends at once when one is pressed, and leaves the next 50 ms to the player. So a cue pad reacts only 2 to 3 ms later than with the original pitch lock (21 instead of 18 ms on average). **[run]**

### Damaged places in a file

The original player reads the header of every frame by itself, as four bytes. If it is damaged, the player gives up the song. [`player.c`](../mod/src/player.c) looks at these four bytes first, and [`mp3file.c`](../mod/src/mp3file.c) finds out where the next good frame begins.

| Problem | Solution |
|---|---|
| the player must not notice anything | it gets the headers of silent frames with the bit rate of the next good one, until the damaged place is filled |
| lengths and jumps must agree with that | everything that counts frames goes through the same function, `next_frame` |
| short silent frames make the decoder lose its place for good | silent frames get the size that the original uses for silence (626 bytes at 44.1 kHz), with the last music data at their end |
| the first good frames may need data from the damaged ones | they stay silent until there is enough data again; otherwise they would sound like a bang |
| nobody knows how many frames were there with variable bit rate | up to 12 silent frames behind the end, if the song turns out to be a little shorter than announced |

### Digital output of the card

[`output.c`](../mod/sc/output.c). The original opens the gate of DIGITAL OUT at `00910bd4` when the disc is selected, and closes it at `00910c14` when the card is selected. That stays as it is. When a card is ready, SC asks MD once for its folders. MD only answers for cards that it plays itself, and then the gate is opened. So it stays closed for SD-Audio, for a card that only shows a message, and with an older MD program.

### Messages about a card

SC knows nothing about these messages. MD offers a card that cannot be played as a card with one track of ten seconds, whose title is the message. For SC that is a medium like any other, which has two consequences:

* A card up to 2 GB that is in order and just has no music on it gets no message. Otherwise the buttons and the display would behave differently for somebody who uses the card for sample pads.
* SC offers to save panel data for the message, and would first delete those on the card, although the music may only be unreadable for the moment. MD refuses that, and the display says NO DATA.

### Places changed in the original program

The list with the expected instructions is [`hooks.py`](../mod/hooks.py). In `md_app`:

| Address | Function | Why |
|---|---|---|
| `00924ed8` | answer to command 08 | name of this firmware |
| `00935c4c` | `main_init_system` | copies the new code to SDRAM before any other task starts |
| `00930600`, `00930488` | link commands from SC | answers for a card with plain files |
| `00906e9c` | mounting a card | decides: SD-Audio, plain files or nothing usable |
| `0092d544` | audio requests for the card | prepares the track and starts the player |
| `009265e0`, `00926308`, `009261e0`, `009263e4`, `0092636c` | file functions of the MP3 player | disc or card |
| `00927758`, `009276ac` | track titles | same |
| `0092f1c4` | hands every MP3 frame to the decoder, from disc and card | takes the filler out of large frames |
| `009240b0` | "stop?" test in the decode loop | a new request for the card also has to stop the player |
| `0092a9c4` | driver for the unit's own files | refuses SDHC cards at once instead of after 5 seconds; also prevents formatting one by mistake, and keeps two tasks from using the controller at the same time |
| `0091fe74`, `00920e2c` | creating and deleting a panel file | not for a card that only shows a message |
| `00920630` | reading a panel file | that of the card only if it belongs to the songs that are on it now. Otherwise SC would use neither the file nor its own newer cue points |
| `0092b358` | contact that reports a card | ignores openings of less than 20 ms, for example from a knock. The original takes the card for removed, at the latest at the fourth one |
| `0092f7c4` | highest bit rate | |

In `sc_app`:

| Address | Function | Why |
|---|---|---|
| `0093d5b8` | start-up screen | shows the version |
| `0093d5c0` | same | 3 seconds instead of 1.7 |
| `00238500` | table of screens, 11 | main screen: artist and title; EXECUTE opens the browser |
| `00927ac0` | main screen, address of `lcd_update` | the new rows are painted before the picture is shown |
| `00927af0` | redraw after PLEASE WAIT, address of `ui_main_screen` | same as in the table of screens |
| `00925128`, `00927060`, `009270a0`, `009270c0`, `009270d8`, `00927108`, `00927120` | main screen, row of CUE BANK and its number | two rows higher |
| `00238510` | table of screens, 15 | was empty; the browser |
| `00238530` | table of screens, 1D | FUNCTION menu: page with new settings |
| `0023844c`, `0023846c`, `0023849c` | table of listeners: keys; screens and timers; EEPROM | pitch bend; cue points for each song; keeps them out of the EEPROM |
| `009115d4`, `00911610` | speed from the tempo, address of `prop_get` | pitch bend |
| `001107ac` | size of the C heap | 32 KB instead of 192. The original asks it for a few bytes. The rest is used by the new pitch lock |
| `00943b90` | `timer_handler`, address of `tick_rotate_tasks` | jumps of the new pitch lock; no change of tasks while it works, 11 ms at most |
| `00941e68`, `00941e94`, `00941ee8` | loading a program into the DSP | 34 changed words for the new pitch lock |
| `00907be0` | `play_publish_state`, address of `play_get_bpm` | beats per minute from the tag |
| `0023c448` (runs at `00003908`) | `uart0_rx_isr`, address of `platter_speed_update` | pitch lock while scratching |

| Memory of MD | Range |
|---|---|
| Name of the firmware in flash | from `0016e830`, 44 bytes |
| New code in flash | from `00170000`, 62 KB used; the limit is `002effff` |
| New code and variables in SDRAM | `00e00000-01030593`; free up to `010fffff` |
| Internal RAM, only while an AIFF file or a WAV file with 24 bits or 48 kHz plays | `00003400-0000689b`; reserved up to `000073ff` |
| Semaphore | 7 (unused by the original) |

New code of SC lies in its flash from `002811e0` to `0028fe9f`; up to `0028ffff` is possible, so only 352 bytes are left. Without the screen CLASSIC it would be about 7 KB more. Its variables are at `018a2fd0-018a380d`, and those of the new pitch lock, of the tempo and the hidden picture and the ring of [HALO](#the-main-screen-halo) at `018d4b40-018fcb3f` and in internal RAM, `00004000-00007bff`. The version with the bit-rate change only contains neither the browser nor artist and title, and does not change pitch lock.

## What was tested

| Test | What it shows |
|---|---|
| [`test_card.py`](../mod/test/test_card.py) | SD, SDHC and SDXC cards from 30 MB to 128 GB start and mount; files near the end of the card are found; order, names and lengths are right; cards with only one working data line still work, and so does a controller that gets stuck on the new command; files without length information or without usable contents do not hold up the card; rubbish behind the music, cut-off files and wrong length headers do not disturb playing |
| [`test_files.py`](../mod/test/test_files.py) | saving, loading and formatting with SC's own commands leave exactly the same card behind as with the original program; the panel file of a card that only shows a message is neither deleted nor replaced; SDHC cards are never written; if the card is exchanged between two writes, the new card is not touched |
| [`test_damage.py`](../mod/test/test_damage.py) | cards with random damage neither hang the unit nor make it access foreign memory |
| [`test_play.py`](../mod/test/test_play.py) | files from 96 to 320 kbps, constant and variable, mono and stereo, 32 to 48 kHz, also fragmented: the audio equals ffmpeg's, and jumps land on the exact sample; music after digital silence, or interrupted by it, plays correctly. The real decoder program runs in a DSP emulator |
| [`test_disc.py`](../mod/test/test_disc.py) | an MP3 disc up to 192 kbps gives exactly the same decoder input and audio blocks as with the original file; a 320 kbps disc plays |
| [`test_controller.py`](../mod/test/test_controller.py) | the new card driver works with every behaviour of the SD controller with which both original drivers work; read errors are repaired and never taken for good data |
| [`test_stress.py`](../mod/test/test_stress.py) | random commands and card changes, with tasks interrupted at arbitrary points: in the end everything works, and an SDHC card never gets to the original start-up |
| [`test_events.py`](../mod/test/test_events.py) | quick cueing, pulling the card while playing, a loose card contact, cue points in other tracks, changing to CD and back, saving pads while a card is selected, a decoder that does not answer, SD-Audio cards and unreadable small cards going to the original code, but never an SDHC card, not even if cards are exchanged while the unit is busy |
| [`test_version.py`](../mod/test/test_version.py) | the start-up screen, drawn by SC's original code, shows the text of the MD program; it also tells when the MD file is the original or does not answer; everything else on the way to the main screen is as before, and then HALO says that there is no disc |
| [`test_browse.py`](../mod/test/test_browse.py) | the song browser together with SC's original screens and MD's names: keys, folders, BANK keys, 999 songs, 999 folders, question, pause, auto cue, display angles, card removed, MD silent; it writes only to its own memory; browsing while a song plays leaves no gap, and the chosen song starts with its first block |
| [`test_halo.py`](../mod/test/test_halo.py) | the main screen HALO: every picture is compared, dot by dot, with one that the test calculates itself from the description on this page: names of all lengths, times, all values and boxes, the ring at many places, cue pads and loops, up to 4,995 songs, audio CD, no card, no disc, and media without songs. From power-on, with and without a card, the main screen of the original never appears, not even for a moment. Other messages, MP3 discs and CLASSIC look as before. The original underneath does not draw a single visible dot; memory, stack and time |
| [`test_names.py`](../mod/test/test_names.py) | artist and title: tags of all versions and encodings, also damaged ones and with pictures, and file names; SC's original main screen with the new lines (CLASSIC): running text, remaining time, quick changes, browser, PLEASE WAIT, card removed or changed, CD, 999 songs, MD silent or older; the row of BPM, key and tempo and the boxes below it, dot for dot in 20 situations; everything else on the screen is as in the original; reading tags while a song plays leaves no gap |
| [`test_wav.py`](../mod/test/test_wav.py) | WAV and AIFF files of all accepted kinds, some of them written by ffmpeg: every sample arrives at SC as expected, also from a fragmented file; tones and speed with 48 kHz; files that cannot be used are refused; changes between WAV and MP3, also in the middle of a request; unreadable sectors, card pulled out; SC's original player plays a card with both kinds without a gap; the identity of a card without WAV files is the same as in 1.1.002, and with files of 16 bits and 44.1 kHz as in 1.1.003 |
| [`test_pitchlock.py`](../mod/test/test_pitchlock.py) | scratching with pitch lock, with SC's real DSP program: no click, pitch like a record, return after half a second; corrections by hand, tempo RESET, INSTANT CHANGE, pause, saving pads and pitch lock off give the same values for the DSP as the original |
| [`test_measure.py`](../mod/test/test_measure.py) | the figures agree with times taken from outside; both tests, also interrupted by requests, with a decoder that hangs and a card that is pulled out; nothing of the decoder test reaches SC; the page at all display angles, with large numbers, with MD silent or older |
| [`test_both.py`](../mod/test/test_both.py) | SC's original program and the modified MD program together: SC finds the tracks, plays a whole card without a gap and skips a file that cannot be played |
| [`test_exfat.py`](../mod/test/test_exfat.py) | the same contents on FAT32 and on eight kinds of exFAT cards up to 2 TB give the same songs, folders, lengths and decoder data; files and folders in pieces, damaged entries, folders that run in a circle, files above 4 GB |
| [`test_storage.py`](../mod/test/test_storage.py) | the file is created and used on FAT32 and exFAT, and every song on the card stays the same, sector by sector. The power fails after every single sector while it is created, and in the middle of a block while points are stored. Songs are found again under other names, tags and file systems. Nothing is written after NO, on small cards, with the switch at LOCK or to an exchanged card. Storing while 320 kbps plays leaves no gap |
| [`test_points.py`](../mod/test/test_points.py) | cue pads and loop follow the song with SC's original keys, player requests and EEPROM code; quick changes; question, YES, NO, no answer; MD silent; in the part `together`, both real programs with a card |
| [`test_settings.py`](../mod/test/test_settings.py) | both pages in the FUNCTION menu, no text hidden by the key legend at any display angle, storage in the EEPROM, pitch bend at all tempos, with RESET, in reverse and with effects on |
| [`test_pitch.py`](../mod/test/test_pitch.py) | SC's real code plans the jumps for 19 test songs: 2 of 296 kicks damaged. Loops, audio that arrives slowly, flaws between the kicks, claps and hats in time, a missing kick. With the real DSP program, the sound is the calculated one. Cue points, tempo changes, scratching, pause; nobody else uses the memory it takes. In the parts `clock_...`, every instruction takes the time that it needs on the unit: with 5 to 60 ms for a pass of the main loop no jump comes too late, and if there is far too little time, the original does them all |
| [`test_beat.py`](../mod/test/test_beat.py) | tempo and beat jump with the complete SC program in real time: the value of the tag at once, then 125 and 123.4 beats per minute exact to 0.01, with pitch lock on and off; songs whose tag is missing, wrong or counted twice as fast; the detector stops when the tempo is known; jumps with the keys land within 2 ms, also when MD delivers only 1.35 times as fast as the music, and the music never stops. With SC's real DSP program: 0.2 ms beside the beat, 1.3 ms of silence, no click |
| [`test_whole.py`](../mod/test/test_whole.py) | the same with the complete SC program: kernel, all tasks, interrupts, display. The new pitch lock is in charge after two seconds, on the main screen and on the measurement page, also with slower memory than assumed; 0 of 25 kicks damaged at +7 %, all within 5 ms. Cue pads react 3 ms later than with the original pitch lock. Loops set with the keys, and a push of the platter |
| [`test_repair.py`](../mod/test/test_repair.py) | damaged MP3 files with constant and variable bit rate, mono and stereo: the sound behind the damage is that of ffmpeg, at the right time, and nothing is louder than the song. Missing pieces, unreadable sectors, a card that fails completely, WAV files |
| [`test_output.py`](../mod/test/test_output.py) | DIGITAL OUT is open for files and closed for SD-Audio, messages and an older MD program; PLAY SELECT, other cards, card removed |
| [`simulate_update.py`](../analysis/scripts/simulate_update.py), [`rollback_test.py`](../analysis/scripts/rollback_test.py) | the file is accepted by the updater, and the original can be put back |

## What is known from the real unit

| Date | What was tried | Result |
|---|---|---|
| 24 Dec 2026 | update with a card of 128 MB, formatted in the usual way | refused: CUE PADS 1 and 2 lit, CUE PAD 3 flashing, as in the simulation |
| 24 Dec 2026 | update to version 1.0 (full), after `update-card.img` had been provided for this card | works |
| 24 Dec 2026 | version 1.0, 64 GB card with ordinary MP3 files | the files are read. So the SD controller MN5772 passes the new command CMD8 on, and this SDXC card works with FAT32. Not reported yet: bit rates, tempo, long playing |
| 24 Dec 2026 | version 1.0, songs of 320 kbps that begin with digital silence | some start garbled. The cause is known: the decoder loses count when a frame contains much more than its music needs. [Corrected](mp3-playback.md#silence-at-320-kbps) in version 1.1, see the next rows |
| 25 Dec 2026 | update to version 1.1 | works: `VNEXT 1.1` appears below DZ1200. So the changed SC program runs, and SC gets its answer from the new MD program. Not reported: the second line with the build code, and how the files got onto the card |
| 25 Dec 2026 | version 1.1, songs of 320 kbps that begin with digital silence | the garbled starts are gone. So the correction works with the real decoder, and this is the full version, because only that one contains it. Not reported: tempo, long playing |
| 25 Dec 2026 | versions 1.1.001 and 1.1.002 | the owner reports that they have been running on the turntable. So the updates to these versions worked, and their changed MD and SC programs run. Not reported: full or bit-rate version, the build codes, and how the [song browser](#song-browser) and [artist and title](#artist-and-title) look and behave |
| 25 Dec 2026 | version 1.1.003, [measurement page](#measurement-page), decoder test | the owner reports `DECODE 13.5 MAX 20` and `CARD 1028 MAX 32`. So this version runs, and the page and the decoder test work. At 44.1 kHz, 13.5 ms are 52 % of the 26.1 ms that a frame lasts, and the slowest frame took 77 %. The card gave 1028 KB per second, five times what a WAV file needs at +16 %. Not reported: bit rate and sampling rate of the song, `SPEED`, errors, the build code, and anything about playing |
| 25 Dec 2026 | version 1.1.003, [measurement page](#measurement-page), card test | the owner reports 1066 KB per second and 30 ms at most in order, 1064 and 32 ms scattered over the card. So the card test works, and it makes no difference where on the card the data lie. Every read of 32 KB took nearly the same time, about 30 ms. The simulation gives about 3,700 KB per second, 3.5 times as much: something in the real unit takes time that the model does not have ([possible reasons](card-speed.md#where-the-time-goes)). Not reported: which card, errors and repeated reads |
| 25 Dec 2026 | version 1.1.003, ten minutes of 320 kbps with the [measurement page](#measurement-page) | the owner reports `SPEED 1.36 MIN 1.34`, `BUF 8.6 MIN 8.4` and no errors. So the audio of this song arrives at least 1.34 times as fast as it is needed at normal tempo; +16 % needs 1.16, which leaves 15 %. The reserve of SC never sank noticeably. The speed is lower than the 1.4 to 1.5 of the simulation: about 18 ms pass for every frame, and the decoder needed only 13.5 of them in the decoder test. Not reported: the tempo that was set, and whether anything was heard |
| 25 Dec 2026 | version 1.1.003, a WAV file with the [measurement page](#measurement-page) | the owner reports `BUF 9.6 MIN 8.4` and `SPEED 6.0 MIN 5.78`; it sounds clean, and left and right are correct. So WAV files are played properly, and their audio arrives almost six times as fast as at normal tempo. That is just what the card delivers (1066 / 176 KB per second = 6.0), so the card sets the speed here. Not reported: tempo, playing time, errors, cue points, changes between WAV and MP3 |
| 25 Dec 2026 | update to version 1.1.003 with its `update-card.img` | the owner reports that the image from `mod/out-1.1.003` was used. So the image made by `build.py` works on the unit for this version, too. Not reported: card, build code on the display |
| 25 Dec 2026 | version 1.1.003, [song browser](#song-browser) | the owner confirms that it is readable and scrolls without dropouts. So the small font can be read on the round display, and fetching names from MD does not disturb the music. Not reported: loading a song, while playing and in pause; the other keys; the display angle |
| 25 Dec 2026 | version 1.1.003, loading from the [song browser](#song-browser) | the owner reports that the browser "works perfectly, even loading while playing". So choosing a song, the question before loading and the start of the new song work on the unit. Not mentioned separately: loading in pause, the display angle |
| 25 Dec 2026 | version 1.1.003, [artist and title](#artist-and-title) | the owner confirms that they look right on the round display. Not reported: long running texts, songs without a tag, remaining time, changing to CD and back |
| 25 Dec 2026 | version 1.1.003, [BPM from the tag](#beats-per-minute) | the owner confirms that the value appears. So MD reads the tag on the unit, and SC shows its value. Not reported: whether it follows the tempo, and a song without a value |
| 25 Dec 2026 | version 1.1.003, 320 kbps with tempo +16 % | the owner confirms that it plays cleanly. This agrees with the measured speed of 1.34, where 1.16 is needed. Not reported: which songs, for how long, and the figures of the measurement page |
| 26 Dec 2026 | version 1.1.004, [measurement page](#measurement-page), card test | the owner reports `CARD, 4 LINES`. So this version runs, and the card is read with four data lines: the driver did not have to fall back to one. That rules out one of the two [explanations for the speed of the card](card-speed.md#one-data-line-or-four), as far as this is the card that was measured before. Not reported: which card, the speed in this test, errors and repeated reads, the build code |
| 26 Dec 2026 | version 1.1.004, folders in the [song browser](#song-browser) | the owner was given the steps and what to look for, and reports that the test is OK. So the names of the folders are readable, every folder shows its songs, and a song loaded from one starts, without dropouts. Not reported in detail: number of folders, folders inside others |
| 26 Dec 2026 | version 1.1.004, [pitch lock and scratching](#pitch-lock-and-scratching) | the owner was given the steps and what to look for, and reports that the test is OK. So scratching sounds like a record, without clicks, the pitch comes back after letting go, and it stays the same when the platter is only nudged. Not mentioned: the pause of about 12 ms when the platter is grabbed |
| 26 Dec 2026 | version 1.1.004, [WAV files](#wav-files) with 24 bits and with 48 kHz | the owner was given the steps and what to look for, and reports that the test is OK. The steps were: 24 bits with 48 kHz at +16 % with the measurement page open, then the other two kinds. Reported afterwards: `SPEED 2.15 MIN 1.93`. So the processor is fast enough for the conversion, and pitch and length are right. The audio arrives at least 1.93 times as fast as at normal tempo, where +16 % needs 1.16; the calculation had given only 1.4. Not reported: which of the three files the figures belong to, `BUF`, `ERRORS`, and the playing time |
| 26 Dec 2026 | version 1.1.005, [new pitch lock](#new-pitch-lock) | the owner reports that it sounds worse than the original, and `LATE 13` on the measurement page. So this version runs, the settings page and the new row of the measurement page work, and with this song the new pitch lock does not. `LATE` is counted over four seconds, or since it was switched on if it is the first number after the page was opened. The simulation shows the same if a pass of SC's main loop takes 9 ms or more: then SC cannot listen ahead fast enough, no jump is planned (`JUMPS 0`), and only plain jumps to the platter are left, 13 in four seconds at +16 or -16 % **[run]**. Whether that is the cause is not known yet. Not reported: `JUMPS`, `LOOP` with both settings, tempo, song, the build code |
| 27 Dec 2026 | version 1.1.006, [new pitch lock](#new-pitch-lock) | the owner was given the steps and what to look for, and reports that it "works beautifully". So this version runs, and what sounded wrong with 1.1.005 is gone. That supports the explanation from the simulation: SC had too little time. Not reported: `LOOP`, `JUMPS`, `LATE`, `NEW` and `LOAD`, so it is not known for how much of the time the new pitch lock was in charge, and how much time SC has left; tempo, songs, the build code |
| 27 Dec 2026 | version 1.1.008, [new pitch lock](#new-pitch-lock) | the owner reports that it "works beautifully 80% of the time", but not consistently. So this version runs. That is less than the simulation had promised, and it had left out two things: music that arrives slowly after a jump, and corrections by hand, see [Where the original is still in charge](pitch-lock.md#where-the-original-is-still-in-charge). Whether they are what the owner hears is not known. Later the same day: "kicks are good 90% of the time", and the wish that what is between them gets better, too (F42). Not reported: which songs and tempo, what was done just before, loops, `JUMPS` and `LATE`, the build code. The files can only have come from `mod/out-1.1.008`, because there is no release yet |
| 27 Dec 2026 | version 1.1.008, [measurement page](#measurement-page) | the owner reports `NEW 100% LOAD 12%`. So the new pitch lock was in charge all the time during this measurement, and SC has enough time for it: 12 % is less than the 16 % of the simulation, which are for the main screen. Not reported: whether it sounded good or bad at that moment, song, tempo, `LATE`, `JUMPS` and `LOOP`, and whether it was the first value after the page was opened |
| 31 Dec 2026 | a card with 1,500 songs, [more than 999 songs](#more-than-999-songs) | the owner reports that it was tested on the turntable. Only versions from 1.1.005 on show more than 999 songs. Not reported: the version, how it went, how long the card took until it was ready, whether songs above 999 can be chosen and play, and the pause between songs 999 and 1,000 |

Version 1.0 has no version on the display, does not know the messages `NO MP3 FILES ON THIS CARD`, `NO FILE SYSTEM` and `READ ERROR`, does not protect the panel file of a card with a message, and does not hand a small card with read errors to the
original driver.

## What only the real unit can tell

| Question | Why the simulation cannot answer it | What happens if it goes badly |
|---|---|---|
| Is the SD clock right for every card? | The input clock of the controller is inferred (27 MHz). The new code uses the original's settings. | Read errors; the driver repeats and falls back to one data line. One card runs with four lines, so it did not have to. |
| How much time does SC's processor have left with the new pitch lock? | In 1.1.005 it was too slow. In 1.1.006 the new pitch lock works on the turntable. First figures from there, with 1.1.008 on the measurement page: `NEW 100% LOAD 12%`; `LOOP` and `LATE` are missing (T24). In the simulation it needs about 16 % of the time, also in 1.1.008, and up to 19 % in music without a steady kick, which now takes the clocks of every instruction into account. But the waiting times of SDRAM and DSP memory are estimated. With one and a half times as much waiting it still works, with two and a half times the original has to do the jumps. | `NEW` on the measurement page stays far below 100 %, and it sounds like the original. Keys and display get slow. Remedy: PITCH LOCK: ORIGINAL in the menu. |
| Does DIGITAL OUT work? | The switch is known from the service manual and from the original program, but the output was never tried. | Nothing is heard there. LINE OUT is not affected. |
| Does writing to a card work? | The command follows the one that the original uses for sample pads, but on cards above 2 GB nobody has tried it on this unit. | `FOLDER NOT CREATED` or `NOT SAVED` on the display. Use a card with copies for the first try. |
| Is the decoder fast enough at 320 kbps? | The estimate is 55 % load on average and 63 % at most, but it assumes memory without wait states. Measured with one song of 320 kbps: audio arrives at least 1.34 times as fast as at normal tempo, and +16 % needs 1.16. Playing at +16 % was clean, for a time that was not reported. Other songs can be heavier. | Dropouts at 320 kbps, first with tempo at +16 %. |
| Does SD-Audio still play? | Its copy protection is not part of the simulation. What was checked is that such cards get to the original code. | Step 3 below shows it, before you depend on the new version. |
| Do real cards show delays the model does not have? | Models are polite. | Short waits; SC has several seconds of audio in reserve. |

## Trying it on the turntable, in small steps

Each step has a purpose, and after each one you can go back with [the original files](rollback.md#going-back-step-by-step). How to install: [Doing an update](firmware-update.md#doing-an-update).

| Step | Install | Try | It shows |
|---|---|---|---|
| 1 | original files | normal use | card, pads and procedure work: **the way back is proven**. The display shows no difference |
| 2 | `--only-bitrate` | a CD-R with MP3 files of 192, 256 and 320 kbps, also with tempo +16 % | decoder speed |
| 3 | full version | the same disc, an SD-Audio card if you have one, saving and loading sample pads | nothing old is broken |
| 4 | same | a card up to 2 GB with a few MP3 files | reading files, titles, cueing |
| 5 | same | an SDHC card formatted as FAT32 | the new card start-up |

For step 2, put a file of 128 kbps on the disc as well. If the first file after switching on stutters, play that one for a moment and try again: then it was the decoder's
[start-up quirk](mp3-playback.md#a-start-up-quirk-of-the-decoder), which the full version avoids, and not its speed.

After steps 2 and 3, first look at the [start-up screen](#which-firmware-is-running). Steps 1 and 2 can be left out: a successful installation of the full version also proves that the procedure works, but if something is wrong afterwards, it is
harder to say what.

Keep SDHC and SDXC cards out of the unit whenever the original firmware is installed. Step 2 counts as original here.

## What the display says about a card

If a card cannot be played, the full version offers it as a single track with ten seconds of silence, and the title says why. Please note the text. From version 1.1.002 on, it stands in the place of the title and keeps running. Before, it ran across the display once, for about 15 seconds; with the switch on the rear set to CD PLAYER, only
after PLAY. To see it again, set PLAY SELECT to CD and back to SD.

| Text | Meaning |
|---|---|
| `NO SD AUDIO TRACK` | full version: a card up to 2 GB that is in order, but has no MP3 files and no SD-Audio that the original program can play. The original firmware and the version with the bit-rate change only show it for every card with ordinary MP3 files. [Which one is running?](#which-firmware-is-running) |
| `NO MP3 FILES ON THIS CARD` | the same for a card above 2 GB. SD-Audio is not supported on such cards |
| `NOT FAT32/EXFAT: FORMAT ON A PC` | a card above 2 GB that works, but has another file system, for example NTFS. Before 1.1.005: `NOT FAT32: FORMAT CARD ON A PC`, also for exFAT |
| `NO FILE SYSTEM: USE SD FORMAT` | a card up to 2 GB that works, but has no FAT file system. SD FORMAT in the unit erases it and makes it usable for music and sample pads |
| `CARD ERROR 2 (8:-1 V:0 H:0)` | the card did not start; example, see below |
| `READ ERROR (18:-5 V:0 H:0)` | the card started, but failed while the files were being looked for |

For the two errors: take the card out and put it in again, then try it in a PC, and try another card in the unit. For SC, a card with a message is a medium like any other: all of them together take one of the
[50 places](settings.md) for cue points, and if all places are in use, the oldest medium loses its place.

The numbers tell where it stopped:

| Part | Meaning |
|---|---|
| 2, 3, 4, 5 | the card did not get ready; gave no address; could not be selected; delivered no data |
| `8:-1` | the last command that failed, and how: -1 no answer, -2 wrong answer or controller busy, -3 sector refused, -4 no data, -5 transmission error |
| `V:` | form of CMD8 that was answered: 0 none, 1 with answer type, 2 without |
| `H:` | 1 = SDHC or SDXC |

`55:-1` means that the card answered nothing at all: look at the contacts and the card. `8:-1` with `V:0` means that the last thing that failed was the new command CMD8. It is known to work on a real unit, so suspect the card. With error 2, `H` is always 0.

## Rules for further changes

* **Writing to a card** is only allowed for `storage.c`, through `card_allow`, and only on cards above 2 GB. Every change there needs `test_storage.py`, above all the parts in which the power fails.
* Never write to flash, and never use `002f0000-002fffff` (this unit's SD-Audio keys).
* Task 2 has a stack of 4 KB, task 1 has 8 KB, both shared with interrupts: use static buffers.
* Task 1 waits for task 2, so task 2 must never wait for task 1.
* An answer to SC must come within 500 ms.
* The processor does not support word access to addresses that are not divisible by 4: it silently delivers wrong data. The simulator can look for that (`watch_memory`).
* Only one of the three SD drivers (SD-Audio, unit's own files, new code) may own the card at a time. The hand-over goes through `sda_mount_and_index`.

## Possible next steps

| Idea | Effort |
|---|---|
| Titles from ID3 tags in the song browser, too | medium: all tags would have to be read before sorting |
| Folders as albums | medium: SC plays several albums from a card **[run]**, but has no key to change the album |
| SD-Audio on 2 GB cards | one instruction. The original refuses these cards because of a calculation error: `0090f4e8` (file offset `0x46D08`) from `E3570002` to `E3560001`. **[run]**, but only the mounting and reading |
| Saving sample pads and panel data to large cards | large: the original file functions must be replaced by FatFs with writing enabled, which can damage a card if it goes wrong. There is a [draft](../mod/drafts/README.md) with a list of what is missing |
