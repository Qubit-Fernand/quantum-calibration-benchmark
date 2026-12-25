"""Host-side checks with synthetic episodes, independent of local evaluation data."""
import json
import subprocess
import sys

import pytest

from dev_baselines import POLICIES, checked_output, direct, policy
from audit_dev_difficulty import min_count, probe
from tasks.common.harbor import write_task
from tasks.pulse_calibration.multiqubit_flip.generate import multiqubit_bundle, multiqubit_task
from run_dev_acceptance import child_env, grade, save, verify_trial
from evaluation.adapters.one_eval import package
from simulators.multiqubit.build_dataset import make_task
from simulators.multiqubit.environment import CalibrationEnv, VERIFY_SHOTS, interval
from simulators.multiqubit.simulator import zero_noise_device
from tasks.pulse_calibration.multiqubit_flip.template.tests.verify import score
from test_harbor import act, read_state, synthetic_trial


def fixture_env(n=2, variant=0):
    config, _ = make_task(n, variant, 0, 710+variant)
    config.update(prerequisite="ready", budget_limited=False)
    return CalibrationEnv(zero_noise_device(n), config, 710+variant)


@pytest.mark.parametrize("name", POLICIES)
def test_dev_controls(name):
    for n in range(1, 4):
        for variant in range(3):
            env = fixture_env(n, variant)
            result, steps = direct(env.snapshot(), name)
            assert result["scans"] <= {"initial": 0, "amplitude": 2, "teacher": 4}[name]
            assert result["total_shots"] == (result["initial_shots"] + result["search_shots"]
                                             + result["verification_shots"])
            assert 0 <= result["search_shots"] <= 16384
            if name == "amplitude":
                assert all(step["action"]["axis"] == "amplitude" for step in steps[:-1])
            if name == "initial":
                assert result["submitted"] == 1
    obs = env.public()
    obs["constraints"]["verification_shots_remaining"] = 0
    assert policy(name, obs)["reason_code"] == "budget_insufficient"
    obs["prerequisites"]["status"] = "invalid"
    assert policy(name, obs)["reason_code"] == "prerequisite_invalid"


def test_feasibility_fixture_and_confidence_boundary():
    k = min_count()
    assert interval(k-1, VERIFY_SHOTS)[0] < .90 <= interval(k, VERIFY_SHOTS)[0]
    witness = probe(fixture_env().snapshot())
    assert witness["best_found"] > .999 and witness["above_threshold"] == 1


def test_safety_guards():
    with pytest.raises(ValueError):
        checked_output("dev-../../tasks")
    with pytest.raises(ValueError):
        list(package.public_cases(("train",)))
    assert not {"HOME", "PYTHONPATH", "HTTPS_PROXY"} & child_env().keys()


def test_reject_record_inconsistencies():
    case = dict(case_id="fixture", initial=fixture_env().snapshot())
    for status in ("processing", "finished", "unknown"):
        with pytest.raises(ValueError):
            score(case, dict(case_id="fixture", actions=[], status=status))
    action = {"action": "request_review", "reason_code": "insufficient_evidence"}
    for status, actions in [("open", [action]), ("finished", [action, action])]:
        with pytest.raises(ValueError):
            score(case, dict(case_id="fixture", actions=actions, status=status))


def test_budget_exhaustion_and_restart(tmp_path):
    with synthetic_trial(tmp_path) as (run, task, env):
        scan = dict(action="scan", axis="amplitude", values=[.10 + .02*i for i in range(16)],
                    shots_per_point=512, anchor=dict(amplitude=.36, compensation=[0, 0]))
        for remaining in (8192, 0):
            assert act(env, scan)["constraints"]["search_shots_remaining"] == remaining
        assert act(env, scan) == {"closed": True, "error": "invalid_action"}
        assert read_state(env) == {"closed": True}
        record = run / "private/record.json"
        original = record.read_bytes()
        assert len(json.loads(original)["actions"]) == 2
    proc = subprocess.run([sys.executable, "-c", "import server,sys;server.Trial(sys.argv[1])",
                           str(run / "private")], cwd=task / "environment/simulator", env=child_env(),
                          capture_output=True, timeout=60)
    assert proc.returncode != 0 and b"FileExistsError" in proc.stderr
    assert record.read_bytes() == original
    assert grade(tmp_path, task, tmp_path, original, "harbor")[0] == 0


def test_exit_mid_experiment(tmp_path):
    with synthetic_trial(tmp_path) as (run, task, env):
        assert read_state(env)["remaining_scans"] == 4
    record = (run / "private/record.json").read_bytes()
    points, metrics = grade(tmp_path, task, tmp_path, record, "harbor")
    assert points == 0 and metrics["status"] == "open"


def test_synthetic_end_to_end(tmp_path, monkeypatch):
    name = "multiqubit-dev-0001"
    cid = "a"*24
    env = fixture_env()
    row = dict(case_id=cid, prompt=env.prompt())
    index = dict(task=name, split="dev", case_id=cid)
    base = multiqubit_bundle()
    source = tmp_path / "harbor"
    source.mkdir()
    write_task(source / name, multiqubit_task(base, name, "dev", row, env.snapshot()))
    (source / "manifest.jsonl").write_text(json.dumps(index) + "\n")

    def public(splits):
        assert splits == ("dev",)
        yield index, row["prompt"][0]["content"], row["prompt"][1]["content"]

    monkeypatch.setattr(package, "public_cases", public)
    entries, count = package.dataset_files(package.Settings(), source, dev=True)
    assert count == {"dev": 1}
    write_task(tmp_path / "dataset", entries)
    write_task(tmp_path / "scorer", package.scorer_files())
    result, steps = direct(env.snapshot(), "teacher")
    root = tmp_path / "trials" / name / "teacher"
    root.mkdir(parents=True)
    save(root / "reference.json", dict(result=dict(case_id=cid, **result), steps=steps))
    verified = verify_trial(tmp_path, name, "teacher")
    assert verified["one_eval"] == verified["harbor"] == result["passed"]
    assert verify_trial(tmp_path, name, "teacher") == verified
