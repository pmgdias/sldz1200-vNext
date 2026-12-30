/* Inner loops for WAV files with 24 bits or 48 kHz, for AIFF files, and for samples that do not begin at a multiple of 4 bytes. They need so much of the processor's time that they run from internal RAM, where every instruction takes one clock
   instead of six and more: wav.c copies everything between fast_start and fast_end there. So the code must not depend on its address, and must not use constants
   that lie elsewhere. */
        .syntax unified
        .arm
        .section .text.fast, "ax"
        .global fast_start, fast_end, fast_convert, fast_spread, fast_pack, fast_swap, fast_shift
fast_start:

/* void fast_convert(const int (*samples)[2], const int *filter, u32 *out)
   147 samples of 44.1 kHz from 160 (and 11 around them) of 48 kHz. samples: left, right; out: 16 bits each, left in the lower half */
fast_convert:
        stmdb   sp!, {r4-r11, lr}
        mov     lr, #147
1:      mov     r3, #0x4000                     @ left, rounded
        mov     r12, #0x4000                    @ right
        .rept   3
        ldmia   r1!, {r4-r7}                    @ four factors
        ldmia   r0!, {r8-r11}
        mla     r3, r8, r4, r3
        mla     r12, r9, r4, r12
        mla     r3, r10, r5, r3
        mla     r12, r11, r5, r12
        ldmia   r0!, {r8-r11}
        mla     r3, r8, r6, r3
        mla     r12, r9, r6, r12
        mla     r3, r10, r7, r3
        mla     r12, r11, r7, r12
        .endr
        ldr     r4, [r1], #4
        add     r0, r0, r4
        mov     r3, r3, asr #15
        mov     r5, r3, asr #31
        cmp     r5, r3, asr #15                 @ more than 16 bits?
        eorne   r5, r5, #0x7F00
        eorne   r3, r5, #0xFF
        mov     r12, r12, asr #15
        mov     r5, r12, asr #31
        cmp     r5, r12, asr #15
        eorne   r5, r5, #0x7F00
        eorne   r12, r5, #0xFF
        mov     r3, r3, lsl #16
        mov     r12, r12, lsl #16
        orr     r12, r12, r3, lsr #16
        str     r12, [r2], #4
        subs    lr, lr, #1
        bne     1b
        ldmia   sp!, {r4-r11, lr}
        bx      lr

/* void fast_spread(const u32 *pairs, int (*samples)[2], u32 count): from 16 bits each to one word each. count is a multiple of 4 */
fast_spread:
        stmdb   sp!, {r4-r11, lr}
1:      ldmia   r0!, {r4, r6, r8, r10}
        mov     r5, r4, asr #16
        mov     r4, r4, lsl #16
        mov     r4, r4, asr #16
        mov     r7, r6, asr #16
        mov     r6, r6, lsl #16
        mov     r6, r6, asr #16
        mov     r9, r8, asr #16
        mov     r8, r8, lsl #16
        mov     r8, r8, asr #16
        mov     r11, r10, asr #16
        mov     r10, r10, lsl #16
        mov     r10, r10, asr #16
        stmia   r1!, {r4-r11}
        subs    r2, r2, #4
        bgt     1b
        ldmia   sp!, {r4-r11, lr}
        bx      lr

/* void fast_pack(const u32 *raw, u32 *pairs, u32 count): 24 bits, stereo, to 16 bits: the lowest 8 are left out. An odd count is rounded up.
   The bytes of two pairs, L and R, l and r:   L0 L1 L2 R0 | R1 R2 l0 l1 | l2 r0 r1 r2 */
fast_pack:
        stmdb   sp!, {r4-r6, lr}
1:      ldmia   r0!, {r3, r4, r5}
        mov     r3, r3, lsl #8
        mov     r3, r3, lsr #16                 @ L1 L2
        orr     r3, r3, r4, lsl #16             @ R1 R2
        mov     r6, r4, lsr #24                 @ l1
        and     r12, r5, #0xFF                  @ l2
        orr     r6, r6, r12, lsl #8
        mov     r5, r5, lsr #16                 @ r1 r2
        orr     r6, r6, r5, lsl #16
        stmia   r1!, {r3, r6}
        subs    r2, r2, #2
        bgt     1b
        ldmia   sp!, {r4-r6, lr}
        bx      lr

/* void fast_swap(u32 *pairs, u32 count): the two bytes of every sample change places. count is rounded up to a multiple of 4 */
fast_swap:
        stmdb   sp!, {r4-r6, lr}
        mov     r12, #0xFF
        orr     r12, r12, #0xFF0000
1:      ldmia   r0, {r2-r5}
        .irp    r, r2, r3, r4, r5
        and     r6, r12, \r
        and     \r, r12, \r, lsr #8
        orr     \r, \r, r6, lsl #8
        .endr
        stmia   r0!, {r2-r5}
        subs    r1, r1, #4
        bgt     1b
        ldmia   sp!, {r4-r6, lr}
        bx      lr

/* void fast_shift(const u32 *from, u32 *to, u32 words, u32 bits): leaves out the first bits (8, 16 or 24) and moves everything behind them. words is rounded up to a multiple of 4.
   to may be the same as from. One word more is read */
fast_shift:
        stmdb   sp!, {r4-r8, lr}
        rsb     r12, r3, #32
        ldr     r4, [r0], #4
1:      ldmia   r0!, {r5-r8}
        mov     r4, r4, lsr r3
        orr     r4, r4, r5, lsl r12
        mov     r5, r5, lsr r3
        orr     r5, r5, r6, lsl r12
        mov     r6, r6, lsr r3
        orr     r6, r6, r7, lsl r12
        mov     r7, r7, lsr r3
        orr     r7, r7, r8, lsl r12
        stmia   r1!, {r4-r7}
        mov     r4, r8
        subs    r2, r2, #4
        bgt     1b
        ldmia   sp!, {r4-r8, lr}
        bx      lr
        .align  2
fast_end:
