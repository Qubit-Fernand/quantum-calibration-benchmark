import json
from pathlib import Path
import sys

from simulators.common.sweep import score

if __name__ == "__main__":
    source, logs = map(Path, sys.argv[1:])
    case = json.loads(Path(__file__).with_name("private_case.json").read_text())
    record = json.loads((source / "record.json").read_text())
    passed, metrics = score(case, record)
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "metrics.json").write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    (logs / "reward.txt").write_text("1\n" if passed else "0\n")
