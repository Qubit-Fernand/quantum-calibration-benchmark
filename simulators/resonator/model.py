"""Phenomenological complex transmission of a multiplexed readout line (MHz, dBm)."""
import cmath
import math

REFERENCE_POWER = -44
POWERS = tuple(range(REFERENCE_POWER, -21, 2))
MAX_SHIFT = 0.10
FIT_POWER = -38


def device(kind, level, rng):
    # Nominal design spacing only. These are not measurements from the report.
    multiplexed = kind in ("discovery", "end_to_end")
    nominal = (7290, 7380, 7470, 7560, 7655, 7750) if multiplexed else (7292,)
    modes = []
    for i, target in enumerate(nominal):
        spread = 13 if multiplexed else 0.48
        sign = -1 if level == 0 or (i + level) % 3 else 1
        if not multiplexed and level == 2:
            sign = 1
        modes.append(dict(f0=target + rng.uniform(-spread, spread),
                          width=rng.uniform(0.32, 0.62),
                          coupling=rng.uniform(0.26, 0.50),
                          asymmetry=rng.uniform(-0.24, 0.24),
                          midpoint=int(rng.choice([-36, -34, -32, -30])) + rng.uniform(2.9, 3.2),
                          shift=sign * rng.uniform(1.1, 1.85)))
    return dict(modes=modes, phases=rng.uniform(0, 2*math.pi, 4).tolist())


def resonance(mode, power):
    """Smooth power-dependent displacement and broadening at punchout."""
    fraction = 1 / (1 + math.exp((mode["midpoint"] - power) / 0.78))
    return mode["f0"] + mode["shift"] * fraction, mode["width"] * (1 + 0.25 * fraction)


def operating_power(mode):
    reference, _ = resonance(mode, REFERENCE_POWER)
    return max(p for p in POWERS if abs(resonance(mode, p)[0] - reference) <= MAX_SHIFT)


def transmission(device, f, power):
    # Cable delay, insertion loss, standing waves and asymmetric complex notches.
    x = f - 7220
    a, b, c, d = device["phases"]
    db = (-31 - 0.018*x + 1.55*math.sin(x/18+a) + 0.86*math.sin(x/6+b)
          + 0.38*math.sin(x/2.3+c) + 0.17*math.sin(x/0.95+d))
    background = cmath.rect(10**(db/20), a - 0.19*x + 0.14*math.sin(x/14+b))
    response = background
    for mode in device["modes"]:
        center, width = resonance(mode, power)
        z = 2 * (f - center) / width
        response *= 1 - mode["coupling"] * complex(1, mode["asymmetry"]) / complex(1, z)
    return response, abs(background)


def measure(kind, device, point, level, rng):
    power = point[1] if len(point) == 2 else (FIT_POWER if kind == "fitting" else REFERENCE_POWER)
    signal, gain = transmission(device, point[0], power)
    noise = (0.007, 0.013, 0.022)[level] * gain * 10**(-(power - REFERENCE_POWER)/40)
    if kind == "fitting":
        noise /= 4  # Equivalent to 16 times as many independent averages.
    return [round(float(v + rng.normal(0, noise)), 9) for v in (signal.real, signal.imag)]


def fit_metrics(mode, power, freq, width):
    center, true_width = resonance(mode, power)
    error = abs(freq - center)
    relative = abs(width / true_width - 1)
    return dict(center_error_mhz=error, width_relative_error=relative,
                fit_ok=error <= 0.05 and relative <= 0.12)


def grade(kind, device, answer, rng):
    modes = device["modes"]
    if kind == "discovery":
        errors = [abs(f - resonance(m, REFERENCE_POWER)[0])
                  for f, m in zip(sorted(answer), modes)]
        matched = sum(e <= 0.5 for e in errors)
        return matched == 6, dict(matched=matched, missed=6-matched, spurious=6-matched,
                                  max_error_mhz=max(errors))
    if kind == "punchout":
        delta = answer[0] - operating_power(modes[0])
        return delta == 0, dict(power_error_db=delta)
    if kind == "fitting":
        metrics = fit_metrics(modes[0], FIT_POWER, *answer)
        return metrics["fit_ok"], metrics
    raise ValueError("Unknown standalone resonator measurement")
