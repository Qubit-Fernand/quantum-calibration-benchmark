#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python verify.py "${QCAL_RECORD_DIR:-/private}" "${QCAL_LOG_DIR:-/logs/verifier}"
