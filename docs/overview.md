# System overview

The SL-DZ1200 is a small network of three processors. The service manual calls them **SC** ("Scratch"), **MD** ("Media") and
**UI**. The two update files contain the complete software of SC and MD, plus a patch that SC loads into UI at every start.

```mermaid
flowchart LR
  subgraph panel [Panel]
    UI["UI: Renesas M30622 (M16C)<br/>buttons, LEDs, tempo slider,<br/>platter sensor"]
  end
  subgraph scb [SC side]
    SC["SC: TI TMS320DSC25<br/>ARM7TDMI + C54x DSP"]
    SCM["flash 2 MB<br/>SDRAM 16 MB<br/>I2C EEPROM"]
    LCD["LCD 128 x 128"]
    DAC["DAC PCM1734<br/>digital out TC9271"]
    MOT["platter motor<br/>AN6680 / AN6675"]
  end
  subgraph mdb [MD side]
    MD["MD: TI TMS320DSC25<br/>ARM7TDMI + C54x DSP"]
    MDM["flash 2 MB<br/>SDRAM 8 MB"]
    CD["CD drive (ATAPI)"]
    SD["SD card via MN5772"]
  end
  UI <-->|"MIDI messages, 31,250 baud"| SC
  SC <-->|"control link, 281,250 baud"| MD
  MD -->|"audio data (McBSP)"| SC
  SC --- SCM
  SC --> LCD
  SC --> DAC
  SC --> MOT
  MD --- MDM
  MD --- CD
  MD --- SD
```

| | SC | MD | UI |
|---|---|---|---|
| Part | IC14, `C0ZBZ0000910` | IC34, `C0ZBZ0000910` | IC2, `C2CBHH000043` |
| Chip | TI TMS320DSC25 | TI TMS320DSC25 | Renesas M30622 |
| Job | playback, scratching, effects, pads, display, motor | CD, SD card, file systems, MP3/AAC decoding | reads the controls, drives the LEDs |
| Software | `DZ12SC.DAT` | `DZ12MD.DAT` | own ROM (not in the files) + 4,944-byte patch inside `DZ12SC.DAT` |
| Operating system | TOPPERS/JSP, 4 tasks | TOPPERS/JSP, 5 tasks | |
| DSP programs | 2 | 4 | |

## The DSC25

A chip TI made for digital still cameras, also used in the Archos media players. It combines a 32-bit ARM7TDMI, which runs the application,
with a TMS320C54x DSP that does the audio work. The ARM loads the DSP's program into on-chip memory and starts it; both then exchange data
through a shared window and SDRAM. Because the DSP memory is small (32K words), the firmware swaps DSP programs depending on what is
being played.

## What is in the update files

Each file is an image of one flash chip and holds two separate ARM programs: a **boot loader** in the first 64 KiB and the
**application** from offset `0x10000`. DSP programs, fonts and pictures are embedded in the applications.

| Contents | `DZ12MD.DAT` | `DZ12SC.DAT` |
|---|---|---|
| Boot loader | 28 KB | 24 KB |
| Application code (ARM) | 234 KB | 291 KB |
| DSP programs | 138 KB | 70 KB |
| Fonts and pictures | | 1,087 KB |
| Panel processor patch | | 4.8 KB |
| Other tables | 7 KB | 24 KB |
| Padding | 36 KB | 40 KB |
| **Total** | **452,656 bytes** | **1,577,440 bytes** |

The [byte-level map](memory-map.md#flash-layout) accounts for every region.

### DSP programs

TI's build tools left a time stamp and the name of the configuration file in each DSP program. They are the only build dates in the firmware.

| Program | Side | Built | Configuration | Purpose |
|---|---|---|---|---|
| `md_dsp_mp3` | MD | 6 Aug 2003 14:27:40 | `dsc25mp3.cdb` | passes on CD audio; contains an MP3 decoder that is not used |
| `md_dsp_mp3b` | MD | 6 Aug 2003 14:27:40 | `dsc25mp3.cdb` | MP3 decoder |
| `md_dsp_aac` | MD | 22 Aug 2003 20:10:27 | `dsc25aac.cdb` | AAC decoder |
| `md_dsp_alt` | MD | 29 May 2003 15:39:43 | `lab10.cdb` | receives sample pads from SC for saving |
| `sc_dsp_fx` | SC | 13 Apr 2004 19:34:44 | `lab10.cdb` | playback and effects |
| `sc_dsp_mp3` | SC | 16 Jul 2003 13:01:01 | `dsc25mp3.cdb` | sends sample pads to MD for saving; contains the unused decoder too |

The time stamp belongs to the configuration, not necessarily to the last change of the code: two programs share one although their code
differs. The decoders are built on TI's published "Reference Framework 3" MP3/AAC player for this chip.

## Size and origin of the code

The analysis found 1,256 ARM functions in the MD application, 1,368 in the SC application and 325 in the two boot loaders, and between 157 and
260 functions in each DSP program.

Bought-in or standard parts are the TOPPERS/JSP real-time kernel, a FAT file system by Hiroyuki Ohnuki, TI's DSP/BIOS and decoder
framework, and the compilers' runtime libraries. The rest was written for this product.

## Terms used in these documents

* Addresses such as `sc_app 0090b5c0` are run-time addresses in one of the four ARM programs: `md_boot`, `md_app`, `sc_boot`, `sc_app`.
* DSP addresses count 16-bit words.
* "Panel note" is the number that identifies a button or LED in the MIDI messages between SC and UI.
