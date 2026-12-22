# OpenOCD mem_ap only. Called after the read-only device checks.
proc peek {address} {
    return [lindex [lam01.bus read_memory $address 32 1] 0]
}
proc wait_boot {first} {
    if {[peek 0x20002000] != 0x31424d41} {error "LAM01: UART bridge missing"}
    if {[peek 0x20002008] != 0} {error "LAM01: bridge busy"}
    if {([lindex [lam01.bus read_memory 0x200000d9 8 1] 0] & 128) != 0} {
        error "LAM01: meter must be in powered standby"
    }
    # Stage only payload bytes in idle SRAM. uart_init preserves these and
    # zeros length. Publish the length only after receiving the boot ACK.
    if {[llength $first] < 1 || [llength $first] > 65} {error "LAM01: invalid initial frame"}
    lam01.bus write_memory 0x20002024 32 $first
    set actual [lam01.bus read_memory 0x20002024 32 [llength $first]]
    if {[llength $actual] != [llength $first]} {error "LAM01: short frame readback"}
    foreach got $actual want $first {
        if {$got != $want} {error "LAM01: initial frame readback failed"}
    }
    lam01.bus write_memory 0x20002010 32 {0}
    lam01.bus write_memory 0x20002004 32 {0x31414d41}
    echo "LAM01: Armed. Press the meter power button now."
    for {set i 0} {$i < 12000} {incr i} {
        if {[file exists cancel]} {
            lam01.bus write_memory 0x20002004 32 {0}
            error "LAM01: standby request cancelled"
        }
        if {[peek 0x20002010] == 0x414c && [peek 0x20002008] == 2} {echo "LAM01: Receiver answered.";return}
        sleep 5
    }
    lam01.bus write_memory 0x20002004 32 {0}
    error "LAM01: boot receiver did not answer"
}
proc send_frame {length words expected} {
    if {[file exists cancel]} {error "LAM01: transfer cancelled"}
    if {[peek 0x20002008] != 2 || [peek 0x2000200c] != 0} {error "LAM01: bridge not ready"}
    if {$length > 260 || [llength $words] > 65} {error "LAM01: oversized frame"}
    lam01.bus write_memory 0x20002010 32 {0}
    if {[llength $words]} {lam01.bus write_memory 0x20002024 32 $words}
    lam01.bus write_memory 0x2000200c 32 [list $length]
    for {set i 0} {$i < 2000} {incr i} {
        sleep 20
        set status [peek 0x20002010]
        if {$status == $expected} {
            if {(($status >> 16) % 16) == 0} {echo [format "LAM01: ACK %04x" [expr {$status >> 16}]]}
            return
        }
        if {$status != 0} {error [format "LAM01: expected %08x, got %08x" $expected $status]}
    }
    error [format "LAM01: timeout waiting for %08x, bridge state %d. Check device." $expected [peek 0x20002008]]
}
proc check_word {address width expected} {
    if {[lindex [lam01.bus read_memory $address $width 1] 0] != $expected} {
        error "LAM01: installed bridge differs from local build"
    }
}
