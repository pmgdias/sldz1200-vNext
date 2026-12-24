# md_dsp_alt: receiver for saving sample pads

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

DSP program embedded in `md_app` (section table 00132b5c, build record `Thu May 29 2003 lab10.cdb`).
Names used here are in `dsp_alt.csv`. DSP addresses and register values are hexadecimal; mailbox words are written `[10a]`; ARM
addresses have eight digits and name their program (`md_app 0092eee0`). Statements marked *inferred* are conclusions. Everything else can
be read in the code at the address given.

## 1. In short

`md_dsp_alt` is loaded for one job: while the user saves the four sample pads to the SD card, it receives the PCM data
from the SC chip over the DSP-to-DSP serial link and leaves it in a ring in DSP memory, where the MD ARM picks it up and
writes it to WAV files. Nothing else in the firmware switches to it.

Normally audio flows from MD to SC: an MP3/AAC program on MD transmits, the effects program on SC receives. For saving
pads the roles are swapped: SC loads a transmitting program (`sc_dsp_mp3`) and MD loads a receiving one, this program.

The program is not a purpose-built receiver. It is an earlier build of the SC playback engine (*inferred*, evidence in section 10;
the current `sc_dsp_fx` is dated 13 April 2004) with everything still inside: pitch control, key lock, filter, sample pads, pad
recording and a tempo detector. On MD that engine stays paused and outputs silence; only its link receiver is used.

It does not encode or decode anything and contains no content-protection code. The data it carries is plain 16-bit PCM.

## 2. When md_app switches to it

### Call chain

| step | where | what |
|---|---|---|
| user confirms "SD SAVE" / "NAMING" | sc_app 0092cc74, 0092d8f8 | menu handlers |
| save job | sc_app 009166cc, 009163ac | sets the pause bit of its own engine, writes a 48-byte `DZ1200 SPAD DATA` file, then the pads |
| enter transfer mode | sc_app 00913fe8 | swaps its own DSP program, sends command `10 16` |
| command handler | md_app 00921ed4 | calls 009303ec(1) and answers 0 |
| request | md_app 009303ec | stores mode in 00d8d362, sets flag 00d8d360, waits up to 100 x 5 ticks for it to clear |
| task 2 loop | md_app 0092fdb8 | sees the flag, calls 0092eee0(mode) |
| switch | md_app 0092eee0 | mode not 0: waits until the playback ring is empty (at most 250 x 2 ticks), calls 009334e8(1) |
| load | md_app 009334e8 | resets the DSP, copies the sections of 00132b5c, starts it, sets 00d8e9f0 = 1 |

`md_app 009334e8(0)` goes back to the decoder chosen in 00d8e9f2 (0: 0011a3d4, 1: 00124230, 2: 0012ce94).
While 00d8e9f0 is set, the ARM's periodic PCM feeder (md_app 000028a4) and the ring set-up (md_app 0092ed68) leave the DSP alone.

009303ec has only two callers, 00921ed4 (`10 16`) and 00922058 (`10 1a`). On the SC side `10 16` is sent only by 00913fe8, which is
called only by the pad save job 009163ac.

### Loading

Reset is a low pulse on bit 8 of 00030600 (md_app 0093332c), start is a low pulse on bit 7 (009333f8). TI's DSC24 manual (the
predecessor chip) calls these HPIBCTL.DRST and DINT0 and explains the rest: after reset a boot ROM parks the DSP in IDLE1, and INT0
makes it jump to 7f80. The copy loop (00933398) skips sections outside 0080-7fff.

### Sequence of a pad save

    SC                                             MD
    pause engine, wait 200 ticks                                                 sc_app 009163ac, 00913fe8
    reset own DSP, load sc_dsp_mp3, start
    10 16 ------------------------------------->   drain ring, load md_dsp_alt   md_app 00921ed4
    for each pad that holds data                                                 sc_app 009161e4
      10 03 bank, pad, size ------------------->   create NNNSPADn.SWV           md_app 00921618, 0091f674
      10 0a WAV header (over the UART) -------->   write                         md_app 00921994
      10 17 n (at most 256 KB) ---------------->   receive n bytes and write     md_app 00921f38, 0091f298
        PCM over the DSP link ================>
      <------------------------------ 32-bit result (bytes, or negative)
      10 05 ----------------------------------->   close                         md_app 0092173c
    wait 200 ticks, reset own DSP                                                sc_app 00913ed8
    10 19 ------------------------------------->   reset the DSP                 md_app 00922000
    load sc_dsp_fx, start
    10 1a ------------------------------------->   load the decoder again        md_app 00922058

The order matters. This program and `sc_dsp_fx` both drive the link clocks (section 3), and the normal sequence never has both running. There is one
exception: if `10 19` gets no answer, sc_app 00913ed8 starts its effects program anyway, while this one may still be active on MD. While pads are saved the SC
effects program is not loaded, so the player cannot play (*inferred*).

Each of `10 16`, `10 19`, `10 1a` is tried 3 times with a 3000 limit in sc_app 00913418 (the function halves it into counts of its
time base, so probably milliseconds). Handlers 00921ed4 and 00922058 answer 0 even if the switch timed out.
`10 18` (md_app 00921fa0) would report two status values, but they are only ever set to 0 and SC never sends the command.

Files go to `A:\PRIVATE\MEIGROUP\AVCN\DZ1200\` as `NNNSPAD1.SWV` to `NNNSPAD4.SWV` (md_app 0091f4a4), NNN = bank index + 1. The header SC sends
(sc_app 002387a0) is a normal WAV header: PCM, 2 channels, 44100 Hz, 16 bits. If the flag at sc_app 012eaaf4 + pad is above 0, a
12-byte RIFF chunk `1200` with value 1 is added before `data` (sc_app 009161e4).

## 3. The link

### Serial port settings

McBSP1, settings at 7288, written by `CSL_cfgInit` (4d7d):

| register | value | meaning |
|---|---|---|
| RCR1, XCR1 | 1040 | 17 words of 16 bits per frame |
| RCR2, XCR2 | 0040 | single phase, no data delay |
| SRGR1 | 7f0e | bit clock = DSP clock / 15, frame sync 128 bits wide |
| SRGR2 | 310f | clock from the DSP clock, frame period 272 bits, so frames follow each other without gaps |
| PCR | 0f03 | clocks and frame syncs are outputs, both directions |

This side is the clock master. The MP3 and AAC programs use PCR = 0003 (all inputs), so they are slaves.

DMA channel 4 (DMMCR 4045, DMSFC 5000) moves 17 words from DRR11 to 3fc0 or 3fe0; channel 5 (DMMCR 4141, DMSFC 6000) moves 17 words
from 3f80 or 3fa0 to DXR11. The interrupt routines re-arm the channel for the other buffer about 105 cycles after entry; one word
lasts 240 cycles. Nothing re-aligns the DMA to the frame if a word is ever lost.

### Packet

| word | content |
|---|---|
| 0 | tag |
| 1-16 | payload |

| tag | direction | meaning |
|---|---|---|
| ffff | both | empty packet |
| 0001 | SC to MD | block header, 4 payload words |
| 0002 + n | SC to MD | block data, words 16n to 16n+15; n = 0..73, the last packet has 8 valid words |
| 0001 | MD to SC | status, payload word 0 = number of free blocks |

The receiver only tests for ffff and 0001. It does not look at n and there is no checksum.

### Block

One block is 1176 words (0x498, 2352 bytes, one CD sector, 588 stereo samples) with a 4-word header, sent as 1 + 74 packets. For pad saving:

| field | content | set by | checked by |
|---|---|---|---|
| header words 0-1 | block number (from 1 in every `10 17`) x 0x5a5a, high word first | sc_app 009141f4 | md_app 00001b5c |
| header words 2-3 | words in this block (at most 1024), or -119 for abort | sc_app 009141f4 | md_app 00001b5c: -119 aborts, other negatives are dropped |
| data words 0-1023 | PCM, left then right | | |
| data words 1024-1175 | not used, old contents | | |

### Receive state machine

`link_rx_handle_packet` (546c), called for every packet:

1. Until a packet starting ffff ffff has been seen in buffer 3fc0, everything is ignored (52ae, flag 6bad). The sender puts
   that pattern in the first two words of both its buffers at start-up (sc_dsp_mp3 19b6).
2. 6ba3 = 1, waiting for a header: if there is a free block, tag 1 copies 4 words to the header ring and sets 6ba3 = 0. Any other tag adds
   1 to the error count `[11f]`.
3. 6ba3 = 0, receiving: `link_rx_store_data` (53b7) appends the payload at offset 6ba5. After 1176 words the write index `[10a]`
   advances, the ARM is pulsed and the state returns to 2.

### Flow control

Every transmitted packet is followed by a new status packet (4c26, 543e): free = (`[108]` + `[109]` - `[10a]` - 1) mod `[108]`. The sender starts a
new block only while the last value it received is above 1 (sc_dsp_mp3 1b5b). With 8 slots at most 7 blocks can wait.

### What the ARM does with it

md_app 00931990 returns the address of the oldest waiting block, 009319cc reads its header, 00931958 advances `[109]`. The base addresses
and the block count are read from the mailbox each time, so the ring can be moved or resized on the DSP side without changing the ARM
code. The block size of 1176 words is fixed in both.

- block address = 0x40000 + 2 x (`[106]` + 1176 x `[109]`)
- header address = 0x40000 + 2 x (`[107]` + 4 x `[109]`)

md_app 00001b5c copies up to 2048 bytes per block into one of two buffers at 00d27c14 (0xfffc bytes apart). A buffer is handed to task 2
(md_app 00001800) for writing when it holds 63488 bytes (31 blocks), or at the end of the transfer.

The DSP also pulses its host interrupt (4eb8, I/O port ffff, CCAI.HINT in the DSC24 manual) after every block, and again every 21 packets while
blocks are waiting. md_app has no handler for it and never reads 00030602, so this has no effect.

### Time-outs and error values

One count of the ARM time bases is two timer interrupts on both chips (md_app 00932e1c, sc_app 0093c398).

| where | condition | result |
|---|---|---|
| md_app 0091f298 | GPIO bank 1 bit 14 reads low (0093323c) | -1, nothing received |
| md_app 0091f298 | no valid block for 5000 counts | -3 |
| md_app 0091f298 | writing the file failed | first negative value from 009228c4 |
| md_app 0091f298 | abort header (-119) | stops; still returns the requested size, because SC already knows |
| sc_app 009141f4 | no free slot in its own ring for 1500 counts | -3 |
| sc_app 009141f4 | event 0x4007 seen while sending | sends the abort header, returns -119 |
| sc_app 009143c8 | no answer for 5000 counts after the last block | -1 |

### Speed

A packet takes 4080 DSP cycles and a block 75 packets, i.e. 306,000 cycles per 2048 payload bytes. That is about 670 KB/s at 100 MHz.
The real DSP clock is not established (see Open questions). SD card writes will usually be slower.

## 4. Start-up and interrupts

`_c_int00` (6782), `BIOS_init` (6703), `CSL_cfgInit` (4d7d), then `dsp_main` (4f76), which

1. writes the default mailbox values and clears the buffers,
2. enables three interrupts (IMR = 0x3020),
3. starts McBSP1, waits for the first transmitted packet, starts McBSP0,
4. loops for ever in `bpm_poll` (4f5e).

Because main never returns, `BIOS_start` (6764) and the DSP/BIOS idle loop are never reached. All real work happens in interrupts:

| vector | source | routine |
|---|---|---|
| 21 | McBSP0 transmit | `audio_out_isr` 4d3f, playback engine |
| 28 | DMA 4 done | `link_rx_dma_isr` 4cb6 |
| 29 | DMA 5 done | `link_tx_dma_isr` 4c26 |
| 19 | timer | `CLK_F_isr` 433d, never enabled |
| 15 | software interrupt | RTDX debug monitor 4002 |

The interrupt routines allow nesting; 6bdf, 6bf0 and 6ba9 guard against re-entry.

## 5. Memory map

| address | words | use |
|---|---|---|
| 0080-011f | 160 | mailbox |
| 0120 | 900 | transmit header table (225 x 4), unused |
| 04a4 | 32 | receive header ring, 8 x 4 |
| 04c4-2983 | 9408 | receive data ring, 8 x 1176 |
| 3f60, 3f70 | 4 each | audio output double buffer |
| 3f80, 3fa0 | 17 each | link transmit packets |
| 3fc0, 3fe0 | 17 each | link receive packets |
| 4000-4110 | 273 | RTDX monitor (code, although listed as data) |
| 4111-49c7 | 2231 | DSP/BIOS |
| 49c8-6315 | 6478 | application (49c8-5bd4), RTDX, CSL, run-time library |
| 6703-67e6 | 228 | start-up |
| 6b00-6b7f | 128 | DSP/BIOS objects |
| 6b80-6c3f | 192 | link and engine variables |
| 6cd6-7206 | 1329 | pointer tables, tempo detector |
| 7207-729b | 149 | DMA and serial port settings, handles |
| 7300-737f | 128 | DSP/BIOS variables |
| 778c-788b | 256 | stack |
| 7a10-7e0f | 1024 | heap, unused |
| 7f80-7fff | 128 | interrupt vectors |
| 8000-8fff | 4096 | image buffer A, used for SDRAM transfers |

## 6. Mailbox

ARM address = 0x40000 + 2 x DSP address. Two-word values have the high word first.

### Used on MD

| DSP | ARM | direction | meaning |
|---|---|---|---|
| `[106]` | 4020c | DSP to ARM | DSP address of the data ring (04c4) |
| `[107]` | 4020e | DSP to ARM | DSP address of the header ring (04a4) |
| `[108]` | 40210 | DSP to ARM | number of blocks (8) |
| `[109]` | 40212 | ARM to DSP | read index |
| `[10a]` | 40214 | DSP to ARM | write index |
| `[11f]` | 4023e | DSP to ARM | count of unexpected packets; not read by md_app |

### Playback engine, not used on MD

md_app does not drive this engine. It does write some of the same addresses (009335fc, 00933634, 009336bc, 009336e8), but as commands for the decoder
programs, and it never touches `[b4]` (00040168), so the engine cannot leave pause. The meanings come from this program's code; the setters quoted in the
CSV are in sc_app and serve the later `sc_dsp_fx`, which shares most of the layout. Positions are SDRAM word offsets: (ARM address - 0x900000) / 2.
Defaults are hexadecimal; "2w" means two words.

| DSP | ARM | default | meaning |
|---|---|---|---|
| `[80]` 2w | 40100 | 0 | start of the play ring, wrap target |
| `[82]` `[84]` `[86]` 2w | 40104.. | 0 | starts of ring segments 1-3, not read |
| `[88]` 2w, `[8a]` 2w | 40110, 40114 | 0, 20a00 | last segment and segment length; ring end = sum |
| `[8c]` `[8e]` `[90]` `[92]` `[d8]` 2w | 40118.., 401b0 | | cue buffers 0-4 |
| `[94]` 2w | 40128 | 20000 | length of the cue buffers |
| `[96]` 2w, `[98]` 2w | 4012c, 40130 | | extra buffer, start and length |
| `[9a]`-`[a9]` | 40134-40152 | | pads 1-4: start 2w, length 2w |
| `[aa]` 2w | 40154 | 0 | position for the locate command |
| `[ac]` | 40158 | 0 | key lock on/off |
| `[ad]` | 4015a | 0800 | target speed, signed, 0800 = normal |
| `[ae]` | 4015c | 7fff | main volume, Q15 |
| `[af]`-`[b2]` | 4015e-40164 | 7fff | pad volumes, 0800 = 1.0 |
| `[b3]` | 40166 | 10 | volume step per sample |
| `[b4]` | 40168 | 7c00 | transport command, below |
| `[b5]` 2w | 4016a | | play position (DSP to ARM) |
| `[b7]`, `[b8]`-`[bb]` | 4016e, 40170-40176 | 0 | current volumes (DSP to ARM) |
| `[bc]` | 40178 | 0 | pad command, below |
| `[be]` | 4017c | 8 | speed step per 8 samples |
| `[bf]` | 4017e | 0 | current speed (DSP to ARM) |
| `[c3]` `[c7]` `[cb]` 3w | 40186, 4018e, 40196 | 3fff 0 0 | filter sections 1-3: b0, a1, a2 |
| `[cf]`-`[d2]` | 4019e | 3fff 0 0 0 | set but never read |
| `[d3]`, `[d4]` | 401a6, 401a8 | 0800, 07e0 | key lock distances |
| `[d5]` | 401aa | 0 | tempo in BPM (DSP to ARM) |
| `[da]` 2w, `[dc]` 2w | 401b4, 401b8 | 0 | second record buffer: start, size then recorded length |
| `[100]`-`[105]` | 40200-4020a | | transmit ring, only for unreferenced code |

Transport command `[b4]`: bits 0-4 start cue buffer 0-4, bit 8 start the extra buffer, bit 9 jump to `[aa]`, bit 10 pause. The DSP clears bits 0-9
when it takes them.

Pad command `[bc]` for pad n (0-3): bit n trigger, bit 4+n play, bit 8+n record, bit 12+n loop. A trigger without the play bit starts recording.

## 7. The dormant playback engine

`eng_process_sample` (557a) runs once per stereo sample from the McBSP0 transmit interrupt.

    SDRAM -> 2 samples -> interpolate or cross-fade -> main volume -> filter -> + pads -> output, pad recording, tempo detector

- **Control rate.** 6bae counts samples modulo 8. Phase 0 takes the commands, phase 1 moves `[bf]` towards `[ad]` by at most `[be]`.
- **Position.** 6bb4 (words) plus an 11-bit fraction 6bba. Each sample adds the speed; 0800 advances one stereo sample.
- **Pitch.** Linear interpolation, out = s0 + (s1 - s0) x frac / 2048 (4b56).
- **Key lock** (`[ac]` not 0). Two heads read at normal speed. Head A plays until it is 1008 samples away from the true position; then head B starts
  at the true position and a cross-fade runs until the distance is 1024 samples (5b20, 4b83). Below a tenth of normal speed (`[bf]` under 0xcc) the
  sound is muted.
- **Volume.** Moves by `[b3]` per sample (4ee0). Default 16, so a full fade takes 2048 samples, 46 ms.
- **Pause.** Fades out first, then stops reading SDRAM.
- **Filter** (4bdd). Three two-pole sections in series per channel, y = 2 (b0 x + a1 y1 + a2 y2), so 0x3fff means 1.0. New coefficients are loaded while bit 15 of b0 is 0;
  the DSP sets that bit as acknowledgement.
- **Pads** (5bb0). Gain = volume / 2048. A pad that reaches its end holds its last sample while it fades out, then stops (and clears its play bit) or restarts if the loop bit is set.
- **Pad recording.** Records the final mix, including filter and pads. When the pad memory is full it continues in the buffer at `[da]`, then clears the record bit.
- **Output.** McBSP0 as master: two 32-bit slots per frame, sample in the low 16 bits, right channel first; bit clock = CLKS / 4, frame rate = CLKS / 256.

On MD the pause bit is set by `dsp_main` and nothing clears it, so the output is zero and there are no SDRAM transfers.

## 8. Tempo detector

Runs on the final mix, so on MD it only sees silence.

1. L/2 + R/2 through a high-pass filter (4bc6): w = 0.4131 x + 0.2228 w1 - 0.1035 w2, y = (w - 2 w1 + w2) / 2. At 44.1 kHz it is 3 dB down near 10.9 kHz and
   42 dB down at 1 kHz, so it reacts to clicks and hi-hats.
2. The largest absolute value of every 443 samples is stored (4b27), 1000 values = 10.05 s.
3. `bpm_analyse` (49c8): a beat is a rise of at least half the running maximum, 4 or more values after the last one. The maximum starts at 100 and,
   while it is 100 or more, decays by 10 per value.
4. Gaps are doubled or halved into 40-80 values and counted in 4 bins of 10. The gaps within about one bin of the fullest one are averaged; for the
   lowest and highest bin, gaps an octave away are first halved or doubled.
5. BPM = 6000 / average gap, written to `[d5]` if above 0.

The result lies between about 75 and 150. Two small errors are built in: 443 samples are 10.045 ms and not 10 ms, so results read about 0.5 % high; and with no beats at
all the division 0/0 returns 1, so `[d5]` becomes 1 after 10 s of silence.

## 9. SDRAM transfers

I/O ports 0-9 control a DMA between SDRAM and the image buffer at 8000. The register names are from TI's DSC24 manual; the use in this program fits them.

| port | name | use here |
|---|---|---|
| 0, 1 | IBDDA_HI, IBDDA_LO | SDRAM word offset |
| 2 | IBDDO | line pitch in SDRAM |
| 3 | BUF_ADDR | offset in the image buffer: 0 and 2 for the main signal, 4 + 2n for pad n |
| 4 | BUF_LOFST | line pitch in the buffer |
| 5, 6 | DMA_XNUM, DMA_YNUM | words per line, lines |
| 7 | DMA_CTRL | 3 = SDRAM to buffer, 2 = buffer to SDRAM; bit 1 clears when finished |
| 8 | BUF_CTRL | bits 1:0 = 3 hand the buffer to the DMA, restored afterwards |
| 9 | IMG_MODE | 0 |

## 10. Compared with sc_dsp_fx

63 functions (2654 words) are identical, nearly all DSP/BIOS, CSL and run-time code, plus 4eb8 (4f68) and 4ece (4f75). The application was largely rewritten.

| | md_dsp_alt, May 2003 | sc_dsp_fx, April 2004 |
|---|---|---|
| link protocol and ring layout | same | same |
| link receive | header goes to a temporary buffer; tag 1 also recognised inside a block | 60c0: header written directly; tag not checked inside a block; blocks counted at `[11c]` |
| status packet | two buffers, written by the transmit interrupt | one buffer at 3f80 sent continuously, written by the main loop (5520) |
| pitch | linear, 2 points | 6-point interpolation with coefficient tables (4b63) |
| key lock | fixed 1024-sample splice | splice point chosen by comparing slopes (624f) |
| filter | three two-pole sections | the same routine is still present but unused (4d81); four other stages instead (4ca1, 63ca, 646f, 4c24) |
| cue buffers `[8c]`-`[99]`, `[d8]` | yes | removed |
| tempo detector | yes, `[d5]` | none; `[d5]` holds flags |
| pad mixer | faulty, see below | corrected (6452) |
| ramps | every sample | every 8 samples in the main loop (4f92) |
| McBSP0 frame sync | active high (PCR 0e03) | active low (PCR 0e0f) |

Evidence that this is an older SC engine and not an MD design: sc_app still contains access functions for exactly the words that only this program implements, and none of them is
referenced anywhere: 0090b190, 0090b16c, 0090b148, 0090b124, 0090b108, 0090b064, 0090b048, 0090b0b4 (cue buffers), 0090b0d8 and 0090b028 (their start commands), 0090a5b8 (tempo).
The three MD decoder programs never set up McBSP0, while `sc_dsp_mp3` does (*inferred*: the audio output is wired only on SC).

## 11. Defects and surprises

- **Header inside a block** (53b7, from 5407). The new header is stored in the slot of the unfinished block and that block is published; the following block then keeps an old header.
  md_app discards both because the block numbers do not match, and every later block too, so the transfer ends in the 5000-count time-out. It takes a lost packet to get there.
- **Pad mixer** (5bb0). Negative pad samples turn into +32767, because the value is popped into AH with the guard bits left at 0 before `SAT`. Left and right are also swapped.
  No effect on MD.
- **No integrity check** on the link: no checksum, tags not verified. A lost data packet is only noticed when the next header arrives early.
- **Unreferenced code**: the transmit half of the link (5347, 5246), a loop-back test through a software packet buffer (5283, 5307, 6b80), and an interrupt routine that plays link packets directly (54c9).
- **DSP/BIOS is mostly dead weight** here: the scheduler, pipes, statistics and RTDX are linked in but never started.

## 12. Library code

| range | library | contents |
|---|---|---|
| 4000-4110 | RTDX target monitor | trap handler 4002, poll 405f, send 40d2, flush 40e8, init 40f8. Needs a JTAG emulator |
| 4111-49c7 | DSP/BIOS II, version word 0x460 | clock 42f8-433d, 4482, 44a8; interrupts 4371, 4983-498c; idle 44bf-44ec; log 4521, 4993; pipes 4547-45a5; host commands 45f2-4645; statistics 4696-46b7; software interrupts 46bd-4880; heap 4893-493c; SYS 4944-497d |
| 5bd5-5d14 | RTDX library | message queue, read and write requests |
| 5d17-61a4 | Chip Support Library 1.10 | DMA, McBSP, timer, interrupts |
| 61b0-6313 | C run-time | exit, atexit, divide, multiply, memcpy |

DSP/BIOS and CSL names were assigned from behaviour and TI's published naming; there are no symbols in the image. The confidence column in the CSV shows how sure each one is.
The configuration assumes a 100 MHz DSP (100,000 cycles per tick, 4482), but that timer is never started. TI's manual for the DSC24 says the PLL behind CLKMD was removed,
so the CLKMD writes at 670d-6716 probably do nothing (*inferred*, this chip is the DSC25).

## 13. How this was checked

Besides reading, the program was run in a small C54x simulator written for this work (`work/c54sim.py`, tests `work/alt_*.py`). No hardware was involved. The simulation covered:

- boot from 7f80 to the main loop, with all peripheral register values;
- reception of 12 blocks with random data, all stored correctly; start gate, credit values, full ring, early header, stray data;
- the engine: silent default state, playback at normal, half and reverse speed, volume ramp, pause, cue starts, pads, recording, filter loading, key lock;
- the tempo detector with synthetic beats, silence and noise.

The sending side was read in `sc_dsp_mp3` (19b6-1ba5) and matches.

## 14. Open questions

1. **DSP clock.** The link speed depends on it. With the PLL formula in `registers.csv` the three PLLs give 63, 108 and 90 MHz from 27 MHz; which one feeds the DSP is not known.
2. **McBSP0 on MD.** Whether its clock input and pins are connected. Without a clock on CLKS the engine and the tempo detector never run at all. The receiver does not depend on it.
3. **Why this build was used.** Re-using an existing receiver looks like the obvious reason, but nothing in the code says so.
4. **Meaning of the `1200` RIFF chunk** and of the flag at sc_app 012eaaf4 that adds it.
5. **What `10 18` was meant to report** (md_app 00d271da and 00d271d6 are never set to anything but 0).
