# Modified firmware

New code for the MD processor of the SL-DZ1200: MP3 up to 320 kbps, ordinary MP3, WAV and AIFF files from the SD card, and cards larger than 2 GB with FAT32 or exFAT. SC shows the version when the unit is switched on.
**All versions from 1.0 to 1.1.006, and 1.1.008, have been running on a real turntable. Of what was new since 1.1.005, only the new pitch lock has been reported from there; the rest, and versions 1.1.009 to 1.1.013, have only been simulated.** What was seen there, what it does, how it works, its limits and the order in which to try it are described in
[Changing the firmware](../docs/modifying.md). How to get back to the original: [Going back](../docs/rollback.md).

```sh
python build.py --gcc /path/to/bin/arm-none-eabi-       # makes out/DZ12MD.DAT, out/DZ12SC.DAT and out/update-card.img from the original files in ../firmware
python test/run_all.py                                  # needs ffmpeg and the Python packages unicorn and numpy
```

| File | Contents |
|---|---|
| `hooks.py` | every place that is changed in the original program, with the expected contents |
| `build.py` | compiles, links, applies the changes, checks the result |
| `sc/` | the new code for SC: `version.c` shows the version on the start-up screen, `browser.c` is the song browser, `figures.c` is the measurement page, `halo.c` draws the main screen HALO, `mainscreen.c` the other one, CLASSIC, and finds out artist, title, beats per minute and key for both, `beat.c` measures the exact tempo and makes the beat jump, `platter.c` switches pitch lock off while scratching, `settings.c` is the page with new settings and the pitch bend, `points.c` changes the cue points with the song, `pitch.c` is the new pitch lock, `output.c` opens DIGITAL OUT for the card, `ui.h` is shared by all |
| `src/boot.S` | copies the new code from flash to SDRAM at start-up |
| `src/sdcard.c` | starts SD, SDHC and SDXC cards, reads sectors, and writes those that `storage.c` allows |
| `src/disk.c`, `src/fatfs/` | FatFs R0.16 by ChaN, with exFAT and writing ([licence](src/fatfs/LICENSE.txt)); the tables for East Asian code pages were removed |
| `src/library.c` | finds the MP3, WAV and AIFF files and their folders, sorts them, makes the names displayable, and finds the next first letter |
| `src/mp3file.c` | tags, length, position of every frame; what to do with damaged places |
| `src/wav.c`, `src/fast.S` | WAV and AIFF files: format, length, audio; the inner loops for 24 bits, 48 kHz and AIFF, which run from internal RAM |
| `make_filter.py`, `src/filter48.h` | the filter from 48 to 44.1 kHz: how it is calculated, and the result |
| `make_halo.py`, `sc/halo_letters.txt`, `sc/halo_dots.h` | letters and ring of the main screen HALO: how the tables are made, the letters as a readable file ([licence](sc/halo_letters_licence.txt)), and the result |
| `src/storage.c` | cue points of every song in `SLDZ1200/POINTS.DAT` on the card |
| `src/tags.c` | artist, title, beats per minute and key from ID3 tags, or the file name |
| `src/measure.c` | figures for the measurement page, decoder test, card test |
| `src/player.c` | file functions for the original MP3 player, silence for damaged places, audio requests |
| `src/commands.c` | answers to SC; decides what kind of card is in the slot |
| `src/fw.h`, `src/fw.ld` | functions and variables of the original program that are used, with their addresses |
| `test/mdsim.py` | runs the complete MD program in an ARM emulator, with models of the SD controller, the card, an empty CD drive and the audio link |
| `test/sdmodel.py`, `test/fatimage.py` | the SD controller with different kinds of cards; FAT volumes of any size |
| `test/strictmodel.py` | a second, stricter model of the controller, with a switch for everything that only the real chip can tell |
| `test/scscreen.py` | runs SC's screens and collects the pictures |
| `test/clocks.py` | how long every instruction takes on the unit, for tests in real time |
| `test/pictures.py` | pictures of the display, from the complete SC and MD programs of a build: messages about a card, main screen, browser, menus |
| `test/test_*.py` | the tests |
| `drafts/` | [not part of the firmware](drafts/README.md): unfinished code for saving sample pads to large cards |

The firmware files belong to Panasonic and are not part of this repository. `out/` contains them after a build and is ignored by git.
