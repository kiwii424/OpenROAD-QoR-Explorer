"""Thin launcher for ORFS flow runs inside the pinned docker image.

Modeled on ORFS flow/util/docker_shell: mount runs/ as WORK_HOME so
logs/results/reports land on the host, run make inside the container.
"""

import shlex
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FLOW_HOME = "/OpenROAD-flow-scripts/flow"


def orfs_image() -> str:
    for line in (REPO / ".env").read_text().splitlines():
        if line.startswith("ORFS_IMAGE="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise RuntimeError("ORFS_IMAGE not set in .env")


def _uid_gid() -> str:
    import os
    return f"{os.getuid()}:{os.getgid()}"


def make_cmd(design: str, variant: str, make_vars: dict, targets: list[str]) -> str:
    parts = [
        "make",
        f"DESIGN_CONFIG=./designs/{design}/config.mk",
        f"FLOW_VARIANT={variant}",
        "LEC_CHECK=0",  # kepler-formal binary dies under emulation, see docs/TROUBLESHOOTING.md
    ]
    parts += [f"{k}={shlex.quote(str(v))}" for k, v in make_vars.items()]
    parts += targets
    return " ".join(parts)


def run_flow(
    design: str,
    variant: str,
    make_vars: dict,
    target_groups: list[list[str]],
    log_path: Path,
    timeout_s: int,
    container_suffix: str = "",
) -> tuple[int, float]:
    """Run one containerized flow invocation. Each target group is a separate
    make call; groups are chained with && inside one container.
    Returns (exit_code, wall_seconds). exit_code 124 means the run hit the
    timeout and the container was killed.
    """
    name = f"qor_{variant}{container_suffix}"
    script = f"cd {FLOW_HOME} && " + " && ".join(
        make_cmd(design, variant, make_vars, g) for g in target_groups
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
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a") as log:
        log.write(" ".join(cmd) + "\n\n")
        log.flush()
        try:
            proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout_s)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            kill = subprocess.run(["docker", "kill", name], capture_output=True, text=True)
            log.write(f"\ntimeout after {timeout_s}s, docker kill: {kill.stderr.strip()}\n")
            # wait for the container to actually go away before the caller
            # touches its output directories
            subprocess.run(["docker", "wait", name], capture_output=True, timeout=60)
            code = 124
    return code, time.monotonic() - start
