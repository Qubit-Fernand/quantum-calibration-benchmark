"""Assemble portable Harbor tasks using an explicit file allowlist."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COMMON = (
    "environment/Dockerfile", "environment/.dockerignore", "environment/client/measurement.py",
    "environment/simulator/server.py", "tests/Dockerfile", "tests/test.sh",
)


def bundle(template, package, modules, *, instruction, oracle=False):
    files = {name: (HERE / name).read_bytes() for name in COMMON}
    files["instruction.md"] = instruction.read_bytes()
    for name in ("task.toml", "environment/simulator/episode.py", "tests/verify.py"):
        files[name] = (template / name).read_bytes()
    targets = ["environment/simulator", "tests"]
    if oracle:
        files["solution/solve.sh"] = (template / "solution/solve.sh").read_bytes()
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
