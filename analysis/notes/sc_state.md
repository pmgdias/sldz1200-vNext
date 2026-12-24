# sc_app 00917e14-0091dbf4: properties, panel data for 50 media, EEPROM

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Addresses are `sc_app` run-time addresses unless marked otherwise; names are those of `sc_state.csv`. Offsets and ids are hexadecimal, counts decimal.

* **[emu]**: I ran the original code (property system, store, `.PNL` code) against a simulated EEPROM. The EEPROM
  driver, the link to MD, the player and all other listeners and screens were replaced, so times are not real.
* **(inferred)**: my reading. Everything else was read in the code.

## 1. In short

* SC keeps cue points, loop and effect settings ("panel data") of the last 50 media in an 8 KB EEPROM. A medium is recognised **only** by its type and its 32-bit id number (link command 0C).
* The EEPROM carries a **layout version, 2**. No firmware version and no checksum is stored. Data in an older layout (version 0 or 1) are converted. A version above 2 counts as empty.
* When a medium becomes ready, the panel file on the SD card wins over the EEPROM and overwrites it.
* All settings and states of the user interface are "properties". Writing one queues a notification to a table of listeners and to the open screen. Storing panel data is one of these listeners.
* **There are no state machines here.** The switch tables at 0091b970, 0091bdcc, 0091d6a4 and 0091d8fc only select one of 15 fields (section 4.6), and 00919e8c is the property write function, not a timer.
  The timers are properties too (section 3.4).

### Source files

The compiler's stub blocks show where source files begin and end. This range covers the end of one file and most of another:

| File | Functions | Stubs | Content |
|---|---|---|---|
| 00913234-00918a58 | 105 | 00918ad4-00919418 | file service client: card, sample pads, `.PNL` |
| 00919418-0091edb0 | 103 | 0091ee24-0091f570 | properties, panel data store, screen dispatch, timers |

## 2. Corrections to earlier notes

| Where | Correction |
|---|---|
| `docs/files-on-card.md`, `.PNL` bytes 1C-1F | The order is **auto cue, auto cue level, instant change, vinyl simulator** [emu] |
| `md_files.md` 3.3, byte 1E (property 1C) | It is INSTANT CHANGE, not a direction (key 100F, 0090eb58; lamp 2014, 009129b0) |
| `sc_drv.md`, EEPROM 0006 "inferred" | Confirmed: 1 = saved at least once. It decides whether the unit's own data are used (0091d55c) |
| `md_cd.md`, MP3 discs of equal length "inferred" | Confirmed on the SC side: they share one record, and nothing else is compared [emu] |

## 3. Property system

### 3.1 Numbers

| Group | Numbers | Values at | Content |
|---|---|---|---|
| 0 | 0000-006F | `prop_values` 018c514c | settings and player state, limited by `prop_limits` 00237504 |
| 1000 | 1000-102F | 018c508c | keys |
| 2000 | 2000-201F | 018c4f8c | lamps |
| 3000 | 3000-3014 | 018c4f38 | screens and timers |
| 4000 | 4000-401F | 018c500c | switches and player events |

The id argument also carries bits 16-23 = flag (00 notify if changed, 01 never notify, 02 always notify) and bits 24-31 = writer (01 start-up, 02 controller, 04 panel, 06 screens and timers).
Example: `prop_set(0x0600300D, 50)` = a screen sets timer 300D to 50.

### 3.2 Functions for new code

| Function | Effect |
|---|---|
| `uint prop_get(uint id)` 00919da4 | value, FFFFFFFF for an unknown number |
| `uint prop_set(uint id, uint value)` 00919e8c | writes, returns the value stored. Group 0 is clamped, compared **unsigned**: FFFFFFFF ("not set") becomes the maximum where the maximum is smaller |
| `uint prop_add(uint id, uint step)` 0091a440, `prop_sub` 0091a5c4 | group 0 only, stop at the limits |
| `int prop_set_default(uint id)` 0091a110, `int prop_renotify(uint id)` 0091a264 | group 0 only; `prop_renotify` needs flag 02 to have an effect |
| `uint prop_get_max(uint id)` 0091a528 | group 0 only |
| `void prop_dispatch(void)` 00919b64 | delivers everything that is queued |
| `void prop_lock_keys(void)` 0091aaf4, `prop_unlock_keys` 0091c0a8 | locked: presses of keys are ignored, releases of held keys still count [emu]. Not counted, so do not nest |

Rules:

* **Main task only.** There is no locking. No other task, queued player job or interrupt handler reaches these functions (checked over the call graph).
* A new value is visible at once. The notification follows with the next `prop_dispatch`: once per main loop pass (00942a6c), after each panel message (00937d78) and in
  `play_publish_state` (00906c44).
* The queue holds 255 entries. The 256th change first delivers all others, **inside** the caller's `prop_set` [emu].
* `prop_set(3001, n)` changes the screen: the open screen is asked with message 3012 and can refuse with a negative result; then 3002 (old screen) and 3001 (new screen) are queued. Until these are
  delivered, other 30xx messages do not reach any screen.

### 3.3 Who is told

Listeners, `prop_listeners` 002383ec, in this order. Rows are 16 bytes: function, writer to leave out (never used), first and last number, bit 0 = active.

| Function | Numbers | Purpose |
|---|---|---|
| 009381d0 `uilink_on_property` | 0000-0FFF | tells the panel processor |
| 00938294 `uilink_on_lamp_changed` | 2000-2FFF | lamps |
| 009382b8 `uilink_on_switch_changed` | 4000-4FFF | |
| 009370b8 / 009363b0 | 000D / 000E | contrast / display angle |
| 0090d540 | 0000-0FFF | player and effects: hands points and settings on |
| 0090eb58 | 1000-1FFF | keys |
| 009100e0 | 4000-4FFF | switches and player events |
| 0090e728 | 3001-3FFF | long key presses, SAVE held for 5 s (format) |
| 00915f94 | 4007 | SD lid |
| 0091d55c `panel_on_medium_ready` | 400B | loads panel data |
| 0091cf00 `panel_on_property` | 0000-0FFF | stores panel data and settings |

Then the open screen gets the message (0091e81c-0091e9e0), except group 0 messages of writer 01. Signature of listeners and screens: `int f(uint id, uint value)`, id with writer and flag bits.

Screens, `prop_screens` 002384bc, 32 entries:

| No. | Function | Screen | No. | Function | Screen |
|---|---|---|---|---|---|
| 02 | 00923d50 | COGGING CHECK | 16 | 0092f190 | SAMPLE EDIT |
| 03 | 00923bec | SW & LED TEST, never selected | 17 | 00942004 | AUTO CUE LEVEL |
| 04 | 00920e14 | service test pages | 18 | 009401cc | SAMPLE PADS PLAY MODE |
| 05 | 009232b4 | CD UNIT TEST 2 | 19 | 0092dfdc | SD DELETE |
| 10 | 0093d40c | start and version | 1A | 0092d8f8 | SD SAVE, NAMING |
| 11 | 00924ef0 | main screen | 1B | 0092e384 | SD FORMAT |
| 12 | 00939664 | effects | 1C | 00930bcc | message window |
| 13 | 0092cc74 | SD SAVE | 1D | 0093e3a0 | FUNCTION |
| 14 | 0093a8fc | SD LOAD | 1E | 00940940 | DATA ERASE |
| 15 | 00944708 | empty function | 1F | 00933718 | medium change, set by 00934aa4 (not examined) |

00, 01 and 06-0E are free. 0F cannot be reached in this release.

### 3.4 Special messages, timers, keys

| Number | Meaning |
|---|---|
| 3000 | sent once to every screen at start-up (0091ed00) |
| 3001 / 3002 | screen opens / closes |
| 300D, 300E, 300F, 3013, 3014 | **timers.** `prop_set(0600300D, n)` starts n x 96 ms. The count goes down silently; the screen gets value 0 at the end (0091ea5c). It also gets value n at the start, so test for 0. `prop_set(0001300D, 0)` stops silently |
| 3010 | long press, value = key number, after about 2 s |
| 3011 | every main loop pass |
| 3012 | question before a screen change |

Key values: bits 0-7 pressed, 8-15 repeat countdown, 16-23 time held. Repeats come only if the screen asks for them with 0091edb0 after a press. Lamp values and timing: `sc_drv.md`.

### 3.5 Group 0

Range and default are from `prop_limits`. "32 bit" = any value; the default is then FFFFFFFF = not set, except 03, 58, 5B and 5D (0).

| Id | Range (default) | Meaning |
|---|---|---|
| 00 | 0-1 | 1 play, 0 pause |
| 01 | 0-2 | 0 stopped, 1 ready, 2 waiting at a point (auto cue search or point, track error) |
| 02 / 03 | 32 bit | medium: 0 audio CD, 1 card, 2 MP3 disc, FFFFFFFF none / id number |
| 04 / 05 / 06 | FFFF / FFFF / 32 bit | album / track / position in 1/75 s, from 0; written silently during play |
| 07 | 0-1 | time display, toggled by REMAIN |
| 08 / 09 | 5000-15000 (10000) / 0-1 | tempo in 0.01 % / tempo RESET |
| 0A / 0B / 0C | 0-300 / 0-3 / 0-1 | BPM / range 8, 16, 33, 50 % / PITCH LOCK |
| 0D / 0E | 0-99 (44) / 0-3 | contrast / display angle |
| 0F | 0-2 | REALTIME REC armed: the next SAMPLE PAD records, the next CUE PAD or CUE stores the position |
| 10 / 11 | 0-1 | FREE WHEEL / 1 = reverse |
| 12 / 13 | 0-1 | PLAY SELECT 1 = SD / rear switch 1 = CD PLAYER, 0 = TURNTABLE |
| 14-17 | 0-6 | sample pads: 0 empty, 1 and 3 lamp on, 2 and 5 blinking, 4 recording, 6 end of recording (0090d540, 0091241c) |
| 1C / 1D / 1E | 0-1 / 0-1 / 0-7 (4) | INSTANT CHANGE / auto cue / its level, -36 dB minus 6 dB per step |
| 1F, 20 / 21, 22 | 0-2, 0-7 | vinyl simulator on, type / dynamic FX on, type |
| 23 | 0-1 | loop running |
| 24-26 / 27-29 | point | loop in / loop out: album, track, position (FFFFFFFF = not set) |
| 2B-2D ... 34-36 | point | CUE PADS 1-4 |
| 37 | 0-9 | cue bank entry in use (BANK +/-) |
| 38-3A ... 53-55 | point | cue bank entries 0-9 |
| 56 / 57 / 58 | FFFF / FFFF / 32 bit | albums / tracks in the album / track length |
| 59 | 0-2 | effect switched last: 0 none, 1 simulator, 2 FX |
| 5A | 0-7FFF | key number of the item that DATA ERASE is about |
| 5B / 5D / 5E | | total time / tracks in all albums / track error |
| 5C | 0-1 | set by 00932600, never read |
| 5F | 0-1 | CUE goes to the auto cue point (69-6B) instead of the cue bank |
| 60 | 0-1 | auto cue point found; only redraws the CUE lamp |
| 69-6B | point | auto cue point |

No access was found for 18-1B, 2A, 61-68 and 6C-6F (constant ids and the computed ids I looked at), so new code can probably use them. Their limits stand in `prop_limits`.

## 4. Panel data store

### 4.1 EEPROM map (IC16, 8 KB)

A 4 KB part would hold 22 media; its differences are in the last column. `eeprom_get_type`: 0 = 8 KB, 1 = 4 KB, 2 = none.

| Address | Size | Content | 4 KB part |
|---|---|---|---|
| 0000 | 4 | not used for data; `eeprom_detect` and the self test write here | |
| 0004 | 2 | layout version, **2** | |
| 0006 | 2 | 1 = saved at least once | |
| 0008 | 50 | rank per entry: 0 = used last ... 49 = longest ago, FF = never | |
| 003A | 50 x 6 | medium table | |
| 0166 | 50 x 156 | records | 22 x 156, to 0ECD |
| 1FDE | 2 | gap, part of the complete image (1FE0 bytes) | |
| 1FE0 | 16 | unused | |
| 1FF0 | 16 | settings: contrast, display angle, auto cue, unused word; 32 bits each | 0FF0 |

All numbers are low byte first, except inside the points. The RAM copy starts at 018c5d08 (RAM address = 018c5d08 + EEPROM address), the settings at 018c4ec8.

**Medium table entry** [emu]

| Byte | Content |
|---|---|
| 0-1 | bits 13-15 medium type (0 audio CD, 1 card, 2 MP3 disc, 7 = free); 10-12 FX type; 7-9 simulator type; 4-6 auto cue level; 3 dynamic FX on; 2 simulator on; 1 instant change; 0 auto cue |
| 2-5 | id number |

**Record**

| Offset | Size | Point | Field number |
|---|---|---|---|
| 00 | 10 | loop in | 14 |
| 0A | 6 | loop out, without seek value | - |
| 10, 1A, 24, 2E | 10 each | CUE PADS 1-4 | 0-3 |
| 38 + 10n | 10 each | cue bank entries 0-9 | 4-13 |

**Point**: album (12 bits), track (12 bits), position in 1/75 s (24 bits, FFFFFF = not set), all high byte first; then the 32-bit seek value, low byte first. Example [emu]: `00 00 06 01 23 45 EF CD AB 00` = album 0, track 6,
position 12345, seek value ABCDEF. The seek value is the byte position in the MP3 file; 0 = unknown. It is used for MP3 discs only (`play_query_seek_value` 00906ae0).

### 4.2 What counts as valid

| Data | Test | If it fails |
|---|---|---|
| header | version below 3 (0091e72c) | RAM copy empty (0091a7e4); the EEPROM is left as it is |
| records | none: no checksum, points are not compared with the medium | |
| contrast, angle, auto cue | 0-99, 0-3, 0-1 (`cfg_get_saved` 0091a1c0) | defaults 44, 0, 0 |
| `.PNL` file | text, checksum if marked as present, same medium and id | section 5 |

A blank chip (all FF) has version FFFF, so it starts as empty. Without a working EEPROM everything runs from the RAM copy until power-off [emu].

### 4.3 Start-up

1. Main task, 00942a08: `eeprom_detect`.
2. `panel_init` 0091aa68: in power-on mode 6 (SAMPLE PADS 1+4) erase everything; empty the RAM copy; read the settings block.
3. The playback task starts, looks at disc and card (00908340) and then calls 0091e72c: it reads the 8 bytes of the header, then 1FE0 bytes, and sets `panel_loaded`. Until then the main task does not touch the EEPROM. This flag is the only lock.
4. `prop_init` 0091a2e4: defaults, then contrast, angle and auto cue from the settings block, then one notification for each of the 112 properties.

Service modes 7 and 8 (`main_is_service_mode` 0091a230) never save anything.

### 4.4 A medium becomes ready

`play_publish_state` sets 0002, 0003, 400B = 1, 005B, 005D, 0004-0006, 0056-0058, 400D and later delivers the notifications in this order:

1. Message 0002: `panel_on_property` already sees 400B = 1. It looks for type and id in the medium table. Not found: it takes the first free entry, else the one used longest ago, and copies **all present settings** into it.
   So merely inserting a medium uses one of the 50 places, and a new medium starts with the effect settings that happen to be active [emu].
   If an old entry was overwritten, the main screen shows REPLACED OLD PANEL DATA for 1.9 s.
2. Message 400B: `panel_on_medium_ready` loads the `.PNL` file from the card. If that fails, and the store was ever saved, `panel_apply` copies the record into the properties.
3. Each changed point is handed to the player by 0090d540, with its seek value. For an MP3 disc without a seek value it asks MD (command 11) and stores the answer.
4. The same changes also go back into the record and are saved again, although nothing is new.

In CD PLAYER mode (property 13 = 1) nothing is loaded or stored. Switching back to TURNTABLE loads the data again [emu]. Entering CD PLAYER mode sets auto cue, instant change and both effects to 0 (0090e460); the auto cue 0 also reaches the settings block, but not the medium's record [emu].

### 4.5 Saving

`panel_save_changes` 0091c134 and `cfg_save_if_dirty` 0091c0b8 run in every main loop pass. There is no delay and no save at power-off. 19 marks (`panel_dirty` 018c4ed8) select the parts, `panel_writers` 018c4eec holds the function for each:

| Mark | Part | Mark | Part |
|---|---|---|---|
| 0 | ranks, 50 bytes | 13-16 | CUE PADS 1-4 |
| 1, 2 | medium table entry (same 6 bytes) | 17 | loop in |
| 3-12 | cue bank entries 0-9 | 18 | loop out |

Each 32-byte page takes more than 12 ms, during which the main loop (keys, display) stands still [emu, pages counted]:

| Action | Pages | At least |
|---|---|---|
| set one cue point | 1-2 | 12-24 ms |
| new medium | 23-25 | 0.3 s |
| known medium with all 16 points | 20 | 0.24 s |
| first save after a conversion | 280 | 3.4 s |

The settings block changes with contrast, display angle and auto cue. Its auto cue word follows every medium that is loaded, so it is only "the last state".

### 4.6 Functions for new code

| Function | Use |
|---|---|
| `int panel_find(uint medium, uint id)` 0091bc7c | entry number or -1 |
| `int panel_find_current(void)` 0091daf8 | the same for the present medium |
| `int panel_get_seek(int n, int point, int *v)` 0091d688, `panel_set_seek(int n, int point, int v)` 0091b920 | seek value, field numbers as in 4.1; 0 ok, -1 error |
| `panel_get_seek_current(point, v)` 0091d8a0, `panel_set_seek_current(point, v)` 0091bd3c | the same for the present medium |
| `int panel_apply(int n)` 0091c448 | record to properties |

To store a point, write its three properties and call `panel_set_seek_current(point, 0)`, as the key handler does (00911fb4). Everything else follows. Main task only.

### 4.7 Older layout

Versions 0 and 1 are read by 0091dbf4 and rewritten completely as version 2 when the first medium is ready [emu]:

| Address | Content |
|---|---|
| 0004, 0006 | version, written flag |
| 0008 | 50 ranks, 16 bits each |
| 006C | 50 x {32-bit medium type, 32-bit id} |
| 01FC | 50 records of 136 bytes (22 with 4 KB): auto cue, level, instant change, simulator on, type, FX on, type, 1 byte unused, then 16 points {16-bit album, 16-bit track, 32-bit position}: loop in, loop out, pads 1-4, bank 0-9 |

These 136 bytes are the same as bytes 1C-A3 of a `.PNL` file. There were no seek values. An earlier firmware must have written this (inferred). The way back does not exist: v2.3 never writes the old layout.

## 5. Panel files on the card

`panel_file_load` 00918714 sends command 10/0E with medium, id and length 224. The builder is 00916734 (outside this range); the layout is in `docs/files-on-card.md`, with the correction in section 2.
Rules when a file is applied (`panel_file_check` 00917e58, `panel_file_apply` 00917f4c) [emu]:

* The sum is tested only if the halfword at 12 is not 0. A file with 0 there is accepted with any contents.
* A point is dropped if its album does not exist, or, on a medium with one album, its track does not. On media with several albums the track is not tested. Loop in and out are dropped together.
* The data also overwrite the unit's own record.

| Result | Meaning |
|---|---|
| 224 | file read. **Also if it belongs to another medium and nothing was applied** |
| -104 | no file, lid open, CD PLAYER mode, or no medium |
| -7 / -1 | bad contents / no answer from MD within 10 s, or EJECT pressed while a disc's file is read |

**What MD must respect:** never return more than 224 bytes. SC does not check the length of the reply and copies as many bytes as the result says into a 224-byte buffer (009153a0).

### Card session

`sd_session_enter` 00918a58 and `sd_session_leave` 0091894c frame all SD screens. Between them the playback task sleeps and MD's session is open (command 10/1B). `sd_session_leave` brings the prepared track back if the card is selected
(`play_req_reload_position`), and selects the disc again if it was ejected meanwhile. Nothing plays during a session.

## 6. Defects

1. **An outdated `DZOWNPNL.PNL` hides the data in the unit** [emu]. The card's own file has a fixed name, and MD returns it without looking at the id (md_app 00920630). If the music on the card was changed on a PC, the id no longer fits: SC
   applies nothing, but also does not fall back to its own record, because the result is 224. Cue points set for the new contents are saved but do not come back until the panel data are saved to or deleted from the card.
   Fix on the MD side: in `usr_pnl_read`, medium 1, return -104 if the word at 18 of the cached file differs from the requested id. SC then uses its own record; I tested the answer -104, not the change in MD.
2. **An unknown layout version leaves garbage** [emu]. The RAM copy starts empty, but the first save writes only the new entry and a header with version 2. At the next power-up the other 49 old entries are read as valid. In a test with random contents only 6 of 50
   entries were free afterwards; the others have rank FF and are never reused.
3. **MP3 discs of equal length share one record** [emu], because their id depends on the length only (`md_cd.md`). Points are not checked, so a cue pad can point to a track that does not exist.
4. A change made in the last pass before a medium is removed is not saved. Its mark stays set and is spent on the next medium's record [emu].
5. A reused record keeps the seek values of the old medium until the points are set again [emu]. The key handler clears them first, so I see no effect.

## 7. For the planned firmware

**MP3 files on the card.** SC stores cue points for a card without any change, if MD's answers keep to these limits:

* Id number: the same for the same contents, different otherwise. It is the only key, together with "card". Two cards with the same number share their cue points.
* Album and track numbers up to 4095 and positions up to FFFFFE fit into a record. The player's limits are lower (999, `sc_play.md`).
* Defect 1 matters more than today, because files are exchanged more often. The fix belongs into the new MD program.

**Cards above 2 GB.** Nothing in this range depends on the card size.

**Going back to v2.3.**

* A modified MD program does not touch the EEPROM. Records of cards with plain MP3 files stay unused and are replaced in time.
* If you ever change the SC program: keep layout version 2 exactly as it is, or run SAMPLE PADS 1+4 at power-on after going back (defect 2). A higher version number alone does not protect the data.
* The settings block has no version. The unused word at 1FFC is kept by v2.3 and free for new use; initialising sets it to FF.
* SC and MD do not check each other's version here.

**Initialising** (`panel_erase_eeprom` 0091a6c8) fills the EEPROM with FF and takes over 3 s. Service page P7 keeps the contrast word, SAMPLE PADS 1+4 does not [emu].

## 8. Dead code

No reference in code or data: 00918934, 00919418, 0091a194, 0091a4f4, 0091a55c, 0091a590, 0091a670, 0091a7c8, 0091aae4, 0091c108.

## Open questions

1. Which firmware used layout versions 0 and 1, and whether they differ. The code treats them alike.
2. Purpose of the fourth column of `prop_limits` (44 for contrast, otherwise 0).
3. Purpose of the fourth word of the settings block.
4. Whether any unit has a 4 KB EEPROM. [SM] only gives the part number C3EBJC000037.
5. Real time of a medium change: only the waits of the EEPROM driver are known, not the time of the bit-banged transfer.

## Corrections by the second reader

* **0091bd3c, 0091cf00 (section 4.4)** (wrong): In CD PLAYER mode (property 13 = 1) nothing is loaded or stored.
  **Correct:** The points are not copied into the record, but their seek values are, and the order of use changes. If a cue pad or loop is set in CD PLAYER mode on a known MP3 disc, the record keeps the OLD point and gets the seek value of the NEW one. After switching back to TURNTABLE that mismatched pair is given to the player. For audio CDs the seek value is always 0, so nothing harmful is written.
* **00918a58, 0090e594 (section 5 'Card session'; also CSV row 00918a58)** (wrong): Nothing plays during a session. (CSV: From here to sd_session_leave SC plays nothing.)
  **Correct:** Only the disc/card player is stopped. The four sample pads can still be started while an SD screen is open. Code that touches pad memory or the DSP during a session must stop the pads first, as 009166cc and 009178b8 do with 00927e60.
* **0090d540, 00906ae0 (section 4.4, step 3)** (overstated): Each changed point is handed to the player by 0090d540, with its seek value. For an MP3 disc without a seek value it asks MD (command 11) and stores the answer.
  **Correct:** Of the ten cue bank entries only the one selected by property 37 (entry 0 after an insertion) is handed over and given a seek value. The other nine follow when BANK +/- selects them. MD is asked only for positions of 75 frames (1 s) or more.
* **00906ae0; md_app 0092f500, 0092f2e8 (sections 4.1 and 4.6)** (overstated): The seek value is the byte position in the MP3 file; 0 = unknown.
  **Correct:** It is the byte offset of the MP3 frame that covers the position 20 sectors (20/75 s) BEFORE the stored point, not of the point itself. Code that fills in seek values must use position - 20; otherwise MD's index gets an entry that is 0.27 s off.
* **0091c134, 0091dbf4 (sections 1 and 4.7)** (overstated): Versions 0 and 1 are read by 0091dbf4 and rewritten completely as version 2 when the first medium is ready [emu].
  **Correct:** The complete rewrite happens only if the halfword at 0006 is 1. With version 0 or 1 and any other value there, only the changed parts and a version 2 header are written. The rest stays in the old layout and is misread as version 2 at the next power-up, which is the same damage as defect 2.
* **0091c134 (table in section 4.5; also CSV row 0091c134)** (wrong): New medium: 23-25 pages. Known medium with all 16 points: 20 pages, 0.24 s.
  **Correct:** New medium: 23-27 pages, depending on the entry number. Known medium with 16 points: 22-25 pages (0.26-0.30 s) in the normal case that other media were used in between, because the ranks and switches are written too. 20 pages applies only when the same medium goes straight back in.
