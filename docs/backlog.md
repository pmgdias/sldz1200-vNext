# Backlog

Open bugs, tests and ideas for the modified firmware. Finished work is in the [changelog](../CHANGELOG.md); results from the turntable are in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit).

* **ID:** B = bug, T = test on the turntable, F = feature, D = development tool. Numbers are never used again.
* **Priority:** 1 = next, 2 = later, 3 = perhaps.
* **Status:** open, in work, simulated (solved, but only seen in the simulation), confirmed (seen on the turntable), dropped.

## Bugs

| ID | Priority | Status | Bug | More |
|---|---|---|---|---|
| B2 | 2 | open | An old panel file on the card hides newer cue points. Defect of the original; small effort | [Defects of the original](settings.md#defects-of-the-original) |
| B3 | 3 | open | MP3 discs of equal length share their cue points. Defect of the original | same |
| B4 | 3 | open | A change in the last moment before a medium is removed can be lost. Defect of the original | same |
| B5 | 3 | open | While a card is being started, MD answers other questions up to 0.75 s late (the limit is 0.5 s). SC repeats them, so nothing is lost. Since version 1.0, only seen in the simulation **[run]** | lock in `mount()`, [`commands.c`](../mod/src/commands.c) |

## Tests on the turntable

Order and procedure: [Trying it on the turntable, in small steps](modifying.md#trying-it-on-the-turntable-in-small-steps).

| ID | Priority | Status | Test | Passed if |
|---|---|---|---|---|
| T1 | 1 | open | Going back to the original firmware | the unit works normally and shows nothing below DZ1200 |
| T4 | 1 | open | Long playing at 320 kbps, also with tempo +16 % | no dropouts |
| T5 | 2 | open | CD functions: audio CD and MP3 disc | they work as with the original |
| T6 | 2 | open | Saving and loading sample pads with a card up to 2 GB | the pads come back unchanged |
| T7 | 2 | open | An SD-Audio card, if there is one | it plays as with the original |
| T8 | 1 | open | [Song browser](modifying.md#song-browser) of 1.1.001: open, scroll, load while playing and in pause, with the display angle in normal use. The version has been running on the unit; these points are not reported | names are readable and not cut by the round frame; no dropouts while scrolling; CUE and PLAY react as usual; the chosen song starts |
| T9 | 1 | open | [Artist and title](modifying.md#artist-and-title) of 1.1.002: songs with and without tags, a long title, remaining time, changing to CD and back. The version has been running on the unit; these points are not reported | both lines and the small track number are readable and not cut by the round frame; running text is not blurred; no dropouts when the song changes |

## Features

| ID | Priority | Status | Idea | Effort |
|---|---|---|---|---|
| F1 | 2 | simulated | Titles from ID3 tags instead of file names | main screen: done in 1.1.002 with F9; song browser: F10 |
| F2 | 2 | open | Skipping damaged places in a file | small to medium |
| F3 | 2 | open | More than 999 tracks, folders as albums | medium |
| F4 | 3 | open | exFAT, so that SDXC cards work as sold. Check the patent terms before distributing it | small |
| F5 | 3 | open | SD-Audio on 2 GB cards | one instruction |
| F7 | 1 | simulated | Song browser: one list of all songs, opened with EXECUTE | done in 1.1.001 |
| F8 | 2 | open | Folders in the song browser. MD can answer command 08 for the card with name, first track and number of songs of a folder; track numbers, and with them the stored cue points, stay the same | medium |
| F9 | 1 | simulated | Artist and title on the main screen, track number below CUE BANK, see [layout](#f9-artist-and-title-on-the-main-screen) | done in 1.1.002 |
| F10 | 3 | open | Titles from ID3 tags in the song browser, too. All tags would have to be read before sorting, or the list would stay in the order of the file names | medium |
| F6 | 3 | open | Saving sample pads and panel data to large cards. Writes to cards; there is an unfinished [draft](../mod/drafts/README.md) | large |

Details: [Possible next steps](modifying.md#possible-next-steps).

### F9: artist and title on the main screen

Chosen from several mockups on 25 December 2026. Rows are counted from 0 at the top of the 128 x 128 picture; everything not listed stays where it is.

| Rows | Contents | Font |
|---|---|---|
| 22 to 28 | artist, centred; about 15 characters fit, a longer one scrolls. With remaining time, `REM` on the left and the artist in the small font | 3 (6 x 8), capitals |
| 32 to 41 | title, centred; about 13 characters fit, a longer one scrolls | 0 (8 x 16), capitals; the letters start 2 rows below the top of the character |
| 106 to 112 | CUE BANK, 2 rows higher than in the original | as in the original |
| 115 to 121 | track number and number of tracks, `06/09`, centred | the small one of the song browser |

The word TRACK and the large track number disappear. Decided:

* Artist and title come from the ID3 tag, and from the file name (`Artist - Title`) if the tag is missing.
* With CD selected the original layout stays, except for the position of CUE BANK.
* The original's own running title is switched off for the card. The indicator for card access lies in the corners and does not touch the new lines.
* From 100 tracks on, the number has no leading zeros: `6/123`.

## Development tools

| ID | Priority | Status | Task |
|---|---|---|---|
| D1 | 2 | open | Capture the card messages (`NO MP3 FILES ON THIS CARD`, `NO FILE SYSTEM`, `READ ERROR`) as pictures in the emulator |
| D2 | 3 | open | Capture the menus and a playing track. `scscreen.py` replaces the player and the panel today |

## Keeping it up to date

* New item: next free number in its table. For a bug, write down the version, what was done and what happened.
* Only a report from the turntable makes a bug or test "confirmed". Record the report in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit) first.
* Remove a bug or feature when it is confirmed and in the changelog, and a test when its result is recorded.
