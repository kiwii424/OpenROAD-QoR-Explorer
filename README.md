# OpenROAD QoR Explorer

Parameter sweep and QoR analysis for a full RTL-to-GDS flow on [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) (ORFS). One design (`aes` on the ASAP7 predictive PDK), four flow knobs, 34 runs (1 nominal, 11 one-at-a-time, 22 Latin-hypercube), and an analysis of which knob moves timing, power and routability.

Status: work in progress. The sweep has run; the analysis is not written yet.

## What This Is

- Tcl + Python automation over the stock ORFS flow: no forked flow scripts, every run is plain `make` with command-line variable overrides.
- Swept knobs: `CORE_UTILIZATION`, `CORE_ASPECT_RATIO`, `PLACE_DENSITY`, and clock period (via a generated SDC).
- Collected QoR per run: WNS/TNS, power, cell area, wirelength, DRC count.
- Outputs: sensitivity ranking and a power-vs-timing Pareto front.

## Layout

    tcl/            SDC generation and post-route QoR extraction (OpenROAD tcl API)
    sweep/          run matrix generation, docker orchestration, collection
    sweeps/         generated SDC per run (gitignored, mounted read-only into the container)
    data/           one JSON snapshot per run + runs.csv (committed: the evidence)
    docs/           troubleshooting log; findings and report page planned
    runs/           flow outputs (gitignored)
    analysis/       (planned) sensitivity + Pareto analysis, report page build

## How the Docker Part Works

The flow runs in the pinned image `openroad/orfs:26Q3-215-gcbb78ec28` (recorded in `.env`; amd64-only upstream). Invocation pattern (same idea as ORFS's `util/docker_shell`):

    docker run --rm --platform linux/amd64 -u $(id -u):$(id -g) \
      -e FLOW_HOME=/OpenROAD-flow-scripts/flow -e WORK_HOME=/work \
      -v $REPO/runs:/work -v $REPO/tcl:/tcl:ro -v $REPO/sweeps:/sweeps:ro \
      openroad/orfs:26Q3-215-gcbb78ec28 \
      bash -c "cd /OpenROAD-flow-scripts/flow && make DESIGN_CONFIG=... <vars> finish metadata-generate"

- `WORK_HOME=/work` redirects logs/results/reports onto the host mount, so the container stays disposable (`--rm`) and runs are inspectable afterwards.
- `-u $(id -u):$(id -g)` makes container-written files owned by the host user instead of root.
- `FLOW_VARIANT=<run_id>` namespaces every run's outputs, so parallel runs write to separate directories.
- Sweep values are plain make command-line variables, which override the design's `config.mk` defaults by normal make precedence. No files inside the image are modified.
- Custom tcl runs inside the flow environment with `make run RUN_SCRIPT=/tcl/qor_report.tcl`, so it sees the same liberty/lef setup as the flow itself.
- Per-run wall-time budget is enforced from the host with a named container and `docker kill` on timeout.
- On Apple Silicon the amd64 image runs under Rosetta; see `docs/TROUBLESHOOTING.md` for the emulation problems.

## Dataset

`data/` holds the committed evidence behind every number quoted in this repo: metadata snapshots for the QoR numbers, `data/validation/timing_evidence.txt` for the wall-time and crash lines quoted in the troubleshooting log.

- `data/validation/` - calibration runs. The gcd smoke test. A stock-SDC vs generated-SDC pair at 380 ps: QoR is identical across 103 of 107 finish/detailedroute metadata keys including the per-iteration route trace (the 4 that differ are cpu/memory/runtime fields), which validates the generator and shows the flow is deterministic for a fixed image. A 300 ps run confirming the SDC drives the flow: WNS -2.36 -> -91.12 ps.
- `data/run_*.json` - one snapshot per sweep point: knob values, exit status, wall time, and the QoR fields pulled from the flow's `metadata.json` plus the independent `qor_extra.json` cross-check.
- `data/runs.csv` - the same, flattened to one row per run. This is the table the analysis and every plot are computed from.

Raw flow outputs (`runs/`, about 1 GB for this 34-run sweep) are not committed; the dataset is enough to reproduce the analysis without rerunning the flow.

## Reproduce

Requires docker and python3. Runs the smoke design first, then the sweep:

    ./run_all.sh --smoke     # gcd sanity run, 2 min 03 s under Rosetta on an M3
    ./run_all.sh             # full sweep, hours; resumable, one JSON per run

## Background

The flow structure (synth, floorplan, place, CTS, route) and the ASAP7 PDK are the same ones used in ICCAD 2025 Problem C. That contest code is closed. This repo covers flow automation only; it does not touch placement or routing algorithms.

Parts of this project were built with help from an AI coding agent (Claude Code).
