"""Build a reproducible local Agent Eval dataset and separate code scorer."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import zipfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from evaluation.adapters.one_eval.package import DATASET, ROOT, SCORER, Settings, dataset_files, scorer_files
from evaluation.adapters.one_eval.validate_package import inspect_packages, output_dir, validate


def write_zip(path, files):
    with zipfile.ZipFile(path, "x") as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name)  # Constant timestamp, no local filesystem metadata.
            entry.create_system = 3
            mode = 0o755 if name.endswith(".sh") else 0o644
            entry.external_attr = (stat.S_IFREG | mode) << 16
            archive.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)
    path.chmod(0o600)


def convert(settings, output_name="one-eval"):
    dest = output_dir(output_name)
    if (ROOT / ".git").exists():
        for name in (DATASET, SCORER, "report.json"):
            subprocess.run(["git", "check-ignore", "-q", str(dest / name)], cwd=ROOT, check=True)
        if subprocess.check_output(["git", "ls-files", str(dest)], cwd=ROOT):
            raise ValueError("Refusing tracked export directory")
    if dest.exists():
        report = validate(dest)
        if report["settings"] != asdict(settings):
            raise FileExistsError("Different settings. Use --output-name one-eval-<suffix>.")
        return report
    tasks, _ = dataset_files(settings)
    scorer = scorer_files()
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="one-eval-stage-", dir=dest.parent))
    write_zip(stage / DATASET, tasks)
    write_zip(stage / SCORER, scorer)
    report = inspect_packages(stage, settings)
    manifest = stage / "report.json"
    manifest.write_text(json.dumps(report, indent=2) + "\n")
    manifest.chmod(0o600)
    stage.rename(dest)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sandbox-image", default=Settings.sandbox_image)
    parser.add_argument("--scorer-slug", default=Settings.scorer_slug)
    parser.add_argument("--max-turns", type=int, default=Settings.max_turns)
    parser.add_argument("--output-name", default="one-eval", help="one-eval or one-eval-<suffix>")
    args = parser.parse_args()
    config = Settings(args.sandbox_image, args.scorer_slug, args.max_turns)
    print(json.dumps(convert(config, args.output_name), indent=2))
