# Shared helpers for the sweep tcl scripts.

# Parse "-key value" pairs into an array, applying defaults first.
# usage: parse_args $argv options {-period_ps 380 -out ""}
proc parse_args { argument_list options_array_name defaults } {
    upvar $options_array_name options
    if { [llength $argument_list] % 2 } {
        error "odd number of arguments: $argument_list"
    }
    array set options $defaults
    foreach {key value} $argument_list {
        if { ![info exists options($key)] } {
            error "unknown option $key (valid: [array names options])"
        }
        set options($key) $value
    }
}

# Emit a flat key/value dict as JSON. Only plain decimal numbers are written
# bare; everything else (INF, NaN, hex, version strings) is quoted so the
# output always stays parseable by python's json module.
proc write_json { output_path key_value_pairs } {
    set json_lines {}
    foreach {key value} $key_value_pairs {
        if { [regexp {^-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$} $value] } {
            lappend json_lines "  \"$key\": $value"
        } else {
            set escaped_value [string map {\\ \\\\ \" \\\"} $value]
            lappend json_lines "  \"$key\": \"$escaped_value\""
        }
    }
    set output_channel [open $output_path w]
    puts $output_channel "\{\n[join $json_lines ",\n"]\n\}"
    close $output_channel
}
