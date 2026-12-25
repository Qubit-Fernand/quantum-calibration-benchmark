#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="${QCAL_CLIENT_DIR:-/app}"
exec python solve.py
