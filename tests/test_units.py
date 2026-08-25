"""Unit tests for the sweep and analysis code. Pure python, no docker.

Run with: uv run --python 3.12 --with pytest,numpy,matplotlib pytest -q
"""

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "sweep"))
sys.path.insert(0, str(REPO / "analysis"))

import analyze
import build_site
import collect
import driver
import orfs_docker


class TestRoundKnob:
    def test_utilization_is_integer(self):
        assert driver._round_knob("CORE_UTILIZATION", 54.6) == 55

    def test_period_snaps_to_5ps(self):
        assert driver._round_knob("CLK_PERIOD_PS", 303.0) == 305
        assert driver._round_knob("CLK_PERIOD_PS", 302.0) == 300

    def test_continuous_knobs_keep_2_decimals(self):
        assert driver._round_knob("PLACE_DENSITY", 0.6789) == 0.68


class TestBuildMatrix:
    def test_size_and_unique_ids(self):
        matrix = driver.build_matrix()
        ids = [r["run_id"] for r in matrix]
        assert len(matrix) == 34
        assert len(set(ids)) == len(ids)

    def test_deterministic(self):
        assert driver.build_matrix() == driver.build_matrix()

    def test_lhs_points_inside_ranges(self):
        ranges = driver.CONFIG["lhs"]["ranges"]
        for run in driver.build_matrix():
            if run["kind"] != "lhs":
                continue
            for knob, (lo, hi) in ranges.items():
                assert lo <= run["knobs"][knob] <= hi


class TestClassifyExit:
    def test_zero_is_completed(self):
        assert driver.classify_exit(0) == "completed"

    def test_timeout_code(self):
        assert driver.classify_exit(orfs_docker.TIMEOUT_EXIT_CODE) == "timeout"

    def test_other_codes_are_crash(self):
        assert driver.classify_exit(2) == "crash"


class TestMakeCmd:
    def test_includes_lec_off_and_quotes_values(self):
        spec = orfs_docker.FlowRun(
            design="asap7/aes", variant="run_001",
            make_vars={"SDC_FILE": "/sweeps/a b/c.sdc"}, log_path=Path("/tmp/x.log"))
        cmd = orfs_docker.make_cmd(spec, ["finish"])
        assert "LEC_CHECK=0" in cmd
        assert "SDC_FILE='/sweeps/a b/c.sdc'" in cmd
        assert cmd.endswith("finish")


class TestPareto:
    def test_dominated_point_excluded(self):
        rows = [
            {"eff_period": 400, "power_mw": 80},
            {"eff_period": 410, "power_mw": 90},  # slower and hungrier: dominated
            {"eff_period": 450, "power_mw": 60},
        ]
        front = analyze.pareto_front(rows)
        assert front == [rows[0], rows[2]]

    def test_single_point(self):
        rows = [{"eff_period": 400, "power_mw": 80}]
        assert analyze.pareto_front(rows) == rows


class TestSpearman:
    def test_perfect_monotonic(self):
        import numpy as np
        x = np.array([1.0, 2.0, 3.0, 4.0])
        assert analyze.spearman(x, x**3) == pytest.approx(1.0)

    def test_perfect_inverse(self):
        import numpy as np
        x = np.array([1.0, 2.0, 3.0, 4.0])
        assert analyze.spearman(x, -x) == pytest.approx(-1.0)

    def test_ties_get_average_rank(self):
        import numpy as np
        ranks = analyze.rank(np.array([1.0, 2.0, 2.0, 3.0]))
        assert list(ranks) == [1.0, 2.5, 2.5, 4.0]


class TestMdToHtml:
    def test_pipe_in_prose_is_not_a_table(self):
        html_out = build_site.md_to_html("|x| of the knob is large.\n")
        assert "<table>" not in html_out
        assert "<p>" in html_out

    def test_real_table_renders(self):
        md = "| a | b |\n|---|---|\n| 1 | 2 |\n"
        html_out = build_site.md_to_html(md)
        assert html_out.count("<tr>") == 2
        assert "<th>a</th>" in html_out

    def test_inline_code_and_escaping(self):
        html_out = build_site.md_to_html("use `a < b` here\n")
        assert "<code>a &lt; b</code>" in html_out


class TestSnapshotRoundtrip:
    def test_build_csv_from_snapshots(self, tmp_path, monkeypatch):
        monkeypatch.setattr(collect, "DATA", tmp_path)
        monkeypatch.setattr(collect, "REPO", tmp_path)  # no runs/ dir: metadata None
        run = {"run_id": "run_000", "kind": "nominal",
               "knobs": {"CORE_UTILIZATION": 70, "CORE_ASPECT_RATIO": 1.0,
                         "PLACE_DENSITY": 0.65, "CLK_PERIOD_PS": 380}}
        result = collect.FlowResult("crash", 2, 12.34)
        collect.write_snapshot(collect.snapshot(run, result, "asap7/aes"))

        out = tmp_path / "runs.csv"
        assert collect.build_csv(out) == 1
        text = out.read_text()
        assert "run_000" in text and "crash" in text

    def test_corrupt_snapshot_skipped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(collect, "DATA", tmp_path)
        (tmp_path / "run_000.json").write_text('{"truncated": ')
        assert collect.build_csv(tmp_path / "runs.csv") == 0

    def test_snapshot_drops_iteration_keys(self, tmp_path, monkeypatch):
        monkeypatch.setattr(collect, "REPO", tmp_path)
        reports = tmp_path / "runs" / "reports" / "asap7/aes" / "run_001"
        reports.mkdir(parents=True)
        (reports / "metadata.json").write_text(json.dumps(
            {"finish__timing__setup__ws": -2.4, "x__iter__0": 1}))
        run = {"run_id": "run_001", "kind": "lhs", "knobs": {}}
        snap = collect.snapshot(run, collect.FlowResult("completed", 0, 1.0), "asap7/aes")
        assert snap["metadata"] == {"finish__timing__setup__ws": -2.4}
