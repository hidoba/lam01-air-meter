ENTRY(start)
SECTIONS {
 . = 0x80404000;
 .text : { KEEP(*(.entry)) *(.text*) *(.rodata*) }
 .data : { *(.data*) *(.bss*) *(COMMON) }
 ASSERT(SIZEOF(.data)==0,"No uninitialized service data")
 ASSERT(. <= 0x80407fc0,"BT1 service too large")
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) }
}
