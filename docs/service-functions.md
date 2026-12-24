# Key combinations and service functions

Functions the manuals describe but the front panel does not show. SM = service manual, chapter 10 and 11; OM = owner's manual. Sources: see [Sources](sources.md). **[run]** = tried with the original code in an emulator.

| Keys | Function | Erases or writes | From |
|---|---|---|---|
| CUE PADS 1 to 4 while switching on | [firmware update](firmware-update.md) | the programs of both processors | SM |
| EXECUTE and SAMPLE PAD 3 while switching on | self-test, see below | depends on the page | SM |
| SAMPLE PADS 1 and 4 while switching on, until `INITIALIZED` appears | back to factory settings | cue points, loops and settings stored in the unit | OM |
| CD EJECT while switching on | forced eject | | OM |
| SAVE for 5 seconds, until `FORMAT OK?` appears | format the card (needs confirmation) | **everything on the card** | OM |
| DISPLAY ANGLE for 2 seconds | contrast, 1 to 100 | the setting | OM |

None of them brings back an older firmware. Factory settings do not touch the programs.

## Self-test

The two track buttons below the display change the page.

| Page | What it does | Passed when |
|---|---|---|
| 1 DEVICE TEST | checks ROM, RAM and settings memory, and whether CD drive and card interface answer. A CD plays its first track. All LEDs flash | `OK` on the display. **SC's ROM and RAM test is faulty:** it compares only the first word and also says OK if the rest is erased **[run]** |
| 2 TT BRAKE TEST | measures how far the platter turns after the brake has been applied. Run FAST first, then SLOW | FAST: 15,858 counts or fewer (80 degrees). SLOW: 11,894 counts or more |
| 3 TT SPEED TEST | platter speed at 0, +50 % and -50 %. Wait for a steady speed before pressing TEST | difference between highest and lowest value within 12 |
| 4 SW & LED TEST | press every key, move the slider, open the card lid; each key lights its LED | all LEDs of the pads light up |
| 5 LCD TEST (LED TEST in the manual) | shows test pictures | by eye |
| 6 SD SAVE/LOAD | writes 1 KB as `TEST.TET` to the card, reads it back and deletes it | `OK` |
| 7 INITIAL | factory settings, also for the 50 stored media; the contrast stays | |
| 8 CD UNIT TEST 1 | plays 5 seconds of the first and of the last track, ejects, loads again after 10 seconds, without end | |

* Page 6 needs a card of up to 2 GB, also with the [modified firmware](modifying.md#limits-of-this-version): it uses the part of the program that knows only small cards.
* The program contains one more function, SD KEY WRITE. **[Never run it](rollback.md#never-do-this).**
