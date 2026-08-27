# Contributing

Solo portfolio project; issues and questions are welcome, large PRs probably not.

## Setup

Requires docker, python3, tclsh and [uv](https://docs.astral.sh/uv/). No install step: the ORFS image is pulled on first run (tag pinned in `.env`), python dependencies resolve from script headers. The analyze stage needs only python3 and uv.

## Commands

    ./run_all.sh smoke                                        # 2 min sanity: gcd through the full flow
    ./run_all.sh sweep                                        # full 34-run sweep, hours, resumable
    ./run_all.sh analyze                                      # plots + report page from data/runs.csv
    uv run --python 3.12 --with pytest,numpy,matplotlib pytest -q    # unit tests, no docker
    uvx ruff check sweep analysis tests pipeline.py           # lint

CI (`.github/workflows/smoke.yml`) runs the same lint, tests, smoke flow and analyze steps on every push.

## Where things live

Read `pipeline.py` first: it is the composition root, one named function per stage in execution order, delegating to the module that owns the work. The stage owners: `tcl/` (scripts the container executes), `sweep/` (matrix, docker orchestration, collection), `analysis/` (plots, report page). `data/` is the committed dataset with its own column dictionary (`data/README.md`); every number in the docs traces back to it. Problems and their fixes go to `docs/TROUBLESHOOTING.md` as they happen.
