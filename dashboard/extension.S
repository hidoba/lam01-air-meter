/* Optional standalone STM32F071 build. Keep sensor acquisition, RTC, calibration
   and power handling. r5 is the 0x81 packet. Keep Wi-Fi for time only. */
.syntax unified
.cpu cortex-m0
.thumb
.section .text.hook,"ax"
.global hook
.thumb_func
hook:
    bl enrich
.section .text.enrich,"ax"
.global enrich
.thumb_func
enrich:
    push {r2,r3,lr}
    ldr r0,=0x20000128
    ldrb r1,[r0,#2]
    movs r2,#128
    orrs r1,r2
    ldr r3,=0x2000008a
    ldrh r3,[r3]
    cmp r3,#0
    bne 3f
    adds r1,#64
3:
    strb r1,[r5,#7]
    ldrb r1,[r0,#18]
    ldr r3,=0x20000710
    ldrb r0,[r3,#4]
    cmp r0,#0
    bne 1f
    orrs r1,r2
1:  strb r1,[r5,#21]
    ldr r0,=0x20000138
    ldrb r1,[r0,#1]
    ldr r0,=0x20000018
    ldrb r0,[r0]
    cmp r0,#0
    bne 2f
    orrs r1,r2
2:  strb r1,[r5,#22]
    ldr r0,=0x20000138
    ldrb r1,[r0,#3]
    orrs r1,r2
    strb r1,[r5,#23]
    ldrh r1,[r3,#10]
    strb r1,[r5,#15]
    lsrs r1,r1,#8
    strb r1,[r5,#14]
    ldrh r1,[r3,#14]
    strb r1,[r5,#18]
    lsrs r1,r1,#8
    strb r1,[r5,#17]
    /* Reproduce displaced instructions at 0x08000be0. */
    movs r1,#26
    movs r0,r5
    pop {r2,r3,pc}
.ltorg

/* Restrict the existing UART4 wrapper to the two ROM request packets.
   The wrapper has already saved LR and will restore it. */
.thumb_func
clock_tx:
    cmp r1,#12
    bne no_tx
    ldr r2,=0x0800663c
    cmp r0,r2
    beq send
    ldr r2,=0x08005520
    cmp r0,r2
    bne no_tx
send:
    ldr r2,=0x080026ed
    bx r2
no_tx:
    bx lr
.ltorg

/* The stock ISR saves LR. Restore its frame pointer without changing Z. */
.thumb_func
check_calendar:
    push {r0,lr}
    bl valid_time
    cmp r0,#0
    pop {r0,pc}

.section .text.txhook,"ax"
    bl clock_tx

/* After the original length and sum checks, r2 = opcode, r0 = frame.
   Only module acknowledgment, connection state and calendar are used. */
.section .text.clock_rx,"ax"
    /* Build 1001 without padding for a literal pool in the 44-byte slot. */
    movs r3,#250
    lsls r3,r3,#2
    adds r3,#1
    subs r2,r2,r3
    bne state
    b ack_handler
state:
    ldrb r1,[r0,#8]
    cmp r2,#3
    bne date
    cmp r1,#4
    bne discard
    b state_handler
date:
    cmp r2,#5
    bne discard
    bl check_calendar
    beq discard
    b time_handler
discard:
    b rx_finish
.ltorg

/* Keep servicing the physical USART1 RX IRQ, with no purifier transactions. */
.section .text.ble_rx,"ax"
    ldr r0,=0x40013824
    ldrh r0,[r0]
    bx lr
.ltorg
.section .text.ble_tx,"ax"
    bx lr
