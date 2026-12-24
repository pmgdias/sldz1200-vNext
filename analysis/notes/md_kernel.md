# MD application: kernel, C runtime, main loop, link helpers, GPIO and DSP loader

> Working notes of one analyst. Not checked by a second reader. See [the overview](README.md).

Covers `md_app` 00002fcc-00003250 and 00931ba8-00937010 (240 functions). Names are in `md_kernel.csv`.

How to read this file:

* Statements without a mark are shown by the code at the cited address. "(emulated)" means the firmware's own code was run in an emulator and
  behaved that way. "(inferred)" marks conclusions that go beyond the code. "(SM)" is information from the SL-DZ1200 service manual, pin tables 17.2 and 17.3.
* Addresses are `md_app` unless they start with `sc_app`. The same kernel is linked into `sc_app`; section 17 gives its addresses.
* Addresses, register contents, masks, offsets and command codes are hexadecimal without prefix. Counts, sizes, times and interrupt numbers are decimal.
* Error codes are the uITRON ones: -25 E_CTX, -28 E_ILUSE, -41 E_OBJ, -43 E_QOVR, -49 E_RLWAI, -50 E_TMOUT.

## 1. Summary

* The kernel is **TOPPERS/JSP Release 1.3** (April 2002), cut down and ported to the DSC25 (section 2).
* The four configuration tables after the tasks are **semaphores (16), event flags (4), mailboxes (4)** and interrupt handlers (28). There are no data
  queues, memory pools or cyclic handlers (section 4). The application never uses an event flag.
* The system tick is **1 ms**. Every tick rotates the priority 3 ready queue, so equal-priority tasks get 1 ms time slices (section 6).
* **Kernel time-outs do not work**: `tslp_tsk`, `twai_sem`, `twai_flg` and `trcv_mbx` with a finite time-out block for ever. The shipped code never calls them.
* `dly_tsk` is a polling loop that yields. The CPU is therefore never idle.
* The main task is a loop with nine periodic slots (6, 12 and 96 ms). In MD only one of them does anything, the SD card detection.
* The DSP loader handles **four** DSP programs: two builds of an MP3 decoder, an AAC decoder and a receiver used while sample pads from SC are saved to the card.

## 2. Which kernel

There is no version string: `kernel_start` (009366d0) no longer calls `print_banner`. The release was found by comparing the code with the official
source archives of releases 1.2, 1.3 and 1.4 from toppers.jp.

| Property | 1.2 | 1.3 | 1.4 | Firmware |
|---|---|---|---|---|
| `wai_flg`, `rcv_mbx` and their `t...` forms store the result only when the wait ended with E_OK | no | yes | yes | yes (00934544, 00934634, 00935090, 00934eac) |
| `snd_mbx` checks the message priority inside the critical section | yes | no | no | no (00934fcc) |
| Task start order table `torder_table` | no | no | yes | no (00934af0 walks the task IDs; `tmax_semid` follows the task table at 00133d04) |
| Log record is printed **or** buffered, functions `syslog_write/read/setmask` in `syslog.c` | yes | yes | no | yes (009328e8) |
| ARM port runs tasks in System mode | yes | yes | no (SVC) | yes (00110014, 00002f3c) |

Only 1.3 fits every row. A second, independent check supports the function names. The TI compiler emitted the functions of each source file in reverse
alphabetical order, with callees placed before their first caller. Applied to the names given here, this rule reproduces the memory order of all 14 kernel source files
(92 functions).

Differences from the official 1.3 sources:

1. Argument and context checks are gone. Only `wai_sem`, `rcv_mbx`, `wai_flg`, `slp_tsk` and their `t...` forms still return -25 when blocking is not allowed, and
   `sus_tsk` does for the calling task.
   Object and task IDs are never checked: `act_tsk(99)` writes to a TCB outside the table (emulated).
2. Services save the lock state, lock, work, and restore it. They can be called with the CPU already locked, which JSP forbids.
3. The time event module is missing (no `tmevt_heap`, `isig_tim`, `set_tim`, `get_tim`). `make_wait_tmout` (009355d4) never registers a time-out;
   the call-backs `wait_tmout` (009357c0) and `wait_tmout_ok` (00935774) are linked but nothing refers to them.
4. `dly_tsk` (00933e18) is a polling loop.
5. `ichg_pri` (00933fc0) was added; neither JSP nor uITRON 4.0 has it.
6. Task exception routines are gone: the dispatcher (00002fbc) returns straight to the task, and no `ras_tex` family is linked.
7. The CPU lock uses software interrupts, and interrupts are vectored by the DSC25 controller (section 5).
8. `kernel_start` first installs fault vectors that reset the chip (section 5.5).

## 3. Start-up sequence

| Step | Address | What happens |
|---|---|---|
| 1 | 00110000 `_c_int00` | IRQ and FIQ masked |
| 2 | 001101e0 | 64-byte stacks for UND, FIQ, IRQ and SVC mode (tops 120, 160, 1a0, 1e0); System mode stack top at e0. **No stack for ABT mode** |
| 3 | 001341f4 | PLLs, SDRAM, external memory timing, GPIO |
| 4 | 00110060 | Clears internal RAM 4-7fff and 8 MiB of SDRAM |
| 5 | 00110100, 00110170 | `.cinit` variables; copies code to internal RAM and SDRAM |
| 6 | 009366d0 `kernel_start` | Fault vectors, empty `cpu_initialize` and `sys_initialize`, log, objects (00936db0), timer (00936de0), then `exit_and_dispatch` (00002fcc) |
| 7 | 00932c74 `main_task` | Task 1, the only one with TA_ACT. Interrupt priorities, then `main_init_system` (00935c4c), `main_init_drivers` (00935c24), `main_init_late` (00935c20), main loop |

`main_init_system`: heap lock and heap (00936d08), DSP with program 0 (00933578).
`main_init_drivers`: CD state and `act_tsk(2)` (00930444), SD card detection (0092ad3c), UART link (00931d58), user-data store (0091ef94).

## 4. Kernel configuration

The tables are the output of the JSP configurator (`kernel_cfg.c`). Each table is preceded by its count.

| Object | Count at | Table at | RAM blocks | Count |
|---|---|---|---|---|
| Tasks | 00133c60 | 00133c64 | 00d82550 | 5 |
| Semaphores | 00133d04 | 00133d08 | 00d82450 | 16 |
| Event flags | 00133dc8 | 00133dcc | 00d82410 | 4 |
| Data queues | 00133dec | - | - | 0 |
| Mailboxes | 00133df0 | 00133df4 | 00d823a0 | 4 |
| Fixed memory pools | 00133e14 | - | - | 0 |
| Cyclic handlers | 00133e18 | - | - | 0 |
| Interrupt handlers | 00133e1c | 00133e20 | 00000024 | 28 |
| CPU exception handlers | 00133f70 | - | - | 0 |

The object types follow from the code that reads the tables: 0093545c with `wai_sem`/`sig_sem`, 0093491c with `wai_flg`/`set_flg`, and 009351c0 with
`snd_mbx`/`rcv_mbx`, which chain messages through their first word (a data queue would copy one word into a ring buffer).

### 4.1 Tasks

All tasks start at priority 3 (stored as 2).

| ID | Entry | Started by | Stack | Role |
|---|---|---|---|---|
| 1 | 00932c74 | kernel | 00d865f0, 8 KiB | Main loop: link commands, periodic slots |
| 2 | 0092fdb8 | 00930444 | 00d855f0, 4 KiB | Media loop: CD and SD state machines, DSP program changes |
| 3 | 00925ffc | 00926a50 | 00d845f0, 4 KiB | CD read-ahead, serves mailbox 1 |
| 4 | 009068c4 | 00906e20 | 00d835f0, 4 KiB | SD read-ahead, serves mailbox 3 |
| 5 | 009238e8 | 00923d04, 009248b4 | 00d825f0, 4 KiB | One-shot: loads (state 1) or releases (state 3) a disc, then ends |

Seven save functions (0091f674, 0091fc50, 0091fe74, 009201f4, 00920a8c, 00920e2c, 0092112c) raise task 1 to priority 2 around card writes. While it is
there, no other task runs; interrupts still do.

### 4.2 Semaphores

All 16 have attribute 0 (FIFO), initial count 0 and maximum 1. They serve as mutexes and must be released once before first use.

| ID | First release | Protects |
|---|---|---|
| 1 | 00924170 | Command sequences to the ATAPI CD drive (009238e8, 00924480, 00925f70, ...) |
| 2 | 00924170 | CD play request fields 00cfa821-00cfa85c (00923ec8, 009248b4) |
| 4 | 00936c90 | C library heap lock **and** the SD-Audio reader (009068c4, 00907160) |
| 5 | 0091ef94 | State of user-data transfers (0091ef08-0091f298, 00001ecc, 00002000) |
| 6 | 0092b240 | SD card detection state (0092b250) |
| 3, 7-16 | - | Not used |

No caller checks the result of `wai_sem`. With dispatch disabled or the CPU locked it returns -25 without taking the semaphore, and the caller would carry on
unprotected.

### 4.3 Mailboxes

Two request/reply pairs with the same 16-byte message. The pools are at 00c57c64 (CD) and 00a3dcf4 (SD), 8 messages each.

| Mailbox | Direction | Senders | Receiver |
|---|---|---|---|
| 1 | request to task 3 | 009261f8 (read), 009260b4 (quit) | 00925ffc |
| 2 | free or finished | 00926a50 (initial fill), 00925ffc | 009261f8 |
| 3 | request to task 4 | 00907748 (read), 00906cf0 (quit) | 009068c4 |
| 4 | free or finished | 00906e20 (initial fill), 009068c4 | 00907748 |

| Offset | Size | Field |
|---|---|---|
| +0 | 4 | Kernel link; must not be touched while queued |
| +4 | 4 | Block group to read |
| +8 | 2 | Buffer slot 0-7 |
| +a | 2 | 1 = end the reader task |
| +c | 2 | Result, negative on error |

A CD group is 24 sectors into 00c59984 + slot x db00 (00925ffc). An SD group is 64 KiB into 00a5e648 + slot x 10000 (009068c4).

### 4.4 Interrupt handlers

`interrupt_initialize` (00936bd8) enters 28 handlers. Only three are real; the other 25 are single `bx lr` instructions (00936fac-0093700c) that do not even
acknowledge their interrupt. Those sources are never enabled: the only enable bits ever set are the three below.

| INT | Source | Handler | Enabled in |
|---|---|---|---|
| 0 | Timer 0 | 0093651c `timer_handler` | 00936450 |
| 12 | UART0 | 000031a0 `link_uart0_isr` | 00931818 |
| 19 | GIO1, SD host controller | 00907c5c | 00906e9c, together with 30590 bit 1 (interrupt input for pin GIO1) |

The handler table is not in numeric order: 11, 18-25, 15-17, 7, 26, 10, 8, 9, 0-3, 12-14, 4-6, 27. This looks like alphabetical order of the symbolic
names (DSP, EXT0-7, ..., OSD, ..., TMR0-3, UART0-1, USB, VD0-2, WDT) and makes INT18-25 the pins GIO0-7 (inferred; it agrees with INT19 = GIO1, and a DSC25 header
of the open-source Medios project gives the same numbers for GIO0, GIO4 and GIO6).

## 5. CPU modes, locks and interrupts

Tasks run in ARM System mode with FIQ always masked.

### 5.1 Software interrupts

Vector 8 branches to `swi_handler` (009362e8), which calls entry *n* of `swi_table` (00936304). The routines change SPSR, so the effect starts on return.

| SWI | Effect | Used by |
|---|---|---|
| 0 | none (00002e2c) | - |
| 1 | mask IRQ | `loc_cpu`, kernel |
| 2 | unmask IRQ | `unl_cpu`, kernel, `activate_r` |
| 3, 4 | mask, unmask FIQ | - |
| 5 | return CPSR in r0 | `sense_lock` (00003220) |
| 6 | set CPSR from r0 | - |

The number is not range-checked. Direct CPSR versions of all these exist at 00936344-009363bc and are never called.

### 5.2 Interrupt entry (00002e5c)

1. IRQ mode is entered with IRQs masked. `sp` is loaded with 1f0 and r6, r7 are saved there.
2. The interrupted task's `sp` and `lr` are copied into the IRQ mode registers. From here on **the handler uses the stack of the interrupted task** (emulated),
   so every task stack must have room for the UART handler, the tick handler and the DSP feed.
3. An 8-word frame is pushed (lowest address first): SPSR, r12, lr, r0, r1, r2, r3, return address.
4. `interrupt_count` (00d8e9ec) is incremented.
5. The controller's entry register 3050c/3050e holds the address of a table word; that word is the handler, called with `bx`.

Handlers run in IRQ mode with IRQs masked, so **interrupts never nest**. Each handler acknowledges its own source in 30504/30506.

### 5.3 Interrupt exit

1. `interrupt_count` is decremented.
2. If it is 0 and `reqflg` (00d8e8a8) is set, the flag is cleared and `ret_int` (00002f24) switches to System mode, locked, and calls `dispatch` (00002f84) on top of
   the frame. When the task runs again, 00002f50 goes back to IRQ mode and continues with step 3.
3. The frame is popped and SPSR is restored.

A preempted task thus has 17 words on its stack: r4-r11 and lr = 00002f50 from the dispatcher, then the 8-word frame (emulated). A tick with a round-robin
switch costs 164 instructions, plus the application part (emulated).

### 5.4 Priority slots

`define_inh` (00936bc4) writes to 00000024 + 4 x number. After reset, number means interrupt number. `main_task` then writes 30540 = 0d0c and 3054c = 0100 and
moves four handlers to match:

| Slot | Interrupt | Handler |
|---|---|---|
| 0 | 12 UART0 | 000031a0 |
| 1 | 13 UART1 | empty |
| 12 | 0 timer 0 | 0093651c |
| 13 | 1 timer 1 | empty |

So 30540-3055e hold two interrupt numbers each, the table is indexed by priority slot, and slot 0 wins (inferred from the matching moves; the DM270 has the
same registers). `sc_app` does not do this. Because handlers do not nest, the higher priority only helps when both interrupts are pending: a long DSP feed in the
tick handler still delays the UART.

The word at 00000020 is what the controller points to when nothing is pending. It is never filled in and stays 0, so a spurious interrupt would jump to address 0.

### 5.5 FIQ and faults

FIQ has a working vector (00002e30, handler address from 30508/3050a) but no source is routed to it and the F bit is never cleared.

Undefined instruction, prefetch abort and data abort go to `fault_reset_handler` (00936730). It enables the watchdog clock (30894 bit 4), programs 30404 = 0,
30406 = 0a, 30400 = 5 and waits for the reset. Nothing is recorded. For the two aborts it first pushes four registers on the ABT mode stack, which was never set up.

## 6. Scheduling and time

* `dispatch` (00002f84) saves r4-r11 and lr, stores `sp` and the resume address in the TCB, and jumps to the resume address of `schedtsk`. With no ready task it
  loops at 00002fc0, opening the interrupt mask for an instant per pass.
* `timer_initialize` (00936450): timer 0, clock select 0, prescaler 0, divider 54 x 1000 = 54000, free-running.
* The code takes the timer and UART input clock to be **54 MHz** (`clk_get_periph_mhz`, 009332a8), which gives a **1 ms tick**. Three things support the 54: both chips have a
  27 MHz crystal (SM), they use the same value although their PLL0 and PLL2 settings differ (001341f4, sc_app 00238884), and with it the UART0 of SC comes out at exactly
  31250 baud (sc_app 0093fec4).
  If the timer counts divider + 1 clocks, as in the Medios sources for this chip, the tick is 18.5 ppm long.
* `timer_handler` (0093651c): `current_time`++ (00d8e9dc), `irot_rdq(3)` (00936f80), `main_tick_1ms` (00932e1c), then acknowledge. Since the acknowledge comes last, a tick that
  arrives during a very long handler is merged with it (inferred).
* `current_time` wraps after 49.7 days.

`dly_tsk(n)` computes `current_time + n` and calls `chg_pri(TSK_SELF, TPRI_INI)` until that time is reached. Consequences:

* The delay ends between n - 1 and n ms later, plus the time slices of the other ready tasks.
* It returns E_OK even in a context where blocking is forbidden; with dispatch disabled it simply spins.
* It **resets the caller to its initial priority**. A priority raised with `chg_pri` is lost at the first `dly_tsk`. The boosted save functions of section 4.1 do not reach one
  through direct calls.

Waiting for an object with a time-out: 0 polls and returns -50; any other value waits for ever. `twai_sem(9, 10)` and `tslp_tsk(10)` were still blocked after 390 ticks and only
came back through `rel_wai` and `wup_tsk` (emulated).

## 7. Control blocks

**TCB**, 32 bytes, `tcb_table` 00d82550, task *n* at 00d82530 + 32 n

| Offset | Field |
|---|---|
| +00, +04 | Queue link next, prev |
| +08 | Pointer to TINIB |
| +0c bits 0-7 | State: 00 dormant, 01 runnable, 02 waiting, 04 suspended, 08 sleeping, 10 in an object's queue, 20 in its common queue. Waiting for a semaphore, flag or mailbox = 32 |
| +0c bits 8-15 | Current priority - 1 |
| +0c bit 16, 17, 18 | Queued activation, queued wake-up, task exceptions enabled (always 0) |
| +10 | Pending exceptions (always 0) |
| +14 | Pointer to WINFO while waiting |
| +18, +1c | Saved sp, resume address: 00002fbc after `dispatch`, 00002fe0 before the first run |

**TINIB**, 32 bytes: attribute (2 = start at boot), extended information (= task ID here), entry, priority - 1, stack size, stack, exception attribute, exception routine (0).

**SEMCB** 16 bytes: queue, SEMINIB, count. **SEMINIB** 12 bytes: attribute, initial count, maximum.
**FLGCB** 16 bytes: queue, FLGINIB, pattern. **FLGINIB** 8 bytes: attribute, initial pattern. Attribute 4 = clear the whole pattern on release; only one task may wait.
**MBXCB** 20 bytes: queue, MBXINIB, first message, last message. **MBXINIB** 8 bytes: attribute, highest message priority.
**INHINIB** 12 bytes: interrupt number, attribute, handler.

**WINFO** (on the waiting task's stack): +0 result code, +4 object; for flags +8 wanted pattern, +c mode (1 = OR), +10 pattern at release; for mailboxes +8 message.

Kernel variables: `runtsk` 00d8e8a0, `schedtsk` 00d8e8a4, `reqflg` 00d8e8a8, `enadsp` 00d8e8ac, `ready_primap` 00d8e8b0, `ready_queue` 00d8e8b4 (16 priorities),
`interrupt_count` 00d8e9ec (starts at 1), `current_time` 00d8e9dc, `systim_offset` 00d8e9e0 (always 0).

## 8. Services

"Calls" counts call sites outside the kernel. A 0 means the service is linked but dead in that program.

| Service | md_app | Calls | sc_app | Calls | Remarks |
|---|---|---|---|---|---|
| **Tasks** | | | | | |
| `act_tsk` | 00934388 | 5 | 0093f914 | 3 | queues one activation, then -43 |
| `iact_tsk` | 00934074 | 0 | 0093f600 | 0 | for handlers |
| `can_act` | 0093432c | 0 | 0093f8b8 | 0 |  |
| `ext_tsk` | 00934194 | 0 | 0093f720 | 0 | also the return address of every task |
| `ter_tsk` | 00933f14 | 0 | 0093f4a0 | 0 | no self check |
| `chg_pri` | 00934274 | 20 | 0093f800 | 1 | 0 = self, priority 0 = initial; puts the task at the end of its queue |
| `ichg_pri` | 00933fc0 | 0 | 0093f54c | 4 | added by the port; priority 0 not handled |
| `get_pri` | 009340fc | 0 | 0093f688 | 2 |  |
| **Task synchronisation** | | | | | |
| `slp_tsk` | 00933b5c | 0 | 0093f0e8 | 1 |  |
| `tslp_tsk` | 009339b8 | 0 | 0093ef44 | 0 | time-out never fires |
| `wup_tsk` | 00933920 | 0 | 0093eeac | 1 | queues one wake-up, then -43 |
| `iwup_tsk` | 00933d0c | 0 | 0093f298 | 0 |  |
| `can_wup` | 00933e54 | 0 | 0093f3e0 | 0 |  |
| `rel_wai` | 00933cac | 0 | 0093f238 | 0 | waiter gets -49 |
| `irel_wai` | 00933da0 | 0 | 0093f32c | 0 |  |
| `sus_tsk` | 00933a90 | 0 | 0093f01c | 0 | -43 if already suspended |
| `rsm_tsk` | 00933c2c | 0 | 0093f1b8 | 0 |  |
| `frsm_tsk` | 00933e08 | 0 | 0093f394 | 0 | same as rsm_tsk |
| `dly_tsk` | 00933e18 | 83 | 0093f3a4 | 17 | polling loop, section 6 |
| **Semaphores** | | | | | |
| `wai_sem` | 00935240 | 63 | 009418f8 | 97 | FIFO |
| `pol_sem` | 0093549c | 1 | 00941b54 | 9 | -50 if empty |
| `twai_sem` | 009352f8 | 0 | 009419b0 | 0 | time-out never fires |
| `sig_sem` | 009353c8 | 72 | 00941a80 | 109 | -43 above 1 |
| `isig_sem` | 009354f0 | 0 | 00941ba8 | 0 |  |
| **Event flags** | | | | | |
| `wai_flg` | 00934544 | 0 | 00940bfc | 0 | -28 if another task waits |
| `pol_flg` | 009347f0 | 0 | 00940ea8 | 0 |  |
| `twai_flg` | 00934634 | 0 | 00940cec | 0 | time-out never fires |
| `set_flg` | 0093473c | 0 | 00940df4 | 0 |  |
| `iset_flg` | 00934864 | 0 | 00940f1c | 0 |  |
| `clr_flg` | 0093495c | 0 | 00941014 | 0 | ANDs the pattern |
| **Mailboxes** | | | | | |
| `snd_mbx` | 00934fcc | 8 | 00941684 | 0 | passes the pointer only |
| `rcv_mbx` | 00935090 | 4 | 00941748 | 0 |  |
| `prcv_mbx` | 00935160 | 16 | 00941818 | 0 | -50 if empty |
| `trcv_mbx` | 00934eac | 0 | 00941564 | 0 | time-out never fires |
| **System state** | | | | | |
| `loc_cpu` | 00003078 | 9 | 00003e10 | 32 |  |
| `unl_cpu` | 00003004 | 8 | 00003d9c | 31 |  |
| `iloc_cpu` | 000030b0 | 0 | 00003e48 | 0 | same code |
| `iunl_cpu` | 00003094 | 0 | 00003e2c | 0 | same code |
| `dis_dsp` | 00935b98 | 2 | 00942930 | 0 |  |
| `ena_dsp` | 00935b20 | 2 | 009428b8 | 0 |  |
| `rot_rdq` | 0093593c | 0 | 009426d4 | 0 |  |
| `irot_rdq` | 009359bc | 1 | 00942754 | 2 | called every tick by the timer handler |
| `get_tid` | 00935ab0 | 0 | 00942848 | 0 |  |
| `iget_tid` | 00935a30 | 1 | 009427c8 | 0 | 0 when idle |
| `sns_ctx` | 00003058 | 0 | 00003df0 | 0 |  |
| `sns_loc` | 00003020 | 0 | 00003db8 | 0 |  |
| `sns_dsp` | 00003040 | 0 | 00003dd8 | 0 |  |
| `sns_dpn` | 009358fc | 0 | 00942694 | 0 |  |
| **Log** | | | | | |
| `syslog_write` | 009328e8 | 0 | 0093eb20 | 0 | kernel only (ext_tsk) |
| `syslog_read` | 00932a1c | 0 | 0093ec54 | 0 |  |
| `syslog_setmask` | 00932bbc | 0 | 0093edf4 | 0 |  |

## 9. System log

Records are 32 bytes: type, time, six words. The first word is a format string. `syslog_write` (009328e8) prints a record through `sys_putc` if its priority bit is in both
masks, or stores it in a 32-entry ring if the bit is only in the first mask. Both masks are 3f, so everything up to LOG_NOTICE would be printed.

`sys_putc` (00936f98) is a bare `bx lr`, and only `ext_tsk` ever logs, so production units print nothing.

The formatter (009326ac) knows `%d %u %x %X %c %s %%` with field width and leading zero. Unknown letters are swallowed: `%ld` prints `d` (emulated).

## 10. Main loop

`main_tick_1ms` (00932e1c) sets bits, `main_task` clears each bit and calls its hook. Periods were measured in the emulator.

| Bit | Period | First after | Hook in MD | Content | Hook in SC |
|---|---|---|---|---|---|
| 0 | 6 ms | 2 ms | 00935cc4 | empty | 00942afc |
| 1 | 6 ms | 4 ms | 00935cc0 | empty | 00942aec |
| 2 | 6 ms | 6 ms | 00935cbc | empty | 00942ad4 |
| 3 | 12 ms | 2 ms | 00935cd8 | calls the empty 00930aa4 | 00942b10 |
| 4 | 12 ms | 8 ms | 00935cc8 | SD card detection 0092b250 | 00942b00 |
| 5 | 96 ms | 24 ms | 00935cb8 | empty | 00942abc |
| 6 | 96 ms | 48 ms | 00935cb4 | empty | 00942ab8 |
| 7 | 96 ms | 72 ms | 00935ca4 | calls the empty 00930aa0 | 00942aa8 |
| 8 (second byte) | 96 ms | 96 ms | 00935ca0 | empty | 00942aa4 |

After the slots every pass calls `main_background` (00935c80): `link_poll_command`, busy line update (009305a0), and 0091f148, which flags the user data for re-reading after a
card was inserted.

In interrupt context the tick also calls the DSP feed 000028a4 on every tick once the loop runs, and counts `main_ticks_2ms` (00d8e9c4) on every second tick. That counter
(`main_get_ticks_2ms`, 0093306c) is the time base of the application's own time-outs.

| Variable | Meaning |
|---|---|
| 00d8e9c0, 00d8e9c1 | Slot request bits 0-7 and 8 |
| 00d8e9c4 | 2 ms counter |
| 00d8e9c8 | 1 = main loop running |
| 00d8e9c9 | Exit request, never set; would lead to `main_shutdown` (00935c64) |
| 00d8e9ca | Step 0-5 of the 12 ms cycle |
| 00d8e9cb | Step 0-7 of the 96 ms cycle |
| 00d8e9cc | 1 ms counter, 8 bits |
| 00d8e9d0 | Task ID for the debug pins |

## 11. Link helpers

The frame coding itself (00931290, 0093158c) belongs to the neighbouring part. This part has:

* Little-endian access at any alignment: 00931ba8, 00931bb8, 00931c18, 00931c3c.
* The command record. In RAM it is 16 bytes: code, 3 unused bytes, three 32-bit words. On the wire it is 13 bytes: code, then the words little-endian (00931bd8, 00931c64).
* `link_poll_command` (00931ca0). Byte 0 of the payload, masked with 7f, selects an entry of `link_cmd_table` (0013349c, 128 entries of handler and flag). The handler gets
  the payload address and length.
* The automatic reply, sent when the flag is 0: 9 bytes, namely the first 5 bytes of the request and the handler's return value (emulated through the real frame coder).

| Code | Handler | Automatic reply |
|---|---|---|
| 00, 03, 07, 09, 0b, 0c, 11 | 00930600 | yes |
| 01, 02, 05, 0d | 00930600 | no; SC does not wait for one (sc_app 00938f60) |
| 08, 0a | 00930488 | no; the handler sends 5 request bytes + 32 bytes of text, or nothing if there is no text |
| 0e, 0f | 009301a4 | yes |
| 10 | 00922350 | no, its sub-commands answer themselves |
| 04, 06, 12-7f | none, ignored | - |

`link_uart0_isr` (000031a0) empties the receive FIFO into a ring buffer. Errors are only counted (00d269a8) and the FIFO is flushed; the counter is never read.

## 12. GPIO lines

DIR bit 1 = input. Start-up (001341f4) makes GIO5, 6, 13, 16, 17 and 31 outputs. Of the numbered pins only GIO5-13 connect the two chips (SM); equal numbers elsewhere mean nothing.

| Pin | MD code | Service manual | SC code |
|---|---|---|---|
| GIO0 | read by 0093328c, never called | DSKDET, H while loading or ejecting | - |
| GIO1 | interrupt INT19, handler 00907c5c | IRQ of the MN5772 SD controller | - |
| GIO2, 3 | not used | IRQ2, IRQ3 of the MN5772 | - |
| GIO5 | out, driven by 0093320c: low while a disc is present or being read | L when the shutter may be shut | 0093c8ec, shutter state machine 00913d2c |
| GIO6 | out, driven by 009331dc: low = busy | L if MD is busy (under a read) | 0093c858; extends a reply time-out by up to 1 s (00938e2c) |
| GIO7 | in, read by 00933258: low = abort the user-data transfer | L at SD load discontinuation | driven by 0093c764 |
| GIO8-13 | peripheral function (30592 = 13f) | serial port between the two DSPs | - |
| GIO16, 17 | outputs | clock and reset of the MN5772 | - |
| GIO18 | pulsed by 00925e08 | reset of the CD drive | - |
| GIO28 | in, reported by link command 0f/1 (00933274) | debugging use, L | - |
| GIO30 | in, low = development board (0093323c) | not used, H; on SC "for soft debugging", H | same test at 0093c7c4 |

MD is "busy" while the DSP ring is not empty or a play request is pending (009305a0, 0092fdb8).

**Development board mode.** With GIO30 low the start-up code uses other SDRAM and memory timing values, the tick handler shows the running task on GIO1-3 (00933094), a
2 x 4 key matrix can be read on GIO9/10 and GIO28-31 (009330d4, never called), the sample save path refuses to work (0091f298) and SC reports every link request as failed
(sc_app 00938e2c).

**Register 30592** selects pin functions here. 009330d4 clears bits 1 and 2 before using GIO9 and GIO10 as outputs, and start-up on a development board sets bit 7 together with GIO15. That matches
the DM270's FSEL0, where bit *n* switches GIO(8 + n) to its peripheral function. It is not an interrupt edge register.

## 13. DSP loader and decoder mailbox

### 13.1 Loading

`dsp_reset` (0093332c) pulses 30600 bit 8 low, `dsp_load_sections` (00933398) writes the sections through the host port window, `dsp_start` (009333f8) pulses 30600 bit 7 low. The
same two bits are DSP reset (DRST) and DSP INT0 (DINT0) on the DM320. The order reset, load, INT0 implies that the DSP boot ROM starts the loaded program on INT0 (inferred).

A section table is a list of {DSP word address, word count, flash address} with flash address 0 as end mark. Two sections per program lie outside 80-7fff and are skipped;
the one at DSP address 0 is a build ID.

| `dsp_prog_mode` | Name, table | Build ID | Sections | Words | Used for |
|---|---|---|---|---|---|
| 0 | `dsp_prog_mp3_pull` 0011a3d4 | dsc25mp3.cdb, 6 Aug 2003 14:27:40 | 18 | 20241 | CD audio (00924480), silence (0092d3b4, 009247cc), sending samples to SC (00001ecc) |
| 1 | `dsp_prog_mp3_push` 00124230 | the same string, other code | 18 | 20155 | MP3 from CD (0092f258) and SD (0092d0b0) |
| 2 | `dsp_prog_aac` 0012ce94 | dsc25aac.cdb, 22 Aug 2003 20:10:27 | 19 | 17852 | AAC from SD (0092cb18) |
| flag 00d8e9f0 | `dsp_prog_link_rx` 00132b5c | lab10.cdb, 29 May 2003 15:39:43 | 20 | 11753 | Receiving sample pads from SC while they are saved to the card; link commands 10/16 and 10/1a |

The counts include the two skipped sections. Modes 0 and 1 have the same layout and identical data tables but a different main code section.

Two flags override `dsp_prog_mode` (00d8e9f2): `dsp_link_rx_on` (00d8e9f0) for the receive program and `dsp_link_tx_on` (00d8e9f1), which forces program 0 while a sample is
read from the card and sent to SC (0093039c). Switching either off reloads the program of `dsp_prog_mode`. The names *pull* and *push*, the ring protocol and the DSP side are
explained in `md_iram.md` and `dsp_alt.md`.

### 13.2 Decoder mailbox

ARM address = 40000 + 2 x DSP address. The DSP side was checked in the MP3 program (DSP 1c57, 1846, 725c); the AAC program compares with 530 at DSP 4b43.

| ARM | DSP | Content |
|---|---|---|
| 40100 | 80 | Command: 510 for the MP3 programs, 530 for AAC. Cleared by the DSP when accepted |
| 40104 | 82 | Sub-command, always 0a (decode) from MD. The DSP also knows 2 and 5 |
| 40108-4010e | 84-87 | Input buffer: offset from 00900000, size (009336e8) |
| 40110-40116 | 88-8b | Valid input: start offset (always 0), end offset (009336bc) |
| 40118-4011e | 8c-8f | Output buffer: offset, size (00933634) |
| 40176 | bb | Error flag |
| 40178, 4017a | bc, bd | Output length, high and low word |
| 4017c | be | Doorbell: MD writes 0, the DSP sets it to 1 |
| 4017e | bf | Progress: 0 when accepted, then counts up |
| 40180 | c0 | 777 after DSP initialisation (tested only by the unused 00933774) |

32-bit values are stored high word first. `dsp_get_decode_status` (00933798) returns 0 until the command is gone and progress has reached 2 (MP3) or 1 (AAC). If a decode is not
finished after 500 ms, 0092edb4 reloads the DSP program.

`dsp_ring_data` (00cfa890) is the PCM buffer the DSP plays from: 75 sectors of 2352 bytes, one second of CD audio.

## 14. C runtime

TI's ARM run-time library, plain ARM code. Worth knowing:

* Divide returns the remainder in r0 and the quotient in r1; dividing by 0 gives 0 for both (00936794, 00936964).
* Doubles are passed high word first in r0-r3. `FD_CMP` (00936b04) returns its result in the CPU flags. It is wrong only when the first operand is -0.0 and the second is negative (emulated).
* 00936ea4 is `memmove`, not a small `memcpy` (300 overlapping cases emulated).
* The heap (00d8ea00, 256 KiB) is initialised but no MD code calls `malloc`. In `sc_app` it is 192 KiB (size word 018ccb14) and used by `sprintf` and 0093bbd0.
* `exit`, `atexit` and `abort` are unreachable.

`atapi_pio_write_block` (000030e0) is a driver routine that was placed with the kernel code in internal RAM. It sends one data-out block to the CD drive at 06900000.

## 15. Defects, dead code and surprises

| Where | What |
|---|---|
| 009355d4 | Time-outs are never armed; see section 6 |
| 00933e18 | `dly_tsk` undoes a raised priority |
| 00932c74 | Slot bits are cleared with load, AND, store while the tick interrupt sets bits in the same byte. An interrupt in between loses a request, so a slot can be skipped once |
| 00933094 | ANDs the direction register with the pin mask instead of its complement. On a development board DIR0 becomes 0 at the first even tick and GIO0-15 all turn into outputs (emulated) |
| 00936730 | Pushes on an ABT mode stack that was never set up |
| 009364dc | Returns the time left in the tick, although JSP expects the elapsed time. Not called |
| 00936c90 | Semaphore 4 is shared by the C library and the SD reader. Harmless only because MD never allocates memory |
| 009362e8 | A SWI number above 6 jumps to garbage |
| 00933774 | The DSP ready word (777) is never checked after a program load |

70 of the 233 functions of this part cannot be reached from any task, interrupt, vector or table in MD: all event flag services, all `t...` services, sleep, suspend and
forced release, task termination, the heap functions except `minit`, the log reader, the timer read-out, the direct CPSR helpers and a few driver helpers. The comments in
`md_kernel.csv` say "Never called" or "Not called" for each.

## 16. Corrections to the working brief

* **The MD-SC link does not use UART0 on both sides.** It connects MD UART0 (30300, INT12) to SC **UART1** (30380, INT13; sc_app 00938674 sends, 00003e78 receives). Both run at
  54 MHz / 16 / 12 = 281250 baud (00931818, sc_app 00938c9c). SC UART0 runs at 31250 baud (sc_app 0093fec4) and goes to the UI microcomputer. The service manual lists the
  same wiring for the pins RXD0/TXD0 and RXD1/TXD1 of SC.
* There is a little Thumb code: the three vector installers use Thumb fragments at 009362d0, 009363dc and 0093640c (10 instructions each; sc_app 00943644, 00943750, 00943780).
* 30592 behaves as a pin function register (section 12), not as IRQEDGE.
* The interrupt table is indexed by priority slot. After `main_task` has run, UART0 is in slot 0 and timer 0 in slot 12.

## 17. Kernel addresses in sc_app

Pairs were found by comparing the instruction words with branch and literal offsets masked. Every pair was then checked by comparing all its call targets and literals.

**Do not take 00935c24 = sc_app 00912dd8 from `ex/shared.tsv`.** Both consist of four calls, but to unrelated functions. Functions that only make calls look alike once
the targets are masked.

Services are in section 8. The rest:

```
name                     md_app   sc_app     name                     md_app   sc_app
exit_and_dispatch        00002fcc 00003ad0   wait_release             00935854 009425ec
activate_r               00002fe0 00003ae4   wait_complete            009358a0 00942638
sense_lock               00003220 00003ef8   FD_SUB                   00935e0c 00943180
sense_context            00003230 00003f08   FD_ADD                   00935e18 0094318c
cpu_halt_loop            0000324c 00003f24   FD_DIV                   00935fb8 009434ac
link_put_le16            00931ba8 00939348   memcpy                   00936138 0094332c
link_put_le32            00931bb8 00939358   install_swi_vector       009362b8 0094362c
link_pack_cmd            00931bd8 00939378   swi_handler              009362e8 0094365c
link_get_le16            00931c18 009393b8   swi_handler_return       00936300 00943674
link_get_le32            00931c3c 009393dc   cpu_irq_disable          00936344 009436b8
link_unpack_cmd          00931c64 00939404   cpu_irq_enable           00936354 009436c8
minsert                  00931ee0 0093da48   cpu_fiq_disable          00936384 009436f8
mremove                  00931f5c 0093dac4   cpu_fiq_enable           00936394 00943708
minit                    00931fc8 0093db30   cpu_get_cpsr             009363b4 00943728
malloc                   0093200c 0093db74   cpu_set_cpsr             009363bc 00943730
calloc                   009320d0 0093dc38   install_fiq_vector       009363c4 00943738
realloc                  00932114 0093dc7c   install_irq_vector       009363f4 00943768
free                     009322bc 0093de24   timer_initialize         00936450 00943a7c
memalign                 00932458 0093dfc0   hw_timer_get_current     009364dc 00943b08
syslog_convert           009325b8 0093e7f0   hw_timer_fetch_interrupt 00936504 00943b30
syslog_printf            009326ac 0093e8e4   timer_handler            0093651c 00943b48
syslog_terminate         00932b04 0093ed3c   FD_MUL                   0093656c 00943b98
syslog_initialize        00932bd0 0093ee08   install_fault_vectors    00936688 00943cb4
gpio_is_dev_board        0093323c 0093c7c4   kernel_start             009366d0 00943cfc
clk_get_periph_mhz       009332a8 0093c878   kernel_exit              00936710 00943d3c
dsp_load_sections        00933398 00941cec   fault_reset_handler      00936730 00943d5c
dsp_start                009333f8 00941d4c   I_DIV                    00936794 00943dc0
syslog_0                 0093416c 0093f6f8   exit                     00936884 00943eb0
eventflag_cond           009344f4 00940bac   atexit                   009368e4 00943f10
eventflag_initialize     0093491c 00940fd4   abort                    00936948 00943f74
make_dormant             009349ec 009410a4   U_DIV                    00936964 0094406c
activate_context         00934a20 009410d8   FD_CMP                   00936b04 00944200
make_runnable            00934a54 0094110c   define_inh               00936bc4 009442c0
make_active              00934ad0 00941188   interrupt_initialize     00936bd8 009442d4
task_initialize          00934af0 009411a8   heap_unlock              00936c70 00943f90
rotate_ready_queue       00934bb8 00941270   heap_lock                00936c80 00943fa4
bitmap_search            00934c24 009412dc   heap_lock_init           00936c90 00943fb8
make_non_runnable        00934c5c 00941314   heap_init                00936d08 00943ffc
exit_task                00934d00 009413b8   memset                   00936d18 00944408
create_context           00934d7c 00941434   object_initialize        00936db0 00944528
change_priority          00934d80 00941438   call_inirtn              00936de0 00944558
enqueue_msg_pri          00934f94 0094164c   kernel_cfg_stub          00936df4 0094456c
mailbox_initialize       009351c0 00941878   FD_ITOD                  00936e68 00944630
semaphore_initialize     0093545c 00941b14   _nop                     00936f3c 00944694
make_wait_tmout          009355d4 0094236c   _register_lock           00936f40 00944698
queue_insert_tpri        0093560c 009423a4   _register_unlock         00936f4c 009446a4
wobj_queue_insert        00935650 009423e8   IND_CALL                 00936f60 009446b8
wobj_make_wait_tmout     009356a0 00942438   sys_putc                 00936f98 009446f4
wobj_make_wait           009356e4 0094247c   sys_initialize           00936f9c 009446f8
wobj_change_priority     00935730 009424c8   sys_exit                 00936fa0 009446fc
wait_tmout_ok            00935774 0094250c   cpu_terminate            00936fa4 00944700
wait_tmout               009357c0 00942558   cpu_initialize           00936fa8 00944704
wait_cancel              0093582c 009425c4
```

SC versions that differ in content: `main_task` 0093c1e4, `main_tick_1ms` 0093c398, `main_get_ticks_2ms` 0093c50c, `tick_rotate_tasks` 009062b8 (rotates priorities 3 and 2 and lifts tasks 1
and 2 to priority 2 until the deadlines in 012ea978 and 012ea97c), `dsp_reset` 00941c8c, `main_init_system` 00942a08, `main_init_drivers` 009429e8, `main_init_late` 009429b8,
`main_shutdown` 00942a48, `main_background` 00942a6c.

Neighbouring kernel code in internal RAM (outside this part):

| Name | md_app | sc_app |
|---|---|---|
| FIQ handler | 00002e30 | 00003934 |
| IRQ handler | 00002e5c | 00003960 |
| `ret_int` | 00002f24 | 00003a28 |
| resume point after `ret_int` | 00002f50 | 00003a54 |
| `dispatch` | 00002f84 | 00003a88 |
| dispatcher loop | 00002f9c | 00003aa0 |
| `dispatch_r` | 00002fbc | 00003ac0 |

Variables and tables:

| Name | md_app | sc_app |
|---|---|---|
| `tcb_table` | 00d82550 | 018bfe3c |
| `semcb_table` | 00d82450 | 018bfd3c |
| `flgcb_table` | 00d82410 | 018bfcfc |
| `mbxcb_table` | 00d823a0 | 018bfc8c |
| `runtsk`, `schedtsk`, `reqflg`, `enadsp` | 00d8e8a0 + 0, 4, 8, c | 018cc6b4 + 0, 4, 8, c |
| `ready_primap`, `ready_queue` | 00d8e8b0, 00d8e8b4 | 018cc6c4, 018cc6c8 |
| `current_time`, `systim_offset` | 00d8e9dc, 00d8e9e0 | 018ccb04, 018ccb08 |
| `interrupt_count` | 00d8e9ec | 018ccb2c |
| `syslog_count`, `head`, `tail`, `lost`, `logmask`, `lowmask` | 00d8e488 - 00d8e49c | 018cbf04 - 018cbf18 |
| `main_sched_flags`, `flags2`, `main_ticks_2ms` | 00d8e9c0, c1, c4 | 018ccae8, e9, ec |
| `main_loop_running`, `exit`, `phase`, `slow_phase`, `tick_count8` | 00d8e9c8, c9, ca, cb, cc | 018ccaf0, f1, f2, f3, f4 |
| `_lock`, `_unlock` | 00d8e9d4, 00d8e9d8 | 018ccb1c, 018ccb20 |
| `_memory_size`, `sys_free`, `_sys_memory` | 00d8e9e4, 00d8e9e8, 00d8ea00 | 018ccb14, 018ccb18, 018ccb40 |
| `atexit_funcs`, `atexit_count` | 00d8e934, 00d8e9b4 | 018cc748, 018cc7c8 |
| `tmax_tskid`, `tinib_table` | 00133c60, 00133c64 | 00237c20, 00237c24 |
| `tmax_semid`, `seminib_table` | 00133d04, 00133d08 | 00237ca4, 00237ca8 |
| `tmax_flgid`, `flginib_table` | 00133dc8, 00133dcc | 00237d68, 00237d6c |
| `tmax_dtqid`, `tmax_mbxid`, `mbxinib_table` | 00133dec, 00133df0, 00133df4 | 00237d8c, 00237d90, 00237d94 |
| `tnum_inhno`, `inhinib_table` | 00133e1c, 00133e20 | 00237dbc, 00237dc0 |

In SC semaphores 1-6 and 9-15 are used; mailboxes and event flags are not.

## 18. Practical notes for changes

* Log output: write a `putc` and store its address at 00932c60 (sc_app 0093ee98), the only copy of the `sys_putc` pointer. The stub itself has no room for code.
* Do not use the `t...` services with a time-out. Poll with `pol_sem` or `prcv_mbx` and `dly_tsk`, as the existing code does.
* A new task needs a TINIB, a TCB, a stack and a larger count at 00133c60. `tcb_table` is directly followed by the stacks, so it has to move.
* A new slot function only needs an address in one of the empty hooks; the calls in `main_task` are plain branches.
* Interrupt handlers must be short: they block everything else and use the task's stack.

## 19. Open questions

1. Does the timer period equal the divider or the divider + 1? The difference is 18.5 ppm.
2. What do 30894 bits 13-14 and 30896 bits 5-7 switch on (00933578)? They are set just before the DSP is started.
3. Which sources are INT16, 17, 26 and 27? INT4-6, 8-10 and 14 are named after the DM270 only.
4. What does address 0 hold at run time? A spurious interrupt would jump there.
5. What are the 32 unreferenced bytes at 00d823f0 between the mailbox and event flag blocks? A dummy data queue block would fit.
6. What was the empty function 00936df4 (sc_app 0094456c) at the end of the generated configuration module?
