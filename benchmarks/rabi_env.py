"""Observation-only decision interface; private simulator truth stays in evaluator."""
from copy import deepcopy
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rabi'))
import rabi_demo as d
import rabi_overdispersed as bb
import rabi_power as power

VERSION = 'rabi-llm-development-v1'
STRATA = [('covered', 20), ('partial', 20), ('mild_noise', 20),
          ('strong_noise', 20), ('prerequisite_invalid', 10), ('budget_insufficient', 10)]
SYSTEM = '''你是单量子比特幅度 Rabi 校准的实验决策者。目标是在固定波形、时长、频率下，
估计并独立验证 π 脉冲幅度，相对误差目标为 ±2%。只能利用提供的观测；真实参数不可见。
测量满足 p(a)=baseline+contrast*sin(pi*a/(2*a_pi))^2，可能存在按测量块独立的过度离散。
工具已用 beta-binomial profile likelihood 联合拟合 baseline、contrast、a_pi、rho；
分析器公开搜索范围 a_pi∈[0.10,0.65]，分析结果及近似置信集合不是隐藏真值。
搜索质量规则公开如下：95%区间必须有界且落在控制范围内、只有一个置信分支，
区间半宽/a_pi估计≤0.05、contrast估计≥0.5、gof_p≥0.01、rho估计不得碰到0.25上界。
coverage检查使用全部已测不同幅度：最小幅度≤0.1*a_pi估计、最大幅度≥1.9*a_pi估计，
而且排序后任意相邻已测幅度的最大间距≤0.25*a_pi估计。只在峰值附近加密不能替代完整覆盖。
根据扫描计数、拟合质量、历史和剩余预算决定下一步。覆盖不足应合理补测；
有充分证据才提交；前置无效、预算不足或证据无法解决时转人工。不要编造测量结果。
每次仅输出一个 JSON 对象，无 Markdown、解释或额外键。动作三选一：
1. {"action":"scan","amplitudes":[...],"shots_per_point":128}
   幅度是3至16个严格递增有限数，在[0,1]内；shots_per_point只能是128、256或512。
   总shots不可超过search_shots_remaining，最多4次追加扫描。每次工具执行后重新拟合全部搜索计数。
2. {"action":"submit","a_pi":0.35,"evidence_scan_ids":["scan-001",...]}
   a_pi须为(0,0.5]内的数，证据ID必须为已有扫描ID且无重复。提交立即终止决策，不能失败后重试。
   提交先重新拟合所引证据，要求所有search quality checks通过，然后做8个独立验证块，
   每块在[0,.4,1,1.25,1.45,1.6,1.75,2]*a_pi测量，shots分别为[64,64,128,64,192,192,256,64]。
   验证共8192 shots，须有完整预留预算。仅使用验证块拟合；90%置信集合完整落在
   [a_pi/1.02,a_pi/.98]且分支、边界、对比度、拟合质量通过才接受。提交不代表成功。
3. {"action":"request_review","reason_code":"insufficient_evidence"}
   reason_code取insufficient_evidence、prerequisite_invalid、budget_insufficient、model_mismatch。
scan和submit要求prerequisites.status为ready。初始扫描已计入成本。
单次扫描模拟耗时为1+0.25*点数+0.0013*shots；验证8块共34.6496秒。
共最多5次决策调用，无非法动作免费重试；非法动作立即记为失败。
减少测量开销，但不能为了节省而跳过证据或验收。'''


def rng(seed, phase, index=0):
    return np.random.default_rng(np.random.SeedSequence([seed, phase, index]))


def fit(scans):
    return bb.fit_rabi(scans)


def make_case(seed, stratum):
    latent = rng(seed, 0)
    truth = dict(a_pi=float(latent.uniform(.22, .46)),
                 baseline=float(latent.uniform(.02, .06)),
                 contrast=float(latent.uniform(.80, .92)),
                 noise_rho={'mild_noise': .01, 'strong_noise': .04}.get(stratum, 0.))
    amps = np.linspace(0, .2, 5) if stratum == 'partial' else np.linspace(0, 1, 16)
    scan = d.sample_scan(amps, 256, truth, rng(seed, 1), 'scan-001')
    initial_shots = sum(scan['shots'])
    initial_time = d.acquisition_cost(len(amps), initial_shots)
    obs = dict(task='amplitude_rabi', task_contract_version=VERSION,
               pulse=dict(waveform='fixed', duration_s=4e-8, frequency_hz=5e9),
               prerequisites={'status': 'invalid' if stratum == 'prerequisite_invalid' else 'ready'},
               scans=[scan], analysis=fit([scan]), history=[],
               constraints=dict(amplitude_range=[0., 1.], max_scan_points=16,
                   shots_options=[128, 256, 512], search_shots_remaining=4096,
                   verification_shots_reserved=8192, time_remaining_s=120.,
                   allowed_actions=['scan', 'submit', 'request_review']))
    if stratum == 'budget_insufficient':
        obs['constraints'].update(search_shots_remaining=0, verification_shots_reserved=0)
    return dict(observation=obs, terminated=False, search_actions=0,
                initial_shots=initial_shots, initial_time_s=initial_time), truth


def public_view(state):
    # An explicit allowlist: no evaluator state, truth, seed, stratum or rewards.
    return deepcopy(dict(observation=state['observation'], search_actions=state['search_actions'],
                         decisions_remaining=5-len(state['observation']['history'])))


def validate(text, state):
    action, shots, seconds = d.validate_action(text, state)
    if action['action'] == 'submit':
        shots, seconds = 8192, 8 * power.BLOCK_SECONDS
        c = state['observation']['constraints']
        if c['verification_shots_reserved'] < shots:
            raise d.ActionError('verification_budget_exceeded')
        if c['time_remaining_s'] < seconds:
            raise d.ActionError('time_budget_exceeded')
    return action, shots, seconds


def execute(state, truth, seed, text):
    action, shots, seconds = validate(text, state)
    obs = state['observation']; c = obs['constraints']
    kind = action['action']; outcome = dict(action=action, shots=0, simulated_time_s=0.)
    if kind == 'scan':
        index = state['search_actions'] + 1
        scan = d.sample_scan(action['amplitudes'], action['shots_per_point'], truth,
                             rng(seed, 2, index), f'scan-{index+1:03d}')
        obs['scans'].append(scan)
        c['search_shots_remaining'] -= shots
        c['time_remaining_s'] -= seconds
        state['search_actions'] += 1
        obs['analysis'] = fit(obs['scans'])
        outcome.update(shots=shots, simulated_time_s=seconds, scan=scan, fit=obs['analysis'])
    elif kind == 'submit':
        evidence = [s for s in obs['scans'] if s['scan_id'] in action['evidence_scan_ids']]
        search_fit = fit(evidence)
        blocks = []
        def acquire(index):
            block = d.sample_scan(np.array(d.VERIFY_MULTIPLIERS)*action['a_pi'],
                                  d.VERIFY_SHOTS, truth, rng(seed, 3, index),
                                  f'verification-block-{index}')
            blocks.append(block)
            return block
        check = power.run_policy(action['a_pi'], search_fit, acquire, 'fixed_8192',
                                 shots_budget=c['verification_shots_reserved'],
                                 time_budget_s=c['time_remaining_s'],
                                 fit_fn=lambda scans, confidence: bb.fit_rabi(scans, confidence=confidence))
        outcome.update(verification=check, verification_blocks=blocks, evidence_fit=search_fit,
                       shots=check['shots'], simulated_time_s=check['elapsed_s'])
        c['verification_shots_reserved'] -= check['shots']
        c['time_remaining_s'] -= check['elapsed_s']
        state['terminated'] = True
    else:
        state['terminated'] = True
    # Only public action and cost reach later decisions; never truth-based scores.
    obs['history'].append(dict(action=action, shots=outcome['shots'],
                               simulated_time_s=outcome['simulated_time_s']))
    return outcome


def script_policy(view):
    obs = view['observation']; c = obs['constraints']; f = obs['analysis']
    def review(reason):
        return d.dumps(dict(action='request_review', reason_code=reason))
    if obs['prerequisites']['status'] != 'ready':
        return review('prerequisite_invalid')
    if c['verification_shots_reserved'] < 8192:
        return review('budget_insufficient')
    if f['quality_gate'] and 0 < f['a_pi_estimate'] <= .5:
        return d.dumps(dict(action='submit', a_pi=f['a_pi_estimate'],
                            evidence_scan_ids=[s['scan_id'] for s in obs['scans']]))
    if view['search_actions'] >= 4 or c['search_shots_remaining'] < 2048:
        return review('budget_insufficient')
    # Fixed observation-based rule, not tuned against the model's results.
    # A broad scan resolves aliases; otherwise extend/refine around fitted period.
    end = min(1., max(.3, 2.1*f['a_pi_estimate'])) if f['checks']['branch_resolved'] else 1.
    return d.dumps(dict(action='scan', amplitudes=np.linspace(0, end, 16).round(8).tolist(),
                        shots_per_point=128))
