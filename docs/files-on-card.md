# Files the unit writes to a card

Formats of the sample-pad and panel files. SC creates and checks all contents; MD only stores them. The layouts were compared between the code that writes and the code that reads them, and tried in an
emulator where marked **[run]**. All numbers are stored low byte first; offsets are hexadecimal.

Folder: `\PRIVATE\MEIGROUP\AVCN\DZ1200\` in the first partition.

| File | Contents | Size in bytes |
|---|---|---|
| `NNNxxxxx.SPD` | sample-pad set number NNN (001-999) with a label of five characters | 48 |
| `NNNSPAD1.SWV` to `NNNSPAD4.SWV` | the sound of the four pads of set NNN, a WAV file | 44 or 56 + audio |
| `DZOWNPNL.PNL` | panel data for the music on this card | 224 |
| `xxxxxxxx.PNL` | panel data for a disc; the name is the disc's identity number, 8 hexadecimal digits | 224 |
| `TEST.TET` | written and deleted by the service test "SD SAVE/LOAD" | 1,024 |

* Names have the old 8.3 form. When you rename a set on a PC, keep all five label characters and fill up with `_`: a shorter name makes the set unreadable. **[run]**
* None of the files contains a firmware version.

## Sample-pad set: `.SPD`

| Offset | Type | Meaning |
|---|---|---|
| 00 | 16 bytes | text `DZ1200 SPAD DATA` |
| 10, 14, 18, 1C | 4 x 32 bit, signed | level of pads 1 to 4 in dB, -24 to 24 |
| 20, 24, 28, 2C | 4 x 32 bit | pads 1 to 4: 0 = one shot and replay, 1 = one shot and stop, 2 = loop |

## Pad sound: `.SWV`

A WAV file with 16 bits, stereo, 44.1 kHz, in one of exactly two layouts:

| Offset | From other programs | Recorded on the unit |
|---|---|---|
| 00 | `RIFF`, size, `WAVE`, `fmt ` with 16 bytes | the same |
| 24 | `data`, size; audio from 2C | `1200`, size 4, value 1 |
| 30 | | `data`, size; audio from 38 |

**The size of the audio data must be divisible by 4.** The unit does not check this, and with another size, moving START in SAMPLE EDIT and then pressing MEMORY freezes it until it is switched off. **[run]**

Any other chunk before `data` is refused. The four pads of a set share 5,644,800 bytes (32 seconds), and each one takes up whole seconds.

So a plain WAV file made on a PC should load as a pad if it has the right name and an `.SPD` file with the same number exists. This was read from the code and has not been tried.

## Panel data: `.PNL`

| Offset | Type | Meaning |
|---|---|---|
| 00 | 16 bytes | text `DZ1200 PANELINFO` |
| 10 | 32 bit | low half: sum of the bytes 14 to DF. High half: 1 = the sum is present. With 0 it is not checked |
| 14 | 32 bit | medium: 0 audio CD, 1 SD card, 2 MP3 disc |
| 18 | 32 bit | identity number of the medium; for a card, number of tracks x 400000 + total time in seconds |
| 1C-1F | 4 bytes | auto cue, auto cue level (0-7), instant change, vinyl simulator on |
| 20-22 | 3 bytes | simulator type, dynamic effect on, effect type |
| 24, 2C | point | loop in, loop out |
| 34 + 8n | point | cue pads 1 to 4 |
| 54 + 8n | point | cue bank 1 to 10 |
| A4 + 4n | 32 bit | for MP3 discs: place in the file for each cue pad, cue bank entry and loop in; 0 = unknown |

A point consists of album (16 bit), track (16 bit) and position in 1/75 s (32 bit). The data are used only if the medium **and** its identity number match.

## Cue points of the modified firmware: `SLDZ1200\POINTS.DAT`

Only on cards above 2 GB, from version 1.1.005 on ([description](modifying.md#cue-points-for-each-song), [`storage.c`](../mod/src/storage.c)). Always 2,097,152 bytes: 2,048 buckets, each as two blocks of 512 bytes. The block with the higher number and the right checksum counts. Contents without a right checksum are left over from older files and mean nothing. **[run]**

| Offset | Type | Meaning |
|---|---|---|
| 00 | 4 bytes | text `DZPT` |
| 04 | 16 bit | version, 1 |
| 08 | 32 bit | number, one more with every change |
| 0C | 32 bit | bucket = first word of the key modulo 2,048 |
| 3C | 32 bit | CRC-32 of the block without this word |
| 40 + 40n | 64 bytes | song n (0 to 6), the one that was stored last comes first: key (2 x 32 bit), cue pads 1 to 4, beginning and end of the loop (32 bit each, in 1/75 s, FFFFFF = not set), 32 bytes for later |
