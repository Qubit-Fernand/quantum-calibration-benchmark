#!/bin/sh
# One external volume per invocation survives teardown of the agent environment.
set -eu
cd "$(dirname "$0")/.."
docker info >/dev/null
run=$(python scripts/prepare_harbor.py)
task="$run/rabi-calibration-001"
harbor_cli() {
    uvx --python 3.12 --from harbor==0.31.0 harbor "$@"
}
harbor_cli lint "$task"
QCAL_VOLUME=$(docker volume create --label qcal.task=rabi-calibration-001)
export QCAL_VOLUME
printf '%s\n' "$QCAL_VOLUME" > "$run/volume.txt"
printf 'Trial directory: %s\nPrivate Docker volume: %s\n' "$run" "$QCAL_VOLUME"
harbor_cli trial start --path "$task" --agent oracle --trials-dir "$run/logs"
