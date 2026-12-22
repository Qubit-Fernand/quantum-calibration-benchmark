"""Local verifier entry for operators using the task's tests/test.sh."""
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, os.environ["QCAL_SCORER_DIR"])
    from scorer import score

    expected = Path(__file__).resolve().parents[1] / "expected.json"
    result = score(None, expected.read_text(), {"artifacts_dir": os.environ["QCAL_ARTIFACTS_DIR"]})
    logs = Path(os.environ.get("QCAL_LOG_DIR", "/logs/verifier"))
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "reward.txt").write_text("1\n" if result["passed"] else "0\n")
    (logs / "metrics.json").write_text(json.dumps(result["metadata"], indent=2) + "\n")
