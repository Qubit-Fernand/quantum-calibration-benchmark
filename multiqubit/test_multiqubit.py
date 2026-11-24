from copy import deepcopy

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from multiqubit.build_dataset import make_device, make_task
from multiqubit.environment import CalibrationEnv, dumps, teacher_action, terminal_reward_batch
from multiqubit.simulator import Simulator, zero_noise_device


@pytest.mark.parametrize('n', [1, 2, 3])
def test_uncoupled_analytic_rabi_and_spectator_preservation(n):
    device = zero_noise_device(n)
    for target in range(n):
        for prep in ('zero', 'one', 'plus'):
            sim = Simulator(device, target, [prep]*n)
            for amplitude in (0., .12, .36, .55):
                control = dict(amplitude=amplitude, compensation=[0.]*n)
                observed, quantum = sim.probabilities(control)
                expected = np.sin(np.pi*amplitude/(2*.36))**2
                assert quantum[sim.expected_index] == pytest.approx(expected, abs=1e-12)
                assert quantum[0] == pytest.approx(1-expected, abs=1e-12)
                np.testing.assert_allclose(observed, quantum)


def test_directional_drive_leakage_and_active_cancellation():
    d = zero_noise_device(2)
    d['drive_matrix'][1][0] = .2
    sim = Simulator(d, 0, ['zero', 'zero'])
    uncancelled, _ = sim.probabilities(dict(amplitude=.36, compensation=[0., 0.]))
    cancelled, _ = sim.probabilities(dict(amplitude=.36, compensation=[0., -.2]))
    assert uncancelled[2] == pytest.approx(np.cos(np.pi*.2/2)**2)
    assert cancelled[2] == pytest.approx(1.)
    reverse = zero_noise_device(2)
    reverse['drive_matrix'][0][1] = .2
    prob, _ = Simulator(reverse, 0, ['zero', 'zero']).probabilities(
        dict(amplitude=.36, compensation=[0., 0.]))
    assert prob[2] == pytest.approx(1.)


def test_relaxation_and_dephasing_conventions():
    d = zero_noise_device(2)
    d['gamma1'][1] = .2
    sim = Simulator(d, 0, ['zero', 'one'])
    rho = sim.density(dict(amplitude=0., compensation=[0., 0.]))
    assert rho[1, 1].real == pytest.approx(np.exp(-.2))
    d = zero_noise_device(2)
    d['gamma_phi'][1] = .3
    rho = Simulator(d, 0, ['zero', 'plus']).density(dict(amplitude=0., compensation=[0., 0.]))
    assert rho[0, 1].real == pytest.approx(.5*np.exp(-.3))


@pytest.mark.parametrize('n', [1, 2, 3])
def test_exact_evolution_against_independent_matrix_ode(n):
    d, _ = make_device(n, 'strong', 1234+n, ood=True, topology_index=3)
    sim = Simulator(d, 0, ['plus']*n)
    control = dict(amplitude=.39, compensation=[0.]+[.11]*(n-1))
    amplitudes = .39*np.array(control['compensation'])
    amplitudes[0] = .39
    omega = np.asarray(d['drive_matrix']) @ (np.pi/np.asarray(d['isolated_pi_amplitudes'])*amplitudes)
    h = sum((omega[i]*sim.x[i]+d['detuning'][i]*sim.z[i])/2 for i in range(n))
    for i in range(n):
        for j in range(i+1, n):
            h += d['zz'][i][j]*(sim.z[i]@sim.z[j])/4
    collapse = [np.sqrt(d['gamma1'][i])*sim.lower[i] for i in range(n)]
    collapse += [np.sqrt(d['gamma_phi'][i]/2)*sim.z[i] for i in range(n)]
    def rhs(t, flat):
        rho = flat.reshape(sim.dim, sim.dim)
        delta = -1j*(h@rho-rho@h)
        for c in collapse:
            product = c.conj().T@c
            delta += c@rho@c.conj().T-(product@rho+rho@product)/2
        return delta.reshape(-1)
    solution = solve_ivp(rhs, (0, 1), sim.rho0.reshape(-1), rtol=1e-10, atol=1e-12)
    actual = sim.density(control)
    assert solution.success
    np.testing.assert_allclose(actual, solution.y[:, -1].reshape(sim.dim, sim.dim), atol=2e-10)
    assert np.trace(actual) == pytest.approx(1.)
    assert np.linalg.eigvalsh(actual).min() >= -1e-12


def environment(seed=17, n=3):
    d, _ = make_device(n, 'medium', seed, topology_index=4)
    task, _ = make_task(n, 1, 1, seed+1)
    task.update(prerequisite='ready', budget_limited=False)
    return CalibrationEnv(d, task, seed+2)


def test_restore_replay_truth_isolation_and_budget_accounting():
    env = environment()
    snapshot = env.snapshot()
    replica = CalibrationEnv.restore(snapshot)
    public = env.public()
    assert not {'device', 'seed', 'noise_tier', 'group_id', 'drive_matrix', 'gamma1'} & public.keys()
    public['scans'].clear()
    assert env.observation['scans']
    while not env.terminal:
        action = teacher_action(env.public())
        first, second = env.step(dumps(action)), replica.step(dumps(action))
        assert first == second
        assert env.public() == replica.public()
        assert first['status'] != 'invalid_action'
    expected = snapshot['initial_shots'] + sum(h['shots'] for h in env.observation['history'])
    assert env.total_shots == expected
    assert env.observation['constraints']['search_shots_remaining'] >= 0
    assert env.observation['constraints']['verification_shots_remaining'] >= 0
    with pytest.raises(ValueError, match='episode_terminated'):
        env.step(dumps(action))


@pytest.mark.parametrize('text', [
    '```json\n{}\n```', '{"action":"submit","action":"scan"}', '[]',
    '{"action":"submit","control":{"amplitude":NaN,"compensation":[0,0,0]},"evidence_scan_ids":["scan-000"]}',
    '{"action":"submit","control":{"amplitude":true,"compensation":[0,0,0]},"evidence_scan_ids":["scan-000"]}',
    '{"action":"submit","control":{"amplitude":0.35,"compensation":[0,0,0]},"evidence_scan_ids":["fake"]}',
    '{"action":"scan","axis":"amplitude","values":[0.1,0.2,0.3,0.4,0.5],"anchor":{"amplitude":0.35,"compensation":[0,0,0]},"shots_per_point":true}',
])
def test_invalid_actions_do_not_acquire(text):
    env = environment()
    before = deepcopy(env.observation)
    shots = env.total_shots
    outcome = env.step(text)
    assert outcome['status'] == 'invalid_action'
    assert outcome['shots'] == 0
    assert env.observation == before
    assert env.total_shots == shots


def test_heldout_support_and_location_patterns():
    for n in (1, 2, 3):
        iid, topology = make_device(n, 'medium', 123, topology_index=3)
        ood, ood_topology = make_device(n, 'medium', 124, ood=True)
        assert max(abs(x) for x in iid['detuning']) <= .18
        assert min(abs(x) for x in ood['detuning']) >= .30
        if n == 3:
            assert topology == 'nonlocal_02'
            assert ood_topology == 'triangle'
            assert iid['drive_matrix'][0][2] != 0
            assert iid['drive_matrix'][0][1] == 0


def test_task_axes_are_not_locked_to_target_position():
    coverages = {target: set() for target in range(3)}
    spectator_pairs = {target: set() for target in range(3)}
    for group_index in range(40):
        local_coverages = set()
        for variant in range(3):
            task, coverage = make_task(3, variant, group_index, 10000*group_index+variant+1)
            target = task['target']
            coverages[target].add(coverage)
            local_coverages.add(coverage)
            spectator_pairs[target].add(tuple(s for i, s in enumerate(task['spectator_states']) if i != target))
        assert len(local_coverages) == 3
    assert all(len(values) == 3 for values in coverages.values())
    assert all(len(values) >= 7 for values in spectator_pairs.values())


def test_terminal_grpo_adapter_and_independent_verification():
    env = environment(n=1)
    while True:
        action = teacher_action(env.public())
        if action['action'] != 'scan':
            break
        env.step(dumps(action))
    snapshot = env.snapshot()
    completion = [dict(role='assistant', content=dumps(action))]
    rewards = terminal_reward_batch([completion, [None]], ['case', 'case'],
                                    cases={'case': snapshot}, rollout_seed=100)
    assert rewards[0] == CalibrationEnv.restore(snapshot, seed=100).step(dumps(action), terminal_only=True)['reward']
    assert rewards[1] == -2.
    assert env.snapshot() == snapshot
    scan = dict(action='scan', axis='amplitude', values=[.1,.2,.3,.4,.5],
                anchor=dict(amplitude=.35, compensation=[0.]), shots_per_point=128)
    assert CalibrationEnv.restore(snapshot).step(dumps(scan), terminal_only=True)['status'] == 'invalid_action'


def test_readout_bit_order_and_sampling():
    d = zero_noise_device(2)
    d['readout_errors'] = [[.02, .1], [.03, .2]]
    sim = Simulator(d, 0, ['zero', 'zero'])
    observed, quantum = sim.probabilities(dict(amplitude=.36, compensation=[0., 0.]))
    assert quantum[2] == pytest.approx(1.)
    assert observed[2] == pytest.approx(.9*.97)
    counts = sim.measure(dict(amplitude=.36, compensation=[0., 0.]), 1000, np.random.default_rng(1))
    assert len(counts) == 4 and sum(counts) == 1000
