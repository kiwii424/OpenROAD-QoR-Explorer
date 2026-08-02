# OpenROAD QoR Explorer

Parameter sweep and QoR analysis for a full RTL-to-GDS flow on
[OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts)
(ORFS). One design (`aes` on the ASAP7 predictive PDK), four flow knobs,
~35 runs, and an analysis of which knob actually moves timing, power and
routability.

Status: work in progress. Sweep results and findings land in
`doc/FINDINGS.md` and the report page.

## What this is

- Tcl + Python automation over the stock ORFS flow: no forked flow scripts,
  every run is plain `make` with command-line variable overrides.
- Swept knobs: `CORE_UTILIZATION`, `CORE_ASPECT_RATIO`, `PLACE_DENSITY`,
  and clock period (via a generated SDC).
- Collected QoR per run: WNS/TNS, power, cell area, wirelength, DRC count.
- Outputs: sensitivity ranking, power-vs-timing Pareto front, findings with
  the exact numbers behind them.

## Layout

    tcl/            SDC generation and post-route QoR extraction (OpenROAD tcl API)
    sweep/          run matrix generation, docker orchestration, collection
    analysis/       sensitivity + Pareto analysis, report page build
    data/           one JSON snapshot per run + runs.csv (committed: the evidence)
    doc/            findings, troubleshooting log, report page
    runs/           flow outputs (gitignored, multi-GB)

## How the docker part works

The flow runs in the pinned image `openroad/orfs:26Q3-215-gcbb78ec28`
(recorded in `.env`; amd64-only upstream). Invocation pattern, same idea as
ORFS's own `util/docker_shell`:

    docker run --rm --platform linux/amd64 -u $(id -u):$(id -g) \
      -e FLOW_HOME=/OpenROAD-flow-scripts/flow -e WORK_HOME=/work \
      -v $REPO/runs:/work -v $REPO/tcl:/tcl:ro -v $REPO/sweeps:/sweeps:ro \
      openroad/orfs:26Q3-215-gcbb78ec28 \
      bash -c "cd /OpenROAD-flow-scripts/flow && make DESIGN_CONFIG=... <vars> finish metadata-generate"

Points that matter:

- `WORK_HOME=/work` redirects logs/results/reports onto the host mount, so
  the container stays disposable (`--rm`) and runs are inspectable afterwards.
- `-u $(id -u):$(id -g)` keeps host file ownership sane.
- `FLOW_VARIANT=<run_id>` namespaces every run's outputs; parallel runs never
  collide.
- Sweep values are plain make command-line variables, which override the
  design's `config.mk` defaults by normal make precedence. No files inside
  the image are modified.
- Custom tcl runs inside the flow environment with
  `make run RUN_SCRIPT=/tcl/qor_report.tcl`, so it sees the same liberty/lef
  setup as the flow itself.
- Per-run wall-time budget is enforced from the host with a named container
  and `docker kill` on timeout.
- On Apple Silicon the amd64 image runs under Rosetta; see
  `doc/TROUBLESHOOTING.md` for the emulation pitfalls that shaped this setup.

## Dataset

`data/` is the committed evidence for every number quoted in this repo.

- `data/validation/` - metadata snapshots of the calibration runs: the gcd
  smoke test, the stock-SDC vs generated-SDC pair at 380 ps (bit-identical
  QoR, which both validates the generator and shows the flow is
  deterministic for a fixed image), and a 300 ps run confirming the SDC
  actually drives the flow (WNS -2.36 -> -91.12 ps).
- `data/run_*.json` - one snapshot per sweep point: knob values, exit
  status, wall time, and the QoR fields pulled from the flow's
  `metadata.json` plus the independent `qor_extra.json` cross-check.
- `data/runs.csv` - the same, flattened to one row per run. This is the
  table the analysis and every plot are computed from.

Raw flow outputs (`runs/`, several hundred MB per sweep) are not committed;
the dataset is enough to reproduce the analysis without rerunning the flow.

## Reproduce

Requires docker and python3. Runs the smoke design first, then the sweep:

    ./run_all.sh --smoke     # gcd sanity run, ~2 min emulated / faster native
    ./run_all.sh             # full sweep, hours; resumable, one JSON per run

## Background

The flow structure (synth, floorplan, place, CTS, route) and the ASAP7 PDK
are the same ones used in ICCAD 2025 Problem C. That contest code is closed;
this repo is the open, reproducible counterpart focused on flow automation
rather than placement/routing algorithms.
