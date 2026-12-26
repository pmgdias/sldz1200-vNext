# sc_app 0093ce94-00944770: settings screens, start-up, DATA ERASE, panel UART, DSP program change, kernel

> Working notes of one analyst. Checked by a second reader; the corrections are at the end. See [the overview](README.md).

Addresses are `sc_app` run-time addresses unless marked otherwise. Names are those of `sc_misc.csv`; `prop_*`, `panel_*` and `cfg_*` come from `sc_state.csv`, `pad_*` from
`sc_menu.csv`, `play_*` from `sc_play.csv`. Screen numbers, property numbers, link commands and register contents are hexadecimal, counts and times decimal.

How claims are marked:

* **[emu]** measured by running the firmware's own property system, listeners, key handler and screens in an emulator. The kernel, the LCD transfer,
  the MD link and the player were replaced, so times come from the program's own counters, not from processor load.
* **[SM]** / **[OM]** service manual / owner's manual. **(inferred)** my reading, not proven.
* No mark: read in the code.

## 1. In short

* Five screens live here: start-up (10), AUTO CUE LEVEL (17), SAMPLE PADS PLAY MODE (18), FUNCTION (1D) and DATA ERASE (1E). **17 and 18 are finished but no code opens them**; FUNCTION and SAMPLE EDIT
  took over their jobs. An even older DISPLAY screen (0093ce94) is not in the screen table at all.
* **DATA ERASE deletes one item**: a sample pad, a cue pad, or both loop points together. It works on memory and on the EEPROM record of the current medium. It never touches the card.
* It stops the player, all playing pads and the loop before it erases, whatever is being erased.
* Settings (contrast, display angle, auto cue on/off) are stored at once with every step. The auto cue **level** is not a setting of the unit; it belongs to the medium.
* The SC DSP has two programs. The second one is loaded only while sample pads are saved to the card; during that time the unit cannot play.
* `dma_copy` never returns if the length is not a multiple of 4. This matters to anyone who wants to reuse it.
* Nothing here depends on card size, on MD's firmware version or on MP3 bit rates.

## 2. What a screen looks like to a programmer

The property system is described in `sc_state.md`, section 3. A screen is one function in `prop_screens` (002384bc, 32 entries, index = property 3001):

```
int screen(uint id, int value)      id: bits 0-15 number, 16-23 flag, 24-31 writer (screens use 06)
```

| Message | value | What the screens here do |
|---|---|---|
| 3000 | 0 | once at start-up, to every screen: set variables |
| 3001 | own number | open: claim the LCD keys, draw, start the timer |
| 3002 | own number | close: stop the timer, clear variables |
| 3012 | number of the next screen | "may I close?" A negative return value refuses. All five screens allow it |
| 300D / 300E / 300F | 0 | timer has run out (unit 96 ms). The same message arrives with the start value when the timer is set, so test for 0 |
| 1000-102F | not 0 pressed, 0 released | keys, after the general key handler 0090eb58 has already had them |
| 0000-006F | new value | a setting changed: redraw |

Building blocks:

* `0090ce94(1)` claims the four keys under the LCD (1021 +, 1022 -, 1023, 1024). Without it 0090eb58 uses them for search and track skip. The listener 0090e728 gives them back when any screen closes.
* `ui_draw_softkey_bar(style)` draws the key legend, `lcd_update` (0093621c) shows the picture. Style 4 is `- +`, 12 is `YES NO`, 1/5/6/7 are arrows and `- +` for the four display angles.
* `0091edb0(id)` after a key press asks for automatic repeat of that key.
* `prop_set(06003001, 11)` returns to the main screen. `00931658(code)` shows a message for 1.9 s and then the main screen; `00931630(code, screen)` returns to another one.
  Codes used here: 0 COMPLETED, 1 FAILED.

Slots 15 (empty function 00944708), 17 and 18 can be replaced by new screens without touching anything else. Slot 15, opened by hand, draws nothing and stays on until another screen is opened [emu].

## 3. Start-up

| Step | Function | What it does |
|---|---|---|
| kernel | `kernel_start` 00943cfc | fault vectors, log, tasks, semaphores (all 0), interrupt table, 1 ms timer, then `main_task` |
| 1 | `uart0_init` 0093fec4 | link to the panel processor, 31250 baud |
| 2 | 00937670 | keys held at power-on -> power-on mode (`sc_drv.md`) |
| 3 | `main_init_system` 00942a08 | C heap and its lock, LCD and task 4, `dsp_init`, link to MD, `dac_init`, EEPROM size, `dma_init` |
| 4 | `main_init_drivers` 009429e8 | settings block from EEPROM (mode 6 fills the EEPROM with FF first), player and tasks 2 and 3 |
| 5 | 0091a2e4 | all properties to their defaults, then contrast, angle and auto cue from the settings; lamps off; panel patch (1.6 s); switch positions |
| 6 | `main_init_late` 009429b8 | pad memory, message 3000 to every screen, then screen 2 (mode 1), 4 (mode 7), 5 (mode 8) or 10 (all others) |
| 7 | main loop | first pass draws the start-up screen |

**Screen 10** (`ui_startup_screen` 0093d40c) [emu], times from the first picture:

| Mode | Sequence |
|---|---|
| normal | six 128x128 pictures (`ui_startup_frames`, order 0, 4, 1, 2, 5, 3) of the platter edge turning, at 0 / 0.59 / 1.27 / 1.94 / 2.61 / 3.28 s; "DZ1200" banner at 5.0 s; main screen at **6.75 s** |
| 6, SAMPLE PADS 1 + 4 [OM] | INITIALIZED; timing as above |

The player already works behind the animation. To shorten the start, change the timer values 7 (per picture), 12 hex (after the last picture) and 12 hex (banner) in 0093d40c.

## 4. FUNCTION screen (1D), contrast and auto cue level

`ui_function_screen` 0093e3a0, `ui_function_draw_items` 0093e194. All of this was run [emu]:

* Opens after DISPLAY ANGLE/FUNCTION has been held for 2.0 s (0090e728). The release of that same key is ignored; the next one closes the screen.
* Key 1024 selects AUTO CUE LEVEL, 1023 selects CONTRAST. The legend arrows change with the display angle, the keys do not.
* CONTRAST is property 0D, 0-99, shown as 1-100, default 44 (shown 45). A held key repeats after 1.2 s, then every 0.19 s.
* AUTO CUE LEVEL is property 1E, 0-7 = -36, -42, -48, -54, -60, -66, -72, -78 dB, default 4 = -60 dB. **`+` raises the level in dB, so it lowers the number.** It takes effect at once (`play_set_auto_cue`).
* Closes 4.8 s after the last key. There is no cancel: every step is already active and stored.
* The four backgrounds (`ui_function_backgrounds`) and legends are chosen by display angle.

**Display angle.** A short press changes property 0E by 1 when the key is *released* (0090eb58), 0-3 = 0 / 90 / 180 / 270 degrees. Holding the key for more than 6.8 s lets the FUNCTION screen
time out first; the release then turns the display by 90 degrees [emu].

### What is stored where

| Item | Property | EEPROM | Stored when |
|---|---|---|---|
| contrast | 0D | 1FF0, 32 bits | next main loop pass after each step |
| display angle | 0E | 1FF4, 32 bits | same |
| auto cue on/off | 1D | 1FF8, 32 bits, and in the record of the medium | same |
| auto cue level | 1E | only in the record of the medium, 3 bits | same, if a medium is ready |

* The whole 16-byte block is written each time; the last word stays FFFFFFFF. Holding `+` for 3 s gave 11 steps and 11 writes [emu].
* There is no checksum. A value out of range (0091a1c0) is replaced by the default, each one separately, and the corrected block is written back in the first main loop pass [emu].
* After a restart the auto cue level is -60 dB until a known medium is inserted, then it is what was last used with that medium [emu].

## 5. Play mode of the sample pads

| Value | Text (`ui_pad_mode_draw` 00940048) | Pad pressed while it plays (00929890) |
|---|---|---|
| 0 | ONE SHOT & REPLAY | starts again |
| 1 (default) | ONE SHOT & STOP | stops |
| 2 | LOOP | stops |

The user sets it in SAMPLE EDIT (screen 16, 0092f190), which calls the drawing function here. `+` moves to the next mode, `-` to the previous one, both stop at the end of the list.
`pad_edit_set_play_mode` changes an edit copy; the mode counts only after `pad_edit_store`, that is after the user has confirmed the edit.

Screen 18 (`ui_pad_mode_screen` 009401cc) is the older version. Opened by hand it shows the mode of the pad that is held at that moment and closes when the pad is pressed again, but it changes only the
edit copy and never stores it, so it would have no effect [emu].

## 6. DATA ERASE (screen 1E)

### Opening

0090e728 opens it when a key has been held for 2 s and there is something to erase: SAMPLE PAD (property 14-17 not 0), CUE PAD (point set), LOOP IN or OUT (at least one point set). The key number goes
to property 5A and makes the lamp of that key blink, for the loop both lamps. A sample pad starts playing when it is pressed, before the question appears [emu]. A pad recording that is still running is
ended when the screen opens.

### What is erased

`-` = YES. First `ui_erase_stop_playback` (00940600) stops every playing pad, the player (property 0 = 0) and the loop (property 23 = 0). Then `ui_erase_selected` (009406c4):

| 5A | Item | Written | What follows |
|---|---|---|---|
| 1002-1005 | sample pad 1-4 | 14-17 = 0 | `pad_erase` 009299a0: length 0, level -3 dB, mode ONE SHOT & STOP; pads stored behind it in memory move down by DMA, the free area grows [emu] (pad memory: `sc_menu.md`). Lamp off. Files on the card stay |
| 1007-100A | cue pad 1-4 | album 0, track 0, frame -1 (2B-2D, 2E-30, 31-33, 34-36) | lamp off; 10 bytes of the EEPROM record become `00 00 00 FF FF FF 00 00 00 00` [emu] |
| 101D, 101E | loop | 23 = 0, 24-26 and 27-29 empty | **both points, whichever key was held**; both lamps off; 16 bytes of the EEPROM record [emu] |
| 1006 and others | none | nothing | FAILED. Cannot happen with the keys, because only the ids above open the screen |

* Then property 5A = 0, COMPLETED for 1.9 s, main screen. The player stays stopped.
* The EEPROM is written in the same main loop pass, but only while a medium is ready and the rear switch is on TURNTABLE (`panel_on_property`).
* The player is not told about an erased cue pad [emu]. The audio of that bank stays in SDRAM, but the keys no longer offer it.
* Offsets in the record of a medium (EEPROM 166 + 9C x record): LOOP IN +00 (10 bytes), LOOP OUT +0A (6), CUE PADS 1-4 +10, +1A, +24, +2E (10 each).

### Not erased

Cue bank points, auto cue settings and effects have no erase function. They can be overwritten, and the initialise start removes them for all media.

### Leaving without erasing

`+` = NO, REALTIME REC, CD EJECT and a change of the PLAY SELECT switch (property 12). REALTIME REC and CD EJECT also do their normal job, because 0090eb58 gets the key first. All other keys work
normally and leave the question open. **There is no time-out**; it was still open after 30 s [emu].

### For comparison: initialise start (SAMPLE PADS 1 + 4 at power-on)

Fills all 8 KB of the EEPROM with FF (four writes of 2 KB, more than 3 s). Result [emu]: contrast 45 as shown, angle 0, auto cue off, level -60 dB, no data for any of the 50 media. The first main loop
pass writes the settings block again. Flash and card are not touched; sample pads are lost at every power-off anyway.

## 7. DSP program change

| Program | Section table | Size | Use |
|---|---|---|---|
| `sc_dsp_fx` | 0021396c | 20 sections, 15049 words | player and effects; loaded at start-up |
| `sc_dsp_mp3` | 0020c274 | 18 sections, 20182 words | sends sample pads to MD while they are saved |

| Function | Use |
|---|---|
| `dsp_switch_reset` 00941e10 | step 1: DSP into reset, then it waits in its boot ROM |
| `dsp_switch_load(p)` 00941e40 | step 2: 0 = `sc_dsp_fx`, 1 = `sc_dsp_mp3` |
| `dsp_switch_start` 00941e1c | step 3: INT0 pulse starts the program |
| `dsp_init` 00941eac | start-up: clocks, GIO8-13 as serial port to MD, `sc_dsp_fx` |

**Trap:** `dsp_switch_load` does nothing if the program is already marked as loaded (`dsp_program` 018ccb24). `dsp_switch_start` then does nothing either, and the DSP stays in its boot ROM. So reset + load of the
*same* program + start leaves the unit silent. The shipped code never does this. Use `dsp_init` to restart the player program.

Saving pads (009163ac, main task):

1. 00913fe8: wait 200 ms; with interrupts locked reset, load(1), start; link command 10/16 (MD loads its receiver), up to 3 x 3 s. On failure back to `sc_dsp_fx`.
2. The pads go out through the DSP (009161e4).
3. 00913ed8: wait 200 ms; reset with interrupts locked; command 10/19 (MD holds its DSP in reset); load(0), start; command 10/1A (MD loads its MP3 decoder again).
4. The new program starts with its own defaults, so SC writes everything again: position or medium (`play_req_reload_position`, `play_req_select_medium`), pads (`pad_dsp_restore`), pitch lock (0093230c),
   effects (009322d0).

Loading takes 60516 and 81015 ARM instructions [emu], so at least 1.1 and 1.5 ms at 54 MHz with interrupts locked. The real time is longer because of flash and host port wait states.

## 8. Link to the panel processor (UART0 driver)

| Item | Value |
|---|---|
| Speed | 31250 baud, divisor 107 (54 MHz / 16 / 31250 - 1) [emu] |
| Receive | interrupt 000036f8 -> 1024-byte ring -> `uart0_rx_ring_get` (locks interrupts) -> `uart0_recv_msg` |
| Send | `uart0_send_msg(status, d1, d2)` -> 1024-byte ring -> `uart0_tx_flush` waits while the FIFO is full. No interrupt, no lock: **main task only** |
| Message | MIDI format: status 80-EF and one (C0, D0) or two data bytes. A data argument of 80 or more is not sent, which gives shorter messages |

`uart0_recv_msg` returns the address of three bytes that stay valid until the next call, or 0. It keeps the running status, ignores F8-FF and forgets the status after F1-F7 [emu].

Messages of the form F0 ... F7 are lost on reception: the collecting code exists (255 bytes, 018cb974), but the flag that switches it on is only ever cleared. A test message `F0 01 02 03 F7` vanished and the
following normal message arrived correctly [emu]. No message of this form from the panel is known. One changed instruction switches the collector on: 0093fe34 from e5c4c002 to e5c40002. Then
`uart0_recv_msg` returns 018cb974 with the whole message and its length in 018cb924; messages above 255 bytes are dropped [emu]. The caller must then recognise F0 as first byte.

## 9. DAC, DMA, timer

**DAC.** `dac_init` (0094380c) is the only place that programs IC33. SERIAL1 (30280) drives MC and MD, GIO31 is ML [SM]. By the PCM1716 data sheet (Burr-Brown SBAS080, <https://www.mikrocontroller.net/attachment/736/pcm1716.pdf>, pages 9-11) the four words mean:

| Word | Register | Meaning |
|---|---|---|
| 0782 | 3 | output is muted after 65,536 bit clocks of digital silence; 44.1 kHz for de-emphasis; sharp filter; LRCK low = left; right-justified data |
| 0400 | 2 | 16 bit, normal operation, no de-emphasis, no soft mute |
| 02FF | 1 | right level 0 dB, but without the load bit |
| 01FF | 0 | left level 0 dB, with the load bit |

The missing load bit for the right channel has no effect, because 0 dB is also the value after reset. Whoever wants to change the level here must set bit 8 in both words. The parts list names PCM1734EB and
PCM1716ET2 for IC33; that both take the same words is inferred from the single set in the program.

### Outputs

From the service manual (audio output diagram on its page 25, schematic of the MAIN board) and the data sheets of the TC9271 and the PCM1716. Nothing of this was tried on the unit.

* DAC (IC33) and digital output chip (IC4, TC9271) get the same three lines from serial port 0 of SC's DSP: data, bit clock, LRCK.
* **LINE OUT and headphones always carry the same signal.** The volume control of the headphones is connected to the line that feeds the LINE OUT amplifier. The mute signal acts on both.
* **DIGITAL OUT** passes a gate (IC15) that GIO0 opens. `gpio_set_digital_out` (0093c70c) is called with 1 when the disc is selected (00910bd4) and with 0 when the card is selected (00910c14), whatever is on the card. The service test switches it on, too (0092be40).

**A different signal on DIGITAL OUT** seems possible *(inferred)*. Each sample has a slot of 32 bits, and today the sound is in the last 16:

* The TC9271 is wired to read only the last 16 bits before LRCK changes (IS1 and IS2 high, `don't care` before them). The firmware cannot change this.
* The DAC's format is set by register 2. With IW1 = IW0 = 1 (0418 instead of 0400) it takes the first 24 bits of the slot, left-justified. So the first 16 bits can carry the signal for LINE OUT, and the last 16 the one for DIGITAL OUT.
* The DAC then reads the first 8 bits of the digital signal as its lowest 8 bits. That is a disturbance at about -96 dB.
* The DSP program has to keep the pads apart from the music, which it adds up last (6452), send them through an output FIFO of their own (70a2) and put both into one slot. The transmit buffers (3f60, 3f70) already have 32 bits for every sample. Time and memory of the DSP were not checked.

Without the digital output, music and pads could only be divided into left and right, both in mono.

**DMA.** `dma_copy(dst, src, n)` (009439b0) copies SDRAM to SDRAM under semaphore 15, in blocks of FFFC bytes, and waits until it is done.

* `n` must be a multiple of 4. With `n` = 6 the first 4 bytes are copied and the function then repeats a block of size 0 for ever, with the semaphore taken [emu]. The LCD would freeze with it.
* Overlapping areas are safe only when moving to a lower address. `pad_mem_swap_blocks` (009283e4) therefore works with two 1-second buffers.
* Users: the LCD task and the sample pad memory.

**Timer.** `timer_terminate` (00943a50) stops the system tick and is never called.

## 10. Main loop hooks

| Function | Period | Content |
|---|---|---|
| `main_background` 00942a6c | every pass | event 3011, `prop_dispatch`, `uart0_tx_flush`, `ctl_background` 00912dd8, `panel_save_changes` + `cfg_save_if_dirty`, disc shutter 00913d2c |
| `main_slot0_6ms` 00942afc | 6 ms | empty |
| `main_slot1_6ms` 00942aec | 6 ms | switches wired to SC |
| `main_slot2_6ms` 00942ad4 | 6 ms | `play_publish_state`, `uilink_poll` |
| `main_slot3_12ms` 00942b10 | 12 ms | effects 00932510 |
| `main_slot4_12ms` 00942b00 | 12 ms | calls an empty function |
| `main_slot5_96ms` 00942abc | 96 ms | timers, long press, key repeat, lamp blinking 0091ea5c; countdown 0090e560 |
| `main_slot6_96ms` 00942ab8 | 96 ms | empty |
| `main_slot7_96ms` 00942aa8 | 96 ms | calls an empty function |
| `main_slot8_96ms` 00942aa4 | 96 ms | empty |

The empty hooks are single `bx lr` instructions. Replacing that word by a branch is enough to call new code. They run in the main task, so they may use `prop_set` and the LCD, and they must not block.

## 11. Kernel and C library in this range

The code is identical to MD's; `md_kernel.md` describes it, section 17 there lists the pairs. Only for SC:

* The heap is 192 KiB (`_memory_size` 018ccb14 = 30000 hex) at 018ccb40-018fcb3f. Its only users are the EEPROM self test (4 bytes, never freed) and the printf engine (0093505c),
  which asks for the length of a `%s` text + 1 and gives it back. At most 48 bytes were in use in 36 scenarios with the complete program, and nothing behind them was touched, up to the end of the SDRAM [emu, `emu_heap.py`].
* `sprintf` is safe in one task only: `sprintf_out_ptr` (018ccb28) is a single variable outside the library lock. All callers are screens, so all run in the main task.
* 25 of the 28 interrupt handlers are empty functions (0094470c-0094476c, `inh_unused_intNN`). They do not acknowledge the interrupt.
* No code uses event flags or mailboxes.

## 12. Dead code, defects, stored data

**Never called or opened** (checked by scanning the image for pointers, branches and every write to property 3001): screens 15, 17 and 18; the DISPLAY screen 0093ce94; `dsp_select_program` 00941dac;
`uart0_send_sysex` 0093fc18; `kernel_exit`, `timer_terminate`, `define_inh`, `abort` and the kernel services marked "Not called" in the CSV.

**Defects**

1. `ui_function_draw_items`: `sprintf(buf, "AUTO CUE %s")` without an argument (0093e2e4). The text comes from address 7F, the top byte of the interrupt 22 entry, which is 0. So nothing is printed, by luck [emu].
   If the drawing code before it or the interrupt table changes, garbage may appear.
2. `dma_copy` hangs on lengths that are not a multiple of 4 (section 9).
3. Reset and reload of the DSP program that is already loaded leaves the DSP stopped (section 7); found by reading and by calling the functions, never happens in the shipped program.
4. `ui_function_screen` sets no return value. To message 3012 it answers 1023 hex, which happens to count as "yes" [emu].
5. Holding DISPLAY ANGLE for more than 6.8 s turns the display (section 4).

**Going back to the stock firmware.** This part stores only the settings block at EEPROM 1FF0 and, through the property system, the record of the medium. Neither depends on a firmware version.

## 14. Corrections to earlier documents

* `analysis/symbols/sc_app.csv`: 00912dd8 is not `main_init_drivers` (that is 009429e8); it is the controller's background job, now `ctl_background`. `md_kernel.md` already warned about this pair.
* Same file: 009441b0 is not `strlen` but the string output callback of `sprintf` (it also copies the text). The real `strlen` is 009446d8, listed there as `strlen2`.
* `sc_state.md`, table of screens: 15, 17 and 18 are never opened, like 03.
* `md_kernel.md` describes a 256 KiB heap; in SC it is 192 KiB.

## Open questions

1. Whether the PCM1734 has exactly the register layout of the PCM1716. Only the PCM1716 data sheet was read.
2. Why screens 17 and 18 were left in. They work, except that 18 does not confirm its change.
3. Real duration of the DSP loading with interrupts locked; the wait states of flash and host port are not known.
4. Which purpose slot 15 had.

## Corrections by the second reader

* **0090eb58, 00940940, 009406c4 (section 6)** (wrong): CD EJECT leaves the DATA ERASE question; 5A = '1006 and others' gives FAILED, which 'cannot happen with the keys, because only the ids above open the screen'.
  **Correct:** While a disc is playing (TURNTABLE mode, PLAY SELECT = CD), CD EJECT is refused: CAN NOT EJECT / PRESS [PAUSE] appears for 1.9 s and then DATA ERASE OK? comes back, now with property 5A = 0. YES then stops the music and shows FAILED; nothing is erased. CD EJECT cancels the question only when the disc is not playing.
* **0090eb58 (section 6; also CSV row 00940940)** (wrong): All other keys work normally and leave the question open.
  **Correct:** Two groups behave differently. SAMPLE PADS 1-4, CUE PADS 1-4, LOOP IN and LOOP OUT do nothing while DATA ERASE is open (BANK +/- as well, since they need screen 11). LOAD, SAVE, SAMPLE EDIT, DISPLAY ANGLE held for 2 s, and TYPE +/- with an effect on open their own screen and end the question; LOAD or SAVE during play show NOW PLAYING, which also ends it. PLAY, VINYL SIM, DYNAMIC FX, INSTANT CHANGE, EXIT/RELOOP, REMAIN and a short press of DISPLAY ANGLE do work and leave it open.
* **009406c4, 0091ade0, 009196d0 (table 'What is erased')** (wrong): Erasing a cue pad: 10 bytes of the EEPROM record become 00 00 00 FF FF FF 00 00 00 00 [emu].
  **Correct:** Only album, track and position are reset. Bytes 6-9 (seek value) keep their old contents, for loop in as well. The quoted bytes are right only if the seek value was already 0, that is for audio CDs. No visible effect was found, because the value is replaced when the point is set again.
* **00943900, 009286ac, 00917258 (sections 1, 9 and 12)** (unsupported): dma_copy never returns if the length is not a multiple of 4. This matters to anyone who wants to reuse it.
  **Correct:** It also matters in the shipped firmware; a user can trigger the endless loop. SD LOAD does not check the data size of a .SWV file. If that size is not a multiple of 4 and START of the pad is then moved in SAMPLE EDIT, MEMORY (or YES) never returns, with semaphore 15 taken, so the display stops too. Only power-off helps. WAV files prepared on a PC must have a data size divisible by 4.
* **0091ab14, 009194c4 (section 4, 'What is stored where')** (wrong): Auto cue level: only in the record of the medium, 3 bits. Auto cue on/off: 1FF8 and in the record of the medium.
  **Correct:** Both are in the medium table, not in the record that section 6 of the same file defines as EEPROM 166 + 9C x n. They are in the halfword at 003A + 6 x n: level in bits 4-6, on/off in bit 0.
