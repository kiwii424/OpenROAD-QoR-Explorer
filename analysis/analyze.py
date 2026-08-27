# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "matplotlib"]
# ///
"""Sweep analysis: sensitivity ranking, Pareto front, OAT trends.

Reads data/runs.csv, writes docs/img/*.svg and analysis/summary.json.
Also verifies the tcl cross-check against the flow's own metrics.
Run with: uv run analysis/analyze.py  (or python3 with numpy+matplotlib)
"""

import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

plt.switch_backend("agg")

REPO = Path(__file__).resolve().parent.parent
IMAGE_DIR = REPO / "docs" / "img"

# palette: validated defaults from the dataviz reference, light surface
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
SURFACE = "#fcfcfb"
BLUE = "#2a78d6"
ORANGE = "#eb6834"

PARETO_LABEL_STRIDE = 3
CROSS_CHECK_TOLERANCE_PS = 0.01

KNOB_COLUMNS = ["period_ps", "util", "density", "aspect"]
KNOB_LABELS = {"period_ps": "clock period (ps)", "util": "CORE_UTILIZATION",
               "density": "PLACE_DENSITY", "aspect": "CORE_ASPECT_RATIO"}
METRIC_COLUMNS = ["ws_ps", "power_total_w", "area_um2", "wirelength_um"]
METRIC_LABELS = {"ws_ps": "worst setup slack", "power_total_w": "total power",
                 "area_um2": "cell area", "wirelength_um": "wirelength"}
NUMERIC_COLUMNS = ("util", "aspect", "density", "period_ps", "ws_ps", "tns_ps",
                   "power_total_w", "area_um2", "instances", "wirelength_um",
                   "drc_errors", "hold_ws_ps", "wall_s", "xcheck_ws_ps")


def load_run_rows() -> list[dict]:
    with open(REPO / "data" / "runs.csv") as csv_file:
        run_rows = list(csv.DictReader(csv_file))
    for run_row in run_rows:
        for column in NUMERIC_COLUMNS:
            run_row[column] = float(run_row[column])
        # achievable-clock estimate from this run's own timing margin; the
        # slack is signed, so met runs extrapolate to a faster clock
        run_row["effective_period_ps"] = run_row["period_ps"] - run_row["ws_ps"]
        run_row["power_mw"] = run_row["power_total_w"] * 1000
    return run_rows


def average_tie_ranks(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="stable")
    ranks = np.empty(len(values))
    group_start = 0
    while group_start < len(values):
        group_end = group_start
        while (group_end + 1 < len(values)
               and values[order[group_end + 1]] == values[order[group_start]]):
            group_end += 1
        ranks[order[group_start:group_end + 1]] = (group_start + group_end) / 2 + 1
        group_start = group_end + 1
    return ranks


def spearman_correlation(x_values: np.ndarray, y_values: np.ndarray) -> float:
    x_ranks = average_tie_ranks(x_values)
    y_ranks = average_tie_ranks(y_values)
    return float(np.corrcoef(x_ranks, y_ranks)[0, 1])


def compute_sensitivity(run_rows: list[dict]) -> dict:
    """Spearman rho per knob/metric, with standardized OLS as a cross-check."""
    result = {"spearman": {}, "ols_std": {}}
    knob_matrix = np.array([[run_row[knob] for knob in KNOB_COLUMNS]
                            for run_row in run_rows])
    standardized_knobs = (knob_matrix - knob_matrix.mean(axis=0)) / knob_matrix.std(axis=0)
    for metric in METRIC_COLUMNS:
        metric_values = np.array([run_row[metric] for run_row in run_rows])
        result["spearman"][metric] = {
            knob: round(spearman_correlation(knob_matrix[:, knob_index], metric_values), 3)
            for knob_index, knob in enumerate(KNOB_COLUMNS)
        }
        standardized_metric = (metric_values - metric_values.mean()) / metric_values.std()
        ols_coefficients, *_ = np.linalg.lstsq(standardized_knobs, standardized_metric,
                                               rcond=None)
        result["ols_std"][metric] = {
            knob: round(float(coefficient), 3)
            for knob, coefficient in zip(KNOB_COLUMNS, ols_coefficients, strict=True)
        }
    return result


def compute_pareto_front(run_rows: list[dict]) -> list[dict]:
    """Non-dominated set: minimize effective period and power together."""
    sorted_runs = sorted(run_rows, key=lambda run_row: (run_row["effective_period_ps"],
                                                        run_row["power_mw"]))
    pareto_runs, best_power_mw = [], float("inf")
    for run_row in sorted_runs:
        if run_row["power_mw"] < best_power_mw:
            pareto_runs.append(run_row)
            best_power_mw = run_row["power_mw"]
    return pareto_runs


def find_pareto_ties(run_rows: list[dict], pareto_runs: list[dict]) -> list[str]:
    """Runs excluded from the front only because another run has identical
    (effective period, power) - the strict-dominance sort keeps one of each."""
    front_points = {(run_row["effective_period_ps"], run_row["power_mw"])
                    for run_row in pareto_runs}
    return [run_row["run_id"] for run_row in run_rows
            if run_row not in pareto_runs
            and (run_row["effective_period_ps"], run_row["power_mw"]) in front_points]


def verify_cross_check(run_rows: list[dict]) -> float:
    """The tcl-API worst slack must match the flow's own metric on every run."""
    deltas = [abs(run_row["ws_ps"] - run_row["xcheck_ws_ps"]) for run_row in run_rows]
    worst_delta_ps = max(deltas)
    if worst_delta_ps >= CROSS_CHECK_TOLERANCE_PS:
        raise AssertionError(
            f"cross-check mismatch: worst |ws_ps - xcheck_ws_ps| = {worst_delta_ps} ps "
            f"(tolerance {CROSS_CHECK_TOLERANCE_PS} ps)")
    return worst_delta_ps


def style_axes(axes):
    axes.set_facecolor(SURFACE)
    axes.grid(True, color=GRID, linewidth=0.6)
    axes.tick_params(colors=INK_SECONDARY, labelsize=8)
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(MUTED)


def plot_pareto(run_rows, pareto_runs):
    figure, axes = plt.subplots(figsize=(7, 4.4), dpi=150)
    figure.patch.set_facecolor(SURFACE)
    style_axes(axes)
    dominated_runs = [run_row for run_row in run_rows if run_row not in pareto_runs]
    axes.scatter([run_row["effective_period_ps"] for run_row in dominated_runs],
                 [run_row["power_mw"] for run_row in dominated_runs],
                 s=26, color=MUTED, alpha=0.7, label="dominated", zorder=2)
    axes.plot([run_row["effective_period_ps"] for run_row in pareto_runs],
              [run_row["power_mw"] for run_row in pareto_runs],
              "-o", color=BLUE, markersize=5, linewidth=1.6, label="Pareto front", zorder=3)
    nominal_run = next(run_row for run_row in run_rows if run_row["kind"] == "nominal")
    axes.scatter([nominal_run["effective_period_ps"]], [nominal_run["power_mw"]],
                 marker="D", s=60, facecolor=ORANGE, edgecolor=SURFACE, linewidth=1.2,
                 label="ORFS default", zorder=4)
    labeled_periods = set()
    for run_row in pareto_runs[::PARETO_LABEL_STRIDE]:
        if run_row["period_ps"] in labeled_periods:
            continue
        labeled_periods.add(run_row["period_ps"])
        axes.annotate(f"{run_row['period_ps']:.0f}ps",
                      (run_row["effective_period_ps"], run_row["power_mw"]),
                      textcoords="offset points", xytext=(6, 6),
                      fontsize=7, color=INK_SECONDARY)
    axes.set_xlabel("effective period = requested period - worst slack (ps)",
                    color=INK, fontsize=9)
    axes.set_ylabel("total power (mW), measured at each run's requested clock",
                    color=INK, fontsize=9)
    axes.set_title("aes / ASAP7: power vs achievable clock, 34 flow configurations",
                   color=INK, fontsize=10, loc="left")
    axes.legend(frameon=False, fontsize=8, labelcolor=INK_SECONDARY)
    figure.tight_layout()
    figure.savefig(IMAGE_DIR / "pareto.svg", facecolor=SURFACE)
    plt.close(figure)


def plot_sensitivity(sensitivity_result):
    figure, axes_row = plt.subplots(1, len(METRIC_COLUMNS), figsize=(9.5, 2.9),
                                    dpi=150, sharey=True)
    figure.patch.set_facecolor(SURFACE)
    for axes, metric in zip(axes_row, METRIC_COLUMNS, strict=True):
        style_axes(axes)
        correlation_magnitudes = [abs(sensitivity_result["spearman"][metric][knob])
                                  for knob in KNOB_COLUMNS]
        axes.barh(range(len(KNOB_COLUMNS)), correlation_magnitudes, height=0.55, color=BLUE)
        axes.set_yticks(range(len(KNOB_COLUMNS)),
                        [KNOB_LABELS[knob] for knob in KNOB_COLUMNS],
                        fontsize=8, color=INK)
        axes.invert_yaxis()
        axes.set_xlim(0, 1.0)
        axes.set_title(METRIC_LABELS[metric], fontsize=9, color=INK, loc="left")
        for bar_index, magnitude in enumerate(correlation_magnitudes):
            axes.text(magnitude + 0.02, bar_index, f"{magnitude:.2f}",
                      va="center", fontsize=7, color=INK_SECONDARY)
    figure.suptitle("knob influence: |Spearman rho| against each QoR metric, 34 runs",
                    fontsize=10, color=INK, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.93))
    figure.savefig(IMAGE_DIR / "sensitivity.svg", facecolor=SURFACE)
    plt.close(figure)


def plot_oat_trends(run_rows):
    oat_groups = [("CLK_PERIOD_PS", "period_ps"), ("CORE_UTILIZATION", "util"),
                  ("PLACE_DENSITY", "density"), ("CORE_ASPECT_RATIO", "aspect")]
    panel_rows = [("ws_ps", "worst setup slack (ps)"), ("power_mw", "total power (mW)")]
    figure, axes_grid = plt.subplots(2, 4, figsize=(9.5, 4.6), dpi=150)
    figure.patch.set_facecolor(SURFACE)
    for panel_row_index, (metric, y_label) in enumerate(panel_rows):
        for panel_column_index, (group_name, knob_column) in enumerate(oat_groups):
            axes = axes_grid[panel_row_index][panel_column_index]
            style_axes(axes)
            group_runs = sorted(
                (run_row for run_row in run_rows
                 if run_row["kind"] in ("nominal", f"oat:{group_name}")),
                key=lambda run_row: run_row[knob_column])
            axes.plot([run_row[knob_column] for run_row in group_runs],
                      [run_row[metric] for run_row in group_runs],
                      "-o", color=BLUE, markersize=4, linewidth=1.4)
            nominal_run = next(run_row for run_row in group_runs
                               if run_row["kind"] == "nominal")
            axes.scatter([nominal_run[knob_column]], [nominal_run[metric]],
                         marker="D", s=42, facecolor=ORANGE, edgecolor=SURFACE,
                         linewidth=1, zorder=4)
            if metric == "ws_ps":
                axes.axhline(0, color=MUTED, linewidth=0.8, linestyle="--")
            if panel_row_index == 0:
                axes.set_title(KNOB_LABELS[knob_column], fontsize=9, color=INK)
            if panel_column_index == 0:
                axes.set_ylabel(y_label, fontsize=9, color=INK)
    figure.suptitle("one-at-a-time sweeps around the ORFS default (orange diamond)",
                    fontsize=10, color=INK, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.94))
    figure.savefig(IMAGE_DIR / "oat_trends.svg", facecolor=SURFACE)
    plt.close(figure)


def main():
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    run_rows = load_run_rows()
    sensitivity_all_runs = compute_sensitivity(run_rows)
    # robustness check on the space-filling subset only: the pooled sample
    # mixes OAT points (clustered at nominal) with LHS points
    lhs_rows = [run_row for run_row in run_rows if run_row["kind"] == "lhs"]
    sensitivity_lhs_only = compute_sensitivity(lhs_rows)
    pareto_runs = compute_pareto_front(run_rows)
    pareto_tied_run_ids = find_pareto_ties(run_rows, pareto_runs)
    cross_check_worst_delta_ps = verify_cross_check(run_rows)

    plot_pareto(run_rows, pareto_runs)
    plot_sensitivity(sensitivity_all_runs)
    plot_oat_trends(run_rows)

    summary = {
        "n_runs": len(run_rows),
        "n_completed": sum(1 for run_row in run_rows if run_row["status"] == "completed"),
        "n_timing_met": sum(1 for run_row in run_rows if run_row["ws_ps"] >= 0),
        "n_drc_clean": sum(1 for run_row in run_rows if run_row["drc_errors"] == 0),
        "sensitivity": sensitivity_all_runs,
        "sensitivity_lhs_only": sensitivity_lhs_only,
        "pareto_run_ids": [run_row["run_id"] for run_row in pareto_runs],
        "pareto_tied_run_ids": pareto_tied_run_ids,
        "cross_check_worst_delta_ps": cross_check_worst_delta_ps,
        "power_mw_min": min(run_row["power_mw"] for run_row in run_rows),
        "power_mw_max": max(run_row["power_mw"] for run_row in run_rows),
        "hold_ws_min": min(run_row["hold_ws_ps"] for run_row in run_rows),
        "hold_ws_max": max(run_row["hold_ws_ps"] for run_row in run_rows),
    }
    with open(REPO / "analysis" / "summary.json", "w") as summary_file:
        json.dump(summary, summary_file, indent=1)

    print(f"{summary['n_runs']} runs, {summary['n_timing_met']} meet timing, "
          f"{summary['n_drc_clean']} router-DRC clean")
    print("Spearman |rho| vs worst setup slack (all runs):",
          {knob: abs(rho) for knob, rho
           in sensitivity_all_runs["spearman"]["ws_ps"].items()})
    print("Spearman |rho| vs worst setup slack (LHS subset):",
          {knob: abs(rho) for knob, rho
           in sensitivity_lhs_only["spearman"]["ws_ps"].items()})
    print(f"Pareto front: {len(pareto_runs)} points "
          f"(+{len(pareto_tied_run_ids)} tied config)")
    print(f"cross-check: worst |ws - xcheck_ws| = {cross_check_worst_delta_ps:.4f} ps "
          f"across all runs")
    print(f"wrote {IMAGE_DIR}/pareto.svg sensitivity.svg oat_trends.svg, "
          f"analysis/summary.json")


if __name__ == "__main__":
    main()
