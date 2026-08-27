"""Top-level pipeline. Read this file first: each stage below is one named
function, in execution order, delegating to the module that owns the work.

  smoke    full flow on the tiny gcd design, proves docker + image + flow
  sweep    34-run knob sweep on aes (sweep/driver.py), resumable
  analyze  sensitivity + Pareto plots and the report page from data/runs.csv

run_all.sh is a thin shell wrapper around this file for CI and shell users.

usage: python3 pipeline.py [smoke|sweep|analyze|all]
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "sweep"))
import driver  # noqa: E402 - path setup must come first
import orfs_docker  # noqa: E402

SMOKE_DESIGN = "asap7/gcd"
SMOKE_TIMEOUT_SECONDS = 3600


def run_smoke_flow() -> None:
    """Run the full flow on gcd, the smallest ORFS design, as a sanity check."""
    smoke_spec = orfs_docker.FlowRun(
        design=SMOKE_DESIGN,
        variant="base",
        make_variables={},
        log_path=REPO / "runs" / "smoke_gcd.log",
    )
    exit_code, wall_seconds = orfs_docker.run_flow_in_container(
        smoke_spec, [["finish", "metadata-generate"]], SMOKE_TIMEOUT_SECONDS)
    metadata_path = REPO / "runs" / "reports" / SMOKE_DESIGN / "base" / "metadata.json"
    if exit_code != 0 or not metadata_path.is_file():
        sys.exit(f"smoke flow failed: exit_code={exit_code}, "
                 f"metadata_present={metadata_path.is_file()}, see {smoke_spec.log_path}")
    print(f"smoke flow passed in {wall_seconds:.0f} s: {metadata_path.relative_to(REPO)}")


def run_parameter_sweep() -> None:
    """Run every pending point of the 34-run matrix; safe to interrupt and rerun."""
    if shutil.which("tclsh") is None:
        sys.exit("tclsh not found: the sweep generates per-run SDC files with "
                 "tcl/gen_sdc.tcl on the host")
    driver_error_count = driver.run_sweep()
    if driver_error_count:
        sys.exit(f"sweep finished with {driver_error_count} driver errors")


def run_analysis() -> None:
    """Rebuild plots, summary and the report page from the committed dataset.
    Needs no docker; analyze.py resolves numpy+matplotlib via uv."""
    if shutil.which("uv"):
        analyze_command = ["uv", "run", "analysis/analyze.py"]
    else:
        analyze_command = [sys.executable, "analysis/analyze.py"]
    subprocess.run(analyze_command, cwd=REPO, check=True)
    subprocess.run([sys.executable, "analysis/build_site.py"], cwd=REPO, check=True)


PIPELINE_STAGES = {
    "smoke": run_smoke_flow,
    "sweep": run_parameter_sweep,
    "analyze": run_analysis,
}


def main():
    argument_parser = argparse.ArgumentParser(description=__doc__)
    argument_parser.add_argument("stage", nargs="?", default="all",
                                 choices=[*PIPELINE_STAGES, "all"])
    arguments = argument_parser.parse_args()
    stages_to_run = list(PIPELINE_STAGES) if arguments.stage == "all" else [arguments.stage]
    for stage_name in stages_to_run:
        print(f"=== {stage_name} ===", flush=True)
        PIPELINE_STAGES[stage_name]()


if __name__ == "__main__":
    main()
