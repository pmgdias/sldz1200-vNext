# Working notes

The detailed notes behind the pages in [`docs/`](../../docs/README.md): one file per region of the program, written while it was analysed. They go much deeper than the pages, but they are notes: every analyst had
their own way of marking what was tried in an emulator (**[run]**, **[emu]**, **[E]**) and what was only read or concluded; it is explained at the top of each file. Addresses are hexadecimal. Names of functions are those in [`analysis/symbols`](../symbols); where a file mentions a table of its own (`sc_play.csv`), it has been merged into
those.

Where a second reader has checked a file, trying to refute it, the corrections are listed at its end. **They take precedence over the text.** If a page in `docs/` says something different from a file here, the page is right.

| File | Contents | Second reader |
|---|---|---|
| [md_boot](md_boot.md) | MD boot loader: start, update, card reader, flash | no |
| [md_kernel](md_kernel.md) | MD: kernel, C library, main loop, DSP loader | no |
| [md_iram](md_iram.md) | MD: start-up, code in internal RAM, transfers, audio path | no |
| [md_cd](md_cd.md) | MD: CD drive, disc recognition, MP3 track list, read cache | yes, 4 corrections |
| [md_play](md_play.md) | MD: MP3 player, commands from SC | yes, 8 corrections |
| [md_files](md_files.md) | MD: the unit's own files on the card, file service | yes, 12 corrections |
| [md_ffs](md_ffs.md) | MD: file system library for these files | yes, 15 corrections |
| [md_fat](md_fat.md) | MD: file system of the SD-Audio library | yes, 6 corrections |
| [md_sd](md_sd.md) | MD: SD controller, SD-Audio driver and player | no |
| [md_sda](md_sda.md) | MD: SD-Audio library, lower half | yes, 3 corrections |
| [sc_boot](sc_boot.md) | SC boot loader | no |
| [sc_drv](sc_drv.md) | SC: drivers, links to MD and panel, lamps, EEPROM, display | no |
| [sc_iram](sc_iram.md) | SC: code in internal RAM, playback ring, platter, drawing, fonts | no |
| [sc_play](sc_play.md) | SC: playback control, what it expects from MD | yes, 5 corrections |
| [sc_state](sc_state.md) | SC: properties, stored data for 50 media | yes, 6 corrections |
| [sc_misc](sc_misc.md) | SC: settings screens, start-up, DATA ERASE | yes, 5 corrections |
| [sc_menu](sc_menu.md) | SC: sample pads, SD SAVE, naming, self-test helpers | yes, 3 corrections |
| [dsp_alt](dsp_alt.md) | DSP: receiver for sample pads | no |
| [dsp_fx_engine](dsp_fx_engine.md) | DSP: playback engine | no |
| [dsp_fx_effects](dsp_fx_effects.md) | DSP: effects | no |
| [dsp_aac](dsp_aac.md) | DSP: AAC decoder | no |

Left out on purpose: how SD-Audio's copy protection works, and functions meant only for the developers. Scripts that are mentioned were experiments and have not been kept, except for those in
[`analysis/scripts`](../scripts), [`analysis/emulators`](../emulators) and [`mod/test`](../../mod/test).
