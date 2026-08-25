"""Thin launcher for ORFS flow runs inside the pinned docker image.

Modeled on ORFS flow/util/docker_shell: mount runs/ as WORK_HOME so
logs/results/reports land on the host, run make inside the container.
"""

import os
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FLOW_HOME = "/OpenROAD-flow-scripts/flow"
TIMEOUT_EXIT_CODE = 124


@dataclass(frozen=True)
class FlowRun:
    """One design variant and the make variables it runs with."""
    design: str
    variant: str
    make_vars: dict
    log_path: Path


def orfs_image() -> str:
    for line in (REPO / ".env").read_text().splitlines():
        if line.startswith("ORFS_IMAGE="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise RuntimeError("ORFS_IMAGE not set in .env")


def _uid_gid() -> str:
    return f"{os.getuid()}:{os.getgid()}"


def make_cmd(spec: FlowRun, targets: list[str]) -> str:
    parts = [
        "make",
        f"DESIGN_CONFIG=./designs/{spec.design}/config.mk",
        f"FLOW_VARIANT={spec.variant}",
        "LEC_CHECK=0",  # kepler-formal binary dies under emulation, see docs/TROUBLESHOOTING.md
    ]
    parts += [f"{k}={shlex.quote(str(v))}" for k, v in spec.make_vars.items()]
    parts += targets
    return " ".join(parts)


def run_flow(
    spec: FlowRun,
    target_groups: list[list[str]],
    timeout_s: int,
    container_suffix: str = "",
) -> tuple[int, float]:
    """Run one containerized flow invocation. Each target group is a separate
    make call; groups are chained with && inside one container.
    Returns (exit_code, wall_seconds); TIMEOUT_EXIT_CODE means the run hit the
    timeout and the container was killed.
    """
    name = f"qor_{spec.variant}{container_suffix}"
    script = f"cd {FLOW_HOME} && " + " && ".join(
        make_cmd(spec, targets) for targets in target_groups
    )
    cmd = [
        "docker", "run", "--rm", "--platform", "linux/amd64",
        "-u", _uid_gid(),
        "-e", f"FLOW_HOME={FLOW_HOME}",
        "-e", "WORK_HOME=/work",
        "-v", f"{REPO / 'runs'}:/work",
        "-v", f"{REPO / 'tcl'}:/tcl:ro",
        "-v", f"{REPO / 'sweeps'}:/sweeps:ro",
        "--name", name,
        orfs_image(),
        "bash", "-c", script,
    ]
    start = time.monotonic()
    spec.log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(spec.log_path, "a") as log:
        log.write(" ".join(cmd) + "\n\n")
        log.flush()
        try:
            proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=timeout_s, check=False)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            kill = subprocess.run(["docker", "kill", name],
                                  capture_output=True, text=True, check=False)
            log.write(f"\ntimeout after {timeout_s}s, docker kill: {kill.stderr.strip()}\n")
            # wait for the container to actually go away before the caller
            # touches its output directories
            subprocess.run(["docker", "wait", name],
                           capture_output=True, timeout=60, check=False)
            code = TIMEOUT_EXIT_CODE
    return code, time.monotonic() - start
