"""Host-side integration checks with the same scripts used in the containers."""
from contextlib import contextmanager
import json
import os
import shutil
import subprocess
import sys
from urllib.request import urlopen

import pytest

from tasks.common.harbor import write_task
from tasks.pulse_calibration.power_rabi.generate import TASK, prepare
from tasks.pulse_calibration.multiqubit_flip.generate import multiqubit_bundle, multiqubit_task
from simulators.multiqubit.build_dataset import make_task
from simulators.multiqubit.environment import CalibrationEnv
from simulators.multiqubit.simulator import zero_noise_device


@contextmanager
def running_trial(run, task):
    work = task / "environment"
    env = dict(os.environ, QCAL_CLIENT_DIR=str(work / "client"),
               QCAL_RECORD_DIR=str(run / "private"), QCAL_LOG_DIR=str(run / "logs"))
    # Use a random loopback port and the staged simulator sources only.
    server = subprocess.Popen(
        [sys.executable, "-u", "-c",
         "import server, sys; server.serve(('127.0.0.1', 0), sys.argv[1])", str(run / "private")],
        cwd=work / "simulator", env=env, stdout=subprocess.PIPE, text=True)
    try:
        port = int(server.stdout.readline())
        env["QCAL_URL"] = f"http://127.0.0.1:{port}"
        yield run, task, env
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.fixture
def staged(tmp_path):
    run = prepare(tmp_path)
    with running_trial(run, run / TASK) as trial:
        yield trial


def read_state(env):
    with urlopen(env["QCAL_URL"] + "/state", timeout=10) as r:
        return json.load(r)


def act(env, data):
    proc = subprocess.run([sys.executable, env["QCAL_CLIENT_DIR"] + "/measurement.py", "act"],
                          env=env, input=json.dumps(data), capture_output=True, text=True,
                          timeout=60)
    return json.loads(proc.stdout)


def grade(staged):
    run, task, env = staged
    # Mirror Harbor's file-only handoff. No simulator working directory is shared.
    transferred = run / "transferred"
    transferred.mkdir(exist_ok=True)
    shutil.copyfile(run / "private/record.json", transferred / "record.json")
    subprocess.run([task / "tests/test.sh"], env=dict(env, QCAL_RECORD_DIR=str(transferred)),
                   check=True, timeout=60)
    logs = run / "logs"
    return int((logs / "reward.txt").read_text()), json.loads((logs / "metrics.json").read_text())


def test_oracle_and_lock(staged):
    run, task, env = staged
    view = read_state(env)
    assert set(view) == {"observation", "search_actions", "decisions_remaining"}
    assert view["decisions_remaining"] == 5
    assert not {"seed", "truth", "stratum", "reward"} & view["observation"].keys()
    subprocess.run([task / "solution/solve.sh"], check=True, env=env, timeout=120)
    assert read_state(env) == {"closed": True}
    path = run / "private/record.json"
    before = path.read_bytes()
    record = json.loads(before)
    assert set(record) == {"actions", "status"}
    assert record["status"] == "finished"
    assert [a["action"] for a in record["actions"]] == ["scan", "submit"]
    assert not any(k in record for k in ("state", "truth", "seed", "verification", "outcome"))
    assert act(env, {"action": "request_review", "reason_code": "model_mismatch"}) == {
        "closed": True, "error": "episode_terminated"}
    assert path.read_bytes() == before
    reward, metrics = grade(staged)
    assert reward == 1 and metrics["relative_error"] <= .02
    assert metrics["relative_error"] == pytest.approx(.00919, abs=.0001)
    assert metrics["scans"] == 1 and metrics["verification_shots"] == 8192
    assert metrics["total_shots"] == 5 * 256 + 16 * 128 + 8192
    print(metrics)


def test_invalid_budget_and_no_submission(staged):
    run, task, env = staged
    assert grade(staged)[0] == 0
    result = act(env, {"action": "scan", "amplitudes": [i/10 for i in range(10)],
                       "shots_per_point": 512})
    assert result == {"closed": True, "error": "search_budget_exceeded"}
    assert grade(staged)[0] == 0
    assert read_state(env) == {"closed": True}


def test_unqualified_submission(staged):
    _, _, env = staged
    result = act(env, {"action": "submit", "a_pi": .35, "evidence_scan_ids": ["scan-001"]})
    assert result == {"closed": True}
    reward, metrics = grade(staged)
    assert reward == 0 and metrics["verification_shots"] == 0


def test_missing_record_is_a_fault(tmp_path):
    run = prepare(tmp_path)
    env = dict(os.environ, QCAL_RECORD_DIR=str(run / "private"), QCAL_LOG_DIR=str(run / "logs"))
    proc = subprocess.run([run / TASK / "tests/test.sh"], env=env, capture_output=True)
    assert proc.returncode != 0 and not (run / "logs/reward.txt").exists()


def test_staged_case_and_dependencies(tmp_path):
    task = prepare(tmp_path) / TASK
    simulator = task / "environment/simulator"
    assert (simulator / "case.json").read_bytes() == (task / "tests/case.json").read_bytes()
    assert not (task / "solution/case.json").exists()
    assert not list(task.rglob("docker-compose.yaml"))
    for folder in (simulator, task / "tests", task / "solution"):
        package = folder / "simulators/singlequbit_rabi"
        assert {p.name for p in package.iterdir()} == {
            "__init__.py", "rabi_env.py", "rabi_demo.py", "rabi_overdispersed.py", "rabi_power.py"
        }
        assert not (folder / "simulators/multiqubit").exists()


def test_verifier_rejects_actions_after_terminal(tmp_path):
    run = prepare(tmp_path)
    action = {"action": "request_review", "reason_code": "model_mismatch"}
    record = {"status": "finished", "actions": [action, action], "reward": 1}
    (run / "private/record.json").write_text(json.dumps(record))
    env = dict(os.environ, QCAL_RECORD_DIR=str(run / "private"), QCAL_LOG_DIR=str(run / "logs"))
    proc = subprocess.run([run / TASK / "tests/test.sh"], env=env, capture_output=True, timeout=60)
    assert proc.returncode != 0 and b"episode_terminated" in proc.stderr
    assert not (run / "logs/reward.txt").exists()


def synthetic_trial(tmp_path, *, prerequisite="ready", limited=False):
    # Never exercise a policy on the actual IID/OOD holdouts in CI.
    seed = 710
    config, _ = make_task(2, 0, 0, seed)
    config.update(prerequisite=prerequisite, budget_limited=limited)
    env = CalibrationEnv(zero_noise_device(2), config, seed)
    row = {"case_id": "synthetic", "prompt": env.prompt()}
    files = multiqubit_task(multiqubit_bundle(),
                            "sample", "synthetic", row, env.snapshot())
    (tmp_path / "private").mkdir()
    task = tmp_path / "sample"
    write_task(task, files)
    return running_trial(tmp_path, task)


def test_multiqubit_scan_and_independent_submission(tmp_path):
    with synthetic_trial(tmp_path) as trial:
        run, task, env = trial
        view = read_state(env)
        assert json.loads((task / "instruction.md").read_text().split("```json\n")[1].split("```")[0]) == view
        assert not {"device", "seed", "truth", "reward"} & view.keys()
        control = {"amplitude": .36, "compensation": [0, 0]}
        updated = act(env, {"action": "scan", "axis": "compensation_q1", "anchor": control,
                            "values": [-.2, -.1, 0., .1, .2], "shots_per_point": 128})
        assert updated["remaining_scans"] == 3
        assert updated["constraints"]["search_shots_remaining"] == 16384 - 640
        submit = {"action": "submit", "control": control, "evidence_scan_ids": ["scan-001"]}
        assert act(env, submit) == {"closed": True}
        assert act(env, submit)["error"] == "episode_terminated"
        record = run / "private/record.json"
        logged = json.loads(record.read_bytes())
        assert set(logged) == {"status", "case_id", "actions"}
        reward, metrics = grade(trial)
        assert reward == 1 and metrics["verification_shots"] == 4096 and metrics["scans"] == 1
        assert metrics["population"] == "calibration"
        logged["case_id"] = "other"
        record.write_text(json.dumps(logged))
        with pytest.raises(subprocess.CalledProcessError):
            grade(trial)


@pytest.mark.parametrize("prerequisite,limited,reason,expected", [
    ("ready", True, "budget_insufficient", 1),
    ("invalid", False, "prerequisite_invalid", 1),
    ("invalid", False, "model_mismatch", 0),
    ("ready", False, "insufficient_evidence", 0),
])
def test_multiqubit_review(tmp_path, prerequisite, limited, reason, expected):
    with synthetic_trial(tmp_path, prerequisite=prerequisite, limited=limited) as trial:
        assert act(trial[2], {"action": "request_review", "reason_code": reason}) == {"closed": True}
        reward, metrics = grade(trial)
        assert reward == expected
        assert metrics["population"] == ("review" if limited or prerequisite == "invalid" else "calibration")


def test_multiqubit_invalid_scan_locks_without_reward(tmp_path):
    with synthetic_trial(tmp_path) as trial:
        assert act(trial[2], {"action": "scan"}) == {"closed": True, "error": "invalid_action"}
        assert read_state(trial[2]) == {"closed": True}
        assert grade(trial)[0] == 0
