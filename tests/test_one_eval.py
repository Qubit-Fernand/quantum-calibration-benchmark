"""Offline adapter tests. No private dataset or platform account is needed."""
import json
import os
import subprocess
import zipfile

import pytest

from evaluation.adapters.one_eval import package
from evaluation.adapters.one_eval.convert_tasks import write_zip
from evaluation.adapters.one_eval.validate_package import check_zip, output_dir
from simulators.multiqubit.build_dataset import make_task
from simulators.multiqubit.environment import CalibrationEnv
from simulators.multiqubit.simulator import zero_noise_device

CID = "a" * 24
NAME = "multiqubit-iid-0001"


@pytest.fixture
def sample(tmp_path, monkeypatch):
    config, _ = make_task(2, 0, 0, 710)
    config.update(prerequisite="ready", budget_limited=False)
    env = CalibrationEnv(zero_noise_device(2), config, 710)
    system, user = (p["content"] for p in env.prompt())
    entry = dict(task=NAME, split="test_iid", case_id=CID)
    monkeypatch.setattr(package, "public_cases", lambda: [(entry, system, user)])
    root = tmp_path / "harbor"
    task = root / NAME
    (task / "tests").mkdir(parents=True)
    (root / "manifest.jsonl").write_text(json.dumps(entry) + "\n")
    (task / "task.toml").write_text((package.HARBOR / "task.toml").read_text()
        .replace("__TASK_NAME__", NAME).replace("__CASE_ID__", CID).replace("__SPLIT__", "test_iid"))
    (task / "instruction.md").write_text((package.HARBOR / "instruction.md").read_text()
        .replace("__SYSTEM__", system).replace("__OBSERVATION__", user))
    case = task / "tests/private_case.json"
    case.write_text(json.dumps({"case_id": CID, "initial": env.snapshot()}))
    return root


def test_allowlist_and_determinism(sample, tmp_path):
    settings = package.Settings("demo", "demo-score", 42)
    files, counts = package.dataset_files(settings, sample)
    assert counts == {"test_iid": 1}
    assert set(files) == {f"{NAME}/{path}" for path in (
        "task.toml", "instruction.md", "expected.json", "tests/test.sh", "tests/verify.py")}
    assert json.loads(files[f"{NAME}/expected.json"]) == {"case_id": CID}
    first, second = tmp_path / "a.zip", tmp_path / "b.zip"
    write_zip(first, files)
    write_zip(second, dict(reversed(files.items())))
    assert first.read_bytes() == second.read_bytes()
    check_zip(first.read_bytes(), files, settings)
    with zipfile.ZipFile(second, "a") as archive:
        archive.writestr(f"{NAME}/tests/private_case.json", b"unexpected")
    with pytest.raises(ValueError, match="unexpected"):
        check_zip(second.read_bytes(), files, settings)


@pytest.mark.parametrize("path", ["manifest.jsonl", f"{NAME}/instruction.md", f"{NAME}/task.toml"])
def test_refuse_modified_input(sample, path):
    with (sample / path).open("a") as handle:
        handle.write("{}\n")
    with pytest.raises(ValueError):
        package.dataset_files(package.Settings(), sample)


def test_refuse_unsafe_output():
    with pytest.raises(ValueError):
        output_dir("one-eval-../../tasks")


def test_standalone_replay(sample, tmp_path):
    files, _ = package.dataset_files(package.Settings(), sample)
    for folder, entries in [("dataset", files), ("scorer", package.scorer_files())]:
        path = tmp_path / (folder + ".zip")
        write_zip(path, entries)
        with zipfile.ZipFile(path) as archive:
            archive.extractall(tmp_path / folder)
    artifacts = tmp_path / "artifacts"
    (artifacts / "output").mkdir(parents=True)
    record = artifacts / "output/record.json"
    logs = tmp_path / "logs"
    env = dict(os.environ, QCAL_SCORER_DIR=str(tmp_path / "scorer"),
               QCAL_PRIVATE_CASE=str(sample / NAME / "tests/private_case.json"),
               QCAL_ARTIFACTS_DIR=str(artifacts), QCAL_LOG_DIR=str(logs))
    script = tmp_path / "dataset" / NAME / "tests/test.sh"

    def run():
        return subprocess.run(["sh", str(script)], cwd=tmp_path, env=env, capture_output=True)

    assert b"Missing or unsafe" in run().stderr
    record.write_text(json.dumps(dict(case_id=CID, status="open", actions=[])))
    assert run().returncode == 0 and (logs / "reward.txt").read_text() == "0\n"
    submit = {"action": "submit", "control": {"amplitude": .36, "compensation": [0, 0]},
              "evidence_scan_ids": ["scan-000"]}
    trial = dict(case_id=CID, status="finished", actions=[submit])
    record.write_text(json.dumps(trial))
    outcome = run()
    assert outcome.returncode == 0, outcome.stderr
    assert (logs / "reward.txt").read_text() == "1\n"
    assert json.loads((logs / "metrics.json").read_text())["verification_shots"] == 4096
    record.write_text(json.dumps(dict(trial, case_id="b" * 24)))
    assert b"Wrong trial case" in run().stderr
    (script.parents[1] / "expected.json").write_text(json.dumps({"case_id": "b" * 24}))
    assert b"Wrong verifier snapshot" in run().stderr


def test_scorer_rejects_untrusted_or_interrupted_record(sample, tmp_path):
    """An interrupted write is an infrastructure error and a symlink is not evidence."""
    from tasks.common.harbor import write_task
    import sys

    scorer = tmp_path / "scorer"
    write_task(scorer, package.scorer_files())
    folder = tmp_path / "artifacts/output"
    folder.mkdir(parents=True)
    record = folder / "record.json"
    record.write_text(json.dumps(dict(case_id=CID, status="processing", actions=[])))
    link = tmp_path / "linked"
    link.mkdir()
    (link / "output").symlink_to(folder, target_is_directory=True)
    env = dict(os.environ, QCAL_PRIVATE_CASE=str(sample / NAME / "tests/private_case.json"))
    code = """
import sys
sys.path.insert(0, sys.argv[1])
from scorer import score
for path, reason in [(sys.argv[2], 'Incomplete measurement record'),
                     (sys.argv[3], 'Missing or unsafe measurement record')]:
    try:
        score('I passed', {'case_id':'a'*24}, {'artifacts_dir':path})
    except ValueError as exc:
        assert reason in str(exc)
    else:
        raise AssertionError('Accepted incomplete or untrusted artifact')
"""
    subprocess.run([sys.executable, "-I", "-c", code, scorer, folder.parent, link],
                   env=env, cwd=tmp_path, check=True, timeout=60)
