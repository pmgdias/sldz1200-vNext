# sc_dsp_fx: playback engine

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

The SC chip's DSP program for normal use (build record "Tue Apr 13 19:34:44 2004, lab10.cdb"). It reads PCM from a ring in
SDRAM at any speed and direction, mixes four sample pads, applies the effects and feeds the audio output. It also receives
audio blocks from the MD chip's DSP and passes them to the ARM.

Addresses are DSP word addresses unless marked ARM. Hexadecimal is written as in the listing (`57c0`, `0x800`).

* **sample** = one stereo sample (left, right). **block** = 1176 words = 588 samples = one CD sector.
  **link frame** = 17 words on the serial link.
* **(emu)** = checked by running the original program in a C54x emulator with simulated SDRAM, mailbox, serial ports and
  interrupts. The arithmetic of the resampler and the cross-fade was compared with the formulas below on 2000-3000 random
  inputs each, without a difference.
* **Inferred** marks anything the code does not prove.

The effects (vinyl simulator, dynamic effects, input filter) are described in `dsp_fx_effects.md`, and their functions, variables and
mailbox words are named in `dsp_fx_effects.csv`. This file covers everything else and lists the whole mailbox.
An older build of the same engine (May 2003) is still embedded in the MD firmware as `md_dsp_alt` (`dsp_alt.md`). It explains
several left-overs here.

## 1. Signal path

    MD DSP --serial port 1--> link_rx_dma_isr (60c0) --> block ring 04c4 --> ARM --> PCM ring in SDRAM
                                                                                        |
      play_sample_engine (57c0), once per 1/44100 s                                     v
      varispeed (4b63) or key lock (624f), deck gain --> effects chain --> recording, or pad mix --> FIFO (4) --> port 0

| Step | Code | Notes |
|---|---|---|
| 1. Housekeeping job or control tick | 57e9-5821 | section 9 |
| 2. Fetch from SDRAM, resample, deck gain | 5823-59c3, 5a8a-5cd2 | result in 709a (left), 709b (right) |
| 3. Move the position, ring wrap, stop test | 59c4-5a88 | not while paused |
| 4. Input filter, equaliser, second filter, modulation and output gains | 4ca1, 63ca, 646f, 4c24 | in this order (5cd4-5cda) |
| 5. Recording: write 709a/709b to SDRAM. Otherwise: add the four pads | 5cdd-5e6b | |
| 6. Push into the output FIFO, make up for missed samples | 5e6c-60a3 | |

Samples pass from stage to stage as 16-bit words, so every stage saturates at full scale. At exactly 1.0x with the effects off
the output equals the source within 4 LSB (full-scale noise, emu).

There is **no level metering** in this program. Nothing measures peaks, and no mailbox word carries a level.

## 2. Start-up

`c_int00` (4a88) sets the stack to 787e, copies .cinit and calls `BIOS_init` (4a23), which configures DMA and the serial ports
(4e2b), and then `dsp_main` (51a2). Main presets the mailbox (80-10a except 8c-99 and d8-d9), clears the buffers, enables the interrupts,
starts the link DMA and serial port 1, waits until the first frame has gone out, starts serial port 0 and enters an
endless loop around `play_control_pass`.

**Main never returns**, so `BIOS_start` (4a72) and the DSP/BIOS idle loop never run. DSP/BIOS threads, its clock and RTDX are
linked in but idle. All the work is done by main and three interrupts.

The program starts paused (7050 = 1, B4 = 7c00) with the deck gain at 0.

## 3. Threads and interrupts

| Context | Rate | Work |
|---|---|---|
| Background, `play_control_pass` (4f92) | spins freely | position report, stop address, loop jump, free-block count |
| the same, second half | 5512.5 per second (semaphore 702f, every 8 samples) | ramps, command word B4, key lock limits |
| `audio_tx_isr` (61af), vector 21 | 88200 per second | feeds DXR; every second call runs the sample engine |
| `play_sample_engine` (57c0), called by it with interrupts on | 44100 per second | section 1 |
| `link_rx_dma_isr` (60c0), vector 28 | one per 4080 CPU cycles | one link frame in |
| `link_tx_dma_isr` (4dce), vector 29 | one per 4080 CPU cycles | marks the status frame as sent |

IMR is 3020. The two DMA handlers run with interrupts masked. Vectors 0 (reset), 15 (RTDX) and 19 (clock, never enabled) also have
handlers. The remaining 26 branch to themselves, so a stray interrupt would hang the DSP.

**Load** (emu, instructions per sample): 800 varispeed, 725 key lock, plus 74 for each active pad; 1135 at most. A control pass
takes 430, a link frame 130-170. Together about 55 million per second plus the waiting for SDRAM transfers.

**CPU clock**: this program does not tell. ARM PLL register 30882 = 0x72 (sc_app 00238884) means 27 MHz x 7 / 2 = 94.5 MHz with the
reading derived in `md_iram.md`; that this PLL drives the DSP is inferred. It gives 2143 cycles per sample. The DSP/BIOS clock, never
started, is set up for 100000 cycles per tick (4199).

The XF pin is high during housekeeping and during the effects chain (57e9, 5822, 5cd3, 5cdc), which makes the run time visible
on an oscilloscope.

## 4. Audio output

Serial port 0 (registers at 7366): master, bit clock = external clock / 4, 64 bits per frame sync, two 32-bit words. At 44.1 kHz
the external clock is 11.2896 MHz (inferred). The first word, left in CD order, is sent while frame sync is low. The 2003 build sends the
second channel first, but with the sync inverted (md_dsp_alt 5a0f, 5a11), so in both builds left goes out while the sync is low. Each sample is
sign-extended to 32 bits, so the 16 bits sit at the end of the slot. The receiver stays off.

`audio_tx_isr` sends the half buffers 3f60 and 3f70 alternately (2 x 32 bits each). After the right word it refills the half
just sent from the output FIFO (70a2, 4 samples) and calls the engine. A computed sample leaves the DSP **6 samples** (0.14 ms) later (emu).

**Overload**: if the engine is still busy when the next sample is due, the handler only counts it (702e). When the engine gets
there it produces the missing samples by linear extrapolation, `2*x[n] - x[n-1]`, clipped, and moves the positions on (5e94-60a3,
emu). The FIFO can hide up to three late samples (inferred from its depth). A second-order version (65bd) exists but is not used.

## 5. SDRAM transfers: I/O ports 0-9

The program never addresses SDRAM directly. A two-dimensional block transfer engine copies between SDRAM and an on-chip buffer at 8000. The
roles follow from this program and from the general transfer routines of the MD decoder (md_dsp_mp3 22f6 and 2374; at
1ad8 it moves one block as 5 lines of 256 words). They agree with the register names of TI's DSC24 manual quoted in `dsp_alt.md`:
IBDDA_HI, IBDDA_LO, IBDDO, BUF_ADDR, BUF_LOFST, DMA_XNUM, DMA_YNUM, DMA_CTRL, BUF_CTRL, IMG_MODE for ports 0 to 9.

| Port | Meaning |
|---|---|
| 0, 1 | SDRAM address, high and low, in 16-bit words. Word 0 = ARM 00900000 |
| 2 | SDRAM line pitch in words |
| 3 | Offset in the on-chip buffer (address & 0xfff) |
| 4 | Buffer line pitch |
| 5 | Words per line |
| 6 | Number of lines (always 1 here) |
| 7 | Bit 0: direction, 1 = SDRAM to DSP. Bit 1: start; reads 1 while busy |
| 8 | Buffer owner, 2 bits per buffer: 0 = DSP, 3 = transfer engine. Bits 1-0 buffer 8000, 3-2 buffer 9000, 5-4 above a000 |
| 9 | Set to 0 at start (IMG_MODE); effect not visible in the code |
| ffff | Written 1 eight times, then 0, while received blocks wait (4f68). Probably an interrupt line to the ARM (inferred). sc_app has no handler and polls |

Sequence: write 0-6, save port 8 and write it back with bits 1-0 set, write 3 or 2 to port 7, poll bit 1 (4f75), restore port 8.

| Buffer | Content |
|---|---|
| 8000-800f | varispeed: 8 samples from the play position on; split into two transfers at the ring end |
| 8000-8001, 8002-8003 | key lock: sample at the play position (or of the incoming segment), sample at the read pointer |
| 8000-8001 | sample being recorded |
| 8014-801b | one sample for each pad |

## 6. Position, ring and transport

The PCM ring runs from 80:81 to 88:89 + 8a:8b. The ARM describes five equal parts, but the DSP only uses the first start, the last
start and the part length. In normal use that is 5 x 300 blocks = 20 s (sc_app 00903b90); for the hold loop 5 x 4 blocks (sc_app 00900ce0).
A change of the ring words takes effect at the next wrap, seek or stop.

`play_pos` (7046) is a 32-bit word address, `play_fraction` (7039) the 11-bit fraction. After each sample (59c4):

    play_fraction += speed                         ; speed: signed, 0x800 = 1.0x
    play_pos      += 2 * floor(play_fraction / 2048)
    play_fraction &= 0x7ff
    wrap at both ends of the ring
    if (stop > play_pos) changed: stop

One speed step is 0.049 %. The ARM limits the speed to about +-10x. Reverse is simply a negative speed. While the speed is
exactly 0x800, `job_center_fraction` (56c1) lets the fraction run down to 0 within at most 1.6 s, so normal playback
returns to whole samples.

| Action | What happens |
|---|---|
| **Pause** | ARM sets B4 bit 10. The position freezes at once, the gain ramps to 0 while the current sample is held |
| **Seek** | ARM writes AA:AB and B4 = 600 or 200. The control pass clears bit 9 (within 8 samples, emu); a housekeeping job loads the address up to 0.8 ms later. sc_app 00900ce0 and 00902b60 wait for bit 9 **without a time limit** |
| **Stop address** | When the position crosses C0:C1 in either direction the engine sets it exactly to that address, sets B4 bit 10 and pauses. As long as position and stop address are equal, clearing bit 10 has no effect: the DSP sets it again (5131-513e, emu). Move one of them first |
| **Loop** | With D5 bit 0 set, the background loop waits for gain 0, loads AA:AB and resumes by itself |
| **Lock** | While C2 is not 0 the DSP neither updates B5:B6 nor reads C0:C1. It tests C2 only once, just before the access, so a torn read is unlikely but possible (inferred) |

**Loops are not seamless.** At B3 = fff (the ARM's value for loops): one control tick to fade, one to reach 0, one to resume. Each
pass is 16-23 samples (0.36-0.52 ms) longer than the loop, depending on its length modulo 8, and the first 8
samples after the jump are played at gain 0 (emu).

## 7. Varispeed and scratching (4b63, 637a)

Used while AC = 0. Pitch follows speed. Six-tap interpolation with a windowed-sinc kernel and 256 positions per sample:

    r    = 1 up to 1.0x, 2048 / |speed| up to 1.5x, 2/3 above        (table 2cbd, 513 steps)
    f    = floor(2048*r * play_fraction / 2048)
    dist = 2q+f, q+f, f, q-f, 2q-f, 3q-f      with q = 2048*r         (taps 0 to 5)
    h[k] = (4096*r * K[dist[k] >> 3]) >> 12                           (K = table 29bc, 8192 = 1.0)
    y    = sat((sum h[k]*x[k]) << 3) >> 16
    out  = (y * deck_gain + 0x3fff) >> 15

* Taps are the samples at play_pos + 0 to 5; the output lies between number 2 and 3, i.e. two samples ahead of play_pos.
* K equals a Kaiser-windowed sinc (beta about 6.3, half width 2 samples) normalised so that the taps add up to 1 at every
  position; largest difference 0.0007. Response averaged over all fractional positions, r = 1: -0.7 dB at 10 kHz, -2.1 dB at 15 kHz,
  -6 dB at 22.05 kHz. On whole samples it is flat.
* r lowers the cut-off for speeds up to 1.5x. Beyond that **aliasing is not suppressed**: at 2x a 12 kHz tone comes out at
  20.1 kHz at full level (emu).
* `play_set_interp_scale` writes the parameters of the current speed into the bank not in use and then switches (73e8), so the
  engine never sees half a set.

When the speed is not exactly 0x800 and D6 is 0, the control pass also selects input filter 2, a treble lift that outweighs the kernel's
loss: together +0.4 dB at 5 kHz, +1.3 dB at 10 kHz, +2.0 dB at 15 kHz. Leaving 1.0x therefore makes the sound slightly
brighter. The change is spread over 19 steps, about 15 ms.

**Scratching** needs nothing special: the ARM writes the measured platter speed to AD, and because BE = 7fff it applies at the next
control pass, at most 0.18 ms later.

### Gain follows speed

As on a turntable, the level drops with the speed (5030-50a4). With v = |speed| and G = AE, the target is (emu, exact):

| v | Target | Ramp |
|---|---|---|
| below 102 (5 %) | 0 | fast |
| 102 to 149 | (v - 102) x G x 9 / 8192 | up 1 per pass, down fast |
| 150 to 1012 | the same | 64 per pass (93 ms full scale) |
| from 1013 (49.5 %) | G | fast |
| key lock, below 204 (10 %) | 0 | 64 per pass |

"Fast" is 8 x B3 per pass: with B3 = 100, 16 passes or 2.9 ms from 0 to full gain.

## 8. Key lock (624f, 4b2e)

Used while AC is not 0. Two pointers: `play_pos` moves at platter speed, `read_ptr` (7042) always at 1x in the direction the platter
had when the segment began. There is no interpolation in this mode, and the automatic treble lift is off. At regular intervals playback
cross-fades back to `play_pos`:

1. Play at least `keylock_min` samples (70ac).
2. Then compare (L+R)/4 at both pointers for every sample. Splice when the two waveforms cross each other and have slopes of the same
   sign (62c6-631c).
3. If no such point turns up, splice at 1.5 x `keylock_min` (56d2, 5188-519a). A change of direction splices at once (5177-5185).
4. Splice: a second pointer starts at `play_pos`, linear cross-fade over 1024 samples (23 ms), then it becomes `read_ptr`.

`keylock_min` = 35280 / max(k, 4) samples with k = ||speed| - 0x800| / 64, limited to 16 (table 29a7): 200 ms near 1.0x, 50 ms from
1.5x or 0.5x. The two pointers drift apart during the fade as well, so the jump at a splice is (`keylock_min` + 1024 + search time) x
|speed - 1.0x|: about 13 ms at 1.06x, 28 ms at 1.125x, 37 ms at 1.5x and 73 ms at 2x (the last two measured, emu).

Measured (emu): a 1 kHz tone stays within 0.5 % of 1 kHz at speeds from 0.375x to 2x and in reverse, while the position moves at
platter speed. The small error comes from phase steps at the splices. Words D3 (44100) and D4 (10) set the counter end and the fade length; the ARM never changes them.

## 9. Control pass and housekeeping

Order of the control pass: post the free-block count (5520); report the position and read the stop address; loop jump; interpolation scale.
Then, if a control tick is pending: speed ramp, deck gain, pad gains, effect levels, pulse port ffff if blocks are waiting, input filter
choice, command word B4, key lock limits.

Parameters that must change between two samples are copied inside the engine by 16 jobs run in turn (table 7109):

| Slot | Job |
|---|---|
| 0, 8 | 5612 seek |
| 1, 9 | 564a pads, one pad per call |
| 2, 10 | 56c1 centre the fraction |
| 3, 11 | 56d2 key lock limits |
| 4, 12 | 56e1 input filter, one ramp step (effects) |
| 5 / 13 | 5714 equaliser set (E0) / 572e filter section 1 (EB) |
| 6 / 14 | 5766 filter section 2 (EF) / 5784 filter section 3 (F3) |
| 7, 15 | 57a2 modulation rate and resonator (F8, FC) |

A job runs only when 50 to 118 timer ticks (of 16 cycles) have passed since the last link interrupt, out of 255 per link frame, so that it
does not collide with the next one. That gives about 10500 jobs per second and one round in 1.5 ms, whatever the clock (emu). A pad is
served every 3 ms. 70d7 keeps the start time of each job for debugging.

**Commit flags** (E0, EB, EF, F3, FC): the ARM writes 1, then the values, then 0. The job sees 0, copies the set and writes 1.

## 10. Sample pads

Each pad is 16-bit stereo at 44.1 kHz and always plays at 1x. Word BC holds four groups of four bits, bit n = pad n+1:

| Bits | Group | Set by | Cleared by |
|---|---|---|---|
| 0-3 | start | ARM | DSP when it has taken the address and length |
| 4-7 | play | ARM | ARM to stop; DSP when a one-shot has ended and faded out |
| 8-11 | record | ARM | ARM to stop; DSP when the memory is full |
| 12-15 | loop | ARM | ARM |

* **Gain**: 0x800 = 0 dB, output = sample x gain / 2048 added to the deck with saturation (6452). ARM table 00238674 has 49 steps of
  1 dB from +24 to -24 dB. Ramp per control pass: (8 x B3) >> 4 = 0x80 normally, i.e. 2.9 ms to 0 dB, 46 ms to +24 dB.
* **End of a one-shot**: the last sample is held while the gain ramps to 0, then the play bit is cleared.
* **Loop**: the same fade, then a restart from the start address with a fade-in. A pad loop thus has a **gap** of 128 samples at
  0 dB (emu) and up to 2032 samples (46 ms) at +24 dB. Address and length are read again at each restart.
* **Start delay**: 0 to 3 ms (job schedule) plus the output FIFO.
* **Recording** (5ce9-5dd1) takes the output **after** deck gain and effects. All pads are silent and stand still meanwhile. When the
  pad's own area is full it continues in the spill area DA:DB, length DC:DD; when that is full too, the record bit is cleared. The recorded
  length is written back to the pad's length words, and to DC:DD for the second part (emu).

## 11. Link from the MD DSP

Serial port 1 (registers at 7375) connects to the MD DSP. The SC is clock master in both directions, the MD side is slave with the same
frame format (md_dsp_mp3 7000: pin control register 3). 17 words of 16 bits, frames back to back, bit clock = CPU / 15.

**MD to SC**, DMA channel 4 into 3fc0 and 3fe0 alternately:

| Type word | Payload |
|---|---|
| ffff | none (idle) |
| 1 | header: 4 words = two 32-bit values, high half first |
| 2 + n | data frame n = 0-73, 16 words each, the last one 8 |

The type is checked only while a header is expected. A wrong type there raises 11f. During data only ffff is recognised, so the DSP relies
on the order. Nothing is accepted before an idle frame with two all-ones words has been seen (7034). There is no checksum.

**SC to MD**, DMA channel 5 sends 3f80 in a loop: {1, free blocks}. After each transfer the handler marks it idle and the background loop posts
the current number. The MD side sends a header only if more than one block is free (md_dsp_mp3 1b30). A header that arrives while no
block is free is dropped.

Received blocks go to a ring of 8 at 04c4 (ARM 40988) with headers at 04a4. The DSP advances 10a, the ARM 109; 7 blocks can wait. The
ARM copies them to the PCM ring (sc_app 00002268) or to a file buffer (sc_app 00003cac).

The handler has 240 CPU cycles, one word time, to point the DMA at the other buffer. A block takes 75 frames = 306000 cycles.
At 94.5 MHz that is 309 blocks per second, 4.1 times real time.

## 12. Mailbox

ARM address = 40000 + 2 x DSP address. 32-bit values are stored high half first. A = ARM writes, D = DSP writes. "Default" is what main
presets. Accesses were traced in the emulator.

### Transport

| DSP | ARM | Dir | Default | Meaning |
|---|---|---|---|---|
| 80:81 | 40100/02 | A | 0 | PCM ring start, SDRAM words |
| 82-87 | 40104-0e | (A) | 0 | starts of ring parts 2-4; the DSP ignores them |
| 88:89 | 40110/12 | A | 0 | start of the last ring part |
| 8a:8b | 40114/16 | A | 1ffb8 | length of one part in words |
| 8c-99 | 40118-32 | - | - | cue buffer addresses and lengths of the 2003 build. The ARM setters have no callers, this DSP program never touches them |
| aa:ab | 40154/56 | A | 0 | seek or jump address |
| ac | 40158 | A | 0 | key lock, 0 = off |
| ad | 4015a | A | 800 | speed, signed, 800 = 1.0x |
| ae | 4015c | A | 7fff | deck gain target |
| b3 | 40166 | A | 100 | gain step, see sections 7 and 10. Not above fff |
| b4 | 40168 | A, D | 7c00 | bit 10 paused, bit 9 seek; bits 0-8 are cleared without effect (cue buffer starts in the 2003 build), 11-15 kept but unused |
| b5:b6 | 4016a/6c | D | 0 | play position |
| b7 | 4016e | D | 0 | deck gain now |
| bd | 4017a | - | 8 | slow ramp step / 8. The ARM never writes it |
| be | 4017c | A | 7fff | largest speed change per control pass |
| bf | 4017e | D | 0 | speed now. Not read by the ARM |
| c0:c1 | 40180/82 | A | 7fffffff | stop address |
| c2 | 40184 | A | 0 | lock for b5:b6 and c0:c1 |
| d3 | 401a6 | - | ac44 | key lock counter end (44100) |
| d4 | 401a8 | - | a | log2 of the key lock cross-fade |
| d5 | 401aa | A | 0 | bit 0: jump to aa:ab after a stop |
| d7 | 401ae | D | 89d | internal: shortest key lock segment |

### Pads

| DSP | ARM | Dir | Default | Meaning |
|---|---|---|---|---|
| 9a:9b, 9e:9f, a2:a3, a6:a7 | 40134, 3c, 44, 4c | A | | start address of pads 1-4 |
| 9c:9d, a0:a1, a4:a5, a8:a9 | 40138, 40, 48, 50 | A, D | | length in words; recorded length while recording |
| af-b2 | 4015e-64 | A | 0 | gain targets, 800 = 0 dB |
| b8-bb | 40170-76 | D | 0 | gains now |
| bc | 40178 | A, D | 0 | start, play, record, loop bits |
| da:db | 401b4/b6 | A | 0 | spill area for recording: address |
| dc:dd | 401b8/ba | A, D | 0 | its length; recorded length while recording |

### Effects

| DSP | ARM | Dir | Default | Meaning |
|---|---|---|---|---|
| d6 | 401ac | A | 0 | input filter. 0 (44.1 kHz source): automatic; 1 (CD with pre-emphasis, md_app 009240bc): de-emphasis 50/15 us; 2, 3 (32, 48 kHz source): treble lift |
| de, df | 401bc/be | A | 7fff | output gain, first and second channel, 7fff = 1.0, slow ramp |
| e0 | 401c0 | A, D | 1 | commit flag for e1-ea |
| e1-e9 | 401c2-d2 | A | 1000, 0, 0 (x3) | equaliser: three sections b0, b1 (1000 = 1.0), a1 (8000 = 1.0) |
| ea | 401d4 | A | 800 | equaliser gain, 800 = 1.0 |
| eb; ec-ee | 401d6; d8-dc | A, D | 1; 4000, 0, 0 | filter section 1, second order: commit flag; gain (its sign selects low- or high-pass), factors of y[n-1], y[n-2] (4000 = 1.0). Last factor 0 = section off |
| ef; f0-f2 | 401de; e0-e4 | A, D | 1; 4000, 0, 0 | filter section 2, first order: commit flag; b0, b1 (4000 = 1.0), a1 (8000 = 1.0) |
| f3; f4-f6 | 401e6; e8-ec | A, D | 1; 4000, 0, 0 | filter section 3, the same |
| f7 | 401ee | A | 7fff | modulation input gain. The ARM only writes 7fff |
| f8 | 401f0 | A | 0 | modulation frequency = value x 44100 / 2^19 Hz |
| fa | 401f4 | A | 0 | modulation depth, 7fff = full |
| fc; fd-ff | 401f8; fa-fe | A, D | 1; 4000, 0, 0 | resonator: commit flag; input gain, y[n-1], y[n-2] (4000 = 1.0) |

A first-order section computes y[n] = b0 x[n] + b1 x[n-1] + a1 y[n-1]; section 1 computes
y[n] = |g| (x[n] +- 2 x[n-1] + x[n-2]) + c1 y[n-1] + c2 y[n-2] (emu).

### Unused

| DSP | ARM | Note |
|---|---|---|
| c3-d2 | 40186-a4 | preset 3fff, 0, 0, 0 four times. c3-c5, c7-c9 and cb-cd fed the filter 4d81 in the 2003 build (md_dsp_alt 58e0-5956), which nothing calls here |
| d8:d9 | 401b0/b2 | fifth cue buffer of the 2003 build; ARM setter 0090b0b4 has no callers |
| f9 | 401f2 | preset 0 |
| fb | 401f6 | preset 7fff, ramped into 71c0, which nothing reads |

### Block rings (100-11f)

| DSP | ARM | Dir | Default | Meaning |
|---|---|---|---|---|
| 100-105 | 40200-0a | - | 0, 0, 120, e1, 0, 0 | send ring; only preset here, used by sc_dsp_mp3 |
| 106, 107 | 4020c/0e | D | 4c4, 4a4 | DSP address of blocks and headers |
| 108 | 40210 | D | 8 | number of blocks |
| 109, 10a | 40212/14 | A, D | 0 | read index (ARM), write index (DSP) |
| 11c:11d | 40238/3a | D | 0 | blocks received. Not read by the ARM |
| 11f | 4023e | D | 0 | wrong frame types. Not read by the ARM |

## 13. Memory

| Address | Use |
|---|---|
| 0080-011f | mailbox |
| 0120-04a3 | send headers of sc_dsp_mp3, cleared only |
| 04a4-2983 | receive headers (8 x 4) and blocks (8 x 1176) |
| 2984-3376 | constants; 32c0-3307 is an unused table of 8 x 9 filter coefficients (copied by 6511, which nothing calls) |
| 3f60-3fff | serial buffers |
| 4000-4aec | DSP/BIOS, RTDX, .cinit |
| 4af9-65e5 | this program |
| 65e6-6bad | chip support library, C runtime |
| 6f80-745b, 745c-753f | variables, DSP/BIOS state |
| 7780-787f | stack |
| 7f80-7fff | vectors |
| 8000-801b | buffer shared with the SDRAM transfer engine |

State variables with their meaning are in the CSV (7020-713e, 73e8-73f6).

## 14. Surprises and defects

1. **Position creep.** While paused and still fading out, each missed sample moves the position by one step, although the normal path keeps
   it frozen (5fa3-5fc9, emu). It only matters when the DSP is overloaded in those few milliseconds.
2. **Loop error** of 16-23 samples per pass (section 6) and **pad loop gap** growing with pad gain (section 10).
3. **Lost commands possible** (inferred). The DSP reads B4 and clears its low bits in two separate instructions (5125-5127). A seek written
   between them would be cleared without being carried out, and the ARM would take it as done. BC is changed in the same way.
4. **B3 is shared** by the deck and the pads: with a loop armed (fff), pads also fade 16 times faster.
5. Unused code: linear interpolation (4af9), second-order extrapolation (65bd), older audio handler (4de7), handler that copied link words
   straight to the DAC (5553), DMA set-ups for DMA-driven audio (72f4), biquad cascade (4d81), presets (6511).

## 15. DSP/BIOS, libraries and runtime

Official names are in the CSV where the behaviour matches; they were assigned from behaviour, not from symbols.

| Range | Content |
|---|---|
| 4000-4579 | DSP/BIOS kernel: clock, log, statistics, software interrupts, heap, system functions. State page 7400 |
| 457a-468a | RTDX debug channel driver. The listing shows it as data, but vector 15, 4000 and the constructor list lead into it |
| 4a23-4a87 | BIOS_init, BIOS_start |
| 65e6-6a7e | chip support library ("CSL VERSION 1.10 [Oct 25 2001]", 334d): DMA, serial port, timer, interrupt functions |
| 6a7f-6bad | C runtime: exit, atexit, 32-bit division and multiplication, memcpy |

0x4141 in the DMA tables (72f5, 72fb, 7307) is a register value. `f_4141` is the exit path of 4088, not a function.

## Open questions

1. Whether port ffff really reaches an ARM interrupt. No ARM program handles one.
2. That PLL 30882 drives the DSP (94.5 MHz). A look at the bit clock of the MD-SC audio link would settle it: DSP clock / 15 = 6.3 MHz.
3. Which analogue output the first channel reaches on the board.
4. What port 9 (IMG_MODE) changes. The MD decoder clears it around transfers and otherwise keeps 0x20 (md_dsp_mp3 1ad8, 7288).
