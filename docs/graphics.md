# Display, fonts and pictures

Everything on the display is drawn by SC and stored in `DZ12SC.DAT`. Addresses are flash addresses; file offset = address - `00100000`. [`extract_assets.py`](../analysis/scripts/extract_assets.py)
turns all fonts and pictures into PNG files:

```sh
cd analysis/scripts
python extract_assets.py ../out/assets
```

## Display

The panel has 128 x 128 dots, black or white. The window is round, so the corners are not visible; how much exactly has not been measured. The original main screen keeps its lowest lines within 57 dots of the middle. The controller understands the commands of a Toshiba T6963C (data at `06900000`, commands at `06900004`).

SC draws into two layers in SDRAM with one byte per dot:

| Layer | Address | Size | Values |
|---|---|---|---|
| picture | `018b6810` | 128 x 128 | 0 dark, 1 lit |
| overlay | `018b5810` | 128 x 32 | 0 see-through, 0F dark, other values lit |

Task 4 merges the layers, turns the picture to one of four directions (DISPLAY ANGLE) and always sends the whole screen.

## Pictures

One byte per dot, row by row, without a header: 0 = dark, 1 = lit, 0F = dark on the overlay. A table lists width, height (16 bits each) and address (32 bits) of every picture.

| Table | Number | Size | Contents |
|---|---|---|---|
| `001d0880` | 48 | 128 x 128 | "NOW LOADING" animation |
| `0020241c` | 6 | 128 x 128 | start-up animation |
| `00223a68` | 4 | 128 x 128 | background of the menus, one for each display angle |
| `0022b530` | 15 | 104 x 23, two of 12 x 12 | labels of the keys around the display |
| `0022f5a8` | 8 | 64 x 32 | curves of the vinyl simulator |
| `00233630` | 1 | 128 x 128 | background |
| `00235ea4`, `00235ed4`, `00236014`, `002383d4` | 50 | up to 106 x 14 | words and symbols |

## Fonts

16 fonts with 224 characters each, codes 20 to FF. The table at `001d0a00` has 20 bytes per font:

| Offset | Size | Meaning |
|---|---|---|
| 00 | 2 | width in dots, 0 = every character has its own width |
| 02 | 2 | height |
| 04 | 2 | not used by the program |
| 06 | 2 | number of strips per character |
| 08 | 4 | address of the dots |
| 0C | 4 | address of the width table, or 0 |
| 10 | 4 | 0 |

A character consists of vertical strips, each 8 dots wide, from left to right. A strip has one byte per row, and the highest bit is the leftmost dot. For fonts with a fixed width, a character starts at
`address + (code - 20) x strips x height`. The width table of font 5 has four bytes per character: width, 0, and the 16-bit offset of the character; it has `width / 8 + 1` strips.

| Font | Size | Codes 80 to FF | Used for |
|---|---|---|---|
| 0 | 8 x 16 | symbols, accented letters | menus |
| 3 | 6 x 8 | symbols | most screens |
| 6 | 8 x 10 | symbols | the word TRACK |
| 11 | 16 x 28 | symbols | the text DZ1200 |
| 12 | 14 x 21 | Windows-1252 | main screen |
| 13, 15 | 8 x 12 | Windows-1252 | main screen |
| 14 | 6 x 8 | Windows-1252 | main screen |
| 1, 2, 4, 5, 7 to 10 | 8 x 16 to 16 x 28 | various | nothing found |

## Changing them

A picture or character can be replaced by overwriting its bytes in `DZ12SC.DAT`, as long as the size stays the same. The updater does not check the contents. This has not been tried.
