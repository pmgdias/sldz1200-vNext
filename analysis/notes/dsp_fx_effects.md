# sc_dsp_fx: vinyl simulator, dynamic effects and filters

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

Scope: the audio effects of the DSP program `sc_dsp_fx` (build record "Tue Apr 13 2004, lab10.cdb") and the `sc_app` code
that controls them. Plain 4-digit addresses are DSP word addresses. 8-digit addresses are ARM addresses in `sc_app` unless
another program is named. ARM address of a mailbox word = 00040000 + 2 x DSP address.

How claims are marked:

* **(DSP-emu)**: I ran the original DSP code in a bit-exact C54x interpreter and measured the result.
* **(ARM-emu)**: I ran the original ARM code in an emulator and read what it wrote to the mailbox.
* **(OM)**: owner's manual RQT7114, pages 20-21.
* **Inferred**: supported by the code, not proven by it.
* Everything else is read directly from the code.

## 1. Summary

* The DSP does not contain "eight effects". It contains four small stages that always run, on every sample. The ARM turns the
  selected type and the platter speed into coefficients, gains and rates, and writes them to the mailbox every 12 ms.
* **VINYL SIM** = a speed-dependent equaliser that reproduces what a fixed RIAA phono stage does to a record running at the
  wrong speed, plus a fixed tone filter per type. Type 1 (SL1200) is only the speed-dependent part.
* **DYNAMIC FX** = one stage with a triangle amplitude modulator, a resonant low-pass and a gain per channel. Each of the eight
  types uses one of the three.
* There are no delay lines, no reverb or echo, no noise or crackle, no wow or flutter, no distortion curve and no LFO table
  anywhere in the program. "TT DIST" and "CRUSH RING" are amplitude modulation.
* The sample rate used for all filter design is 44.1 kHz (section 7).

## 2. Signal chain

The sample routine is 57c0. After reading and interpolating the audio it runs the four stages in this order (5cd4-5cda), in
place on the stereo pair at 709a (first word, left on a CD) and 709b (second word).

    SDRAM -> pitch interpolator (4b63) or pitch lock (624f/4b2e), times deck gain b7
          -> 4ca1  fx_input_filter_process   flat / CD de-emphasis / treble lift
          -> 63ca  fx_riaa_process           VINYL SIM, all types: speed EQ
          -> 646f  fx_sim_process            VINYL SIM, types 2-8: type EQ
          -> 4c24  fx_dynamic_process        DYNAMIC FX
          -> sample pad recording takes the signal here
          -> sample pads are mixed in (6452) -> output buffer 70a2

Consequences:

* A sample pad records the sound **with** simulator and effect. Pads play back **without** them. (DSP-emu: the recorded words
  equal the output of 4c24.)
* All four stages run even when everything is off, or while paused with silence at the input. They cost 39, 79, 86 and 65
  instructions per sample (DSP-emu), about 270 of the roughly 2140 clocks available at 94.5 MHz.
* The DSP pin XF is high while the four stages run (5cd3-5cdc). It looks like a timing test point (inferred).
* If the sample routine falls behind, the missing output samples are extrapolated after the effects (5e9f), not processed.

## 3. From the panel to the DSP

| Step | Simulator | Effect |
|---|---|---|
| Key | VINYL SIM (event 1016) | DYNAMIC FX (event 1017) |
| On/off property | 1f | 21 |
| Type property, 0-7, stops at both ends | 20 | 22 |
| Applied by | 009322d0 -> 00931e64 | 00932600 |
| Every 12 ms | 00932510: 00932004, 009320f0 | 00932510: one function per type, 00932a44 |
| Lamp | 201a | 2019 |
| Name shown | table 002380ac | table 002381a4 |

* TYPE + and TYPE - (events 1018, 1019) change the type of whichever of the two was switched last (property 59: 1 = simulator,
  2 = effect). Screen: 00939664.
* The simulator screen also shows a 64 x 32 picture of the frequency response (table 0022f5a8, bitmaps from 0022b5a8). The eight
  pictures agree with the curves computed below.
* Changing the rear MODE switch to CD PLAYER turns both off (0090e460; (OM) says the same). Going back to TURNTABLE loads the
  settings stored for the disc or card again (0091cf00).
* Both are stored per disc or card: word 018c5d42 + 6 x n, bit 2 = simulator on, bits 9:7 = its type, bit 3 = effect on, bits
  12:10 = its type (0091ab14, 0091c448). In the "DZ1200 PANELINFO" block they are bytes 1f, 20, 21, 22 (00916734).

**Speed value v.** The effects use the raw platter speed 00944826. 473.5 = 1.0x, negative = backwards. In TURNTABLE mode it is
divided by the tempo setting, so v is 473 at normal speed for any tempo; with tempo RESET on, or in CD PLAYER mode, the raw value
is used (009323f0, ARM-emu). In CD PLAYER mode the platter does not drive the playback, so it works as a free controller for the
effect.

## 4. Input filter (4ca1)

One first-order section per channel: `y = b0 x + s`, `s' = b1 x + a y`. Four coefficient sets at 2984:

| Set | b0 b1 a (hex) | Response | Used when |
|---|---|---|---|
| 0 | 4000 0000 0000 | flat | d6 = 0 and (speed 1.0x or pitch lock on) |
| 1 | 1d8c f9f1 5107 | CD de-emphasis 50/15 us: -2.6 dB at 3.2 kHz, -7.6 dB at 10 kHz, -8.9 dB at 15 kHz | d6 = 1 |
| 2 | 5772 f9aa ddc8 | treble lift: +0.5 dB at 5 kHz, +2.0 at 10, +4.1 at 15, +5.8 at 20 kHz | d6 = 2; also d6 = 0, speed not 1.0x, pitch lock off |
| 3 | same as set 2 | same | d6 = 3 |

* Set 1 follows the ideal 50/15 us curve within 0.05 dB up to 15 kHz (DSP-emu).
* The choice is made at 5107-5123 from d6, ac (pitch lock) and bf (speed now).
* **d6** (000401ac) comes from bits 27:26 of the tag of the frame being played (00001bb8, every 2 ms). Codes 2 and 3 mark 32 and
  48 kHz sources (md_app 0092cb18, 0092d0b0, 0092f258). Code 1 marks a CD track with **pre-emphasis**: md_app 009240bc sets bit 26 when
  bit 0 of the track's CONTROL field is set (ARM-emu). The field is read with the drive command BE, Q sub-channel (md_app 009273bc,
  00925860).
* Set 2 makes up for the treble loss of the 6-tap pitch interpolator. At 1.08x I measured -0.9 dB at 10 kHz and -2.6 dB at 15 kHz
  for the interpolator alone, and about +1.5 and +2.1 dB with set 2 (source frequencies). So the result is slightly bright, not flat. For
  32 and 48 kHz sources the lift is probably meant for the rate converter on the MD side (inferred).
* A pre-emphasised CD gets set 1 at every speed, so it has no treble lift, and the de-emphasis corner does not move with the
  speed.
* Changes are ramped (56e1): 19 steps down to flat, states cleared, 19 steps up. That is 39 calls, 356 samples (8 ms) if every sample
  ran a job (DSP-emu) and about 30 ms at the real job rate (section 8). The 4 x 20 x 3 ramp table at 7204 is computed at start-up
  (4ccd).

## 5. VINYL SIM

### 5.1 Speed EQ (63ca), all types

A record is cut with RIAA pre-emphasis and played through a phono stage with the inverse curve. If the record runs r times too
fast, all recorded frequencies move by r but the phono stage does not. The error is

    H(s) = r x (1 + s/(r w1)) / (1 + s/w1) x (1 + s/w2) / (1 + s/(r w2)) x (1 + s/(r w3)) / (1 + s/w3)
    w1, w2, w3 = 50.05, 500.5, 2122 Hz (time constants 3180, 318 and 75 us)

sc_app 00931b68 turns this into three first-order sections and a gain. The pole table at 0023815c (7f17 772f 5e28) holds the
three RIAA corners for 44.1 kHz. Coefficients and formula agree within 0.3 dB for r from 0.5 to 8 (ARM-emu); the DSP
output agrees within 0.2 dB at 50 Hz and -10 dBFS (DSP-emu).

* Input: absolute playback speed s (1.0 = 0800), taken as exactly nominal inside the speed lock window (00932244).
* **r is exaggerated above normal speed**: r = 2s - 1, limited to 8 (s = 4.5). Below normal speed r = s, limited to 0.5.
* For r < 1 the code uses `(1 + s/w) / (1 + r s/w)`, that is, corners at w and w/r instead of r w and w.
* The tempo slider counts as speed: +8 % gives r = 1.16, about +0.7 dB at 50 Hz and +0.8 dB at 1 kHz.

| Speed | r | 50 Hz | 100 | 200 | 500 | 1 k | 2 k | 5 k | 10 k | 15 k |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.5x or less | 0.5 | -4.0 | -2.2 | -1.2 | -2.0 | -3.4 | -3.4 | -1.4 | -0.4 | -0.1 |
| 0.75x | 0.75 | -1.4 | -0.7 | -0.4 | -1.0 | -1.5 | -1.3 | -0.4 | -0.1 | 0 |
| 1.0x | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1.5x | 2 | +4.0 | +2.2 | +1.2 | +2.0 | +3.4 | +3.4 | +1.4 | +0.4 | +0.1 |
| 2x | 3 | +7.0 | +4.3 | +2.2 | +2.7 | +4.7 | +5.6 | +3.0 | +0.9 | +0.2 |
| 4.5x or more | 8 | +15.2 | +11.5 | +7.3 | +4.8 | +6.5 | +8.8 | +8.1 | +4.2 | +1.5 |

The LCD picture for type 1 shows this curve (a bump in the bass, one in the middle, flat treble) with the word "SCRATCH!".

### 5.2 Type EQ (646f)

Per channel: one second-order section, then two first-order shelves.

    2nd order:  H = |c0| (1 +- 2 z^-1 + z^-2) / (1 - c1 z^-1 - c2 z^-2)     c0, c1, c2 in Q14
                c0 > 0: plus sign, low-pass.  c0 < 0: minus sign, high-pass.  c2 = 0: section off, gain c0.
    Shelf:      H = (b0 + b1 z^-1) / (1 - a z^-1)                           b0, b1 in Q14, a in Q15

Coefficients: sc_app 002380cc, 8 x 9 words. The total response was measured with DSP-emu and agrees with the formula within 0.4 dB down to
about -35 dB. Decoded:

| Type | Name | 2nd-order section | Shelf 1 | Shelf 2 |
|---|---|---|---|---|
| 1 | SL1200 | off | flat | flat |
| 2 | MAKE UP | off | -6 dB low, +6 dB high, corner 1 kHz | +9 dB below 600 Hz |
| 3 | WIDE RANGE | low-pass 16.74 kHz, Q 2 | -3 dB below 1 kHz, -1.5 dB above | +1.5 dB above 8 kHz |
| 4 | VIVID | low-pass 16.74 kHz, Q 4 | -4.5 dB below 500 Hz | -6 dB above 4 kHz |
| 5 | LOW RANGE | low-pass 830 Hz, Q 0.71 | -12 dB above 200 Hz | flat |
| 6 | HIGH RANGE | high-pass 4186 Hz, Q 0.71 | flat | flat |
| 7 | OLD RADIO | low-pass 2093 Hz, Q 0.71 | flat | +2 dB above 600 Hz, falling to -16 dB below 75 Hz |
| 8 | TELEPHONE | low-pass 932 Hz, Q 4, level -10.6 dB | flat | flat |

Total gain in dB:

| Type | 50 Hz | 100 | 200 | 500 | 1 k | 2 k | 5 k | 10 k | 15 k | 18 k | Highest point |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 MAKE UP | +2.8 | +2.3 | +0.9 | -2.0 | -2.1 | +0.3 | +4.2 | +5.6 | +5.9 | +6.0 | +6.0 |
| 3 WIDE RANGE | -3.0 | -3.0 | -3.0 | -2.7 | -2.3 | -1.8 | -1.1 | +0.3 | +4.3 | -0.4 | +6.2 at 16.4 k |
| 4 VIVID | -4.5 | -4.4 | -4.1 | -2.9 | -1.5 | -1.1 | -2.6 | -3.8 | +0.1 | -4.6 | +6.3 at 16.7 k |
| 5 LOW RANGE | +0.4 | -0.2 | -2.1 | -7.0 | -14.3 | -26.3 | -43 | -58 | -71 | -82 | -3 dB at 215 Hz |
| 6 HIGH RANGE | -77 | -65 | -53 | -37 | -25.3 | -13.4 | -1.6 | 0 | 0 | 0 | -3 dB at 4.2 k |
| 7 OLD RADIO | -14.5 | -11.8 | -7.4 | -1.8 | +0.5 | -1.0 | -13.9 | -28 | -41 | -52 | band 445-2340 Hz |
| 8 TELEPHONE | -10.6 | -10.5 | -10.2 | -7.8 | -0.3 | -21.9 | -40 | -55 | -68 | -79 | +1.5 at 918 Hz |

The second-order corner frequencies are musical notes: C10, C10, G#5, C8, C7 and A#5 for types 3 to 8. Rebuilding the coefficients
from these frequencies gives the stored values to within a few units, except the gain of types 5 and 6 (0.7 and 0.03 dB higher).

### 5.3 Switching

* Types 1-4: the new coefficients are sent at once.
* Types 5-8: the second-order section moves in 8 linear steps, one per 12 ms tick, and the two shelves follow with the ninth
  (00931e64, 00932068, ARM-emu). Switching on starts from 1000 0000 ffff, a gentle low-pass; switching off ends there and then goes
  flat. For type 5 chosen while the simulator is already on, only c0 is ramped (ARM-emu).
* The ramp has a flaw, see section 10.

## 6. DYNAMIC FX (4c24)

Stage order inside 4c24: input gain (always 1), amplitude modulator, low-pass, channel gains.

    phase  = phase - rate x 2^13          32-bit, per sample; triangle frequency = rate x 44100 / 2^19 = rate x 0.0841 Hz
    gain   = (1 - depth) + depth x |phase| the triangle moves the gain between 1 - depth and 1
    y      = b0 x + c1 y1 + c2 y2          all Q14
    out L/R = y x gain_l / gain_r

| Type | Name | What the ARM computes from v (ARM-emu) | At 1.0x |
|---|---|---|---|
| 1 | ONE WAY | both channel gains 1 forwards, 0 backwards | no change |
| 2 | TT DIST | modulator. abs(v) < 512: depth 0. Up to 1023: depth = (abs(v) - 512) / 512, rate 100-2f8 = 21.5-64 Hz. Above: depth 1, 64.6 Hz | no change |
| 3 | TT WAH | low-pass, corner follows the speed, see below | open |
| 4 | AIR HAMMER | modulator. rate = abs(v) / 2, up to 43 Hz; depth = abs(v) / 128, full from 0.27x | 19.9 Hz, full depth |
| 5 | TT PAN | forwards: right gain = 1 - abs(v) / 512, left 1. Backwards: the other way round | right -22 dB |
| 6 | AUTO PAN | left = triangle, right = 1 - triangle, frequency = abs(v) x 0.00254 Hz | 1.2 Hz |
| 7 | CRUSH RING | modulator. rate = 16 x (abs(v) + 128), up to 1550 Hz; depth = abs(v) x 0.0052, limited to 2/3 from 0.27x | 809 Hz, depth 0.67 |
| 8 | RING STORM | modulator. rate sweeps 345 Hz - 2.76 kHz - 345 Hz in 15.7 s; depth = abs(v) / 1024 | depth 0.46 |

abs(v) below 10 counts as standstill for types 4, 6, 7 and 8 (modulation off, sweep stopped).

Functions: 00932fa4, 00932d5c, 0093280c + 0093286c, 00932c38, 00932e3c, 00932fe8, 00932ba8, 00932cb0, in the order of the table.

This matches (OM): "distorts the sound, depth changed with the platter" (2), "changes the sound intermittently" (4), "speed of distortion
changed with the platter" (7), "ringing of the wind" (8).

Details:

* **ONE WAY** takes REVERSE into account: sound passes when the platter turns in the play direction. With INSTANT CHANGE on
  (property 1c) it assumes the new direction for 3 s after the lever is moved, because the platter needs time to turn round (0093245c).
* **AUTO PAN and RING STORM sweeps** are triangles computed by the ARM (00932358): value 7fff to 0 and back, step 2 x abs(v) or 50 per
  12 ms.
* **AUTO PAN at standstill** leaves one channel silent (gains 7fff/0, or 0/7fff if it has not run since power-on, ARM-emu). This can
  be heard in CD PLAYER mode, where the music goes on while the platter rests.
* **TT DIST** does nothing at normal speed. It starts at 1.08x and is full at 2.16x.

### TT WAH

A note number n = 27 + abs(v) x 100 / 450 (127 from 0.95x) selects the corner frequency:

    f = 16.35 Hz x 2^(n / 12)      n = 0 is C0
    K = tan(pi f / 44100), D = 1 + K/4 + K^2       (Q = 4)
    c1 = 2 (1 - K^2) / D,  c2 = -(1 - K/4 + K^2) / D,  b0 = (1 - c1 - c2) / 2       all x 16384

The table 00237f14 has one entry (3 words) per two notes; odd notes use the mean of the neighbours. These formulas give the table to
within 6 units. Limits: 58 Hz (n = 22 and below, coefficient rounding) and 18.8 kHz (n = 122 and above).

| Platter | n | Corner |
|---|---|---|
| standstill | 27 | 78 Hz |
| 0.25x | 53 | 349 Hz |
| 0.5x | 79 | 1.57 kHz |
| 0.75x | 105 | 7.04 kHz |
| 0.95x and more | 127 | open: mean of the last entry and "flat" |

The level below the corner is -6 dB and the resonance peak about +6 dB (more above 5 kHz). In the open position the response is
-4.3 dB in the bass and middle, 0 dB at 8.8 kHz and +10 dB at 16 kHz, so TT WAH colours the sound even at normal speed. The corner
moves by at most 4 semitones per 12 ms. Switching on first moves c2 to its value for n = 127 in 8 steps, then loads all three words;
switching off does the reverse (00932a44, ARM-emu).

## 7. Number formats and precision

* Sample rate: there is no rate constant in these stages, but every filter fits 44.1 kHz exactly: RIAA and 50/15 us time constants, and
  the note frequencies of the simulator and wah tables.
* The signal is 16 bits wide between all sections. Boosts have **no headroom**: results are limited to 16 bits after each
  section (OVM and SST on). A full-scale CD clips with types 2-4 in the treble, and with any type in the bass during fast scratching.
* First-order states are cut towards zero, probably to stop idle tones. This costs bass gain at low level. The 50 Hz section works at one
  eighth of the scale: at 2x speed and 50 Hz I measured +7.0 dB at -10 dBFS, but +4.7 dB at -27 dBFS (formula: +7.0).
* The gains and the modulator of the dynamic stage round to nearest.

| Quantity | Format | 1.0 |
|---|---|---|
| RIAA b0, b1 / a / gain | Q12 / Q15 / Q11 | 1000 / - / 0800 |
| simulator and wah b0, c0, b1, c1, c2 | Q14 | 4000 |
| shelf a | Q15 | - |
| gains, depth | Q15 | 7fff |

To design your own type: second-order low-pass with K = tan(pi f / 44100), D = 1 + K/Q + K^2: c0 = K^2/D, c1 = 2(1 - K^2)/D,
c2 = -(1 - K/Q + K^2)/D. High-pass: c0 = -1/D, same c1 and c2. c0 must stay below 4000 because the code stores 2 x c0 in 16 bits.

## 8. Mailbox words for effects

All data words are written by the ARM only. "Flag" words use this handshake: the ARM writes 1, then the data, then 0. The DSP copies
the data when it finds 0 and writes 1. The ARM does not wait for the DSP.

| DSP | ARM | Meaning | ARM writer |
|---|---|---|---|
| d6 | 000401ac | source type: 0 plain, 1 pre-emphasis, 2 = 32 kHz, 3 = 48 kHz | 00001bb8 |
| de, df | 000401bc, be | channel gains, Q15 | 00932e3c, 00932fa4, 00932fe8, 00932f78 |
| e0 | 000401c0 | flag for e1-ea | 00931df4 |
| e1-e9 | 000401c2-d2 | RIAA sections, 3 x (b0, b1, a) | 00931df4 |
| ea | 000401d4 | RIAA gain, Q11 | 00931df4 |
| eb | 000401d6 | flag for ec-ee | 00931af4, 00931e64, 00932068 |
| ec-ee | 000401d8-dc | simulator c0, c1, c2 | same |
| ef, f0-f2 | 000401de, e0-e4 | flag, shelf 1 | 00931af4 |
| f3, f4-f6 | 000401e6, e8-ec | flag, shelf 2 | 00931af4 |
| f7 | 000401ee | input gain, always 7fff | 00932600 |
| f8 | 000401f0 | modulator rate, 0.0841 Hz per unit | 00932ba8, 00932c38, 00932cb0, 00932d5c, 00932b90 |
| f9 | 000401f2 | not used | - |
| fa | 000401f4 | modulator depth, Q15 | as f8 |
| fb | 000401f6 | followed by the DSP, result unused | - |
| fc, fd-ff | 000401f8, fa-fe | flag, wah b0, c1, c2 | 00932900 |

Start values are written by 51a2: everything flat, gains 7fff, depth and rate 0, all flags 1.

Timing:

* The ARM updates every 12 ms (0093c398 sets the flag, 00942b10 calls 00932510).
* Flagged blocks and f8 are taken over by small jobs (5714, 572e, 5766, 5784, 57a2). The sample routine runs at most one job per
  sample from a list of 16 at 7109, and only 50 to 118 timer ticks after the last interrupt of the serial link. The window is open for
  about one sample in four, which gives one round of 16 jobs in about 1.5 ms (measured in the playback engine notes).
* Channel gains, depth and input gain are followed by the background pass 4f92 (one pass per 8 samples) in steps of 64. Full scale takes
  4095 samples = 93 ms (DSP-emu). This is the fade heard when ONE WAY cuts the sound. The rate f8 is not smoothed.

## 9. Functions and variables

### DSP program (names as in the CSV)

| Stage | Process | Start-up | New values | Coefficients / states |
|---|---|---|---|---|
| Input filter | 4ca1 fx_input_filter_process | 4d59 _init, 4ccd _build_ramps | 56e1 _fade_job, 4d3f _load_step | 71fd, 7200 / 71fb; sets 2984, ramps 7204, active set 7133, step 7134 |
| Speed EQ | 63ca fx_riaa_process | 641e _init | 5714 _commit_job | 73ce, 73d8 (10 words each) / 73e2, 73e5 |
| Type EQ | 646f fx_sim_process | 64d1 _init | 572e, 5766, 5784 _commit_..._job | 73ac, 73b5 (9 words each) / 73be, 73c2; helper words 73c6, 73ca |
| Dynamic FX | 4c24 fx_dynamic_process | 4c73 _init | 57a2 _commit_job, 4f92 (gains, depth) | 71c1-71cc / 71cd, 71cf; phase 71d2, triangle 71d4 |

Both channels always get the same coefficients. Only the two output gains differ.

### sc_app

Suggested names. These rows are not in the CSV, which covers the DSP program only.

| Address | Suggested name | Purpose |
|---|---|---|
| 00932510 | fx_tick_12ms | periodic update of simulator and effect |
| 009322d0 | fx_sim_apply | reads properties 1f, 20 and the speed, calls 00931e64 |
| 00931e64 | fx_sim_select | (on, type, speed): start values and ramp of the simulator |
| 00931aa8 | fx_sim_load_type | copies 9 words from 002380cc to 018cc8d4 |
| 00931af4 | fx_sim_send_all | sends all three sections |
| 009320f0, 00932068 | fx_sim_ramp_tick, fx_sim_ramp_step | 8-step ramp |
| 00931b68, 00931df4 | fx_riaa_calc, fx_riaa_send | speed EQ |
| 00932004 | fx_riaa_set_speed | limits the speed, recomputes only on a change |
| 00932244 | fx_get_play_speed | raw speed to 0800 = 1.0x, nominal inside the lock window |
| 009323f0 | fx_get_platter_speed | v for the effects, corrected for tempo |
| 0093245c | fx_get_direction | v with the sign corrected for REVERSE (ONE WAY) |
| 00932600 | fx_dynamic_select | resets the stage and starts a type |
| 00932d5c, 00932c38, 00932ba8, 00932cb0 | fx_set_tt_dist, fx_set_air_hammer, fx_set_crush_ring, fx_set_ring_storm | modulator types |
| 00932b90, 00932dec | fx_am_off, fx_am_update | modulator off, dispatcher |
| 00932fa4, 00932e3c, 00932fe8 | fx_set_one_way, fx_set_tt_pan, fx_set_auto_pan | gain types |
| 00932f78, 00933074 | fx_gains_full, fx_gain_update | gains 1, dispatcher |
| 00932ed4 | fx_set_gate_unused | see section 10 |
| 0093280c, 0093286c | fx_wah_speed_to_note, fx_wah_lookup | note number, table with interpolation |
| 00932af8, 00932a44 | fx_wah_enable, fx_wah_tick | on/off, state machine |
| 00932858, 00932930, 009329c4, 00932900 | fx_wah_set_target, fx_wah_step_note, fx_wah_step_fade, fx_wah_send | |
| 00932358, 00932750, 00932728, 00932744, 0093271c, 0093234c | fx_lfo_step, _start, _stop, _set_step, _value, _is_running | ARM-side triangle |
| 0093221c | fx_type_name | name string |

00932174 is not a function: it is the text "HIGH RANGE" (pointer at 002380c0).

| Variable | Meaning |
|---|---|
| 018cc8c0, c1 | simulator on, ramp active |
| 018cc8c2 | speed used for the speed EQ, 0800 = 1.0x |
| 018cc8c4-cc / c6-ce, d0 | ramp: current c0, c1, c2 / steps (alternating), step count |
| 018cc8d4-e4 | 9 words of the selected type |
| 018cc8e8-fa | 10 words of the speed EQ |
| 018cc900 | copy of the raw platter speed |
| 018cc902, 904, 906, 8fd | sweep value, step, direction, running |
| 018cc908, 90c, 8fe | ONE WAY: assumed speed, end time (2 ms units), last REVERSE state |
| 018cc91a, 91b | modulator type and gain type for the dispatchers |
| 018cc91c, 91d, 91e, 920, 922, 924 | wah: on, changing, target note, note, target c2, c2 |

## 10. Left-overs, dead code and bugs

* **Ninth effect that cannot be reached**: 00932ed4 switches both channels on and off with the ARM triangle (a "transformer" gate whose
  rate follows the platter). It only runs when 018cc91b is 3, and only 00932ed4 itself writes 3.
* **Old filter**: 4d81 (three resonators per channel) has no caller. The 2003 build of this program, which is still embedded in the MD
  firmware as `md_dsp_alt`, runs it on every sample (md_dsp_alt 4bdd) with coefficients from mailbox words c3-cd. The 2004 program still
  presets those words, 707c and 708e, but does not use them.
* **Old simulator presets**: 32c0 holds eight presets in today's layout with milder values (for example 1.5 dB shelves at 1 and 10 kHz).
  Their loader 6511 has no caller. 4d09 and 4d23 (load flat or de-emphasis directly) have no caller either.
* **Unused words**: f9 and fb. Property 5c is set to 1 for TT DIST and TT WAH and to 0 otherwise (00932600); I found no reader.
* **Disabled tuning menu**: 00932198, 009321e0, 009321f4 and 009321fc are a "parameter 1-5" editor in the type screen, with test
  values 100, 200, 300, 400, 500 +-10 % (table 00238168). It is off because 009321e0 returns -1 instead of a count.
* **Bug, bass burst**: if the simulator is switched on, or its type changed, while the platter runs backwards, 00931e64 stores the speed
  without removing the sign. The speed EQ then takes it for more than 4.5x (+15 dB at 50 Hz) until the next 12 ms tick (ARM-emu).
* **Bug, bass bump on type change**: the 8-step ramp of 5.3 starts from the coefficients in use. If those are 4000 0 0 (simulator off, or type
  1 or 2), the DSP goes from "section off" to a real low-pass with four times the gain, about +12 dB in the bass on the first step,
  fading within 96 ms. The ramp even runs when a stored type 5-8 is loaded while the simulator is off (ARM-emu). The TYPE keys cannot
  cause it because they step through types 3 and 4; loading the settings of a disc or card can.
* **Quirk**: 63ca and 646f leave PMST at 7fa8, 4ca1 and 4c24 at 7fe0. Both keep the vectors and the RAM overlay, so it does no harm.

## 11. Notes for merging with the other DSP notes

* The playback engine notes say that no code produces input filter code 1. It does exist: md_app 009240bc writes it for CD audio blocks when
  the track has pre-emphasis. Emulated with CONTROL = 0 to 3, the block tag has bits 27:26 = 0, 1, 0, 1. The sc_app notes list only the
  codes 0, 2 and 3 for 000401ac.
* Words ec-ee are not a first-order section (b0, b1, a1). They are the gain and the two feedback coefficients of a second-order section, all
  in Q14. The CSV therefore calls ed and ee `mbx_flt1_y1` and `mbx_flt1_y2`. All other mailbox names are the same as in the engine table.
* Words c3-cd are the old mailbox of the resonator filter 4d81. md_dsp_alt 58e0-595b still copies them.

## 12. How this was checked

Test scripts are in the scratch folder `work/fx`: `c54emu.py` (C54x interpreter for all 123 instruction forms used by this program),
`sim_sine.py`, `dspfx.py`, `deemph.py`, `riaa.py` (stage responses), `chain2.py`, `chain3.py` (whole sample routine with a modelled SDRAM),
`armfx.py`, `armlfo.py`, `armsim.py`, `armneg.py`, `armoff.py`, `armrest.py` (sc_app side), `mdemph.py` (md_app block tag), `regen.py`
(tables rebuilt from design values).
Not checked: a real unit.

## 13. Open questions

1. Which analogue output the first word of the pair reaches. "Left" assumes normal CD order from disc to converter.
2. Whether set 2/3 for 32 and 48 kHz sources really matches the converter on the MD side.
3. What property 5c was for. The two types that set it (DIST, WAH) suggest a level or overload flag (inferred).
4. The DSP clock of the SC chip. The PLL word 0072 at 00030882 gives 94.5 MHz with the formula that fits the ARM clock (27 MHz x 7 / 2).
   The engine notes read the same word as 108 MHz.
