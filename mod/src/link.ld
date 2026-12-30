/* New code: stored in flash behind the original image, runs from SDRAM. startup_clear_ram has filled all SDRAM with zeros, so .bss needs no care. */
ENTRY(vn_boot)
MEMORY
{
    flash (rx)  : ORIGIN = 0x00170000, LENGTH = 0x00180000      /* first free sector up to the last 64 KB, which belong to the application */
    sdram (rwx) : ORIGIN = 0x00E00000, LENGTH = 0x00300000      /* the original program ends at 00DCEA08, its heap included */
}
SECTIONS
{
    .boot : { KEEP(*(.boot)) } > flash
    .code : ALIGN(4)
    {
        __code_start = .;
        *(.tramp) *(.text .text.*) *(.rodata .rodata.*) *(.data .data.*)
        . = ALIGN(4);
        __code_end = .;
    } > sdram AT > flash
    __code_load = LOADADDR(.code);
    .bss (NOLOAD) : ALIGN(8) { *(.bss .bss.*) *(COMMON) __bss_end = .; } > sdram
    ASSERT(vn_boot == ORIGIN(flash), "vn_boot must come first")
    ASSERT(fast_end - fast_start <= 0x240, "fast.S is larger than its place in struct fast, wav.c")
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.ARM.attributes) }
}
