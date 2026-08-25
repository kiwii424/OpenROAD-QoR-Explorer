#!/usr/bin/env bash
# smoke: gcd sanity run | sweep: full matrix | analyze: build report | all: everything
set -euo pipefail
cd "$(dirname "$0")"
source .env

smoke() {
    mkdir -p runs
    docker run --rm --platform linux/amd64 -u "$(id -u):$(id -g)" \
        -e FLOW_HOME=/OpenROAD-flow-scripts/flow -e WORK_HOME=/work \
        -v "$PWD/runs:/work" "$ORFS_IMAGE" bash -c \
        "cd /OpenROAD-flow-scripts/flow && make DESIGN_CONFIG=./designs/asap7/gcd/config.mk LEC_CHECK=0 finish metadata-generate"
    test -f runs/reports/asap7/gcd/base/metadata.json
    echo "smoke ok: runs/reports/asap7/gcd/base/metadata.json"
}

analyze() {
    # analyze.py needs numpy+matplotlib; uv resolves them from the script header
    if command -v uv >/dev/null; then
        uv run analysis/analyze.py
    else
        python3 analysis/analyze.py
    fi
    python3 analysis/build_site.py
}

case "${1:-all}" in
    --smoke|smoke) smoke ;;
    --sweep|sweep) python3 sweep/driver.py ;;
    --analyze|analyze) analyze ;;
    all)           smoke && python3 sweep/driver.py && analyze ;;
    *)             echo "usage: $0 [smoke|sweep|analyze|all]"; exit 1 ;;
esac
