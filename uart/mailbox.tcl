# OpenOCD mem_ap only. Called after the read-only device checks.
proc peek {address} {
    return [lindex [lam01.bus read_memory $address 32 1] 0]
}
proc wait_boot {} {
    if {[peek 0x20002000] != 0x31424d41} {error "LAM01: UART bridge missing"}
    if {[peek 0x20002008] != 0} {error "LAM01: bridge busy"}
    if {([lindex [lam01.bus read_memory 0x200000d9 8 1] 0] & 128) != 0} {
        error "LAM01: meter must be in powered standby"
    }
    lam01.bus write_memory 0x20002010 32 {0}
    lam01.bus write_memory 0x20002004 32 {0x31414d41}
    echo "LAM01: Armed. Press the meter power button now."
    for {set i 0} {$i < 1000} {incr i} {
        if {[peek 0x20002010] == 0x414c && [peek 0x20002008] == 2} {return}
        sleep 25
    }
    lam01.bus write_memory 0x20002004 32 {0}
    error "LAM01: boot receiver did not answer"
}
proc send_frame {length words expected} {
    if {[peek 0x20002008] != 2 || [peek 0x2000200c] != 0} {error "LAM01: bridge not ready"}
    if {$length > 260 || [llength $words] > 65} {error "LAM01: oversized frame"}
    lam01.bus write_memory 0x20002010 32 {0}
    lam01.bus write_memory 0x20002024 32 $words
    lam01.bus write_memory 0x2000200c 32 [list $length]
    for {set i 0} {$i < 2000} {incr i} {
        sleep 20
        set status [peek 0x20002010]
        if {$status == $expected} {return}
        if {$status != 0} {error "LAM01: invalid acknowledgment or receiver rejection"}
    }
    error "LAM01: acknowledgment timeout. Check the device before retrying."
}
proc check_word {address width expected} {
    if {[lindex [lam01.bus read_memory $address $width 1] 0] != $expected} {
        error "LAM01: installed bridge differs from local build"
    }
}
