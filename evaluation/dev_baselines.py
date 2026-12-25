"""Dev-only baselines. Policy functions receive public observations only."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from simulators.multiqubit.environment import (
    CalibrationEnv, SYSTEM, THRESHOLD, VERIFY_SHOTS, VERSION, best_point,
    dumps, strict_loads, teacher_action,
)
from simulators.multiqubit.audit_dataset import check_observation
from simulators.multiqubit.build_dataset import digest
from tasks.pulse_calibration.multiqubit_flip import PUBLIC

POLICIES = ("initial", "amplitude", "teacher")
DEV = PUBLIC / "dev/benchmark.jsonl"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked_output(name):
    import re
    require(re.fullmatch(r"dev-[a-zA-Z0-9_-]+", name), "Use dev-<name> under outputs/")
    out = ROOT / "outputs" / name
    require(not out.is_symlink() and not out.parent.is_symlink(), "Symlinked result path")
    if (ROOT / ".git").exists():
        subprocess.run(["git", "check-ignore", "-q", str(out / "probe")], cwd=ROOT, check=True)
        require(not subprocess.check_output(["git", "ls-files", str(out)], cwd=ROOT), "Tracked output")
    return out


def load_dev(source):
    hashes = strict_loads((source / "sha256.json").read_bytes())

    def read(relative):
        data = (source / relative).read_bytes()
        require(sha256(data).hexdigest() == hashes[relative], f"Hash mismatch: {relative}")
        return list(map(strict_loads, data.splitlines()))

    rows = read("dev/benchmark.jsonl")
    require(sha256(DEV.read_bytes()).hexdigest() == hashes["dev/benchmark.jsonl"], "Wrong dev version")
    raw = read("dev/evaluator_private/cases.jsonl")
    cases = {row["case_id"]: row for row in raw}
    require(len(cases) == len(raw) == len(rows) == 270, "Expected 270 unique Dev cases")
    groups = Counter()
    devices = {}
    for i, row in enumerate(rows, 1):
        cid = row["case_id"]
        case = cases.pop(cid)
        snap = case["initial"]
        env = CalibrationEnv.restore(snap)
        require(case["split"] == "dev" and digest(["episode", snap["seed"]])[:24] == cid
                and digest(snap["device"]) == case["device_sha256"]
                and row["environment_version"] == VERSION and row["prompt"] == env.prompt()
                and row["prompt"][0]["content"] == SYSTEM and not env.terminal
                and not env.decisions and not env.search_actions, f"Invalid Dev case {i}")
        check_observation(env.public())
        groups[case["group_id"]] += 1
        require(devices.setdefault(case["device_sha256"], case["group_id"]) == case["group_id"],
                "Inconsistent device group")
        yield f"multiqubit-dev-{i:04d}", row, case
    require(len(devices) == len(groups) == 90 and set(groups.values()) == {3}, "Bad group count")


def required_review(obs):
    if obs["prerequisites"]["status"] != "ready":
        return "prerequisite_invalid"
    if obs["constraints"]["verification_shots_remaining"] < VERIFY_SHOTS:
        return "budget_insufficient"
    return ""


def policy(name, obs):
    if name == "teacher":
        return teacher_action(obs)
    require(name in POLICIES, "Unknown baseline")
    reason = required_review(obs)
    if reason:
        return dict(action="request_review", reason_code=reason)
    scans = obs["scans"]
    point = best_point(obs)
    anchor = point["control"]
    if name == "amplitude":
        # Same wide sweep / local refinement as teacher, without spectator compensation.
        if len(scans) == 1 and max(p["control"]["amplitude"] for p in scans[0]["points"]) < .60:
            values, shots = np.linspace(.12, .64, 13), 256
        elif len(scans) == 1 or len(scans[-1]["points"]) == 13:
            a = anchor["amplitude"]
            values, shots = np.linspace(max(.05, a-.065), min(.70, a+.065), 9), 512
        else:
            values = None
        if values is not None:
            return dict(action="scan", axis="amplitude", values=np.round(values, 7).tolist(),
                        anchor=anchor, shots_per_point=shots)
        if point["joint_success_rate"] < .89:
            return dict(action="request_review", reason_code="insufficient_evidence")
    return dict(action="submit", control=anchor, evidence_scan_ids=[s["scan_id"] for s in scans])


def direct(snapshot, name):
    """Compute physical success directly, independently of the verifier's score()."""
    start = time.perf_counter()
    env = CalibrationEnv.restore(snapshot)
    required = required_review(env.public())
    steps = []
    while not env.terminal:
        action = policy(name, env.public())
        outcome = env.step(dumps(action))
        require(outcome["status"] == action["action"], "Baseline emitted invalid action")
        steps.append(dict(action=action, outcome=outcome))
    status = outcome["status"]
    reason = action.get("reason_code", "")
    submitted = status == "submit"
    exact = None
    if submitted:
        observed, _ = env.sim.probabilities(action["control"])
        exact = float(observed[env.sim.expected_index])
    success = bool(submitted and outcome["accepted"] and exact >= THRESHOLD)
    review_ok = bool(required and status == "request_review" and reason == required)
    verification = VERIFY_SHOTS if submitted else 0
    return dict(population="review" if required else "calibration", required=required,
                status=status, reason=reason, scans=env.search_actions, initial_shots=env.initial_shots,
                search_shots=env.total_shots-env.initial_shots-verification,
                verification_shots=verification, total_shots=env.total_shots, submitted=int(submitted),
                accepted=int(outcome["accepted"]), exact=exact,
                lower95=outcome.get("joint_bounds_one_sided_95", [None])[0],
                false_accept=int(outcome["accepted"] and not success), success=int(success),
                correct_review=int(review_ok), passed=int(success or review_ok),
                direct_seconds=round(time.perf_counter()-start, 6)), steps
