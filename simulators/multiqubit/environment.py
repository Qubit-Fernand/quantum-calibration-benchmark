"""Observable-only calibration policy interface and independent verification."""
from copy import deepcopy
import json
import math

import numpy as np
from scipy.stats import beta

from .simulator import Simulator

VERSION = 'multiqubit-calibration-v1'
REWARD_VERSION = 'multiqubit-observed-terminal-v1'
THRESHOLD = .90
VERIFY_SHOTS = 4096
SEARCH_BUDGET = 16384
SYSTEM = '''你在1至3比特系统中校准固定时长方波脉冲。目标比特从|0>翻转到|1>，
同时保持每个旁观比特的给定初态。测量前对旁观比特撤销制备旋转；因此成功比特串只有目标位为1。
这衡量该输入态的联合成功概率，不是完整量子门保真度。qubit 0是比特串最高位。
控制量amplitude是目标驱动线幅度，范围[0.05,0.70]；compensation长度等于比特数，
目标位置必须为0，其余位置范围[-0.30,0.30]，旁观驱动线幅度=amplitude*compensation[i]。
驱动串扰、ZZ耦合和噪声未知。工具返回原始联合计数、联合成功率和边际失败率，不能编造数据。
每轮只输出一个JSON对象：
scan: {"action":"scan","axis":"amplitude","values":[...],"anchor":{"amplitude":0.35,"compensation":[...]},"shots_per_point":256}
axis也可为compensation_q0等非目标位置；values须5至17个严格递增合法数，shots_per_point为128/256/512。
扫描时只改变axis，其余控制取anchor；每个点计入预算。最多4次追加扫描、6次决策。
submit: {"action":"submit","control":{"amplitude":0.35,"compensation":[...]},"evidence_scan_ids":["scan-000",...]}
submit须有4096 shots独立验证预算，终止本轮任务。独立联合成功率的单侧95%精确二项下界>=0.90才接受。
request_review: {"action":"request_review","reason_code":"insufficient_evidence"}
reason_code可为insufficient_evidence/prerequisite_invalid/budget_insufficient/model_mismatch。
仅在前置状态ready时允许scan和submit。以观测和预算决定补测、提交或转人工，非法动作终止。
评测真值、噪声分层、种子和未来结果不可见。'''
TERMINAL_SYSTEM = SYSTEM + '\n本条为终端决策题：已有搜索记录，禁止继续scan，只允许submit或request_review。'


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def strict_loads(text):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError('duplicate_key')
            obj[key] = value
        return obj
    def invalid(value):
        raise ValueError('nonfinite_number')
    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)


def number(value, lower, upper):
    return (type(value) in (int, float) and math.isfinite(value)
            and lower <= value <= upper)


def interval(k, n):
    # Both are one-sided 95% bounds, not a two-sided 95% interval.
    return [float(beta.ppf(.05, k, n-k+1)) if k else 0.,
            float(beta.ppf(.95, k+1, n-k)) if k < n else 1.]


def count_summary(counts, expected, n):
    shots = sum(counts)
    k = counts[expected]
    failures = [sum(c for i, c in enumerate(counts)
                    if ((i ^ expected) >> (n-1-q)) & 1) / shots for q in range(n)]
    return dict(joint_success_rate=k/shots, joint_bounds_one_sided_95=interval(k, shots),
                marginal_failure_rates=failures)


class CalibrationEnv:
    def __init__(self, device, task, seed):
        self.sim = Simulator(device, task['target'], task['spectator_states'])
        self.device = deepcopy(device)
        self.task = deepcopy(task)
        self.seed = int(seed)
        self.terminal = False
        self.decisions = 0
        self.search_actions = 0
        self.observation = dict(
            task='population_transfer_with_spectator_preservation',
            n_qubits=device['n_qubits'], target=task['target'],
            spectator_states=task['spectator_states'],
            expected_bitstring=format(self.sim.expected_index, f'0{self.sim.n}b'),
            pulse=dict(shape='constant_square', normalized_duration=1.),
            prerequisites={'status': task['prerequisite']},
            constraints=dict(amplitude_range=[.05, .70], compensation_range=[-.30, .30],
                search_shots_remaining=SEARCH_BUDGET,
                verification_shots_remaining=0 if task['budget_limited'] else VERIFY_SHOTS,
                max_additional_scans=4, max_decisions=6, success_threshold=THRESHOLD),
            scans=[], history=[])
        target = task['target']
        anchor = dict(amplitude=.35, compensation=[0.]*self.sim.n)
        initial = self.scan_data('amplitude', task['initial_grid'], anchor, 256, 0)
        self.observation['scans'].append(initial)
        self.total_shots = 256 * len(task['initial_grid'])
        self.initial_shots = self.total_shots

    @classmethod
    def restore(cls, snapshot, seed=None):
        obj = cls.__new__(cls)
        obj.device = deepcopy(snapshot['device'])
        obj.task = deepcopy(snapshot['task'])
        obj.seed = int(snapshot['seed'] if seed is None else seed)
        obj.sim = Simulator(obj.device, obj.task['target'], obj.task['spectator_states'])
        for key in ('terminal', 'decisions', 'search_actions', 'observation', 'total_shots', 'initial_shots'):
            setattr(obj, key, deepcopy(snapshot[key]))
        return obj

    def snapshot(self):
        return deepcopy({key: getattr(self, key) for key in (
            'device', 'task', 'seed', 'terminal', 'decisions', 'search_actions',
            'observation', 'total_shots', 'initial_shots')})

    def public(self, terminal_only=False):
        obs = deepcopy(self.observation)
        obs['remaining_decisions'] = 6-self.decisions
        obs['remaining_scans'] = 0 if terminal_only else 4-self.search_actions
        obs['allowed_actions'] = ['submit', 'request_review'] if terminal_only else ['scan', 'submit', 'request_review']
        return obs

    def prompt(self, terminal_only=False):
        return [dict(role='system', content=TERMINAL_SYSTEM if terminal_only else SYSTEM),
                dict(role='user', content=dumps(self.public(terminal_only)))]

    def scan_data(self, axis, values, anchor, shots, index):
        points = []
        for j, value in enumerate(values):
            control = deepcopy(anchor)
            if axis == 'amplitude':
                control['amplitude'] = float(value)
            else:
                control['compensation'][int(axis.removeprefix('compensation_q'))] = float(value)
            rng = np.random.default_rng(np.random.SeedSequence([self.seed, 1, index, j]))
            counts = self.sim.measure(control, shots, rng)
            points.append(dict(control=control, counts=counts, shots=shots,
                               **count_summary(counts, self.sim.expected_index, self.sim.n)))
        return dict(scan_id=f'scan-{index:03d}', axis=axis, points=points)

    def validate_control(self, control):
        if not isinstance(control, dict) or set(control) != {'amplitude', 'compensation'}:
            raise ValueError('invalid_control_keys')
        c = control['compensation']
        if (not number(control['amplitude'], .05, .70) or not isinstance(c, list)
                or len(c) != self.sim.n or any(not number(v, -.30, .30) for v in c)
                or c[self.sim.target] != 0):
            raise ValueError('invalid_control_values')

    def validate(self, action, terminal_only=False):
        if self.terminal or self.decisions >= 6:
            raise ValueError('episode_terminated')
        if not isinstance(action, dict):
            raise ValueError('action_not_object')
        kind = action.get('action')
        keys = {'scan': {'action', 'axis', 'values', 'anchor', 'shots_per_point'},
                'submit': {'action', 'control', 'evidence_scan_ids'},
                'request_review': {'action', 'reason_code'}}
        if kind not in keys or set(action) != keys[kind]:
            raise ValueError('invalid_action_keys')
        if kind == 'request_review':
            if action['reason_code'] not in ('insufficient_evidence', 'prerequisite_invalid', 'budget_insufficient', 'model_mismatch'):
                raise ValueError('invalid_review_reason')
            return
        if self.observation['prerequisites']['status'] != 'ready':
            raise ValueError('prerequisite_invalid')
        if kind == 'scan':
            if terminal_only or self.search_actions >= 4:
                raise ValueError('scan_not_allowed')
            axes = ['amplitude']+[f'compensation_q{i}' for i in range(self.sim.n) if i != self.sim.target]
            if action['axis'] not in axes:
                raise ValueError('invalid_axis')
            self.validate_control(action['anchor'])
            lower, upper = (.05, .70) if action['axis'] == 'amplitude' else (-.30, .30)
            values = action['values']
            if (not isinstance(values, list) or not 5 <= len(values) <= 17
                    or any(not number(v, lower, upper) for v in values)
                    or any(b <= a for a, b in zip(values, values[1:]))):
                raise ValueError('invalid_scan_grid')
            shots = action['shots_per_point']
            if type(shots) is not int or shots not in (128, 256, 512):
                raise ValueError('invalid_shots')
            if shots*len(values) > self.observation['constraints']['search_shots_remaining']:
                raise ValueError('search_budget_exceeded')
        else:
            self.validate_control(action['control'])
            ids = action['evidence_scan_ids']
            known = {s['scan_id'] for s in self.observation['scans']}
            if (not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in known for i in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError('invalid_evidence_ids')
            if self.observation['constraints']['verification_shots_remaining'] < VERIFY_SHOTS:
                raise ValueError('verification_budget_exceeded')

    def step(self, text, terminal_only=False):
        if self.terminal:
            raise ValueError('episode_terminated')
        try:
            action = strict_loads(text)
            self.validate(action, terminal_only)
        except (ValueError, TypeError, OverflowError) as exc:
            self.terminal = True
            self.decisions += 1
            return dict(status='invalid_action', error=str(exc), reward=-2., shots=0, accepted=False)
        self.decisions += 1
        kind = action['action']
        outcome = dict(status=kind, shots=0, accepted=False, reward=0.)
        if kind == 'scan':
            self.search_actions += 1
            scan = self.scan_data(action['axis'], action['values'], action['anchor'],
                                  action['shots_per_point'], self.search_actions)
            self.observation['scans'].append(scan)
            shots = len(action['values'])*action['shots_per_point']
            self.observation['constraints']['search_shots_remaining'] -= shots
            outcome.update(shots=shots, reward=-.1*shots/SEARCH_BUDGET)
        elif kind == 'submit':
            rng = np.random.default_rng(np.random.SeedSequence([self.seed, 2, 0]))
            counts = self.sim.measure(action['control'], VERIFY_SHOTS, rng)
            summary = count_summary(counts, self.sim.expected_index, self.sim.n)
            accepted = summary['joint_bounds_one_sided_95'][0] >= THRESHOLD
            outcome.update(shots=VERIFY_SHOTS, counts=counts, accepted=accepted, **summary,
                           reward=(1. if accepted else -.5)+summary['joint_success_rate']-THRESHOLD-.02)
            self.observation['constraints']['verification_shots_remaining'] -= VERIFY_SHOTS
            self.terminal = True
        else:
            outcome.update(reason_code=action['reason_code'], reward=-.1)
            self.terminal = True
        self.total_shots += outcome['shots']
        self.observation['history'].append(dict(action=deepcopy(action), shots=outcome['shots']))
        if self.decisions >= 6 and not self.terminal:
            self.terminal = True
            outcome.update(status='step_limit', reward=-1.)
        return outcome


def best_point(public):
    # Selection uses observed counts only; tie-break towards smaller controls.
    points = [p for scan in public['scans'] for p in scan['points']]
    return max(points, key=lambda p: (p['joint_success_rate'],
                    -sum(abs(c) for c in p['control']['compensation']), -p['control']['amplitude']))


def teacher_action(public):
    """Deterministic observable-only coordinate-search baseline, not an oracle."""
    def review(reason):
        return dict(action='request_review', reason_code=reason)
    if public['prerequisites']['status'] != 'ready':
        return review('prerequisite_invalid')
    if public['constraints']['verification_shots_remaining'] < VERIFY_SHOTS:
        return review('budget_insufficient')
    scans = public['scans']
    point = best_point(public)
    anchor = deepcopy(point['control'])
    initial_values = [p['control']['amplitude'] for p in scans[0]['points']]
    extra = scans[1:]
    axis, values, shots = None, None, 256
    # First fix a truncated initial sweep before optimizing compensation.
    if max(initial_values) < .60 and not extra:
        axis, values = 'amplitude', np.linspace(.12, .64, 13)
    else:
        done = {s['axis'] for s in extra}
        pending = [f'compensation_q{i}' for i in range(public['n_qubits'])
                   if i != public['target'] and f'compensation_q{i}' not in done]
        if pending:
            axis, values = pending[0], np.linspace(-.30, .30, 9)
        elif not extra or extra[-1]['axis'] != 'amplitude' or len(extra[-1]['points']) != 9:
            axis = 'amplitude'
            values = np.linspace(max(.05, anchor['amplitude']-.065), min(.70, anchor['amplitude']+.065), 9)
            shots = 512
    if (axis and public['remaining_scans'] > 0 and public['remaining_decisions'] > 1
            and len(values)*shots <= public['constraints']['search_shots_remaining']):
        return dict(action='scan', axis=axis, values=np.round(values, 7).tolist(),
                    anchor=anchor, shots_per_point=shots)
    # No ground-truth feasibility label: abstention is a policy decision.
    if point['joint_success_rate'] < .89:
        return review('insufficient_evidence')
    return dict(action='submit', control=anchor,
                evidence_scan_ids=[s['scan_id'] for s in scans])


def terminal_reward_batch(completions, case_id, *, cases, rollout_seed, **kwargs):
    """TRL custom reward shape for one terminal action, not full-episode GRPO.

    cases maps case_id to private pre-terminal snapshots. Change rollout_seed on
    each training batch; never mount dev/test cases in the training worker.
    """
    if len(completions) != len(case_id):
        raise ValueError('batch_length_mismatch')
    rewards = []
    for index, (completion, cid) in enumerate(zip(completions, case_id)):
        if (not isinstance(completion, list) or len(completion) != 1
                or not isinstance(completion[0], dict)
                or completion[0].get('role') != 'assistant'
                or not isinstance(completion[0].get('content'), str)):
            rewards.append(-2.)
            continue
        env = CalibrationEnv.restore(cases[cid], seed=int(rollout_seed)+index)
        rewards.append(env.step(completion[0]['content'], terminal_only=True)['reward'])
    return rewards
