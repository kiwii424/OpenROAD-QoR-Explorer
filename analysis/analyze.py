# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "matplotlib"]
# ///
"""Sweep analysis: sensitivity ranking, Pareto front, OAT trends.

Reads data/runs.csv, writes docs/img/*.svg and analysis/summary.json.
Run with: uv run analysis/analyze.py  (or python3 with numpy+matplotlib)
"""

import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

plt.switch_backend("agg")

REPO = Path(__file__).resolve().parent.parent
IMG = REPO / "docs" / "img"

# palette: validated defaults from the dataviz reference, light surface
INK = "#0b0b0b"
INK2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
SURFACE = "#fcfcfb"
BLUE = "#2a78d6"
ORANGE = "#eb6834"

PARETO_LABEL_STRIDE = 3
KNOBS = ["period_ps", "util", "density", "aspect"]
KNOB_LABELS = {"period_ps": "clock period (ps)", "util": "CORE_UTILIZATION",
               "density": "PLACE_DENSITY", "aspect": "CORE_ASPECT_RATIO"}
METRICS = ["ws_ps", "power_total_w", "area_um2", "wirelength_um"]
METRIC_LABELS = {"ws_ps": "WNS", "power_total_w": "total power",
                 "area_um2": "cell area", "wirelength_um": "wirelength"}


def load_runs() -> list[dict]:
    with open(REPO / "data" / "runs.csv") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("util", "aspect", "density", "period_ps", "ws_ps", "tns_ps",
                  "power_total_w", "area_um2", "instances", "wirelength_um",
                  "drc_errors", "hold_ws_ps", "wall_s"):
            r[k] = float(r[k])
        # fmax estimate: the clock the design would meet given this run's slack
        r["eff_period"] = r["period_ps"] - r["ws_ps"]
        r["power_mw"] = r["power_total_w"] * 1000
    return rows


def rank(v: np.ndarray) -> np.ndarray:
    # average-tie ranks, scipy-free
    order = np.argsort(v, kind="stable")
    ranks = np.empty(len(v))
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    rx, ry = rank(x), rank(y)
    return float(np.corrcoef(rx, ry)[0, 1])


def sensitivity(rows: list[dict]) -> dict:
    """Spearman rho per knob/metric, with standardized OLS as a cross-check."""
    out = {"spearman": {}, "ols_std": {}}
    X = np.array([[r[k] for k in KNOBS] for r in rows])
    Xs = (X - X.mean(axis=0)) / X.std(axis=0)
    for m in METRICS:
        y = np.array([r[m] for r in rows])
        out["spearman"][m] = {k: round(spearman(X[:, i], y), 3)
                              for i, k in enumerate(KNOBS)}
        ys = (y - y.mean()) / y.std()
        beta, *_ = np.linalg.lstsq(Xs, ys, rcond=None)
        out["ols_std"][m] = {k: round(float(b), 3) for k, b in zip(KNOBS, beta, strict=True)}
    return out


def pareto_front(rows: list[dict]) -> list[dict]:
    """Non-dominated set: minimize eff_period and power together."""
    pts = sorted(rows, key=lambda r: (r["eff_period"], r["power_mw"]))
    front, best = [], float("inf")
    for r in pts:
        if r["power_mw"] < best:
            front.append(r)
            best = r["power_mw"]
    return front


def style_axes(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.tick_params(colors=INK2, labelsize=8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)


def plot_pareto(rows, front):
    fig, ax = plt.subplots(figsize=(7, 4.4), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    style_axes(ax)
    dom = [r for r in rows if r not in front]
    ax.scatter([r["eff_period"] for r in dom], [r["power_mw"] for r in dom],
               s=26, color=MUTED, alpha=0.7, label="dominated", zorder=2)
    ax.plot([r["eff_period"] for r in front], [r["power_mw"] for r in front],
            "-o", color=BLUE, markersize=5, linewidth=1.6, label="Pareto front", zorder=3)
    nom = next(r for r in rows if r["kind"] == "nominal")
    ax.scatter([nom["eff_period"]], [nom["power_mw"]], marker="D", s=60,
               facecolor=ORANGE, edgecolor=SURFACE, linewidth=1.2,
               label="ORFS default", zorder=4)
    labeled = set()
    for r in front[::PARETO_LABEL_STRIDE]:
        if r["period_ps"] in labeled:
            continue
        labeled.add(r["period_ps"])
        ax.annotate(f"{r['period_ps']:.0f}ps", (r["eff_period"], r["power_mw"]),
                    textcoords="offset points", xytext=(6, 6),
                    fontsize=7, color=INK2)
    ax.set_xlabel("effective period = period - WNS (ps)", color=INK, fontsize=9)
    ax.set_ylabel("total power (mW)", color=INK, fontsize=9)
    ax.set_title("aes / ASAP7: power vs achievable clock, 34 flow configurations",
                 color=INK, fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2)
    fig.tight_layout()
    fig.savefig(IMG / "pareto.svg", facecolor=SURFACE)
    plt.close(fig)


def plot_sensitivity(sens):
    fig, axes = plt.subplots(1, len(METRICS), figsize=(9.5, 2.9), dpi=150, sharey=True)
    fig.patch.set_facecolor(SURFACE)
    for ax, m in zip(axes, METRICS, strict=True):
        style_axes(ax)
        vals = [abs(sens["spearman"][m][k]) for k in KNOBS]
        ax.barh(range(len(KNOBS)), vals, height=0.55, color=BLUE)
        ax.set_yticks(range(len(KNOBS)),
                      [KNOB_LABELS[k] for k in KNOBS], fontsize=8, color=INK)
        ax.invert_yaxis()
        ax.set_xlim(0, 1.0)
        ax.set_title(METRIC_LABELS[m], fontsize=9, color=INK, loc="left")
        for i, v in enumerate(vals):
            ax.text(v + 0.02, i, f"{v:.2f}", va="center", fontsize=7, color=INK2)
    fig.suptitle("knob influence: |Spearman rho| against each QoR metric, 34 runs",
                 fontsize=10, color=INK, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(IMG / "sensitivity.svg", facecolor=SURFACE)
    plt.close(fig)


def plot_oat(rows):
    oat_groups = [("CLK_PERIOD_PS", "period_ps"), ("CORE_UTILIZATION", "util"),
                  ("PLACE_DENSITY", "density"), ("CORE_ASPECT_RATIO", "aspect")]
    panels = [("ws_ps", "WNS (ps)"), ("power_mw", "total power (mW)")]
    fig, axes = plt.subplots(2, 4, figsize=(9.5, 4.6), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    for row_i, (metric, ylabel) in enumerate(panels):
        for col_i, (group, key) in enumerate(oat_groups):
            ax = axes[row_i][col_i]
            style_axes(ax)
            sel = sorted((r for r in rows
                          if r["kind"] in ("nominal", f"oat:{group}")),
                         key=lambda r: r[key])
            ax.plot([r[key] for r in sel], [r[metric] for r in sel],
                    "-o", color=BLUE, markersize=4, linewidth=1.4)
            nom = next(r for r in sel if r["kind"] == "nominal")
            ax.scatter([nom[key]], [nom[metric]], marker="D", s=42,
                       facecolor=ORANGE, edgecolor=SURFACE, linewidth=1, zorder=4)
            if metric == "ws_ps":
                ax.axhline(0, color=MUTED, linewidth=0.8, linestyle="--")
            if row_i == 0:
                ax.set_title(KNOB_LABELS[key], fontsize=9, color=INK)
            if col_i == 0:
                ax.set_ylabel(ylabel, fontsize=9, color=INK)
    fig.suptitle("one-at-a-time sweeps around the ORFS default (orange diamond)",
                 fontsize=10, color=INK, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(IMG / "oat_trends.svg", facecolor=SURFACE)
    plt.close(fig)


def main():
    IMG.mkdir(parents=True, exist_ok=True)
    rows = load_runs()
    sens = sensitivity(rows)
    front = pareto_front(rows)

    plot_pareto(rows, front)
    plot_sensitivity(sens)
    plot_oat(rows)

    summary = {
        "n_runs": len(rows),
        "n_completed": sum(1 for r in rows if r["status"] == "completed"),
        "n_timing_met": sum(1 for r in rows if r["ws_ps"] >= 0),
        "n_drc_clean": sum(1 for r in rows if r["drc_errors"] == 0),
        "sensitivity": sens,
        "pareto_run_ids": [r["run_id"] for r in front],
        "power_mw_min": min(r["power_mw"] for r in rows),
        "power_mw_max": max(r["power_mw"] for r in rows),
        "hold_ws_min": min(r["hold_ws_ps"] for r in rows),
        "hold_ws_max": max(r["hold_ws_ps"] for r in rows),
    }
    with open(REPO / "analysis" / "summary.json", "w") as f:
        json.dump(summary, f, indent=1)

    print(f"{summary['n_runs']} runs, {summary['n_timing_met']} meet timing, "
          f"{summary['n_drc_clean']} DRC clean")
    print("Spearman |rho| vs WNS:",
          {k: abs(v) for k, v in sens['spearman']['ws_ps'].items()})
    print(f"Pareto front: {len(front)} points")
    print(f"wrote {IMG}/pareto.svg sensitivity.svg oat_trends.svg, analysis/summary.json")


if __name__ == "__main__":
    main()
