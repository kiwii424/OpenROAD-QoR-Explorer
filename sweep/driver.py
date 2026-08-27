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
FLOW_TARGET_GROUPS = [["finish", "metadata-generate"]]
# RUN_SCRIPT is a make variable, "run" the target
CROSS_CHECK_TARGET_GROUPS = [["run", "RUN_SCRIPT=/tcl/qor_report.tcl"]]
CROSS_CHECK_TIMEOUT_SECONDS = 900


def _round_knob_value(knob_name: str, raw_value: float):
    if knob_name == "CORE_UTILIZATION":
        return round(raw_value)
    if knob_name == "CLK_PERIOD_PS":
        # 5 ps steps keep generated SDC values tidy without losing sweep resolution
        return int(round(raw_value / 5.0) * 5)
    return round(raw_value, 2)


def build_run_matrix() -> list[dict]:
    matrix = []
    nominal_knobs = CONFIG["nominal"]
    matrix.append({"kind": "nominal", "knobs": dict(nominal_knobs)})

    for knob_name, levels in CONFIG["one_at_a_time_levels"].items():
        for level in levels:
            knobs = dict(nominal_knobs)
            knobs[knob_name] = level
            matrix.append({"kind": f"oat:{knob_name}", "knobs": knobs})

    # latin hypercube: stratify each dimension into point_count bins, permute
    # independently. rng.shuffle is only guaranteed stable on one python
    # version; validate_snapshots_against_matrix catches any cross-version
    # drift instead of letting it corrupt the dataset.
    random_generator = random.Random(CONFIG["seed"])
    point_count = CONFIG["latin_hypercube"]["point_count"]
    knob_ranges = CONFIG["latin_hypercube"]["ranges"]
    lhs_columns = {}
    for knob_name in KNOB_ORDER:
        range_low, range_high = knob_ranges[knob_name]
        stratified_points = [
            range_low + (range_high - range_low) * (bin_index + random_generator.random()) / point_count
            for bin_index in range(point_count)
        ]
        random_generator.shuffle(stratified_points)
        lhs_columns[knob_name] = stratified_points
    for point_index in range(point_count):
        knobs = {knob_name: _round_knob_value(knob_name, lhs_columns[knob_name][point_index])
                 for knob_name in KNOB_ORDER}
        matrix.append({"kind": "lhs", "knobs": knobs})

    for run_index, run in enumerate(matrix):
        run["run_id"] = f"run_{run_index:03d}"
    return matrix


def validate_snapshots_against_matrix(matrix: list[dict]) -> None:
    """Abort if any existing snapshot disagrees with the current matrix."""
    for run in matrix:
        snapshot = collect.read_json_or_none(REPO / "data" / f"{run['run_id']}.json")
        if snapshot is None:
            continue
        if snapshot["kind"] != run["kind"] or snapshot["knobs"] != run["knobs"]:
            sys.exit(
                f"{run['run_id']}: existing snapshot does not match the matrix\n"
                f"  snapshot: {snapshot['kind']} {snapshot['knobs']}\n"
                f"  matrix:   {run['kind']} {run['knobs']}\n"
                "sweep_config.py changed after runs were collected; revert it "
                "or move data/ aside before rerunning"
            )


def run_is_completed(run: dict) -> bool:
    snapshot = collect.read_json_or_none(REPO / "data" / f"{run['run_id']}.json")
    return snapshot is not None and snapshot["status"] == "completed"


def generate_sdc_file(run_id: str, clock_period_ps: int) -> None:
    sdc_directory = REPO / "sweeps" / run_id
    sdc_directory.mkdir(parents=True, exist_ok=True)
    sdc_generation = subprocess.run(
        ["tclsh", str(REPO / "tcl" / "gen_sdc.tcl"),
         "-period_ps", str(clock_period_ps),
         "-out", str(sdc_directory / "constraint.sdc")],
        capture_output=True, text=True, check=False,
    )
    if sdc_generation.returncode != 0:
        error_text = sdc_generation.stderr.strip() or sdc_generation.stdout.strip()
        raise RuntimeError(f"gen_sdc.tcl failed: {error_text}")


def build_flow_spec(run: dict) -> orfs_docker.FlowRun:
    run_id, knobs = run["run_id"], run["knobs"]
    return orfs_docker.FlowRun(
        design=CONFIG["design"],
        variant=run_id,
        make_variables={
            "CORE_UTILIZATION": knobs["CORE_UTILIZATION"],
            "CORE_ASPECT_RATIO": knobs["CORE_ASPECT_RATIO"],
            "PLACE_DENSITY": knobs["PLACE_DENSITY"],
            "SDC_FILE": f"/sweeps/{run_id}/constraint.sdc",
            "NUM_CORES": CONFIG["threads_per_run"],
        },
        log_path=REPO / "runs" / f"{run_id}.log",
    )


def classify_exit_code(exit_code: int) -> str:
    if exit_code == 0:
        return "completed"
    if exit_code == orfs_docker.TIMEOUT_EXIT_CODE:
        return "timeout"
    return "crash"


def delete_bulk_flow_outputs(design: str, run_id: str) -> None:
    # results/ (odb, gds, ~270 MB per run) is the bulk; logs and reports stay
    for output_kind in ("results", "objects"):
        shutil.rmtree(REPO / "runs" / output_kind / design / run_id, ignore_errors=True)


def execute_run(run: dict) -> str:
    run_id = run["run_id"]
    if free_disk_gb() < CONFIG["minimum_free_disk_gb"]:
        return (f"{run_id} skipped: {free_disk_gb():.1f} GB free disk is below "
                f"the {CONFIG['minimum_free_disk_gb']} GB minimum")

    generate_sdc_file(run_id, run["knobs"]["CLK_PERIOD_PS"])
    flow_spec = build_flow_spec(run)
    flow_exit_code, wall_seconds = orfs_docker.run_flow_in_container(
        flow_spec, FLOW_TARGET_GROUPS, CONFIG["flow_timeout_seconds"])
    status = classify_exit_code(flow_exit_code)

    # cross-check in a second container so its failure cannot flip a good
    # flow run to crash
    cross_check_exit_code = None
    if status == "completed":
        cross_check_exit_code, cross_check_wall_seconds = orfs_docker.run_flow_in_container(
            flow_spec, CROSS_CHECK_TARGET_GROUPS, CROSS_CHECK_TIMEOUT_SECONDS,
            container_suffix="_x")
        wall_seconds += cross_check_wall_seconds

    flow_result = collect.FlowResult(status, flow_exit_code, wall_seconds,
                                     cross_check_exit_code)
    run_snapshot = collect.build_run_snapshot(run, flow_result, flow_spec.design)
    collect.write_snapshot(run_snapshot)
    delete_bulk_flow_outputs(flow_spec.design, run_id)

    worst_slack_ps = (run_snapshot["metadata"] or {}).get("finish__timing__setup__ws")
    return (f"{run_id} {status} wall_seconds={wall_seconds:.0f} "
            f"worst_slack_ps={worst_slack_ps}")


def free_disk_gb() -> float:
    return shutil.disk_usage(REPO).free / 2**30


def run_sweep(workers: int | None = None, limit: int = 0, dry_run: bool = False) -> int:
    """Run every pending run in the matrix. Returns the driver error count."""
    matrix = build_run_matrix()
    validate_snapshots_against_matrix(matrix)
    pending_runs = [run for run in matrix if not run_is_completed(run)]
    print(f"run matrix: {len(matrix)} total, {len(matrix) - len(pending_runs)} completed, "
          f"{len(pending_runs)} pending")

    if dry_run:
        pending_run_ids = {run["run_id"] for run in pending_runs}
        for run in matrix:
            state = "pending" if run["run_id"] in pending_run_ids else "done"
            print(f"[{state:7s}] {run['run_id']} {run['kind']:22s} {run['knobs']}")
        return 0

    if limit:
        pending_runs = pending_runs[:limit]

    driver_error_count = 0
    worker_pool = ThreadPoolExecutor(max_workers=workers or CONFIG["parallel_workers"])
    try:
        future_to_run_id = {worker_pool.submit(execute_run, run): run["run_id"]
                            for run in pending_runs}
        for completed_future in as_completed(future_to_run_id):
            try:
                print(completed_future.result(), flush=True)
            except Exception as error:  # broad on purpose: one bad run must not kill the sweep
                driver_error_count += 1
                print(f"{future_to_run_id[completed_future]} driver error: {error}",
                      flush=True)
        worker_pool.shutdown(wait=True)
    except KeyboardInterrupt:
        print("interrupted, cancelling queued runs", flush=True)
        worker_pool.shutdown(wait=False, cancel_futures=True)
        raise

    row_count = collect.build_runs_csv()
    print(f"wrote data/runs.csv with {row_count} rows; driver errors: {driver_error_count}")
    return driver_error_count


def main():
    argument_parser = argparse.ArgumentParser()
    argument_parser.add_argument("--dry-run", action="store_true")
    argument_parser.add_argument("--limit", type=int, default=0,
                                 help="run at most N missing runs")
    argument_parser.add_argument("--workers", type=int,
                                 default=CONFIG["parallel_workers"])
    arguments = argument_parser.parse_args()
    run_sweep(workers=arguments.workers, limit=arguments.limit,
              dry_run=arguments.dry_run)


if __name__ == "__main__":
    main()
