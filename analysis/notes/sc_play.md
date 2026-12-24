# sc_app 009053c8-0090a354: playback control and the media interface to MD

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Addresses are `sc_app` run-time addresses unless marked `md_app`. Names are those in `sc_play.csv`.

How claims are marked:

* **[sim]** measured by running SC's own, unmodified code (start-up, playback task, receive task, publishing) against a modelled MD and a modelled
  playback DSP ([`sc_sim.py`](../emulators/sc_sim.py)). The kernel, GPIO and property store are replaced, so CPU load and link time are not real.
* **(inferred)** a conclusion that the code supports but does not prove.
* everything else was read directly from the code.

A **frame** is 588 stereo samples at 44.1 kHz = 2352 bytes = 1/75 s, for every source. Album, track and frame numbers start at 0.

## 1. In short, for playing plain MP3 files from a card

1. **SC does not have to be changed.** With the PLAY SELECT switch on SD it sends the same commands as for a disc, with bit 24 set in the first
   argument, and never asks what kind of audio the card holds. MD decides what is behind them. (Shown with SC's real code in a simulation, not yet on the unit.)
2. **Several albums on a card work**, although the stock MD only ever reports one: a card with three albums played from the first to the last frame of
   every track, in order [sim]. Folders can therefore be mapped to albums. The track keys step through the tracks of all
   albums (00911904, 0091116c); there is no key for "next album", and for a card the album number is not displayed.
3. **MD must know the exact length of every track** before SC reaches it. SC learns a length from the audio data only on an MP3 disc. If MD answers
   "unknown" for a card track, SC plays silence after its end and never goes on [sim].
4. At most **999 albums and 999 tracks per album**. MD must enforce this; SC does not check, and higher numbers damage its tables [sim].
5. A title must not start with byte FF. Send the file name or an empty text instead, see section 2.5.

## 2. Interface specification: what SC expects from MD

SC reaches MD through `media_command` (0090999c) -> `link_command` (00938f60): 13 bytes out (code, three 32-bit arguments), answer = code, argument 0 and a
32-bit result. Argument 0 is the **track id**:

| Bits | Meaning |
|---|---|
| 24 | medium: 0 = disc, 1 = card (`media_selected`, 012eaaa0, is added to every id) |
| 23-12 | album |
| 11-0 | track |

### 2.1 Commands SC sends for playback

| Code | Arguments | Answer that SC expects | Sent by |
|---|---|---|---|
| 00 status | id = medium only | 0 ready, 1 loading, 2 no medium, 3 busy with a track | `media_get_status` 0090a178 |
| 01 select | medium | none | `media_select_current` 00909a34 |
| 02 stop | arg 1: 0 = stop, 1 = stop and eject (disc) | none | 00909ed8, 0090a40c |
| 03 type | medium | 0 audio CD, 1 MP3 disc, 2 nothing playable. **Never sent for the card** [sim] | 0090a354 |
| 05 read | arg 1 first frame, arg 2 number of frames | none; the audio follows on the DSP link | `play_rx_request` 00909d40 |
| 07 albums | medium | number of albums; 0 = nothing playable | 0090a3ac |
| 09 tracks | album | number of tracks; 0 counts as "no answer" | `media_get_track_count` 0090a114 |
| 0A title | track | 32 text bytes instead of the result | `media_get_track_title` 0090a070 |
| 0B length | track (999 = whole audio CD) | frames; 0 = not known yet, FFFFFF = unknown | `media_get_track_length` 0090a298 |
| 0C id number | medium | 32-bit number, see 2.6 | `media_get_id` 0090a240 |
| 0D prepare | track, arg 1 frame, arg 2 seek value (both 0: just open the track) | none | 00909b88, 00909ae4 |
| 11 seek value | track, arg 1 frame; disc only | seek value or 0 | `media_get_seek_value` 0090a1c8 |
| 0F / arg 1 = 1 | | 1 if MD's GIO28 is low | `media_get_md_gio28` 0090a010 |
| 10 / function 2 | file service | 1 = card present, 0 = none | `media_get_card_presence` 00909be8 |

Command 08 (album title) exists on MD but SC never sends it. Commands without an answer are not checked in any way.

**Seek value** (0D, 11): the byte position in the MP3 file of the MP3 frame that covers the wanted CD frame minus 20, from MD's index of frames it has already
decoded (md_app 0092f500, 0092f93c). SC stores it with each cue point, so that a jump into a variable-bit-rate file does not have to walk through the file.
For a card SC neither asks for it nor sends it.

### 2.2 Timing and errors

* An answer is awaited for 500 ms, plus 1 s if MD holds its busy line (GIO6) low. SC tries 5 times, so a silent MD blocks it for 2.5 to 7.5 s per question. After that the
  caller gets `0xffffff` ("no answer"): status keeps its old value, counts become 0, lengths unknown.
* Audio: SC waits 4 s from the request. While MD signals busy the limit is renewed; it ends 100 ms after busy goes away (`play_rx_task` 00909700).
  Measured: 102 ms after busy ended, 4.0 s when MD was idle throughout, no limit at all while busy stays on [sim]. **MD must therefore keep the busy line
  active while it decodes, or never pause for more than 4 s.** Stock MD does this in its main loop (md_app 009305a0: disc player or SD player active, or
  send ring not empty).
* A request that ends early is repeated with the next pass, starting at the first missing frame; SC plays on from its buffer meanwhile.

### 2.3 Dialogue when a card is selected or inserted [sim]

```
01 (card)                    once, when the switch is moved or at power-up
00 (card)                    every 600 ms until the answer is 0
0C                           id number
07                           number of albums
0D (album 0, track 0)
09 (album 0) ... 09 (last)   one after the other
0B (album 0, track 0)        length
0A (album 0, track 0)        title
0D (album 0, track 0)        again (SC has just forgotten what was prepared)
05 (album 0, track 0, 0, 150)
```

For a disc 03 is sent between 0C and 07, and for an audio CD 0B with track 999 before the length of track 0. If 07 answers 0, the dialogue stops and the display
shows NO SD AUDIO TRACK (NO CD AUDIO TRACK for a disc).

Semaphore 11 is held from 0C to the last 09, so the display stands still during that time. MD should have everything ready before it reports 0.

### 2.4 Reading audio

* One request at a time, at most 150 frames (2 s). SC sends no stop: a new 05 replaces a running one.
* Playing forward from a card or MP3 disc, SC asks for 150 frames whenever 650 or fewer are buffered ahead. With more than that it first fills behind the position in steps of 75,
  up to 650 frames; where nothing more can be read there, it goes on forward up to 800 frames (10.7 s). An audio CD is filled in both directions in turn.
* Measured on a card, playing from the start of a long track [sim]: 150 frames at a time from 0 to 900, then 130, 76, 76, 101, and from then on 150 frames every 2 s, with 500 to 650
  frames (7-9 s) in hand.
* Blocks are always sent in ascending order, also when SC reads backwards: `1425 + 75`, then `1350 + 75` [sim].
* A request never crosses a track end. Nor does it cross an album end: after the last track of an album SC buffers nothing more and starts the next album afresh.
  That leaves a gap until 150 frames have arrived, 0.65 s in the simulation with an MD that delivers 8 times faster than real time.
* A request for one frame is sent as two (MD's filling of missing frames leaves out a single one).
* 0D is sent before the first 05 of a track unless SC believes that the track is prepared. After the card was used for files SC sends 0D again and
  positions anew (`play_job_reload_position`), but only if the switch is on SD.

Every frame comes with a tag that must match the request exactly (`play_rx_frame` 00002268), otherwise it is dropped:

| Tag word | Content |
|---|---|
| +0 bits 24-0 | the track id of the request, **including bit 24 for the card** |
| +0 bits 27-26 | sample rate of the source: 0 = 44.1 kHz, 2 = 32 kHz, 3 = 48 kHz; selects the output filter |
| +0 bit 30 | silence after the end of the track. Its first frame number is taken as the track length, **only on an MP3 disc** (00903e68) |
| +0 bit 31 | error, audio is silence. SC stops, sets property 5E and shows TRACK ERROR; for all sources |
| +4 | frame number, counting up by one from argument 1 |

### 2.5 Lengths and titles

| MD's answer to 0B | What SC does for a card [sim] |
|---|---|
| exact length | plays 0 to length - 1, then the next track |
| too short | cuts the end off |
| too long | plays silence for the rest |
| FFFFFF (unknown) | goes on asking for audio for ever, an end marker in the tags is ignored |
| 0, later the length | asks up to 101 times in a row, then uses the length. Usable while MD is still working it out, but blocks playback control meanwhile |
| always 0 | asks 101 times at every position update (42,000 commands in 11 s in the simulation); never do this |

For a plain MP3 file the length is `round up(samples x 44100 / rate / 588)`. MD's decoder gives 1152, 1058 or 1586 samples per MP3 frame for 44.1, 48 and 32 kHz, so
`number of MP3 frames x 1152 (1058, 1586) / 588`. A constant bit rate gives the number of frames from the file size; a variable one needs the Xing/VBRI header or a
walk through the file. SC asks for a length when the *previous* track is buffered to its end (up to 10 s before it is needed) or when the user jumps there, and
keeps it until the album changes. SD-Audio uses playing time in ms x 75 / 1000 (md_app 009069c4).

Titles: SC asks for the title of the track that is *heard*, which can be another one than the file MD is reading. MD should therefore keep titles in memory. If the first
byte is FF the title counts as missing and SC asks again at every position update, **about 62 times a second** [sim]. An empty text (first byte 0) is asked once.
The display uses 32 characters.

### 2.6 Id number (0C)

SC uses it as the key under which it stores panel data (cue points and settings, up to 50 media) together with the media type (0091bc7c). For a card it is also taken apart:
bits 0-21 are the total playing time in seconds (00908490). Stock MD sends number of tracks << 22 | seconds (md_app 009075b8). Plain MP3 can use the same form. The number
should not change while the files stay the same; otherwise saved cue points are not found again.

### 2.7 Limits

| Item | Limit | Why |
|---|---|---|
| tracks per album | 999 (numbers 0-998) | table 012e7e30 has 999 words; track number 999 marks an empty ring slot |
| albums | 999 | table 012e8dcc has 999 words, followed by the job queue |
| frames per track | 31 bits; display stops at 99:59 (450,000 frames) | 00924ef0 |
| total time | 22 bits of seconds; display stops at 100 hours | 00908490, 00924ef0 |

Exactly 999 albums and 999 tracks work [sim]. Beyond that: with 1003 tracks, track 999 got the length 1003 (it read the track count of album 0) and stayed silent, and going to track 1002 overwrote the track count
of album 3 [sim]. On an MP3 disc `play_info_mark_lengths_unknown` (00908624) writes one word per track without a check: more than 1998 tracks in one album would overwrite the
job queue. The stock MD keeps at most 1997 entries, which just avoids it.

### 2.8 Two ways to present plain files

| | As the card (recommended) | As an MP3 disc |
|---|---|---|
| How | answer the commands with bit 24 set | answer the commands without bit 24 and type 1 while no disc is in |
| Switch position | SD | CD |
| Track lengths | needed in advance | not needed, end marker is enough |
| Display | track number, time, remaining and total time | also album number, but no remaining and no total time |
| After sample pads or panel data used the card (0091894c) | SC prepares and positions again | SC does not know that its source was interrupted; MD must reopen the file itself |
| Disc slot | not affected | SC closes the shutter while MD reports 0, so a real disc goes in only after EJECT |

Mixing SD-Audio and plain files on one card is possible in the first form (inferred): SC only sees albums.

## 3. How SC treats the three sources

`play_source_type` (2f2) rules the engine, `play_info_disc_type` / `play_info_medium` the info block, property 2 the display and the panel.

| | Audio CD | MP3 disc | Card |
|---|---|---|---|
| property 2 / source type / disc type | 0 / 0 / 0 | 2 / 1 / 1 | 1 / 2 / FFFFFF |
| Track lengths | asked | never asked except track 0 of an album (answer FFFFFF); found from the end marker | asked, must be exact |
| Total time | from MD | 0 | bits 0-21 of the id number |
| Title | not asked | asked | asked |
| Search speed [sim] | 16x, faster 64x | 8x, 32x | 8x, 32x |
| Search range [sim] | whole album | forward to the start of the next track, where it waits until the key is released; backward to the start of the track | whole album |
| Audio per search step | 25 frames | 35 | 35 |
| Reverse play across a track start [sim] | goes on in the previous track | stops at the start | goes on in the previous track |
| Ready to play after | 26 frames | 150 (reverse at frame 0: 150 ahead) | 150 |
| | | in all cases less when the album ends or begins before that | |
| Ring filling (00904ea4) | forward and backward in turn | forward first | forward first |
| Cue bank filled from the medium while playing (009046f0) | yes | no, only from the ring | yes |
| Jump to a cue point [sim] | position only | with seek value | position only |
| Tempo range | 8, 16, 33, 50 % | 8, 16 % | 8, 16 % |
| Display | track, total and remaining time | track, album, totals; no remaining time | track, total and remaining time |
| "Track ending" warning | last 30 s | last 7 s | last 30 s |

The panel limits the tempo range after the message `90 28 7F` (009381d0).

## 4. Media state machine

`play_info` holds two states, disc (+0) and card (+4), each 0 ready, 1 loading, 2 none, 3 busy. `play_job_background` polls every 300 ms, disc and card in turn, so each one
every 600 ms (608 ms [sim]).

* **Card** (`play_poll_card`): lid open -> 2. Card selected -> command 00. Card not selected -> only "is a card there" through the file service (0 or 2).
* **Disc** (`play_poll_disc`): command 00, also while the card is selected. It also drives the shutter: open at state 2, or at 1 while the disc-in-slot sensor (GIO2) is on; else closed.

`play_update_media_state` (00908f34) looks at the selected medium only:

| State | Action |
|---|---|
| 0 | first time: read the medium (2.3), report it (property 400B = 1) |
| 1, 3 | nothing visible. Playback goes on if the medium was already read |
| 2 | first time: pause, wait for the running request, reset the engine (ring, cue banks, position), report 400B = 0 |

| Event | What happens |
|---|---|
| Card pulled out [sim] | at the next poll, within 0.6 s, MD's answer 2 ends playback. SC sends MD nothing |
| Lid opened (panel switch 5C, property 4007) [sim] | same, without asking MD: the card counts as removed at once |
| Card back, or lid closed [sim] | the whole dialogue 2.3 except 01. Even if MD never reported a removal, everything is asked again |
| Switch moved [sim] | 400B = 0, running read request awaited (not cancelled, 0.5 s in the test), 01 with the new medium, then polling until 0 |
| EJECT (00907ab8) | shutter opened, 02 with argument 1, disc state set to 2 at once |
| Last track of the last album ended | event 1; TURNTABLE mode starts again at album 0 track 0, CD PLAYER mode stops (009100e0) |

What the main task does with a new medium: property 400B -> 009100e0 -> `play_ack_media(1)` -> next `play_publish_state` sends the player to album 0, track 0.

## 5. Tasks and jobs

| Task | Entry | Work |
|---|---|---|
| 1 main | 0093c1e4 | keys and display; queues jobs with the `play_req_*` functions; `play_publish_state` in every pass |
| 2 playback | 0090b5c0 | runs the jobs one by one; when the queue is empty it queues `play_job_background` |
| 3 receiver | 00909700 | takes the audio of one read request from the DSP link into the ring |

All have priority 3 and share the processor in 1 ms slices (`tick_rotate_tasks` 009062b8). A key message raises the main task for 10 ms and the playback task for 50 ms to priority 2
(00906a14).

**Job queue** (0090b414-0090b940): 256 slots, 255 usable, each a function and two arguments; semaphore 1 guards it, 2 counts, 3 tells a waiting caller that the queue was emptied or the task went to sleep. A full queue makes the caller wait up to 2 s,
then the job is lost. `play_req_suspend` / `play_req_resume` stop and wake the playback task around file access; `media_lock` / `media_unlock` reserve the link and the receive FIFO for
the file service.

| Semaphore | Use |
|---|---|
| 1, 2, 3 | job queue, see above |
| 9 | a frame may be stored for the current request; taken by `play_rx_abort` |
| 10 | DSP receive FIFO |
| 11 | `play_info` |
| 12 | MD serial link |
| 13 | start signal for task 3 |
| 14 | read request running |

`play_job_background` (0090783c) does one eighth of its work per call: 0 poll media, 2 `play_read_schedule`, 4 `play_update_position`, 6 fill cue banks, odd: beat detector.

**One read request:** `play_read_schedule` chooses the range -> `play_rx_request` (0D if needed, 05) -> clears the slots -> `play_rx_begin` -> task 3 stores matching frames -> `play_rx_status` 0 or FFFF ->
the next `play_read_schedule` adds the frames to `play_ahead` / `play_behind`. Forward requests are also booked while they run.

## 6. The info block `play_info` (1f0, 0xb0 bytes, semaphore 11)

| Offset | Content | Offset | Content |
|---|---|---|---|
| 00 / 04 | state of disc / card | 4a | medium accepted by the main task |
| 08 | selected medium: 0 disc, 1 card | 4e / 50 | direction lever / direction in use |
| 0c | id number | 52 / 60 / 74 | search active / speed / at limit |
| 10 | disc type | 54 | ready to play |
| 14 / 18 | albums / current album | 56 | loop on |
| 1c / 28 | tracks in the album / current track | 58 / 5a | card access indicator / card enabled (lid) |
| 20 / 24 | first / last track a search may reach | 5c | error in the current track |
| 2c | tracks in all albums | 5e | auto cue threshold |
| 30 / 34 | track length / position in frames | 64 / 68 / 6c / 70 | search track / its length / frame / time of last step |
| 38 | total time in frames | 76-82 | event flags, see section 7 |
| 3c / 40 | lowest / highest speed allowed | 84 / 88 | album and track of the cached title |
| 44 / 46 / 48 | medium read / has albums / reported ready | 8c | title, 32 characters and 0 |

Beside it: `play_info_cue_points` 012e7ddc (7 x 12 bytes), `play_info_track_lengths` 012e7e30 (999 words, current album), `play_info_album_track_counts` 012e8dcc (999 words).

## 7. Properties written by `play_publish_state` (00906c44)

| Id | Value | Id | Value |
|---|---|---|---|
| 0002 | type: -1 nothing playable, 0 audio CD, 1 card, 2 MP3 disc | 005D | tracks in all albums |
| 0003 | id number | 005E | track error |
| 0004 / 0005 / 0006 | album / track / frame | 400B | medium ready |
| 000A | BPM x tempo (property 8, 10000 = normal) | 400D | ready to play |
| 0056 / 0057 / 0058 | albums / tracks in the album / track length | 400F / 4010 | disc / card present |
| 005B | total time in frames | 4004 | event, below |

| 4004 | Meaning | Flag |
|---|---|---|
| 1 | end of the last album | 26a |
| 2 | auto cue search started | 26c |
| 3 | filled cue banks changed, mask in 012ea9a4 | 26e |
| 4 | auto cue point found | 268 |
| 5 | track error | 5E changed to 1 |
| 6 | loop left | 272 |

## 8. Units and arithmetic

| Quantity | Unit |
|---|---|
| positions, lengths, requests | frames of 1/75 s |
| `main_get_ticks` | **2 ms**; `dly_tsk`, link timeouts and the key boosts count in 1 ms |
| speed | 1/2048 of normal speed (0x800 = 1.0x), negative = reverse |
| search | position += ticks x speed x 150 / 1000 frames (009089f4), i.e. `speed` times normal; halved for MP3 disc and card on input |
| ring address | 00f8a89c + 2352 x ((frame + `play_ring_top`) mod 1500) |
| tempo (property 8) | 0.01 %, 5000-15000 |

## 9. INSTANT CHANGE

Property 1C, key 100F. It does not touch the audio path: `platter_set_mode` (009065a8) is called with follow = 0, so that `platter_speed_update` uses the nominal speed at once
instead of the measured platter speed. PLAY/PAUSE and a change of direction arm it (0091184c); FREE WHEEL and CD PLAYER mode switch it off. The lamp flashes while `platter_is_following` returns 0 (009129b0); in that time the hand has no effect on the sound. The platter takes over when it has reached the
speed, at the latest after a number of platter messages: 62, or (step x 62 - 63488) / 1024 for speed steps above 0x800.

## 10. Stored data, versions and going back to the stock firmware

* This part stores nothing in EEPROM, flash or on the card.
* SC and MD do not compare versions here. The two functions that ask MD's version word (00909f30, 00909fa0) are never called. An MD with new code works with the stock SC as long as section 2 is kept.
* Stored panel data are looked up by media type and id number. Data saved for plain MP3 cards stay stored after going back to stock and are simply not used, because the stock MD never reports those numbers (inferred).
  Entries of SD-Audio cards stay valid if new code keeps the stock id number for them.

## 11. Card size

Nothing in this part depends on the size of the card. Track ids, frame numbers and lengths are not byte addresses. The only byte value is the seek value, and it is not used for a card.

## 12. Dead code and defects

**Never called** (no reference in code or data): 00905978, 00905d24, 00905fcc, 0090612c, 00906438 (and so 00905854), 009066a8 (and so 0090750c), 0090692c (and so 00907780), 00906984 (and so 00908d38, 00908d78),
00908c04, 00908ca4, 00908cdc, 00908ec8, 009092d4, 009093f4, 009096b8, 00909f30, 00909fa0. Branch `mode != 0` of 0090783c is unused.

**Defects**

1. No limit check on album and track counts (2.7).
2. A missing title is asked for again without pause (2.5).
3. A track length of 0 is asked for again without pause (2.5).
4. `play_select_medium` and the "no medium" case wait for the running read request instead of cancelling it (00902354). If MD keeps its busy line on without sending, SC waits for ever (2.2).
5. `media_lock` (00906bc0) polls two semaphores in a tight loop at full processor load until both are free.

## 13. Test harness

[`sc_sim.py`](../emulators/sc_sim.py) can check a new MD design before it exists in C: describe the card as `Medium("sd", [[(frames, title), ...], ...])`, start `Sim(MD(card=...), card_selected=1)` and read `md.log` (commands with
time and answer), `played()` (what the DSP really played) and `prop` (what the display gets). `t1_mount.py` shows the dialogues, `t2_play.py` plays a whole card, `t3_limits.py` lengths, titles and limits, `t4_events.py`
removal, switching, late data, search and cueing, `t5_reverse.py` reverse play, `t6_more.py` search across tracks and the steady request pattern, `t7_max.py` the largest card. A run of 35 s playing time takes about 25 s.

## 14. Corrections to earlier documents

* `docs/protocols.md`: command 11 is understood, see 2.1. Command 0D takes that value as argument 2. The id number of command 0C is confirmed as the key for panel data. Command 08 is not used by SC. The title answer has 32 bytes and no result word.
* `docs/protocols.md`, media type: for the card MD's type (0) is never asked for.
* STATUS.md "application tick 1 ms" is the kernel's time; `main_get_ticks`, which the timeouts of this part use, counts 2 ms.
* Names proposed here: `play_rx_begin` for 00909cb8, because `play_rx_start` is already the variable 012eaadc.

## Open questions

* How long MD may take in practice: each command 09, 0A and 0B costs at least 1-2 ms on the link plus MD's main loop. For cards with hundreds of folders the display pause in 2.3 should be measured on the unit.
* Whether the display code copes with every character that can occur in file names (00924c2c, 00924db4; not part of this range). Stock MD replaces everything outside ASCII by spaces (md_app 00906b04).
* The purpose of the flag at 270 and of `play_info_drive_ready` (23c), which are written but never read.
* What MD's GIO28 is connected to. SC only uses it to choose the speed window for locking to the platter.

## Corrections by the second reader

* **sc_app 00909700 (section 2.2)** (wrong): MD must keep the busy line active while it decodes, or never pause for more than 4 s.
  **Correct:** Without the busy line the whole request must be finished 4 s after it was sent. Arriving frames do not extend the limit. Once busy has been seen, the limit is 100 ms after it was last active.
* **section 2.5 (track length for a plain MP3 file)** (wrong): The length is round up(samples x 44100 / rate / 588).
  **Correct:** Use floor(MP3 frames x 1152, 1058 or 1586 / 588). The first formula is always at least one sector too long, and about 0.04 % (48 kHz) or 0.1 % (32 kHz) too long because MD's converter rounds down. SC then plays silence at the end of every track: about 0.3 s for 5 minutes at 32 kHz.
* **sc_app 00909700** (wrong): play_rx_task gives up 4 s after the start, or 100 ms after MD's busy line went idle, whichever applies last.
  **Correct:** The busy line replaces the 4 s limit, also when that makes it shorter. A gap of more than 100 ms in the busy signal ends the request.
* **sc_app 00908778 (section 2.3)** (wrong): Semaphore 11 is held from 0C to the last 09, so the display stands still during that time.
  **Correct:** It is held until 0B for album 0 track 0 has been answered, including up to 101 repeats if the answer is 0. The length of the first track must be known before MD reports status 0.
* **md_app 00927960 (section 2.7)** (wrong): The stock MD keeps at most 1997 entries, which just avoids the overflow in play_info_mark_lengths_unknown.
  **Correct:** Stock MD allows 1998 entries but at most 999 tracks on a disc. An album can never have more than 999 tracks, so SC's table of 999 words is not exceeded at all.
