# Memory map

What each ARM processor sees, and how the two flash images are laid out. SC and MD are the same chip, so most of this applies to both.

## Address space

| Range | Contents |
|---|---|
| `00000000-00007FFF` | internal RAM, 32 KB: exception vectors, stacks for start-up and interrupts, time-critical code |
| `00030000-00030FFF` | peripheral registers |
| `00040000-0005FFFF` | DSP memory; ARM address = `0x40000` + 2 x DSP word address |
| `00100000-002FFFFF` | flash, 2 MB |
| `00900000-010FFFFF` (MD), `00900000-018FFFFF` (SC) | SDRAM, 8 MB on MD and 16 MB on SC |
| `05100000` (MD) | SD card controller, MN5772; its registers sit at twice the usual offsets |
| `06900000` (MD) | CD drive, ATA registers at `+10` to `+2C` |
| `06900000` (SC) | display controller: data at `+0`, command and status at `+4` |

At start-up an application clears its RAM, copies a small part of its code to internal RAM and the main part to `00900000`, and runs from there. The
boot loaders run from flash and internal RAM.

## Peripheral registers

TI never published a register manual for this chip. The names come from related parts and an open-source project for the same chip, checked against
the way the firmware uses them ([sources](sources.md)). All registers are listed in [`registers.csv`](../analysis/symbols/registers.csv).

| Offset | Block | Use |
|---|---|---|
| `000`, `180` | timers 0 and 3 | system tick (1 ms in the applications, 2 ms in the boot loaders); start-up delays |
| `280` | serial port 1 | SC only: sets up the audio DAC |
| `300`, `380` | UART 0 and 1 | SC: panel and MD; MD: UART 0 to SC |
| `400` | watchdog | used to reset the chip after a fault |
| `500` | interrupt controller | |
| `580` | GPIO | |
| `600` | DSP control | reset and start of the DSP |
| `680`, `800` | on-screen display, video | contrast voltage of the LCD; the rest only on development boards |
| `880` | clock control | |
| `900`, `980`, `A00` | bus, SDRAM and external memory | includes a DMA channel |
| `A80` | SD card controller | only in SC's boot loader, for a factory connector |

### Clocks

All from a 27 MHz crystal; frequency = 27 MHz x M / N.

| Register | MD | SC | Frequency | Feeds |
|---|---|---|---|---|
| `30880` | `0063` | `0021` | **54 MHz** | ARM, timers, UARTs |
| `30882` | `0072` | `0072` | 94.5 MHz | DSP |
| `30884` | `0093` | `0031` | 81 MHz | SDRAM |

The 54 MHz is certain: all four programs use that number in their timer and baud-rate calculations, and it gives exactly the MIDI speed on the panel link. Which
of the other two feeds the DSP and which the SDRAM is taken from the open-source project.

### Pins

| SC pin | Function | MD pin | Function |
|---|---|---|---|
| 0 | digital output enable | 0 | disc detect |
| 1 | MODE switch, low = CD PLAYER | 1 | interrupt from the SD controller |
| 2 | disc in slot | 5 | to SC: low = shutter may close |
| 3 | panel processor reset | 6 | to SC: low = busy |
| 5, 6 | from MD: shutter, busy | 7 | from SC: low = cancel |
| 7 | to MD: low = cancel | 8-13 | DSP serial link to SC |
| 8-13 | DSP serial link to MD | 16 | clock for the SD controller |
| 14 | platter motor, low = on | 17 | reset of the SD controller |
| 15, 17 | EEPROM clock and data | 18 | reset of the CD drive |
| 16 | platter reverse | 30 | low = development board |
| 18 | platter free wheel | | |
| 19 | CD EJECT key, low = pressed | | |
| 22, 25 | CD shutter motor | | |
| 23 | LCD contrast | | |
| 26, 27 | shutter open / closed | | |
| 30 | low = development board | | |
| 31 | audio DAC latch | | |

Any fault of the ARM processor (undefined instruction, bad memory access) starts the watchdog and resets the chip, without a message.

## Flash layout

`python flashmap.py` in [`analysis/scripts`](../analysis/scripts) derives this from the structures the firmware itself uses. About 98 % of all bytes belong to a named
structure; the rest are small tables between them. File offset = flash address - `00100000`.

### `DZ12MD.DAT`

| Flash address | Size | Contents |
|---|---|---|
| `00100000` | 28.2 KB | boot loader |
| `0010709e` | 35.8 KB | padding |
| `00110000` | 1.4 KB | start-up code and initial values |
| `001105b0` | 39.8 KB | DSP program `md_dsp_mp3` |
| `0011a4b8` | 39.6 KB | DSP program `md_dsp_mp3b` |
| `00124314` | 35.1 KB | DSP program `md_dsp_aac` |
| `0012cf84` | 23.2 KB | DSP program `md_dsp_alt` |
| `00132c58` | 6.9 KB | tables; hardware set-up code from `001341e0` |
| `001347c0` | 12.1 KB | code for internal RAM (runs at `000001f0`) |
| `00137820` | 220.0 KB | main code (runs at `00900000`) |

### `DZ12SC.DAT`

| Flash address | Size | Contents |
|---|---|---|
| `00100000` | 24.0 KB | boot loader |
| `00106006` | 40.0 KB | padding |
| `00110000` | 2.1 KB | start-up code and initial values |
| `00110880` | 768.4 KB | "NOW LOADING" pictures, 48 of 128 x 128, and their table |
| `001d0a00` | 84.4 KB | 16 [fonts](graphics.md#fonts) and their table |
| `001e5bc4` | 18.1 KB | screen background and a small header |
| `001ea41c` | 96.0 KB | start-up animation, 6 pictures |
| `0020244c` | 39.8 KB | DSP program `sc_dsp_mp3` |
| `0020c358` | 29.8 KB | DSP program `sc_dsp_fx` |
| `00213a68` | 137.5 KB | screens, icons and labels |
| `00236050` | 4.8 KB | [patch for the panel processor](protocols.md#panel-patch) |
| `002373a0` | 5.2 KB | tables: keys, lamps, screens, RTOS objects |
| `00238884` | 1.5 KB | hardware set-up code |
| `00238e60` | 15.0 KB | code for internal RAM (runs at `00000320`) |
| `0023ca70` | 273.9 KB | main code (runs at `00900000`) |

### Unused space

The files are smaller than the flash chips. Up to the size the boot loaders accept, this much is free after the end of each image:

| | Image ends at | Limit of the updater | Free |
|---|---|---|---|
| MD | `0016e830` | `002f0000` | 1,578,960 bytes |
| SC | `002811e0` | `00300000` | 519,712 bytes |

MD's updater stays clear of the last 64 KB of its chip, which the application uses itself. No other access to the free areas was found.
