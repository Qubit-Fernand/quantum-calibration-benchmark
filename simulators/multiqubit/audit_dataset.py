"""Mechanical integrity/split checks; no test-policy evaluation or test tuning."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from .build_dataset import SPLITS, digest, run_teacher
from .environment import CalibrationEnv, dumps, strict_loads


def rows(path):
    with path.open() as handle:
        for line in handle:
            yield strict_loads(line)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_observation(obs):
    forbidden = {'seed', 'device', 'noise_tier', 'group_id', 'drive_matrix',
                 'isolated_pi_amplitudes', 'gamma1', 'gamma_phi', 'zz', 'detuning',
                 'readout_errors', 'reward', 'accepted'}
    def visit(obj):
        if isinstance(obj, dict):
            require(not forbidden.intersection(obj), 'Private key in observation')
            for value in obj.values():
                visit(value)
        elif isinstance(obj, list):
            for value in obj:
                visit(value)
    visit(obs)
    n = obs['n_qubits']
    index = int(obs['expected_bitstring'], 2)
    for scan in obs['scans']:
        for point in scan['points']:
            counts = point['counts']
            require(len(counts) == 2**n and all(type(k) is int and k >= 0 for k in counts), 'Invalid counts')
            require(sum(counts) == point['shots'], 'Shot mismatch')
            require(abs(counts[index]/point['shots']-point['joint_success_rate']) < 1e-12, 'Rate mismatch')


def audit(root, replay_per_split=9):
    root = Path(root)
    manifest = json.loads((root/'manifest.json').read_text())
    require(manifest['status'] == 'complete', 'Generation incomplete')
    hashes = json.loads((root/'sha256.json').read_text())
    for name, expected in hashes.items():
        require(hashlib.sha256((root/name).read_bytes()).hexdigest() == expected, f'Hash mismatch: {name}')
    for name, expected in manifest['source_sha256'].items():
        require(hashlib.sha256((root/'source_snapshot'/'multiqubit'/name).read_bytes()).hexdigest() == expected,
                f'Source snapshot mismatch: {name}')
    mapping, groups, devices = {}, {}, {}
    sizes = Counter()
    for row in rows(root/'split_manifest.jsonl'):
        cid, gid, split = row['case_id'], row['group_id'], row['split']
        require(cid not in mapping, 'Duplicate case_id')
        mapping[cid] = row
        require(groups.setdefault(gid, split) == split, 'Device group crossed splits')
        require(devices.setdefault(row['device_sha256'], split) == split, 'Same device crossed splits')
        sizes[gid] += 1
    require(set(sizes.values()) == {3}, 'Each device must have exactly three related episodes')
    report = dict(status='passed', checks=['artifact hashes', 'source hashes', 'group isolation',
        'unique device fingerprints', 'prompt/private separation', 'count conservation',
        'teacher action legality', 'terminal GRPO lookup', 'train/dev deterministic replay'], splits={})
    for split in SPLITS:
        directory = root/split
        cases = {r['case_id']: r for r in rows(directory/'evaluator_private'/'cases.jsonl')}
        expected_ids = {cid for cid, r in mapping.items() if r['split'] == split}
        require(set(cases) == expected_ids, 'Private case coverage mismatch')
        for cid, case in cases.items():
            require(digest(case['initial']['device']) == mapping[cid]['device_sha256'], 'Device fingerprint mismatch')
            detuning = case['initial']['device']['detuning']
            require(all(.30 <= abs(x) <= .50 for x in detuning) if split == 'test_ood'
                    else all(abs(x) <= .18 for x in detuning), 'OOD support isolation failed')
            require(('terminal' in case) == (split in ('train', 'dev')), 'Unexpected heldout teacher state')
        observed_ids = set()
        for row in rows(directory/'benchmark.jsonl'):
            cid = row['case_id']
            require(cid not in observed_ids, 'Repeated benchmark row')
            observed_ids.add(cid)
            require(row['prompt'] == CalibrationEnv.restore(cases[cid]['initial']).prompt(), 'Initial prompt mismatch')
            check_observation(strict_loads(row['prompt'][1]['content']))
        require(observed_ids == expected_ids, 'Benchmark coverage mismatch')
        stats = dict(episodes=len(cases), groups=len({mapping[cid]['group_id'] for cid in cases}),
                     test_policy_evaluated=False)
        if split in ('train', 'dev'):
            grpo_ids = set()
            for row in rows(directory/'grpo.jsonl'):
                cid = row['case_id']
                require(cid not in grpo_ids, 'Repeated GRPO row')
                grpo_ids.add(cid)
                require('completion' not in row, 'GRPO includes target completion')
                require(row['prompt'] == CalibrationEnv.restore(cases[cid]['terminal']).prompt(True), 'Terminal prompt mismatch')
                check_observation(strict_loads(row['prompt'][1]['content']))
            require(grpo_ids == expected_ids, 'GRPO coverage mismatch')
            sft_path = directory/('sft.jsonl' if split == 'train' else 'evaluator_private/reference_sft.jsonl')
            sft_count = 0
            for row in rows(sft_path):
                cid = row['case_id']
                require(cid in expected_ids, 'SFT split mismatch')
                env = CalibrationEnv.restore(cases[cid]['initial'])
                obs = strict_loads(row['prompt'][1]['content'])
                check_observation(obs)
                env.observation = obs
                env.search_actions = 4-obs['remaining_scans']
                env.decisions = 6-obs['remaining_decisions']
                env.validate(strict_loads(row['completion'][0]['content']))
                sft_count += 1
            require(sft_count == manifest['summary'][split]['stats']['sft_rows'], 'SFT count mismatch')
            saved = {r['case_id']: r for r in rows(directory/'evaluator_private/teacher_rollouts.jsonl')}
            # One per qubit/noise cell; dev/train only, no heldout policy results.
            selected, seen_cells = [], set()
            for cid in cases:
                cell = (mapping[cid]['n_qubits'], mapping[cid]['noise_tier'])
                if cell not in seen_cells:
                    selected.append(cid)
                    seen_cells.add(cell)
            for cid in selected[:replay_per_split]:
                _, terminal, result = run_teacher(CalibrationEnv.restore(cases[cid]['initial']))
                require(terminal == cases[cid]['terminal'], 'Terminal replay mismatch')
                for key in result:
                    require(result[key] == saved[cid][key], f'Teacher replay mismatch: {key}')
            stats.update(sft_rows=sft_count, grpo_rows=len(grpo_ids), replayed=min(len(selected), replay_per_split))
        else:
            require(not (directory/'sft.jsonl').exists() and not (directory/'grpo.jsonl').exists(),
                    'Heldout set unexpectedly exports training data')
        report['splits'][split] = stats
        print(dumps(dict(audited=split, **stats)), flush=True)
    (root/'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    args = parser.parse_args()
    print(dumps(audit(args.dataset)))
