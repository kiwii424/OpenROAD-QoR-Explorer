# OpenROAD QoR Explorer

[![smoke](https://github.com/kiwii424/OpenROAD-QoR-Explorer/actions/workflows/smoke.yml/badge.svg)](https://github.com/kiwii424/OpenROAD-QoR-Explorer/actions/workflows/smoke.yml)

Parameter sweep and QoR analysis for a full RTL-to-GDS flow on [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) (ORFS). One design (`aes` on the ASAP7 predictive PDK), four flow knobs, 34 runs (1 nominal, 11 one-at-a-time, 22 Latin-hypercube), and an analysis of which knob moves timing, power, area and wirelength. It exists to answer, with committed evidence, a question every physical-design team argues about: which of the settings you feed the flow actually matter.

Why the metrics matter: a design that misses timing cannot run at its intended clock - the slowest signal path finishes late, so the chip must be clocked slower or reworked. Power decides heat and battery life, and the tools buy speed by spending power (bigger gates, extra buffers). A chip designer is permanently trading clock speed against energy and area; the four knobs here, and especially the clock constraint, are the levers of that trade.

Findings with the numbers behind them: [docs/FINDINGS.md](docs/FINDINGS.md). Report page: [kiwii424.github.io/OpenROAD-QoR-Explorer](https://kiwii424.github.io/OpenROAD-QoR-Explorer/).

## Glossary

For readers outside chip design; chip people can skip ahead.

| term | meaning |
|---|---|
| RTL | the program-like source description of the chip (Verilog) |
| GDS | the final geometric layout file a factory manufactures from |
| flow | the automated pipeline from RTL to GDS: synthesis, floorplan, placement, clock-tree synthesis (CTS), routing |
| PDK | the description of a manufacturing process the tools target; ASAP7 is an academic "predictive" 7 nm PDK, open and fab-independent |
| QoR | quality of results: the vector of outcome metrics (timing, power, area, wirelength) |
| SDC | the constraints file; its key content here is the demanded clock period |
| worst slack (WNS) | timing margin of the single worst signal path, in picoseconds; negative = the chip misses the demanded clock by that much |
| TNS | the same deficit summed over all failing paths |
| hold slack | the complementary check that signals do not arrive too early |
| CORE_UTILIZATION | fraction of the core area the logic cells may occupy |
| PLACE_DENSITY | how tightly the placer packs cells inside that area |
| DRC | design rule check: geometric rules the layout must satisfy to be manufacturable |
| buffers / upsizing | cells the optimizer inserts or enlarges to gain speed, at a power and area cost |

## Results

![Power versus effective clock period, 34 runs, 13-point Pareto front](docs/img/pareto.svg)

![Knob influence: Spearman correlation magnitude against each QoR metric](docs/img/sensitivity.svg)

Three results stand out; details, caveats and evidence in [docs/FINDINGS.md](docs/FINDINGS.md):

- The SDC clock period dominates every QoR metric (|rho| 0.93-0.99); no floorplan knob comes close. Tightening 550 -> 300 ps costs 2.26x power - 1.83x of that is the clock frequency itself, the rest is the repair passes spending +23% energy per cycle.
- `PLACE_DENSITY` at or below the utilization-driven floor is silently clamped by the placer, so the stock default (0.65) is a no-op at both utilization 70 and 80; above the floor it is honored and costs 28.5 ps of worst slack.
- Dropping utilization 70 -> 40 fixes timing but grows the design: +27% instances, more wire, slightly more power.

## What This Is

- Tcl + Python automation over the stock ORFS flow: no forked flow scripts, every run is plain `make` with command-line variable overrides.
- Swept knobs: `CORE_UTILIZATION`, `CORE_ASPECT_RATIO`, `PLACE_DENSITY`, and clock period (via a generated SDC).
- Collected QoR per run: worst slack/TNS, power, cell area, wirelength, router DRC count.
- Outputs: sensitivity ranking and a power-vs-timing Pareto front.

Scope, so a peer can size it in 30 seconds: aes_cipher_top is 21k-30k placed instances on a 2373 um^2 die depending on the knobs; one run takes 13-19 min on an M3 under Rosetta emulation (native amd64 is faster); OpenROAD version `26Q3-771-g7cfb2105c9` from the pinned image; timing is single-corner STA with OpenRCX parasitics; no signal-integrity or IR-drop analysis, no signoff DRC/LVS.

## Layout

    pipeline.py     the whole pipeline in one readable file: smoke -> sweep -> analyze
    run_all.sh      thin shell wrapper around pipeline.py for CI and shell users
    tcl/            SDC generation and post-route QoR extraction (OpenROAD tcl API)
    sweep/          run matrix generation, docker orchestration, collection
    sweeps/         generated SDC per run (gitignored, mounted read-only into the container)
    data/           one JSON snapshot per run + runs.csv + column dictionary (committed: the evidence)
    docs/           findings, troubleshooting log, report page (GitHub Pages)
    runs/           flow outputs (gitignored)
    analysis/       sensitivity + Pareto analysis, report page build
    tests/          unit tests for the sweep and analysis code (no docker)

## How the Docker Part Works

The flow runs in the pinned image `openroad/orfs:26Q3-215-gcbb78ec28` (recorded in `.env`; amd64-only upstream). Invocation pattern (same idea as ORFS's `util/docker_shell`):

    docker run --rm --platform linux/amd64 -u $(id -u):$(id -g) \
      -e FLOW_HOME=/OpenROAD-flow-scripts/flow -e WORK_HOME=/work \
      -v $REPO/runs:/work -v $REPO/tcl:/tcl:ro -v $REPO/sweeps:/sweeps:ro \
      openroad/orfs:26Q3-215-gcbb78ec28 \
      bash -c "cd /OpenROAD-flow-scripts/flow && \
               make DESIGN_CONFIG=./designs/asap7/aes/config.mk FLOW_VARIANT=<run_id> \
                    LEC_CHECK=0 SDC_FILE=/sweeps/<run_id>/constraint.sdc <knob vars> \
                    finish metadata-generate"

- `WORK_HOME=/work` redirects logs/results/reports onto the host mount, so the container stays disposable (`--rm`) and runs are inspectable afterwards.
- `-u $(id -u):$(id -g)` makes container-written files owned by the host user instead of root.
- `FLOW_VARIANT=<run_id>` namespaces every run's outputs, so parallel runs write to separate directories.
- `LEC_CHECK=0` is load-bearing on emulated hosts: the image's equivalence-check binary dies under Rosetta/QEMU (see `docs/TROUBLESHOOTING.md`).
- Sweep values are plain make command-line variables, which override the design's `config.mk` defaults by normal make precedence. No files inside the image are modified.
- Custom tcl runs inside the flow environment with `make run RUN_SCRIPT=/tcl/qor_report.tcl`, so it sees the same liberty/lef setup as the flow itself.
- Per-run wall-time budget is enforced from the host with a named container and `docker kill` on timeout.

## Dataset

`data/` holds the committed evidence behind every number quoted in this repo: metadata snapshots for the QoR numbers, `data/validation/*.txt` for the wall-time, crash and clamp log lines quoted in the docs. Column-by-column dictionary: [data/README.md](data/README.md).

- `data/validation/` - calibration runs. The gcd smoke test. A stock-SDC vs generated-SDC pair at 380 ps: QoR is identical across 103 of 107 finish/detailedroute metadata keys including the per-iteration route trace (the 4 that differ are cpu/memory/runtime fields), which validates the generator and shows the flow is deterministic for a fixed image. A 300 ps run confirming the SDC drives the flow: worst slack -2.36 -> -91.12 ps.
- `data/run_*.json` - one snapshot per sweep point: knob values, exit status, wall time, and the QoR fields pulled from the flow's `metadata.json` plus the independent `qor_extra.json` cross-check.
- `data/runs.csv` - the same, flattened to one row per run. This is the table the analysis and every plot are computed from.

Raw flow outputs (`runs/`, about 1 GB for this 34-run sweep) are not committed; the dataset is enough to reproduce the analysis without rerunning the flow.

## Reproduce

The analysis alone needs no docker: `./run_all.sh analyze` recomputes every plot and number from the committed `data/runs.csv` (and asserts the tcl cross-check while doing it). The full flow requires docker, python3, tclsh and [uv](https://docs.astral.sh/uv/). `pipeline.py` is the entry point; each stage is one named function in that file:

    ./run_all.sh smoke       # gcd sanity run through the full flow, 2 min 03 s emulated
    ./run_all.sh sweep       # full 34-run sweep, hours; resumable, one JSON per run
    ./run_all.sh analyze     # plots + docs/index.html from data/runs.csv, no docker
    ./run_all.sh             # all of the above

Unit tests (no docker needed):

    uv run --python 3.12 --with pytest,numpy,matplotlib pytest -q

## Background

The author competed in ICCAD 2025 Problem C (timing-driven global placement), which uses the same ASAP7 PDK and the same flow structure; contest code stays closed, so this repo is the open counterpart, aimed at flow automation rather than placement or routing algorithms.

```mermaid
flowchart LR
    RTL[RTL] --> SYN[synthesis<br>yosys] --> FP[floorplan] --> PL[place] --> CTS[clock tree<br>synthesis] --> RT[route] --> GDS[GDS]
    SDC[generated SDC<br>tcl/gen_sdc.tcl] --> SYN
    KNOBS[CORE_UTILIZATION<br>CORE_ASPECT_RATIO<br>PLACE_DENSITY] --> FP
    RT --> QOR[metadata.json +<br>qor_report.tcl] --> CSV[runs.csv] --> AN[sensitivity +<br>Pareto analysis]
```

The synthesis-to-route chain is stock ORFS; this project drives the inputs on the left and consumes the outputs on the right. The SDC enters at synthesis and constrains every later stage (each one re-times the design against it); the knob box enters at floorplan, and PLACE_DENSITY takes effect at the place stage. ICCAD 2025 Problem C worked inside the place stage; this repo automates around the whole flow.

Built with help from an AI coding agent (Claude Code).
