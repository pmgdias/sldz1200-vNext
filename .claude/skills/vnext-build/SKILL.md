---
name: vnext-build
description: Build and test the modified SL-DZ1200 firmware. Use whenever firmware files are to be built, rebuilt, tested or prepared for the turntable, including after a change in mod/ and when asked for "the files", "the img" or an update card. Always delivers DZ12MD.DAT, DZ12SC.DAT and update-card.img together.
---

# Build the firmware

The result is always the complete set, for every variant: `DZ12MD.DAT`, `DZ12SC.DAT` and `update-card.img`.

Build with the script here, not with `mod/build.py` directly. `build.py` writes to `mod/out` by default, and that folder holds version 1.0, the user's fallback. The script makes a new `mod/out-<name>` each time, refuses existing folders, and checks that the image contains the same two files.

```sh
python .claude/skills/vnext-build/scripts/make_build.py --test
```

| Option | Use |
|---|---|
| `--name 1.2` | folder `mod/out-1.2`; the default is version and time |
| `--only-bitrate` | the smallest change: 320 kbps from discs. `--test` then runs only the update simulation, because the other tests need the full version |
| `--test` | all tests, a few minutes. Run it in the background. Leave it out only for a quick compile check |

## Before building

- `git status`: another session may have uncommitted work in `mod/`. Say so if the build would include it.
- If the files will be installed and differ from the last installed version, `VERSION` in `mod/build.py` should go up. Ask before raising it.
- Compiler: Arm GNU toolchain 15.2 is the tested version. The script looks in `ARMGCC`, the search path and `~/tools/arm-gnu-toolchain-*`; `--gcc <path>/bin/arm-none-eabi-` overrides that. Tests also need `unicorn`, `numpy` and `ffmpeg`. Ask before installing anything.

## Handing it over

Give the user:

1. the full paths of all three files, and the two display lines from `version.txt`;
2. the test result as it was. If tests failed or were not run, say so first and do not call the build ready to install;
3. which to use: the two `.DAT` files are copied onto a card the updater already accepts; `update-card.img` is written with a raw image writer and **erases the card**. Both `.DAT` files always go together.

Passing tests mean "works in the simulation", not "works on the turntable". Procedure: `docs/firmware-update.md`, section "Doing an update". Way back: `docs/rollback.md`; the original set is in `stock/` inside the build folder.

Never commit build output or anything from `firmware/`.
