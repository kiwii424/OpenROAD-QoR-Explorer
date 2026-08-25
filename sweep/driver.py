"""Sweep driver: build the run matrix, execute runs in parallel, collect.

The matrix is derived from sweep_config.py + seed. A killed sweep resumes by
rerunning driver.py: runs with a completed data/run_*.json snapshot are
skipped, and every existing snapshot is validated against the freshly built
matrix so a config edit cannot silently misalign run ids.

usage:
  python3 sweep/driver.py --dry-run     # print the matrix, run nothing
  python3 sweep/driver.py --limit 2     # pilot: first N missing runs
  python3 sweep/driver.py --workers 2   # full sweep
"""

import argparse
import random
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect
import orfs_docker
from sweep_config import CONFIG

REPO = Path(__file__).resolve().parent.parent
KNOB_ORDER = ["CORE_UTILIZATION", "CORE_ASPECT_RATIO", "PLACE_DENSITY", "CLK_PERIOD_PS"]
FLOW_TARGETS = [["finish", "metadata-generate"]]
# RUN_SCRIPT is a make variable, "run" the target
XCHECK_TARGETS = [["run", "RUN_SCRIPT=/tcl/qor_report.tcl"]]
XCHECK_TIMEOUT_S = 900


def _round_knob(name: str, value: float):
    if name == "CORE_UTILIZATION":
        return round(value)
    if name == "CLK_PERIOD_PS":
        return int(round(value / 5.0) * 5)
    return round(value, 2)


def build_matrix() -> list[dict]:
    runs = []
    nominal = CONFIG["nominal"]
    runs.append({"kind": "nominal", "knobs": dict(nominal)})

    for knob, levels in CONFIG["oat"].items():
        for level in levels:
            knobs = dict(nominal)
            knobs[knob] = level
            runs.append({"kind": f"oat:{knob}", "knobs": knobs})

    # latin hypercube: stratify each dim into n bins, permute independently.
    # rng.shuffle is only guaranteed stable on one python version; the
    # snapshot validation below catches any cross-version drift instead of
    # letting it corrupt the dataset.
    rng = random.Random(CONFIG["seed"])
    n = CONFIG["lhs"]["n"]
    ranges = CONFIG["lhs"]["ranges"]
    columns = {}
    for knob in KNOB_ORDER:
        lo, hi = ranges[knob]
        points = [lo + (hi - lo) * (i + rng.random()) / n for i in range(n)]
        rng.shuffle(points)
        columns[knob] = points
    for i in range(n):
        knobs = {k: _round_knob(k, columns[k][i]) for k in KNOB_ORDER}
        runs.append({"kind": "lhs", "knobs": knobs})

    for i, run in enumerate(runs):
        run["run_id"] = f"run_{i:03d}"
    return runs


def validate_snapshots(matrix: list[dict]) -> None:
    """Abort if any existing snapshot disagrees with the current matrix."""
    for run in matrix:
        snap = collect.read_json(REPO / "data" / f"{run['run_id']}.json")
        if snap is None:
            continue
        if snap["kind"] != run["kind"] or snap["knobs"] != run["knobs"]:
            sys.exit(
                f"{run['run_id']}: existing snapshot does not match the matrix\n"
                f"  snapshot: {snap['kind']} {snap['knobs']}\n"
                f"  matrix:   {run['kind']} {run['knobs']}\n"
                "sweep_config.py changed after runs were collected; revert it "
                "or move data/ aside before rerunning"
            )


def is_done(run: dict) -> bool:
    snap = collect.read_json(REPO / "data" / f"{run['run_id']}.json")
    return snap is not None and snap["status"] == "completed"


def generate_sdc(run_id: str, period_ps: int) -> None:
    sdc_dir = REPO / "sweeps" / run_id
    sdc_dir.mkdir(parents=True, exist_ok=True)
    gen = subprocess.run(
        ["tclsh", str(REPO / "tcl" / "gen_sdc.tcl"),
         "-period_ps", str(period_ps),
         "-out", str(sdc_dir / "constraint.sdc")],
        capture_output=True, text=True, check=False,
    )
    if gen.returncode != 0:
        raise RuntimeError(f"gen_sdc failed: {gen.stderr.strip() or gen.stdout.strip()}")


def flow_spec(run: dict) -> orfs_docker.FlowRun:
    run_id, knobs = run["run_id"], run["knobs"]
    return orfs_docker.FlowRun(
        design=CONFIG["design"],
        variant=run_id,
        make_vars={
            "CORE_UTILIZATION": knobs["CORE_UTILIZATION"],
            "CORE_ASPECT_RATIO": knobs["CORE_ASPECT_RATIO"],
            "PLACE_DENSITY": knobs["PLACE_DENSITY"],
            "SDC_FILE": f"/sweeps/{run_id}/constraint.sdc",
            "NUM_CORES": CONFIG["num_cores"],
        },
        log_path=REPO / "runs" / f"{run_id}.log",
    )


def classify_exit(code: int) -> str:
    if code == 0:
        return "completed"
    if code == orfs_docker.TIMEOUT_EXIT_CODE:
        return "timeout"
    return "crash"


def remove_bulk_outputs(design: str, run_id: str) -> None:
    # results/ (odb, gds, ~270 MB per run) is the bulk; logs and reports stay
    for sub in ("results", "objects"):
        shutil.rmtree(REPO / "runs" / sub / design / run_id, ignore_errors=True)


def execute(run: dict) -> str:
    run_id = run["run_id"]
    if free_gb() < CONFIG["min_free_gb"]:
        return f"{run_id} skipped: below {CONFIG['min_free_gb']} GB free disk"

    generate_sdc(run_id, run["knobs"]["CLK_PERIOD_PS"])
    spec = flow_spec(run)
    code, wall = orfs_docker.run_flow(spec, FLOW_TARGETS, CONFIG["timeout_s"])
    status = classify_exit(code)

    # cross-check in a second container so its failure cannot flip a good
    # flow run to crash
    xcheck_exit = None
    if status == "completed":
        xcheck_exit, xcheck_wall = orfs_docker.run_flow(
            spec, XCHECK_TARGETS, XCHECK_TIMEOUT_S, container_suffix="_x")
        wall += xcheck_wall

    result = collect.FlowResult(status, code, wall, xcheck_exit)
    snap = collect.snapshot(run, result, spec.design)
    collect.write_snapshot(snap)
    remove_bulk_outputs(spec.design, run_id)

    ws = (snap["metadata"] or {}).get("finish__timing__setup__ws")
    return f"{run_id} {status} wall={wall:.0f}s ws={ws}"


def free_gb() -> float:
    return shutil.disk_usage(REPO).free / 2**30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="run at most N missing runs")
    ap.add_argument("--workers", type=int, default=CONFIG["workers"])
    args = ap.parse_args()

    matrix = build_matrix()
    validate_snapshots(matrix)
    pending = [r for r in matrix if not is_done(r)]
    print(f"matrix {len(matrix)} runs, {len(matrix) - len(pending)} done, {len(pending)} pending")

    if args.dry_run:
        pending_ids = {r["run_id"] for r in pending}
        print("[x] = done, [ ] = pending")
        for r in matrix:
            mark = " " if r["run_id"] in pending_ids else "x"
            print(f"[{mark}] {r['run_id']} {r['kind']:22s} {r['knobs']}")
        return

    if args.limit:
        pending = pending[: args.limit]

    failures = 0
    pool = ThreadPoolExecutor(max_workers=args.workers)
    try:
        futures = {pool.submit(execute, run): run["run_id"] for run in pending}
        for fut in as_completed(futures):
            try:
                print(fut.result(), flush=True)
            except Exception as e:  # broad on purpose: one bad run must not kill the sweep
                failures += 1
                print(f"{futures[fut]} driver error: {e}", flush=True)
        pool.shutdown(wait=True)
    except KeyboardInterrupt:
        print("interrupted, cancelling queued runs", flush=True)
        pool.shutdown(wait=False, cancel_futures=True)
        raise

    n = collect.build_csv()
    print(f"runs.csv: {n} rows, driver errors: {failures}")


if __name__ == "__main__":
    main()
