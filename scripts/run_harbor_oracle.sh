#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker info >/dev/null
run=$(python scripts/prepare_harbor.py)
task="$run/rabi-calibration-001"
harbor_cli() {
    uvx --python 3.12 --from harbor==0.31.0 harbor "$@"
}
harbor_cli lint "$task"
printf 'Trial directory: %s\n' "$run"
logs="$PWD/results/harbor/$(basename "$run")"
printf 'Trial logs: %s\n' "$logs"
harbor_cli trial start --path "$task" --agent oracle --trials-dir "$logs"
