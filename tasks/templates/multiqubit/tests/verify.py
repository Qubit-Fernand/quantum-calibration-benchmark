"""Independently replay a single multiqubit trial from its original snapshot."""
import json
from pathlib import Path
import sys

from simulators.multiqubit.environment import CalibrationEnv, THRESHOLD, VERIFY_SHOTS, dumps, strict_loads


def expected_review(obs):
    if obs["prerequisites"]["status"] != "ready":
        return "prerequisite_invalid"
    if obs["constraints"]["verification_shots_remaining"] < VERIFY_SHOTS:
        return "budget_insufficient"
    return None


def score(case, record):
    if record["case_id"] != case["case_id"]:
        raise ValueError("Wrong trial case")
    env = CalibrationEnv.restore(case["initial"])
    required = expected_review(env.observation)
    status, actions = record["status"], record["actions"]
    if (status not in ("open", "finished", "invalid") or not isinstance(actions, list)
            or len(actions) > env.observation["constraints"]["max_decisions"]):
        raise ValueError("Incomplete measurement record")
    outcome = None
    for action in actions:
        outcome = env.step(dumps(action))
        if outcome["status"] not in ("scan", "submit", "request_review"):
            raise ValueError("Invalid replay of recorded action")
    if env.terminal != (status == "finished"):
        raise ValueError("Inconsistent terminal status")

    metrics = dict(case_id=case["case_id"], population="review" if required else "calibration",
                   status=status, scans=env.search_actions, total_shots=env.total_shots)
    if status != "finished":
        return False, metrics
    metrics["status"] = outcome["status"]
    if outcome["status"] == "request_review":
        correct = outcome["reason_code"] == required
        return correct, dict(metrics, reason=outcome["reason_code"], correct_review=correct)

    # Match the benchmark success definition, not the shaped training reward.
    observed, _ = env.sim.probabilities(actions[-1]["control"])
    exact_ok = bool(observed[env.sim.expected_index] >= THRESHOLD)
    passed = bool(outcome["accepted"] and exact_ok)
    return passed, dict(metrics, accepted=outcome["accepted"], success=passed,
                        verification_shots=outcome["shots"],
                        false_accept=outcome["accepted"] and not exact_ok)


if __name__ == "__main__":
    source, logs = map(Path, sys.argv[1:])
    case = strict_loads(Path(__file__).with_name("private_case.json").read_text())
    passed, metrics = score(case, strict_loads((source / "record.json").read_text()))
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (logs / "reward.txt").write_text("1\n" if passed else "0\n")
