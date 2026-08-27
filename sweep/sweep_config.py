"""Sweep definition. Everything that decides the run matrix lives here;
driver.py derives the exact same matrix from this file + seed every time.

Range rationale: every range brackets the ORFS default for asap7/aes
(the "nominal" block) with room on both sides. Clock period spans a
known-infeasible point (300 ps, the flow cannot close timing there) up to
a clearly relaxed one (550 ps), so the sweep observes the flow under
pressure and at rest. Utilization and density stop at 80 / 0.80 because
higher values risk unroutable floorplans. The 34-run total (1 nominal +
11 one-at-a-time + 22 latin-hypercube) came from the wall-time budget:
34 runs x ~18 min emulated at 2 workers is one overnight session."""

CONFIG = {
    "design": "asap7/aes",
    "design_name": "aes_cipher_top",  # top module; used by M5 design generalization

    # ORFS defaults for asap7/aes; every sweep point is a delta from this
    "nominal": {
        "CORE_UTILIZATION": 70,
        "CORE_ASPECT_RATIO": 1.0,
        "PLACE_DENSITY": 0.65,
        "CLK_PERIOD_PS": 380,
    },

    # one-at-a-time: each non-nominal level, other knobs at nominal
    "one_at_a_time_levels": {
        "CORE_UTILIZATION": [40, 55, 80],
        "CORE_ASPECT_RATIO": [0.75, 1.5],
        "PLACE_DENSITY": [0.50, 0.80],
        "CLK_PERIOD_PS": [300, 340, 450, 550],
    },

    # latin hypercube over the 4-d box, for space coverage and Pareto density
    "latin_hypercube": {
        "point_count": 22,
        "ranges": {
            "CORE_UTILIZATION": [40, 80],      # integer percent
            "CORE_ASPECT_RATIO": [0.75, 1.5],  # rounded to 2 decimals
            "PLACE_DENSITY": [0.50, 0.80],     # rounded to 2 decimals
            "CLK_PERIOD_PS": [300, 550],       # integer, snapped to 5 ps steps
        },
    },

    "seed": 20260802,
    "parallel_workers": 2,       # throughput-neutral under emulation; keeps queue moving
    "threads_per_run": 4,        # per-run openroad -threads
    "flow_timeout_seconds": 5400,  # measured runs are 13-19 min; 90 min is generous
    "minimum_free_disk_gb": 15,  # a worker refuses to start a run below this
}
