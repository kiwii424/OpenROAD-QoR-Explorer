# Findings

Measured results from the 34-run sweep of aes on ASAP7 (`data/runs.csv`). Every number below comes from that table or from the log lines committed in `data/validation/findings_evidence.txt`. Methodology note: "effective period" is `clock period - WNS`, an estimate of the clock the design would actually meet; hold slack stayed between 34.9 and 37.1 ps across all 34 runs and is not discussed further.

## The SDC Constraint Outweighs Every Floorplan Knob

Magnitude of Spearman rho for each knob against the QoR metrics, over all 34 runs:

| knob | WNS | total power | cell area | wirelength |
|---|---|---|---|---|
| clock period | 0.93 | 0.99 | 0.97 | 0.64 |
| CORE_ASPECT_RATIO | 0.28 | 0.24 | 0.20 | 0.07 |
| PLACE_DENSITY | 0.10 | 0.07 | 0.05 | 0.20 |
| CORE_UTILIZATION | 0.05 | 0.01 | 0.07 | 0.53 |

Clock period dominates every metric; the standardized OLS coefficients agree on the ranking. The mechanism is visible in the OAT sweep: tightening the period from 550 to 300 ps raises total power from 51.7 to 116.8 mW (2.26x) and instance count from 21,794 to 24,176, because the timing repair passes upsize gates and insert buffers to chase the tighter constraint. On this design the constraint you write is worth more than everything you do to the floorplan combined.

## PLACE_DENSITY Below 0.70 Is a No-Op, Including the Stock Default

At `CORE_UTILIZATION=70`, requesting `PLACE_DENSITY` 0.50 and 0.65 produced runs with identical QoR on every metadata key. The placer log explains it: `[WARNING GPL-0302] Target density 0.6500 is too low for the available free area. Automatically adjusting to uniform density 0.7000.` The same clamp fires for 0.50. The stock aes config ships `PLACE_DENSITY=0.65`, so the default is silently rewritten to 0.70 on every stock run. Above the clamp the knob is real and expensive: 0.80 is honored, the timing-driven pass raises it further to 0.928, and WNS degrades from -2.36 to -30.90 ps.

## Lower Utilization Buys Timing With More Cells, Not Less Power

Dropping `CORE_UTILIZATION` from 70 to 40 flips WNS from -2.36 to +0.27 ps, but the design grows: 30,002 instances versus 23,677 (+27%), 54,429 um of wire versus 51,060, and slightly more power (84.5 vs 83.4 mW). The extra die area gives the placer room, and the repair passes fill it with buffers. Going the other way, 80% utilization shrinks the design (21,127 instances, 82.5 mW) and costs timing (-8.96 ps). Utilization trades timing against area and cell count in the direction opposite to what "smaller die = shorter wires = faster" intuition suggests, and the WNS trend is not even monotonic (55% measures -3.90 ps, worse than 70%).

## Pareto Front and the Price of the Default

13 of 34 configurations are Pareto-optimal for power versus effective period. The ORFS default is one of them, at the fast end (382.4 ps effective, 83.4 mW), and its neighbors show the local trades: util 40 (run_001) is the only 380 ps config that meets timing, at +1.3% power; run_022 (390 ps, util 57, density 0.60) gives up 3.5% effective clock for 6% less power. If the target frequency has slack to give, the front drops fast: accepting a 15% slower effective clock (440 ps) cuts power by 24% (63.5 mW), and the slowest point on the front (479 ps) runs at 51.5 mW, 38% below the default.

## Sweep Robustness

All 34 configurations completed the full flow with zero DRC violations and zero crashes or timeouts, including corner points like util 80 with density clamped up to 0.93. The planned failure taxonomy (crash / timeout / drc_fail) never triggered; on this design and PDK the ORFS flow tolerates the whole knob box without a single hard failure. 20 of 34 runs miss timing at their requested period, which is the sweep working as intended: infeasible constraints are data points on the same curves.
