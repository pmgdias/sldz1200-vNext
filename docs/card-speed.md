# Reading speed of the SD card

What limits the new card driver ([`sdcard.c`](../mod/src/sdcard.c)), and what could make it faster. Researched on 25 December 2026. Only the display of the data lines has been built, in version 1.1.004.

**In short:** the card is fast enough for everything that is planned. Faster reading would mainly shorten cueing. The card is read with [four data lines](#one-data-line-or-four), so if more speed is ever needed, the copying by the processor is the place to begin.

Marks: **measured** = on the real unit, **[run]** = in the simulation, **[code]** = read from the program, **estimated** = calculated, see [the estimates](#how-the-estimates-were-made).

## Is it fast enough?

| | KB per second |
|---|---|
| New driver, card test, in order and scattered, **measured** | [1066 and 1064](modifying.md#what-is-known-from-the-real-unit) |
| Original driver, long reads **[run]** | 250 to 500 |
| MP3 with 320 kbps | 40 |
| WAV, 16 bits: normal tempo, +16 %, +50 % | 176, 205, 265 |
| WAV, 24 bits: normal tempo, +16 % | 265, 307 |

For an MP3 file of 320 kbps the card takes about 1 of the 19 ms that pass for every frame. Even a card that needs no time at all would raise `SPEED` only from the measured 1.36 to about 1.43 (estimated). Wider tempo ranges depend on the decoder, not on the card.

## Where the time goes

Nearly every read of 32 KB (64 sectors) takes 30 ms in the real unit, about 0.47 ms per sector.

* **Half of the time belongs to somebody else.** The main loop (task 1) never waits, and tasks of equal priority [take turns of 1 ms](kernel.md#time). So the driver, in task 2, runs only every other millisecond. **[code]** The simulation starts the main loop only once every 12 ms. That
  explains about a factor of 2 of the 3.5 by which it is too fast; for the rest, see [below](#one-data-line-or-four).
* **The processor copies every sector,** 2 bytes at a time, with 19 instructions for 16 bytes. The code runs from SDRAM, so every instruction has to be fetched from there. **[code]**
* **The bus to the controller** is set to 14 clocks of 54 MHz for each access. That makes 66 µs per sector, or at most about 7,500 KB per second. The assignment of this setting to the controller is [inferred](../analysis/notes/md_iram.md).
* **The SD clock** makes no difference as long as the copying is the limit: 13.5 and 25 MHz gave the same speed **[run]**.
* **Small clusters** cost additional commands, because FatFs ends a read at the end of every cluster, even if the file goes on right behind it. For 5 seconds of WAV from an unfragmented file **[run]**:

  | Cluster | Read commands | Average size |
  |---|---|---|
  | 4 KB | 224 | 3.9 KB |
  | 32 KB | 29 | 29.8 KB |

  The card test reads without FatFs and does not show this effect. While files were read, the measured card gave 1028 KB per second, nearly as much as in the card test, so its clusters are probably not small.

## One data line or four?

**Four.** The owner read `CARD, 4 LINES` in the card test of version 1.1.004 on 26 December 2026. **measured** Whether it was the card of the speed measurement was not reported.

Two explanations had fitted the measured 30 ms, because the driver starts a card with four data lines and falls back to one if the first read fails. With four lines, the left column applies: slow copying. It is still an estimate.

| Estimated | Four lines, slow copying | One line |
|---|---|---|
| Time on the data lines, per sector | 77 µs | 305 µs |
| Time to copy a sector | about 230 µs | 55 to 230 µs |
| KB per second if reads are not interrupted (change 3) | about 2,100 | about 1,600 |
| KB per second if copying takes half the time (change 5 or 6) | about 2,000 to 2,150 | about 1,200 |
| KB per second with both | about 3,800 to 4,100 | about 1,600 |

**For other cards:** from version 1.1.004 on, the card test of the [measurement page](modifying.md#measurement-page) says `CARD, 4 LINES` or `CARD, 1 LINE`. With one line, the first question is why the four do not work.

## Possible changes

In the order in which they are worth trying. F33 in the [backlog](backlog.md#features).

| | Change | Gain | Effort | Watch out |
|---|---|---|---|---|
| 1 | **Done in 1.1.006.** After a jump, read only what the first sound needs (14 KB at 320 kbps, 6 KB at 128, 8 KB for WAV), then up to 16 KB, then 32 as before | 32 KB take 30 ms, so about 15 ms less for a jump at 320 kbps and more at lower bit rates (estimated); same speed otherwise. Less than expected, because the player begins ten frames before the place | small | the second read has to be a small one, too: during 30 ms the first sound could run out |
| 2 | Read clusters that follow each other with one command. The list of cluster runs is already there (`map` in [`mp3file.c`](../mod/src/mp3file.c)) | only for cards with small clusters. Without new code: format the card as FAT32 with clusters of 32 KB, which erases it | small | |
| 3 | Raise the priority of task 2 during a read (`chg_pri`) | 1.5 to 2 times (estimated) | small | Task 1 stands still meanwhile, and SC expects answers within 500 ms. So only for one read at a time, and back to normal before an error is handled: that can take several times 300 ms. `dly_tsk` also ends the raised priority |
| 4 | Get four data lines to work, if only one is in use | large | not known | not needed for the card that was tried: it uses four |
| 5 | Run the copy loop from internal RAM, and write 4 bytes or more at a time | up to about 2 times with four lines (estimated) | small to medium | `00003250-00007fff` (19 KB) is free: the original program contains no address in it, except for the clearing at start-up **[code]**, and none of the tests touches it **[run]**. Since 1.1.004, WAV files use `00003400-000073ff` while they play |
| 6 | Let the DMA engine copy, as the original does for the CD drive (`atapi_dma_setup`, `atapi_read_data_block`) | similar to 5 (estimated) | medium | Not known to work with this controller. The CD drive uses the value `45` for the device, SC uses `55` for SDRAM to SDRAM; `35` for the card is inferred. The engine has to be shared with the CD driver, including the change of register `309A8` |
| 7 | Raise the SD clock | none before 5 or 6, unless only one line is in use | not known | The input clock (27 MHz) is inferred, and the registers that seem to set it (`30898` to `3089C`) are not understood. Too fast a clock means read errors |

## How the estimates were made

* **Simulation:** `card_read` with 64 sectors at a time, development build 1.1.003-a, `mod/test/mdsim.py`. Undisturbed it gives about 3,700 KB per second with the usual 6 clocks per instruction, and about 5,600 with 2.
* **Estimates:** a calculation with three times: a sector on the data lines, the copying of a sector, and the start of a read (0.3 to 1 ms). The driver works every other millisecond. The copy time was chosen so that 32 KB take the measured 30 ms. Assumed: SD clock 13.5 MHz, and room for one or two
  sectors in the controller. Half the clock with four lines would fit the measurement as well.
* All of it rests on **one card**, whose type was not reported. Another card can give other numbers; the [card test](modifying.md#measurement-page) shows them.
