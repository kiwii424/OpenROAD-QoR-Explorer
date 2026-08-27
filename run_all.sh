#!/usr/bin/env bash
# Thin shell wrapper for CI and shell users; the pipeline itself is pipeline.py.
set -euo pipefail
cd "$(dirname "$0")"
stage="${1:-all}"
python3 pipeline.py "${stage#--}"
