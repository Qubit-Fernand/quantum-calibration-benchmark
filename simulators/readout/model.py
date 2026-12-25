"""Toy response surface for a fixed binary discriminator on prepared 0 and 1."""
import math


def device(kind, level, rng):
    return dict(amplitude=rng.uniform(0.34, 0.86), duration=rng.uniform(280, 880),
                bias=rng.uniform(-0.012, 0.012))


def accuracy(d, point):
    a, t = point
    loss = ((a - d["amplitude"]) / 0.38)**2 + ((t - d["duration"]) / 510)**2
    return 0.52 + 0.45 * math.exp(-loss)


def sample(d, point, shots, rng):
    p = accuracy(d, point)
    return [int(rng.binomial(shots, p + sign * d["bias"])) / shots for sign in (1, -1)]


def measure(kind, d, point, level, rng):
    return sample(d, point, (512, 192, 64)[level], rng)


def grade(kind, d, answer, rng):
    p0, p1 = sample(d, answer, 4096, rng)
    fidelity = (p0 + p1) / 2
    return fidelity >= 0.945, dict(accuracy=fidelity, correct_0=p0, correct_1=p1,
                                  verification_shots=8192)
