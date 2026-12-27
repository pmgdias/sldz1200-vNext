# Analysis toolkit

Scripts that take the two update files in `firmware/` apart and turn them into something readable. Everything they
write goes to `analysis/out/`, which is not tracked by git because it is derived from Panasonic's firmware. What is
tracked is the knowledge: the scripts and the name tables in `analysis/symbols/`.

The findings themselves are in [`docs/`](../docs/README.md), the detailed working notes in [`notes/`](notes/README.md).

## Setup

* Python 3.12 with `pip install capstone unicorn numpy pillow`
* For decompilation only: [Ghidra 12.2](https://github.com/NationalSecurityAgency/ghidra/releases) and a JDK 25, plus
  PyGhidra, which ships with Ghidra:
  `pip install --no-index -f <ghidra>/Ghidra/Features/PyGhidra/pypkg/dist pyghidra`
* Set `GHIDRA_INSTALL_DIR` and `JAVA_HOME`.

## Rebuilding everything

```sh
cd analysis/scripts
for i in md_boot md_app sc_boot sc_app; do
  python ghidra_build.py  $i ../out/ghidra/$i          # import, find functions, analyse   (about 1 minute)
  python ghidra_export.py $i ../out/ghidra/$i ../out/$i # apply names, decompile everything (about 30 seconds)
done
python dspscan.py --out ../out/dsp                     # DSP disassembly and data
python dsplift.py ../out/dsp                           # DSP pseudo-code
python extract_assets.py ../out/assets                 # fonts and bitmaps
python build_elf.py ../out/elf                         # ELF files for IDA, Binary Ninja, Ghidra, objdump...
```

The four images are independent, so they can run in parallel. The Ghidra projects can be opened in the Ghidra GUI
afterwards.

`analysis/out/<image>/` then holds:

| File | Contents |
|---|---|
| `c/<address>_<name>.c` | one decompiled function per file, with callers and callees |
| `asm.lst` | annotated disassembly |
| `functions.tsv` | every function: size, callers, callees, strings |
| `globals.tsv` | every RAM and register address with the functions that read and write it |

## The scripts

| Script | Purpose |
|---|---|
| `fwimage.py` | Memory model: what each file contains and where it runs. Start here. |
| `flashmap.py` | Accounts for every byte of both files |
| `armscan.py` | Finds all ARM functions without heuristics from a disassembler |
| `rtsid.py` | Identifies compiler-runtime functions by running them in an emulator |
| `fnmatch_arm.py` | Finds identical functions in the four ARM programs and copies names across |
| `kernelcfg.py` | Dumps the RTOS task, semaphore, event-flag and interrupt tables |
| `ghidra_build.py`, `ghidra_apply.py`, `ghidra_export.py` | Ghidra project, names and registers, text export |
| `build_elf.py` | Wraps each program in an ELF file with sections and symbols |
| `make_svd.py` | Writes `dsc25.svd`, a register description for tools that read CMSIS-SVD |
| `c54x.py` | TMS320C54x disassembler |
| `dspscan.py`, `dsplift.py` | Extract, disassemble and lift the six DSP programs |
| `fnmatch_dsp.py` | Finds functions shared between DSP programs |
| `sldtool.py` | Packs and unpacks `.SLD` compressed update files |
| `simulate_update.py` | Runs a complete SD-card update with both boot loaders in emulators: test files or a card image before flashing them. With `--card-mb` also the updater's own card driver |
| `make_card_image.py` | Builds an SD card image the boot loader accepts |
| `rollback_test.py` | Shows that the original firmware can be put back after a modified or interrupted update |
| `emu_flash.py`, `emu_card.py` | Smaller experiments: the flash routines on each supported chip, and which card formats are accepted |
| `emu_bitrate.py` | Runs the original 192 kbps check with files of different bit rates |
| `emu_heap.py` | Runs the complete SC program through 36 scenarios and reports whether original code uses the memory that the new code takes |
| `ui_patch.py` | Extracts and disassembles the patch for the panel processor |
| `extract_assets.py` | Fonts and bitmaps to PNG |
| `peek.py`, `xref.py`, `bundle.py` | Look at memory, find references, join functions into one file |
| `merge_names.py`, `symbols.py` | Maintain the name tables |

The folder [`emulators/`](emulators) holds larger models that other programs use:

| Module | Purpose |
|---|---|
| `c54emu.py` | TMS320C54x emulator for the DSP programs |
| `dsp_fx.py` | SC's player program: plays audio from a simulated SDRAM at any speed, with pitch lock |
| `dsp_mp3.py` | The MP3 decoder programs with the parts of the DSP's ROM they need; measures the load |
| `sc_sim.py` | SC's playback program with a model of MD, for testing what SC accepts |
| `sc_unit.py` | The complete SC program from power-on, with its kernel, all tasks and interrupts; models of the panel, the EEPROM, the DSP, and MD with a card. Keys can be pressed and the display saved as a picture |

The folder [`pitchlock/`](pitchlock) compares ways of doing pitch lock by what they do to kick drums, see [Better pitch lock](../docs/pitch-lock.md): `pitchlock.py` has the methods and
writes sound files, `compare.py` measures them and tries the new DSP code in the emulator, `real_songs.py` measures them, and finished builds, with a folder of real songs, and `between.py` measures what happens between the kicks.

A simulator for the complete MD program is part of the modified firmware: [`mod/test/mdsim.py`](../mod/test/mdsim.py).

## Name tables

`symbols/<program>.csv` has one row per named function or variable:

| Column | Meaning |
|---|---|
| `address` | run-time address (DSP programs: word address) |
| `kind` | `func`, `data` or `code` (a label inside a function) |
| `name`, `prototype` | applied to the Ghidra project; the prototype is optional |
| `confidence` | `high` = the code proves it, `medium` = strong inference, `low` = plausible |
| `comment` | what it does and why we think so |

`registers.csv`, `external_md.csv` and `external_sc.csv` name the chip's peripheral registers and the devices on the external
bus. To add or fix a name, edit the CSV and rerun `ghidra_export.py`; the change shows up everywhere.

## How the tools were checked

* **Memory model:** the last section copied by each application ends exactly at the end of its file.
* **ARM function finder:** explains 98.5-99.6 % of the ARM code bytes in the applications; what is left are constants.
* **Runtime functions:** named only after every trial of an emulated run matched the expected result.
* **C54x disassembler:** compared with GNU binutils' `tic54x` for all 65,536 first words and all second words of the two-word
  shift family. Mnemonics, lengths and operands agree for every valid encoding, apart from a known binutils defect with
  indirect register operands. All 85,502 code words of the six DSP programs decode.
* **`.SLD` format:** the firmware's own decoder, run in an emulator, reproduces files packed by `sldtool.py`.
* **C54x emulator:** the MP3 decoder of the firmware, run in it, gives the same samples as ffmpeg for 12 test files.
* **Update process:** both boot loaders were run against each other in emulators with the real v2.3 files. The simulated update takes
  104 seconds; the service manual says about two minutes. A refused card ends with the third pad flashing, as owners reported.

## Using rea

[`tools/rea`](../tools/rea) is included as a submodule. On Windows its Ghidra bridge does not accept raw ARM images, so
the pipeline above drives Ghidra directly. Its offline firmware inspectors do work, given the register description:

```sh
python make_svd.py compact.svd --compact
rea inspect-firmware-mmio md_app_sdram.bin --architecture arm-a32 --base-address 0x00900000 --svd-xml "$(cat compact.svd)" --json
```

rea needs Node.js 22.23.4+, 24.22.1+ or 26.12.1+.
