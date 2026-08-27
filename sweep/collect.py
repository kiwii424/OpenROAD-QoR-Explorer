"""Collect QoR from finished runs into data/ snapshots and runs.csv.

Naming note: the short column names written to runs.csv and the key names
inside data/run_*.json are the committed dataset schema and stay as they
are; data/README.md is their dictionary. Code-internal names spell things
out in full.
"""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"

# runs.csv column -> key in the flow's metadata.json
METADATA_COLUMNS = {
    "ws_ps": "finish__timing__setup__ws",
    "tns_ps": "finish__timing__setup__tns",
    "hold_ws_ps": "finish__timing__hold__ws",
    "power_total_w": "finish__power__total",
    "power_internal_w": "finish__power__internal__total",
    "power_switching_w": "finish__power__switching__total",
    "power_leakage_w": "finish__power__leakage__total",
    "area_um2": "finish__design__instance__area",
    "instances": "finish__design__instance__count",
    "wirelength_um": "detailedroute__route__wirelength",
    "drc_errors": "detailedroute__route__drc_errors",
    "grt_ws_ps": "globalroute__timing__setup__ws",
}

# runs.csv column -> key in qor_extra.json (the tcl API cross-check)
QOR_EXTRA_COLUMNS = {
    "xcheck_ws_ps": "ws_setup_ps",
    "xcheck_util_pct": "util_pct",
}


def read_json_or_none(path: Path):
    if path.is_file():
        with open(path) as json_file:
            return json.load(json_file)
    return None


@dataclass(frozen=True)
class FlowResult:
    """Outcome of one flow invocation, as recorded in the snapshot."""
    status: str
    exit_code: int
    wall_seconds: float
    cross_check_exit_code: int | None = None


def build_run_snapshot(run: dict, result: FlowResult, design: str) -> dict:
    """Assemble one run's snapshot from flow outputs. `run` is a matrix entry
    (run_id, kind, knobs). Missing report files (crashed or timed-out runs)
    leave qor fields as None."""
    reports_dir = REPO / "runs" / "reports" / design / run["run_id"]
    metadata = read_json_or_none(reports_dir / "metadata.json")
    qor_extra = read_json_or_none(reports_dir / "qor_extra.json")
    if metadata is not None:
        # per-iteration router keys add noise, drop them
        metadata = {key: value for key, value in metadata.items() if "__iter__" not in key}
    return {
        "run_id": run["run_id"],
        "kind": run["kind"],
        "knobs": run["knobs"],
        "status": result.status,
        "exit_code": result.exit_code,
        "xcheck_exit": result.cross_check_exit_code,
        "wall_s": round(result.wall_seconds, 1),
        "metadata": metadata,
        "qor_extra": qor_extra,
    }


def write_snapshot(snapshot: dict) -> Path:
    DATA.mkdir(exist_ok=True)
    snapshot_path = DATA / f"{snapshot['run_id']}.json"
    temporary_path = snapshot_path.with_suffix(".tmp")
    with open(temporary_path, "w") as snapshot_file:
        json.dump(snapshot, snapshot_file, indent=1)
    os.replace(temporary_path, snapshot_path)  # atomic: no truncated snapshot on interrupt
    return snapshot_path


def build_runs_csv(output_path: Path = DATA / "runs.csv") -> int:
    """Flatten all data/run_*.json into one csv row per run."""
    csv_rows = []
    for snapshot_path in sorted(DATA.glob("run_*.json")):
        try:
            snapshot = read_json_or_none(snapshot_path)
        except json.JSONDecodeError:
            print(f"skipping corrupt snapshot {snapshot_path}")
            continue
        metadata = snapshot.get("metadata") or {}
        qor_extra = snapshot.get("qor_extra") or {}
        csv_row = {
            "run_id": snapshot["run_id"],
            "kind": snapshot["kind"],
            "util": snapshot["knobs"]["CORE_UTILIZATION"],
            "aspect": snapshot["knobs"]["CORE_ASPECT_RATIO"],
            "density": snapshot["knobs"]["PLACE_DENSITY"],
            "period_ps": snapshot["knobs"]["CLK_PERIOD_PS"],
            "status": snapshot["status"],
            "wall_s": snapshot["wall_s"],
        }
        for column, metadata_key in METADATA_COLUMNS.items():
            csv_row[column] = metadata.get(metadata_key)
        for column, qor_extra_key in QOR_EXTRA_COLUMNS.items():
            csv_row[column] = qor_extra.get(qor_extra_key)
        csv_rows.append(csv_row)
    if not csv_rows:
        return 0
    with open(output_path, "w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_rows)
    return len(csv_rows)


if __name__ == "__main__":
    row_count = build_runs_csv()
    print(f"wrote data/runs.csv with {row_count} rows")
