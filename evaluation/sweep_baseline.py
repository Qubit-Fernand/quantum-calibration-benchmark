"""Reference policy for synthetic sweeps. Reads only the public measurement API."""
import json

import numpy as np
from scipy.optimize import curve_fit


def solve(measure):
    view = measure()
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

    if kind == "discovery":
        xs = np.linspace(lo, hi, 301)
        ys = spectrum(xs)
        centers = []
        for i in np.argsort(ys):
            if all(abs(xs[i] - c) > 15 for c in centers):
                centers.append(xs[i])
            if len(centers) == 6:
                break
        grids = [np.linspace(c-2.5, c+2.5, 25) for c in centers]
        rows = spectrum(np.concatenate(grids)).reshape(6, -1)
        return [float(g[np.argmin(np.convolve(y, [1, 2, 1], "valid"))+1])
                for g, y in zip(grids, rows)]
    if kind == "punchout":
        power = view["axes"][1]
        powers = list(range(power["min"], power["max"]+1, power["step"]))
        xs = np.linspace(lo, hi, 37)
        ys = scan([[float(x), p] for p in powers for x in xs]).reshape(len(powers), -1)
        centers = xs[ys.argmin(axis=1)]
        return [max(p for p, c in zip(powers, centers) if abs(c-centers[0]) <= 0.5)]
    if kind == "optimization":
        grid = [[float(a), float(t)] for a in np.linspace(lo, hi, 9)
                for t in np.linspace(100, 1100, 9)]
        best = np.argsort(scan(grid).mean(axis=1))[-4:]
        candidates = np.asarray(grid)[best]
        repeated = scan(candidates.tolist()*7).reshape(7, 4, 2).mean(axis=(0, 2))
        return np.average(candidates, axis=0, weights=np.exp(80*(repeated-1))).tolist()

    def peak(x, background, height, center, width):
        return background + height / (1 + 4*((x-center)/width)**2)

    if kind == "fitting":
        xs = np.linspace(lo, hi, 191)
        ys = spectrum(xs)
        params, _ = curve_fit(peak, xs, ys, p0=[1, -0.4, xs[ys.argmin()], 3])
        return [float(params[2]), abs(float(params[3]))]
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
