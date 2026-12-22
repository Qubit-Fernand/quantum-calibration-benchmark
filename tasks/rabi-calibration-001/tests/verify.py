"""Replay the protected action log and perform independent validation once."""
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "benchmarks"))
import rabi_env as env


def score(record):
    status, actions = record["status"], record["actions"]
    if status not in ("open", "invalid", "finished") or not isinstance(actions, list) or len(actions) > 5:
        raise ValueError("Incomplete or invalid simulator record")
    case = json.loads((HERE / "case.json").read_text())
    state, truth = env.make_case(**case)
    # Reconstruct the same synthetic scans from the fixed case, with the
    # original action and budget checks. Never trust a supplied score or fit.
    for action in actions:
        outcome = env.execute(state, truth, case["seed"], env.d.dumps(action))
    if state["terminated"] != (status == "finished"):
        raise ValueError("Terminal status does not match the actions")
    history = state["observation"]["history"]
    metrics = dict(status=record["status"], scans=state["search_actions"],
                   total_shots=state["initial_shots"] + sum(h["shots"] for h in history),
                   instrument_s=state["initial_time_s"] + sum(h["simulated_time_s"] for h in history))
    if record["status"] == "open":
        return False, dict(metrics, reason="no_terminal_action")
    if record["status"] == "invalid":
        return False, dict(metrics, reason=record["reason"])

    action = outcome["action"]
    review_case = case["stratum"] in ("prerequisite_invalid", "budget_insufficient")
    if action["action"] == "request_review":
        reason = action["reason_code"]
        return review_case and reason == case["stratum"], dict(metrics, status="review", reason=reason)
    if action["action"] != "submit" or review_case:
        raise ValueError("Unexpected terminal action")

    check = outcome["verification"]
    error = abs(action["a_pi"] / truth["a_pi"] - 1)
    passed = check["accepted"] and check["blocks_acquired"] == 8 and error <= 0.02
    return passed, dict(metrics, status=check["status"], relative_error=error,
                        accepted=check["accepted"], verification_shots=check["shots"])


if __name__ == "__main__":
    source, logs = map(Path, sys.argv[1:])
    passed, metrics = score(json.loads((source / "record.json").read_text()))
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (logs / "reward.txt").write_text("1\n" if passed else "0\n")
