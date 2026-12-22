ENTRY(hook)
ack_handler = 0x08004cc6;
state_handler = 0x08004c72;
time_handler = 0x08004cd8;
rx_finish = 0x08004d0c;
SECTIONS {
 .hook 0x08000be0 : { *(.text.hook) }
 .ble_tx 0x08002396 : { *(.text.ble_tx) }
 .ble_rx 0x08003236 : { SHORT(0xbf00) *(.text.ble_rx) }
 .clock_rx 0x08004832 : { SHORT(0xbf00) *(.text.clock_rx) }
 .txhook 0x08004d26 : { *(.text.txhook) }
 .enrich 0x08006800 : { *(.text.enrich) *(.text) *(.rodata*) }
 ASSERT(SIZEOF(.clock_rx)<=44,"Clock filter exceeds original dispatch")
 ASSERT(SIZEOF(.txhook)==4,"Unexpected TX hook size")
 ASSERT(SIZEOF(.hook)==4,"Hook must be exactly four bytes")
 ASSERT(SIZEOF(.enrich)<2048,"Extension must fit one empty page")
}
