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
    make_variables: dict
    log_path: Path


def orfs_image_tag() -> str:
    """The pinned image tag, read from the committed .env file."""
    for line in (REPO / ".env").read_text().splitlines():
        if line.startswith("ORFS_IMAGE="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise RuntimeError("ORFS_IMAGE not set in .env")


def _host_uid_gid() -> str:
    return f"{os.getuid()}:{os.getgid()}"


def build_make_command(flow_run: FlowRun, make_targets: list[str]) -> str:
    parts = [
        "make",
        f"DESIGN_CONFIG=./designs/{flow_run.design}/config.mk",
        f"FLOW_VARIANT={flow_run.variant}",
        "LEC_CHECK=0",  # kepler-formal binary dies under emulation, see docs/TROUBLESHOOTING.md
    ]
    parts += [f"{name}={shlex.quote(str(value))}"
              for name, value in flow_run.make_variables.items()]
    parts += make_targets
    return " ".join(parts)


def run_flow_in_container(
    flow_run: FlowRun,
    target_groups: list[list[str]],
    timeout_seconds: int,
    container_suffix: str = "",
) -> tuple[int, float]:
    """Run one containerized flow invocation. Each target group is a separate
    make call; groups are chained with && inside one container.
    Returns (exit_code, wall_seconds); TIMEOUT_EXIT_CODE means the run hit the
    timeout and the container was killed.
    """
    container_name = f"qor_{flow_run.variant}{container_suffix}"
    container_shell_command = f"cd {FLOW_HOME} && " + " && ".join(
        build_make_command(flow_run, make_targets) for make_targets in target_groups
    )
    docker_command = [
        "docker", "run", "--rm", "--platform", "linux/amd64",
        "-u", _host_uid_gid(),
        "-e", f"FLOW_HOME={FLOW_HOME}",
        "-e", "WORK_HOME=/work",
        "-v", f"{REPO / 'runs'}:/work",
        "-v", f"{REPO / 'tcl'}:/tcl:ro",
        "-v", f"{REPO / 'sweeps'}:/sweeps:ro",
        "--name", container_name,
        orfs_image_tag(),
        "bash", "-c", container_shell_command,
    ]
    start_time = time.monotonic()
    flow_run.log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(flow_run.log_path, "a") as log_file:
        log_file.write(" ".join(docker_command) + "\n\n")
        log_file.flush()
        try:
            flow_process = subprocess.run(docker_command, stdout=log_file,
                                          stderr=subprocess.STDOUT,
                                          timeout=timeout_seconds, check=False)
            exit_code = flow_process.returncode
        except subprocess.TimeoutExpired:
            kill_result = subprocess.run(["docker", "kill", container_name],
                                         capture_output=True, text=True, check=False)
            log_file.write(f"\ntimeout after {timeout_seconds}s, "
                           f"docker kill: {kill_result.stderr.strip()}\n")
            # wait for the container to actually go away before the caller
            # touches its output directories
            subprocess.run(["docker", "wait", container_name],
                           capture_output=True, timeout=60, check=False)
            exit_code = TIMEOUT_EXIT_CODE
    return exit_code, time.monotonic() - start_time
