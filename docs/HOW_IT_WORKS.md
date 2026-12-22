# How it works

Repo layout, the Docker invocation behind every run, the committed dataset, and the commands for the full flow. Results are in [FINDINGS.md](FINDINGS.md); problems hit along the way are in [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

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

The synthesis-to-route chain is stock ORFS; this project drives the inputs and consumes the outputs. The SDC enters at synthesis and constrains every later stage (each one re-times the design against it); the floorplan knobs enter at floorplan, and PLACE_DENSITY takes effect at the place stage.

## The Docker part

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
- `LEC_CHECK=0` is required on emulated hosts: the image's equivalence-check binary dies under Rosetta/QEMU (see [TROUBLESHOOTING.md](TROUBLESHOOTING.md)).
- Sweep values are plain make command-line variables, which override the design's `config.mk` defaults by normal make precedence. No files inside the image are modified.
- Custom tcl runs inside the flow environment with `make run RUN_SCRIPT=/tcl/qor_report.tcl`, so it sees the same liberty/lef setup as the flow itself.
- Per-run wall-time budget is enforced from the host with a named container and `docker kill` on timeout.

## Dataset

`data/` holds the committed evidence behind every number quoted in this repo: metadata snapshots for the QoR numbers, `data/validation/*.txt` for the wall-time, crash and clamp log lines quoted in the docs. Column-by-column dictionary: [data/README.md](../data/README.md).

- `data/validation/`: calibration runs. The gcd smoke test. A stock-SDC vs generated-SDC pair at 380 ps: QoR is identical across 103 of 107 finish/detailedroute metadata keys including the per-iteration route trace (the 4 that differ are cpu/memory/runtime fields), which validates the generator and shows the flow is deterministic for a fixed image. A 300 ps run confirming the SDC drives the flow: worst slack -2.36 -> -91.12 ps.
- `data/run_*.json`: one snapshot per sweep point: knob values, exit status, wall time, and the QoR fields pulled from the flow's `metadata.json` plus the independent `qor_extra.json` cross-check.
- `data/runs.csv`: the same, flattened to one row per run. This is the table the analysis and every plot are computed from.

Raw flow outputs (`runs/`, about 1 GB for this 34-run sweep) are not committed; the dataset is enough to reproduce the analysis without rerunning the flow.

## Full flow

The analysis alone needs no docker. The full flow requires docker, python3, tclsh and [uv](https://docs.astral.sh/uv/). `pipeline.py` is the entry point; each stage is one named function in that file:

    ./run_all.sh smoke       # gcd sanity run through the full flow, 2 min 03 s emulated
    ./run_all.sh sweep       # full 34-run sweep, hours; resumable, one JSON per run
    ./run_all.sh analyze     # plots + docs/index.html from data/runs.csv, no docker
    ./run_all.sh             # all of the above

Unit tests (no docker needed):

    uv run --python 3.12 --with pytest,numpy,matplotlib pytest -q
