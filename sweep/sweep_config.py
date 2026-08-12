"""Sweep definition. Everything that decides the run matrix lives here;
driver.py derives the exact same matrix from this file + seed every time."""

CONFIG = {
    "design": "asap7/aes",
    "design_name": "aes_cipher_top",

    # ORFS defaults for asap7/aes; every sweep point is a delta from this
    "nominal": {
        "CORE_UTILIZATION": 70,
        "CORE_ASPECT_RATIO": 1.0,
        "PLACE_DENSITY": 0.65,
        "CLK_PERIOD_PS": 380,
    },

    # one-at-a-time: each non-nominal level, other knobs at nominal
    "oat": {
        "CORE_UTILIZATION": [40, 55, 80],
        "CORE_ASPECT_RATIO": [0.75, 1.5],
        "PLACE_DENSITY": [0.50, 0.80],
        "CLK_PERIOD_PS": [300, 340, 450, 550],
    },

    # latin hypercube over the 4-d box, for interactions and Pareto density
    "lhs": {
        "n": 22,
        "ranges": {
            "CORE_UTILIZATION": [40, 80],     # int
            "CORE_ASPECT_RATIO": [0.75, 1.5],  # 2 decimals
            "PLACE_DENSITY": [0.50, 0.80],     # 2 decimals
            "CLK_PERIOD_PS": [300, 550],       # int, 5 ps steps
        },
    },

    "seed": 20260802,
    "workers": 2,
    "num_cores": 4,        # per-run openroad -threads
    "timeout_s": 5400,     # measured nominal run is ~9.5 min; 90 min is generous
    "min_free_gb": 15,     # stop launching new runs below this
}
