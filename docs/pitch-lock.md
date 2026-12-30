# Better pitch lock

How pitch lock works today, why it damages kick drums, and what could replace it. Researched on 25 and 26 December 2026. **Method D has been in the firmware since version 1.1.005, switched off at first. In the first test on the turntable it came too late and sounded worse than the original. Since version 1.1.006 it works there (27 December 2026), and from version 1.1.007 on it is switched on from the start. Version 1.1.008 learns the kick of the song, which matters for real music. Version 1.1.009 plans the jumps in another way, so that voices, synths and hats suffer less, see [Between the kicks](#between-the-kicks), and 1.1.010 also keeps [claps and hats in time](#claps-and-hats-in-time).**

**In short:** the original jumps about four times per second without looking at the music, and damages about half of all kick drums. With look-ahead, the unit could play nearly all kicks undamaged and place them more exactly than today. This is method D below, [F28](backlog.md#features) in the backlog. It needs 34 words of changed DSP code and new C code in SC.

Marks: **[run]** = in the simulation, **[code]** = read from the program, **estimated** = calculated.

## The original

With pitch lock the DSP plays the audio at normal speed, while the platter moves on at its own. To stay near the platter, it cross-fades to the platter's position from time to time ([details](../analysis/notes/dsp_fx_engine.md#8-key-lock-624f-4b2e)). It waits 200 ms (for tempo changes up to about 15 %), then takes the first moment where the two waves cross in the same direction, and fades within 23 ms.

* The waves cross, but they do not match. In the fade the bass often cancels out.
* The program does not know whether a kick is just beginning. A jump then removes, repeats or weakens its beginning.

## Methods

All of them play the original samples at normal speed, as the DSP does now. They differ only in when they jump, and where to.

| | Method | New DSP code |
|---|---|---|
| A | as the original, with pieces twice as long | none, a table of 17 words |
| B | SC's ARM processor chooses the moment: where the waves match and no attack is near | none, but the ARM writes into variables of the DSP |
| C | it also chooses the place, up to 10 ms before or behind the platter, where the wave repeats itself | 34 words |
| **D** | as C, and the last jump before each kick puts this kick at its exact place, ±2 ms. If nothing matches there, a cut of 6 ms right before the kick does it, and the kick covers it | the same 34 words |

The ARM can look ahead because the next seconds of audio are already in SC's memory. The kick detector needs 2 s.

## Results

**[run]** 511 kicks in 17 test songs, tempo changes from 1.5 to 8 %. The first number is for the nine songs with which D was tuned, the second for eight songs that were not used before.

| | Kick damaged | Kick untouched | Bass of the kick drops by 3 dB | Kicks land within | Hats and claps land within |
|---|---|---|---|---|---|
| Original | 55 / 40 % | 13 / 23 % | 27 / 15 % | 7 / 10 ms | 9 / 10 ms |
| A | 26 / 26 % | 48 / 51 % | 12 / 16 % | 18 / 16 ms | 20 / 18 ms |
| B | 6 / 5 % | 60 / 70 % | 7 / 5 % | 19 / 20 ms | 28 / 25 ms |
| C | 4 / 1 % | 59 / 69 % | 0 / 0 % | 16 / 18 ms | 23 / 23 ms |
| **D** | **4 / 4 %** | 58 / 68 % | 0 / 2 % | **3 / 4 ms** | 19 / 18 ms |

* *Damaged:* the first 70 % of the kick differ from the original kick by more than -10 dB. *Untouched:* by less than -30 dB. *Land within:* distance between the earliest and the latest kick of a song, compared with their exact places, on average over the songs.
* The owner's aim is an error below 10 ms, because more can be heard. With D, 1.6 % of the kicks are more than 5 ms away from the middle, with the original 10 %.
* At +16 and -16 % the original damages 82 % of the kicks, D none, and they land within 2.4 ms. No kick stays completely untouched there. Two songs only.
* The original repeats 5 to 7 % of the hats and claps between the kicks and loses 4 to 13 %. D does neither.

### What did not help

* **Another length of the cross-fade.** With 12 ms the bass drops less often, but 56 / 51 % of the kicks are damaged; with 46 ms it is 53 / 45 %, and the bass drops more often. The DSP also reads this length only when it starts (`53DB` to `53EE`), so writing the word `D4` later has no effect. **[code]**
* **Splicing bass and treble separately.** Hats then land within 4 to 5 ms, but 13 to 17 % of the kicks are damaged. This was a first try and is not in the scripts.
* **Stretching in the frequency domain,** as studio programs do. Estimated to need more time and memory than the DSP has left. Rubber Band placed the kicks exactly, but weakened the click of about half of them.

## Weak points of D

* **Hats and claps** between the kicks still move by 18 to 19 ms. To match, a jump must skip whole waves of the bass, and at 55 Hz one wave lasts 18 ms.
* **Kicks that are not recognised** are treated as in C. In such a song the kicks landed within up to 14 ms. All were found in 14 of the 17 songs, and 75, 79 and 97 % in the others: two with long 808 kicks, one with a fast breakbeat. In real songs this is what decides, see [below](#real-music).
* **The songs above are synthetic.** With real music, versions up to 1.1.007 were much worse. That is why 1.1.008 has another detector, see [below](#real-music).
* **Loops** (solved in 1.1.009)**:** when the platter jumps back, everything that is known about the music is thrown away, and the original makes the jumps until enough is known again: 0.7 to 1 s after a cue pad **[run]**. In a loop of 1 beat the new pitch lock is never in charge, in one of 4 beats 60 % of the time (F39).
* **Putting hats and claps in place, too,** does not work with these means: with every hat as exact as a kick, 64 to 71 % of the kicks are damaged. **[run]**

## How it is built

The change of the DSP program, 32 new words and 2 changed ones, is in [`compare.py`](../analysis/pitchlock/compare.py). Where the program begins a new piece (`626A`), it calls the new code. If the ARM has written a jump into the unused word `C4` of the mailbox (ARM `40188`), the piece begins that far from the *sound*, otherwise at the platter, as before.

For a splice, the ARM

1. writes the length of the fade (`70B0`, and `70AD` = 44100 - length),
2. writes the jump in words, which is twice the number of samples (`C4`),
3. writes the value of `70AD` into the counter `70B1`. The fade begins with the next sample.

The table `29A7` gets large values, so that the DSP jumps by itself only if the ARM has been silent for half a second.

**[run]** With the program from the update file, the splices of D begin at the planned sample, the output differs by 4 units of 16 bits at most from the calculated one, and the DSP needs no more time than before.

The code is [`pitch.c`](../mod/sc/pitch.c). It works with whole numbers, but otherwise like `matched()` in [`pitchlock.py`](../analysis/pitchlock/pitchlock.py). Different are:

* The moment of a jump can be up to 1 ms later than planned, because the timer gives the order. The distance stays the same, so the waves still match.
* The exact place is always looked for with 512 samples from the middle of the fade.
* While everything goes well, the timer sets the counter of the DSP back, so that it never jumps by itself. If sound and platter are more than 45 ms apart, the timer orders a plain jump to the platter.

**[run]** Results of SC's compiled code with 19 songs ([`test_pitch.py`](../mod/test/test_pitch.py)): 12 of 296 kicks damaged (4 %). In 17 songs they land within 0 to 4.4 ms, in the two difficult ones (808 at +6 %, hard breakbeat at +6 %) within 13 and 15 ms. The version in 1.1.005 needed 6 to 7.5 million instructions a second from internal RAM, and up to 110,000 in one pass of the main loop. The one in 1.1.006 needs 3.2 to 3.7 million for the same result.

**[run]** With the complete SC program in real time ([`test_whole.py`](../mod/test/test_whole.py)), main screen, +7 %, 25 kicks after the first two seconds:

| | Kicks damaged | Kicks land within |
|---|---|---|
| Original | all | 4 to 8 ms |
| 1.1.005 | 5 | 40 ms |
| **1.1.006** | **0** | **3 to 5 ms** |

### Shorter jumps, since version 1.1.007

Up to 1.1.006 a jump could land 450 samples (10 ms) from the platter, to find a place where the waves match. 150 samples (3.4 ms) are better: the program then waits for a moment when they match near the platter. **[run]** SC's compiled code with the same 19 songs:

| | Kicks damaged | Kicks untouched | Kicks land within, worst song | Hats and claps land within | Million instructions a second |
|---|---|---|---|---|---|
| 1.1.006, 10 ms | 12 of 296 | 57 % | 3.4 ms, 15.1 | 18.2 ms | 3.5 |
| **1.1.007, 3.4 ms** | **8 of 296** | **71 %** | 3.5 ms, 15.9 | 14.0 ms | 1.9 |

At +16 and -16 % nothing changes. In the model, 5 ms gave nearly the same result. Jumps closer together (`LIMIT` 500 or 600 instead of 800) are worse: at +16 and -16 %, 15 to 53 % of the kicks are then damaged.

## Real music

**[run]** On 27 December 2026 measured with 529 songs of the owner, mostly house and techno at 116 to 136 beats per minute, with tempo changes of 3 and 6 %. **Real music is harder than the test songs above, and the detector for kicks is the reason, not the jumps.**

A finished song has no separate kick drum. The reference is therefore the song's own kick, averaged on the beat grid of the whole song and searched everywhere. In a typical song these places are within 0.4 ms of the grid. Songs with a kick on less than 80 % of the beats are left out. *Damaged* means the same as above, but is measured in the finished song between 35 and 300 Hz.

| | Kicks damaged | Kicks untouched | More than 5 ms away |
|---|---|---|---|
| Original | 50 / 47 % | 35 / 33 % | 12 / 10 % |
| 1.1.007, SC's compiled code | 32 / 22 % | 65 / 75 % | 10 / 8 % |
| the same without B7 | 20 % | 78 % | 14 % |
| the same in Python | 20 / 18 % | 78 / 80 % | 14 / 13 % |
| D with a detector that learns, in Python | 3 / 0.9 % | 96 / 99 % | 2 / 0.5 % |
| **1.1.008, SC's compiled code** | **3.8 / 0.6 %** | **96 / 99 %** | **2.3 / 0.4 %** |
| D if every kick were known | 0.4 % | 99.6 % | 0 % |

The first number is for 51 songs (1,279 kicks) at the place with the strongest beat. The second is for 251 songs (6,183 kicks) at a random place, none of which was used for choosing the numbers of the new detector; 158 more songs had no steady kick at that place.

What is wrong with the detector of 1.1.007:

* **A mistake in 1.1.006 and 1.1.007 (B7):** when it starts in the middle of music, the mean level before each sound is too low from then on, so that bass notes count as kicks, too. All test songs begin with silence, and there it makes no difference.
* **It looks at the wrong band.** Below 400 Hz a bass note is often louder than the kick: 18 % of the kicks disappear behind one, and 12 % seem too weak. A kick sweeps from about 500 down to 50 Hz, so between 100 and 600 Hz it stands out.
* **The place is not exact.** It takes the nearest attack of any sound, often a hat or a clap: 35 % of the kicks it finds are more than 2 ms away from their usual place.

What the new one does: it compares the sounds that jump up between 100 and 600 Hz in the last four seconds, takes the largest group of equal ones as the kick, and looks for this pattern everywhere. That finds kicks behind bass notes, too, and always at the same place. It never uses more audio than the unit knows at that moment. Within 2 ms of the right place are 98 % of the kicks (strongest beat) and 96 % (random place), before 55 and 57 %.

### In SC's code, since version 1.1.008

[`pitch.c`](../mod/sc/pitch.c), "which sounds are kicks", does the same with less work and the same result:

* It compares only the eight strongest sounds of four seconds with each other. The pattern is the strongest member of the largest group, not a mean.
* Everything is compared with half the number of values, and only where the level between 100 and 600 Hz rises. That is a quarter of all places.
* Until the pattern has been compared with everything that is known, the plans go on with the largest rises as kicks.

**[run]** In real time on the main screen, with 25 real songs and tempo changes of 3 to 10 %: 0.2 % of the kicks damaged, no jump too late, 16 % of the processor's time; 1.1.007 damages 16 % and needs as much time. In 38 passages without a steady kick it needs 17 %, 19 at most.

**[run]** Larger tempo changes, the same 43 songs (1,066 kicks) at a random place. The first number is for faster, the second for slower:

| Kicks damaged | 6 % | 12 % | 16 % |
|---|---|---|---|
| Original | 56 / 47 % | 56 / 49 % | 62 / 64 % |
| 1.1.007 | not measured | 33 / 23 % | not measured |
| **1.1.008** | **0.3 / 0.1 %** | **0.6 / 0.2 %** | **1.0 / 0.3 %** |

With 33 more songs at 12 % it is 1.5 / 1.2 %. There, 94 to 95 % of the kicks stay untouched; at 16 % only about half, because the jumps are too close together to miss every kick completely. In real time on the main screen, 23 songs at 12 and 16 %: at most 0.9 % damaged, one jump too late in all, 15 to 18 % of the processor's time.

**Not known:** how often kicks are damaged in music without a steady kick, because there is no reference. In 3 % (random place) to 10 % (strongest beat) of the songs, more than a tenth of the kicks is still damaged: there the wrong sound was learned, or none. Compared song by song at the random places, 142 of 251 songs have at least 5 percentage points fewer damaged kicks than with 1.1.007, and 4 have more: 9 to 24 % instead of 0 to 7.

The synthetic songs did not get worse, the four breakbeats among them included: 6 instead of 8 of 296 kicks damaged, 73 instead of 71 % untouched, and in the worst song they land within 9.3 instead of 15.9 ms.

### Where the original is still in charge

**[run]** All figures above are for a song with 8.7 s of music in memory, a platter that nobody touches, and no loop. The owner reports that 1.1.008 works beautifully about 80 % of the time on the turntable, but not always. These are the moments when the original makes the jumps, with 21 real songs at +6 and +12 %:

| | The original is in charge for | Kicks damaged meanwhile | Afterwards |
|---|---|---|---|
| a new place at 320 kbps: loading while playing, search | 4.3 / 5.4 s (3 s at -6 %) | 40 to 60 % | less than 1 % |
| the same with a WAV file | 0.3 s | | less than 1 % |
| a correction by hand of 12 % for 0.3 s | about a second | 22 / 40 % within two seconds | less than 1 % |
| a cue pad | 0.7 to 1 s | | |
| loops up to about 4 beats | much of the time or always (F39) | | |

* **Why a new place takes so long:** at 320 kbps the music arrives at 1.35 times normal speed, as measured on the turntable. At +12 % that leaves 0.23 s more in memory for every second, and the new pitch lock waits for 1.5 s. The simulation assumes that 0.33 s are there at first; this has not been measured. A cue pad has 6 s of its own in memory.
* **Why a correction does:** the original follows the platter when it is more than 7 % too fast or 11 % too slow, and needs half a second of steady running before it holds the tempo again. The new pitch lock then forgets everything.
* **Claps and hats** are not protected on purpose. Of the strongest sounds between 1.5 and 9 kHz, 4 to 7 % are damaged, with the original 16 to 19 %. This can be heard, too, and the figures for kicks do not show it.

Which of these the owner hears is not known (B8).

**[run]** Version 1.1.009 closes most of these gaps:

| | 1.1.008 | 1.1.009 |
|---|---|---|
| a new place at 320 kbps, +6 / +12 / -8 % | 4.3 / 5.4 / 2.9 s | 0.5 / 0.7 / 0.3 s |
| a correction by hand of 12 % for 0.3 s | 1.2 s | 0.6 s, 0.5 of them because the original needs that long to hold the tempo again |
| loop of 1 beat, share of the time in charge | 0 % | 97 to 100 % |
| loop of 4 beats | 67 % | 99 % |

It begins with about half a second of music in advance, keeps what it knows when the platter jumps to a place that has been analysed already, and always keeps the pattern of the kick. At the end of a loop the DSP puts platter and sound together at its beginning, as seen in its program in the emulator.

### Between the kicks

**[run]** The owner reports that with 1.1.008 the kicks are good about 90 % of the time, and asks for the rest to become better, too. So on 27 December 2026 the flaws of the jumps were measured in three bands, see [`between.py`](../analysis/pitchlock/between.py): the difference of the two pieces that are faded into each other, against the level of the music around. Above -10 dB counts as a flaw; no listening test stands behind this limit. 44 real songs that were not used for finding the method, all in Python:

| Flaws a second, 300 to 2,000 Hz / above 2,000 Hz | +3 % | +6 % | -6 % | +12 % | -12 % | +16 % |
|---|---|---|---|---|---|---|
| Original | 2.8 / 2.6 | 2.9 / 2.7 | 2.4 / 2.0 | 2.7 / 2.6 | 2.6 / 2.3 | 3.3 / 2.8 |
| Method of 1.1.008 | 0.7 / 0.7 | 1.6 / 1.7 | 1.4 / 1.6 | 2.2 / 2.0 | 2.0 / 1.9 | 2.8 / 2.7 |
| **Search, one path** | **0.1 / 0.0** | **0.3 / 0.1** | **0.2 / 0.2** | **0.5 / 0.4** | **0.4 / 0.4** | **0.9 / 0.7** |

Below 300 Hz the flaws fall from 0.2 to 0.7 a second to 0.1 to 0.2. Of the strongest claps and hats, less than 1 % are damaged instead of 1 to 10 %, and of the kicks 1.4 to 4.0 instead of 3.1 to 5.9 %.

* **What is wrong in 1.1.008:** it compares the pieces in one signal in which the bass is loudest, so it does not notice voices and synths. And it takes the first jump that is good enough.
* **What the search does:** between two kicks it looks for the cheapest sequence of jumps. Bass and middle are compared separately, each against its own level. The treble never matches, so there it jumps where it is quiet.
* **It can be cheap.** Following only the one or two cheapest paths is nearly as good as all of them: 0.24 to 0.6 million multiplications a second with one path. The search of 1.1.008 needs about 0.5 (estimated).
* **Without a steady kick** it does as well: it plans half a second and uses the first 0.3 s of that.

### In SC's code, since version 1.1.009

**[run]** [`pitch.c`](../mod/sc/pitch.c), "planning". Flaws a second above -10 dB in bass / middle / treble, SC's compiled code, 68 songs that were not used before:

| | +6 % | -12 % | Kicks damaged |
|---|---|---|---|
| 1.1.008 | 0.4 / 1.3 / 1.4 | 0.4 / 1.8 / 1.7 | 1.4 / 2.0 % |
| **1.1.009** | **0.1 / 0.4 / 0.1** | **0.1 / 0.6 / 0.3** | **1.7 / 0.7 %** |

* One value for 32 samples is enough for the comparison, 40 bytes for each place that is compared. Places are 64 samples apart; the exact one is found at the end, with the full sampling rate. A finer search brings nothing.
* The comparison is only made from the cheapest way of the moment. Following two or four of them is no better.
* Being away from the platter costs little. So the jumps are fewer (3.8 instead of 4.2 a second at +6 %), but claps and hats land less exactly: on average 4.1 ms beside their usual place at +6 % and 5.5 at -12 %. With 1.1.008 it was 3.0 and 3.5, with the original 3.1 and 8.0.
* A kick that the platter reaches while a jump is still fading has to count as well. Without that, single kicks landed 10 ms late.
* In real time on the main screen it needs 15 to 16 % of the time with a steady kick, 17 to 18 without, 20 at most. No jump came too late.

### Claps and hats in time

**[run]** In 1.1.009 the kicks are exact, but claps and hats land less exactly than before. Since 1.1.010 it costs the more to be away from the platter at a strong attack in the treble, the farther it is and the stronger the attack. At all other moments it still costs little. SC's compiled code, 52 songs that were not used for choosing the numbers:

| | Claps and hats beside their usual place, +6 / -12 % | 90 % of them within | Flaws a second, middle / treble, +6 % | -12 % | Kicks damaged |
|---|---|---|---|---|---|
| Original | 3.1 / 8.0 ms | 6 / 14 ms | 2.9 / 2.6 | 2.7 / 2.4 | 50 / 50 % |
| 1.1.008 | 3.0 / 3.5 ms | 9 / 9 ms | 1.3 / 1.4 | 1.8 / 1.7 | 1.4 / 2.0 % |
| 1.1.009 | 4.3 / 5.2 ms | 10 / 13 ms | 0.5 / 0.2 | 0.6 / 0.4 | 2.1 / 2.4 % |
| **1.1.010** | **2.8 / 3.4 ms** | **6 / 8 ms** | **0.5 / 0.3** | **0.8 / 0.5** | **2.2 / 2.0 %** |

The rows for the original and 1.1.008 come from other songs of the same collection.

* **Short fades** of 12 ms are tried as well, but only to places near the platter, and the long ones only in every second round. That makes the bass cleaner, and there is more room between a kick and a clap.
* **The bass counts twice.** That halves its flaws and costs nothing else.
* **Missed kicks** are filled in if the last ones came at regular intervals. Nearly all damaged kicks come from few songs: 4 of 68 with 1.1.009, and in three of them single kicks had not been recognised.
* **Guessed kicks:** as long as no pattern is known, the largest attacks count as kicks. If they are close together, less of each is left alone, and being beside them costs less. Otherwise there is no place left for a jump, and the sound drifts away.
* **Tried without success:** steps or places that are closer together, following several ways, left and right in turns instead of their sum, the deep bass as a sign for kicks, and still less cost for being away from the platter.
* **Load:** the search was split into small functions whose data are in internal RAM, because the stack is five times as slow. In real time on the main screen it needs 17 % of the time.

**Not known:** how it sounds on the turntable (T31).

## Exact tempo

**[run]** Since version 1.1.011 the places of the kicks also give the tempo of the song, for [BPM with two digits and the beat jump](modifying.md#beats-per-minute). [`beat.c`](../mod/sc/beat.c) lays a straight line through them, counted in half beats. Measured on 29 December 2026 with the kicks that SC's compiled code finds in 100 songs of the owner, 50 s of each:

| | Songs |
|---|---|
| show two digits | 92 of 100, after 17 s in most songs, 48 at most |
| exact to 0.01 beats per minute from the first moment | 91 of these 92; the other one is 0.02 beside |
| show none in this time, because there is no steady kick or none was learned | 8 |

60 of the songs were used while the method was developed, 40 only afterwards: there, 36 show digits, and all of them are right.

* **Within a song the kicks lie on their grid to 0.1 to 0.5 ms.** But when the detector learns a better pattern of the kick, all later places move by the same 1 to 7 ms. So every such section gets its own offset, and all have the same tempo. Without that, three of the first 20 songs were 0.01 to 0.02 beside.
* **The tag is where it begins.** It says which of 87 and 174 is meant. If the last eight kicks come at even distances that do not fit the tag, the kicks count.
* The digits are shown when the probable error is below 0.003 and 40 beats have been covered. Values within 0.01 of a whole number are shown as that number.
* **Since 1.1.012 the display does not wait for that.** It begins with the value of the tag. As soon as the length of half a beat is known to one sample, usually after 3 to 5 s, a value that differs by 0.1 or more is replaced. Smaller differences wait for the final value, because the first measurement can be up to 0.06 beside. With a limit of 0.05, two of 100 songs went wrong for a few seconds; with 0.1, none of 180 did. Of these, 80 were used only afterwards: 76 were right at once and all 80 in the end.
* **Without pitch lock,** or with the original's, the detector runs only until the tempo is known.

## Open questions

1. **Has SC's ARM processor enough time?** In 1.1.005 it had not. [What was wrong, and what was changed](modifying.md#the-new-pitch-lock). 1.1.006 works on the turntable. In the simulation it needs about 16 % of the time, also in 1.1.008; `NEW` and `LOAD` on the [measurement page](modifying.md#measurement-page) show how much it is on the turntable. First report, with 1.1.008 on that page: `NEW 100% LOAD 12%`.
2. **May the ARM write into the variables of the DSP while it runs?** It reads received audio there all the time **[code]**, but it is not known whether the original ever writes outside the mailbox while the DSP runs. The DSP counts `70B1` up at every sample, so a value written at the same moment can be lost. The ARM has to check that the splice has begun.
3. **How long does the DSP wait for the SDRAM?** In the emulator, pitch lock takes about 1,000 of 2,143 clock cycles per sample, without these waits.
4. The end of the ring in SDRAM, playing backwards, loops and cue jumps have not been tried with the new code. Scratching is no problem: pitch lock is [off](modifying.md#pitch-lock-and-scratching) then.

## Trying it

```sh
cd analysis/pitchlock
python pitchlock.py song.mp3 6      # a minute of a song at +6 %: original, C and D as WAV files in analysis/out/pitchlock
python compare.py                   # the table above, about 10 seconds
python compare.py --dsp             # the model of the original and the new DSP code, checked with the program of the unit
python between.py FOLDER 40 6,12   # flaws between the kicks; with a song and a tempo change instead, sound files
python real_songs.py FOLDER 60      # the table for real music, with 60 songs of a folder; also a firmware build, see the top of the file
```

The first and the last need ffmpeg, the third needs the update files in `firmware/`.

## Sources

* [Driedger and Müller, A Review of Time-Scale Modification of Music Signals](https://mdpi.com/2076-3417/6/2/57): methods, and the advice to leave attacks unchanged
* [SoundTouch](https://www.surina.net/soundtouch/README.html): an open-source program that looks for matching places, as C does
* [Reviews by owners](https://en.audiofanzine.com/tabletop/technics/SL-DZ1200/user_reviews/): one reports delay and distortion with pitch lock
