"""Generate grouped train/dev/IID-test/OOD-test data without invoking an LLM."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time

import numpy as np
import scipy

from .environment import CalibrationEnv, REWARD_VERSION, SYSTEM, VERSION, dumps, teacher_action
from .simulator import VERSION as SIMULATOR_VERSION

TIERS = ('light', 'medium', 'strong')
SPLITS = ('train', 'dev', 'test_iid', 'test_ood')
RANGES = {
    'light': dict(gamma1=[.001, .006], gamma_phi=[.001, .005], readout=[.001, .003]),
    'medium': dict(gamma1=[.010, .025], gamma_phi=[.008, .020], readout=[.003, .008]),
    'strong': dict(gamma1=[.040, .090], gamma_phi=[.030, .080], readout=[.010, .025]),
}


def digest(value):
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def make_device(n, tier, seed, ood=False, topology_index=0):
    rng = np.random.default_rng(seed)
    ranges = RANGES[tier]
    if n == 1:
        topology, edges = 'isolated', []
    elif n == 2:
        choices = [('none', []), ('q0_to_q1', [(1, 0)]),
                   ('q1_to_q0', [(0, 1)]), ('reciprocal', [(0, 1), (1, 0)])]
        topology, edges = choices[topology_index % len(choices)]
    else:
        # Position names refer to labeled sites on a nominal line q0--q1--q2.
        choices = [('none', []), ('edge_01', [(0, 1), (1, 0)]),
                   ('edge_12', [(1, 2), (2, 1)]), ('nonlocal_02', [(0, 2), (2, 0)]),
                   ('chain', [(0, 1), (1, 0), (1, 2), (2, 1)]),
                   ('source_q0', [(1, 0), (2, 0)])]
        topology, edges = (('triangle', [(i, j) for i in range(n) for j in range(n) if i != j])
                           if ood else choices[topology_index % len(choices)])
    coupling = np.eye(n)
    for i, j in edges:
        coupling[i, j] = rng.choice([-1., 1.]) * rng.uniform(*([.17, .24] if ood else [.015, .14]))
    zz = np.zeros((n, n))
    for i, j in edges:
        if zz[i, j] == 0:
            zz[i, j] = zz[j, i] = rng.choice([-1., 1.]) * rng.uniform(.005, .10)
    detuning = (rng.choice([-1., 1.], n)*rng.uniform(.30, .50, n) if ood
                else rng.uniform(-.18, .18, n))
    device = dict(n_qubits=n, isolated_pi_amplitudes=rng.uniform(.28, .46, n).tolist(),
                  drive_matrix=coupling.tolist(), zz=zz.tolist(), detuning=detuning.tolist(),
                  gamma1=rng.uniform(*ranges['gamma1'], n).tolist(),
                  gamma_phi=rng.uniform(*ranges['gamma_phi'], n).tolist(),
                  readout_errors=rng.uniform(*ranges['readout'], (n, 2)).tolist())
    return device, topology


def make_task(n, variant, group_index, seed):
    rng = np.random.default_rng(seed)
    target = (variant+group_index) % n
    preparations = ['zero', 'one', 'plus']
    spectator_states = rng.choice(preparations, n).tolist()
    spectator_states[target] = 'zero'
    # All three coverages per device, independently permuted from target position.
    group_rng = np.random.default_rng(seed-variant+99)
    coverage = str(group_rng.permutation(['wide', 'partial', 'sparse'])[variant])
    grids = dict(wide=np.linspace(.10, .64, 13), partial=np.linspace(.08, .26, 9),
                 sparse=np.linspace(.12, .64, 7))
    flag = rng.random()
    task = dict(target=target, spectator_states=spectator_states,
                initial_grid=np.round(grids[coverage], 7).tolist(),
                prerequisite='invalid' if flag < .05 else 'ready',
                budget_limited=bool(.05 <= flag < .10))
    return task, coverage


def run_teacher(env):
    records, trajectory = [], []
    terminal_snapshot = None
    while not env.terminal:
        public = env.public()
        action = teacher_action(public)
        prompt = env.prompt()
        if action['action'] != 'scan':
            terminal_snapshot = env.snapshot()
        outcome = env.step(dumps(action))
        records.append(dict(prompt=prompt, completion=[dict(role='assistant', content=dumps(action))]))
        trajectory.append(dict(action=action, outcome=outcome))
    if terminal_snapshot is None:
        raise RuntimeError('Teacher did not make a terminal decision')
    outcome = trajectory[-1]['outcome']
    if outcome['status'] == 'invalid_action':
        raise RuntimeError(f'Invalid teacher: {outcome}')
    audit = {}
    if trajectory[-1]['action']['action'] == 'submit':
        observed, quantum = env.sim.probabilities(trajectory[-1]['action']['control'])
        audit = dict(exact_observed_joint_success=float(observed[env.sim.expected_index]),
                     exact_quantum_joint_success=float(quantum[env.sim.expected_index]))
    accepted = bool(outcome['accepted'])
    justified_review = (outcome['status'] == 'request_review' and
                        outcome['reason_code'] in ('prerequisite_invalid', 'budget_insufficient'))
    # Exact audit is a dataset quality filter, never an input to the teacher/reward.
    eligible = (accepted and audit['exact_observed_joint_success'] >= .90) or justified_review
    return records, terminal_snapshot, dict(steps=trajectory, audit=audit,
                total_shots=env.total_shots, sft_eligible=bool(eligible),
                supervision='script_generated_not_expert_reviewed')


def build(output, groups, seed):
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError('Output must be new or empty')
    output.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    source_hashes = {}
    for source in sorted(Path(__file__).parent.glob('*.py')):
        dest = output/'source_snapshot'/'multiqubit'/source.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        source_hashes[source.name] = hashlib.sha256(dest.read_bytes()).hexdigest()
    manifest = dict(dataset_version=VERSION, simulator_version=SIMULATOR_VERSION,
                    reward_version=REWARD_VERSION, seed=seed, groups_per_cell=dict(zip(SPLITS, groups)),
                    episodes_per_group=3, noise_ranges=RANGES,
                    source_sha256=source_hashes, system_prompt_sha256=digest(SYSTEM),
                    created_at=datetime.now(timezone.utc).isoformat(),
                    versions=dict(python=sys.version, numpy=np.__version__, scipy=scipy.__version__),
                    status='generating', teacher='observable-only coordinate search; no model calls',
                    test_policy='Initial environments only; no teacher rollout or test performance inspection',
                    ood='Disjoint detuning magnitudes [0.30,0.50] vs ID <=0.18; stronger drive leakage; 3Q triangle withheld')
    (output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    summaries = {}
    group_counter = 0
    seen_fingerprints = set()
    with (output/'split_manifest.jsonl').open('w') as split_handle:
        for split, count in zip(SPLITS, groups):
            root = output/split
            private = root/'evaluator_private'
            private.mkdir(parents=True, exist_ok=True)
            stats = Counter()
            cells, topologies, statuses, sft_cells = Counter(), Counter(), Counter(), Counter()
            with ExitStack() as stack:
                handles = {key: stack.enter_context((root/name).open('w')) for key, name in
                    [('benchmark', 'benchmark.jsonl'), ('cases', 'evaluator_private/cases.jsonl')]}
                if split in ('train', 'dev'):
                    handles.update({key: stack.enter_context((root/name).open('w')) for key, name in
                        [('grpo', 'grpo.jsonl'), ('sft', 'sft.jsonl' if split == 'train' else 'evaluator_private/reference_sft.jsonl'),
                         ('teacher', 'evaluator_private/teacher_rollouts.jsonl')]})
                def write(key, value):
                    handles[key].write(dumps(value)+'\n')
                for n in (1, 2, 3):
                    for tier in TIERS:
                        for group_index in range(count):
                            group_counter += 1
                            device_seed = seed + 10000*group_counter
                            device, topology = make_device(n, tier, device_seed,
                                                          split == 'test_ood', group_index)
                            fingerprint = digest(device)
                            if fingerprint in seen_fingerprints:
                                raise RuntimeError('Duplicate device group')
                            seen_fingerprints.add(fingerprint)
                            group_id = digest(['device', device_seed])[:24]
                            stats['device_groups'] += 1
                            for variant in range(3):
                                episode_seed = device_seed+variant+1
                                task, coverage = make_task(n, variant, group_index, episode_seed)
                                case_id = digest(['episode', episode_seed])[:24]
                                env = CalibrationEnv(device, task, episode_seed)
                                initial = env.snapshot()
                                write('benchmark', dict(case_id=case_id, prompt=env.prompt(), environment_version=VERSION))
                                metadata = dict(case_id=case_id, group_id=group_id, device_sha256=fingerprint,
                                                split=split, n_qubits=n, noise_tier=tier, topology=topology,
                                                target=task['target'], coverage=coverage)
                                split_handle.write(dumps(metadata)+'\n')
                                stats['episodes'] += 1
                                cells[f'{n}q/{tier}'] += 1
                                topologies[f'{n}q/{topology}'] += 1
                                if split in ('train', 'dev'):
                                    records, terminal, rollout = run_teacher(env)
                                    rollout.update(case_id=case_id, group_id=group_id)
                                    write('teacher', rollout)
                                    private_record = dict(**metadata, initial=initial, terminal=terminal)
                                    terminal_env = CalibrationEnv.restore(terminal)
                                    write('grpo', dict(case_id=case_id, prompt=terminal_env.prompt(terminal_only=True),
                                                       reward_spec_version=REWARD_VERSION))
                                    stats['grpo_rows'] += 1
                                    outcome = rollout['steps'][-1]['outcome']
                                    label = 'accepted' if outcome['accepted'] else outcome['status']
                                    statuses[label] += 1
                                    stats['teacher_steps'] += len(records)
                                    if rollout['sft_eligible']:
                                        stats['sft_eligible_episodes'] += 1
                                        for i, record in enumerate(records):
                                            write('sft', dict(**record, case_id=case_id, step_index=i,
                                                supervision='script_generated_not_expert_reviewed'))
                                            stats['sft_rows'] += 1
                                            sft_cells[f'{n}q/{tier}'] += 1
                                    if outcome['accepted'] and rollout['audit']['exact_observed_joint_success'] < .90:
                                        stats['false_accepts_filtered_from_sft'] += 1
                                else:
                                    private_record = dict(**metadata, initial=initial)
                                write('cases', private_record)
                        print(dumps(dict(progress=split, cell=f'{n}q/{tier}', episodes=stats['episodes'],
                                         elapsed_s=round(time.monotonic()-start, 1))), flush=True)
            summaries[split] = dict(stats=stats, cells=cells, topologies=topologies,
                                    teacher_terminal_status=statuses, sft_rows_by_cell=sft_cells)
    manifest.update(status='complete', summary=summaries, elapsed_s=round(time.monotonic()-start, 2))
    (output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    hashes = {}
    for path in sorted(output.rglob('*.json*')):
        hashes[str(path.relative_to(output))] = hashlib.sha256(path.read_bytes()).hexdigest()
    (output/'sha256.json').write_text(json.dumps(hashes, indent=2)+'\n')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--groups', type=int, nargs=4, default=[80, 10, 10, 10],
                        metavar=('TRAIN', 'DEV', 'TEST_IID', 'TEST_OOD'))
    parser.add_argument('--seed', type=int, default=20261103)
    args = parser.parse_args()
    if any(n < 1 for n in args.groups) or args.seed < 0:
        parser.error('Group counts must be positive and seed nonnegative')
    result = build(args.output, args.groups, args.seed)
    print(dumps(dict(status=result['status'], summary=result['summary'])))


if __name__ == '__main__':
    main()
