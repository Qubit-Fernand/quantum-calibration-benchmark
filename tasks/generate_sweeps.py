"""Assemble the 21 public, reproducible scan exercises in an isolated development set."""
import argparse
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tasks.common.harbor import ROOT, bundle, write_task

GROUPS = {"resonator": ("discovery", "punchout", "fitting", "end_to_end"),
          "spectroscopy": ("f01", "f02"), "readout": ("optimization",)}
SOURCE = ROOT / "tasks"
SHARED = SOURCE / "common/sweep"
DEST = ROOT / "outputs/harbor-dev-v2"


def cases():
    for category, kinds in GROUPS.items():
        model = import_module(f"simulators.{category}.model")
        for kind in kinds:
            path = SOURCE / category / kind
            spec = json.loads((path / "template/scan.json").read_text())
            for level in range(3):
                slug = kind.replace("_", "-")
                name = f"{category}-{slug}-dev-{level+1:03d}"
                public = dict(case_id=name, category=category, kind=kind, **spec)
                if category != "resonator":
                    public["shots_per_state"] = (512, 192, 64)[level]
                # Stable, per-case and independent of iteration order. Dev only.
                version = "v2" if category == "resonator" else "v1"
                seed = int.from_bytes((version + "-" + name).encode(), "big")
                rng = np.random.default_rng(seed)
                device = model.device(kind, level, rng)
                yield dict(public=public, level=level, device=device,
                           scan_seed=int(rng.integers(2**62)),
                           verification_seed=int(rng.integers(2**62)))


def package(case):
    public = case["public"]
    category, kind = public["category"], public["kind"]
    path = SOURCE / category / kind
    modules = ("model", "workflow") if kind == "end_to_end" else ("model",)
    files = bundle(SHARED, category, modules, instruction=path / "prompts/instruction.md")
    if kind != "end_to_end":
        files["instruction.md"] += (SHARED / "protocol.md").read_bytes()
    files["instruction.md"] += ("\n```json\n" + json.dumps(public, indent=2) + "\n```\n").encode()
    name = public["case_id"]
    files["task.toml"] = (files["task.toml"].decode().replace("__TASK_NAME__", name)
                          .replace("__CASE_ID__", name).replace("__KIND__", kind)
                          .replace("__SPLIT__", "dev").encode())
    for folder in ("environment/simulator", "tests"):
        for src in ("simulators/common/__init__.py", "simulators/common/sweep.py"):
            files[f"{folder}/{src}"] = (ROOT / src).read_bytes()
        files[f"{folder}/private_case.json"] = (json.dumps(case, allow_nan=False) + "\n").encode()
    files["solution/solve.sh"] = (SHARED / "solution/solve.sh").read_bytes()
    files["solution/solve.py"] = (ROOT / "evaluation/sweep_baseline.py").read_bytes()
    if category == "resonator":
        files["solution/resonator_baseline.py"] = (ROOT / "evaluation/resonator_baseline.py").read_bytes()
    return files


def generate(check=False):
    if DEST.is_symlink() or DEST.parent.is_symlink():
        raise ValueError("Refusing symlinked output")
    if (ROOT / ".git").exists():
        subprocess.run(["git", "check-ignore", "-q", str(DEST / "probe")], cwd=ROOT, check=True)
        if subprocess.check_output(["git", "ls-files", str(DEST)], cwd=ROOT):
            raise ValueError("Refusing tracked output")
    if check:
        folder = DEST
    else:
        if DEST.exists():
            raise FileExistsError("Existing development set. Use --check to verify it.")
        DEST.parent.mkdir(exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix="sweeps-stage-", dir=DEST.parent))
    names = set()
    for case in cases():
        name = case["public"]["case_id"]
        names.add(name)
        task = folder / name
        files = package(case)
        if not check:
            write_task(task, files)
        if (task.is_symlink() or any(p.is_symlink() for p in task.rglob("*"))
                or {str(p.relative_to(task)) for p in task.rglob("*") if p.is_file()} != files.keys()):
            raise ValueError(f"Unexpected files in {name}")
        for key, content in files.items():
            p = task / key
            if (p.read_bytes() != content or (p.name == "private_case.json" and p.stat().st_mode & 0o077)
                    or (p.suffix == ".sh" and not p.stat().st_mode & 0o100)):
                raise ValueError(f"Package mismatch: {name}/{key}")
    if names != {p.name for p in folder.iterdir()}:
        raise ValueError("Unexpected development set")
    if not check:
        folder.rename(DEST)
    print(f"Verified {len(names)} synthetic development tasks in {DEST}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Only verify the existing task tree")
    generate(parser.parse_args().check)
