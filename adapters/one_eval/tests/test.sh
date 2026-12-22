#!/bin/sh
set -eu
exec python -I "$(dirname "$0")/verify.py"
