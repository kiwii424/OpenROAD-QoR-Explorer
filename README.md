# OpenROAD QoR Explorer

[![smoke](https://github.com/kiwii424/OpenROAD-QoR-Explorer/actions/workflows/smoke.yml/badge.svg)](https://github.com/kiwii424/OpenROAD-QoR-Explorer/actions/workflows/smoke.yml)

Parameter sweep and QoR analysis for a full RTL-to-GDS flow on [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) (ORFS): one design (`aes` on the ASAP7 predictive PDK), four flow knobs, 34 runs. The SDC clock period dominates every QoR metric (|rho| 0.93-0.99); no floorplan knob comes close.

Findings with the numbers behind them: [docs/FINDINGS.md](docs/FINDINGS.md). Report page: [kiwii424.github.io/OpenROAD-QoR-Explorer](https://kiwii424.github.io/OpenROAD-QoR-Explorer/). Terms for readers outside chip design: [docs/GLOSSARY.md](docs/GLOSSARY.md).

## Problem

Physical-design teams argue about which of the settings fed to the flow matter. This repo answers that with committed evidence: every run records timing, power, area and wirelength, and each knob is ranked by how much it moves them.

## Approach

**Flow and sweep setup:** where each swept knob enters the stock ORFS flow, and how per-run QoR becomes the analysis table.

![Flow diagram: clock period enters at synthesis through a generated SDC, CORE_UTILIZATION and CORE_ASPECT_RATIO at floorplan, PLACE_DENSITY at place; after routing, per-run QoR is collected into data/runs.csv and analyzed](docs/img/flow.svg)

- Tcl + Python automation around the stock ORFS flow. The flow scripts are not forked; every run is plain `make` with command-line variable overrides.
- Run matrix: 1 nominal (the ORFS default), 11 one-at-a-time, 22 Latin-hypercube.
- Collected per run: worst slack/TNS, power, cell area, wirelength, router DRC count. Worst slack is re-measured through the OpenROAD tcl API as an independent cross-check.

## Results

**Knob influence, all 34 runs:** magnitude of Spearman rho of each knob against each QoR metric.

![Knob influence: Spearman correlation magnitude against each QoR metric](docs/img/sensitivity.svg)

**Power vs achievable clock, all 34 runs:** 13-point Pareto front in blue; the orange diamond is the ORFS default.

![Power versus effective clock period, 34 runs, 13-point Pareto front](docs/img/pareto.svg)

- Clock period: tightening 550 -> 300 ps costs 2.26x power. 1.83x of that is the clock frequency itself; the rest is the repair passes spending +23% energy per cycle.
- `PLACE_DENSITY` at or below the utilization-driven floor is silently clamped by the placer, so the stock default (0.65) is a no-op at both utilization 70 and 80; above the floor it is honored and costs 28.5 ps of worst slack.
- Dropping utilization 70 -> 40 fixes timing but grows the design: +27% instances, more wire, slightly more power.

Sweep at a glance:

| | |
|---|---|
| runs completed, no crash or timeout | 34 of 34 |
| router-reported DRC violations | 0 in every run |
| runs meeting timing at their requested clock | 14 of 34 |
| design size | aes_cipher_top, 21k-30k placed instances on a 2373 um^2 die depending on the knobs |
| wall time per run | 13-19 min on an M3 under Rosetta emulation (native amd64 is faster) |
| tools | OpenROAD `26Q3-771-g7cfb2105c9` from the pinned image `openroad/orfs:26Q3-215-gcbb78ec28` |
| timing analysis | single-corner STA with OpenRCX parasitics; no signal-integrity or IR-drop analysis, no signoff DRC/LVS |

## Run

    ./run_all.sh analyze

Recomputes every plot and number from the committed `data/runs.csv` (and asserts the tcl cross-check while doing it). Docker is not needed. The full flow, the Docker setup and the dataset are described in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md); problems hit along the way are in [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Repo map

| path | contents |
|---|---|
| [`pipeline.py`](pipeline.py) | the whole pipeline in one file, one function per stage: smoke, sweep, analyze |
| [`tcl/`](tcl) | SDC generation and post-route QoR extraction (OpenROAD tcl API) |
| [`sweep/`](sweep) | run matrix generation, docker orchestration, collection |
| [`data/`](data/README.md) | one JSON snapshot per run, `runs.csv`, column dictionary |
| [`analysis/`](analysis) | sensitivity + Pareto analysis, report page build |
| [`docs/`](docs) | findings, glossary, how it works, troubleshooting log, report page |
| [`tests/`](tests) | unit tests for the sweep and analysis code (no docker) |

## What I wrote vs what was provided

| provided, used unmodified | written for this project |
|---|---|
| ORFS flow scripts and tools (yosys, OpenROAD) in the pinned Docker image | SDC generator and QoR report scripts that run inside the container (`tcl/`) |
| the `aes` design and its `config.mk` defaults | run matrix, Docker launcher, collection (`sweep/`, `pipeline.py`) |
| the ASAP7 PDK | dataset, analysis, plots, report page (`data/`, `analysis/`, `docs/`), unit tests |

## Background

I competed in ICCAD 2025 Problem C, "Incremental Placement Optimization Beyond Detailed Placement: Simultaneous Gate Sizing, Buffering, and Cell Relocation" (NVIDIA Research), which uses the same ASAP7 PDK and the same flow structure. Contest code stays closed, so this repo is the open counterpart. Problem C changed the design after detailed placement, sizing gates, inserting buffers and moving cells to improve timing; this repo automates around the whole flow instead of changing placement or routing algorithms.
