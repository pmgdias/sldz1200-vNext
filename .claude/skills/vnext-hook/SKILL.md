---
name: vnext-hook
description: Change or extend the behaviour of the original SL-DZ1200 firmware by redirecting a function or patching a word. Use when adding a feature or fix in mod/ that touches the original MD or SC program - new entries in mod/hooks.py, new addresses in fw.ld, or new code called from the original.
---

# Change the original program

Read "How the changes work" and "Rules for further changes" in `docs/modifying.md` first. The rules there are binding; this page is only the order of work.

## 1. Understand the place

- Look it up in this order: `docs/`, `analysis/notes/`, `analysis/symbols/*.csv`, then the decompiled code in `analysis/out/` (generated; `analysis/README.md` says how to rebuild it).
- Find **all** callers, including calls through pointers and tables (`analysis/scripts/xref.py`). Note which task each caller runs in: that decides stack size, what it may wait for and how long it may take.
- Find out what the function returns on failure and which globals it changes. The replacement must do the same.
- Prefer the narrowest place. A hook that is only passed in the new case is better than one in a common path.

## 2. Make the change

| What | Where |
|---|---|
| Replace a function in MD | `ENTRIES` in `mod/hooks.py`, with the original first word read from the stock file, not guessed |
| Change one instruction or constant in MD | `WORDS` in `mod/hooks.py` |
| Change SC | `SC` in `mod/hooks.py`, code in `mod/sc/`. SC's file must not need more flash sectors than the original |
| Use an original function or variable | address in `mod/src/fw.ld` or `mod/sc/fw.ld`, declaration in `mod/src/fw.h`. The name must be in the CSV table with the same address, or the build stops |
| New code | the matching file in `mod/src/`, shared definitions in `vnext.h` |

`orig_<name>` works only if the first instruction is `stmdb sp!,{...}` (`E92Dxxxx`), because it is moved. Otherwise replace the function completely (`False`) or hook a different place.

If the original behaviour is still right in some cases, call `orig_<name>` for them instead of rewriting it.

## 3. Prove it

- Add a test to the matching `mod/test/test_*.py` that **fails without the change**. A new part must be in the `PARTS` of its file, or `run_all.py` does not run it.
- Also test the unchanged case: disc playback, SD-Audio cards going to the original code, small cards.
- Build and run everything with the `vnext-build` skill.

## 4. Document it

In `docs/modifying.md`: the table "Places changed in the original program", limits if there are new ones, and the memory table if usage changed. Mark simulated results with **[run]**. Update the item in `docs/backlog.md` and add a line to `CHANGELOG.md`. Add new names to the CSV table with an honest confidence level.

## Stop and ask first

- anything that would write to flash or to `002f0000-002fffff`, and any new way of writing to a card. Only `mod/src/storage.c` may do that, for its own file, on cards above 2 GB;
- anything that changes the boot loader area or the size checks in `build.py`;
- an expected word that does not match: find out why, never just adjust it.
