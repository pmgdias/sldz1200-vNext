# Backlog

Open bugs, tests and ideas for the modified firmware. Finished work is in the [changelog](../CHANGELOG.md); results from the turntable are in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit).

* **ID:** B = bug, T = test on the turntable, F = feature, D = development tool. Numbers are never used again.
* **Priority:** 1 = next, 2 = later, 3 = perhaps.
* **Status:** open, in work, simulated (solved, but only seen in the simulation), confirmed (seen on the turntable), dropped.

## Bugs

| ID | Priority | Status | Bug | More |
|---|---|---|---|---|
| B1 | 1 | simulated | Some songs of 320 kbps that begin with digital silence start garbled. Found in 1.0, corrected in 1.1 | [Silence at 320 kbps](mp3-playback.md#silence-at-320-kbps) |
| B2 | 2 | open | An old panel file on the card hides newer cue points. Defect of the original; small effort | [Defects of the original](settings.md#defects-of-the-original) |
| B3 | 3 | open | MP3 discs of equal length share their cue points. Defect of the original | same |
| B4 | 3 | open | A change in the last moment before a medium is removed can be lost. Defect of the original | same |

## Tests on the turntable

Order and procedure: [Trying it on the turntable, in small steps](modifying.md#trying-it-on-the-turntable-in-small-steps).

| ID | Priority | Status | Test | Passed if |
|---|---|---|---|---|
| T1 | 1 | open | Going back to the original firmware | the unit works normally and shows nothing below DZ1200 |
| T2 | 1 | open | Install version 1.1, both `.DAT` files | the version and build code appear below DZ1200, and the main screen follows |
| T3 | 1 | open | With 1.1, the songs that started garbled in 1.0 (B1) | they start cleanly |
| T4 | 1 | open | Long playing at 320 kbps, also with tempo +16 % | no dropouts |
| T5 | 2 | open | CD functions: audio CD and MP3 disc | they work as with the original |
| T6 | 2 | open | Saving and loading sample pads with a card up to 2 GB | the pads come back unchanged |
| T7 | 2 | open | An SD-Audio card, if there is one | it plays as with the original |

## Features

| ID | Priority | Status | Idea | Effort |
|---|---|---|---|---|
| F1 | 2 | open | Titles from ID3 tags instead of file names | small |
| F2 | 2 | open | Skipping damaged places in a file | small to medium |
| F3 | 2 | open | More than 999 tracks, folders as albums | medium |
| F4 | 3 | open | exFAT, so that SDXC cards work as sold. Check the patent terms before distributing it | small |
| F5 | 3 | open | SD-Audio on 2 GB cards | one instruction |
| F6 | 3 | open | Saving sample pads and panel data to large cards. Writes to cards; there is an unfinished [draft](../mod/drafts/README.md) | large |

Details: [Possible next steps](modifying.md#possible-next-steps).

## Development tools

| ID | Priority | Status | Task |
|---|---|---|---|
| D1 | 2 | open | Capture the card messages (`NO MP3 FILES ON THIS CARD`, `NO FILE SYSTEM`, `READ ERROR`) as pictures in the emulator |
| D2 | 3 | open | Capture the menus and a playing track. `scscreen.py` replaces the player and the panel today |

## Keeping it up to date

* New item: next free number in its table. For a bug, write down the version, what was done and what happened.
* Only a report from the turntable makes a bug or test "confirmed". Record the report in [Changing the firmware](modifying.md#what-is-known-from-the-real-unit) first.
* Remove a bug or feature when it is confirmed and in the changelog, and a test when its result is recorded.
