"""Exercise evidence ordering, power dependence, and per-channel grading."""
from copy import deepcopy
import json

import pytest

from evaluation.sweep_baseline import solve
from simulators.common.sweep import InvalidAction, make_sweep, score
from simulators.resonator.model import REFERENCE_POWER, resonance
from tasks.generate_sweeps import cases


CHIPS = [case for case in cases() if case["public"]["kind"] == "end_to_end"]


@pytest.fixture(scope="module")
def trace():
    env = make_sweep(CHIPS[0])
    actions = []

    def measure(text=None):
        if text:
            actions.append(env.apply(text))
        return env.view()

    table = solve(measure)
    actions.append(dict(action="submit", answer=table))
    return dict(**env.identity, status="finished", actions=actions)


def test_punchout_directions_and_unchanged_device():
    shifts = []
    for case in CHIPS:
        for mode in case["device"]["modes"]:
            shifts.append(resonance(mode, -22)[0] - resonance(mode, REFERENCE_POWER)[0])
    assert all(delta < 0 for delta in shifts[:6])
    assert max(shifts) > 0
    env = make_sweep(CHIPS[0])
    original = deepcopy(env.device)
    env.apply('{"action":"scan","stage":"discovery","points":[[7292]]}')
    assert env.device == original
    assert len(env.history[0]["values"][0]) == 2
    assert "device" not in env.view()


def test_candidates_need_a_scan_and_local_window(trace):
    env = make_sweep(CHIPS[0])
    power = next(a for a in trace["actions"] if a.get("stage") == "punchout")
    with pytest.raises(InvalidAction, match="discovery_evidence"):
        env.apply(json.dumps(power))
    for action in trace["actions"]:
        if action.get("stage") != "discovery":
            break
        env.apply(json.dumps(action))
    with pytest.raises(InvalidAction, match="outside_candidate"):
        env.apply(json.dumps(dict(power, points=[[7220, -44]])))
    with pytest.raises(InvalidAction):
        env.apply(json.dumps(dict(power, candidates_mhz=[7290]*6)))
    with pytest.raises(InvalidAction):
        env.apply(json.dumps(dict(power, points=[[7292, -39]])))


def test_correct_table_alone_is_insufficient(trace):
    assert score(CHIPS[0], trace)[0]
    for stage in ["punchout", "fitting"]:
        actions = [a for a in trace["actions"] if a.get("stage") not in
                   (["punchout", "fitting"] if stage == "punchout" else ["fitting"])]
        ok, metrics = score(CHIPS[0], dict(trace, actions=actions))
        assert not ok and metrics["calibrated"] == 0
        assert metrics["calibration_table"] is None


def test_fine_scan_must_follow_power_scan(trace):
    rec = deepcopy(trace)
    scans = rec["actions"]
    # Keep the candidates and first power slice but move the final fine scans
    # before all remaining power evidence.
    start = next(i for i, a in enumerate(scans) if a.get("stage") == "punchout") + 1
    end = next(i for i, a in enumerate(scans) if a.get("stage") == "fitting")
    rec["actions"] = scans[:start] + scans[end:-1] + scans[start:end] + scans[-1:]
    ok, metrics = score(CHIPS[0], rec)
    assert not ok and all(not c["fine_evidence"] for c in metrics["channels"])


@pytest.mark.parametrize("column,delta", [(0, 0.4), (1, 2), (2, 1)])
def test_one_bad_channel_rejects_table(trace, column, delta):
    rec = deepcopy(trace)
    rec["actions"][-1]["answer"][2][column] += delta
    ok, metrics = score(CHIPS[0], rec)
    assert not ok and metrics["calibrated"] == 5
    assert not metrics["channels"][2]["passed"]
    assert metrics["calibration_table"] is None


def test_wrong_fine_power_loses_evidence(trace):
    rec = deepcopy(trace)
    for action in rec["actions"]:
        if action.get("stage") == "fitting":
            for point in action["points"]:
                point[1] = -44
    ok, metrics = score(CHIPS[0], rec)
    assert not ok and not any(c["fine_evidence"] for c in metrics["channels"])
