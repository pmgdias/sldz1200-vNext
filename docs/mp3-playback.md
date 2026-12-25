# MP3 playback

How the player reads and decodes MP3, where the 192 kbps limit comes from, and what the decoder can do beyond it. The changes based on this page are
described in [Changing the firmware](modifying.md).

**[run]** marks results from running the original programs in emulators, **[code]** what was read from the decompiled code. Addresses are in
`md_app` unless noted.

## In short

| Question | Answer |
|---|---|
| Where is the limit? | A check in the MD application, not in the decoder. It refuses a track when more than 8 of its first 16 frames are above 192 kbps. **[run]** |
| Are later frames checked? | No. A variable-bit-rate file that starts low gets past the check. **[run]** |
| Are the buffers big enough for 320 kbps? | On the ARM side, yes. The longest 320 kbps frame is 1,441 bytes; the frame buffer holds 2,044. **[run]** |
| Can the DSP decode 320 kbps correctly? | Yes, except at 32 kHz. The output equals that of ffmpeg. **[run]** |
| Is it fast enough? | Probably: about 55 % of real time on average, 63 % at most. **[run]** A first measurement on the real chip gave [13.5 ms per frame, 20 at most](modifying.md#what-is-known-from-the-real-unit), which is 52 and 77 % at 44.1 kHz. A song of 320 kbps was delivered at 1.36 times real time, 1.34 at the lowest: enough for +16 % |
| Can it play MP3 files from an SD card? | The original cannot: MP3 is read only from disc, and the card only plays the copy-protected SD-Audio format. **[code]** [New code](modifying.md) can. **[run]** |

## The bit-rate check

`0092f75c` takes a frame header and returns the frame length. It also sets a flag when the bit rate is above 192,000. Its table at `00132c68`
covers all MPEG-1 layer III rates up to 320 kbps, and the lengths it returns are right for all of them. **[run]**

Two nearly identical functions act on the flag:

| Function | Used for | What it does |
|---|---|---|
| `0092dc2c` | MP3 discs | counts flagged frames among frames 0-15; at the ninth, sets error `0x20` and the track length to 0 |
| `0092b7ec` | MP3 inside SD-Audio | the same with its own counters |

| Track | Result **[run]** |
|---|---|
| every frame above 192 kbps | refused at the ninth frame |
| 9 of the first 16 frames above | refused |
| 8 of the first 16 frames above | plays |
| first 16 frames low, everything after above | plays |

SD-Audio has one more check when a track is opened (`00907068`): the bit rate in the track information must be between 32 and 192, or marked as
variable.

Another limit is easy to miss: `0092f8b0` accepts only **MPEG-1 layer III**, that is 32, 44.1 and 48 kHz. The low sampling rates of MPEG-2
(16, 22.05 and 24 kHz) are refused although the DSP has tables for them. **[code]**

### Changing the limit

The limit is built by two instructions in `0092f75c`, and both checks above depend on it:

| Address | File offset in `DZ12MD.DAT` | Original | For 320 kbps |
|---|---|---|---|
| `0092f7c4` | `0x66FE4` | `E28EEBBB` (`ADD LR,LR,#0x2EC00`) | `E28EEA4E` (`ADD LR,LR,#0x4E000`) |

The instruction before it loads `0x200`, so the limit becomes `0x4E200` = 320,000. In the file the word is stored low byte first:
`BB EB 8E E2` becomes `4E EA 8E E2`.

With this change no rate is flagged any more, and a 320 kbps disc that the original refuses plays to the end. **[run]** `mod/build.py --only-bitrate` makes this change and
adds the version on the display. The same instruction is changed in the full version 1.0, which runs on a real turntable. [`emu_bitrate.py`](../analysis/scripts/emu_bitrate.py) reproduces the measurements for the original code.

## How an MP3 disc is played

SC asks MD for audio in units of 588 samples (one CD frame, 1/75 second), also for MP3. MD works out which MP3 frames cover the request, decodes them
one at a time on its DSP and sends the result to SC. **[code]**

| Step | Function | Notes |
|---|---|---|
| Convert the request to MP3 frame numbers | `0092f640` | every MP3 frame yields 1152, 1058 or 1586 samples for 44.1, 48 and 32 kHz, because the DSP converts to 44.1 kHz |
| Decode loop | `0092dc94` | walks the frame headers, reads frames, handles the bit reservoir |
| Remember where frames start | `0092fa74` | table of file offsets, so that later seeks are fast |
| Give one frame to the DSP | `0092f1c4` | copies it to `00c53794` (2,048 bytes) and issues the decode command |
| Wait for the DSP | `0092edb4` | gives up after 500 ms and restarts the DSP. The player is then stuck until a track is opened again **[run]** |

After a seek the loop first collects data from the frames before the target, because an MP3 frame may use data from earlier frames. It packs the last 512 bytes of
them into a silent frame and gives that to the decoder, which is enough at any bit rate.

A jump far into a file that has not been played yet is slow on a disc: the player reads the header of every frame on the way. **[run]**

The first two frames after the start of a track must be good, and there is no recovery from a damaged frame: the track ends there with an error. **[run]**

| Buffer | Address | Size |
|---|---|---|
| current frame | `00c55fac` | 2,044 bytes |
| tail of the previous frame | `00c567a8` | 512 bytes |
| DSP input | `00c53794` | 2,048 bytes |
| DSP output (PCM) | `00c53f94` | 8,192 bytes |

The DSP side of the hand-over is based on TI's published MP3 player for this chip: command block at DSP address `0x80`, command id `0x0510` for MP3 and
`0x0530` for AAC. See [DSP programs](dsp.md).

### The decoder

MD's MP3 program for discs, `md_dsp_mp3b`, was run in a [C54x emulator](../analysis/emulators/dsp_mp3.py) and fed exactly as the ARM program does it. **[run]**

| File | Output compared with ffmpeg | Load of the DSP, average / highest |
|---|---|---|
| 128 kbps, 44.1 kHz | equal | 43 % / 50 % |
| 192 kbps, 44.1 kHz | equal | 46 % / 56 % |
| 256 kbps, 44.1 kHz | equal | 51 % / 60 % |
| 320 kbps, 44.1 kHz | equal | 55 % / 63 % |
| 192 to 320 kbps, 48 kHz; 192 and 256 kbps, 32 kHz | equal apart from the conversion to 44.1 kHz | 38 to 53 % |
| 320 kbps, 32 kHz | **noise** | |

The load is given in percent of real time at 94.5 MHz. The clock cycles come from TI's instruction tables and assume memory without wait states. As a check: for 96 kbps the emulator gives a highest load of 45.3 MHz, and
[TI measured](https://www.ti.com/lit/an/spra779/spra779.pdf) 45.7 MHz for its own player on this chip.

With the additional frames at the beginning of every request, 320 kbps music is delivered at about 1.4 to 1.5 times real time. SC needs 1.16 times at the highest tempo (+16 % for compressed audio).

What else the emulator showed: **[run]**

* The decoder works one frame behind: it decodes a frame only when it sees the header of the next one. The sound is therefore 26 ms late, at every position alike.
* Its input buffer holds 2,848 bytes. Two frames and up to 511 bytes of older data must fit. 320 kbps at 32 kHz has frames of 1,440 bytes and does not.
* Files with 48 and 32 kHz play 0.04 % and 0.1 % too fast, because the converter rounds the number of samples per frame down.

#### A start-up quirk of the decoder

The decoder uses its flag "MPEG-1: two granules per frame" (DSP address `0x6289`) before it sets it for the first time, and neither a reset nor loading the program clears it. If the memory happens to contain 0 there after
power-on, files above 128 kbps lose frames until something else repairs the flag. **[run]** Any other value is harmless, and after the first good frame the flag stays right.

#### Silence at 320 kbps

A frame of constant bit rate has the same size whether there is music in it or not. In digital silence at 320 kbps, about 1,000 bytes of a frame are filler. The decoder loses count when a frame contains much more than its music needs,
and then skips every second frame. If the music starts on a skipped frame, it plays garbage until the next request. **[run]** On the real unit, some songs of 320 kbps that begin with silence started garbled with version 1.0, and no longer do with version 1.1.

The modified firmware therefore takes the filler out before the decoder gets the frame (`vn_cdmp3_dsp_feed` in [`mp3file.c`](../mod/src/mp3file.c)):

* Only frames of more than 900 bytes are looked at. Smaller ones never had the problem; 835 bytes (256 kbps at 44.1 kHz) are fine.
* The frame gets the lowest bit rate with room for its own data and for its last 511 bytes, which may already belong to the next frame.
* Frames with a checksum stay as they are, because the checksum covers the header.
* The position in the file and the playing time do not change.

This works for discs and for the card. It is not part of the version with the bit-rate change only (`--only-bitrate`), which adds no code of this kind.

## MP3 files from the SD card

The disc player gets all its data through five functions. **[code]**

| Function | Purpose |
|---|---|
| `009265e0` | open a track: looks up its first sector and length |
| `00926308` | seek to a byte position |
| `009261e0` | current position |
| `009263e4` | read *n* bytes, waiting for the disc if necessary |
| `0092636c` | last 128 bytes of the file, for the ID3 tag |

With these replaced, the player works unchanged for files from a card. **[run]** Everything else that is needed is described in [Changing the firmware](modifying.md#plain-mp3-files).

SD-Audio tracks are encrypted and tied to the card. This page is about plain MP3 files and does not cover them.

## Open questions

* Where the time goes on the real chip. At 320 kbps about 18 ms pass per frame, and the decoder needs about 13.5 of them ([measurements](modifying.md#what-is-known-from-the-real-unit)).
* The speed at lower bit rates.
