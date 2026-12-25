"""Reference policy for synthetic sweeps. Reads only the public measurement API."""
import json

import numpy as np
from scipy.optimize import curve_fit


def solve(measure):
    view = measure()
    if view["category"] == "resonator":
        if __package__:
            from .resonator_baseline import solve_resonator
        else:
            from resonator_baseline import solve_resonator
        return solve_resonator(view, measure)
    kind = view["kind"]
    axis = view["axes"][0]
    lo, hi = axis["min"], axis["max"]

    def scan(points):
        values = []
        for start in range(0, len(points), 128):
            result = measure(json.dumps(dict(action="scan", points=points[start:start+128])))
            values.extend(result["history"][-1]["values"])
        return np.asarray(values)

    def spectrum(xs):
        return scan([[float(x)] for x in xs])

    if kind == "optimization":
        grid = [[float(a), float(t)] for a in np.linspace(lo, hi, 9)
                for t in np.linspace(100, 1100, 9)]
        best = np.argsort(scan(grid).mean(axis=1))[-4:]
        candidates = np.asarray(grid)[best]
        repeated = scan(candidates.tolist()*7).reshape(7, 4, 2).mean(axis=(0, 2))
        return np.average(candidates, axis=0, weights=np.exp(80*(repeated-1))).tolist()

    def peak(x, background, height, center, width):
        return background + height / (1 + 4*((x-center)/width)**2)

    xs = np.linspace(lo, hi, 101)
    ys = spectrum(xs)
    center = np.clip(xs[ys.argmax()], lo+4, hi-4)
    xs = np.linspace(center-4, center+4, 79)
    ys = spectrum(xs)
    params, _ = curve_fit(peak, xs, ys, p0=[0.08, 0.4, center, 3],
                          bounds=([0, 0, center-3, 0.5], [0.4, 1, center+3, 10]))
    return [float(params[2]) * (2 if kind == "f02" else 1)]


if __name__ == "__main__":
    from measurement import measure
    response = measure(json.dumps(dict(action="submit", answer=solve(measure))))
    if response != {"closed": True}:
        raise RuntimeError(response)
