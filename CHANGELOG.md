# Changelog

Versions of the modified SL-DZ1200 firmware. The number is `VERSION` in `mod/build.py`; from 1.1 on the unit shows it when it is switched on. What has been confirmed on a real turntable is listed in [docs/modifying.md](docs/modifying.md#what-is-known-from-the-real-unit).

## 1.1.014

Only simulated so far. Replace both `.DAT` files.

- **Four more main screens: LABEL, STICKER, LOW HORIZON and SKYLINE.** They show whatever HALO shows, in other places. FUNCTION menu, last page, MAIN SCREEN; HALO stays the one that is there at first. The layouts were chosen by the owner from mockups. See [The other four main screens](docs/modifying.md#the-other-four-main-screens).
- **Larger names on these four:** the artist is 10 dots high and the title 14, instead of 7. A name that is too long runs to the left, one dot in every picture, and is cut off along the round edge.
- **The beat jump of 1.1.011 is gone,** because the owner does not need it. TRIM - and TRIM + do nothing on the main screen again, as in the original, and REC and AUTO stand alone in their row.
- **CLASSIC, the main screen of 1.1.012, is gone** to make room. A unit on which it was chosen shows HALO after the update. MP3 discs show the original main screen, now with CUE BANK at its original place.
- While a name runs, the display takes 24 to 25 % of the processor's time in the simulation, otherwise 16 to 18 %; HALO takes 18 % and CLASSIC took 32 %. The new pitch lock works as well as with HALO.
- Fixed in HALO: when the place in the song reached one of the four diagonals of the ring, four dots there had the wrong brightness.
- Known limits: a title of 14 dots is nearly always too long to be read at once. Whether running letters leave a trail can only be seen on the turntable.

## 1.1.013

Only simulated so far. Replace both `.DAT` files.

- **Another main screen: HALO.** A large time in the middle, artist and title above it, everything else below, and the song as a ring around it: what is left is a full bar, with the cue pads and the loop, and a mark on the edge that goes around like a record. It shows whatever the screen of 1.1.012 shows, for songs from the card and for audio CDs. The layout was chosen by the owner from mockups. See [Main screen HALO](docs/modifying.md#main-screen-halo).
- **Without a card or disc the layout is the same:** NO SD CARD, NO DISC, NO SD AUDIO TRACK and NO CD AUDIO TRACK stand in the place of the title, above an empty time.
- **Long titles in two lines.** They no longer run: what does not fit takes turns. In a collection of 529 songs, 74 % of the titles can be read at once.
- **HALO is there after the update.** The screen of 1.1.012 is now called CLASSIC: FUNCTION menu, last page, MAIN SCREEN.
- **Less work for the processor:** in the simulation the display takes 18 instead of 32 % of its time, and keys are looked after about three times as often.
- The new pitch lock works in fewer, longer turns, because the main loop is faster now. In the simulation it learns the kick and the tempo as quickly as with 1.1.012.
- Known limits: the frames jump while a song plays, because the picture changes only five to six times a second; in pause they are exact. MP3 discs keep the original screen. REC, AUTO, REM and the size of the beat jump are only 5 dots high.

## 1.1.012

Only simulated so far. Replace both `.DAT` files.

- **BPM with two digits from the first second.** Until the unit has measured the tempo, it shows the value of the tag times the tempo, for example `129.38` for 125 at +3.5 %. If the tag is wrong by 0.1 or more, the measured value replaces it, in most songs after 3 to 18 seconds instead of 17 to 30. With the kicks of 180 songs of the owner, 167 are right at once and 178 in the end. Two digits therefore no longer mean that the tempo was measured. A song without a value in its tag shows a whole number at first, as before. See [Beats per minute](docs/modifying.md#beats-per-minute).
- **Song browser: BANK - and BANK +** jump to the previous and next first letter, in the list of folders, too. Held down, they go on letter by letter. On the main screen they choose the cue bank, as before. See [Song browser](docs/modifying.md#song-browser).
- **AIFF files** (`.aif`, `.aiff`) with 16 or 24 bits and 44.1 or 48 kHz, stereo or mono, like WAV files. AIFF-C only if it is not compressed. Artist, title, BPM and key come from an ID3 tag in the file. See [WAV and AIFF files](docs/modifying.md#wav-files).
- **WAV files with certain other parts in front of the music** were copied byte by byte from the card, which took much of the processor's time. Now they are nearly as fast as the others.
- **If there were AIFF files on a card before, its track numbers and its identity change,** because they are now in the list. Cue points that the unit has stored for the whole card are not found any more. Cards without AIFF files keep theirs.

## 1.1.011

Only simulated so far. Replace both `.DAT` files. Everything new is on the main screen, for songs from the card. The places of BPM, key, tempo and jump were chosen by the owner from mockups.

- **BPM with two digits after the dot,** such as `125.30`. The unit measures the tempo from the kicks while the song plays; until then the whole number of the tag is shown. In 100 songs of the owner, 92 got their two digits within 50 seconds, most of them after 17, and 91 of these are exact to 0.01. It needs a steady kick, and works with pitch lock on or off. See [Beats per minute](docs/modifying.md#beats-per-minute).
- **Key of the song,** from the tag (`TKEY`), dark on a light box. It is the key that is heard: without pitch lock it moves with the tempo. As `Gm` or as `6A`. See [Key of the song](docs/modifying.md#key-of-the-song).
- **Beat jump:** TRIM - and TRIM + jump 16 beats back or forward, and the beat goes on. 2, 4 and 8 beats can be chosen, too. The size stands between REC and AUTO CUE. In the simulation the jumps land within 1 ms of the beat, also ten after each other. See [Beat jump](docs/modifying.md#beat-jump).
- **Settings:** a third page in the FUNCTION menu, one line below PITCH LOCK, with BEAT JUMP and SONG KEY.
- While the unit listens for the tempo with pitch lock off, one pass of SC's main loop takes 25 instead of 23.5 ms. That ends after about half a minute.
- The tempo is written closer together to make room, and REC and AUTO CUE are one row higher.
- Known limits: at 320 kbps, two jumps of 16 beats forward need about 20 seconds between them, because the music has to be in memory; two of 8 beats do not. While a loop runs there is no beat jump. The unit remembers the measured tempo of the last 64 songs, but only until it is switched off. With CD selected, everything is as before.

## 1.1.010

Only simulated so far. Replace both `.DAT` files. Everything new is about the [new pitch lock](docs/modifying.md#new-pitch-lock); all figures are simulated.

- **Claps and hats are in time.** At a strong clap or hat the sound now has to be near the platter, too, and it may jump with a short fade of 12 instead of 23 ms. In 52 songs of the owner they land on average 2.8 ms beside their usual place at +6 %, and 3.4 at -12 %. With 1.1.009 it was 4.3 and 5.2, with the original about 3 and 8.
- **Missed kicks:** if the kicks come at regular intervals and one is not recognised, for example behind a loud sound, its place is known all the same.
- **Pushing and braking the platter:** the new pitch lock stays in charge as long as the speed is between about -17 and +17 %. In the simulation it is away for 0.4 seconds at most, before it was 0.6.
- **Music without a steady kick:** guessed kicks no longer keep the sound away from the platter.
- Voices, synths and hats have 15 to 35 % more flaws than with 1.1.009, but still 55 to 80 % fewer than with 1.1.008. That is the price for the better timing.
- It needs 17 % of the processor's time, 1.1.009 needed 15 to 16. In music without a steady kick it is 18 to 19, at most 21.
- Known limits: as in 1.1.009, except for claps and hats.

## 1.1.009

Only simulated so far. Replace both `.DAT` files. Everything new is about the [new pitch lock](docs/modifying.md#new-pitch-lock); all figures are simulated.

- **Better sound between the kicks.** The jumps are now planned together, from one kick to the next, so that they are heard least: bass and middle are compared separately, and the treble decides when. In voices and synths there are 65 to 70 % fewer flaws than with 1.1.008, in claps and hats 85 to 95 %. Measured with 68 songs of the owner. Kicks stay as whole as before, and with a steady beat they land within about 4 ms of each other. See [Between the kicks](docs/pitch-lock.md#between-the-kicks).
- **It takes over much sooner after loading or searching:** after 0.3 to 0.7 seconds at 320 kbps, before it was 3 to 5.4 (B8).
- **It works in loops,** also in those of half a beat. In 1.1.008 the original made all the jumps in a loop of one beat (F39).
- **After a strong push of the platter** it is back after 0.6 seconds instead of 1.2, and the kick does not have to be learned again.
- **The tempo slider:** when it is moved, the sound stays within 17 ms of the platter instead of 30.
- It needs no more of the processor than before: 15 to 18 % of the time, up to 20 % in music without a steady kick.
- Known limits: claps and hats land a little less exactly than with 1.1.008, at +6 % on average 4.1 instead of 3.0 ms beside their usual place, at -12 % 5.5 instead of 3.5 (original: 3.1 and 8.0). At +16 and -16 % the jumps are so close together that some of them can be heard. If two kicks follow each other within 170 ms, both are a few milliseconds beside their place. In a few songs the wrong sound is learned as the kick, or none.

## 1.1.008

Runs on a real turntable since 27 December 2026. The owner reports that the new pitch lock works beautifully about 80 % of the time, but not always. All figures below are simulated. Replace both `.DAT` files.

- **The new pitch lock works with real music, too.** Measured with 529 songs of the owner, mostly house and techno: 0.6 to 4 % of the kicks are damaged. With 1.1.007 it was 22 to 32 %, with the original about half. The version before had only been tested with artificial songs, and for these it was good enough. See [Real music](docs/pitch-lock.md#real-music).
  - It learns the kick of the song and finds it everywhere, also behind a loud bass note, and always at the same place.
  - A mistake is gone that was in 1.1.006 and 1.1.007 (B7): when the music began in the middle, for example at a cue point, bass notes counted as kicks, too.
  - It needs no more of the processor than before: 16 % of the time, and up to 19 % in music without a steady kick.
- **Known problem (B8):** after a song is loaded while playing, or after a search, the original pitch lock still makes the jumps for 3 to 5 seconds at 320 kbps, and after a strong correction of the platter by hand for about a second. Cue pads are not affected in this way. See [Where the original is still in charge](docs/pitch-lock.md#where-the-original-is-still-in-charge).
- Known limits: in loops of up to about 4 beats, the original pitch lock still makes many or all of the jumps (F39). In a few songs the wrong sound is learned, or none. Of 251 songs, 142 are clearly better than with 1.1.007 and 4 are worse, with 9 to 24 % of their kicks damaged.

## 1.1.007

Only simulated so far. Replace both `.DAT` files. **Known problem:** with real music, 22 to 32 % of the kicks are damaged. That is better than the original, but 1.1.008 is much better.

- **The new pitch lock is on from the start** and is called NEW. PITCH LOCK: ORIGINAL in the menu brings back the original's, and stays after switching off. After an update from 1.1.005 or 1.1.006 it is on, whatever was chosen there. See [New pitch lock](docs/modifying.md#new-pitch-lock).
- **It leaves more kicks untouched.** A jump now lands at most 3.4 ms from the place of the platter, before it was 10. In the simulation with 19 songs, 8 instead of 12 of 296 kicks are damaged, 71 instead of 57 % stay completely untouched, and hats and claps land within 14 instead of 18 ms. It also needs only about half as many instructions.
- Known limit, as in 1.1.006: in loops of up to about 4 beats, the original pitch lock still makes many or all of the jumps, because the new one has to start again at every pass (F39).

## 1.1.006

Reported from a real turntable on 27 December 2026: it runs, and the new pitch lock works. Everything else that is new has only been simulated so far. Replace both `.DAT` files. What was new in 1.1.005 is in this version, too; for the first try, use a card whose music you also have elsewhere.

- **The new pitch lock is in time.** In 1.1.005 it was far too slow for the turntable (B6): on the main screen, SC's processor needs 16 to 26 ms for one pass of its main loop, and the pitch lock had counted on 9 at most. It now needs half the time, does as much in every pass as is necessary, and leaves the jumps to the original method as long as it is not ready. In a simulation of the complete SC program with real clock times, all kicks stay whole at +7 % and land within 5 ms of each other. With the original all of them are damaged, and with 1.1.005 they landed within 40 ms. It is still off at first: PITCH LOCK: NEW (TEST) in the menu. See [New pitch lock](docs/modifying.md#new-pitch-lock).
- **The measurement page shows whether it keeps up:** a third text in the last row, `NEW 98% LOAD 15%`: for how much of the time the new pitch lock was in charge, and how much of the processor it needed.
- **DIGITAL OUT works for MP3 and WAV files from the card.** The original switches this output off for every card. For SD-Audio it stays off, as Panasonic intended. See [Digital output](docs/modifying.md#digital-output).
- **Damaged files play on.** A damaged place in an MP3 file, or one that the card cannot read, is replaced by silence of the same length. Before, the song ended there with TRACK ERROR. See [Damaged files](docs/modifying.md#damaged-files).
- **Newer cue points are no longer hidden** by an old panel file on a card up to 2 GB whose songs have been changed on a PC. A defect of the original.
- **Jumping within a song starts about 15 ms earlier** at 320 kbps (calculated from the measured speed of the card), because less is read before the first sound.
- The main screen takes less of the processor than in 1.1.005, so keys and display react a little faster.
- Settings page: the last letter of `ORIGINAL` was hidden by the key legend.

## 1.1.005

Runs on a real turntable since 26 December 2026. **Known problem: the new pitch lock sounds worse than the original there. Leave PITCH LOCK at ORIGINAL, or install 1.1.006, where it works.** Everything else that is new has only been simulated so far. Replace both `.DAT` files.

This is the first version that writes to the music card. It only does so on cards above 2 GB, and only after you have said YES. **For the first try, use a card whose music you also have elsewhere.**

- **Cue pads and loop for each song.** When a card above 2 GB is inserted and nothing plays, the display asks whether to save them on this card. YES creates the folder `SLDZ1200`. From then on every song brings its own cue pads and loop, also after its name, tags or folder have been changed on a PC, and after songs were added or removed. A pad can then no longer jump to another song; the ten places of the cue bank still can. After NO, everything is as before. See [Cue points for each song](docs/modifying.md#cue-points-for-each-song).
- **The time box is a progress bar**, for the card and for audio CDs: what has been played is dark. Below it are marks for the cue pads and the loop. See [Time box as progress bar](docs/modifying.md#time-box-as-progress-bar).
- **Pitch bend:** TYPE - and + slow the song down and speed it up while they are held, by 2 %. Only while no effect is on. See [Settings and pitch bend](docs/modifying.md#settings-and-pitch-bend).
- **Settings page** in the FUNCTION menu, below AUTO CUE LEVEL: size of the pitch bend, cue pads for each song or for the whole card, pitch lock.
- **New pitch lock, off at first.** Set PITCH LOCK to NEW (TEST) in the menu. It leaves kick drums whole and puts them at their exact place. In the simulation 4 % of the kicks are damaged, with the original half of them. Whether the processor is fast enough can only be seen on the turntable: the last row of the measurement page shows it. See [New pitch lock](docs/modifying.md#new-pitch-lock).
- **exFAT cards**, so SDXC cards work as sold. Microsoft holds patents on exFAT: check the terms before giving this version to anybody else.
- **Up to 4,995 songs** on a card instead of 999. With more than 999 songs there can be a short pause between songs 999 and 1,000, and at every further 999.
- The message for a card with an unknown file system is now `NOT FAT32/EXFAT: FORMAT ON A PC`.

## 1.1.004

Runs on a real turntable since 26 December 2026. Everything that is new was tried there and works. Replace both `.DAT` files.

- **WAV files with 24 bits and with 48 kHz**, stereo or mono, also both together. SC only takes 16 bits and 44.1 kHz, so the lowest 8 of 24 bits are left out, and 48 kHz is converted. See [WAV files](docs/modifying.md#wav-files).
  - If a card already contains such files, the unit may take it for another card once, and cue points that were stored for it are not found any more. Other cards keep theirs.
- **Folders in the song browser:** the left key leads from the list of songs to a list of the folders. It only does so if there are songs in more than one folder. EXECUTE still closes the browser. See [Song browser](docs/modifying.md#song-browser).
- **Scratching with PITCH LOCK on** sounds like a record: pitch lock steps aside while the platter is far from its speed, and comes back when it has run steadily for half a second. See [Pitch lock and scratching](docs/modifying.md#pitch-lock-and-scratching).
- The card test of the measurement page shows whether the card uses one data line or four.

## 1.1.003

Runs on a real turntable since 25 December 2026, and the measurement page with both tests works there. WAV files and 320 kbps at +16 % play cleanly, and the BPM from the tag appears. The slower running text has not been reported yet. Replace both `.DAT` files.

- **WAV files** from the card: 16 bits, 44.1 kHz, stereo or mono. They are in one list with the MP3 files. On a card that already contained WAV files, the track numbers change and stored cue points are not found any more. See [WAV files](docs/modifying.md#wav-files).
- **BPM from the ID3 tag** instead of the measured value, if there is one. See [Beats per minute](docs/modifying.md#beats-per-minute).
- **Measurement page** for the real unit: hold EXECUTE for two seconds. It shows buffer level, speed of decoder and card, and read errors, and has a decoder test and a card test. See [Measurement page](docs/modifying.md#measurement-page).
- Long artists and titles run at half the speed, one dot every 0.1 s, so that they leave less of a trail on the display.

## 1.1.002

Has been running on a real turntable (25 December 2026). Artist and title look right on its round display (seen with 1.1.003). Replace both `.DAT` files.

- **Artist and title on the main screen**, when the card is selected. They come from the ID3 tag; what is missing there is taken from file names like `Artist - Title.mp3`. Long texts scroll. See [Artist and title](docs/modifying.md#artist-and-title).
- The track number is smaller and stands below CUE BANK, which moves up by two rows. In remaining-time mode, `REM` beside the artist replaces REMAIN.
- With CD selected, only the position of CUE BANK changes.
- Letters like ł, š or ő in names appear as the plain letter instead of `_`.

## 1.1.001

Has been running on a real turntable (25 December 2026). The song browser works there, also loading a song while another one plays (seen with 1.1.003). Replace both `.DAT` files.

- **Song browser:** EXECUTE on the main screen shows all songs of the card, while the music goes on. The four keys below the display scroll, load and close. If a song is playing, the display asks before it loads another one. See [Song browser](docs/modifying.md#song-browser).
- The first line of the version below DZ1200 is drawn in the smaller font if it has more than 10 characters.
- Not yet: folders. All songs are in one list.

## 1.1

Runs on a real turntable since 25 December 2026. The first version that also changes SC's file: both `.DAT` files have to be replaced.

- Shows the version and a build code below DZ1200 at start-up.
- The display says why a card cannot be played, instead of NO SD AUDIO TRACK.
- Songs of 320 kbps that begin with digital silence no longer start garbled. Confirmed on the turntable.
- Protects the panel file of a card that only shows a message.
- Hands small cards with read errors to the original driver.

## 1.0

Runs on a real turntable since 24 December 2026.

- MP3 up to 320 kbps from disc and card.
- Ordinary MP3 files from the SD card.
- SDHC and SDXC cards, formatted as FAT32.
- Known problem: some songs of 320 kbps that begin with digital silence start garbled. Corrected in 1.1.
