# sc_app 009282d8-0092df74: sample pad memory, self-test helpers, SD SAVE and NAMING

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

All addresses are in `sc_app` unless noted. Numbers of screens, events, commands and lamps are hexadecimal, times and sizes decimal.
**[run]** = tried by running the original code in an emulator. "Inferred" = reasoned, not shown by the code. Everything else was read from the code.

## 1. What is here, and what is not

| Range | Content |
|---|---|
| 009282d8-00929df8 | memory manager and control of the four sample pads |
| 0092a1dc-0092c07c | helpers of the service test pages, listeners used in the service modes |
| 0092c4d8-0092d638 | screen 13, **SD SAVE** |
| 0092d6f8-0092d8f8 | screen 1A, **NAMING** |
| 0092df74 | action of screen 19, **SD DELETE** |

Track list, album selection, SD LOAD and panel data loading are **not** in this range. They are: main screen 11 (00924ef0), screen 1F (00933718, opened by 00934aa4 after a change of medium), SD LOAD 14 (0093a8fc, `sc_drv.md`),
FORMAT 1B (0092e384), message window 1C (00930bcc).

**There is no display of free card space anywhere in SC**, and MD never sends such a number (`md_files.md`). "NO REMAIN" (message 0C) is about the remaining play time (00924ef0). See section 6 for large cards.

Everything here runs in task 1, called from the main loop, and is not protected against other tasks. Copies of pad memory wait for semaphore 15 (DMA, 009439b0), which the display task also uses.

## 2. How the screens get their events

`prop_dispatch` (00919b64) calls the handler of the open screen with (id, value). Only the low 16 bits of id count.

| Event | Meaning |
|---|---|
| 3001 / 3002 | screen opens / closes. While 3001 is handled, `prop_get(3002)` is the previous screen; while 3002 is handled, `prop_get(3001)` is the next one |
| 1xxx, value 0 / not 0 | key released / pressed. Bits 8-15 = 0 on the first press, not 0 on repeats |
| 4007, value 1 | SD lid opened |

A handler asks for key repeat by calling 0091edb0(id) after a press: first repeat after about 1.25 s, then every 0.19 s (`sc_drv.md`).
`prop_set(6003001, n)` changes the screen.

## 3. SD SAVE, NAMING, SD DELETE

### 3.1 Flow [run]

```mermaid
flowchart LR
  M["11 main"] -->|SAVE key| S["13 SD SAVE<br/>PANEL or S.PADS page"]
  M -->|"SAVE held 5 s"| F["1B SD FORMAT"]
  S -->|"NAME"| N["1A NAMING"]
  S -->|"DEL (S.PADS)"| D["19 SD DELETE"]
  N -->|"NO, SAVE key"| S
  D -->|"SAVE key"| S
  S & N & D -->|"EXECUTE, YES, lid opened"| W["1C message, 1.9 s"]
  W --> M
```

* The SAVE key is handled in 0090eb58. While something plays it shows NOW PLAYING! PRESS [PAUSE] instead (message 14). In NAMING and SD DELETE it returns to SD SAVE, in SD SAVE and SD FORMAT to the main screen, or to screen 1F if the card is the selected source.
* During a card session the filter 0090e594 drops CUE, PLAY, cue pads, REALTIME REC, loop keys and CD EJECT (an eject is remembered and done by 00913c3c). Sample pad keys still pass.
* Holding SAVE sets a deadline of 5 s (018cc8a4, ticks of 2 ms). Then the question FORMAT OK? opens; only EXECUTE formats.
* Opening SD SAVE from any other screen than 19 and 1A shows PLEASE WAIT!, starts a card session (`sd_session_enter` 00918a58: playback stops, MD hands the card to its file service) and asks whether a card is present (00917e14). NAMING and SD DELETE use the same session. Leaving
  all three ends it (`sd_session_leave` 0091894c).

### 3.2 SD SAVE, screen 13 (0092cc74)

| Event | S.PADS page | PANEL page | while REPLACE OK? is shown |
|---|---|---|---|
| 3001 | list of five numbers with names, legend DEL NAME | see below | |
| 1010 EXECUTE | free number: saves with label `_____`; used number: asks REPLACE OK? | saves panel data; without a usable medium: back to main | draws the question again |
| 1013 S.PADS/PANEL | to PANEL. In CD PLAYER mode (property 13 = 1): message 16 NO PANEL MODE SELECT TURN TABLE MODE, screen closes | to S.PADS | changes the page, **question stays armed** (3.6) |
| 1014 / 1015 BANK + / - | number up / down | - | - |
| 1022, inner left key | DEL: screen 19 | DEL: deletes the panel file **at once**; ignored if there is none | YES: saves, the old label is kept |
| 1021, inner right key | NAME: screen 1A | - | NO: opens the screen again |
| 4007 = 1 | SD LID OPEN | same | same |

* Start page is PANEL, start number 001 (.cinit). Opening the SD lid resets both (0092d638), otherwise the last choice is kept. In CD PLAYER mode the screen always opens with S.PADS.
* PANEL page (0092c6b8), decided by property 400B (medium ready), 2 (type 0-2), 12 (source) and 400F (disc present):

| State | Text | EXECUTE |
|---|---|---|
| ready, type 0 audio CD, 1 card, 2 MP3 disc | SAVING PANEL DATA / PRESS EXECUTE BUTTON | saves |
| CD selected, no disc | NO DISC / PRESS EXECUTE BUTTON TO EXIT | main screen |
| CD selected, disc without playable tracks | NO CD AUDIO TRACK / ... | main screen |
| card selected, nothing playable | NO SD AUDIO TRACK / ... | main screen |

* BANK steps for a held key: events 1-10 by 1, 11-20 by 10, then by 100. 1 to 999 takes 29 events, at least 6.4 s. The number stays within 1-999 and within the five rows from every start value [run].
* The list is drawn twice: numbers at once, then with names, because each name costs a question to MD.
* A file kind 1 (numbered panel files) is still handled in 0092c4d8, 00917a10 and 00917b84, but its bitmap is always empty (00915910). Probably left over from an earlier design.

### 3.3 NAMING, screen 1A (0092d8f8)

| Event | Action |
|---|---|
| 3001 | label of the chosen number, or `_____` if it is free; cursor on the first character |
| 1023 / 1024, outer right / left key | cursor, stops at both ends |
| 1021 / 1022, inner right / left key | next / previous of `A`-`Z` `0`-`9` `_`, in a circle, with key repeat |
| 1010 EXECUTE | free number: saves. Used number: REPLACE OK?, then 1022 = YES (saves with the new label), 1021 = NO (back to screen 13) |
| 1020 DISPLAY ANGLE | legend for the new angle (styles 2, 8, 9, 10) |

* **NAME does not rename.** It saves the pads now in memory. On a used number the old sounds are replaced too. With empty pads the result is NO DATA and nothing is changed (009163ac tests this first).
* Characters that are not in the table, for example lower-case letters given on a PC, count as `A`: + gives `B`, - gives `_` [run].

### 3.4 SD DELETE, screen 19 (0092dfdc, action 0092df74)

EXECUTE deletes the set and its four sound files without a question. A free number gives FILE SELECT ERROR. BANK + / - still change the number here; the SAVE key goes back.

### 3.5 Commands to MD, results

| Action | File service commands (10/xx, see `md_files.md`) |
|---|---|
| open the screen | 1B (1), 02; PANEL page also 0D; S.PADS page 08 once per session, 06 for every used row at every redraw |
| save a set | 07 label, **0B delete the old set**, 00 create, 0A, 05, 16, for each pad 03, 0A, 17 ..., 05, then 19, 1A |
| save panel data | 12 delete, 13 create (224 bytes), 0A, 05, for the card's own data 1C |
| delete a set / panel data | 0B / 12 |
| leave | 1B (0) |

A set is replaced by deleting the old one first (009163ac). If the new one then fails, for example because the card is full, SC deletes that too: **both are lost.**

`ui_sd_report_result` (0093a44c) turns the result into a message [run]:

| Result | Message | Result | Message |
|---|---|---|---|
| 0 and above | 00 COMPLETED | -11 | 07 SD CARD PROTECTED |
| -4 | 06 SD CARD FULL | -20 | 11 NO DATA |
| -6 | 05 FORMAT ERROR | -104 | 09 FILE SELECT ERROR |
| -7 | 08 DATA ERROR | -119 | 0F SD LID OPEN |
| -8 | 04 NO SD CARD | all others | 01 FAILED |

The message window (screen 1C) stays for 20 x 96 ms = 1.9 s and returns to the main screen. During the work 18 NOW SD SAVING is shown.

### 3.6 Faults

1. **"DEL" can overwrite a set** [run]. The question is only a flag (`ui_sd_save_asking` 018ccaa6), and key 1013 does not clear it. SAVE, S.PADS, EXECUTE on a used number, REPLACE OK? appears, S.PADS/PANEL twice: the list with DEL NAME is back, but
   the left key still means YES and saves over the set. BANK keys do nothing in this state, which is the only sign.
2. **Saving without an answer** [run]. Same start, S.PADS/PANEL once, then EXECUTE: the panel data are saved, but the display stays at NOW SD SAVING until S.PADS/PANEL or SAVE is pressed (0092cc74 reports the result only if 018ccaa6 is 0).
3. In NAMING the cursor keys draw the label over the open question; the left inner key then still means YES [run].

A cure for all three would be to set 018ccaa6 to 0 when 1013 is handled, and to ignore 1023/1024 while it is 1. Not tried.

## 4. Sample pads

### 4.1 Memory

| Address | Size | Use |
|---|---|---|
| 012eab98, 01315ca8 | 176,400 each | buffers for exchanging blocks |
| 01340db8-018a2fb7 | 5,644,800 | pad memory: 32 s of 16-bit stereo at 44.1 kHz |

* Every pad has one area, a **multiple of 176,400 bytes (1 s)**. The areas follow each other without gaps, then comes the free area. So four pads can lose up to almost 1 s each to rounding.
* **For WAV files made on a PC** this means: the sizes of the pads loaded before, each rounded up to whole seconds, plus the size of the present one must not exceed 32 s. 8 + 8 + 7.5 + 8 s loads, 8.5 + 8.5 + 7.5 + 7.5 s does not. SD LOAD then stops with -107 (FAILED), and all pads are empty [run].
* Contents are lost at power-off. Nothing of this part is kept in EEPROM or flash.

Record, 1C (hex) bytes, five of them at `pad_records` 012eab0c; number 4 is the free area:

| Offset | Type | Stored value | Offset | Type | Value while editing |
|---|---|---|---|---|---|
| 00 | u32 | address | 0C | u32 | address of the START point |
| 04 | u32 | length in bytes, 0 = empty | 10 | u32 | length from START to END |
| 08 | s16 | level in dB, -24 to 24 | 14 | s16 | level |
| 0A | u8 | play mode 0-2 | 16 | u8 | play mode |
| 18 | u32 | size of the area | | | |

An empty pad has length and size 0 and points to the start of the free area. `pad_order` (012eaafc, 5 bytes) lists the pads by address, unused entries are 4.

| Other variable | Meaning |
|---|---|
| `pad_level_index` 012eaaf0[4] | level now in use: 0 = +24 dB, 24 = 0 dB, 48 = -24 dB; tables 00238640 (dB) and 00238674 (DSP gain, 800 hex = 0 dB). New recordings start at **-3 dB** |
| `pad_unit_format` 012eaaf4[4] | 1 = recorded on a DZ1200. SD SAVE then writes the extra chunk `1200`; a plain WAV that was loaded is saved as a plain WAV again |
| `pad_selected` 012eaaf8, `pad_edit_active` 012eaaf9 | pad being edited; SAMPLE EDIT open |

### 4.2 States, property 14-17 for pads 1-4

| Value | Meaning | Handler in 0090d540 |
|---|---|---|
| 0 | empty | `pad_erase` 009299a0 |
| 1 | holds sound, silent | 00927e50 |
| 2 | playing | `pad_trigger` 00929890 |
| 3 | stop | `pad_stop` 0092996c |
| 4 | recording | `pad_record_start` 009296a8 |
| 5 | chosen in SAMPLE EDIT | - |
| 6 | recording finished, becomes 1 | `pad_record_finish` 00929608 |

009122ac watches the DSP bits: play bit gone = 2 becomes 1, record bit gone (memory full) = 4 becomes 6.

### 4.3 Recording and `pad_mem_commit` (009286ac)

1. `pad_record_start` gives the DSP the pad's own area and, as continuation, the whole free area. The old sound is overwritten from the first sample, so it is gone even if you stop at once.
2. `pad_record_finish` stops the DSP and reads the two lengths. The DSP writes on for a moment (32 samples in the emulator), so the sound can end about 1 ms early.
3. `pad_mem_commit` puts the memory in order:

| Case | Condition | Action |
|---|---|---|
| new | pad was empty | the recorded part of the free area, rounded up to whole seconds, becomes its area |
| longer | own area full, rest in the free area | the parts are joined by exchanging neighbouring blocks in place (`pad_mem_swap_blocks` 009283e4). If the pad's area is smaller than the rest, the pad moves to the end and becomes the last in `pad_order`; else the rest moves down behind it |
| shorter | length below the area | sound moved to the start of the area, whole free seconds given back, later pads move down |
| erased | edited length 0 | area given back, later pads move down |

If 13 s or more have to be moved while the main screen is open, PLEASE WAIT is shown.

The manager was compared with a simple model in 2,139 random operations (record, record again, trim, erase, load a set): contents, areas, order list and DSP words were right every time [run, `t1_padmem.py`].

### 4.4 Playing [run]

| Play mode | Silent pad pressed | Playing pad pressed |
|---|---|---|
| 0 one shot and replay | plays once | starts again |
| 1 one shot and stop (after recording) | plays once | stops |
| 2 loop | plays as a loop | stops |

* At most **two pads** play together (`pad_make_room` 0092977c). For a third one a playing pad has to stop: the one with the higher number, unless only that one is a loop.
* While a pad records, no other can be started.
* In SAMPLE EDIT only one pad plays.

### 4.5 Editing

SAMPLE EDIT (screen 16, 0092f190) works on the second half of the records:

| Step | Function |
|---|---|
| open | `pad_edit_begin` 009292b8, `pad_select` 009294fc |
| START / END by one frame (1/75 s) | 009280bc / 00927eb8 (pad, 1 = later, 0 = earlier) |
| level by 1 dB / play mode | 00928060 / `pad_edit_set_play_mode` 00929294 |
| show | `pad_edit_get_start` 00929da8, `pad_edit_get_end` 00929df8, `pad_get_level_db` 00929d98 |
| MEMORY or YES | `pad_edit_store` 0092900c, for all four pads |
| close | `pad_edit_cancel` 00929114 (after storing it changes nothing), `pad_edit_end` 00929a3c |

**Trim fault** [run, `t2_trim_bfs.py`, `t3_trim_effect.py`, `t14_edges.py`]. If START and END are moved until they meet, 009280bc and 00927eb8 remember the rest below one frame in `pad_trim_remainder` (012eab04), but both use the same variable. Unless the length is a
multiple of 2,352 bytes, the next step outwards can leave the sound:

| Keys (pad of 9,508 bytes, 4 frames) | Result after MEMORY |
|---|---|
| START+, END- x 3, START- | the sound begins with the last 100 bytes of the pad before it in memory; up to 13 ms with other lengths |
| START+ x 2, END-, START+, END+, START+, END+ | length below 0: the pad takes the **whole free memory** (5,468,300 bytes here), COMPLETED is shown, and empty pads give MEMORY FULL until it is erased |

The other pads stay intact. The number of keys grows with the length, so it only matters for sounds trimmed down to nothing. A check in `pad_edit_store` would be enough: refuse if START is below the address or START + length is beyond the end.

### 4.6 SD LOAD and SD SAVE

* SD LOAD (009175e8) calls `pad_mem_clear` as soon as it has read the `.SPD` file, **before checking it**. A damaged set therefore costs the sounds in memory. With DATA ERROR properties 14-17 are not reset, so the pads are empty while their lamps stay lit [run, `t12_load.py`].
* For each pad: `pad_mem_get_free` 00929d80, load to that address, `pad_mem_add_loaded` 009292f8. The pads are loaded in the order 1-4 into cleared memory; a missing file leaves its pad empty.
* SD SAVE reads `pad_get_sound` 00929d50, the stored level and mode. It loads another program into the DSP for the transfer; `pad_dsp_restore` 00929518 then sets addresses and levels again.

### 4.7 DSP words (ARM address)

| Word | Content |
|---|---|
| 40134/36, 4013c/3e, 40144/46, 4014c/4e | start of pads 1-4: (address - 900000) / 2, high half first |
| 40138/3a, 40140/42, 40148/4a, 40150/52 | length in 16-bit words; while recording, words recorded so far |
| 401b4/b6, 401b8/ba | free area: start, length; the length is replaced only when a recording gets there [run] |
| 40178 | bits 0-3 start, 4-7 play, 8-11 record, 12-15 loop |

## 5. Service test helpers

In power-on modes 7 (test pages, 00920e14) and 8 (CD jitter test, 009232b4), tested by `main_is_service_mode` (0091a230), the normal listeners 0090d540, 0090e594 and 009100e0 hand every property, key and switch over to 0092b8b4, 0092b840 and 0092bad8.

| Page | Function | Test | MD command 0F |
|---|---|---|---|
| P1 ROM, RAM | 0092b500, 0092b564 | SC and MD: code in RAM = flash | 2, 0 |
| P1 EEPROM | `eeprom_self_test` | | |
| P1 SD, CD | 0092b488, 0092be64 | SD controller register; drive answers | 2, 2; 2, 1 |
| P2, P3 | 0092a6e4, 0092be54, 0092a7cc | platter; counters cleared | |
| P4 SW & LED | 0092a670 start, 0092a508 end | below | |
| P6 SD SAVE LOAD | 0092b224 | 1,024 bytes written to `TEST.TET`, read back, deleted | |
| P8 CD UNIT TEST 1 | 0092a344 on, 0092a3bc off | first and last track, 5 s each; starts by itself and **ejects the disc at the end** (0092bad8, 4004 = 1) | 3, 1; 3, 0 |
| CD UNIT TEST 2 | 0092b654 TOP, 0092b5a8 MID, 0092b5f8 END, then 0092b6f0 play, 0092b6a8 stop | drive plays from the start, 35 % or 90 % | 3, 2-4; 2, 62; 2, 63 |
| SD KEY WRITE | 0092b3bc count, 0092b2e8 install | factory step, **never use it**: it overwrites this unit's SD-Audio data | 4, 0; 4, 1 |

* **The SC ROM/RAM test does not test anything** [run]. 0092b500 reads one word of each side before its loop and compares these two 70,108 times. With 128 KB of the code erased it still says OK; only a wrong first word is noticed. The MD test compares everything.
  Good to know when repairing: "OK" for IC23, 24 and 25 means nothing.
* **SW & LED test**: 45 controls must be operated [run]: 36 keys (1000-1019, 101D-1026), 8 switches, tempo slider. PITCH LOCK, RESET, FREE WHEEL and RANGE count at once. Lever, PLAY SELECT, SD lid and rear MODE switch must be moved both ways. The slider counts after 60 % of its range. At 45 the lamps of
  SAMPLE PADS 2, 4 and CUE PADS 1, 3 stay lit (0092a1dc). CD EJECT is one of the keys and does eject.
* Lamps without a key of their own are shown by groups (0092a8ac), for example EXECUTE = LOAD + SAVE, CD EJECT = RANGE 16 + 50.
* Results: 0 good, -1 bad, -2 no session or no answer. 0092b0fc returns the number of wrong words.
* A test that needs the card or the link first suspends playback: 0092bf64 / 0092bea8 with, 0092bfc0 / 0092bf0c without MD's file session.

**Lamp 02** (code 30) is the tempo RESET lamp: 0092a7f8 keeps it lit while property 09 (RESET switch 4005) is on, as it keeps lamp 03 for PITCH LOCK. `sc_drv.md` and `protocols.md` call it unknown.

## 6. Cards above 2 GB

This part contains no byte or block addresses, no capacity and no free space. Its limits do not depend on the card:

| Quantity | Limit | Where |
|---|---|---|
| set numbers | 1-999, bitmap of 125 bytes | 0092cb04, 00917b10 |
| size sent when a file is created | 32 bits, at most 5,644,856 bytes for a pad | 009161e4 |
| label | 5 characters | 0092d764, 0091361c |

What a file service for large cards has to respect so that these screens work unchanged:

* Command 02 must answer 1 within 2 s when the screen opens, else the user sees FAILED (no answer) or NO SD CARD (0).
* Commands 00, 03, 08, 0B, 0D, 12 and 13 have 40 s. SC repeats 00 and 03 twice more after a time-out, and a late answer to the first try is then taken for the answer to the second (only command and sub-command are compared, 00913418).
* Reading a whole FAT to count free clusters takes about 2 ms per sector with the polled driver (0.48 s for 239 sectors, `md_files.md`). For FAT32 with 32 KB clusters that is about 15 s at 32 GB and 30 s at 64 GB (calculated). Use the free count of FSInfo or count only once.
* Compare the size with the free space in clusters or KB; bytes in 32 bits wrap at 4 GB and can give a false SD CARD FULL.
* Return -4, -6, -8, -11 and not a general error, so that the right message appears.
* Answer 08 and 06 quickly: every BANK step asks for up to five names.

If free space should be displayed one day: file service numbers 10, 11 and 1D are unused in MD (no answer today). The number should be sent in KB. SC would need new code for it.

## 7. Plain MP3 files from the card

The PANEL page needs only property 400B = 1 and property 2 = 1. A card with plain files, reported as in `md_files.md` section 7, therefore offers SAVING PANEL DATA like an SD-Audio card. The data go to `DZOWNPNL.PNL` on the same card and are tied to the identity number that MD reports (property 3, command 0C).
That number must be the same after every insertion.

## 8. Going back to the original firmware

Nothing in this range is stored in the unit, and no version is compared. Sets and panel files on cards are written through the file service in the formats of `files-on-card.md`. Changes to this code leave no trace after going back.

## 9. Dead code

No reference to: 00928358, 009285bc, 00928fb8, 00929bf8 (their contents are inlined elsewhere), 009291f0, 0092997c, 00929b28, 00929cf4, 0092a264, 0092b4cc, 0092b4d4, 0092b4dc, 0092b550, 0092b558, 0092b794.
0092abe8-0092ad40 are not functions but the cases of the switch in 0092a8ac.

## 10. Corrections to other notes

* `HARDWARE.md`: test page 5 is "P5 LCD TEST", not a LED test (00920034). SAVE held for 5 s does not format; it asks FORMAT OK? and waits for EXECUTE (0092e384).
* `files-on-card.md`: the 32 s of a set are not freely divisible, see 4.1.
* `protocols.md`, `sc_drv.md`: lamp code 30 is tempo RESET, see section 5.

## Open questions

1. If a pad is recorded again and stopped exactly when its own area is full, the DSP words still show the full free length, and `pad_mem_commit` gives the pad all free memory [run with these values, `t14_edges.py`]. The DSP is in this state for one sample (23 microseconds) only, so it should almost never happen; whether anybody has seen it is unknown.
2. How long moving pad memory takes on the real unit was not measured.
3. The purpose of the five functions that only return 0 is unknown; probably tests that were dropped.
4. 0092a264 scales the platter word 476 to 2049. That 2048 means normal speed here is inferred from the other speed values.

## Corrections by the second reader

* **0092b8b4, 0092a598 (section 5; also CSV row 0092b8b4)** (wrong): SW & LED test: the slider counts after 60 % of its range.
  **Correct:** It counts after 30 % of the slider's travel. The test uses a scale from -100 to +100, and a change of more than 60 units is enough, for example from the centre to +4.88 % in the 8 % range.
* **0092977c, 00929890 (section 4.4)** (overstated): At most two pads play together. For a third one a playing pad has to stop.
  **Correct:** A pad can also be cut off without a third one. If two pads play and the lower-numbered one is in mode 0 (ONE SHOT & REPLAY) and is pressed again, it restarts and the other pad stops.
* **0092cc74, 0092c6b8 (table in section 3.2; also CSV row 018ccaa0)** (wrong): PANEL page, left inner key: DEL deletes the panel file at once; ignored if there is none.
  **Correct:** It is ignored only on the SAVING PANEL DATA page without a file. On the pages NO DISC, NO CD AUDIO TRACK and NO SD AUDIO TRACK the key is active although no legend is shown, unless the last usable medium had no panel file: SC sends delete command 12 with medium FFFFFFFF, shows the result and closes the screen. MD normally answers -104, so the user sees FILE SELECT ERROR.
