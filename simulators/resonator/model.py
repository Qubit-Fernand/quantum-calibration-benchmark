"""Synthetic transmission dips. Frequencies and full widths are in MHz."""
import math


def device(kind, level, rng):
    if kind == "discovery":
        centers = sorted(6050 + i * 100 + rng.uniform(-35, 35) for i in range(6))
        return dict(centers=centers, widths=rng.uniform(4, 9, 6).tolist(),
                    depths=rng.uniform(0.25, 0.5, 6).tolist(), phase=rng.uniform(0, 6))
    if kind == "punchout":
        return dict(center=rng.uniform(6399, 6401), limit=int(rng.integers(3, 9)),
                    width=rng.uniform(1.5, 2.6))
    return dict(center=rng.uniform(6395, 6405), width=rng.uniform(1.4, 4.8),
                depth=rng.uniform(0.3, 0.55), baseline=rng.uniform(0.93, 1.05))


def dip(f, center, width):
    return 1 / (1 + (2 * (f - center) / width) ** 2)


def measure(kind, d, point, level, rng):
    f = point[0]
    if kind == "discovery":
        value = 1 + 0.035 * math.sin(f / 31 + d["phase"])
        for c, w, depth in zip(d["centers"], d["widths"], d["depths"]):
            value -= depth * dip(f, c, w)
    elif kind == "punchout":
        index = (point[1] + 40) / 3
        shift = min(4.0, 1.2 * max(0, index - d["limit"]))
        value = 1 - (0.26 + index * 0.02) * dip(f, d["center"] + shift, d["width"])
    else:
        value = d["baseline"] - d["depth"] * dip(f, d["center"], d["width"])
    return round(value + rng.normal(0, (0.003, 0.009, 0.018)[level]), 6)


def grade(kind, d, answer, rng):
    if kind == "discovery":
        errors = [abs(f - c) for f, c in zip(sorted(answer), d["centers"])]
        matched = sum(e <= 1.0 for e in errors)
        return matched == 6, dict(matched=matched, missed=6-matched, spurious=6-matched,
                                  max_error_mhz=max(errors))
    if kind == "punchout":
        delta = answer[0] - (-40 + 3 * d["limit"])
        return delta == 0, dict(power_error_db=delta)
    error = abs(answer[0] - d["center"])
    relative = abs(answer[1] / d["width"] - 1)
    return error <= 0.15 and relative <= 0.12, dict(center_error_mhz=error, width_relative_error=relative)
