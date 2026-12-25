# Screens and menus

How SC's display menus work, what they do in unusual cases, and where new code could be attached. Addresses are in `sc_app`, hexadecimal. **[run]** = tried with the original code in an emulator.

## The screens

| Number | Function | Screen | Number | Function | Screen |
|---|---|---|---|---|---|
| 10 | `0093d40c` | start-up pictures, 6.75 s | 19 | `0092dfdc` | SD DELETE |
| 11 | `00924ef0` | main screen | 1A | `0092d8f8` | NAMING |
| 12 | `00939664` | effects | 1B | `0092e384` | SD FORMAT |
| 13 | `0092cc74` | SD SAVE | 1C | `00930bcc` | message, 1.9 s |
| 14 | `0093a8fc` | SD LOAD | 1D | `0093e3a0` | FUNCTION: contrast, auto cue level |
| 16 | `0092f190` | SAMPLE EDIT | 1E | `00940940` | DATA ERASE |
| 04 | `00920e14` | [self-test](service-functions.md#self-test) | 1F | `00933718` | after a change of medium |

The table is at `002384bc` (32 addresses).

## Good to know when using the unit

**Saving to a card**

* **NAME does not rename a set.** It saves the pads that are in memory now, under the new name. On a number that is in use, the old sounds are replaced. **[run]**
* **When a set is replaced, the old one is deleted first.** If saving then fails, for example because the card is full, both are lost.
* After REPLACE OK? has appeared, press only YES or NO. If you change the page with S.PADS/PANEL instead, the question stays active without being shown, and the key labelled DEL then saves over the set. **[run]**
* DEL on the PANEL page deletes the panel data at once, without a question.
* The unit never shows the free space of a card.

**Sample pads**

* The four pads share 32 seconds, but every pad takes up whole seconds: 8 + 8 + 7.5 + 8 seconds fit, 8.5 + 8.5 + 7.5 + 7.5 do not. **[run]**
* At most two pads play at the same time. A third one stops one of them, and pressing one of two playing pads again can also stop the other. **[run]**
* Loading a set empties the pads before the file is checked. A damaged set therefore costs the sounds in memory. **[run]**
* If START and END of a sound are moved until they meet and then apart again, the sound can begin with a piece of another pad or take up the whole memory. Erasing the pad cures it. **[run]**

**Settings**

* Contrast, display angle and auto cue are stored at every step; there is no cancel. The auto cue **level** belongs to the medium, not to the unit. See [Settings and cue points](settings.md).
* DATA ERASE stops all playback first. For a loop it always deletes both points. It does not touch the card. The points of the cue bank cannot be erased, only overwritten.

## How a screen is programmed

A screen is one function that receives events; `id` is a number of the [property system](settings.md#properties):

```c
int screen(uint id, int value);
```

| `id` (low 16 bits) | Event |
|---|---|
| 3000 | once after switching on |
| 3001, 3002 | the screen opens, closes |
| 3012 | may it close? A negative answer refuses |
| 300D, 300E, 300F | a timer has run out, if `value` is 0. `prop_set(0x0600300D, n)` starts it with n x 96 ms |
| 1000-102F | key pressed (`value` not 0) or released (0) |
| 0000-006F | a setting has changed |

| Function | Use |
|---|---|
| `prop_set(0x06003001, n)` | change to screen n |
| `0092c4d8`-`0092d8f8` | SD SAVE and NAMING as an example |
| `0090ce94(1)` | takes over the four keys below the display |
| `0093621c` | shows what has been drawn |
| `00931658(code)` | shows a message, then the main screen |

## Places for new code in SC

The modified firmware uses the [start-up screen](modifying.md#the-version-on-the-display) and, for the [song browser](modifying.md#song-browser) and [artist and title](modifying.md#artist-and-title), the entries 11 and 15 of the table of screens. An entry of this table is the simplest way in: the new function gets every
event first and hands the rest to the original one. The other places have not been used yet.

| Place | Use |
|---|---|
| screen numbers 17, 18 | in the table, but never opened by the program |
| `00942afc` | empty function, called every 6 ms |
| `00942ab8`, `00942aa4` | empty functions, called every 96 ms |
| flash from `00284400` | [free](memory-map.md#unused-space); the new code lies before it. Up to `0028ffff` an update erases no additional sector |

The empty functions consist of a single return instruction, which can be replaced by a jump. They run in the main task, may draw and use properties, and must not wait.
