"""Assemble portable Harbor tasks using an explicit file allowlist."""
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "tasks/templates"
TASK = "rabi-calibration-001"
COMMON = (
    "environment/Dockerfile", "environment/.dockerignore", "environment/client/measurement.py",
    "environment/simulator/server.py", "tests/Dockerfile", "tests/test.sh",
)


def bundle(template, package, modules, *, oracle=False):
    files = {name: (TEMPLATES / "common" / name).read_bytes() for name in COMMON}
    for name in ("instruction.md", "task.toml", "environment/simulator/episode.py", "tests/verify.py"):
        files[name] = (TEMPLATES / template / name).read_bytes()
    targets = ["environment/simulator", "tests"]
    if oracle:
        files["solution/solve.sh"] = (TEMPLATES / template / "solution/solve.sh").read_bytes()
        targets.append("solution")
    sources = ["simulators/__init__.py"] + [
        f"simulators/{package}/{module}.py" for module in ("__init__", *modules)
    ]
    for src in sources:
        data = (ROOT / src).read_bytes()
        for target in targets:
            files[f"{target}/{src}"] = data
    return files


def write_task(directory, files):
    directory.mkdir(mode=0o700)
    for name, data in files.items():
        dest = directory / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)
        dest.chmod(0o600 if dest.name == "private_case.json" else
                   0o755 if dest.suffix == ".sh" else 0o644)


def prepare(parent):
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="trial-", dir=parent)).resolve()
    (run / "private").mkdir(mode=0o700)
    template = "singlequbit-rabi"
    files = bundle(template, "singlequbit_rabi",
                   ("rabi_env", "rabi_demo", "rabi_overdispersed", "rabi_power"), oracle=True)
    case = (TEMPLATES / template / "environment/simulator/case.json").read_bytes()
    files["environment/simulator/case.json"] = files["tests/case.json"] = case
    write_task(run / TASK, files)
    return run


if __name__ == "__main__":
    print(prepare(ROOT / ".harbor"))
