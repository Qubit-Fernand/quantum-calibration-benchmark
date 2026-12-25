"""Independent matrix-ODE and exact binomial cross-check of Dev submission scores."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import reduce
import os

import numpy as np
from scipy.integrate import solve_ivp
from scipy.stats import binom

from dev_baselines import checked_output, require
from run_dev_acceptance import read, save, table


def reference_probability(snapshot, control):
    """Integrate the matrix master equation directly and measure one tensor effect."""
    device, task = snapshot["device"], snapshot["task"]
    n, target = device["n_qubits"], task["target"]
    ident = np.eye(2)
    x = np.array([[0., 1.], [1., 0.]])
    z = np.diag([1., -1.])
    down = np.array([[0., 1.], [0., 0.]])
    basis = {"zero": ident, "one": x, "plus": (x+z)/np.sqrt(2)}

    def at(mat, pos):
        return np.kron(np.kron(np.eye(2**pos), mat), np.eye(2**(n-1-pos)))

    initial, effects, jumps = [], [], []
    h = np.zeros((2**n, 2**n))
    for i in range(n):
        rot = ident if i == target else basis[task["spectator_states"][i]]
        initial.append(rot[:, 0])
        p01, p10 = device["readout_errors"][i]
        response = [p01, 1-p10] if i == target else [1-p01, p10]
        effects.append(rot @ np.diag(response) @ rot.T)
        gain = sum(device["drive_matrix"][i][j] *
                   (1. if j == target else control["compensation"][j]) /
                   device["isolated_pi_amplitudes"][j] for j in range(n))
        h += at((gain*control["amplitude"]*np.pi*x + device["detuning"][i]*z)/2, i)
        for j in range(i):
            h += (device["zz"][j][i]/4)*(at(z, i) @ at(z, j))
        for op, rate in [(down, device["gamma1"][i]), (z, device["gamma_phi"][i]/2)]:
            jump = np.sqrt(rate) * at(op, i)
            jumps.append((jump, jump.T @ jump))

    def rhs(_, flat):
        rho = flat.reshape(h.shape)
        drho = -1j*(h@rho-rho@h)
        for jump, gram in jumps:
            drho += jump@rho@jump.T - (gram@rho+rho@gram)/2
        return drho.ravel()

    psi = reduce(np.kron, initial)
    rho0 = np.outer(psi, psi).astype(complex)
    sol = solve_ivp(rhs, [0., 1.], rho0.ravel(), method="DOP853", rtol=1e-10, atol=1e-12)
    require(sol.success, "Failed independent integration")
    rho = sol.y[:, -1].reshape(h.shape)
    require(abs(np.trace(rho)-1.) < 1e-9 and np.linalg.eigvalsh(rho).min() >= -1e-9
            and np.max(abs(rho-rho.conj().T)) < 1e-9, "Unphysical final state")
    return float(np.trace(reduce(np.kron, effects) @ rho).real)


def check(job):
    out, path = job
    ref = read(path)
    result = ref["result"]
    if not result["submitted"]:
        return None
    last = ref["steps"][-1]
    snapshot = read(out / "harbor" / result["task"] / "tests/private_case.json")["initial"]
    p = reference_probability(snapshot, last["action"]["control"])
    counts = last["outcome"]["counts"]
    target = snapshot["task"]["target"]
    index = 2**(snapshot["device"]["n_qubits"]-1-target)
    require(sum(counts) == 4096, "Wrong verification budget")
    tail = float(binom.sf(counts[index]-1, 4096, .90))
    diff = abs(p-result["exact"])
    require(diff < 1e-8 and (tail <= .05) == result["accepted"]
            and (tail <= .05 and p >= .90) == result["passed"], "Numerical discrepancy")
    return dict(task=result["task"], policy=result["policy"], repeat=result.get("repeat", 0),
                absolute_error=diff, binomial_p=tail, score=result["passed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-name", default="dev-acceptance")
    args = parser.parse_args()
    os.umask(0o077)
    out = checked_output(args.output_name)
    paths = sorted(out.glob("trials/*/*/reference.json"))
    require(len(paths) == 810, "Missing native trials")
    paths.extend(sorted(out.glob("exceptions/*/trials/*/*/reference.json")))
    with ProcessPoolExecutor(max_workers=2) as pool:
        rows = [r for r in pool.map(check, [(out, p) for p in paths], chunksize=8) if r]
    table(out / "numerics.csv", rows)
    save(out / "numerics.json", dict(submissions=sum(not r["repeat"] for r in rows),
         exceptions=sum(bool(r["repeat"]) for r in rows), checked=len(rows),
         max_abs_error=max(r["absolute_error"] for r in rows), disagreements=0))
