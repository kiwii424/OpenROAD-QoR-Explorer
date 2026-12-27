# Dataset dictionary

`runs.csv` has one row per sweep run; `run_*.json` holds the same information plus the full (per-iteration keys removed) `metadata.json` of each run. Everything here was produced by the pinned image recorded in `.env`.

## runs.csv columns

| column | unit | meaning | source |
|---|---|---|---|
| run_id | - | run identifier, position in the matrix | driver |
| kind | - | nominal, oat:&lt;knob&gt;, or lhs | driver |
| util | percent | requested CORE_UTILIZATION (fraction of core area the cells may occupy) | knob |
| aspect | ratio | requested CORE_ASPECT_RATIO (core height / width) | knob |
| density | fraction | requested PLACE_DENSITY (placer packing target; the placer may clamp it up, see findings) | knob |
| period_ps | ps | requested clock period written into the generated SDC | knob |
| status | - | completed, timeout, or crash | driver |
| wall_s | seconds | wall time of the run including the cross-check container | driver |
| ws_ps | ps | worst setup slack, signed (negative = misses the requested clock) | metadata `finish__timing__setup__ws` |
| tns_ps | ps | total negative slack, summed over all failing endpoints | metadata `finish__timing__setup__tns` |
| hold_ws_ps | ps | worst hold slack (checks that signals do not arrive too early) | metadata `finish__timing__hold__ws` |
| power_total_w | W | total power at the requested clock | metadata `finish__power__total` |
| power_internal_w | W | internal (cell-switching) component | metadata `finish__power__internal__total` |
| power_switching_w | W | net-switching component | metadata `finish__power__switching__total` |
| power_leakage_w | W | leakage component | metadata `finish__power__leakage__total` |
| area_um2 | um^2 | standard-cell area | metadata `finish__design__instance__area` |
| instances | count | cell instances in the final netlist | metadata `finish__design__instance__count` |
| wirelength_um | um | total routed wirelength | metadata `detailedroute__route__wirelength` |
| drc_errors | count | router-reported DRC violations after final iteration | metadata `detailedroute__route__drc_errors` |
| grt_ws_ps | ps | worst setup slack right after global routing, before final optimization | metadata `globalroute__timing__setup__ws` |
| xcheck_ws_ps | ps | worst setup slack re-measured through the OpenROAD tcl API (`tcl/qor_report.tcl`), independent of the flow's metrics path | qor_extra |
| xcheck_util_pct | percent | achieved utilization reported by the tcl API | qor_extra |

`analysis/analyze.py` asserts `|ws_ps - xcheck_ws_ps| < 0.01 ps` on every row each time it runs.

## validation/

Calibration evidence: gcd smoke metadata, the stock-vs-generated SDC pair, the 300 ps SDC-effectiveness run, and verbatim log lines (`timing_evidence.txt`, `findings_evidence.txt`) behind every wall-time, crash and clamp number quoted in the docs.
