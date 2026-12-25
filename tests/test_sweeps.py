"""Run generated development tasks via the real local client and file-only verifier."""
from collections import Counter
import json
import subprocess
import tomllib

import pytest

from simulators.common.sweep import Sweep, InvalidAction, score
from tasks.generate_sweeps import cases, package
from tasks.common.harbor import write_task
from test_harbor import running_trial, grade, read_state, act


CASES = list(cases())


def test_inventory():
    assert Counter(c["public"]["category"] for c in CASES) == {
        "resonator": 12, "spectroscopy": 6, "readout": 3}
    assert len({c["public"]["case_id"] for c in CASES}) == 21
    assert len({c["scan_seed"] for c in CASES} | {c["verification_seed"] for c in CASES}) == 42


@pytest.mark.parametrize("case", CASES, ids=[c["public"]["case_id"] for c in CASES])
def test_sweep_reference_trial(case, tmp_path):
    name = case["public"]["case_id"]
    files = package(case)
    assert tomllib.loads(files["task.toml"].decode())["metadata"]["case_id"] == name
    assert b"scan_seed" not in files["instruction.md"]
    assert not any("private_case" in key for key in files if key.startswith("solution/"))
    task = tmp_path / name
    write_task(task, files)
    (tmp_path / "private").mkdir()
    with running_trial(tmp_path, task) as trial:
        env = trial[2]
        view = read_state(env)
        assert view == dict(**case["public"], remaining=case["public"]["budget"], history=[])
        subprocess.run([task / "solution/solve.sh"], check=True, env=env, timeout=60)
        assert act(env, {"action": "submit", "answer": [0]})["error"] == "episode_terminated"
        reward, metrics = grade(trial)
        assert reward == 1, metrics
        assert 1 <= metrics["points"] <= view["budget"]
        assert metrics["case_id"] == name
        if view["kind"] == "end_to_end":
            assert metrics["calibrated"] == 6
            assert len(metrics["calibration_table"]) == 6
            assert all(ch["fine_evidence"] and ch["power_evidence"] for ch in metrics["channels"])
        if view["kind"] == "optimization":
            assert metrics["verification_shots"] == 8192
            assert metrics["accuracy"] >= 0.945


def test_invalid_scans_and_budget():
    env = Sweep(next(c for c in CASES if c["public"]["kind"] == "f01"))
    for text in ['{"action":"scan","points":[[NaN]]}', '{"action":"scan","points":[[5800]]}',
                 '{"action":"scan","points":[]}', '{"action":"scan","points":[[true]]}',
                 '{"action":"scan","action":"submit","answer":[1]}',
                 '{"action":"submit","answer":[1,2,3,4,5,6]}']:
        with pytest.raises(InvalidAction):
            env.apply(text)
    assert env.remaining == 180 and env.history == []
    for _ in range(2):
        env.apply(json.dumps({"action": "scan", "points": [[5000]] * 90}))
    with pytest.raises(InvalidAction):
        env.apply('{"action":"scan","points":[[5000]]}')
    power = Sweep(next(c for c in CASES if c["public"]["kind"] == "punchout"))
    with pytest.raises(InvalidAction):
        power.apply('{"action":"scan","points":[[7292,-39]]}')


@pytest.mark.parametrize("case", [c for c in CASES if c["level"] == 0
                                  and c["public"]["kind"] != "end_to_end"],
                         ids=lambda c: c["public"]["kind"])
def test_replay_rejects_wrong_answers(case):
    spec = case["public"]
    point = [axis["min"] for axis in spec["axes"]]
    answer = [0] * spec["answer_size"]
    if spec["kind"] == "f02":
        answer = [case["device"]["center"]]  # Half the transition frequency.
    if spec["kind"] == "optimization":
        answer = point
    scan = dict(action="scan", points=[point])
    record = dict(status="finished", case_id=spec["case_id"],
                  actions=[scan, dict(action="submit", answer=answer)])
    assert not score(case, record)[0]
    assert not score(case, dict(record, status="open", actions=[scan]))[0]
    with pytest.raises(ValueError):
        score(case, dict(record, case_id="other"))
    with pytest.raises(InvalidAction):
        score(case, dict(record, actions=record["actions"]+[scan]))
