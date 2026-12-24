# Real-time kernel

Both main programs run **TOPPERS/JSP Release 1.3** (April 2002), a free µITRON 4.0 kernel. There is no version string; the release was found by comparing the code with the official sources of
1.2, 1.3 and 1.4. The port to the DSC25 leaves out argument checks, time events and task exceptions. The boot loaders have no kernel.

Addresses are hexadecimal. **[run]** = tried in an emulator with the original code.

## Tasks

All tasks have priority 3. The one marked * starts by itself; the others are started by it.

| Task | MD | SC |
|---|---|---|
| 1* | `00932c74` main loop: commands from SC, card detection. 8 KB stack | `0093c1e4` main loop: panel, screens. 8 KB stack |
| 2 | `0092fdb8` playback: CD, SD-Audio, MP3 | `0090b5c0` works through a queue of 255 jobs |
| 3 | `00925ffc` reads ahead from the disc | `00909700` receives audio from MD |
| 4 | `009068c4` reads ahead from an SD-Audio card | `009360dc` sends the picture to the display |
| 5 | `009238e8` loads or releases a disc, then ends | |

Tasks 2 to 5 have 4 KB of stack each.

## Semaphores and mailboxes

Each program has 16 semaphores with a maximum of 1. All are 0 after start-up, so each must be released once before the first use.

| Number | MD | SC |
|---|---|---|
| 1 | commands to the CD drive | job queue: access |
| 2 | request to play from CD | job queue: number of jobs |
| 3 | free | job queue: empty |
| 4 | memory allocation **and** the SD-Audio reader | memory allocation |
| 5 | file transfer with SC | new picture for the display |
| 6 | card detection | drawing |
| 9 | free | storing a received audio block |
| 10 | free | receive buffer of the DSP |
| 11 | free | `play_info`, the state of playback |
| 12 | free | commands to MD |
| 13 | free | start of the receiving task |
| 14 | free | a request for audio is running |
| 15 | free | memory copy by DMA |
| 7, 8, 16 | free | free |

MD uses its four mailboxes in pairs for the two read-ahead tasks: 1 and 2 for the disc, 3 and 4 for SD-Audio (request, finished). SC uses none. The four event flags are unused in both.

## Time

* Timer 0 gives a tick every **1 ms**. Each tick moves on to the next ready task of priority 3, so the tasks take turns of 1 ms.
* `dly_tsk(n)` does not sleep. It gives way to the others in a loop until `n` ticks have passed, so the processor is never idle.
* `dly_tsk` also **sets the caller back to its normal priority**. A raised priority is lost at the first delay.
* **Time limits do not work.** `twai_sem`, `tslp_tsk`, `twai_flg` and `trcv_mbx` wait for ever unless the limit is 0. **[run]** The original program never calls them. Poll with `pol_sem` and `dly_tsk` instead.
* The main loop calls periodic functions every 6, 12 and 96 ms. In MD only one of them does anything: the card detection, every 12 ms.

## Interrupts and faults

* Only the timer, the serial ports and, on MD, the SD controller use interrupts. They never interrupt each other.
* An interrupt uses the **stack of the task it interrupts**, so every task needs room for it. **[run]**
* The timer interrupt also feeds audio data to the DSP on MD.
* An undefined instruction or an invalid memory access restarts the chip through the watchdog. Nothing is recorded or shown.

## Services for new code

| Service | MD | SC | Remark |
|---|---|---|---|
| `act_tsk` | `00934388` | `0093f914` | |
| `chg_pri` | `00934274` | `0093f800` | 0 = the calling task, priority 0 = normal |
| `dly_tsk` | `00933e18` | `0093f3a4` | milliseconds |
| `wai_sem` | `00935240` | `009418f8` | returns -25 **without** the semaphore if waiting is not allowed at this point |
| `pol_sem` | `0093549c` | `00941b54` | -50 if it is taken |
| `sig_sem` | `009353c8` | `00941a80` | -43 if it was already free |
| `snd_mbx` | `00934fcc` | `00941684` | the first word of a message belongs to the kernel |
| `rcv_mbx` | `00935090` | `00941748` | |
| `prcv_mbx` | `00935160` | `00941818` | -50 if empty |
| `loc_cpu` | `00003078` | `00003e10` | blocks interrupts |
| `unl_cpu` | `00003004` | `00003d9c` | |

Numbers of tasks and semaphores are not checked: a wrong one overwrites other memory.
