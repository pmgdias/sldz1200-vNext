# sc_app internal RAM code and start-up

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

Scope: `sc_app` 00000320-00003f27 (code copied to internal RAM), the start-up code at 00110000-0011024f and
00238870-00238e33. All addresses are `sc_app` run-time addresses unless stated. DSP addresses are word addresses in
`sc_dsp_fx`.

How claims are marked:

* **(emu)**: I ran the firmware's own code in an ARM emulator and compared the result.
* **(DSP)**: also confirmed in the DSP program that reads or writes the same word.
* **Inferred**: a conclusion that the code supports but does not prove.
* Everything else was read directly from the code.

## 1. Corrections to earlier assumptions

| Topic | What the code shows |
|---|---|
| UART roles on SC | SC **UART0** (30300) is the link to the panel ("UI") processor, 31250 baud, MIDI message format. The MD processor is on SC **UART1** (30380), 281250 baud, 7-bit frames. On the MD side the same frames use UART0: driver code and baud divisor are identical (md_app 00931818, 000031a0; sc_app 00938c9c, 00003e78). |
| LCD depth | The panel is **1 bit per pixel**. Only the canvas in SDRAM uses one byte per pixel, with values 0 and 1 (0000346c, emu). |
| Thumb code | There are three small Thumb fragments, at 00943644, 00943750 and 00943780. They write the SWI, FIQ and IRQ branch instructions into the vector table. |
| Function starts | 11 entries of the function list are not functions, see below. One 4-byte function at 00003930 was missing. |

Fragments that the function scanner split off by mistake. Each start address was taken from a data word that only looks
like a pointer. The compiler's own list of functions (one unused Thumb stub per exported function, at 0000246c, 00003608,
00003914, 00003c98, 00003d80 and 00003ee4) contains none of them.

| False start | Belongs to | Data word mistaken for a pointer |
|---|---|---|
| 1388 | 000012f8 | constant 5000 at 00237584 |
| 1668, 1818 | 0000158c | font bitmap at 001e459c, 001d0c0c |
| 1c3c | 00001c24 | font bitmap at 001d3270 |
| 2710 | 000026f4 | constant 10000 at 0023758c |
| 3008, 300c, 3030 | 00002ff0 | font bitmaps at 001d8a90, 001d33f0, 001d1268 |
| 387c | 000036f8 | font bitmap at 001d3240 |
| 3938 | 00003934 | text "89" at 002387e0 |
| 3c08 | 00003b08 | section size at 001101dc |

Decompile the parent functions as one piece. The bundle's listing of 0000158c, for example, only makes sense with
00001668 and 00001818 joined on.

## 2. Start-up

`_c_int00` (00110000) is entered from the boot loader (sc_boot 000001c0). The application also calls it itself to restart, when a panel that
reported version 25 sends an e2 message (00937944).

1. Supervisor mode, IRQ and FIQ off (CPSR = d3).
2. `startup_init_stacks` (001101e0): exception stacks of 64 bytes each.
3. System mode, sp = e0. Tasks also run in System mode.
4. `startup_hw_init` (00238884).
5. `startup_clear_ram` (00110060): zeroes 0004-7fff, then fills 16 MB of SDRAM with 524288 hardware bursts of 32 bytes.
6. `startup_auto_init` (00110100): `.cinit` table at 00110260.
7. `startup_copy_code` (00110170): 3c08 bytes to 00000320, 44770 bytes to 00900000.
8. `kernel_start` (00943cfc).

The application never writes the SDRAM burst buffer (30980-3099e) before step 5, so the "clear" stores whatever that buffer
holds. It has to be 0 after reset or after the boot loader for the RAM to be really zeroed.

### Low RAM map

| Range | Use |
|---|---|
| 04, 0c, 10 | Undefined instruction, prefetch abort, data abort: branch to 00943d5c, which starts the watchdog and waits for the reset |
| 08 | SWI: branch to 0094365c |
| 18, 1c | IRQ: 00003960; FIQ: 00003934 |
| 20-93 | Interrupt entry table, handler of source n at 24 + 4n (28 sources, filled by 009442d4) |
| a0-1df | Start-up and exception stacks: System a0-df, undefined e0-11f, FIQ 120-15f, IRQ 160-19f, supervisor 1a0-1df |
| 1e0-1ef | Scratch area of the IRQ entry code |
| 1f0-29f | `play_info`, playback information block (semaphore 11) |
| 2a0-313 | Playback engine state (section 4) |
| 320-3f27 | Code |
| 3f28-7fff | No writes found in the listing. 4000-7bff: no access in 36 scenarios with the complete program [emu, `emu_heap.py`] |

The task stacks are in SDRAM: 8192 bytes for the main task, 4096 for the other three (task table 00237c1c).

### Hardware set-up (00238884)

GIO30 selects between two board types. The production type reads 1 (inferred, see section 10).

| Step | Registers |
|---|---|
| Bus windows | SDRAM size 40 (16 MB), CS0 size 20, CS3 size 10 (20 if GIO30 = 0), in 256 KB units |
| Timing | CS0 4467/0220; CS3 and CS4 559d/5662 |
| PLLs | Bypass on; PLL0 = 21, PLL1 = 72, PLL2 = 31 (b0 if GIO30 = 0); timer 3 counts 54000 clocks; wait for bit 15 (lock) of all three, at most 10000 polls; bypass off, dividers 0 |
| Module clocks | 30894 = 7fa1, 30896 = 0010 |
| GPIO | Direction 3f76/7d38 (1 = input), outputs set low: GIO3, 16, 18, 26, 27, 31. With GIO30 = 0: direction 7d36, so GIO17 and 18 are inputs and GIO19 is an output instead |
| SDRAM | Refresh 3140; mode register sequence 9980, delay, 9982, 9984, 9984, 9981, 9900 (1980...1900 if GIO30 = 0). Skipped when already running from SDRAM |

Clocks: the ARM side runs at 54 MHz (0093c878 returns 54). This fits the UART divisor 107, which gives exactly 31250 baud,
and the timer 0 divisor of 54000 for the 1 ms tick (00943a7c). The PLL words read as 27 MHz x M / N with M = bits 8-4 and N =
bits 1-0: PLL0 = 21 is 2/1 = 54 MHz (ARM), PLL1 = 72 is 7/2 = 94.5 MHz (DSP), PLL2 = 31 is 3/1 = 81 MHz (SDRAM). This reading
and the assignment come from the md_iram analysis: only it makes both MD's word 63 (6/3) and SC's 21 equal to 54 MHz.

## 3. Kernel entry code (TOPPERS/JSP)

**SWI services** (handler 0094365c, table 00943678). The handler works on the saved status register, so the effect lasts after return.

| SWI | Effect |
|---|---|
| 0 | nothing (00003930) |
| 1 / 2 | disable / enable IRQ |
| 3 / 4 | disable / enable FIQ |
| 5 | returns the caller's CPSR in r0 |
| 6 | sets the caller's CPSR from r0 |

Only 1, 2 and 5 are used. `loc_cpu`/`unl_cpu` and their i-versions test the interrupt bit first and are otherwise identical.

**Interrupts** (00003960). The interrupt controller supplies the address of the table entry (3050c), so there is no software
source search. The controller indexes the table by priority level. The SC application never writes the priority registers, and
its handlers clear the interrupt bit with the same number as their table entry, so here level = source number (MD does change
the levels, see the md_iram notes). The 32-byte frame goes on the **interrupted task's stack**, and the handler runs in IRQ mode on that same
stack with interrupts off:

| Offset | Content |
|---|---|
| +00 | SPSR |
| +04 | r12 |
| +08 | lr of the task |
| +0c to +18 | r0-r3 |
| +1c | return address |

Every task stack therefore needs room for the deepest handler, which is UART0 down to `dsp_set_speed`. Interrupts do not
nest. When `interrupt_count` returns to 0 and `reqflg` is set, 00003a28 switches to System mode and calls `dispatch`.

**Dispatcher** (00003a88): saves r4-r11 and lr, TCB+18 = sp, TCB+1c = resume address, then loads the same fields from
`schedtsk`. The idle state is a loop that enables and disables interrupts (00003ac4). There is no wait-for-interrupt.
`activate_r` (00003ae4) starts a new task with r0 = exinf and lr = `ext_tsk` (0093f720).

## 4. Playback ring

Audio is handled in CD frames: 2352 bytes, 588 stereo samples, 1/75 s, also for MP3 and SD sources.

| Address | Content |
|---|---|
| 00f8a89c | Ring audio: 1500 frames (20 s) |
| 00f8624c | Ring tags: 1500 x 12 bytes |
| 0096fd7c / 00f7e3bc | Cue banks 0-5: audio / tags, 450 frames (6 s) each |
| 0095321c / 00944a14 | Cue bank 6: audio / tags, 50 frames |
| 00947a5c | Hold loop: 20 frames |
| 00944c6c | Work buffer for the beat detector: 5 frames |

**Tag** (12 bytes):

| Offset | Meaning |
|---|---|
| +0 bits 11:0 | track (999 = slot is empty) |
| +0 bits 23:12 | album |
| +0 bit 24 | 1 = SD |
| +0 bits 27:26 | sample rate of the source: 0 = 44.1 kHz, 2 = 32 kHz, 3 = 48 kHz (set by MD: md_app 0092cb18, 0092f258) |
| +0 bit 30 | silent filler after the end of an MP3 track (md_app 0092f34c). The frame number of the first such slot is the track length (00903e68) |
| +0 bit 31 | read error, audio is silence (md_app 0092cbe4) |
| +4 | frame number in the track |
| +8 bit 28 | audio still has to be copied from a cue bank |

**Position**: frame n of the current track is in slot `(n + play_ring_top) mod 1500` (00000320, emu). Valid frames are
`position - behind` to `position + ahead - 1`. At least 50 slots stay free (0000071c, 009052f4).

### State variables


| Address | Name | Label |
|---|---|---|
| 2a4 / 2a8 / 2ac / 2b0 | position / ahead / behind / ring top | P / F / B / T |
| 2d6, 2d2, 2ce, 2ca | hit buffer end, at end, final data buffered, no data | `)` `>` `F` `N` (forward row) |
| 2d8, 2d4, 2d0, 2cc | same for reverse | `(` `<` `F` `N` (backward row) |
| 2c8, 2e0, 2e8, 2e6 | error, reverse, bank read running, auto cue running | `E` `V` `B` `A` |
| 2e4, 2e2, 2de | both directions buffered, ready, initialised | `S` `R` `I` |
| 94485c | stop code now in the DSP | ST |
| 944822 / 944826 | speed sent to the DSP / raw platter speed | TT / PL |

Limits: 150 frames (2 s) must be buffered before playback starts, read requests are up to 150 frames forward and 75
backward. While searching all three become 25 (audio CD) or 35 (other media) (009040c8).

### Position update (00000bdc)

Called by the playback task with the DSP play pointer. It does nothing before the first positioning (2de) and only stores
a zero movement while auto cue runs.

1. Movement since last time, wrapped to the shorter way round (009030b8) and limited to `-behind ... +ahead`.
2. If a passed frame has the error bit: flag E, id and frame stored at 009448e4/e8.
3. Position at or beyond the last frame: go to the next track if there is one. On the last track stop there; if the DSP
   stopped with code 1 or 4, go on to the next album or report "end" (009093b8).
4. Position at or before frame 0: go to the previous track, or stop at 0 on the first track. An MP3 disc also stops at 0
   when the DSP stopped with code 5.
5. With auto cue on, every new track starts a cue search (00903190).
6. New DSP targets (009032a0, 009006a4).

## 5. Speed and stop targets (0000044c)

`dsp_set_speed` runs on every platter message (UART0 interrupt) and after new targets were computed (009005cc). Task code
therefore either disables interrupts around its own accesses to these mailbox words or pauses the DSP first; while the DSP is
paused with no jump armed, this function leaves the address words alone.

* Speed 0: gain target 0, then nothing until the DSP reports gain 0 at 4016e. The speed word changes on a later call (emu).
* Speed not 0 and gain fully down: the gain target is raised again to `play_gain_target`.
* DSP paused and no jump armed: speed 0 is written.
* Otherwise the stop address, jump address, jump enable and fade step for this direction are written, bracketed by the
  lock word 40184 (emu).

The stop address is the edge of what may be played. When the DSP reaches it, it pauses exactly there. The code belonging to
the address tells 009032a0 what to do next:

| Code | Direction | Meaning | Reaction in 009032a0 |
|---|---|---|---|
| 1 | forward | end of track, auto cue on | motor off, next track |
| 2 | forward | end of buffered audio | hold loop |
| 3 | reverse | start of buffered audio | hold loop |
| 4 | forward | end of track, next track not buffered enough or none | next track or end of disc |
| 5 | reverse | start of track | stop at frame 0 or previous track |
| 6 | forward | loop point B | jump to A through cue bank 5 |
| 7 | reverse | loop point A | jump to B through cue bank 6 |
| 8 | forward | end of the loop copy | 00902ce0 |
| 9 | both | seamless A-B loop, both points in the ring | none, the DSP jumps by itself |

**Three ways to loop**:

1. Both points in the ring: stop address at one point, jump address at the other, jump enable set. The DSP does it alone (code 9).
2. Only B in the ring: a copy of bank 5 (audio from A on) is placed right after B (00900330), so playback runs into it.
   00902ce0 then renames the position to A.
3. Otherwise a normal cue jump (codes 6, 7).

**Hold loop**: when playback runs off the buffered data, 00900ce0 gives the DSP a 20-frame (0.27 s) copy of the audio at the
stop point as a complete ring.

### Pause and restart handshake (00900064, 00900c48)

Pause: jump enable off, gain target 0, wait up to 100 ms for gain 0, set command bit 10, then read the play pointer in
pairs 1 ms apart until two readings are equal. Restart: clear bit 10, wait 12 ms, raise the gain. Repositioning (00902b60):
write the jump address, write 600 to 40168, wait until the DSP clears bit 9.

## 6. Platter speed (00001e1c)

Input is the raw value from the platter message, output a signed speed with 800 hex = 1.0x.

Scaling: clamp to +/-4730, times 432491/100000. Raw 473.5 is 1.0x, the limit is +/-9.99x (emu).

**Follow mode** (`platter_follow` = 1):

* 41 messages in a row inside the window: from message 42 on the output is exactly the nominal speed (emu). This removes wow
  and flutter. The deviation of each message is stored (up to 41).
* Outside the window: the output is the platter speed. The stored deviations are added back one per message, newest first
  (emu), so the audio catches up with the platter position lost while locked.
* The window is set by 009115c4 and is not symmetrical: from 11 percent below to 7 percent above nominal for pitch settings
  of -16 to +16 percent, growing to -19/+15 percent at +/-50 percent pitch. If MD answers command 0f with 0, it is +/-300
  (0.15x) instead.

**Forced mode** (`platter_follow` = 0), used for the quick start (inferred from 0091184c, item 1c): the output is the nominal speed at once, whatever the
platter does. Hand-over to follow mode is requested in two cases:

* The platter has settled: more than 40 messages in a row inside the window.
* The timeout is over and the platter does not get there: 62 messages spent more than 0.5x away from nominal (more if the
  speed has to change by over 1.0x, 009065a8), and it is below nominal without gaining at least 80 (0.04x) per message, or
  above nominal and gaining more than that. Once the platter has been within 0.5x of nominal, only 20 more messages outside
  are allowed.

Emulated: a platter held still gives the request at message 63, a normal run-up at 42 messages after reaching the window. A
platter turned steadily at 0.6x or at 3x gives none at all, so the output stays at the nominal speed.

The limits `play_speed_min`/`play_speed_max` are applied last. They are 0 when there is not enough audio or at either end.

Message interval (inferred): the service test (00920e14) uses 71360 counts per turn. 473.5 counts per message at 33 1/3 rpm
gives 11.9 ms, so 41 messages are about 0.5 s and 62 about 0.75 s.

## 7. Cue banks

| Bank | Use | Set from items |
|---|---|---|
| 0 | CUE point | 37 selects one of ten sets from 38 on |
| 1-4 | cue bank buttons | 2b, 2e, 31, 34 |
| 5 | loop point A | 24-26 |
| 6 | loop point B | 27-29 |

Control block, 28 hex bytes each, base 009448fc:

| Offset | Meaning |
|---|---|
| +00 | capacity in frames: 450, bank 6: 50 |
| +04 | always 0 |
| +08 / +0c | stored frames from / before the cue point |
| +10 / +14 | track id / frame of the cue point |
| +18 | value returned by MD command 11 hex for MP3 discs, else 0. Inferred: position hint for the decoder |
| +1c | ring index of the first bank frame while a restore runs, else -1 |
| +20 | frames of a direct read into the bank |
| +24 / +26 | valid / full |

**Saving** (0000158c, emu): copies from the ring, starting at the cue point, across track boundaries, at most 150 frames per
call. It gives way when the ring gets low (00904814) or a button message has just arrived (00906448). The task calls it for
one bank after the other (00904c30). If there is nothing better to do, the missing frames are read directly from the
medium into the bank (00904a48).

**Restoring** (0000071c, 00001994, emu): a cue jump sounds immediately because all tags go into the ring at once while the
audio follows step by step: 25 frames around the cue point first, then 50 frames per queued step.

**Frames before the cue point are never saved.** The loop alternates between forward and backward turns, but the first
backward turn ends that direction (000016a4). The field +0c therefore stays 0, and scratching backwards right after a cue
jump has no audio until it is read again.

### Auto cue (000012f8, emu)

Searches for the first sample at or above the threshold. Eight levels are available (002386d8): 519, 260, 130, 65, 33, 16,
8, 4, which is -36 to -78 dB below full scale in 6 dB steps. If nothing is found, the cue point is set at frame 1125 (15 s) or
at the track's last frame. A frame with a read error ends the search without a cue point.

## 8. Receiving audio and files from the MD side

The DSP fills a FIFO in its own memory from the serial audio link. Descriptor at 40200-40214:

| ARM | Meaning |
|---|---|
| 40200/02 | transmit buffer in SDRAM (word address) |
| 40204, 40206 | transmit header list, number of slots |
| 40208, 4020a | transmit read (DSP) and write (ARM) index |
| 4020c, 4020e | receive audio slots, receive headers (DSP word addresses) |
| 40210 | number of receive slots |
| 40212, 40214 | receive read (ARM) and write (DSP) index |

Each slot is 2352 bytes of data plus a header of two 32-bit values, high half first.

* **Audio** (00002268, emu): header = tag word and frame number. A slot is accepted only if it is exactly the next frame of
  the request at 012eaacc-012eaaec. Everything else is dropped, so frames of an older request do no harm.
* **Files** (00003cac, emu): header word 0 = 0, word 1 = length or -119. -119 means MD has aborted the transfer.

## 9. Beat detector (00003b08)

Works on 5 frames at a time. Every second sample, (L+R)/2, at 22.05 kHz, goes through a second-order high-pass
(coefficients 13537, 14259, -5059 over 32768). The absolute values are averaged over 294 samples. Five such levels go to
0093aee4, which finds the repetition rate. The result is in whole BPM and is only passed on when two estimates in a row
differ by less than 5. It works in both directions. Emulated with synthetic beats: 100, 120 and 90 are read correctly, 133 gives
132-133, 170 gives 85 (half tempo). 00906c44 multiplies the result by the pitch setting for the display.

## 10. LCD

### Controller

Two 16-bit ports: data 06900000, command/status 06900004. The commands and status bits are those of the Toshiba **T6963C**.

| Command | Use here |
|---|---|
| 24 | set address (two data bytes first, low byte first) |
| b0 / b2 | automatic data write on / off |
| 42, 43 | graphic start address 0, 16 bytes per line (00936d28) |
| 80, 90, 98 | mode set, display off, graphic display on (00936d28, 00937018) |

Status bits 0 and 1 = ready for a command, bit 3 = ready for the next automatic byte. Every wait is limited to 255 polls, then
the code writes anyway, so a missing display does not block the task.

### Drawing model

| Plane | Size | Values |
|---|---|---|
| `lcd_base_layer` 018b6810 | 128 x 128 bytes | 0, 1 |
| `lcd_overlay_layer` 018b5810 | 128 x 32 bytes | 0 transparent, 0f clear, other set |

1. A drawing function takes semaphore 6 unless `lcd_fb_locked` is set, draws, and widens the changed rectangle (009361ac).
   The semaphore **stays taken**.
2. 0093621c releases semaphore 6 and signals semaphore 5.
3. Task 4 (009360dc) copies both planes with DMA, rotates and merges them (000025a8) and sends the whole screen (0000346c).

Rotation 0, the power-up value, turns the picture 90 degrees counter-clockwise, so the panel is probably mounted turned. Item
0e is the rotation (table entry 0023842c, 0093636c); key 1020 steps through its four values (0090eb58). The overlay is always
merged as for rotation 0 (emu). I did not check whether the menus that use it reset the rotation.

`lcd_draw_buffer` selects the plane. All functions clip to 128 lines, but the overlay has only 32 and is directly followed by
the canvas. Drawing below line 31 on the overlay ends up in the canvas.

### Font table (001d0a00)

16 records of 20 bytes, then an all-zero record.

| Offset | Size | Meaning |
|---|---|---|
| +00 | 2 | character width in pixels, 0 = proportional |
| +02 | 2 | height |
| +04 | 2 | 0, 1, 2 or 4. Not read by any code |
| +06 | 2 | number of 8-pixel strips per character |
| +08 | 4 | bitmap address |
| +0c | 4 | width table address, 0 for fixed fonts |
| +10 | 4 | 0 |

Characters 20-ff (224 per font; bitmap sizes match exactly). A character is stored strip by strip from left to right, each
strip `height` bytes from top to bottom, most significant bit on the left:

    address = bitmap + (code - 0x20) * strips * height        fixed fonts
    address = bitmap + table[code - 0x20].offset              proportional, {u8 width, u8 0, u16 offset}
                                                              strips = width / 8 + 1

| Font | Size | Codes 80-ff | Used by |
|---|---|---|---|
| 0 | 8x16 | arrows and music signs, accents | menus, service screens |
| 1 | 8x16 | arrows and music signs | - |
| 2 | 16x16 | arrows and music signs | - |
| 3 | 6x8 | arrows and music signs | most screens |
| 4 | 11x16 | arrows and music signs | - |
| 5 | proportional, 16 high | accents | - |
| 6 | 8x10 | arrows and music signs | "TRACK" label (009248f4) |
| 7, 8 | 8x16 | Windows-1252 | - |
| 9 | 11x16 | Windows-1252 | - |
| 10 | 16x28 | Windows-1252 | - |
| 11 | 16x28 | arrows and music signs | " DZ1200 " screen (0093d40c) |
| 12 | 14x21 | Windows-1252 | main screen (00924ef0) |
| 13, 15 | 8x12 | Windows-1252 | main screen |
| 14 | 6x8 | Windows-1252 | main screen |

"-" means that I found no call with this constant. The glyph shapes were checked by drawing all fonts with the firmware's
own routine (emu).

Text colours: the fifth argument of 0000292c packs two shorts, glyph value in the low half and box pattern in the high half.
Pattern 2 restores the background picture (001e6404) behind the text.

### Video output leftovers

00002e3c and 00002ff0 draw the LCD picture enlarged 3x and centred for a 640x480 monitor. They only run when GIO30 reads 0,
which looks like a development board (no MD link, no LCD status polling, video encoder switched on in 00936b1c). In this
build the video bitmap has shrunk to 8x6 pixels while the drawing offsets kept their 640x480 values. On such a board the first
screen update would overwrite 00944980-009456f7, which holds cue bank data.

## 11. DSP mailbox

ARM address = 40000 + 2 x DSP word. 32-bit values are stored **high half first**. SDRAM addresses are word addresses,
(ARM address - 900000) / 2. The DSP side is mainly f_4f92 (control pass), f_57c0 (sample loop) and f_564a (pads). Direction:
A = written by the ARM, D = written by the DSP.

| ARM | DSP | Dir | Meaning |
|---|---|---|---|
| 40100, 04, 08, 0c, 10 | 80-89 | A | Start of ring segments 0-4. The DSP only uses segment 0 (ring start) and segment 4 (DSP) |
| 40114 | 8a | A | Segment length in words. Ring end = segment 4 + length |
| 40118-40132 | 8c-99 | - | Seven values with setter functions nobody calls; not used by the DSP |
| 40134, 3c, 44, 4c | 9a, 9e, a2, a6 | A | Pads 1-4: sample address |
| 40138, 40, 48, 50 | 9c, a0, a4, a8 | A, D | Pads 1-4: length in words; after recording the DSP writes the length back |
| 40154 | aa | A | Jump address |
| 40158 | ac | A | 1 = pitch lock (item 0c) |
| 4015a | ad | A | Speed, signed, 800 = 1.0x |
| 4015c | ae | A | Deck gain target: 7fff, 3000 (search), 0 |
| 4015e-64 | af-b2 | A | Pad gain targets |
| 40166 | b3 | A | Fade step: 100 normal, fff with a jump armed |
| 40168 | b4 | A, D | Command: bit 9 load jump address and ring now, bit 10 paused |
| 4016a | b5 | D | Play pointer |
| 4016e | b7 | D | Deck gain now |
| 40170-76 | b8-bb | D | Pad gains now |
| 40178 | bc | A, D | Pad bits, one per pad: 0-3 start, 4-7 play, 8-11 record, 12-15 loop |
| 4017a | bd | - | Fade step for effects; DSP presets 8, never written by the ARM |
| 4017c | be | A | Largest speed change per pass, 7fff = no limit |
| 4017e | bf | D | Speed now, not read by the ARM |
| 40180 | c0 | A | Stop address |
| 40184 | c2 | A | Lock |
| 401aa | d5 | A | Bit 0: jump after stop |
| 401ac | d6 | A | Sample rate code 0, 2, 3 |
| 401b0 | d8 | - | Setter without caller; not used by the DSP |
| 401b4, 401b8 | da, dc | A, D | Free sample memory: address, length |
| 401bc, 401be | de, df | A | Output gains of the two channels (pan, gate effects) |

Words 401c0-401fe carry effect parameters and belong to the effects code (00931af4-00932d5c).

How the DSP uses them (DSP):

* **Lock**: while 40184 is 0, each pass copies the play pointer to 4016a and takes over the stop address. The ARM holds the lock
  only for the few instructions of a 32-bit access.
* **Stop**: the sample loop compares the signs of (stop - position) before and after each step. On a crossing it pauses, sets
  bit 10 of 40168 and sets the position exactly to the stop address.
* **Jump**: paused, gain now 0 and 401aa bit 0 set: load the jump address, then resume by itself.
* **Gain**: below 5 percent speed (10 with pitch lock) the deck is muted; the gain rises with speed up to about 0.5x.
* **Pitch lock**: two read heads run at 1x and are cross-faded, each restarted at the current position in turn.
* **Pads**: a start bit loads address and length and is cleared. A recording that fills its pad continues in the free sample
  memory. When that is full too, the DSP clears the record bit.

## 12. UART0: panel link (000036f8)

31250 baud. The handler empties the receive FIFO and looks at the status bits in each word: bit 12 = data valid, bits 10:8 =
receive error.

| Bytes | Handling |
|---|---|
| e3 LSB MSB | Platter speed, handled in the interrupt. 14-bit two's complement with **inverted sign**: +1 is sent as 7f 7f (emu) |
| 90 ... | Queued. Also raises the priority of the main task for 10 ms and of the playback task for 50 ms (00906a14, 009062b8), so that buttons react quickly |
| anything else | Queued (1024 bytes) |

The queue is parsed by 0093fd48 as MIDI with running status and dispatched by 00937944: 80/90 = buttons, 91 = pitch setting,
e0-e2 = older platter messages. e3 does not support running status. SysEx reception does not work: the f0 branch clears the "in
SysEx" flag instead of setting it (0093fe34), so incoming SysEx data is ignored. In the other direction 00937ec0 sends a
4944-byte data block to the panel as SysEx (f0 56 13 ... 16-bit sum, f7).

**Trace**: the last 30 raw receive words are kept at 018cb938. Recording stops 6 words after a platter message was
interrupted by another status byte or the speed jumped by more than 200 hex between messages, and at once on a receive
error.

## 13. UART1: MD link (00003e78)

281250 baud. The handler only moves bytes to a 4096-byte queue. Frame format (senders 00938714, parser 00938a10; emulated in
both directions against an independent implementation, 1 to 2048 bytes):

    80 L              payload with L < 128 characters
    90 L0 L1          L = L0 + 128 * L1
    L characters      7 bits each, payload as one bit stream, least significant bit first

L = number of payload bits / 7, rounded up. Bytes from 80 up only occur as frame start. At most 2048 payload bytes. There is **no
checksum**.

Commands are 13-byte payloads: command byte and three 32-bit values, little-endian (00939378). The answer repeats the command
byte and first value and carries a 32-bit result (00938e2c, 00938f60). Time limit 500 ms, one hour for command 0f, extended by
up to 1 s while GIO6 is low. 0090999c tries a command up to 5 times.

## 14. Timing

| Value | Where |
|---|---|
| 1 ms | kernel tick, timer 0, 54000 clocks (00943a7c) |
| 2 ms | software clock 018ccaec and sample rate word update (0093c398) |
| 12 ms | delay between restarting the DSP and raising the gain (00944890) |
| 10 ms / 50 ms | raised priority after a button message (00906a14) |
| 100 ms | longest wait for the fade before a pause (00900064) |
| 13.3 ms | one audio frame |
| 0.27 s | hold loop |
| 2 s | audio needed before playback starts |
| 6 s | audio kept per cue bank |
| 15 s | auto cue search limit |
| 20 s | ring size |

## 15. Defects

* `lcd_draw_text` copies its text to a 256-byte stack buffer without a length check (000029a8).
* Proportional text is cut off: the box is only as wide as the last character (00002a14, emu). Font 5, the only one affected, is
  not used.
* `lcd_write_rect` (00003258, not used) sends one byte too many per line (emu). At the right edge that byte would land in the
  next line.
* Cue banks never keep audio before the cue point (section 7).
* The overlay ignores the display rotation (section 10).
* In forced mode a platter that turns steadily too fast, or steadily within 0.5x of nominal but outside the window, never takes
  over (section 6, emu).

## Open questions

1. Font record field +04 (0, 1, 2, 4): meaning unknown, no code reads it.
2. Cue bank field +18: what MD command 11 hex returns for MP3 discs. Needs the MD side.
3. GIO30: named a board type here because of its effects. The schematic would confirm it.
4. Are the SDRAM burst registers zero after the boot loader has run? If not, uninitialised variables start with garbage.
5. `kern_halt_loop` (00003f24): nothing refers to it.
6. 401bc/401be: first and second channel is certain, left and right is assumed from CD sample order.
7. DSP words c3-d2 (40186-401a4) are preset by the DSP and used by neither side in the code I read.
8. Exact interval of the platter messages. The panel processor's code would settle it.
