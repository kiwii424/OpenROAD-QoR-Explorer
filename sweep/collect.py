"""Collect QoR from finished runs into data/ snapshots and runs.csv."""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"

# columns pulled from metadata.json into runs.csv
METADATA_COLS = {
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

# columns pulled from qor_extra.json (the tcl API cross-check)
QOR_EXTRA_COLS = {
    "xcheck_ws_ps": "ws_setup_ps",
    "xcheck_util_pct": "util_pct",
}


def read_json(path: Path):
    if path.is_file():
        with open(path) as f:
            return json.load(f)
    return None


@dataclass(frozen=True)
class FlowResult:
    """Outcome of one flow invocation, as recorded in the snapshot."""
    status: str
    exit_code: int
    wall_s: float
    xcheck_exit: int | None = None


def snapshot(run: dict, result: FlowResult, design: str) -> dict:
    """Assemble one run's snapshot from flow outputs. `run` is a matrix entry
    (run_id, kind, knobs). Missing report files (crashed or timed-out runs)
    leave qor fields as None."""
    reports = REPO / "runs" / "reports" / design / run["run_id"]
    metadata = read_json(reports / "metadata.json")
    qor_extra = read_json(reports / "qor_extra.json")
    if metadata is not None:
        # per-iteration router keys add noise, drop them
        metadata = {k: v for k, v in metadata.items() if "__iter__" not in k}
    return {
        "run_id": run["run_id"],
        "kind": run["kind"],
        "knobs": run["knobs"],
        "status": result.status,
        "exit_code": result.exit_code,
        "xcheck_exit": result.xcheck_exit,
        "wall_s": round(result.wall_s, 1),
        "metadata": metadata,
        "qor_extra": qor_extra,
    }


def write_snapshot(snap: dict) -> Path:
    DATA.mkdir(exist_ok=True)
    out = DATA / f"{snap['run_id']}.json"
    tmp = out.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(snap, f, indent=1)
    os.replace(tmp, out)  # atomic: no truncated snapshot on interrupt
    return out


def build_csv(out_path: Path = DATA / "runs.csv") -> int:
    """Flatten all data/run_*.json into one csv row per run."""
    rows = []
    for path in sorted(DATA.glob("run_*.json")):
        try:
            snap = read_json(path)
        except json.JSONDecodeError:
            print(f"skip corrupt {path}")
            continue
        md = snap.get("metadata") or {}
        extra = snap.get("qor_extra") or {}
        row = {
            "run_id": snap["run_id"],
            "kind": snap["kind"],
            "util": snap["knobs"]["CORE_UTILIZATION"],
            "aspect": snap["knobs"]["CORE_ASPECT_RATIO"],
            "density": snap["knobs"]["PLACE_DENSITY"],
            "period_ps": snap["knobs"]["CLK_PERIOD_PS"],
            "status": snap["status"],
            "wall_s": snap["wall_s"],
        }
        for col, key in METADATA_COLS.items():
            row[col] = md.get(key)
        for col, key in QOR_EXTRA_COLS.items():
            row[col] = extra.get(key)
        rows.append(row)
    if not rows:
        return 0
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    n = build_csv()
    print(f"runs.csv: {n} rows")
