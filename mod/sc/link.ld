/* New code of SC: stored and run in flash, behind the original program, in the last 64 KB sector that every update erases anyway. */
ENTRY(vn_show_version)
MEMORY { flash (rx) : ORIGIN = 0x002811E0, LENGTH = 0x0000EE20 }
song_bpm = lcd_bmp_file + 2092;          /* the end of the buffer, which neither the browser nor the main screen uses for itself */
SECTIONS
{
    .code : { *(.text.vn_show_version) *(.text .text.*) *(.rodata .rodata.*) } > flash
    .data : { *(.data .data.* .bss .bss.* COMMON) }
    ASSERT(SIZEOF(.data) == 0, "the new code of SC must not have variables")
    ASSERT(vn_show_version == ORIGIN(flash), "vn_show_version must come first")
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.ARM.attributes) }
}
