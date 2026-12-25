"""Rehearse Harbor + one-eval with local Dev data only. No platform calls."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time
from zipfile import ZipFile

from dev_baselines import (POLICIES, checked_output, direct, dumps, load_dev,
                           policy, require, strict_loads, check_observation)
from tasks.common.harbor import write_task
from tasks.pulse_calibration.multiqubit_flip.generate import multiqubit_bundle, multiqubit_task
from evaluation.adapters.one_eval.package import Settings, dataset_files, scorer_files
from evaluation.adapters.one_eval.convert_tasks import write_zip
from evaluation.adapters.one_eval.validate_package import check_zip
from simulators.multiqubit.environment import CalibrationEnv


def read(path):
    return strict_loads(path.read_bytes())


def save(path, value):
    with path.open("x") as stream:
        stream.write(json.dumps(value, indent=2, allow_nan=False) + "\n")


def table(path, rows):
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def prepare(source, out):
    import numpy, scipy
    start = time.perf_counter()
    cases = list(load_dev(source))
    out.mkdir(mode=0o700, parents=True)
    harbor = out / "harbor"
    harbor.mkdir()
    base = multiqubit_bundle()
    index, scores = [], []
    for task, row, case in cases:
        files = multiqubit_task(base, task, "dev", row, case["initial"])
        write_task(harbor / task, files)
        index.append(dict(task=task, split="dev", case_id=case["case_id"]))
        for name in POLICIES:
            summary, steps = direct(case["initial"], name)
            run = out / "trials" / task / name
            run.mkdir(parents=True)
            meta = {k: case[k] for k in ("case_id", "group_id", "n_qubits", "noise_tier",
                                         "coverage", "topology")}
            result = dict(task=task, policy=name, **meta, **summary)
            save(run / "reference.json", dict(result=result, steps=steps))
            scores.append(result)
    table(out / "direct.csv", scores)
    (harbor / "manifest.jsonl").write_text("".join(dumps(i) + "\n" for i in index))
    settings = Settings()
    dataset, counts = dataset_files(settings, harbor, dev=True)
    require(counts == {"dev": 270}, "Wrong split in Dev ZIP")
    packages = {}
    for label, entries in (("dataset", dataset), ("scorer", scorer_files())):
        path = out / f"dev-{label}.zip"
        write_zip(path, entries)
        packages[label] = check_zip(path.read_bytes(), entries, settings if label == "dataset" else None)
        with ZipFile(path) as z:
            z.extractall(out / label)
    save(out / "prepared.json", dict(packages=packages, dev=len(cases), trials=len(scores),
         python=sys.version.split()[0], numpy=numpy.__version__, scipy=scipy.__version__,
         seconds=round(time.perf_counter()-start, 3)))
    print("Prepared", len(scores), "direct trials.", flush=True)
    print(Counter((r["policy"], r["population"], r["passed"]) for r in scores), flush=True)


def child_env(**kwargs):
    # No user credentials, proxy settings or PYTHONPATH in service/CLI/verifier processes.
    return dict(PATH=f"{Path(sys.executable).parent}:/usr/bin:/bin", NO_PROXY="*",
                OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1",
                OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1", **kwargs)


def live(task, run, name, case):
    """Start fresh loopback measurement service, call the actual client for every action."""
    work = task / "environment"
    private = run / "private"
    private.mkdir()
    server = subprocess.Popen(
        [sys.executable, "-B", "-u", "-c",
         "import server,sys;server.serve(('127.0.0.1',0),sys.argv[1])", str(private)],
        cwd=work / "simulator", env=child_env(), stdout=subprocess.PIPE, text=True)
    try:
        require(select.select([server.stdout], [], [], 90)[0], "Server startup timeout")
        url = f"http://127.0.0.1:{int(server.stdout.readline())}"
        client = work / "client" / "measurement.py"

        def call(action=None, expect_error=False):
            proc = subprocess.run([sys.executable, "-I", "-B", client] + (["act"] if action else []),
                                  input=dumps(action) if action else "", cwd=client.parent,
                                  env=child_env(QCAL_URL=url), text=True, capture_output=True, timeout=90)
            require(proc.returncode == int(expect_error), "Unexpected client exit")
            return strict_loads(proc.stdout)

        view = call()
        # This shadow simulator is used only for assertions. Policy sees client output only.
        shadow = CalibrationEnv.restore(case["initial"])
        actions = []
        while not shadow.terminal:
            check_observation(view)
            require(view == shadow.public(), "Divergent state, counts, budget or history")
            action = policy(name, view)
            actions.append(action)
            view = call(action)
            require(shadow.step(dumps(action))["status"] == action["action"], "Invalid action")
        require(view == {"closed": True}, "Terminal outcome leaked or failed to close")
        record = private / "record.json"
        before = record.read_bytes()
        require(strict_loads(before) == dict(status="finished", case_id=case["case_id"],
                                              actions=actions), "Invalid record")
        require(call(actions[-1], True) == {"closed": True, "error": "episode_terminated"}
                and record.read_bytes() == before, "Second terminal action was not locked")
        return before
    finally:
        server.stdout.close()
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def grade(out, task, run, record, which):
    # Independent transfers from the service. Agent text/files never enter the handoff.
    logs = run / which
    transfer = logs / "artifacts/output"
    transfer.mkdir(parents=True)
    (transfer / "record.json").write_bytes(record)
    if which == "harbor":
        script = task / "tests/test.sh"
        env = child_env(QCAL_RECORD_DIR=str(transfer), QCAL_LOG_DIR=str(logs))
    else:
        script = out / "dataset" / task.name / "tests/test.sh"
        env = child_env(QCAL_SCORER_DIR=str(out / "scorer"),
                        QCAL_PRIVATE_CASE=str(task / "tests/private_case.json"),
                        QCAL_ARTIFACTS_DIR=str(transfer.parent), QCAL_LOG_DIR=str(logs))
    subprocess.run(["/bin/sh", script], cwd=logs, env=env, timeout=120, check=True)
    return int((logs / "reward.txt").read_text()), read(logs / "metrics.json")


def verify_trial(out, task_name, name):
    task = out / "harbor" / task_name
    root = out / "trials" / task_name / name
    reference = read(root / "reference.json")
    ref = reference["result"]
    if (root / "verified.json").exists():
        return read(root / "verified.json")
    # Interrupted attempts are never reused, preserving the original diagnostic evidence.
    run = root / f"attempt-{time.time_ns()}"
    run.mkdir()
    start = time.perf_counter()
    record = live(task, run, name, read(task / "tests/private_case.json"))
    require(strict_loads(record)["actions"] == [s["action"] for s in reference["steps"]],
            "Direct vs client policy mismatch")
    measured = time.perf_counter()
    hs, hm = grade(out, task, run, record, "harbor")
    checked = time.perf_counter()
    oscore, om = grade(out, task, run, record, "one_eval")
    end = time.perf_counter()
    require(hs == oscore == ref["passed"] and hm == om, "Score or metrics disagreement")
    expected = {k: ref[k] for k in ("case_id", "population", "status", "scans", "total_shots")}
    if ref["submitted"]:
        expected.update({k: ref[k] for k in ("accepted", "success", "verification_shots", "false_accept")})
    else:
        expected.update(reason=ref["reason"], correct_review=ref["correct_review"])
    require(hm == expected, "Direct vs replay metrics mismatch")
    result = dict(**ref, harbor=hs, one_eval=oscore, record_sha256=sha256(record).hexdigest(),
                  service_seconds=round(measured-start, 6), harbor_seconds=round(checked-measured, 6),
                  one_eval_seconds=round(end-checked, 6), e2e_seconds=round(end-start, 6),
                  attempt=run.name)
    save(root / "verified.json", result)
    return result


def run_all(out, workers, smoke):
    require(read(out / "prepared.json")["trials"] == 810, "Incomplete setup")
    names = [f"multiqubit-dev-{i:04d}" for i in range(1, 271)]
    if smoke:
        names = [names[i] for i in (0, 104, 216)]
    jobs = [(task, p) for task in names for p in POLICIES]
    start = time.perf_counter()
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(verify_trial, out, *job): job for job in jobs}
        try:
            for future in as_completed(futures):
                if future.exception() is not None:
                    print("Failure at", futures[future], flush=True)
                results.append(future.result())
                if len(results) % 30 == 0 or len(results) == len(jobs):
                    print(f"{len(results)}/{len(jobs)} matched, {time.perf_counter()-start:.1f}s", flush=True)
        except BaseException:
            for pending in futures:
                pending.cancel()
            raise
    if not smoke:
        table(out / "trials.csv", sorted(results, key=lambda r: (r["task"], r["policy"])))
        save(out / "completed.json", dict(trials=len(results), workers=workers,
                                          run_seconds=round(time.perf_counter()-start, 3)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path)
    parser.add_argument("--output-name", default="dev-acceptance")
    parser.add_argument("--workers", type=int, default=5, choices=range(1, 13))
    parser.add_argument("--smoke", action="store_true", help="Run 9 trials first")
    parser.add_argument("--resume", action="store_true", help="Continue the same trusted local run")
    args = parser.parse_args()
    os.umask(0o077)
    out = checked_output(args.output_name)
    if args.resume:
        require(not (out / "trials.csv").exists(), "Already completed")
    else:
        if not args.private_root:
            parser.error("--private-root is required for a new Dev run")
        prepare(args.private_root, out)
    run_all(out, args.workers, args.smoke)
