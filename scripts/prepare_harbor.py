"""Stage one portable Harbor task and allocate a fresh private trial directory."""
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TASK = "rabi-calibration-001"


def prepare(parent):
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="trial-", dir=parent)).resolve()
    (run / "private").mkdir(mode=0o700)
    task = run / TASK
    shutil.copytree(ROOT / "tasks" / TASK, task,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    # Keep the numerical implementation single-sourced. Only the simulator and
    # Oracle need it. Do not include ignored local runs, datasets or credentials.
    for target in (task / "environment/simulator", task / "solution"):
        for src in ("benchmarks/rabi_env.py", "rabi/rabi_demo.py",
                    "rabi/rabi_power.py", "rabi/rabi_overdispersed.py"):
            dest = target / src
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / src, dest)
    return run


if __name__ == "__main__":
    print(prepare(ROOT / ".harbor"))
