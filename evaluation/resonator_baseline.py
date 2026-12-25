"""Resonator reference analysis using only measured I/Q and the public protocol."""
import json

import numpy as np
from scipy.ndimage import median_filter
from scipy.optimize import least_squares


def intensity(iq):
    return np.sum(np.square(iq), axis=-1)


def fit(xs, iq):
    """Fit a complex pole while eliminating a local quadratic cable background."""
    guess = xs[intensity(iq).argmin()]
    local = abs(xs - guess) <= 1.25
    x = xs[local] - guess
    y = iq[local, 0] + 1j*iq[local, 1]
    y /= np.median(abs(y))

    def residual(params):
        offset, width = params
        pole = 1 / (1 + 2j*(x - offset)/width)
        design = np.column_stack((np.ones_like(x), x, x*x, pole))
        coeff = np.linalg.lstsq(design, y, rcond=None)[0]
        err = y - design @ coeff
        return np.concatenate((err.real, err.imag))

    result = least_squares(residual, [0, 0.5], bounds=([-0.6, 0.12], [0.6, 1.5]))
    return float(guess + result.x[0]), float(result.x[1])


def solve_resonator(view, measure):
    kind = view["kind"]
    full = kind == "end_to_end"
    axis = view["axes"][0]
    lo, hi = axis["min"], axis["max"]

    def scan(stage, points, candidates=None):
        values = []
        for start in range(0, len(points), 128):
            action = dict(action="scan", points=points[start:start+128])
            if full:
                action["stage"] = stage
                if start == 0 and candidates is not None:
                    action["candidates_mhz"] = candidates
            result = measure(json.dumps(action))
            if "error" in result:
                raise RuntimeError(result["error"])
            values.extend(result["history"][-1]["values"])
        return np.asarray(values)

    if kind == "discovery" or full:
        xs = np.linspace(lo, hi, 2401)
        db = 10*np.log10(intensity(scan("discovery", xs[:, None].tolist())))
        contrast = median_filter(db, size=29) - db
        centers = []
        for idx in np.argsort(-contrast):
            if all(abs(xs[idx] - c) > 25 for c in centers):
                centers.append(float(xs[idx]))
            if len(centers) == 6:
                break
        centers.sort()
        if not full:
            return centers
    else:
        centers = [(lo + hi)/2]

    if kind == "fitting":
        xs = np.linspace(lo, hi, 181)
        return list(fit(xs, scan("fitting", xs[:, None].tolist())))

    axis = view["axes"][1]
    powers = list(range(axis["min"], axis["max"]+1, axis["step"]))
    settings = []
    for i, candidate in enumerate(centers):
        xs = np.linspace(candidate-3, candidate+3, 49)
        grid = [[float(x), p] for p in powers for x in xs]
        iq = scan("punchout", grid, centers if i == 0 else None).reshape(len(powers), -1, 2)
        peaks = [fit(xs, trace)[0] for trace in iq]
        reference = np.median(peaks[:3])
        index = max(j for j, f in enumerate(peaks) if abs(f-reference) <= 0.10)
        settings.append((peaks[index], powers[index]))
    if not full:
        return [settings[0][1]]
    table = []
    for center, power in settings:
        xs = np.linspace(center-1.5, center+1.5, 81)
        iq = scan("fitting", [[float(f), power] for f in xs])
        frequency, width = fit(xs, iq)
        table.append([frequency, power, width])
    return table
