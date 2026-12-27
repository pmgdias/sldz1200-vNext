# Better pitch lock

How pitch lock works today, why it damages kick drums, and what could replace it. Researched on 25 and 26 December 2026. **Method D has been in the firmware since version 1.1.005, switched off at first. In the first test on the turntable it came too late and sounded worse than the original. Since version 1.1.006 it works there (27 December 2026), and from version 1.1.007 on it is switched on from the start.**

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
* **Kicks that are not recognised** are treated as in C. In such a song the kicks landed within up to 14 ms. All were found in 14 of the 17 songs, and 75, 79 and 97 % in the others: two with long 808 kicks, one with a fast breakbeat.
* **The songs are synthetic,** because only then the right result is known. Real music has not been measured (F40).
* **Loops:** when the platter jumps back, everything that is known about the music is thrown away, and the original makes the jumps until enough is known again: 0.7 to 1 s after a cue pad **[run]**. In a loop of 1 beat the new pitch lock is never in charge, in one of 4 beats 60 % of the time (F39).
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

## Open questions

1. **Has SC's ARM processor enough time?** In 1.1.005 it had not. [What was wrong, and what was changed](modifying.md#the-new-pitch-lock). 1.1.006 works on the turntable. In the simulation it needs about 15 % of the time; `NEW` and `LOAD` on the [measurement page](modifying.md#measurement-page) show how much it is on the turntable, but have not been reported yet.
2. **May the ARM write into the variables of the DSP while it runs?** It reads received audio there all the time **[code]**, but it is not known whether the original ever writes outside the mailbox while the DSP runs. The DSP counts `70B1` up at every sample, so a value written at the same moment can be lost. The ARM has to check that the splice has begun.
3. **How long does the DSP wait for the SDRAM?** In the emulator, pitch lock takes about 1,000 of 2,143 clock cycles per sample, without these waits.
4. The end of the ring in SDRAM, playing backwards, loops and cue jumps have not been tried with the new code. Scratching is no problem: pitch lock is [off](modifying.md#pitch-lock-and-scratching) then.

## Trying it

```sh
cd analysis/pitchlock
python pitchlock.py song.mp3 6      # a minute of a song at +6 %: original, C and D as WAV files in analysis/out/pitchlock
python compare.py                   # the table above, about 10 seconds
python compare.py --dsp             # the model of the original and the new DSP code, checked with the program of the unit
```

The first needs ffmpeg, the last the update files in `firmware/`.

## Sources

* [Driedger and Müller, A Review of Time-Scale Modification of Music Signals](https://mdpi.com/2076-3417/6/2/57): methods, and the advice to leave attacks unchanged
* [SoundTouch](https://www.surina.net/soundtouch/README.html): an open-source program that looks for matching places, as C does
* [Reviews by owners](https://en.audiofanzine.com/tabletop/technics/SL-DZ1200/user_reviews/): one reports delay and distortion with pitch lock
