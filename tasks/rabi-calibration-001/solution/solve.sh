#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="${QCAL_CLIENT_DIR:-/app}:$PWD/benchmarks"
python - <<'PY'
from measurement import measure
from rabi_env import script_policy

view = measure()
for _ in range(5):
    view = measure(script_policy(view))
    if view.get("closed"):
        if "error" in view:
            raise SystemExit(view["error"])
        break
else:
    raise SystemExit("No terminal decision")
PY
