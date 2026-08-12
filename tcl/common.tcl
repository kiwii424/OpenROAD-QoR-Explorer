# Shared helpers for the sweep tcl scripts.

# Parse "-key value" pairs into an array, applying defaults first.
# usage: parse_args argv arr {-period_ps 380 -out ""}
proc parse_args { argv_list arr_name defaults } {
    upvar $arr_name arr
    if { [llength $argv_list] % 2 } {
        error "odd number of arguments: $argv_list"
    }
    array set arr $defaults
    foreach {key val} $argv_list {
        if { ![info exists arr($key)] } {
            error "unknown option $key (valid: [array names arr])"
        }
        set arr($key) $val
    }
}

# Emit a flat key/value dict as JSON. Only plain decimal numbers are written
# bare; everything else (INF, NaN, hex, version strings) is quoted so the
# output always stays parseable by python's json module.
proc write_json { path kv } {
    set lines {}
    foreach {k v} $kv {
        if { [regexp {^-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$} $v] } {
            lappend lines "  \"$k\": $v"
        } else {
            set escaped [string map {\\ \\\\ \" \\\"} $v]
            lappend lines "  \"$k\": \"$escaped\""
        }
    }
    set fh [open $path w]
    puts $fh "\{\n[join $lines ",\n"]\n\}"
    close $fh
}
