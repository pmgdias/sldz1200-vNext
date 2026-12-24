/* Runs in flash, called in place of main_init_system (task 1, before any other task has been started):
   copies the new code to SDRAM, makes its semaphore available and goes on with the original function. */
        .syntax unified
        .arm
        .section .boot, "ax"
        .global vn_boot
vn_boot:
        stmdb   sp!, {r4, lr}
        ldr     r0, =__code_start
        ldr     r1, =__code_load
        ldr     r2, =__code_end
1:      cmp     r0, r2
        ldrlo   r3, [r1], #4
        strlo   r3, [r0], #4
        blo     1b
        mov     r0, #7                  @ LOCK_SEM
        ldr     r4, =sig_sem
        mov     lr, pc
        bx      r4
        ldmia   sp!, {r4, lr}
        ldr     pc, =orig_main_init_system
        .ltorg
