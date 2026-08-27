# Findings

Measured results from the 34-run sweep of aes on ASAP7 (`data/runs.csv`). Every number below comes from that table or from the log lines committed in `data/validation/findings_evidence.txt`.

Methodology notes. "Worst slack" (the `ws_ps` column, labeled WNS in EDA tools) is the timing margin of the single worst signal path in picoseconds, signed: negative means the design misses its requested clock by that much, positive means it finishes early; 14 of 34 runs are positive. Hold slack, the complementary check that signals do not arrive too early, stayed between 34.9 and 37.1 ps across all 34 runs and is not discussed further; all timing is single-corner STA. "Effective period" is `requested period - worst slack`, an estimate of the clock this run's finished netlist would just meet; it is an extrapolation, not a re-run - re-targeting the flow to that period would produce a different netlist (the 300 ps run only reaches an effective 391 ps), so treat it as a first-order estimate. Power is measured at each run's requested clock. Sensitivity uses Spearman rank correlation over the pooled 34 runs; the pooled sample mixes 12 nominal/OAT points (clustered at the default) with 22 space-filling LHS points, so the table is cross-checked below against the LHS subset alone.

## The SDC Constraint Outweighs Every Floorplan Knob

Magnitude of Spearman rho for each knob against the QoR metrics, over all 34 runs:

| knob | worst slack | total power | cell area | wirelength |
|---|---|---|---|---|
| clock period | 0.93 | 0.99 | 0.97 | 0.64 |
| CORE_ASPECT_RATIO | 0.28 | 0.24 | 0.20 | 0.07 |
| PLACE_DENSITY | 0.10 | 0.07 | 0.05 | 0.20 |
| CORE_UTILIZATION | 0.05 | 0.01 | 0.07 | 0.53 |

Clock period dominates every metric, and the LHS-only subset (n=22, no clustered points) agrees: period rho is 0.98-1.00 against slack, power and area, while no floorplan knob passes 0.6 anywhere except utilization against wirelength (0.59). Caveats the table needs: at n=34, magnitudes below about 0.34 are indistinguishable from zero, so the ordering among the three floorplan knobs is not meaningful; the density row is diluted by the clamp described in the next section (requested values at or below 0.70 are no-ops); and aspect ratio has a V-shaped response centered on 1.0 (0.75 measures -8.5 ps, 1.0 measures -2.4, 1.5 measures -17.8) that any monotone or linear statistic understates. The standardized OLS coefficients agree that clock period dominates; the ordering of the minor knobs differs between the two statistics, as expected at this sample size.

Where the period effect comes from: tightening 550 to 300 ps raises total power from 51.7 to 116.8 mW (2.26x). Most of that factor is the clock itself - dynamic power scales with frequency, worth 1.83x. The remaining 1.23x is the flow working harder per cycle: energy per cycle rises from 28.4 to 35.0 pJ (+23%) as the repair passes upsize gates and insert buffers (21,794 to 24,176 instances, leakage +37%). On this design the constraint you write is worth more than everything you do to the floorplan combined.

## PLACE_DENSITY At Or Below The Utilization Floor Is A No-Op, Including The Stock Default

At `CORE_UTILIZATION=70`, requesting `PLACE_DENSITY` 0.50 and 0.65 produced runs with identical QoR on every metadata key. The placer log explains it: `[WARNING GPL-0302] Target density 0.6500 is too low for the available free area. Automatically adjusting to uniform density 0.7000.` The same clamp fires for 0.50. The stock aes config ships `PLACE_DENSITY=0.65`, so the default is silently rewritten to 0.70 on every stock run. The floor tracks utilization: at `CORE_UTILIZATION=80` the same 0.65 default is clamped up to 0.80 (run_003, evidence file). Above the floor the knob is real and expensive: at utilization 70, requesting 0.80 is honored, the timing-driven placement pass (OpenROAD gpl reacting to timing pressure) raises it to a peak of 0.928 before settling at 0.880, and worst slack degrades from -2.36 to -30.90 ps.

## Lower Utilization Buys Timing With More Cells, Not Less Power

Dropping `CORE_UTILIZATION` from 70 to 40 flips worst slack from -2.36 to +0.27 ps, but the design grows: 30,002 instances versus 23,677 (+27%), 54,429 um of wire versus 51,060, and slightly more power (84.5 vs 83.4 mW). The extra die area gives the placer room, and the repair passes fill it with buffers chasing the same 380 ps target. Going the other way, 80% utilization shrinks the design (21,127 instances, 82.5 mW) and costs timing (-8.96 ps). Utilization trades timing against area and cell count in the direction opposite to what "smaller die = shorter wires = faster" intuition suggests. The trend is not monotonic (55% measures -3.90 ps, worse than 70%), but each point is a single deterministic sample and the 1.5 ps gap is within typical P&R noise, so read the bump with caution.

## Pareto Front and the Price of the Default

13 of 34 configurations are Pareto-optimal for power versus effective period (a 14th, run_006, ties the default exactly - it is the clamped-density twin from the finding above). The ORFS default is on the front at the fast end (382.4 ps effective, 83.4 mW), and its neighbors show the local trades: util 40 (run_001) is the only 380 ps config that meets timing, at +1.3% power; run_022 (390 ps, util 57, density 0.60) gives up 3.5% effective clock for 6% less power. Down the front, the 450 ps OAT point measures 63.5 mW, 24% below the default. The slowest front point (run_026) measures 51.5 mW at its requested 550 ps clock with 71 ps of slack in hand - comparing it to the default at face value (38% less power) mixes two operating points; scaling its dynamic power to its 479 ps effective clock puts the like-for-like saving near 29%. Both ends of that range say the same thing: if the target frequency has slack to give, the flow converts it to large power savings.

## Sweep Robustness

All 34 configurations completed the full flow with zero router-reported DRC violations (signoff DRC/LVS is outside ORFS scope here) and zero crashes or timeouts, including corner points like utilization 80 with density clamped to 0.80 and driven to 0.943 mid-placement. No run crashed, timed out, or reported router DRC violations, so the failure-handling paths in the driver never fired; on this design and PDK the ORFS flow tolerates the whole knob box. 20 of 34 runs miss timing at their requested period, which is the sweep working as intended: infeasible constraints are data points on the same curves. As an internal consistency check, the independent tcl-API measurement (`xcheck_ws_ps`) matches the flow's own worst slack within 0.0001 ps on every run; `analysis/analyze.py` asserts this on every rebuild.
