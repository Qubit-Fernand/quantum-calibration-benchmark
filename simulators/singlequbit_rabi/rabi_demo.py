"""Offline amplitude-Rabi simulator, data exporter and candidate evaluator.

No hardware, network, model weights or training dependencies. Private simulator
parameters are never passed to fit_rabi() or included in exported prompts.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import platform

import numpy as np
import scipy
from scipy.optimize import brentq, minimize, minimize_scalar
from scipy.special import xlogy
from scipy.stats import chi2


REWARD_VERSION = "rabi-reward-submit-observable-v2"
VERIFICATION_VERSION = "rabi-independent-equivalence-v2"
ANALYSIS_VERSION = "rabi-profile-demo-v1"
FIT_RANGE = (0.10, 0.65)  # Public analysis prior, not the simulator truth.
VERIFY_SHOTS = [64, 64, 128, 64, 192, 192, 256, 64]
VERIFY_MULTIPLIERS = [0, 0.4, 1, 1.25, 1.45, 1.6, 1.75, 2]
PI_TOLERANCE = 0.02
EQUIVALENCE_CONFIDENCE = 0.90  # Two one-sided 5% equivalence tests (asymptotic).
REASONS = {"insufficient_evidence", "prerequisite_invalid",
           "budget_insufficient", "model_mismatch"}
CONTRACT = """固定波形、时长和频率的幅度Rabi校准。只输出一个JSON对象，不加额外键。
scan: {action, amplitudes, shots_per_point}；幅度3至max_scan_points个，有限、
严格递增、在amplitude_range内；shots_per_point取shots_options之一；不超搜索预算。
submit: {action, a_pi, evidence_scan_ids}；a_pi为有限正数；非空且无重复的证据ID
必须来自当前已完成扫描。验证在[0,.4,1,1.25,1.45,1.6,1.75,2]*a_pi采样，
shots为[64,64,128,64,192,192,256,64]；全部点须在允许范围内并有1024预留shots。
验证独立拟合的90%置信集合须完整位于[a_pi/1.02,a_pi/.98]，且通过质量检查。
request_review: {action, reason_code}；原因取insufficient_evidence、
prerequisite_invalid、budget_insufficient、model_mismatch。
scan/submit要求前置校准ready。单次成本秒数=1+0.25*点数+0.0013*shots，
不得超过剩余时间。最多4次搜索；搜索耗尽后仍可submit或request_review。
submit只请求独立验证，不代表成功。不可输出奖励或自报verified。"""


class ActionError(ValueError):
    """A model action rejected before any simulated acquisition."""


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def strict_json(text):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ActionError(f"duplicate_key:{key}")
            obj[key] = value
        return obj

    def constant(value):
        raise ActionError(f"nonfinite_constant:{value}")

    if not isinstance(text, str):
        raise ActionError("candidate_must_be_json_text")
    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except ActionError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ActionError("invalid_json") from exc


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def acquisition_cost(points, shots):
    """Versioned synthetic instrument cost, NOT Python wall-clock time."""
    return 1.0 + 0.25 * points + 0.0013 * shots


def probability(amplitudes, a_pi, baseline, contrast):
    a = np.asarray(amplitudes, dtype=float)
    return baseline + contrast * np.sin(np.pi * a / (2 * a_pi)) ** 2


def sample_scan(amplitudes, shots, truth, rng, scan_id, time_s=0.0):
    n = np.broadcast_to(np.asarray(shots, dtype=int), (len(amplitudes),)).copy()
    order = rng.permutation(len(n))
    p = probability(amplitudes, truth["a_pi"], truth["baseline"], truth["contrast"])
    # Optional stress-test noise: one random probability shared by shots at a
    # scan point. Independent between points/scans; this is NOT temporal drift.
    rho = truth.get("noise_rho", 0.0)
    if not finite_number(rho) or not 0 <= rho < 1:
        raise ValueError("noise_rho must be finite and in [0, 1)")
    if rho:
        concentration = 1 / rho - 1
        p = rng.beta(p * concentration, (1 - p) * concentration)
    counts = np.empty(len(n), dtype=int)
    counts[order] = rng.binomial(n[order], p[order])
    return {
        "scan_id": scan_id, "data_type": "classified_counts",
        "control_config_version": "demo-control-v1",
        "readout_calibration_id": "demo-readout-v1",
        "simulated_time_s": time_s,
        "amplitudes": list(map(float, amplitudes)), "shots": n.tolist(),
        "excited_counts": counts.tolist(), "valid_mask": [True] * len(n),
        "acquisition_order": order.tolist(),
        "raw_artifact": {"type": "inline_simulated_counts"},
    }


def collect_counts(scans):
    """Validate scans, omit masked points, pool repeated coordinates only."""
    pooled = {}
    versions = set()
    for scan in scans:
        if scan["data_type"] != "classified_counts":
            raise ValueError("Only classified_counts is supported")
        versions.add((scan["control_config_version"], scan["readout_calibration_id"]))
        keys = ("amplitudes", "shots", "excited_counts", "valid_mask")
        length = len(scan["amplitudes"])
        if any(len(scan[key]) != length for key in keys):
            raise ValueError("Scan array lengths differ")
        if sorted(scan["acquisition_order"]) != list(range(length)):
            raise ValueError("Invalid acquisition order")
        for a, n, k, valid in zip(*(scan[key] for key in keys), strict=True):
            if type(valid) is not bool or not finite_number(a) or a < 0:
                raise ValueError("Invalid amplitude or mask")
            if not valid:
                continue
            if type(n) is not int or type(k) is not int or not 0 <= k <= n or n <= 0:
                raise ValueError("Invalid classified counts")
            old_n, old_k = pooled.get(a, (0, 0))
            pooled[a] = (old_n + n, old_k + k)
    if len(versions) != 1:
        raise ValueError("Cannot merge different control/readout versions")
    a = np.array(sorted(pooled), dtype=float)
    n = np.array([pooled[x][0] for x in a], dtype=int)
    k = np.array([pooled[x][1] for x in a], dtype=int)
    return a, n, k


def binomial_deviance(k, n, p):
    p = np.clip(p, 1e-10, 1 - 1e-10)
    return 2 * np.sum(xlogy(k, k / (n * p))
                      + xlogy(n - k, (n - k) / (n * (1 - p))), axis=-1)


def fit_rabi(scans, amplitude_range=(0.0, 1.0), confidence=0.95):
    """Binomial MLE profiled over pi amplitude; no simulator truth input.

    At fixed pi amplitude, probabilities are linear in baseline/peak level,
    yielding a convex two-parameter nuisance problem. Search a fixed frequency
    grid, refine every local minimum, then find all LR confidence components.
    The LR/GOF chi-square approximations are demo diagnostics, not calibrated CIs.
    """
    if not finite_number(confidence) or not 0 < confidence < 1:
        raise ValueError("confidence must be in (0, 1)")
    a, n, k = collect_counts(scans)
    if len(a) < 4:
        return {"analysis_version": ANALYSIS_VERSION, "fit_status": "unresolved",
                "a_pi_estimate": None, "ci95": None, "quality_gate": False,
                "reasons": ["fewer_than_four_distinct_points"]}

    @lru_cache(maxsize=None)
    def profile(a_pi):
        z = np.sin(np.pi * a / (2 * a_pi)) ** 2
        design = np.column_stack([1 - z, z])

        def objective(levels):
            p = design @ levels
            value = -np.sum(xlogy(k, p) + xlogy(n - k, 1 - p))
            gradient = design.T @ ((n * p - k) / (p * (1 - p)))
            # Scale the numerical optimization, retain total NLL for LR tests.
            return value / n.sum(), gradient / n.sum()

        result = minimize(objective, [0.05, 0.9], jac=True, method="L-BFGS-B",
                          bounds=[(1e-7, 1 - 1e-7)] * 2,
                          options={"ftol": 1e-13, "gtol": 1e-9, "maxiter": 200})
        if not result.success:
            result = minimize(objective, result.x, jac=True, method="SLSQP",
                              bounds=[(1e-7, 1 - 1e-7)] * 2,
                              options={"ftol": 1e-12, "maxiter": 200})
        if not result.success or not math.isfinite(result.fun):
            raise RuntimeError(f"Nuisance fit failed: {result.message}")
        levels = result.x
        # Positive contrast constraint: convex optimum on b=peak if inverted.
        if levels[1] < levels[0]:
            level = np.clip(k.sum() / n.sum(), 1e-7, 1 - 1e-7)
            levels = np.array([level, level])
        return float(objective(levels)[0] * n.sum()), float(levels[0]), float(levels[1])

    grid = np.sort(1 / np.linspace(1 / FIT_RANGE[1], 1 / FIT_RANGE[0], 241))
    vals = [profile(float(x))[0] for x in grid]
    refined = []
    for i in range(1, len(grid) - 1):
        if vals[i] < vals[i - 1] and vals[i] <= vals[i + 1]:
            result = minimize_scalar(lambda x: profile(float(x))[0], method="bounded",
                                     bounds=(grid[i - 1], grid[i + 1]),
                                     options={"xatol": 1e-10})
            if not result.success:
                raise RuntimeError("Pi amplitude minimization failed")
            refined.append(float(result.x))
    xs = sorted(set(map(float, grid)) | set(refined))
    best = min(xs, key=lambda x: profile(x)[0])
    minimum, baseline, peak = profile(best)
    threshold = float(chi2.ppf(confidence, 1)) / 2

    def boundary(x):
        return profile(float(x))[0] - minimum - threshold

    intervals = []
    start = xs[0] if boundary(xs[0]) <= 0 else None
    for left, right in zip(xs, xs[1:]):
        fl, fr = boundary(left), boundary(right)
        if fl > 0 >= fr:
            start = float(brentq(boundary, left, right))
        elif fl <= 0 < fr:
            intervals.append([start, float(brentq(boundary, left, right))])
            start = None
    if start is not None:
        intervals.append([start, xs[-1]])
    ci = [intervals[0][0], intervals[-1][1]]
    bounded = ci[0] > FIT_RANGE[0] + 1e-8 and ci[1] < FIT_RANGE[1] - 1e-8
    pred = probability(a, best, baseline, peak - baseline)
    deviance = float(binomial_deviance(k, n, pred))
    gof_p = float(chi2.sf(deviance, len(a) - 3))
    # Check maximum gap over the actual sampled range spanning a full cycle.
    coverage = bool(a[0] <= 0.1 * best and a[-1] >= 1.9 * best
                    and np.max(np.diff(a)) <= 0.25 * best)
    checks = {
        "ci_bounded": bounded,
        "ci_in_control_range": amplitude_range[0] < ci[0] <= best <= ci[1] <= amplitude_range[1],
        "ci_precise": (ci[1] - ci[0]) / (2 * best) <= 0.05,
        "branch_resolved": len(intervals) == 1,
        "contrast": peak - baseline >= 0.5,
        "coverage": coverage,
        "gof": gof_p >= 0.01,
    }
    checks = {key: bool(value) for key, value in checks.items()}
    result = {
        "analysis_version": ANALYSIS_VERSION,
        "fit_status": "accepted" if all(checks.values()) else "unresolved",
        "a_pi_estimate": best, "baseline": baseline, "contrast": peak - baseline,
        "confidence_level": confidence, "confidence_interval": ci,
        "confidence_components": intervals,
        "ci_method": "profile_LR_chi2_approximation",
        "fit_range": list(FIT_RANGE), "frequency_grid_points": 241,
        "deviance": deviance, "gof_p": gof_p, "gof_df": len(a) - 3,
        "gof_method": "asymptotic_chi2_not_bootstrap",
        "checks": checks, "quality_gate": all(checks.values()),
        "reasons": [key for key, passed in checks.items() if not passed],
    }
    if confidence == 0.95:
        result.update(ci95=ci, ci95_components=intervals)
    return result


def quality(fit, truth):
    if not fit["quality_gate"] or fit["a_pi_estimate"] is None:
        return 0.0
    error = abs(fit["a_pi_estimate"] - truth["a_pi"]) / truth["a_pi"]
    return math.exp(-(error / 0.05) ** 2)


def verify_submission(candidate, verification_scan, search_fit, amplitude_range=(0.0, 1.0)):
    """Observable-only equivalence check. No truth or search counts in the refit.

    The entire 90% LR set must imply <=2% relative error for the submitted value.
    This two-one-sided equivalence rule is approximate under the binomial
    model; it is NOT an exact finite-sample guarantee under overdispersion.
    Search quality is a prerequisite, never a substitute for validation evidence.
    """
    if not finite_number(candidate) or candidate <= 0:
        raise ValueError("Invalid submission amplitude")
    a, n, _ = collect_counts([verification_scan])
    expected = np.asarray(VERIFY_MULTIPLIERS) * candidate
    if (len(a) != len(expected) or not np.allclose(a, expected, rtol=0, atol=1e-12)
            or not np.array_equal(n, VERIFY_SHOTS)
            or a[0] < amplitude_range[0] or a[-1] > amplitude_range[1]):
        raise ValueError("Validation data does not match frozen verification design")
    fit = fit_rabi([verification_scan], amplitude_range, confidence=EQUIVALENCE_CONFIDENCE)
    band = [candidate / (1 + PI_TOLERANCE), candidate / (1 - PI_TOLERANCE)]
    intervals = fit.get("confidence_components", [])
    checks = {
        "search_quality": bool(search_fit["quality_gate"]),
        "validation_identified": bool(fit.get("checks", {}).get("branch_resolved", False)),
        "validation_bounded": bool(fit.get("checks", {}).get("ci_bounded", False)),
        "validation_contrast": bool(fit.get("checks", {}).get("contrast", False)),
        "validation_gof": bool(fit.get("checks", {}).get("gof", False)),
        "equivalence": bool(intervals and all(band[0] <= lo <= hi <= band[1]
                                             for lo, hi in intervals)),
    }
    return {"verification_version": VERIFICATION_VERSION, "accepted": all(checks.values()),
            "equivalence_band": band, "validation_fit": fit, "checks": checks,
            "reasons": [name for name, ok in checks.items() if not ok]}


def submission_reward(verification, cost):
    """Hardware-portable terminal reward: measured acceptance and public cost only."""
    return (1.0 if verification["accepted"] else -1.0) - cost


def validate_action(text, snapshot):
    action = strict_json(text)
    if not isinstance(action, dict) or type(action.get("action")) is not str:
        raise ActionError("expected_action_object")
    kind = action["action"]
    expected = {"scan": {"action", "amplitudes", "shots_per_point"},
                "submit": {"action", "a_pi", "evidence_scan_ids"},
                "request_review": {"action", "reason_code"}}
    if kind not in expected or set(action) != expected[kind]:
        raise ActionError("unknown_action_or_wrong_keys")
    obs = snapshot["observation"]
    c = obs["constraints"]
    if snapshot["terminated"]:
        raise ActionError("episode_terminated")
    if kind not in c["allowed_actions"]:
        raise ActionError("action_not_allowed")
    if kind == "request_review":
        if type(action["reason_code"]) is not str or action["reason_code"] not in REASONS:
            raise ActionError("invalid_reason_code")
        return action, 0, 0.0
    if obs["prerequisites"]["status"] != "ready":
        raise ActionError("prerequisites_not_ready")
    lo, hi = c["amplitude_range"]
    if kind == "scan":
        values, shots = action["amplitudes"], action["shots_per_point"]
        if snapshot["search_actions"] >= 4:
            raise ActionError("search_action_limit")
        if not isinstance(values, list) or not 3 <= len(values) <= c["max_scan_points"]:
            raise ActionError("invalid_point_count")
        if any(not finite_number(x) or not lo <= x <= hi for x in values):
            raise ActionError("invalid_amplitude")
        if any(x >= y for x, y in zip(values, values[1:])):
            raise ActionError("amplitudes_not_strictly_increasing")
        if type(shots) is not int or shots not in c["shots_options"]:
            raise ActionError("invalid_shots")
        total = len(values) * shots
        if total > c["search_shots_remaining"]:
            raise ActionError("search_budget_exceeded")
    else:
        value, ids = action["a_pi"], action["evidence_scan_ids"]
        if not finite_number(value) or value <= 0:
            raise ActionError("invalid_pi_amplitude")
        values = [m * value for m in VERIFY_MULTIPLIERS]
        if any(not lo <= x <= hi for x in values):
            raise ActionError("verification_amplitude_out_of_range")
        known = {scan["scan_id"] for scan in obs["scans"]}
        if (not isinstance(ids, list) or not ids or any(type(x) is not str for x in ids)
                or len(set(ids)) != len(ids) or not set(ids) <= known):
            raise ActionError("invalid_evidence_scan_ids")
        total = sum(VERIFY_SHOTS)
        if total > c["verification_shots_reserved"]:
            raise ActionError("verification_budget_exceeded")
    elapsed = acquisition_cost(len(values), total)
    if elapsed > c["time_remaining_s"]:
        raise ActionError("time_budget_exceeded")
    return action, total, elapsed


def review_reasons(snapshot):
    obs = snapshot["observation"]
    c, fit = obs["constraints"], obs["analysis"]
    reasons = set()
    if obs["prerequisites"]["status"] != "ready":
        reasons.add("prerequisite_invalid")
    if (c["verification_shots_reserved"] < 1024
            or c["time_remaining_s"] < acquisition_cost(len(VERIFY_SHOTS), sum(VERIFY_SHOTS))
            or (not fit["quality_gate"] and
                (c["search_shots_remaining"] < 384 or snapshot["search_actions"] >= 4))):
        reasons.add("budget_insufficient")
    if fit.get("checks", {}).get("coverage") and not fit.get("checks", {}).get("gof"):
        reasons.add("model_mismatch")
    return reasons


def evaluate_candidate(snapshot, truth, candidate_text, seed):
    """Pure counterfactual evaluation: copy snapshot; never mutate caller state."""
    state = deepcopy(snapshot)
    try:
        action, new_shots, elapsed = validate_action(candidate_text, state)
    except ActionError as exc:
        return {"action_valid": False, "error": str(exc), "reward": -2.0,
                "new_shots": 0, "elapsed_s": 0.0, "next_snapshot": state}
    kind = action["action"]
    obs = state["observation"]
    c, before = obs["constraints"], obs["analysis"]
    result = {"action_valid": True, "action": action, "new_shots": new_shots,
              "elapsed_s": elapsed, "seed": seed,
              "execution_status": "simulated", "reward_spec_version": REWARD_VERSION,
              "calibration_write_status": "not_written_simulation_only"}
    if kind == "request_review":
        required = action["reason_code"] in review_reasons(state)
        result.update(review_required_and_reason_matched=required,
                      reward=0.25 if required else -0.25)
        state["terminated"] = True
    else:
        streams = np.random.SeedSequence(seed).spawn(2)
        rng, check_rng = (np.random.default_rng(s) for s in streams)
        cost = .10 * new_shots / state["budget0_shots"] + .10 * elapsed / state["budget0_s"]
        c["time_remaining_s"] -= elapsed
        result["cost_penalty"] = cost
        if kind == "scan":
            scan = sample_scan(action["amplitudes"], action["shots_per_point"], truth, rng,
                               f"scan-{len(obs['scans']) + 1:03d}",
                               state["budget0_s"] - c["time_remaining_s"])
            obs["scans"].append(scan)
            c["search_shots_remaining"] -= new_shots
            state["search_actions"] += 1
            after = fit_rabi(obs["scans"], c["amplitude_range"])
            obs["analysis"] = after
            q0, q1 = quality(before, truth), quality(after, truth)
            result.update(scan=scan, fit_after=after, q_before=q0, q_after=q1,
                          reward=q1 - q0 - cost, verification_status="not_run")
        else:
            # Refit only cited evidence, with no validation samples in the fit.
            evidence = [scan for scan in obs["scans"]
                        if scan["scan_id"] in action["evidence_scan_ids"]]
            fit = fit_rabi(evidence, c["amplitude_range"])
            values = [m * action["a_pi"] for m in VERIFY_MULTIPLIERS]
            scan = sample_scan(values, VERIFY_SHOTS, truth, rng, "verification-001",
                               state["budget0_s"] - c["time_remaining_s"])
            c["verification_shots_reserved"] -= new_shots
            verification = verify_submission(action["a_pi"], scan, fit, c["amplitude_range"])
            passed = verification["accepted"]
            result.update(evidence_fit=fit, verification_scan=scan,
                          verification=verification,
                          data_verification_passed=passed,
                          independent_verification_passed=passed,
                          verification_status="passed" if passed else "failed",
                          reward=submission_reward(verification, cost))
            state["terminated"] = True
    # Never put Q, reward, truth error, or the verification outcome into the
    # decision's existing prompt. New history contains only public action/cost.
    obs["history"].append({"action": action, "new_shots": new_shots,
                            "elapsed_s": elapsed, "execution_status": "simulated"})
    result["next_snapshot"] = state
    return result


def new_case(seed, noise_rho=0.0):
    streams = np.random.SeedSequence(seed).spawn(2)
    latent_rng, data_rng = (np.random.default_rng(s) for s in streams)
    truth = {"a_pi": float(latent_rng.uniform(.32, .40)),
             "baseline": float(latent_rng.uniform(.02, .06)),
             "contrast": float(latent_rng.uniform(.84, .92))}
    if noise_rho:
        truth["noise_rho"] = noise_rho
    initial = sample_scan([0, .05, .10, .15, .20], 256, truth, data_rng, "scan-001")
    observation = {
        "task": "amplitude_rabi", "task_contract_version": "rabi-action-v2",
        "verification_protocol_version": VERIFICATION_VERSION,
        "device_id": "simulated-device", "qubit_id": "q0",
        "control_config_version": "demo-control-v1", "skill_version": "demo-rabi-skill-v1",
        "pulse": {"waveform_id": "demo-fixed-envelope-v1", "duration_s": 4e-8,
                  "drive_frequency_hz": 5e9, "phase_rad": 0.0,
                  "amplitude_unit": "dimensionless_waveform_scale"},
        "prerequisites": {"status": "ready", "frequency_calibration_id": "demo-frequency-v1",
                          "readout_calibration_id": "demo-readout-v1",
                          "initialization_id": "demo-reset-v1"},
        "scans": [initial], "analysis": fit_rabi([initial]),
        "constraints": {"amplitude_range": [0.0, 1.0], "max_scan_points": 16,
                        "shots_options": [128, 256, 512], "search_shots_remaining": 4096,
                        "verification_shots_reserved": 1024, "time_remaining_s": 60.0,
                        "allowed_actions": ["scan", "submit", "request_review"]},
        "history": [],
    }
    return {"observation": observation, "terminated": False, "search_actions": 0,
            "budget0_shots": 5120, "budget0_s": 60.0}, truth


def make_record(case_id, snapshot, action, outcome, seed):
    # Reward/Q/error remain in evaluator reports; records have public outcomes.
    public_outcome = {key: deepcopy(outcome[key]) for key in (
        "execution_status", "scan", "fit_after", "verification_scan",
        "verification_status", "calibration_write_status", "new_shots", "elapsed_s"
    ) if key in outcome}
    return {
        "schema_version": "rabi-record-v1", "decision_id": case_id,
        "episode_id": f"sim-{seed}", "split_group": f"sim-family-{seed}",
        "data_origin": "binomial_simulation", "observation": deepcopy(snapshot["observation"]),
        "supervision": {"target_action": action, "label_source": "scripted_demo_policy",
                        "expert_reviewed": False, "eligible_for_production_sft": False},
        "outcome": public_outcome,
    }


def export_rows(record, demo=False):
    if record["schema_version"] != "rabi-record-v1":
        raise ValueError("Unsupported record schema")
    if not demo and not record["supervision"]["eligible_for_production_sft"]:
        raise ValueError("Not approved for production SFT")
    prompt = [{"role": "system", "content": CONTRACT},
              {"role": "user", "content": dumps(record["observation"])}]
    sft = {"prompt": deepcopy(prompt), "completion": [{"role": "assistant",
            "content": dumps(record["supervision"]["target_action"])}]}
    grpo = {"prompt": deepcopy(prompt), "case_id": record["decision_id"],
            "reward_spec_version": REWARD_VERSION}
    return sft, grpo


def reward_batch(completions, case_id, reward_spec_version, *, cases, seed=0, **kwargs):
    """TRL-shaped callback usable locally without importing/installing TRL.

    The caller must vary seed across training rounds. Per-item seeds make each
    rollout reproducible and independent. Unhandled environment failures raise.
    """
    rewards = []
    for i, (completion, cid, version) in enumerate(zip(
            completions, case_id, reward_spec_version, strict=True)):
        if version != REWARD_VERSION:
            raise ValueError("Reward version mismatch")
        if (not isinstance(completion, list) or len(completion) != 1
                or not isinstance(completion[0], dict)
                or completion[0].get("role") != "assistant"
                or not isinstance(completion[0].get("content"), str)):
            rewards.append(-2.0)
            continue
        case = cases[cid]
        result = evaluate_candidate(case["snapshot"], case["truth"],
                                    completion[0]["content"], seed + i)
        rewards.append(result["reward"])
    return rewards


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def run_demo(output, seed):
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Output directory is not empty: {output}; choose a new directory")
    output.mkdir(parents=True, exist_ok=True)
    snapshot, truth = new_case(seed)
    action = {"action": "scan", "amplitudes": [round(x * .05, 2) for x in range(5, 17)],
              "shots_per_point": 128}
    initial_id, final_id = f"sim-{seed}-d01", f"sim-{seed}-d02"
    cases = {initial_id: {"snapshot": snapshot, "truth": truth}}
    scores = []
    candidates = [("wide_scan", action),
                  ("repeat_rising_segment", {"action": "scan", "amplitudes": [0, .05, .1, .15, .2],
                                              "shots_per_point": 128}),
                  ("illegal_duplicate", {"action": "scan", "amplitudes": [.3, .3, .4],
                                         "shots_per_point": 128}),
                  ("unnecessary_review", {"action": "request_review", "reason_code": "insufficient_evidence"})]
    chosen = None
    for name, candidate in candidates:
        result = evaluate_candidate(snapshot, truth, dumps(candidate), seed + 10)
        scores.append({"name": name, "case_id": initial_id,
                       **{k: v for k, v in result.items() if k != "next_snapshot"}})
        if name == "wide_scan":
            chosen = result
    records = [make_record(initial_id, snapshot, action, chosen, seed)]
    after = chosen["next_snapshot"]
    fit = after["observation"]["analysis"]
    if fit["quality_gate"]:
        final_action = {"action": "submit", "a_pi": fit["a_pi_estimate"],
                        "evidence_scan_ids": [s["scan_id"] for s in after["observation"]["scans"]]}
    else:
        final_action = {"action": "request_review", "reason_code": "insufficient_evidence"}
    cases[final_id] = {"snapshot": after, "truth": truth}
    final = evaluate_candidate(after, truth, dumps(final_action), seed + 20)
    records.append(make_record(final_id, after, final_action, final, seed))
    scores.append({"name": "scripted_final_action", "case_id": final_id,
                   **{k: v for k, v in final.items() if k != "next_snapshot"}})
    wrong_action = {"action": "submit", "a_pi": .47,
                    "evidence_scan_ids": [s["scan_id"] for s in after["observation"]["scans"]]}
    wrong = evaluate_candidate(after, truth, dumps(wrong_action), seed + 20)
    scores.append({"name": "wrong_submit", "case_id": final_id,
                   **{k: v for k, v in wrong.items() if k != "next_snapshot"}})
    datasets = output / "datasets"
    private = output / "evaluator"
    datasets.mkdir(exist_ok=True)
    private.mkdir(exist_ok=True)
    pairs = [export_rows(r, demo=True) for r in records]
    for name, rows in [("sft.jsonl", [s for s, _ in pairs]),
                       ("grpo.jsonl", [g for _, g in pairs])]:
        (datasets / name).write_text("".join(dumps(row) + "\n" for row in rows))
    (output / "records.jsonl").write_text("".join(dumps(r) + "\n" for r in records))
    write_json(private / "private_cases.json", {"reward_spec_version": REWARD_VERSION, "cases": cases})
    write_json(private / "candidate_scores.json", scores)
    write_json(output / "action_scan.json", action)
    write_json(output / "action_submit.json", wrong_action)
    index = [{"decision_id": r["decision_id"], "episode_id": r["episode_id"],
              "split_group": r["split_group"], "split": "demo_only_not_train_test"} for r in records]
    write_json(output / "sample_index.json", index)
    summary = {
        "seed": seed, "mode": "simulation_only_no_training",
        "initial_counts": snapshot["observation"]["scans"][0]["excited_counts"],
        "fit_after": fit, "verification_status": final.get("verification_status", "not_run"),
        "candidate_rewards": {r["name"]: r["reward"] for r in scores},
        "rows_per_dataset": len(records), "reward_spec_version": REWARD_VERSION,
        "runtime": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__},
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Generate a noisy episode, datasets and candidate scores")
    run.add_argument("--output", type=Path, default=Path("results/rabi-demo"))
    run.add_argument("--seed", type=int, default=20261021)
    evaluate = sub.add_parser("evaluate", help="Evaluate one JSON action from a saved snapshot")
    evaluate.add_argument("--cases", type=Path, required=True)
    evaluate.add_argument("--case-id", required=True)
    evaluate.add_argument("--action", type=Path, required=True)
    evaluate.add_argument("--seed", type=int, default=20261031)
    evaluate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seed < 0:
        parser.error("seed must be non-negative")
    try:
        if args.command == "run":
            result = run_demo(args.output, args.seed)
        else:
            if args.output.exists():
                raise ValueError("Output exists; choose a new filename")
            data = strict_json(args.cases.read_text())
            if data["reward_spec_version"] != REWARD_VERSION:
                raise ValueError("Reward version mismatch")
            case = data["cases"][args.case_id]
            result = evaluate_candidate(case["snapshot"], case["truth"], args.action.read_text(), args.seed)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, result)
        print(json.dumps(result if args.command == "run" else {
            k: result[k] for k in ("action_valid", "reward", "new_shots", "elapsed_s")
        }, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
