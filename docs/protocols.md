# Serial protocols

SC sits between the other two processors and has a serial link to each. Unless noted, addresses are in `sc_app` and the statements were read from
the code; **[run]** marks what was confirmed by running the original code in an emulator.

| Link | SC port | Other end | Speed | Format |
|---|---|---|---|---|
| Panel (UI) | UART0 `0x30300` | UI processor | 31,250 baud | MIDI-style messages |
| MD | UART1 `0x30380` | MD UART0 | 281,250 baud | packets of 7-bit groups |

Both speeds follow from the 54 MHz peripheral clock. Audio and large blocks of file data do not use these links: they travel between the two DSPs over
their own serial port, in blocks of 2,352 bytes (one CD frame).

## Panel link

Three-byte messages: a status byte, then two data bytes below `80`. This is the format and speed of MIDI, so a MIDI interface with suitable signal levels
should be able to listen in. The panel sends a message whenever a control changes.

### UI to SC

| Message | Meaning |
|---|---|
| `90 code 7F` / `90 code 00` | key pressed / released, or switch on / off |
| `80 code xx` | key released |
| `91 hi lo` | tempo slider in 0.01 %: (`hi` & 3F) x 100 + `lo`; bit 6 of `hi` set means faster |
| `E0 lo hi`, `E1 lo hi` | platter period, 14 bits, one status per direction; `3FFF` = stopped |
| `E2 lo hi` | platter speed, signed 14 bits; period = 768000 / speed |
| `E3 lo hi` | same as `E2`, sent once the [panel patch](#panel-patch) is active; handled directly in the interrupt (`000036f8`) |
| `90 27 nn` | version of the UI firmware |
| `90 2B nn` | result of the patch upload: `7F` = good, `01`-`03` = error |
| `90 26 7F` | end of a switch report |

SC limits the tempo to the selected range of 8, 16, 33 or 50 %.

### SC to UI

| Message | Meaning |
|---|---|
| `90 lamp 01` / `90 lamp 00` | lamp on / off |
| `90 26 7F` | report all switches and the tempo slider |
| `90 28 7F` / `00` | compressed audio (SD or MP3 disc) / CD audio |
| `90 29 7F` | CD PLAYER mode selected |
| `90 2A 7F` / `00` | force tempo RESET on / off (service test) |
| `90 21`, `90 22`, `90 25` | state of the CD EJECT key, the MODE switch, and probably the relay-play output |
| `90 2C 7F` | a patch upload follows |

The boot loader uses `7F` for "lamp on" where the application uses `01`.

### Key codes

The table at `002373a4` translates codes to the identifiers used inside SC (`1xxx` = key, `4xxx` = switch). The numbers are from the firmware **[run]**; the
control names were assigned from what each handler does, using the service and owner's manuals.

| Code | Id | Control | Code | Id | Control |
|---|---|---|---|---|---|
| 23 | 4011 | switch-test counter (service mode) | 45 / 46 | 1015 / 1014 | BANK - / + |
| 24 | 400A | CONTROL terminal: play / back to cue | 47 / 48 | 1019 / 1018 | TYPE - / + |
| 25 | 4008 | CONTROL terminal: start pulse | 49 | 4003 | PITCH LOCK |
| 30 | 1000 | CUE | 4A | 400E | tempo RANGE, value 0-3 |
| 31 | 1001 | PLAY/PAUSE | 4B | 4005 | tempo RESET |
| 32-35 | 1002-1005 | SAMPLE PADS 1-4 | 4C / 4D | 101D / 101E | LOOP IN / OUT |
| 36 | 1006 | MEMORY | 4E | 101F | EXIT/RELOOP |
| 37-3A | 1007-100A | CUE PADS 1-4 | 4F | 1025 | REMAIN/AUTO CUE |
| 3B | 100B | REALTIME REC | 50 / 53 | 1024 / 1023 | outer keys under the LCD |
| 3C | 100C | SAMPLE EDIT | 51 / 52 | 1022 / 1021 | inner keys under the LCD |
| 3D / 3E | 100E / 100D | TRIM - / + | 54 | 1020 | DISPLAY ANGLE/FUNCTION |
| 3F | 100F | INSTANT CHANGE | 55 | 4001 | PLAY SELECT CD/SD |
| 40 / 41 | 1011 / 1012 | LOAD / SAVE | 57 | 1026 | CD EJECT |
| 42 / 43 | 1017 / 1016 | DYNAMIC FX / VINYL SIM | 58 | 4000 | REVERSE/FORWARD lever |
| 44 | 1013 | S.PADS/PANEL | 59 | 4002 | FREE WHEEL |
| 5A | 1010 | EXECUTE | 5C | 4007 | SD lid |

### Lamp codes

From the table at `00237498`. These are different numbers from the key codes.

| Code | Lamp | Code | Lamp |
|---|---|---|---|
| 37 | CUE | 34, 3C | START, END (both = LEVEL) |
| 3F | PLAY/PAUSE | 33 | INSTANT CHANGE |
| 38 | PITCH LOCK | 3B, 43 | LOAD, SAVE |
| 31, 39, 41, 49 | RANGE 8, 16, 33, 50 % | 4B, 32 | S.PADS, PANEL |
| 4F, 50 | LOOP IN, OUT | 3A, 42 | DYNAMIC FX, VINYL SIM |
| 36, 3E, 46, 4E | SAMPLE PADS 1-4 | 30 | tempo RESET |
| 35, 3D, 45, 4D | CUE PADS 1-4 | | |

### Panel patch

The panel processor has its own program in ROM, which is not in the update files. When it reports version 25 or higher, SC sends it a patch at every start
(`00937ec0`):

```
90 2C 7F
F0 56 13  <4,944 bytes from flash 00236050>  <checksum, low byte, high byte>  F7
```

The checksum is the 16-bit sum of `56`, `13` and all patch bytes. The bytes are sent as they are, so this is not a valid MIDI message. An error report
from the panel triggers one more attempt.

The patch is M16C machine code for address `0x0C94` in the panel's RAM. It starts with 27 function pointers and an interrupt vector table; seven functions and
one interrupt are replaced, the rest still point into the ROM. The new code handles the platter speed, the tempo slider and the message
parser. It is gone after a power cycle. [`ui_patch.py`](../analysis/scripts/ui_patch.py) decompiles it.

A panel of version 25 that sends `E2` has lost the patch, because the patched code sends `E3`. SC then stops playback and restarts itself, which
uploads the patch again.

## MD link

### Packets

```
80 n                  up to 127 groups
90 n_low n_high       more than 127 groups
```

followed by *n* bytes that each carry 7 bits of the payload, taken as one long bit string, least significant bit first. *n* is 8 x length / 7, rounded up. The
longest payload is 2,048 bytes. This encoder gives the same bytes as the firmware for every length tried **[run]**:

```python
def packet(payload: bytes) -> bytes:
    n = (8 * len(payload) + 6) // 7
    bits = int.from_bytes(payload, "little")
    head = bytes([0x80, n]) if n < 128 else bytes([0x90, n & 0x7F, n >> 7])
    return head + bytes((bits >> 7 * i) & 0x7F for i in range(n))
```

There is no checksum and no sequence number. A lost byte is noticed only because the answer does not arrive in time.

### Commands

SC sends 13 bytes: a command code and three 32-bit arguments, low byte first. MD answers with the code, the first argument and a 32-bit result; a title comes as 32
bytes of text instead of the result. The first argument selects the track: bit 24 = SD (1) or CD (0), bits 12-23 album, bits 0-11 track, all counted from 0.

| Code | Meaning | Code | Meaning |
|---|---|---|---|
| 00 | media status: 0 ready, 1 being read, 2 none, 3 track being opened | 0A | track title |
| 01 | select this medium, stop the other | 0B | track length in CD frames; `FFFFFF` = unknown, 0 = ask again |
| 02 | stop; can also eject | 0C | identity number of the medium; for a card, bits 0-21 are the total time in seconds |
| 03 | media type: audio CD, MP3 disc, none; not asked for a card | 0D | open a track; optionally a position and its place in the file |
| 05 | send audio: first frame, number of frames | 0F | version, self-tests and other service functions |
| 07 | number of albums | 10 | file service for the SD card |
| 08 | album title; not used by SC. The [modified firmware](modifying.md#the-version-on-the-display) answers with its name | 11 | place in the MP3 file for a position, for disc cue points |
| 09 | number of tracks in an album | | |

An answer is awaited for 500 ms, plus one second if MD signals "busy" on a separate line. Callers try up to five times.

When a card is selected, SC asks in this order: 01, then 00 until the answer is 0, then 0C, 07, 0D, 09 for every album, 0B and 0A for the first track, and requests audio with 05. **[run]** From 0C until the length of the
first track is known, the display stands still.

A title that starts with the byte FF means "not known yet", and SC asks again. 00 means that there is none.

The original always sends 0 as the third argument of 0A and never looks at it in MD. The modified MD answers 1 and 2 with the artist and 3 and 4 with the title, first and second 32 characters each, and 5 with the beats per minute as text (`BPM:128`). See [Artist and title](modifying.md#artist-and-title). `10` to `13` in the lowest byte belong to the [measurement page](modifying.md#measurement-page): figures, begin again, decoder test, card test. The other three bytes are the position in the song, and the answer is 32 bytes of numbers, listed in [`measure.c`](../mod/src/measure.c).

### Requesting audio

* SC asks for 125 to 150 blocks when 650 or fewer are left ahead of the position, and never reads more than 800 ahead (10.7 seconds).
* All blocks of a request must arrive within 4 seconds. If MD signals "busy", they may take as long as it does so, plus 100 ms. **[run]**
* While a card is playing, SC also fetches the sound at stored cue points in other tracks, up to 75 blocks at a time. It does not do that with MP3 discs. **[run]**

### Audio blocks

Every block of 2,352 bytes has two header words. SC accepts a block only if track and number are exactly what it expects next. **[run]**

| Word | Bits | Meaning |
|---|---|---|
| 0 | 0-24 | track, as in the commands |
| 0 | 26-27 | sampling rate of the source: 0 = 44.1, 2 = 32, 3 = 48 kHz |
| 0 | 28-29 | error class: 1 read error, 2 bad MP3 frame, 3 decoder |
| 0 | 30 | silence after the end of the track |
| 0 | 31 | silence because of an error; SC shows TRACK ERROR |
| 1 | | number of the block in the track |

### File service (command 10)

With this command SC uses the SD card for sample pads and panel data: create, open, read, write, close, delete, name and list files, and format the
card. Small amounts of data travel in the packets, large blocks through the DSP link.

| Result | Message on the display | Result | Message on the display |
|---|---|---|---|
| 0 or more | COMPLETED | -11 | SD CARD PROTECTED |
| -4 | SD CARD FULL | -20 | NO DATA |
| -6 | FORMAT ERROR | -104 | FILE SELECT ERROR |
| -7 | DATA ERROR | -119 | SD LID OPEN |
| -8 | NO SD CARD | other | FAILED |

### During an update

The boot loaders use the same packets with a much simpler set of messages, described in [firmware update](firmware-update.md#what-happens-inside).
