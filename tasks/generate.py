"""Convert only the two original multiqubit test splits into local Harbor tasks."""
import argparse
from collections import Counter
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tasks.prepare_harbor import ROOT, bundle, write_task
from simulators.multiqubit.audit_dataset import check_observation
from simulators.multiqubit.build_dataset import digest
from simulators.multiqubit.environment import CalibrationEnv, VERSION, dumps, strict_loads

PUBLIC = ROOT / "tasks/prompts/multiqubit-v1"
OUTPUT = ROOT / "tasks/harbor"
SPLITS = ("test_iid", "test_ood")


def matched_cases(private_root):
    hashes = strict_loads((private_root / "sha256.json").read_text())
    seen = set()
    for split in SPLITS:
        public_file = f"{split}/benchmark.jsonl"
        private_file = f"{split}/evaluator_private/cases.jsonl"
        public = (PUBLIC / public_file).read_bytes()
        private = (private_root / private_file).read_bytes()
        for path, data in ((public_file, public), (private_file, private)):
            if hashlib.sha256(data).hexdigest() != hashes[path]:
                raise ValueError(f"Source checksum mismatch: {path}")
        cases = {}
        for row in map(strict_loads, private.splitlines()):
            cid, state = row["case_id"], row["initial"]
            if (row["split"] != split or cid in cases or cid in seen
                    or digest(["episode", state["seed"]])[:24] != cid
                    or digest(state["device"]) != row["device_sha256"]):
                raise ValueError(f"Duplicate or inconsistent private case in {split}")
            cases[cid] = state
        if len(cases) != 270:
            raise ValueError(f"Expected 270 cases in {split}")
        for i, row in enumerate(map(strict_loads, public.splitlines()), 1):
            cid = row["case_id"]
            state = cases.pop(cid)
            env = CalibrationEnv.restore(state)
            if (row["environment_version"] != VERSION or env.terminal or env.decisions
                    or env.search_actions or env.prompt() != row["prompt"]):
                raise ValueError(f"Initial observation mismatch: {split} row {i}")
            check_observation(env.public())
            seen.add(cid)
            name = f"multiqubit-{split.removeprefix('test_')}-{i:04d}"
            yield name, split, row, state
        if cases:
            raise ValueError(f"Missing public cases in {split}")


def multiqubit_task(base, name, split, row, state):
    files = base.copy()
    system, observation = row["prompt"]
    files["instruction.md"] = (base["instruction.md"].decode()
        .replace("__SYSTEM__", system["content"])
        .replace("__OBSERVATION__", observation["content"]).encode())
    files["task.toml"] = (base["task.toml"].decode()
        .replace("__TASK_NAME__", name).replace("__CASE_ID__", row["case_id"])
        .replace("__SPLIT__", split).encode())
    # No other device metadata, split manifest or teacher trajectories are packaged.
    case = dumps({"case_id": row["case_id"], "initial": state}).encode()
    files["environment/simulator/private_case.json"] = files["tests/private_case.json"] = case
    return files


def check_task(directory, files):
    actual = {str(p.relative_to(directory)) for p in directory.rglob("*") if p.is_file()}
    if actual != files.keys():
        raise ValueError(f"Unexpected package contents in {directory.name}")
    for name, data in files.items():
        path = directory / name
        if path.is_symlink() or path.read_bytes() != data:
            raise ValueError(f"Content mismatch: {directory.name}/{name}")
        if path.name == "private_case.json" and path.stat().st_mode & 0o077:
            raise ValueError(f"Private case permissions too broad in {directory.name}")
        if name.endswith(".sh") and not os.access(path, os.X_OK):
            raise ValueError(f"Missing executable flag: {directory.name}/{name}")


def convert(private_root, check=False):
    if OUTPUT.parent.is_symlink() or OUTPUT.is_symlink() or (ROOT / ".harbor").is_symlink():
        raise ValueError("Use local directories for private tasks and staging")
    if (ROOT / ".git").exists():
        for name in ("tasks/harbor/probe/task.toml", ".harbor/probe/task.toml"):
            subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT, check=True)
        if subprocess.check_output(["git", "ls-files", "tasks/harbor", ".harbor"], cwd=ROOT):
            raise ValueError("Refusing to write to a tracked output tree")
    if not check and OUTPUT.exists() and any(OUTPUT.iterdir()):
        raise FileExistsError("tasks/harbor/ already populated. Use --check or move it aside first.")
    cases = list(matched_cases(private_root))
    base = bundle("multiqubit", "multiqubit", ("environment", "simulator"))
    dest = OUTPUT
    if not check:
        (ROOT / ".harbor").mkdir(exist_ok=True)
        dest = Path(tempfile.mkdtemp(prefix="batch-", dir=ROOT / ".harbor"))
        # Keep the generated tree ignored even if the outer ignore rules change.
        (dest / ".gitignore").write_text("*\n")
    index = []
    for name, split, row, state in cases:
        files = multiqubit_task(base, name, split, row, state)
        if not check:
            write_task(dest / name, files)
        check_task(dest / name, files)
        index.append(dumps(dict(task=name, split=split, case_id=row["case_id"])))
    manifest = "\n".join(index) + "\n"
    if not check:
        (dest / "manifest.jsonl").write_text(manifest)
    expected = {c[0] for c in cases} | {"manifest.jsonl", ".gitignore"}
    if (dest / "manifest.jsonl").read_text() != manifest or {p.name for p in dest.iterdir()} != expected:
        raise ValueError("Task index or directory mismatch")
    if not check:
        dest.rename(OUTPUT)
    print("Verified", dict(Counter(c[1] for c in cases)), "in", OUTPUT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True,
                        help="Original local dataset root containing sha256.json and both test splits")
    parser.add_argument("--check", action="store_true", help="Validate existing tasks without writing")
    args = parser.parse_args()
    convert(args.private_root, args.check)
