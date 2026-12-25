# SL-DZ1200 vNext

Modified firmware for the Technics SL-DZ1200, a real and rare turntable that belongs to the user. New code is added to Panasonic's v2.3 programs; there is no original source. Start with `docs/README.md` and `docs/modifying.md`.

- `mod/`: new code, build script, tests. `analysis/`: tools, notes, name tables. `docs/`: findings, and open work in `docs/backlog.md`. `tools/rea`: submodule, do not edit.
- MD plays the media and holds nearly all new code; SC runs the display and controls.

## Rules

- **Firmware output is always the full set:** `DZ12MD.DAT`, `DZ12SC.DAT` and `update-card.img`, for every build and variant. Build with the `vnext-build` skill.
- **Releases** are in `releases/<version>/` and never change; make them with the `vnext-release` skill and describe them in `CHANGELOG.md`. The turntable gets files from there, not from `mod/out-*`.
- **Never overwrite an existing build folder.** `mod/out` is version 1.0, the fallback for the real unit. Running `mod/build.py` without `--out` would overwrite it.
- **Never commit** `firmware/` or anything made from it (builds, releases, images, decompiled code). Stage files by name. Commit or push only when asked.
- **Never write to flash** from new code, and never touch `002f0000-002fffff`: this unit's SD-Audio keys cannot be restored.
- **Simulated is not confirmed.** Mark simulation results **[run]**. Only what the user saw on the turntable counts as confirmed.
- Before changing code in `mod/`, read "Rules for further changes" in `docs/modifying.md`.
