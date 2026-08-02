# Shared helpers for the sweep tcl scripts.

# Parse "-key value" pairs into an array, applying defaults first.
# usage: parse_args argv arr {-period_ps 380 -out ""}
proc parse_args { argv_list arr_name defaults } {
    upvar $arr_name arr
    array set arr $defaults
    foreach {key val} $argv_list {
        if { ![info exists arr($key)] } {
            error "unknown option $key (valid: [array names arr])"
        }
        set arr($key) $val
    }
}

# Emit a flat key/value dict as JSON. Values must be numbers or strings.
proc write_json { path kv } {
    set lines {}
    foreach {k v} $kv {
        if { [string is double -strict $v] } {
            lappend lines "  \"$k\": $v"
        } else {
            lappend lines "  \"$k\": \"$v\""
        }
    }
    set fh [open $path w]
    puts $fh "\{\n[join $lines ",\n"]\n\}"
    close $fh
}
