# Post-route QoR extraction through the OpenROAD tcl API.
#
# Loads the routed database and reports timing/area/power independently of
# the flow's own genMetrics path, as a cross-check on metadata.json.
#
# Invoked inside the ORFS container with the flow environment set:
#   make DESIGN_CONFIG=... FLOW_VARIANT=... run RUN_SCRIPT=/tcl/qor_report.tcl
# Output: $QOR_JSON, default $REPORTS_DIR/qor_extra.json

source $::env(SCRIPTS_DIR)/util.tcl
source $::env(SCRIPTS_DIR)/read_liberty.tcl
source [file join [file dirname [info script]] common.tcl]

foreach f [list $::env(RESULTS_DIR)/6_final.odb \
                $::env(RESULTS_DIR)/6_final.sdc \
                $::env(RESULTS_DIR)/6_final.spef] {
    if { ![file exists $f] } {
        error "missing $f for variant $::env(FLOW_VARIANT)"
    }
}
read_db $::env(RESULTS_DIR)/6_final.odb
read_sdc $::env(RESULTS_DIR)/6_final.sdc
read_spef $::env(RESULTS_DIR)/6_final.spef

# sta::/rsz:: are private OpenROAD namespaces; return values verified on the
# pinned image, re-verify on any image bump
set ws_setup [worst_slack -max]
set ws_hold  [worst_slack -min]
set tns      [total_negative_slack -max]
set area_um2 [sta::format_area [rsz::design_area] 4]
set util_pct [expr { [rsz::utilization] * 100.0 }]

# full text reports go to the run log for manual inspection
report_worst_slack -max
report_worst_slack -min
report_tns
report_design_area
report_power
report_clock_min_period

set out $::env(REPORTS_DIR)/qor_extra.json
if { [info exists ::env(QOR_JSON)] } {
    set out $::env(QOR_JSON)
}

write_json $out [list \
    design        $::env(DESIGN_NAME) \
    variant       $::env(FLOW_VARIANT) \
    ws_setup_ps   $ws_setup \
    ws_hold_ps    $ws_hold \
    tns_setup_ps  $tns \
    area_um2      $area_um2 \
    util_pct      [format %.4f $util_pct] \
]
puts "wrote $out"
