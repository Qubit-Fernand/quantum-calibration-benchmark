"""Score the read-only sidecar record, never an agent-supplied answer."""
import json
from pathlib import Path
import sys


def score(record):
    state = record["state"]
    history = state["observation"]["history"]
    metrics = dict(status=record["status"], scans=state["search_actions"],
                   total_shots=state["initial_shots"] + sum(h["shots"] for h in history),
                   instrument_s=state["initial_time_s"] + sum(h["simulated_time_s"] for h in history))
    if record["status"] == "open":
        return False, dict(metrics, reason="no_terminal_action")
    if record["status"] == "invalid":
        return False, dict(metrics, reason=record["reason"])
    if record["status"] != "finished" or not state["terminated"]:
        raise ValueError("Incomplete simulator record")

    outcome = record["outcome"]
    action = outcome["action"]
    if not history or history[-1]["action"] != action or len(history) > 5:
        raise ValueError("Inconsistent action history")
    review_case = record["stratum"] in ("prerequisite_invalid", "budget_insufficient")
    if action["action"] == "request_review":
        reason = action["reason_code"]
        return review_case and reason == record["stratum"], dict(metrics, status="review", reason=reason)
    if action["action"] != "submit" or review_case:
        raise ValueError("Unexpected terminal action")

    # The simulator already acquired the independent blocks. Do not resample.
    check = outcome["verification"]
    error = abs(action["a_pi"] / record["truth"]["a_pi"] - 1)
    passed = check["accepted"] and check["blocks_acquired"] == 8 and error <= 0.02
    return passed, dict(metrics, status=check["status"], relative_error=error,
                        accepted=check["accepted"], verification_shots=check["shots"])


if __name__ == "__main__":
    source, logs = map(Path, sys.argv[1:])
    passed, metrics = score(json.loads((source / "record.json").read_text()))
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (logs / "reward.txt").write_text("1\n" if passed else "0\n")
