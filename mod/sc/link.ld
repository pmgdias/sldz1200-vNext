/* New code of SC: stored and run in flash, behind the original program, in the last 64 KB sector that every update erases anyway. */
ENTRY(vn_show_version)
MEMORY
{
    flash (rx)  : ORIGIN = 0x002811E0, LENGTH = 0x0000EE20
    iram (rwx)  : ORIGIN = 0x00004000, LENGTH = 0x00003C00      /* the original uses internal RAM up to 3F40 */
    large (rw)  : ORIGIN = 0x018D4B40, LENGTH = 0x00028000      /* the end of the C heap, which has 32 KB instead of 192 now, see ../hooks.py. The original uses 48 bytes of it, see ../../analysis/scripts/emu_heap.py */
}
song_points = lcd_bmp_file + 2020;
song_bpm = lcd_bmp_file + 2092;          /* the end of the buffer, which neither the browser nor the main screen uses for itself */
SECTIONS
{
    .code : { *(.text.vn_show_version) *(.text .text.*) *(.rodata .rodata.*) } > flash
    .fast : ALIGN(4) { fast_start = .; *(.fast) . = ALIGN(4); fast_end = .; } > iram AT > flash
    fast_load = LOADADDR(.fast);
    /* The fast functions of the two main screens run at the same place behind the others. begin() in mainscreen.c copies those of the screen that is opened */
    OVERLAY fast_end : NOCROSSREFS AT(LOADADDR(.fast) + SIZEOF(.fast))
    {
        .classic { *(.fast.classic) . = ALIGN(4); }
        .halo { *(.fast.halo) . = ALIGN(4); }
    } > iram
    .fastdata (NOLOAD) : ALIGN(4) { *(.bss.fast) } > iram
    .large (NOLOAD) : ALIGN(4) { *(.bss.large) } > large
    .data : { *(.data .data.* .bss .bss.* COMMON) }
    ASSERT(SIZEOF(.data) == 0, "the new code of SC must not have variables")
    ASSERT(vn_show_version == ORIGIN(flash), "vn_show_version must come first")
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.ARM.attributes) }
}
