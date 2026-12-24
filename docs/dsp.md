# DSP programs

Each DSC25 chip contains a TMS320C54x DSP beside its ARM processor. The ARM loads a program into the DSP's memory and exchanges commands with it through a mailbox. The two update files contain six such
programs.

**[run]** marks results from running the original programs in a [C54x emulator](../analysis/emulators/c54emu.py). The rest was read from the code. This page is a summary; names and comments for
the individual functions are in [`analysis/symbols/`](../analysis/symbols).

| Program | Used for | Loaded when |
|---|---|---|
| `md_dsp_mp3` | passing on audio from CD, and silence | MD's normal state (mode 0). It contains the MP3 decoder too, but does not use it there |
| `md_dsp_mp3b` | decoding MP3 | an MP3 track is opened (mode 1) |
| `md_dsp_aac` | decoding AAC from SD-Audio | an AAC track is opened (mode 2) |
| `md_dsp_alt` | receiving sample pads from SC while they are saved to a card | saving starts |
| `sc_dsp_fx` | playback, scratching, key lock, pads, effects | SC's normal state |
| `sc_dsp_mp3` | sending sample pads to MD | saving starts |

`md_dsp_mp3`, `md_dsp_mp3b` and `sc_dsp_mp3` are three builds of the same program, based on [TI's published MP3 player](https://www.ti.com/lit/an/spra779/spra779.pdf) for this chip. `md_dsp_alt` is an
early version (May 2003) of the playback program with everything in it; only its receiver is used.

## Mailbox and memory

* The DSP's memory appears in the ARM's address space: ARM address = `0x40000` + 2 x DSP address. The mailbox starts at DSP address `0x80`, ARM `0x40100`.
* The DSP reaches SDRAM only through a block transfer unit, addressed in 16-bit words counted from ARM address `0x00900000`.
* Audio travels between the two DSPs in blocks of 1,176 words (588 stereo samples, 1/75 s) over a serial link of their own.
* A new program is loaded by resetting the DSP, copying its sections and starting it. Memory outside the sections keeps its contents.

## MP3 decoder

See [MP3 playback](mp3-playback.md#the-decoder): it decodes all MPEG-1 bit rates up to 320 kbps correctly, needs 43 to 55 % of the DSP's time on average, and has one start-up quirk.

## AAC decoder

`md_dsp_aac` decodes MPEG-2 AAC Low Complexity in ADTS frames, mono or stereo, and converts to 44.1 kHz. Frames marked as MPEG-4 are not recognised. **[run]** Decryption happens before, on the ARM side; this program
sees plain AAC frames.

## Playback program of SC

`sc_dsp_fx` does everything between SC's memory and the converter, one sample at a time:

```mermaid
flowchart LR
  RAM["20 s of audio<br/>in SDRAM"] --> V["varispeed<br/>or key lock"] --> G["gain that follows<br/>the platter speed"] --> F["input filter"] --> S["vinyl simulator"] --> E["dynamic effect"]
  E --> R["pad recording"]
  E --> P["sample pads<br/>are added"] --> O["output"]
```

| Topic | How it works **[run]** |
|---|---|
| Speed | a signed number, 2,048 = normal speed. Reverse is a negative speed; scratching is nothing special |
| Interpolation | 6 taps, windowed sinc, 256 positions per sample. Above 1.5 times normal speed aliasing is no longer suppressed |
| Gain | silent below 5 % of normal speed, full from 49.5 %, like a turntable |
| Key lock | plays pieces of 50 to 200 ms at normal speed and cross-fades between them |
| Loops | every pass is 16 to 23 samples (up to 0.5 ms) longer than the loop |
| Pads | always at normal speed. A pad records the sound *with* simulator and effect, and plays back without them |
| Overload | samples that come too late are extrapolated |

### Vinyl simulator

All types share a filter that reproduces what happens when a record runs at the wrong speed but the RIAA equaliser of the phono input stays the same. Each type adds a fixed filter:

| Type | Name | Character |
|---|---|---|
| 1 | SL1200 | only the speed-dependent part |
| 2 | MAKE UP | more bass and treble |
| 3 | WIDE RANGE | slightly less bass, peak at 16 kHz |
| 4 | VIVID | less bass and treble, peak at 17 kHz |
| 5 | LOW RANGE | low-pass, about 200 Hz |
| 6 | HIGH RANGE | high-pass at 4.2 kHz |
| 7 | OLD RADIO | 445 to 2,340 Hz |
| 8 | TELEPHONE | narrow peak at 920 Hz |

### Dynamic effects

One stage with an amplitude modulator, a resonant low-pass and a gain for each channel. SC's ARM recalculates its settings from the platter speed every 12 ms:

| Type | Name | What the platter changes |
|---|---|---|
| 1 | ONE WAY | sound only in the playing direction |
| 2 | TT DIST | modulation from 21 to 65 Hz, starting above normal speed |
| 3 | TT WAH | corner of the resonant low-pass, 78 Hz to open |
| 4 | AIR HAMMER | speed of a strong on-off modulation, up to 43 Hz |
| 5 | TT PAN | balance |
| 6 | AUTO PAN | speed of the panning |
| 7 | CRUSH RING | modulation up to 1.5 kHz |
| 8 | RING STORM | depth of a modulation that sweeps between 345 Hz and 2.8 kHz |

There is no reverb, delay or distortion curve in the program; "distortion" and "crush" are amplitude modulation.

## How sure this is

The MP3 results were compared with ffmpeg. The other programs were analysed and partly run in an emulator, but the notes on them have not yet been checked by a second person or tool, and nothing was measured on a real unit.
The constant tables in the DSP's mask ROM are not in the update files; the ones for MP3 were rebuilt from the standard.
