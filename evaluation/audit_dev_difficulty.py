"""Offline Dev diagnostics, never used by a policy or by the held-out converter."""
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import os
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.stats import binom

from dev_baselines import (POLICIES, CalibrationEnv, THRESHOLD, VERIFY_SHOTS, checked_output,
                           direct, load_dev, require, strict_loads)
from run_dev_acceptance import read, save, table
from simulators.multiqubit.environment import interval


def min_count():
    return next(k for k in range(int(THRESHOLD * VERIFY_SHOTS), VERIFY_SHOTS + 1)
                if interval(k, VERIFY_SHOTS)[0] >= THRESHOLD)


def probe(snapshot):
    """Privileged existence diagnostic on missed Dev cases, NOT a policy or upper bound."""
    env = CalibrationEnv.restore(snapshot)
    obs = env.public()
    target = obs["target"]
    n = obs["n_qubits"]

    def probability(x):
        comp = [float(v) for v in x[1:]]
        comp.insert(target, 0.)
        control = {"amplitude": float(x[0]), "compensation": comp}
        env.validate_control(control)
        return float(env.sim.probabilities(control)[0][env.sim.expected_index])

    # Fixed grid covering the legal range. Local refinements from distinct grid peaks.
    grid = product(np.linspace(.05, .70, 14), *([[-.30, -.15, 0., .15, .30]] * (n-1)))
    ranked = sorted(((probability(x), x) for x in grid), reverse=True)
    starts = []
    best = ranked[0][0]
    failures = 0
    for _, x in ranked:
        if any(np.max(np.abs(np.subtract(x, s))) < .14 for s in starts):
            continue
        starts.append(x)
        fit = minimize(lambda u: -probability(u), x, method="L-BFGS-B",
                       bounds=[(.05, .70)]+[(-.30, .30)]*(n-1), options={"maxiter": 50})
        failures += int(not fit.success)
        best = max(best, probability(fit.x))
        if len(starts) >= 4:
            break
    return dict(best_found=best, above_threshold=int(best >= THRESHOLD),
                chance_accept=float(binom.sf(min_count()-1, VERIFY_SHOTS, best)),
                refinements=len(starts), nonconverged=failures)


def resample_seed(task, rep):
    return int(np.random.SeedSequence([1191, int(task[-4:]), rep]).generate_state(1)[0])


def diagnostic(job):
    out, task, case, repetitions = job
    snapshot = case["initial"]
    refs = {p: read(out / "trials" / task / p / "reference.json") for p in POLICIES}
    for p in POLICIES:
        result, steps = direct(snapshot, p)
        prior = refs[p]["result"]
        require(steps == refs[p]["steps"] and
                all(prior[k] == v for k, v in result.items() if k != "direct_seconds"),
                f"Non-reproducible native trial: {task}/{p}")
    rows, witness = [], None
    if refs["teacher"]["result"]["population"] == "calibration":
        for rep in range(repetitions):
            # Keep the published initial scan. Only resample subsequent measurements.
            seed = resample_seed(task, rep)
            for p in POLICIES:
                result, _ = direct(dict(snapshot, seed=seed), p)
                rows.append(dict(task=task, repeat=rep+1, policy=p, success=result["success"],
                                 submitted=result["submitted"], false_accept=result["false_accept"],
                                 total_shots=result["total_shots"]))
        if not any(refs[p]["result"]["success"] for p in POLICIES):
            witness = dict(task=task, n_qubits=case["n_qubits"], noise_tier=case["noise_tier"],
                           **probe(snapshot))
    return rows, witness


def audit(source, out, repetitions, workers):
    require(1 <= repetitions <= 1000, "Specify 1-1000 repetitions")
    cases = list(load_dev(source))
    rel = "dev/evaluator_private/teacher_rollouts.jsonl"
    reference = (source / rel).read_bytes()
    require(sha256(reference).hexdigest() == read(source / "sha256.json")[rel], "Archive mismatch")
    archived = {entry["case_id"]: entry for entry in map(strict_loads, reference.splitlines())}
    for task, row, _ in cases:
        old = archived.pop(row["case_id"])
        new = read(out / "trials" / task / "teacher/reference.json")
        require(old["steps"] == new["steps"] and old["total_shots"] == new["result"]["total_shots"],
                "Historical teacher disagreement")
    require(not archived, "Unmatched historical cases")
    print("Historical replay matched all 270 dev teacher episodes.", flush=True)
    witnesses, rows = [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = [(out, task, case, repetitions) for task, _, case in cases]
        for i, (batch, witness) in enumerate(pool.map(diagnostic, jobs), 1):
            rows.extend(batch)
            if witness:
                witnesses.append(witness)
            if i % 30 == 0:
                print(f"Dev diagnostics: {i}/270", flush=True)
    table(out / "resampling.csv", rows)
    if witnesses:
        table(out / "difficulty.csv", witnesses)
    save(out / "diagnostics.json", dict(same_seed_matches=len(cases)*len(POLICIES),
         archived_teacher_matches=len(cases), repeats=repetitions, resampled_trials=len(rows),
         min_verified_count=min_count(), all_missed=len(witnesses),
         witnesses=sum(w["above_threshold"] for w in witnesses),
         nonconverged=sum(w["nonconverged"] for w in witnesses)))


def check_false_accepts(out):
    """Replay only the resampling exceptions, in new trial trees with derived seeds."""
    from shutil import copytree
    from run_dev_acceptance import verify_trial
    from simulators.multiqubit.environment import dumps
    with (out / "resampling.csv").open() as stream:
        flagged = [r for r in csv.DictReader(stream) if int(r["false_accept"])]
    results = []
    for row in flagged:
        task, name, rep = row["task"], row["policy"], int(row["repeat"])
        require(task in {f"multiqubit-dev-{i:04d}" for i in range(1, 271)}
                and name in POLICIES, "Unexpected Dev identifier")
        stage = out / "exceptions" / f"{task}-{name}-{rep}"
        stage.mkdir(parents=True)
        work = stage / "harbor" / task
        copytree(out / "harbor" / task, work)
        copytree(out / "dataset" / task, stage / "dataset" / task)
        copytree(out / "scorer", stage / "scorer")
        case = read(work / "tests/private_case.json")
        case["initial"]["seed"] = resample_seed(task, rep-1)
        for rel in ("tests/private_case.json", "environment/simulator/private_case.json"):
            (work / rel).write_text(dumps(case))
        result, steps = direct(case["initial"], name)
        result.update(task=task, policy=name, case_id=case["case_id"], repeat=rep)
        run = stage / "trials" / task / name
        run.mkdir(parents=True)
        save(run / "reference.json", dict(result=result, steps=steps))
        verified = verify_trial(stage, task, name)
        require(verified["false_accept"] and verified["accepted"] and
                verified["harbor"] == verified["one_eval"] == 0, "False accept audit failed")
        results.append({key: verified[key] for key in ("task", "policy", "repeat", "lower95",
                                                       "exact", "accepted", "harbor", "one_eval")})
    if results:
        table(out / "false_accepts.csv", results)
    print("Replayed and rejected", len(results), "statistical false accepts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True)
    parser.add_argument("--output-name", default="dev-acceptance")
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    os.umask(0o077)
    out = checked_output(args.output_name)
    audit(args.private_root, out, args.repetitions, args.workers)
    check_false_accepts(out)
