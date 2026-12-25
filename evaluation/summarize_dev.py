"""Recompute Dev summaries and check sealed trial artifacts after the local run."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import os

import numpy as np

from dev_baselines import POLICIES, checked_output, require, strict_loads
from run_dev_acceptance import read, table, save
from evaluation.adapters.one_eval.package import Settings, dataset_files, scorer_files
from evaluation.adapters.one_eval.validate_package import check_zip


def load(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def verify(out):
    prepared = read(out / "prepared.json")
    settings = Settings()
    entries, counts = dataset_files(settings, out / "harbor", dev=True)
    require(counts == {"dev": 270}, "Dev count mismatch")
    for label, expected in (("dataset", entries), ("scorer", scorer_files())):
        data = (out / f"dev-{label}.zip").read_bytes()
        info = check_zip(data, expected, settings if label == "dataset" else None)
        require(info == prepared["packages"][label], "ZIP changed")
        for path, content in expected.items():
            file = out / label / path
            require(not file.is_symlink() and file.read_bytes() == content, "Staged file mismatch")
    records = load(out / "trials.csv")
    native = {(r["task"], r["policy"]): r for r in load(out / "direct.csv")}
    keys = {(f"multiqubit-dev-{i:04d}", p) for i in range(1, 271) for p in POLICIES}
    require(len(records) == 810 and set(native) == keys ==
            {(r["task"], r["policy"]) for r in records}, "Task coverage mismatch")
    for r in records:
        task, name = r["task"], r["policy"]
        folder = out / "trials" / task / name
        run = folder / r["attempt"]
        expected = read(out / "dataset" / task / "expected.json")
        require(expected == {"case_id": r["case_id"]}, "Wrong public ID")
        require(all(r[k] == v for k, v in native[task, name].items()), "Native summary mismatch")
        record = (run / "private/record.json").read_bytes()
        require(sha256(record).hexdigest() == r["record_sha256"], "Record changed")
        actions = [s["action"] for s in read(folder / "reference.json")["steps"]]
        require(strict_loads(record) == dict(status="finished", actions=actions, **expected),
                "Action or status mismatch")
        for engine in ("harbor", "one_eval"):
            current = run / engine
            require((current / "artifacts/output/record.json").read_bytes() == record,
                    "Unequal handoff")
            require((current / "reward.txt").read_text().strip() == r[engine] == r["passed"],
                    "Grading mismatch")
            metrics = read(current / "metrics.json")
            require(all(metrics[k] == (r[k] if isinstance(metrics[k], str) else int(r[k]))
                        for k in metrics), "Replayed metric mismatch")
        require(read(run / "harbor/metrics.json") == read(run / "one_eval/metrics.json"),
                "Grade details mismatch")
    for path in (out / "harbor").glob("*/tests/private_case.json"):
        other = path.parents[1] / "environment/simulator/private_case.json"
        require(path.read_bytes() == other.read_bytes() and all(
            not f.is_symlink() and not f.stat().st_mode & 0o077 for f in (path, other)),
            "Private case not isolated")
    require(len(list((out / "harbor").rglob("private_case.json"))) == 540, "Snapshot count mismatch")
    return records


def summarize(rows):
    cal = [r for r in rows if r["population"] == "calibration"]
    review = [r for r in rows if r["population"] == "review"]
    sums = {key: sum(int(r[key]) for r in cal)
            for key in ("success", "submitted", "accepted", "false_accept")}
    means = {f"mean_{key}": round(sum(int(r[key]) for r in cal)/len(cal), 4)
             for key in ("total_shots", "initial_shots", "search_shots", "verification_shots", "scans")}
    return dict(n=len(rows), cal=len(cal), **sums, reviews=len(review),
                correct_reviews=sum(int(r["correct_review"]) for r in review),
                cal_percent=round(100*sums["success"]/len(cal), 4), **means)


def groups(rows):
    for p in POLICIES:
        policy = [r for r in rows if r["policy"] == p]
        yield dict(policy=p, dimension="overall", group="all", **summarize(policy))
        for dim in ("n_qubits", "noise_tier", "coverage", "topology", "cell"):
            cells = defaultdict(list)
            for r in policy:
                label = f'{r["n_qubits"]}q-{r["noise_tier"]}' if dim == "cell" else r[dim]
                cells[label].append(r)
            for k in sorted(cells):
                yield dict(policy=p, dimension=dim, group=k, **summarize(cells[k]))


def paired(rows):
    # Sample 10 whole devices from each of nine strata. All policies share each draw.
    devices = defaultdict(lambda: defaultdict(lambda: np.zeros(4)))
    pairs = defaultdict(dict)
    for r in rows:
        vec = devices[(r["n_qubits"], r["noise_tier"])][r["group_id"]]
        if r["population"] == "calibration":
            vec[0] += int(r["policy"] == "initial")
            vec[1+POLICIES.index(r["policy"])] += int(r["success"])
            pairs[r["task"]][r["policy"]] = int(r["success"])
    rng = np.random.default_rng(20261223)
    draws = np.zeros((10000, 4))
    for cell in sorted(devices):
        data = np.array([devices[cell][k] for k in sorted(devices[cell])])
        require(data.shape == (10, 4), "Expected ten devices per cell")
        draws += data[rng.integers(0, 10, (len(draws), 10))].sum(axis=1)
    rates = 100*draws[:, 1:]/draws[:, :1]
    for i, p in enumerate(POLICIES):
        for j in range(-1, i):
            other = POLICIES[j] if j >= 0 else None
            distribution = rates[:, i] - (rates[:, j] if other else 0)
            changes = Counter(x[p] - x.get(other, 0) for x in pairs.values())
            lo, hi = np.percentile(distribution, [2.5, 97.5])
            yield dict(policy=p, against=other or "zero", plus=changes[1], minus=changes[-1],
                       tie=changes[0], percentage_points=round(100*(changes[1]-changes[-1])/len(pairs), 4),
                       lower=round(lo, 4), upper=round(hi, 4))


def timing(rows):
    for p in POLICIES:
        group = [r for r in rows if r["policy"] == p]
        for field in ("direct_seconds", "service_seconds", "harbor_seconds", "one_eval_seconds", "e2e_seconds"):
            times = np.array([float(r[field]) for r in group])
            yield dict(policy=p, phase=field, mean=round(times.mean(), 5),
                       median=round(float(np.median(times)), 5), p95=round(float(np.percentile(times, 95)), 5))


def sensitivity(out):
    sims = load(out / "resampling.csv")
    audit = read(out / "diagnostics.json")
    require(len(sims) == audit["resampled_trials"] == 252*3*audit["repeats"], "Incomplete repeats")
    for p in POLICIES:
        by_seed = defaultdict(list)
        for r in sims:
            if r["policy"] == p:
                by_seed[int(r["repeat"])].append(r)
        for rep, group in sorted(by_seed.items()):
            require(len({r["task"] for r in group}) == 252, "Missing repeat")
            yield dict(policy=p, repeat=rep, **{k: sum(int(r[k]) for r in group)
                        for k in ("success", "submitted", "false_accept", "total_shots")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-name", default="dev-acceptance")
    args = parser.parse_args()
    os.umask(0o077)
    out = checked_output(args.output_name)
    verified = verify(out)
    for filename, rows in (("breakdown", groups(verified)), ("paired", paired(verified)),
                           ("timings", timing(verified)), ("sensitivity", sensitivity(out))):
        table(out / (filename+".csv"), list(rows))
    save(out / "verified.json", dict(trials=len(verified), handoffs=2*len(verified),
                                     dev_tasks=len({row["task"] for row in verified}),
                                     matches=sum(r["passed"] == r["harbor"] == r["one_eval"] for r in verified)))
