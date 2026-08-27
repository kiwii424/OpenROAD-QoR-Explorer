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


class TestRoundKnobValue:
    def test_utilization_is_integer(self):
        assert driver._round_knob_value("CORE_UTILIZATION", 54.6) == 55

    def test_period_snaps_to_5ps(self):
        assert driver._round_knob_value("CLK_PERIOD_PS", 303.0) == 305
        assert driver._round_knob_value("CLK_PERIOD_PS", 302.0) == 300

    def test_continuous_knobs_keep_2_decimals(self):
        assert driver._round_knob_value("PLACE_DENSITY", 0.6789) == 0.68


class TestBuildRunMatrix:
    def test_size_and_unique_ids(self):
        matrix = driver.build_run_matrix()
        run_ids = [run["run_id"] for run in matrix]
        assert len(matrix) == 34
        assert len(set(run_ids)) == len(run_ids)

    def test_deterministic(self):
        assert driver.build_run_matrix() == driver.build_run_matrix()

    def test_lhs_points_inside_ranges(self):
        knob_ranges = driver.CONFIG["latin_hypercube"]["ranges"]
        for run in driver.build_run_matrix():
            if run["kind"] != "lhs":
                continue
            for knob_name, (range_low, range_high) in knob_ranges.items():
                assert range_low <= run["knobs"][knob_name] <= range_high


class TestValidateSnapshots:
    def test_mismatched_snapshot_aborts(self, tmp_path, monkeypatch):
        monkeypatch.setattr(driver, "REPO", tmp_path)
        (tmp_path / "data").mkdir()
        matrix = driver.build_run_matrix()
        tampered = dict(matrix[0])
        tampered_knobs = dict(tampered["knobs"])
        tampered_knobs["CORE_UTILIZATION"] += 1
        (tmp_path / "data" / f"{tampered['run_id']}.json").write_text(json.dumps(
            {"run_id": tampered["run_id"], "kind": tampered["kind"],
             "knobs": tampered_knobs, "status": "completed"}))
        with pytest.raises(SystemExit, match="does not match the matrix"):
            driver.validate_snapshots_against_matrix(matrix)

    def test_matching_snapshot_passes(self, tmp_path, monkeypatch):
        monkeypatch.setattr(driver, "REPO", tmp_path)
        (tmp_path / "data").mkdir()
        matrix = driver.build_run_matrix()
        first_run = matrix[0]
        (tmp_path / "data" / f"{first_run['run_id']}.json").write_text(json.dumps(
            {"run_id": first_run["run_id"], "kind": first_run["kind"],
             "knobs": first_run["knobs"], "status": "completed"}))
        driver.validate_snapshots_against_matrix(matrix)


class TestClassifyExitCode:
    def test_zero_is_completed(self):
        assert driver.classify_exit_code(0) == "completed"

    def test_timeout_code(self):
        assert driver.classify_exit_code(orfs_docker.TIMEOUT_EXIT_CODE) == "timeout"

    def test_other_codes_are_crash(self):
        assert driver.classify_exit_code(2) == "crash"


class TestBuildMakeCommand:
    def test_includes_lec_off_and_quotes_values(self):
        flow_run = orfs_docker.FlowRun(
            design="asap7/aes", variant="run_001",
            make_variables={"SDC_FILE": "/sweeps/a b/c.sdc"},
            log_path=Path("/tmp/x.log"))
        make_command = orfs_docker.build_make_command(flow_run, ["finish"])
        assert "LEC_CHECK=0" in make_command
        assert "SDC_FILE='/sweeps/a b/c.sdc'" in make_command
        assert make_command.endswith("finish")


class TestParetoFront:
    def test_dominated_point_excluded(self):
        run_rows = [
            {"effective_period_ps": 400, "power_mw": 80},
            {"effective_period_ps": 410, "power_mw": 90},  # slower and hungrier: dominated
            {"effective_period_ps": 450, "power_mw": 60},
        ]
        assert analyze.compute_pareto_front(run_rows) == [run_rows[0], run_rows[2]]

    def test_single_point(self):
        run_rows = [{"effective_period_ps": 400, "power_mw": 80}]
        assert analyze.compute_pareto_front(run_rows) == run_rows

    def test_tied_config_reported(self):
        run_rows = [
            {"run_id": "run_000", "effective_period_ps": 400, "power_mw": 80},
            {"run_id": "run_006", "effective_period_ps": 400, "power_mw": 80},
        ]
        pareto_runs = analyze.compute_pareto_front(run_rows)
        tied_ids = analyze.find_pareto_ties(run_rows, pareto_runs)
        assert len(pareto_runs) == 1
        assert tied_ids == [run_rows[1]["run_id"]] or tied_ids == [run_rows[0]["run_id"]]


class TestSpearmanCorrelation:
    def test_perfect_monotonic(self):
        import numpy as np
        x_values = np.array([1.0, 2.0, 3.0, 4.0])
        assert analyze.spearman_correlation(x_values, x_values**3) == pytest.approx(1.0)

    def test_perfect_inverse(self):
        import numpy as np
        x_values = np.array([1.0, 2.0, 3.0, 4.0])
        assert analyze.spearman_correlation(x_values, -x_values) == pytest.approx(-1.0)

    def test_ties_get_average_rank(self):
        import numpy as np
        ranks = analyze.average_tie_ranks(np.array([1.0, 2.0, 2.0, 3.0]))
        assert list(ranks) == [1.0, 2.5, 2.5, 4.0]


class TestCrossCheckVerification:
    def test_matching_values_pass(self):
        run_rows = [{"ws_ps": -2.35778, "xcheck_ws_ps": -2.3577806}]
        assert analyze.verify_cross_check(run_rows) < analyze.CROSS_CHECK_TOLERANCE_PS

    def test_mismatch_raises(self):
        run_rows = [{"ws_ps": -2.35, "xcheck_ws_ps": -3.35}]
        with pytest.raises(AssertionError, match="cross-check mismatch"):
            analyze.verify_cross_check(run_rows)


class TestMarkdownToHtml:
    def test_pipe_in_prose_is_not_a_table(self):
        html_output = build_site.markdown_to_html("|x| of the knob is large.\n")
        assert "<table>" not in html_output
        assert "<p>" in html_output

    def test_real_table_renders(self):
        markdown = "| a | b |\n|---|---|\n| 1 | 2 |\n"
        html_output = build_site.markdown_to_html(markdown)
        assert html_output.count("<tr>") == 2
        assert "<th>a</th>" in html_output

    def test_inline_code_and_escaping(self):
        html_output = build_site.markdown_to_html("use `a < b` here\n")
        assert "<code>a &lt; b</code>" in html_output


class TestSnapshotRoundtrip:
    def test_build_runs_csv_from_snapshots(self, tmp_path, monkeypatch):
        monkeypatch.setattr(collect, "DATA", tmp_path)
        monkeypatch.setattr(collect, "REPO", tmp_path)  # no runs/ dir: metadata None
        run = {"run_id": "run_000", "kind": "nominal",
               "knobs": {"CORE_UTILIZATION": 70, "CORE_ASPECT_RATIO": 1.0,
                         "PLACE_DENSITY": 0.65, "CLK_PERIOD_PS": 380}}
        flow_result = collect.FlowResult("crash", 2, 12.34)
        collect.write_snapshot(collect.build_run_snapshot(run, flow_result, "asap7/aes"))

        output_path = tmp_path / "runs.csv"
        assert collect.build_runs_csv(output_path) == 1
        csv_text = output_path.read_text()
        assert "run_000" in csv_text and "crash" in csv_text

    def test_corrupt_snapshot_skipped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(collect, "DATA", tmp_path)
        (tmp_path / "run_000.json").write_text('{"truncated": ')
        assert collect.build_runs_csv(tmp_path / "runs.csv") == 0

    def test_snapshot_drops_iteration_keys(self, tmp_path, monkeypatch):
        monkeypatch.setattr(collect, "REPO", tmp_path)
        reports_dir = tmp_path / "runs" / "reports" / "asap7/aes" / "run_001"
        reports_dir.mkdir(parents=True)
        (reports_dir / "metadata.json").write_text(json.dumps(
            {"finish__timing__setup__ws": -2.4, "x__iter__0": 1}))
        run = {"run_id": "run_001", "kind": "lhs", "knobs": {}}
        snapshot = collect.build_run_snapshot(
            run, collect.FlowResult("completed", 0, 1.0), "asap7/aes")
        assert snapshot["metadata"] == {"finish__timing__setup__ws": -2.4}
