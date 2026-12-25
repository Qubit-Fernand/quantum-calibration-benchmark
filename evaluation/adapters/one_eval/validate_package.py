"""Validate a local one-eval export against Harbor and public sources, offline."""
import argparse
from dataclasses import asdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import sys
import tomllib
import zipfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from evaluation.adapters.one_eval.package import (
    DATASET, ROOT, SCORER, Settings, dataset_files, local_file, scorer_files, strict_loads,
)


def output_dir(name):
    if not re.fullmatch(r"one-eval(?:-[a-zA-Z0-9_-]+)?", name):
        raise ValueError("Use one-eval or one-eval-<suffix> under outputs/")
    path = ROOT / "outputs" / name
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("Refusing symlinked output")
    return path


def check_config(name, raw, settings):
    doc = tomllib.loads(raw.decode())
    task, config = doc["task"], doc["config"]
    if (task["name"] != name or task["eval_type"] != "sandbox"
            or config["expected"] != "expected.json"
            or config["agent_timeout"] != 7200 or config["verifier_timeout"] != 120
            or config["max_turns"] != settings.max_turns
            or config["sandbox_image"] != settings.sandbox_image
            or [a["source"] for a in config["artifacts"]] != ["output"]
            or config["default_pass_policy"] != {"mode": "weighted-score", "pass_threshold": 1.0}
            or config["default_scorers"] != [{"scorer_slug": settings.scorer_slug,
                                               "weight": 1.0, "include_trajectory": False}]):
        raise ValueError(f"Invalid Agent Eval configuration: {name}")


def check_zip(data, expected, settings=None):
    """Check names, modes, lengths, CRC and contents without extracting anything."""
    with zipfile.ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names) != len(expected) or set(names) != expected.keys() or archive.comment:
            raise ValueError("Missing, duplicate or unexpected ZIP entries")
        for item in archive.infolist():
            path = item.filename
            source = expected[path]
            mode = item.external_attr >> 16
            if (not stat.S_ISREG(mode) or item.extra or item.comment
                    or (path.endswith(".sh") and not mode & 0o100)
                    or item.file_size != len(source) or archive.read(item) != source):
                raise ValueError(f"Invalid ZIP entry: {path}")
            if settings and path.endswith("/task.toml"):
                check_config(path.split("/")[0], source, settings)
    return {"files": len(expected), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def inspect_packages(directory, settings):
    tasks, counts = dataset_files(settings)
    packages = {DATASET: check_zip(local_file(directory / DATASET), tasks, settings),
                SCORER: check_zip(local_file(directory / SCORER), scorer_files())}
    return {"tasks": sum(counts.values()), "splits": counts, "settings": asdict(settings),
            "packages": packages}


def validate(directory):
    report = strict_loads(local_file(directory / "report.json"))
    if report != inspect_packages(directory, Settings(**report["settings"])):
        raise ValueError("Export report mismatch")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-name", default="one-eval")
    args = parser.parse_args()
    print(json.dumps(validate(output_dir(args.output_name)), indent=2))
