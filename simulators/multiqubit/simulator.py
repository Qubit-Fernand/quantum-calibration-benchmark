"""Exact constant-pulse Lindblad evolution for 1--3 two-level qubits.

Time is normalized to one pulse duration. Qubit 0 is the most significant bit.
C[i,j] is coherent drive leakage from line j into qubit i, in angular frequency.
This is an effective model, not a device-specific pulse/transfer-function model.
"""
from functools import lru_cache

import numpy as np
from scipy.linalg import expm

VERSION = 'multiqubit-lindblad-v1'
I2 = np.eye(2, dtype=complex)
X = np.array([[0, 1], [1, 0]], dtype=complex)
Z = np.diag([1., -1.]).astype(complex)
LOWER = np.array([[0, 1], [0, 0]], dtype=complex)
HADAMARD = np.array([[1, 1], [1, -1]], dtype=complex) / np.sqrt(2)


def tensor(items):
    out = np.ones((1, 1), dtype=complex)
    for item in items:
        out = np.kron(out, item)
    return out


@lru_cache(maxsize=3)
def operators(n):
    if n not in (1, 2, 3):
        raise ValueError('Only 1--3 qubits are supported')
    return tuple(tuple(tensor([op if j == i else I2 for j in range(n)])
                       for i in range(n)) for op in (X, Z, LOWER))


def dissipator(op):
    ident = np.eye(op.shape[0])
    product = op.conj().T @ op
    return (np.kron(op.conj(), op) - .5 * np.kron(ident, product)
            - .5 * np.kron(product.T, ident))


class Simulator:
    def __init__(self, device, target, spectator_states):
        self.device = device
        self.n = int(device['n_qubits'])
        self.target = int(target)
        self.x, self.z, self.lower = operators(self.n)
        self.dim = 2 ** self.n
        self.ident = np.eye(self.dim)
        self.coupling = np.asarray(device['drive_matrix'], dtype=float)
        self.gain = np.pi / np.asarray(device['isolated_pi_amplitudes'], dtype=float)
        h_static = sum(float(device['detuning'][i]) * self.z[i] / 2
                       for i in range(self.n))
        for i in range(self.n):
            for j in range(i + 1, self.n):
                h_static += float(device['zz'][i][j]) * (self.z[i] @ self.z[j]) / 4
        self.base = self.commutator(h_static)
        for i in range(self.n):
            self.base += float(device['gamma1'][i]) * dissipator(self.lower[i])
            self.base += float(device['gamma_phi'][i]) / 2 * dissipator(self.z[i])
        self.drive_generators = [self.commutator(op / 2) for op in self.x]
        rotations = []
        for i, state in enumerate(spectator_states):
            if i == target or state == 'zero':
                rotations.append(I2)
            elif state == 'one':
                rotations.append(X)
            elif state == 'plus':
                rotations.append(HADAMARD)
            else:
                raise ValueError('Unsupported preparation')
        preparation = tensor(rotations)
        initial = preparation[:, 0]
        self.rho0 = np.outer(initial, initial.conj())
        # Invert spectator preparation before computational-basis readout.
        self.measure_rotation = preparation.conj().T
        self.expected_index = 1 << (self.n - 1 - self.target)
        channels = []
        for p01, p10 in device['readout_errors']:
            channels.append(np.array([[1-p01, p10], [p01, 1-p10]]))
        self.readout = tensor(channels).real

    def commutator(self, h):
        return -1j * (np.kron(self.ident, h) - np.kron(h.T, self.ident))

    def density(self, control):
        amplitudes = float(control['amplitude']) * np.asarray(control['compensation'], dtype=float)
        amplitudes[self.target] = float(control['amplitude'])
        omega = self.coupling @ (self.gain * amplitudes)
        generator = self.base.copy()
        for w, drive in zip(omega, self.drive_generators):
            generator += w * drive
        return (expm(generator) @ self.rho0.reshape(-1, order='F')).reshape(
            self.dim, self.dim, order='F')

    def probabilities(self, control):
        rho = self.density(control)
        rotated = self.measure_rotation @ rho @ self.measure_rotation.conj().T
        quantum = np.real(np.diag(rotated))
        if (np.min(quantum) < -1e-9 or not np.isclose(quantum.sum(), 1., atol=1e-9)
                or np.max(np.abs(rho-rho.conj().T)) > 1e-9):
            raise ArithmeticError('Invalid evolved state')
        quantum = np.maximum(quantum, 0)
        quantum /= quantum.sum()
        observed = self.readout @ quantum
        observed = np.maximum(observed, 0)
        observed /= observed.sum()
        return observed, quantum

    def measure(self, control, shots, rng):
        probabilities, _ = self.probabilities(control)
        return rng.multinomial(shots, probabilities).tolist()


def zero_noise_device(n, a_pi=.36):
    """Analytic reference fixture, not used as a hidden shortcut by policies."""
    return dict(n_qubits=n, isolated_pi_amplitudes=[a_pi]*n,
                drive_matrix=np.eye(n).tolist(), detuning=[0.]*n,
                zz=np.zeros((n, n)).tolist(), gamma1=[0.]*n,
                gamma_phi=[0.]*n, readout_errors=[[0., 0.]]*n)
