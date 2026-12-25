"""Public-only conversion from the multiqubit-v1 Harbor tree to Agent Eval."""
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re
from string import Template
import tomllib

from simulators.multiqubit.audit_dataset import check_observation
from simulators.multiqubit.environment import SYSTEM, VERSION, strict_loads

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HARBOR = ROOT / "tasks/templates/multiqubit"
PUBLIC = ROOT / "tasks/prompts/multiqubit-v1"
TASKS = ROOT / "tasks/harbor"
DATASET = "qcal-multiqubit-v1.zip"
SCORER = "qcal-multiqubit-v1-scorer.zip"
SPLITS = ("test_iid", "test_ood")


@dataclass(frozen=True)
class Settings:
    sandbox_image: str = "qcal"
    scorer_slug: str = "qcal-multiqubit-v1"
    max_turns: int = 200

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", self.scorer_slug):
            raise ValueError("Invalid scorer slug")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/@-]*", self.sandbox_image):
            raise ValueError("Invalid sandbox image")
        if type(self.max_turns) is not int or self.max_turns < 1:
            raise ValueError("max_turns must be a positive integer")


def local_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular file: {path.name}")
    return path.read_bytes()


def public_cases(splits=SPLITS):
    seen = set()
    for split in splits:
        if split not in (*SPLITS, "dev"):
            raise ValueError("Unexpected split")
        rows = local_file(PUBLIC / split / "benchmark.jsonl").splitlines()
        if len(rows) != 270:
            raise ValueError(f"Expected 270 cases for {split}")
        for i, raw in enumerate(rows, 1):
            row = strict_loads(raw)
            cid = row["case_id"]
            if cid in seen or not re.fullmatch("[0-9a-f]{24}", cid):
                raise ValueError(f"Invalid or duplicate ID in {split} row {i}")
            seen.add(cid)
            system, user = row["prompt"]
            if (row["environment_version"] != VERSION or system["role"] != "system"
                    or system["content"] != SYSTEM or user["role"] != "user"):
                raise ValueError(f"Unexpected prompt format in {split} row {i}")
            check_observation(strict_loads(user["content"]))
            name = f"multiqubit-{split.removeprefix('test_')}-{i:04d}"
            yield dict(task=name, split=split, case_id=cid), system["content"], user["content"]


def dataset_files(settings, tasks=TASKS, *, dev=False):
    """Never walk the Harbor tree or open a private snapshot."""
    if tasks.parent.is_symlink() or tasks.is_symlink():
        raise ValueError("Refusing symlinked Harbor root")
    cases = list(public_cases(("dev",)) if dev else public_cases())
    index = list(map(strict_loads, local_file(tasks / "manifest.jsonl").splitlines()))
    if index != [entry for entry, _, _ in cases]:
        raise ValueError("Harbor manifest differs from public splits")
    prompt = local_file(HARBOR / "instruction.md").decode()
    harbor = local_file(HARBOR / "task.toml").decode()
    template = Template(local_file(HERE / "task.toml.template").decode())
    shared = {name: local_file(HERE / name) for name in ("tests/test.sh", "tests/verify.py")}
    files = {}
    for entry, system, observation in cases:
        name, split, cid = entry["task"], entry["split"], entry["case_id"]
        directory = tasks / name
        source = (harbor.replace("__TASK_NAME__", name).replace("__SPLIT__", split)
                  .replace("__CASE_ID__", cid))
        instruction = prompt.replace("__SYSTEM__", system).replace("__OBSERVATION__", observation)
        if (directory.is_symlink() or local_file(directory / "task.toml") != source.encode()
                or local_file(directory / "instruction.md") != instruction.encode()):
            raise ValueError(f"Harbor task differs from public inputs: {name}")
        spec = tomllib.loads(source)
        meta = spec["metadata"]
        config = template.substitute(
            name=json.dumps(name), category=json.dumps(meta["category"]),
            tags=json.dumps(meta["tags"] + [split]),
            agent_timeout=int(spec["agent"]["timeout_sec"]),
            verifier_timeout=int(spec["verifier"]["timeout_sec"]),
            sandbox_image=json.dumps(settings.sandbox_image),
            scorer_slug=json.dumps(settings.scorer_slug), max_turns=settings.max_turns)
        task = {**shared, "instruction.md": instruction.encode(), "task.toml": config.encode(),
                "expected.json": (json.dumps({"case_id": cid}) + "\n").encode()}
        files.update({f"{name}/{key}": value for key, value in task.items()})
    return files, dict(Counter(row["split"] for row in index))


def scorer_files():
    sources = {"scorer.py": HERE / "scorer/scorer.py",
               "requirements.txt": HERE / "scorer/requirements.txt",
               "qcal_verify.py": HARBOR / "tests/verify.py"}
    for name in ("simulators/__init__.py", "simulators/multiqubit/__init__.py",
                 "simulators/multiqubit/environment.py", "simulators/multiqubit/simulator.py"):
        sources[name] = ROOT / name
    return {name: local_file(path) for name, path in sources.items()}
