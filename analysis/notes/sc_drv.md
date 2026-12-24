# sc_app 00935cd4-0093ce94: display, processor links, EEPROM, GPIO, main task

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

Addresses are `sc_app` run-time addresses unless marked otherwise. Names are the ones in `sc_drv.csv`.

Evidence labels used below:

* no label: the code shows it
* **[emu]** checked by running the firmware code in the emulator
* **[SM]** / **[OM]** physical name taken from the SL-DZ1200 service manual / operating instructions; the code only shows the bit or number
* **(inferred)** my reading, not proven

## Corrections to the shared brief

1. **UART roles.** On the SC side UART0 is the link to the UI processor and **UART1 is the link to MD**. SC UART1 and MD UART0 are both set to 281250 baud (`link_uart_init` 00938c9c, md_app 00931818); SC UART0 runs at 31250 baud (0093fec4). SERIAL1 (30280) only programs the audio DAC (0094380c). The service manual pin list agrees (RXD0/TXD0 = UI, RXD1/TXD1 = MD) [SM].
2. **The LCD is 1 bit per pixel.** The 8-bit format is only the RAM layer format; `0000346c` packs 8 pixels into each byte sent to the panel.
3. **UI processor code is in these files.** `DZ12SC.DAT` holds a 4944-byte program for the UI processor, uploaded at every power-on (see "UI firmware patch").
4. **30592 and 30594 select pin functions**; they are not interrupt edge registers. Bit n of 30592 belongs to GIO(8+n): md_app 009330d4 clears bits 1-2 to drive GIO9/GIO10 by hand, `sc_app` 00941eac sets bits 0-5 when GIO8-13 become a DSP serial port. 30594 bit 1 switches GIO23 to the contrast PWM (`lcd_contrast_pwm_init`).

## Source modules in this range

TI's compiler emitted one block of Thumb-to-ARM entry stubs (`4778 46c0` + ARM branch) after every source file. Nothing calls them, but they mark the file boundaries and list each file's functions.

| Code | Stubs | Module |
|---|---|---|
| ..-00936050 | | end of the TI `printf` engine |
| 009360dc-00937204 | 00937264 | LCD driver |
| 0093739c-009383a0 | 009384e4 | UI processor protocol |
| 0093862c-00939404 | 00939440 | SC-MD link, DSP block rings |
| 009395c0-0093a36c | 0093a3c8 | effect screens |
| 0093a404-0093ad28 | 0093add4 | SD LOAD screen |
| 0093ae84-0093aee4 | 0093b820 | tempo analyser |
| 0093b83c-0093c02c | 0093c0b4 | EEPROM / I2C |
| 0093c1e4-0093c90c | 0093c918 | main task, tick, versions, GPIO |
| 0093ca28-0093cdc4 (to 0093d18c) | 0093d1e8 | title bar, key legends, old DISPLAY screen |

## Start-up and main loop

`main_task` (0093c1e4, task 1, 8 KB stack, active at boot; task table at 00237c24):

1. 0093fec4: UART0 to the UI processor
2. `uilink_scan_power_on_keys` -> `main_power_on_mode`
3. 00942a08: C runtime lock and heap, `lcd_init` (starts task 4), GPIO directions and DSP load, `link_init`, audio DAC, `eeprom_detect`, DMA semaphore 15
4. 009429e8: settings (erases the EEPROM in mode 6), player start
5. 0091a2e4: property defaults, contrast / rotation / auto cue from EEPROM, lamps off, UI patch upload, switch states
6. 009429b8: sample pads, screens; opens the first screen for the power-on mode
7. endless loop: run flagged jobs, then background work 00942a6c

`main_tick` (0093c398) is called by the timer 0 interrupt (00943b48) about every 1 ms (54 MHz / 54000, set in 00943a7c). Even milliseconds advance `main_ticks_2ms` and the job schedule; odd ones run 00001bb8. **All SC timeouts count 2 ms ticks**; most callers pass milliseconds and halve them.

Job schedule [emu]:

| Flag | Period | Job |
|---|---|---|
| 01 | 6 ms | empty (00942afc) |
| 02 | 6 ms | `uilink_poll_gpio_switches` |
| 04 | 6 ms | player status 00906c44, `uilink_poll` |
| 08 | 12 ms | effects 00932510 |
| 10 | 12 ms | empty (`uilink_periodic_stub`) |
| 20 | 96 ms | screen timers, key repeat, lamp blinking 0091ea5c |
| 40, 80, 100 | 96 ms | empty |

The 96 ms job defines most user-visible times: screen timers (0x300D-0x300F, 0x3013, 0x3014) count in 96 ms units (50 = 4.8 s), a long press is reported after about 2.0 s, a held key repeats after about 1.25 s and then every 0.19 s [emu].

`main_exit_request` is never set, so the code after the loop is dead.

## Power-on key combinations

`uilink_scan_power_on_keys` (00937670) sends `90 26 7F` to the UI processor and counts the keys it reports as held. A mode needs two counts; EXECUTE (0x1010) adds one to every counter except the "initialise" one. All combinations below were run through the real function [emu]. Key names: [SM]/[OM].

| Held at power-on | Mode | Result |
|---|---|---|
| nothing, or any single key | 0 | normal start |
| EXECUTE + SAMPLE PAD 3 | 7 | service test pages P1-P8, screen 4 (00920e14) |
| EXECUTE + CUE PAD 1 | 4 | recognised, but no code tests for 4: normal start |
| EXECUTE + CUE PAD 2 | 1 | "COGGING CHECK (-50%)", screen 2 (00923d50); the platter can run without a disc (0091104c) |
| EXECUTE + CUE PAD 3 | 8 | "CD UNIT TEST 2 / CD JITTER TEST (1x)", screen 5 (009232b4) |
| SAMPLE PAD 1 + SAMPLE PAD 4 | 6 | "INITIALIZED": EEPROM filled with FF (0091aa68, 0091a6c8) |

If several match, the last in this order wins: 2, 5, 1, 4, 7, 8, 6. Modes 7 and 8 also disable settings storage and normal key handling (0091a230 and its callers).


Test page "P7 INITIALIZE" keeps the contrast setting; mode 6 does not (0091a6c8).

## Unreachable code

* Effect parameter editor ("para 1-5", values 90-550) in `ui_fx_screen`: disabled because 009321e0 always returns -1.
* Screen 3, "TEST1 SW & LED TEST" (00923bec): in the screen table, never selected.
* Old "DISPLAY" screen (0093ce94, `ui_draw_display_menu`): in no table; replaced by the FUNCTION screen 0093e3a0.
* 18 functions with no callers, marked "Dead code" or "without callers" in the CSV (confirmed by a pointer and branch scan of the whole image).

## LCD driver

### Hardware

The panel controller sits at 06900000 (data) and 06900004 (command/status). The command set and status bits match a **Toshiba T6963C** or compatible (the chip name is inferred from the commands, all of which fit):

| Step in `lcd_ctrl_init` | Bytes |
|---|---|
| end auto mode | cmd B2 |
| graphic home address 0 | 00 00, cmd 42 |
| graphic area 16 bytes/line | 10 00, cmd 43 |
| OR mode | cmd 80 |
| address pointer 0 | 00 00, cmd 24 |
| clear 2048 bytes | cmd B0, 2048 x 00, cmd B2 |
| graphics on, text off | cmd 98 |

Status bits 0-1 must both be 1 before a command or data byte, bit 3 before each byte in auto mode. Every wait gives up after 255 polls and continues, so a missing panel does not block the firmware. `lcd_ctrl_display_on` sends 98 or 90.

### Layers and update

* `lcd_base_layer` 018b6810: 128x128, one byte per pixel (0 off, 1 on). Rotated by the display angle.
* `lcd_overlay_layer` 018b5810: 128x32, 0 transparent, 0x0F off, other values on. **Never rotated**: it always lies along the panel edge next to the four keys below the LCD and carries their legends.
* `lcd_draw_buffer` selects the layer (`lcd_set_draw_layer`).

Flow: primitives (IRAM 000027cc fill, 0000292c text, 00002cd0 bitmap) take semaphore 6 on first use, draw and call `lcd_mark_dirty`. `lcd_update` releases semaphore 6 and signals semaphore 5. `lcd_task` copies both layers by DMA (009439b0, semaphore 15), composes them (000025a8) and always sends the complete frame (0000346c). The dirty rectangle only matters for the debug-board output. A partial-update routine exists in IRAM (00003258) but has no callers.

Semaphores: 4 C runtime, 5 frame request, 6 frame buffer, 15 DMA channel.

Rotation property 0x0E: 0-3 = 0/90/180/270 degrees (labels at 018ccac8).

### Contrast

GIO23 is a PWM output [SM]. Period register 3082C = 0x87FF, width 3082E. `lcd_on_contrast_changed` maps property 0x0D (0-99, default 44, shown as 1-100) to the width [emu]: 0 -> 860, 20 -> 1288, 44 -> 1500, 70 -> 1605, 99 -> 1696 (of 2047).

### Debug board

GIO30 low (`gpio_is_debug_board`; "for soft debugging" [SM]) switches the firmware to a development board: no LCD handshake, no DAC set-up, MD link calls fail at once, eject key ignored, picture drawn into an on-chip OSD window (`osd_init`). The OSD window sizes were reduced to 8x6 and 9x6, but 00002e3c, 00002ff0 and `osd_draw_test_circle` still write as if a full picture followed. On such a board they would overwrite variables after 00944780. Do not pull GIO30 low on a production unit.

## UI processor link

The UI processor (Renesas M30622, M16C/62 [SM], confirmed by the patch code) handles the panel keys, lamps, tempo slider and platter sensors.

### Transport

UART0, 31250 baud, 3-byte messages in MIDI format: status 80-FF, data bytes 00-7F. Low-level driver 0093fa80-0093fec4 (outside this range). The receive interrupt 000036f8 handles status E3 itself and passes the rest to a ring buffer.

### UI to SC

| Message | Meaning | Handled in |
|---|---|---|
| 80 code xx | key released | 00937944 |
| 90 code val | key or switch event, 7F = pressed/on, 00 = released/off | 00937944 |
| 90 26 7F | end of switch report (not used as a terminator, see "Bugs") | 00937670 |
| 90 27 nn | UI firmware version | 00937670 |
| 90 2B nn | patch upload result: 7F ok, 01-03 error | 00937ec0 |
| 91 hi lo | tempo slider in 0.01 %: (hi & 3F) x 100 + lo, hi bit 6 set = faster | 00937944 |
| E0 / E1 lo hi | platter period, 14 bits, one status per direction; 3FFF = stopped (E0 is negated, so presumably reverse) | 00937944 |
| E2 lo hi | platter speed, signed 14 bits; period = 768000 / speed | 00937944 |
| E3 lo hi | same as E2, sent by the patched UI; handled in the interrupt | 000036f8 |
| F0 ... F7 | long message (receiver exists, no SC code uses one) | 0093fd48 |

Tempo is clamped to 8, 16, 33 or 50 % depending on range switch 0x400E and stored in property 8 as 10000 + value.

### SC to UI

| Message | Meaning | Sent by |
|---|---|---|
| 90 lamp 01/00 | lamp on/off | `uilink_set_lamp` |
| 90 21 7F/00 | CD EJECT key state (read by SC on GIO19) | 009383a0 |
| 90 22 7F/00 | MODE switch: CD PLAYER / TURNTABLE (GIO1); the patched UI ignores it | 009383a0 |
| 90 25 7F/00 | from property 0x4009, pulsed on player event 4 (0x4004 = 4), which also pauses and stores a cue point; probably the relay-play pulse on the CONTROL terminal (inferred) | 009382b8 |
| 90 26 7F | report all switches and the tempo slider | 009373cc, 00937670, 00937ec0 |
| 90 28 7F/00 | compressed audio (SD audio, MP3 disc) / CD audio. At range 33 or 50 % the patched UI then acts as if RANGE were pressed at 50 %, which should wrap to 8 %; the manual allows only 8 and 16 % for these media [OM] | 009381d0 |
| 90 29 7F | CD PLAYER mode selected; the patched UI turns tempo RESET on | 009382b8 |
| 90 2A 7F/00 | force tempo RESET on/off (service test) | 0091f570 |
| 90 2C 7F | a patch download follows | 00937ec0 |

### Key codes

Table 002373a4 (4 bytes per code). Id 0x1xxx = key, 0x4xxx = two-state switch. Physical names [SM]/[OM], assigned from what each handler does.

| code | id | input | code | id | input |
|---|---|---|---|---|---|
| 23 | 4011 | switch test progress count (service mode) | 44 | 1013 | S.PADS/PANEL |
| 24 | 400A | CONTROL terminal, level: 1 play, 0 back to cue | 45 | 1015 | BANK - |
| 25 | 4008 | CONTROL terminal, start pulse | 46 | 1014 | BANK + |
| 30 | 1000 | CUE | 47 | 1019 | TYPE - |
| 31 | 1001 | PLAY/PAUSE | 48 | 1018 | TYPE + |
| 32-35 | 1002-1005 | SAMPLE PADS 1-4 | 49 | 4003 | PITCH LOCK |
| 36 | 1006 | MEMORY | 4A | 400E | tempo RANGE, value 0-3 |
| 37-3A | 1007-100A | CUE PADS 1-4 | 4B | 4005 | tempo RESET |
| 3B | 100B | REALTIME REC | 4C / 4D | 101D / 101E | LOOP IN / OUT |
| 3C | 100C | SAMPLE EDIT | 4E | 101F | EXIT/RELOOP |
| 3D / 3E | 100E / 100D | TRIM - / + | 4F | 1025 | REMAIN/AUTO CUE |
| 3F | 100F | INSTANT CHANGE | 50 / 53 | 1024 / 1023 | previous / next key under the LCD |
| 40 / 41 | 1011 / 1012 | LOAD / SAVE | 51 / 52 | 1022 / 1021 | - / + key under the LCD |
| 42 / 43 | 1017 / 1016 | DYNAMIC FX / VINYL SIM | 54 | 1020 | DISPLAY ANGLE/FUNCTION |
| 55 | 4001 | PLAY SELECT CD/SD | 59 | 4002 | FREE WHEEL |
| 57 | 1026 | CD EJECT | 5A | 1010 | EXECUTE |
| 58 | 4000 | REVERSE/FORWARD lever | 5C | 4007 | SD lid |

Codes 24 and 25 come from UI processor pins P84 and P83 (patch 0F3A), the two CONTROL terminal lines [SM].

Switch polarity (00937944): 0x4000, 0x4001 and 0x4002 are inverted (data 0 = property 1); 0x4003, 0x4005, 0x4007, 0x4008 and 0x400A are direct; 0x400E and 0x4011 carry a number.

PLAY SELECT is debounced: the first change acts at once, further changes are held for 1500 ms and the last one is then applied (`uilink_set_debounced`, `uilink_debounce_poll`).

### Lamp codes

Table 00237498, lamp property = 0x2000 + number. Value: 0 off, 1 on, or `on_time << 16 | period << 8 | 1` in 96 ms units for blinking (0x40801 = 0.38 s on, 0.38 s off [emu]).

| No. | Code | Lamp | No. | Code | Lamp |
|---|---|---|---|---|---|
| 00 | 37 | CUE | 0E-11 | 35 3D 45 4D | CUE PADS 1-4 |
| 01 | 3F | PLAY/PAUSE | 12 | 34 | START |
| 02 | 30 | unknown (RESET?), only test code drives it | 13 | 3C | END (START + END = LEVEL) |
| 03 | 38 | PITCH LOCK | 14 | 33 | INSTANT CHANGE |
| 04-07 | 31 39 41 49 | RANGE 8/16/33/50 % | 15 / 16 | 3B / 43 | LOAD / SAVE |
| 08 / 09 | 4F / 50 | LOOP IN / OUT | 17 / 18 | 4B / 32 | S.PADS / PANEL |
| 0A-0D | 36 3E 46 4E | SAMPLE PADS 1-4 | 19 / 1A | 3A / 42 | DYNAMIC FX / VINYL SIM |

## UI firmware patch

`uilink_upload_patch_and_sync` (00937ec0) runs at every start. If the UI reports version 25 (0x19) or newer it sends:

    90 2C 7F
    F0 56 13  <4944 raw 8-bit bytes from 00236050>  <sum low> <sum high>  F7

sum = 16-bit sum of 0x56, 0x13 and all data bytes. The transfer takes about 1.6 s at 31250 baud. The SC waits 1000 polls for `90 2B nn`; after 01, 02 or 03 it sends everything once more and does not check again. The patch lives in RAM only, so it is lost when the UI processor is reset.

**What it is.** M16C/62 machine code. All eight RAM pointers in its header hit function entries only for load address **0C94**, its init routine executes `LDINTB #0D00`, and Ghidra's M16C/60 module decodes 4575 of the 4580 code bytes (the other 5 are padding).

| UI address | SC flash | Content |
|---|---|---|
| 0C94-0CFF | 00236050 | 27 function pointers; 7 point into the patch, the rest into the UI ROM (0F0000-0FFFFF) |
| 0D00-0DFF | 002360bc | interrupt vector table; only vector 26 (Timer B0) points into the patch |
| 0E00-1FE3 | 002361bc | code |

| Routine | Hook | Function |
|---|---|---|
| 1372 | 26 | init: sets the new vector table, builds a tempo slider correction table (inputs 0-0x140) |
| 1026 | 1 | main loop |
| 19C4 | vector 26 | periodic tick, A/D conversions; also calls ROM routines for four banks, probably the key and lamp scan (inferred) |
| 0F3A | | every 12 ticks: platter speed from the Timer A4 pulse count (pins P80/P81 [SM]), tempo slider, CONTROL terminal inputs |
| 0E00 | | other analogue inputs |
| 18E0 | 10 | tempo slider filter: mean of 16 readings, ignores changes below 2, uses the table |
| 10C8 | 2 | sends 91; rounds to steps of 0.05 / 0.1 / 0.3 / 0.4 % for the 8 / 16 / 33 / 50 % ranges |
| 1BA4 | 9 | platter reference: Timer A3 = 5888 x 100000 / (100000 - v) - 1 |
| 1C8E | 3 | parser for the SC messages listed above |
| 1F88 | 19 | send routine: **changes status E2 to E3** |

**Self-restart.** Because of the last line a patched UI never sends E2. `uilink_dispatch_event` uses this: if E2 arrives and the version is exactly 25, the UI must have lost its patch, so the SC stops the media (00909ed8), locks the CPU and jumps to `_c_int00`, which restarts the firmware and uploads the patch again. The code shows the check and the restart; the reason is inferred, but both sides fit. Consequence: if the upload keeps failing on a version 25 UI, the SC restarts whenever platter messages arrive.

## SC-MD link

### Framing

UART1, 281250 baud. Bytes >= 80 start a packet, data bytes are 7 bits [emu, both directions]:

    80 n          up to 127 groups      or      90 n_low n_high     longer
    then n groups of 7 bits: the payload as one bit string, least significant bit first

n = ceil(8 x length / 7), payload up to 2048 bytes. **No checksum and no packet number.** Reference encoder:

    bits = int.from_bytes(payload, "little")
    groups = [(bits >> 7*i) & 0x7F for i in range(n)]

### Commands

`link_command` (00938f60) takes a block {u8 code; +4 arg0; +8 arg1; +0C arg2; +10 result}, sends 13 bytes (code, three little-endian words) and matches the reply on the code and arg0. MD replies {code, arg0, u32 result} (md_app 00931ca0, table 0013349c).

arg0 for media commands: bit 24 = 1 SD / 0 CD, bits 12-23 album, bits 0-11 track.

| Code | Reply | Meaning (md_app 00930600, 00930488, 009301a4) |
|---|---|---|
| 00 | u32 | media status: 0 ready, 2 no media, 3 busy; 1 = disc present but not usable (inferred from the shutter logic in 00909460) |
| 01 | - | select this medium, stop the other |
| 02 | - | stop; for CD arg1 = 1 ejects |
| 03 | u32 | media type (CD: 0 audio, 1 data/MP3, 2 none) |
| 04, 06 | - | not implemented on either side |
| 05 | - | stream audio blocks: arg1 first frame, arg2 number of frames; data arrives through the DSP block ring |
| 07 | u32 | number of albums (1 for an audio CD) |
| 08 | 32 bytes | album title (no SC caller) |
| 09 | u32 | number of tracks in the album |
| 0A | 32 bytes | track title, copied to the address in arg1 |
| 0B | u32 | track length in frames; track 999 = whole disc, FFFFFF = unknown (MP3), 0 = not known yet (SC asks up to 100 more times) |
| 0C | u32 | media identity number (inferred) |
| 0D | - | prepare track; with arg1/arg2 also a position |
| 0E | u32 | MD always answers 0 |
| 0F | u32 | service, see below; SC waits up to 1 hour |
| 10 | varies | file service, sent by 00913418 and related code, not by `link_command` |
| 11 | u32 | MP3 query for the prepared track (meaning of the value not determined) |

Command 0F, arg1 / arg2: 0 = version (bits 0-15 build, bits 16-23 a byte from the end of MD flash); 1 = 1 if MD's GIO28 strap is low, as on production units [SM], used by 009115c4 to choose platter speed tolerances; 2/0 program RAM against flash, 2/1 CD unit, 2/2 SD controller, 2/0A flash against `DZ12MD.DAT` on the card, 2/0B external device, 2/62 and 2/63 jitter test on/off; 3 = CD test settings (inferred); 4 = CPRM key-file service of the factory page "SD KEY WRITE" (not described here).

### File service (command 10)

Request {10, sub, arguments}, reply {10, sub, s16 result, data}. Only the first two bytes are matched. Senders 00913500-00915e30, MD dispatcher 00922350. Arguments are little-endian; `t` = file kind (0 .SPD sample pads, 1 .PNL).

| Sub | Function | Sub | Function |
|---|---|---|---|
| 00 | create numbered file {0, t, u16 no, u32 size} | 0F | format the card |
| 01 | open numbered file {0, t, u16 no} | 12 | delete panel file {u32 own, u32 id} |
| 02 | card present? | 13 | create panel file {u32 own, u32 id, u32 size} |
| 03 | create pad audio file {u16 no, u16 pad, u32 size} | 14 | open panel file (no SC caller) |
| 04 | open pad audio file | 15 | bulk read through the DSP ring {u32 bytes} |
| 05 | close | 16 / 1A | start / end bulk write mode |
| 06 | get the 5-character name | 17 | bulk write through the DSP ring {u32 bytes} |
| 07 | set the name for the next create | 19 | restart the MD DSP |
| 08 | map of used file numbers, 125 bytes, bit n = file n + 1 | 1B | open / close an SD session |
| 09 | read {u16 bytes} | 1C | reload the cached `DZOWNPNL.PNL` |
| 0A | write {u16 bytes, data}, SC sends at most 2000 per packet | 1E / 1F / 20 | create / open / delete `test.TET` |
| 0B | delete numbered file | | |
| 0C | forget the directory cache | | |
| 0D / 0E | find / read panel file | | |

`own` = 1 selects `DZOWNPNL.PNL`, otherwise the file is `<id as 8 hex digits>.PNL`.

Result codes shown to the user (`ui_sd_report_result` 0093a44c, texts in 00930bcc):

| Code | Message | Code | Message |
|---|---|---|---|
| >= 0 | COMPLETED | -11 | SD CARD PROTECTED |
| -4 | SD CARD FULL | -20 | NO DATA |
| -6 | FORMAT ERROR | -104 | FILE SELECT ERROR |
| -7 | DATA ERROR | -119 | SD LID OPEN |
| -8 | NO SD CARD | other | FAILED |

### Timeouts and recovery

Normal commands wait 500 ms, plus 1 s if MD holds GIO6 low (busy). Callers retry up to 5 times (0090999c). A timeout clears both FIFOs (`link_reset`). Every command that expects a reply first empties the receive ring, so a late reply is discarded. `link_send_packet` ignores transmit timeouts and only fails for lengths above 2048.

## DSP block rings

Audio and bulk file data do not use the UART. The two DSPs exchange 2352-byte blocks (one CD frame) over their second serial port (McBSP1 on GIO8-13 [SM]), and the ARM uses ring descriptors in DSP memory:

| Address | SC to MD | Address | MD to SC |
|---|---|---|---|
| 40200/40202 | SDRAM word offset of the blocks | 4020C | DSP word address of the blocks |
| 40204 | DSP word address of the headers | 4020E | DSP word address of the headers |
| 40206 | slots | 40210 | slots |
| 40208 | read index (DSP) | 40212 | read index (ARM) |
| 4020A | write index (ARM) | 40214 | write index (DSP) |

Each block has an 8-byte header of two 32-bit values, high half first. Audio: track address, frame number (00002268). File data from MD: first value 0, second value >= 0, or -119 when aborted (00003cac). File data from SC: block number x 0x5A5A, then the number of 16-bit words, or -119 to abort (009141f4). File blocks carry at most 1024 words.

## GPIO

Direction registers (1 = input): 00238884 sets DIR0 = 3F76 and DIR1 = 7D38, and 00941eac then makes GIO8, 9, 11, 12 and 13 outputs (DIR0 = 0476). This agrees with the service manual pin list.

| GIO | Dir | Function | Code |
|---|---|---|---|
| 0 | out | digital output enable: 1 for CD, 0 for SD [SM: "prohibition"] | 0093c70c |
| 1 | in | MODE switch, low = CD PLAYER | 0093c880 |
| 2 | in | disc in slot (loading/ejecting) [SM] | 0093c8a0 |
| 3 | out | UI processor reset, high = reset [SM]; set low once at start | 00238884 |
| 5 | in | MD: shutter may close (low) [SM] | 0093c8ec |
| 6 | in | MD busy (low) | 0093c858 |
| 7 | out | abort MD transfer (low) | 0093c764 |
| 14 | out | platter motor, **low = on** | 0093c69c, 0093c6b0 |
| 15 / 17 | out / both | EEPROM SCL / SDA | 0093bdf4-0093c02c |
| 16 | out | platter reverse | 0093c6c4, 0093c6d4 |
| 18 | out | platter free wheel [SM] | 0093c6e4 |
| 19 | in | CD EJECT key, low = pressed | 0093c8c0 |
| 20 / 21 | in | SD write protect / card detect, "for test" [SM]; code unused | 0093c818, 0093c7e0 |
| 22, 25 | out | CD shutter motor | 0093c5e8 |
| 23 | out | LCD contrast PWM | 00937204 |
| 26 / 27 | in | shutter open / closed switch, low = active | 0093c5b0, 0093c5cc |
| 30 | in | low = debug board | 0093c7c4 |
| 31 | out | audio DAC latch (PCM1734 [SM]) | 0093c73c |
| 4, 24 | in | "process inspection setup", UI processor busy [SM]; not used in this range | |
| 8-13 | mixed | DSP serial port 1 to MD's DSP: BFSR, BCLKR, BDR (only input), BFSX, BCLKX, BDX [SM, names from the MD side] | 00941eac |
| 28, 29 | in | further lines from MD [SM]; not used in this range | |

Shutter motor: GIO25/GIO22 = 1/0 close, 0/1 open, 1/1 stop.

## EEPROM

Bit-banged I2C on GIO15/GIO17, device address A0, 16-bit memory address, 32-byte pages: a 24C64-type part. Checked against a simulated chip [emu].

* `eeprom_write` splits at page boundaries and waits more than 12 ms after each page instead of polling for the acknowledge. Writing the whole 8 KB takes over 3 s.
* `eeprom_detect` compares bytes 0-3 with 1000-1003. If they are equal it writes A5A5A5A5 at 0 (5A5A5A5A if that was already there) and looks for it at 1000: found = 4 KB part. The pattern is not removed.
* Bytes 0-3 are therefore not usable for data. The settings layout respects this.

| Offset | Content (0091a9a8, 0091dbf4, 0091c134) |
|---|---|
| 0000-0003 | reserved for size detection and self test |
| 0004-0005 | database version, 2 |
| 0006-0007 | flag, 1 = database has been written (inferred) |
| 0008-1FDF | panel data of 50 discs or cards (4 KB part: 22 entries, ends at 0ECD) |
| 1FF0 | contrast, u32 0-99 (4 KB part: 0FF0) |
| 1FF4 | display angle, u32 0-3 |
| 1FF8 | auto cue on/off, u32 |

## Tempo analyser

`bpm_analyse` (0093aee4) with the envelope code at 00003b08:

1. (L + R) / 2 at 22.05 kHz, second-order filter, mean of absolute values over 294 samples: one envelope value per CD frame, 75 per second.
2. Peak reference drops by 4 per value. A beat is a peak above 70 % of the reference that rose by more than 30 % of it.
3. Up to 10 candidate intervals (15 to 960 frames) are tracked, including the sum of the last two intervals.
4. A candidate that has matched 4 times, and at least as often as expected, wins. Tempo = 4500 / interval, doubled or halved into 76-150.
5. 00003b08 averages two results in a row that differ by less than 5.

Synthetic beats at 80, 100, 120, 128, 140 and 150 BPM gave the right value (at most 1 low) after 4 beats; 60 gave 120, 75 gave 150 and 200 gave 100 [emu].

The result goes to property 0x0A, corrected by the tempo setting (00906c44). The main screen shows it as three digits, blank outside 37-300 (00927298).

## Screens in this range

### Effect screen 0x12 (`ui_fx_screen`)

Property 0x1F/0x20 = vinyl simulator on/type, 0x21/0x22 = dynamic FX on/type, 0x59 = which was used last (1/2). Closes after 4.8 s without a key.

| Type | Vinyl simulator | Dynamic FX |
|---|---|---|
| 1 | SL1200 | ONE WAY |
| 2 | MAKE UP | TT DIST |
| 3 | WIDE RANGE | TT WAH |
| 4 | VIVID | AIR HAMMER |
| 5 | LOW RANGE | TT PAN |
| 6 | HIGH RANGE | AUTO PAN |
| 7 | OLD RADIO | CRUSH RING |
| 8 | TELEPHONE | RING STORM |

### SD LOAD screen 0x14 (`ui_sd_load_screen`)

Sample pad files only, numbers 001-999; panel data is not offered here. BANK +/- moves by 1 for the first 10 steps of a held key, then by 10, then by 100. EXECUTE loads (009178b8). The numbers are drawn first and the names added afterwards because each name needs a query to MD. LOAD and S.PADS lamps are on while the screen is open.

### Shared elements

* `ui_draw_title_bar`: title plate. The text rows are fixed; only the plate follows `y`.
* `ui_draw_softkey_bar`: key legends. Styles 1/5/6/7 are the same legend for display angles 0/90/180/270 (0093e120), 2/8/9/10 and 4/11 likewise. 3 = DEL NAME, 12 = YES NO, 13 = DEL.
* `ui_sd_draw_progress_bar`: used during SD transfers.
* `lcd_draw_text_box`: colours are two 16-bit values packed in the 5th argument.

## Property system (needed to read this code)

Implemented in 00919a14-0091aaf4, outside this range:

* `00919da4(id)` reads and `00919e8c(id, value)` writes a property. Low 16 bits = id: 0xxx settings and player state, 1xxx keys, 2xxx lamps, 3xxx screen control, 4xxx switches. Bits 24-31 = who writes: 01 start-up, 02 controller, 04 input drivers, 06 screens. Bits 16-23: 01 = no notification, 02 = notify even if unchanged.
* Changes are queued and delivered by 00919b64 to the listener table 002383ec and then to the current screen (table 002384bc, number in property 0x3001).
* Listeners in this range: `uilink_on_property`, `uilink_on_lamp_changed`, `uilink_on_switch_changed`, `lcd_on_contrast_changed`, `lcd_on_rotation_changed`.
* 0x3001 = open screen, 0x3002 = close, 0x300D-0x300F, 0x3013 and 0x3014 = timers in 96 ms units, 0x3010 = long press.

`00919e8c(0x600300D, 50)` therefore reads "a screen sets timer 0x300D to 4.8 s", and `00919e8c(0x6003001, 0x11)` "a screen switches to the main screen".

## Bugs and surprises

* **Table overrun.** `uilink_code_to_id` accepts code 5D, one past its table, and returns the first lamp entry, 0x0037 [emu]. If the UI ever sent 5D, the cue bank number (property 0x37) would be set to 0 or 1.
* **End marker ignored.** The three switch-scan loops (009373cc, 00937670, 00937ec0) do not stop at `90 26 7F`; they always run for 1000 empty polls [emu]. The window is a poll count, not a time, so faster code shortens it.
* **Packet decoder.** After a complete packet the state is not reset: one stray data byte makes `link_recv_packet` report the old packet again [emu]. The announced length is not checked against the 2056-byte buffer, so line noise could overwrite the variables behind it.
* **Small leak.** `eeprom_check_pattern` never frees its 4-byte buffer.
* **4 KB EEPROM.** Such a part makes `eeprom_detect` rewrite bytes 0-3 at every start.
* `link_rx_errors` and `eeprom_size` are written but never read.

## Open questions

1. Which UI versions exist, and what the UI ROM does differently from the patch.
2. How the UI ROM checks and starts the patch, and what results 01, 02 and 03 mean.
3. Property 0x4009 and message 25: relay-play output is a good fit but not proven.
4. Lamp 02 (code 30): probably tempo RESET, driven by the UI itself.
5. Meaning of the value returned by link command 11, and of 0C beyond "identifies the medium".
6. What power-on mode 4 was meant for.
8. The unknown field at +4 of the font records (001d0a00).
