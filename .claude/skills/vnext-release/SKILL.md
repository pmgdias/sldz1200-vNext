---
name: vnext-release
description: Make a numbered release of the modified SL-DZ1200 firmware in releases/. Use only when the user asks for a release or a new version number, not for ordinary builds (vnext-build does those).
---

# Make a release

A release is a finished folder that never changes afterwards. Builds in `mod/out-*` are for work; the turntable gets files from `releases/`.

```
CHANGELOG.md             tracked: what changed in each version
releases/                ignored by git: contains Panasonic's code
  1.1/
    DZ12MD.DAT  DZ12SC.DAT  update-card.img     install these
    version.txt  INSTALL.txt  CHANGES.md  SHA256SUMS
    bitrate-only/        same three files, smallest change
    original/            same three files, Panasonic's v2.3
```

Releases before 1.1.010 have no `update-card.img` any more: the user had them deleted on 2026-12-29 to save space, and their `SHA256SUMS` still lists them. `make_card_image.py` makes the same image again, byte for byte, from the two `.DAT` files. `--mb 64` is needed:

```sh
python analysis/scripts/make_card_image.py card.img --mb 64 --md releases/1.0/DZ12MD.DAT --sc releases/1.0/DZ12SC.DAT
```

## Steps

Before step 1, show the open bugs, tests, features and development tools and wait for the answer, as described in the `vnext-build` skill under "Show the backlog first". The release script builds, too.

1. Agree on the number with the user. Small corrections and features raise the second digit. The display has room for `VNEXT ` and four characters.
2. Set `VERSION` in `mod/build.py`, and add a section to `CHANGELOG.md`: what the user notices, known problems, and whether it was only simulated. Update version numbers in `docs/modifying.md` and the status of solved items in `docs/backlog.md`.
3. The source must be committed. Ask before committing; stage files by name.
4. Run in the background, it takes several minutes:

   ```sh
   python .claude/skills/vnext-release/scripts/make_release.py
   ```

   It builds and tests both variants and creates the folder only if everything passed. Never assemble a release by hand to get around a failed check. Its two builds in `mod/` are deleted when the release is complete, and stay after a failure.
5. For a change to `build.py`, `hooks.py`'s SC part or anything about memory layout, also run `analysis/scripts/rollback_test.py --full` with the released files.
6. Give the user the folder, the display lines, the test result, and what is still unconfirmed on the unit.

A tag (`v1.1`) or a push only when the user asks. Never upload the files, for example to a GitHub release: they contain Panasonic's firmware.
