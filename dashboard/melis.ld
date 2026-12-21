ENTRY(scene)
SECTIONS {
 . = 0x12404;
 .text : { *(.text*) *(.rodata*) }
 .data : { *(.data*) *(.bss*) *(COMMON) }
 ASSERT(SIZEOF(.data)==0,"No globals in injected scene")
 ASSERT(. <= 0x1fae8,"Scene exceeds reserved range")
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) }
}
