# md_dsp_aac: the AAC decoder

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

DSP program embedded in `md_app` (section table 0012ce94, build record `Fri Aug 22 20:10:27 2003 dsc25aac.cdb`). Names used here are
in `dsp_aac.csv`. DSP addresses are four hexadecimal digits; ARM addresses have eight and name their program (`md_app 0092ca48`).

How sure each statement is:

* No mark: read in the code at the address given.
* **[run]**: also confirmed by executing the program's own code in a small C54x interpreter on synthetic input (section 15).
* **[TI]**: from TI's documents: SPRA779 (the MP3/AAC player this program derives from) or SPRU574 (manual of the DSC24, the chip
  before the DSC25).
* *Inferred*: a conclusion.

## 1. In short

The program turns one compressed AAC frame at a time into 44.1 kHz stereo PCM. The ARM puts a frame in SDRAM and rings a doorbell; the
DSP reads it, decodes it, resamples it, writes the PCM back to SDRAM and reports the byte count. A second, independent job runs
alongside: sending finished PCM to the SC chip over a serial link.

| topic | answer |
|---|---|
| format | MPEG-2 AAC Low Complexity, ADTS framing with the ID bit = 1; ADIF also works **[run]** |
| not accepted | MPEG-4 ADTS headers (ID = 0): never recognised as a frame start **[run]** |
| channels | mono (copied to both sides), stereo, or two single channels; 3 or more reject the frame **[run]** |
| sampling rate | used by the ARM: 32, 44.1 and 48 kHz. The resampler and buffers work from 22.05 to 48 kHz **[run]**, given matching entries in the ROM table |
| output | 44100 Hz, 16 bits, stereo, but only 14 significant bits leave the decoder (section 9) **[run]** |
| content protection | none in this program. It receives plain AAC frames |
| missing pieces | the Huffman codebooks and other tables are in the DSP's mask ROM, not in the firmware (section 12) |

## 2. Where it fits

`md_app` loads the program (dsp_set_mode 00933664, mode 2) when an SD-Audio AAC track is opened: 0092cb18 calls 0092ef80(2, 0). The ARM
side handles the card, the SD-Audio files and their content protection, splits the stream into ADTS frames (0092c278, header parser
0092d820) and calls 0092ca48 for each frame. The timer interrupt collects the PCM (000026e8), cuts it into 588-sample CD sectors and
passes them back to this DSP program for transmission to SC (000026a0).

## 3. Origin and shared code

*Inferred from structure and names:* TI's "MP3/AAC Player Implementation in RF3" (SPRA779), modified for this product, around TI's AAC
decoder. The decoder follows the MPEG reference decoder closely (same functions, order and data layout).

Of 260 functions (15,139 words):

| shared with | functions | words | what |
|---|---|---|---|
| all three MP3 programs | 82 | 3943 | mailbox, FIFO, image buffer DMA, serial port, volume, equaliser, rate converter |
| MP3 build B only | 8 | 343 | PCM link to SC (4772, 48af, 49aa-49f9, 4a57, 52e7) |
| MP3 builds A and B | 2 | 354 | link_start 1000, resampler 5383 |
| MP3 programs and md_dsp_alt (7 also with sc_dsp_fx) | 10 | 144 | runtime library, wrappers |
| md_dsp_alt and sc_dsp_fx only | 4 | 206 | Chip Support Library |
| nothing | 154 | 10149 | the decoder 585a-76d5, thread functions, 24 unused vectors |

The thread functions differ from MP3 build B mainly in constants (10fc, 1150, 123e, 477e, 4938, 4960, 4b24, 4c63: at least 98 % equal
instructions; 4e65: 93 %). New in this program are the bit rate history (48a1) and the x4 gain (5065). The decoders have nothing in
common except the x^(4/3) routine (764c, 97 % equal to md_dsp_mp3b 459b).

## 4. Start-up

1. The ARM resets the DSP, copies the sections and pulses INT0. The chip's boot ROM then jumps to 7f80 **[TI]**.
2. `_c_int00` (12ef): stack, `.cinit` table at 1354, BIOS_init. BIOS_init hangs at 12a1 unless ROM routine
   f1f9 returns 0460, *inferred* the version of the DSP/BIOS kernel in ROM.
3. `main` (125e): interrupts INT0 and DMA 4/5, mailbox, image buffer, link, thread state, decoder object. `link_start` (1000) waits
   for 3 frame syncs from SC. **If SC is not clocking the link, start-up never finishes.**
4. Ready word 0777 at `00c0`, port 9 = 0x20, then the idle loop in ROM.

The start-up code (1000-1353) and the `.cinit` table (up to 170c) lie where the first PCM buffer is, so they are gone after the first
frame. A restart needs a reload.

## 5. Threads and interrupts

All threads are DSP/BIOS software interrupts of equal priority, so they never interrupt each other. The idle function (7e35) and the
threads themselves post the first two again and again (4767), which makes them a polling loop.

| object | function | job |
|---|---|---|
| 3235 | swi_decode_thread 477e | command, flush/reset, decode one frame, refill the FIFO |
| 3241 | swi_link_thread 4772 | calls an empty function |
| 321d | swi_pcm_thread 4e65 | gain, resampling, PCM to SDRAM, status; posted when a decoded frame is ready |
| 3229 | 5094 | TI's codec output, never posted |

| vector | source | routine |
|---|---|---|
| 1 | NMI | 4b0f marks a command as pending; unused, the doorbell is polled instead |
| 16 | INT0 | 4c38 clears a flag nobody reads |
| 24 | INT3, image buffer DMA done | 5302 |
| 26, 27 | McBSP1 frame syncs | 4ae7, 4afb, only during start-up |
| 28, 29 | DMA 4 (link in), DMA 5 (link out) | 4a68, 4a80 |

The XF pin is low while the program decodes, handles a play command or processes PCM. It has no other use here: *inferred* a timing
probe for an oscilloscope.

## 6. Mailbox

DSP word address x 2 + 40000 = ARM address. 32-bit values have the high word first. SDRAM addresses are byte offsets from 00900000.

| DSP | ARM | direction | meaning |
|---|---|---|---|
| 0080 | 40100 | ARM to DSP | command id 0530; the DSP clears it when it has taken the command |
| 0082 | 40104 | ARM to DSP | command code, below |
| 0084-85 | 40108/0a | ARM to DSP | input buffer address |
| 0086-87 | 4010c/0e | ARM to DSP | input buffer size |
| 0088-89 | 40110/12 | ARM to DSP | start of the new data in the buffer (md_app: always 0) |
| 008a-8b | 40114/16 | ARM to DSP | end of the data, bytes from the buffer start |
| 008c-8d | 40118/1a | ARM to DSP | PCM buffer address |
| 008e-8f | 4011c/1e | ARM to DSP | PCM buffer size |
| 0090 | 40120 | ARM to DSP | stored, never used |
| 00a0 | 40140 | DSP to ARM | reply: 4530 = accepted, otherwise the unknown id. Not read by md_app |
| 00bb | 40176 | DSP to ARM | 1 = frame rejected |
| 00bc, bd | 40178, 7a | DSP to ARM | PCM bytes written since the command |
| 00be | 4017c | both | doorbell: ARM writes 0, DSP writes 1 |
| 00bf | 4017e | DSP to ARM | 0 = busy, 1 or more = done |
| 00c0 | 40180 | DSP to ARM | 0777 = ready after start-up; 0300 = status block |
| 00c2-c7 | 40184-8e | DSP to ARM | status: state, peak left, peak right, time in 0.1 s, input position (2 words). Not read by md_app |
| 0110-0112 | 40220-24 | DSP to ARM | DSP addresses of the link's ready flag, frame buffer and header (section 10) |

Commands (4b24) **[run]**:

| code | effect |
|---|---|
| 10, end > start | decode one frame |
| 10, end <= start | flush the FIFO, reset the decoder, report done |
| 2, 5 | acknowledged. They request stop and pause at the end of a fade-out, but no code ever starts a fade-out (38a8 is only set to 0), so nothing happens |
| others | acknowledged, no effect |

TI's original command set (start 2, stop 3, resume 4, fast forward 5, pause 6, volume 7, rewind 8, mute 9) is gone. Its remains are the
fade, volume and skip code.

### One frame, seen from both sides

    ARM (md_app)                                       DSP
    0092c98c  addresses, sizes, length 0, code 10      reset, 00bf = 1            when a track is opened
    0092ca48  frame to SDRAM, length, code 10
    009335fc  0080 = 0530, 00be = 0           ----->   00be = 1, 00bb = 00bc = 00bd = 00bf = 0, 0080 = 0, 00a0 = 4530
                                                       read, decode, resample, write PCM
    00933798  polls every ms                  <-----   00bd = bytes, 00bf = 1     or 00bb = 1

* Order matters: the ARM must wait for `0080` = 0 before it looks at `00bf`, as 00933798 does.
* On an error `00bf` stays 0. md_app replaces the frame with silence (000026e8).
* md_app waits up to 500 ms (0092edb4), then reloads the program. The DSP has no time-outs of its own.
* The decoder lags by one frame. It accepts a frame only when the header of the next one is already there (section 7), so 0092c278
  sends two frames with the first command, one with each later command, and repeats the last frame at the end.
* Input moves in 16-bit words. md_app pads an odd length with ff and then skips the first byte of the next frame. That works because
  every ADTS frame starts with ff. Padding without dropping that byte makes the following frames fail **[run]**.

## 7. Input

    SDRAM  --DMA-->  image buffer 8000  --memcpy-->  FIFO 0530 (1424 words)  -->  bit reader 66e0

* **Refill** (4c63): when more than 256 words are free, reads as much as fits, up to the end of the data. The ring start and end allow
  wrap-around (5314).
* **Byte order**: port 9 = 0x20 is BSWR, "byte swap on SDRAM read" **[TI]**, so byte-ordered stream data arrives with the first byte in
  bits 15-8. The write direction has its own bit, which stays 0, so PCM is written unswapped.
* **FIFO** (54f0, 5439) **[run]**: two linked nodes over a linear buffer. After each read the remaining data is moved down with memmove, so
  the decoder always sees contiguous words.
* **Bit reader** (66e0): 32-bit register, up to 16 bits per call. Read-ahead bits stay valid between frames, so the stream must be
  continuous until the next reset. It does not check for the end of the data.

Image buffer ports, names **[TI]**:

| port | name | use here |
|---|---|---|
| 0, 1 | IBDDA_HI, IBDDA_LO | SDRAM word offset |
| 2 / 4 | IBDDO / BUF_LOFST | line pitch in SDRAM / in the buffer |
| 3 | BUF_ADDR | offset in the image buffer |
| 5, 6 | DMA_XNUM, DMA_YNUM | words per line, lines (1) |
| 7 | DMA_CTRL | 3 = SDRAM to buffer, 2 = buffer to SDRAM |
| 8 | BUF_CTRL | bits 1:0 = 3 gives buffer A to the DMA, 0 to the DSP |
| 9 | IMG_MODE | 0x20 |
| ffff | CCAI | bit 0 pulses the ARM interrupt; md_app does not handle it |

### Framing

* Until an ADIF header has been read, every call checks whether the next two words are `AD` `IF`; anything else is treated as ADTS (58c6).
* **ADTS** (607b) **[run]**: searches byte by byte for the 15 bits 7ffc, that is sync fff, ID 1, layer 0. Then it jumps ahead by the frame
  length and compares the next header. Both must agree in everything except protection_absent, private, original and home, and in the
  number of raw data blocks. At least 8 words must follow the start of the next header.
* **ADIF** (5da6) **[run]**: header and program config elements are parsed, then raw data blocks follow without sync words. md_app does not
  use it.
* The profile field is stored (3817) but never tested. The channel configuration field is ignored; the elements decide.
* A CRC is read and not checked **[run]**. The block position table that the standard puts before the CRC in multi-block frames is not
  parsed (6dce), so CRC together with several blocks fails.
* Several raw data blocks per ADTS frame decode correctly in consecutive calls **[run, two blocks]**, but command 10 clears the counters
  (4b64), so with this mailbox protocol only the first block of a frame is used.

## 8. Decoder

    aac_decode_frame 58a7
      aac_sync_adts 607b                             find the frame
      aac_decode_block 619e
        aac_get_raw_data_block 6db9                  element loop
          aac_get_adts_header 5e1b
          aac_get_channel_element 6c95               SCE, CPE
            aac_get_ics_info 7392, aac_get_ms_mask 72c3
            aac_get_ics 6876
              aac_get_section_data 734c, aac_get_scale_factors 693e
              aac_get_pulse_data 6806, aac_get_tns_data 6764
              aac_get_spectral_data 699f             -> aac_huff_decode 6a75
          aac_skip_data_stream 6d5c, aac_skip_fill 6d8a, aac_get_prog_config 5e80
        aac_apply_ms_to_intensity 6ef8, aac_intensity_stereo 6acb
        aac_inverse_quantise 6b83, aac_apply_scale_factors 6e47
        aac_ms_stereo 6bf0
        aac_align_bands 6bb2, aac_deinterleave 60d2
        aac_apply_tns 6f36
        aac_filterbank 64f6                          -> aac_imdct 645f, aac_window_overlap 7167

### Supported and missing tools

All rows **[run]** unless noted.

| tool | status |
|---|---|
| long, start, eight-short and stop windows, grouping | yes |
| sine and KBD windows, shape change between frames | yes |
| section data, scale factors, codebooks 1-11 with escape values | yes. The code words themselves are in ROM and could not be checked |
| pulse data | yes; in short blocks it rejects the frame (690a, read only) |
| M/S stereo, intensity stereo including phase inversion by the M/S mask | yes |
| TNS | yes, order limited to 12 (long) and 7 (short); one fault, section 11 |
| data stream, fill and program config elements | skipped; the program config element supplies profile and sampling rate |
| SBR (HE-AAC) | data in fill elements is skipped, so only the lower band is heard. *Inferred* |
| PNS (noise, codebook 13) | not implemented: treated as an ordinary codebook with an undefined ROM pointer |
| Main profile prediction (predictor_data_present) | rejects the frame |
| SSR gain control | rejects the frame |
| coupling channel (2) and LFE (3) elements | reject the frame |

### Arithmetic

* **Inverse quantiser** (756f, 764c): x^(4/3) as mantissa and exponent. Table below 128, above that the cube root by a cubic start value
  and 3 correction steps. Relative error below 2e-9 with ideal tables **[run]**.
* **Scale factors** (6e47): gain 2^((sf - 100) / 4). Each band gets one exponent (block floating point). A scale factor of 0 zeroes the band;
  this is also how bands without a codebook are cleared **[run]**.
* **Intensity** (6acb): right scale factor = left - position, right spectrum = left (codebook 15) or -left (14) **[run]**.
* **TNS** (70b8, 704a): coefficients from table 3844 = sin() in Q29, filter coefficients in Q26, all-pole filter on 32-bit data **[run]**.
* **IMDCT** (645f): pre-twiddle, bit reversal, inverse FFT of 512 or 64 points, post-twiddle, all in 32 bits **[run]**.
* **Windows** (64b7, 64d0): stored as compressed difference tables and expanded to 2800 for every frame. The KBD windows are in this
  program (4432 long, alpha 4; 44bc short, alpha 6) and match the standard's formula to 4e-9 **[run]**. The sine windows are in ROM.
* **Overlap** (6649-66a4): only 512 values per channel are saved, before windowing and rounded to 16 bits. The other half follows from
  symmetry. The saved half is windowed in the next frame with the older window shape, as the standard requires.

### Buffers

Three 1024-long buffers rotate: 2000, 2800 and the output frame of the pipe (1000 or 1800). Quantised values start in the upper half
of a channel's buffer and are expanded in place. The filter bank needs 2800-2fff for windows and twiddles, so the de-interleaving step
moves both channels out of it first.

### Data structures

Window info, 139 words (3a5f, 3aea):

| word | content |
|---|---|
| 0 | 1 = long block, 0 = eight short |
| 1, 2 | window sequence, window shape |
| 4 | windows (1 or 8) |
| 5, 6 | max_sfb, bands available at this rate |
| 7 | address of the band table (ROM) |
| 8, 9-16 | number of groups, end window of each group |
| 17-136 | last coefficient of each band, group by group |
| 137, 138 | total bands, total coefficients |

Channel data, 242 words (3b75, 3c67): 0 window info address; 1-120 codebook per band; 121-240 scale factor, later exponent, per band;
241 address of the quantised values.

TNS data, 105 words (398d, 39f6): 0-39 filters, 5 words each {resolution, end band, start band, order, direction}; 40-47 filters per window;
48-103 coefficients; 104 present flag.

Channel table (3816): 0 channels, 1 profile, 2 sampling rate index, then 6 words per channel {present, pair, 0, left, partner, window info
index}.

Program config element (3802): 0 profile, 1 sampling rate index, 2-7 counts of front, side, back, LFE, data and coupling elements, 8/9 mono
mixdown, 11/12 stereo mixdown, 14-16 matrix mixdown.

Decoder object (38e2): 0 method table, 1 parent, 2 and 3 work buffers, 4 average words per frame, 5 frames counted, 6-7 words counted, 8 bits
of the last frame.

Status (0510): 1 samples per channel (1024), 2 skip distance in words (bit rate / 96 + 1), 3 valid, 4-5 bit rate, 6-7 sampling rate,
8 channels, 9 bits of the last frame. The ADTS bit rate is an average over about 2000 words, rounded to the nearest entry of table 44d4.

### Errors inside the decoder

Fatal conditions call aac_abort_frame (60c9), a longjmp back to aac_decode_frame, which returns -1: wrong sync or layer, more than 2 channels,
unsupported elements or tools, max_sfb too large, sections that do not add up, no matching next header. The decoder alone recovers with the
next frame **[run]**; app_decode_frame (47e4) additionally resets it and empties the FIFO, so the frame after an error starts from silence.

## 9. Output

The decoder's 32-bit result has 14 fraction bits and the upper word is kept, so each sample is the PCM value divided by 4 **[run]**. The PCM
thread (4e65) then:

1. multiplies by 4 with saturation (5065),
2. resamples to 44100 Hz (5383): linear interpolation, position in 1/16384 sample,
3. writes interleaved stereo from 8000 to SDRAM, if it still fits in the PCM buffer.

**Consequences.** At 44.1 kHz the two low bits of every sample are 0, except on clipped peaks **[run]**. The resampler starts at phase 0 in every frame, so the ideal rates
would leave a jump of 0.16 (48 kHz) or 0.53 (32 kHz) input samples at each frame boundary. The program therefore uses 48044 Hz for 48000 and
32028 Hz for 32000 (4e8b-4e9c), which gives an almost whole number of output samples per frame. The jump shrinks to 0.05 and 0.02; in
return these tracks play 0.085 % fast (calculated).

| input rate | samples per frame | bytes | result **[run]** |
|---|---|---|---|
| 44100 | 1024 | 4096 | samples copied |
| 48000 | 940 | 3760 | |
| 32000 | 1410 | 5640 | |
| 24000 | 1882 | 7528 | |
| 22050 | 2048 | 8192 | largest frame that fits |
| 16000 and lower | 2823 and more | 8192 | cut after 2048 samples |
| 88200 | 1993 | | wrong pitch: the rate is truncated to 16 bits (22664) |

The ARM's table of samples per frame (md_app 00134194) holds 1024, 940 and 1410, exactly these numbers. The two MP3 programs on
MD do the same with 48020 and 32034 Hz for their 576-sample blocks (md_dsp_mp3 1fc5, 1fca; md_dsp_mp3b 1f6f, 1f74).

## 10. Link to SC

The same program sends finished audio to the SC chip through McBSP1. This does not depend on decoding: the ARM hands over a sector from its own
ring whenever the ready flag is 0.

* **ARM side**: copies 1176 words (588 stereo samples, one CD sector) to 3287 and 4 header words to 0120, then sets 3286 = 1 (md_app 000026a0).
* **Packets**: 17 words, number + 16 data words. ffff = empty, 1 = header (4 words used), 2-75 = data. One sector takes 75 packets; the last one
  carries 8 extra words **[run]**.
* **Flow control**: the first data word of SC's packets is its number of free buffers. A sector starts only when that is above 1 **[run]**.
* **Serial port** (1000, 5152): SPCR1 2021, SPCR2 03e1, RCR/XCR 1040/0040, PCR 0003: 17 words of 16 bits per frame, clock and frame sync from SC.
  DMA channels 4 and 5 run circular buffers of 2 x 17 words (7f40, 7f00).

## 11. Faults and limits

| where | what |
|---|---|
| 67c5 / 6f8f | **TNS filter of order 0.** The parser stores it in 6 words, the filter routine steps by 5. Any filter after it is used with shifted parameters or lost **[run]**. An encoder that skips the top bands with an empty first filter would trigger it |
| 479a | **More than one spare frame.** While 1024 or more words are buffered, the decoder ignores the one-frame budget. The extra PCM no longer fits in the buffer and is lost. Seen when three 1300-byte frames were sent with one command **[run]**. md_app never leaves more than one frame waiting, and with its feeding frames of the same size decode without loss **[run]** |
| 4eea | A frame that does not fit in the PCM buffer is dropped, but `00bf` still reports success with 0 bytes **[run]** |
| 4846, 5020 | The status block's time is wrong (division by a bit rate of 0 during the first 2000 words) and its peak levels are always 0. md_app reads neither |
| 4ed6 | Below 22.05 kHz the output is cut; the resampler also writes past image buffer A |
| 5264, 52cf, 10a1 | Endless waits for the DMA and for SC's clock. Only the ARM's 500 ms time-out helps |
| 66e0 | No end-of-data check; damaged frames can read old FIFO contents before they are rejected |

### Dormant code

Two rate converters, two 5-band equalisers and two volume controls are initialised but never process audio (methods 7aa9, 789e, 7742). The volume
index is still updated for every frame. Also unused: TI's codec output (5094, 4d4d), peak meter (5020), fast forward (0505), constants of a
50/15 us CD de-emphasis filter (3720).

## 12. What is missing from the firmware: the DSP's ROM

PMST = 7fa8 maps the chip's 16K-word mask ROM to c000-ffff in program and data space (size and mapping from the DSC24 manual **[TI]**). The program depends on it for the DSP/BIOS kernel and for
these tables. Contents marked **[run]** were rebuilt from their definition and give correct results with the original code.

| address | content |
|---|---|
| c004, c03c | cube root: correction slopes 65536/(3 y^2), cubic start polynomial **[run]** |
| c040, c0c0 | exponent and Q31 mantissa of x^(4/3) for x < 128 **[run]** |
| c1c0, c1d0, c1e0 | 4e/3 split into integer and twelfths, 2^(-n/12) **[run]** |
| d527-d533 | addresses of the descriptors of codebooks 1-11 and the scale factor codebook |
| dda2 | per sampling rate: rate, number of bands and band tables for long and short blocks |
| df94 | TNS band limits per sampling rate |
| dfd4, e0e4 | sine windows, compressed **[run]** |
| e170 | cos(2 pi (n + 1) / 512), FFT twiddles **[run]** |
| e2fc, e38c, e41c, e468 | cos and sin of 2 pi (n + 1/8) / 2048 and / 256 **[run]** |
| e4b4-e7ef | filters of the unused rate converter |

The code words, band tables and TNS limits are defined in ISO/IEC 13818-7, but the ROM's own copies could not be seen. Codebook format (6a75,
72f2) **[run]**: the run of leading zeros or ones selects an entry; its first word gives the number of further bits (bits 9-4), its second word the table to
index with them. Bits 2-0 of the final word are the number of bits to give back, the rest holds the values.

BIOS entry points used (roles from their use): f695 SWI_post, f716/f71c HWI_disable/enable, f748 PIP_alloc, f752 PIP_put, f75f PIP_get, f769 PIP_free,
f1f9 version, f2b0 pipe start-up, f512 SWI enable, f20c idle loop.

## 13. Memory map

| DSP address | content |
|---|---|
| 0080-00ff | mailbox |
| 0100-010a | PCM ring variables of md_app, not touched by this program |
| 0110-0123 | link descriptor (0110-0115), frame header (0120-0123) |
| 0500-051a | decode thread, status |
| 051c-0abf | FIFO nodes and data |
| 0ac0-0c73 | equaliser and rate converter objects, unused |
| 0c74-0f43 | stack, 720 words |
| 1000-1fff | two decoder output frames (start-up code before the first frame) |
| 2000-2fff | work buffers, windows, twiddles |
| 3200-38ff | threads, link (frame buffer 3287-371e), bit reader, headers, player state |
| 390e-4192 | decoder state, overlap 3d59-4158 |
| 4193-46ff | FIFO parameters, DSP/BIOS and library data, constants 4292-45eb |
| 4700-7e58 | code |
| 7f00-7f61, 7f80-7fff | link packets, vectors |
| 8000-8fff | image buffer A |
| c000-ffff | ROM |

### Load

Instructions counted in the interpreter **[run]**: about 270,000 for a mono frame and 500,000 for a stereo frame, plus 58,000-78,000 for gain and
resampling. At 48 kHz stereo that is about 26 million instructions per second. Cycles are higher. TI quotes 99 MHz for its DSC25 board **[TI]**; the
clock used here is set by the ARM.

## 14. Changing or replacing the program

What `md_app` and SC rely on:

* The loader (md_app 00933398) skips sections outside 0080-7fff. Start address is the reset vector at 7f80.
* Clear `0080` only after `00bb`, `00bc`, `00bd` and `00bf` are 0 (this program clears it last). Then set `00bd` before `00bf`.
* Write exactly 4 bytes x the value in md_app table 00134194 per frame. The ARM takes that many samples from the buffer whatever `00bd` says, and uses
  the same table for its sector arithmetic (0092d95c).
* `0110`-`0112` must point to a ready flag, a 1176-word buffer and 4 header words, and the link must run at all times.
* Expect two frames with the first command and one with each later one, with the padding described in section 6.
* Finish well within 500 ms, or the ARM reloads the program.

**MPEG-4 ADTS.** The ID bit is tested only by two comparisons with 7ffc, at 6010 and 6030. With both values (words 6011 and 6031) changed to 7ff8 the decoder
accepts ID = 0 streams, and no longer ID = 1 **[run]**. Such streams may use PNS, which this decoder does not implement.

## 15. How this was checked

The interpreter executes the instruction words from the firmware; only ROM code (pipes, SWI_post) and the DMA were replaced by stubs. Scripts and
test streams are in the scratch folder `work/dsp_aac`.

* End to end: synthetic ADTS streams (mono, M/S with intensity, all window sequences, two blocks per frame, ADIF) against a floating-point
  decoder written from the standard: difference at most 1.5 steps of the 14-bit output.
* Player layer: commands sent through the mailbox as md_app does (two frames, then one per command, odd lengths padded), PCM compared in the
  simulated SDRAM.
* The Huffman codebooks were stand-ins, because the real ones are in ROM. Real AAC files were not decoded.

## 16. Open questions

1. **ROM contents.** The codebooks, band tables and rate table are assumed to follow the standard. They could be read on a real unit by a small DSP
   program that copies c000-ffff into RAM, where the ARM can see it.
2. **Which rates the ROM table covers.** The index has 16 values; entries above 48 kHz and unused indices are unknown.
3. **Codebook 13 (PNS) and 12.** What the ROM pointers at d533 and d534 do to such a stream is unknown; expect noise or a rejected frame.
4. **Port 9 on the DSC25.** The byte swap bit is documented for the DSC24 only. It fits: the MP3 program sets port 9 to 0 while it reads raw PCM
   and back to 0x20 afterwards (md_dsp_mp3 1b0b-1b1f).
5. **Audible effect of the fault at 67c5.** It depends on whether the encoders used for SD-Audio produce empty TNS filters.
6. **Command word 0090**, stored but unused: *inferred* a frame count, replaced by the constant 1 at 4bbe.
