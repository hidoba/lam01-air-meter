ENTRY(cold)
SECTIONS {
 . = 0x08007000;
 .text : { *(.text*) *(.rodata*) }
 .data : { *(.data*) *(.bss*) *(COMMON) }
 ASSERT(SIZEOF(.data)==0,"Unexpected bridge data")
 ASSERT(. <= 0x08007800,"Bridge exceeds one page")
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) }
}
