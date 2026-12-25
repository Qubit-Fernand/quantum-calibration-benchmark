"""Synthetic excitation spectra with finite-shot readout."""
import math


def device(kind, level, rng):
    return dict(center=rng.uniform(4962, 5038) if kind == "f01" else rng.uniform(4832, 4908),
                width=rng.uniform(2, 5), height=rng.uniform(0.48, 0.76) if kind == "f01"
                else rng.uniform(0.27, 0.43), phase=rng.uniform(0, 6))


def measure(kind, d, point, level, rng):
    f = point[0]
    p = 0.08 + 0.018 * math.sin(f / 9 + d["phase"])
    p += d["height"] / (1 + (2 * (f - d["center"]) / d["width"]) ** 2)
    shots = (512, 192, 64)[level]
    return int(rng.binomial(shots, p)) / shots


def grade(kind, d, answer, rng):
    factor = 2 if kind == "f02" else 1
    error = abs(answer[0] - factor * d["center"])
    return error <= factor * 0.5, dict(transition_error_mhz=error)
