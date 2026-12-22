"""Observable-only fixed-budget and sequential verification controllers.

The acquire callback supplies one fresh 1024-shot block. No truth, noise level,
future samples, or model outputs are inputs to the stopping/acceptance rules.
"""
from copy import deepcopy
import numpy as np
from . import rabi_demo as d

VERSION = 'rabi-verification-power-v1'
BLOCK_SHOTS = 1024
BLOCK_SECONDS = d.acquisition_cost(8, BLOCK_SHOTS)
LOOK_BLOCKS = (1, 2, 4, 8)
LOOK_ALPHA = (.005, .010, .015, .020)  # per-boundary, union bound sum .05
POLICIES = ('fixed_1024', 'fixed_2048', 'fixed_4096', 'fixed_8192', 'adaptive_8192')


def check_block(candidate, scan, index):
    a, n, _ = d.collect_counts([scan])
    expected = np.array(d.VERIFY_MULTIPLIERS)*candidate
    if (scan['scan_id'] != f'verification-block-{index}' or len(a) != 8
            or not np.allclose(a, expected, rtol=0, atol=1e-12)
            or not np.array_equal(n, d.VERIFY_SHOTS)):
        raise ValueError('Invalid verification block ID, points, mask or shots')


def decide(candidate, fit):
    """Interpret a pre-specified confidence set; no hidden-truth fallback."""
    band = [candidate/(1+d.PI_TOLERANCE), candidate/(1-d.PI_TOLERANCE)]
    intervals = fit.get('confidence_components', [])
    checks = fit.get('checks', {})
    contained = bool(intervals and all(band[0] <= lo <= hi <= band[1] for lo,hi in intervals))
    quality = all(checks.get(k, False) for k in ('ci_bounded','branch_resolved','contrast','gof'))
    disjoint = bool(intervals and all(hi < band[0] or lo > band[1] for lo,hi in intervals))
    if quality and contained:
        status = 'accepted'
    elif not checks.get('gof', False) or not checks.get('contrast', False):
        status = 'rejected_model_quality'
    elif disjoint:
        status = 'rejected_outside_tolerance'
    else:
        status = 'continue'
    return status, band


def run_policy(candidate, search_fit, acquire, policy, *, shots_budget=8192,
               time_budget_s=60.0, fit_fn=None):
    """Run one counterfactual verification policy and meter ONLY acquired blocks.

    fit_fn is an optional dependency for testing/caching; it sees only collected
    blocks and the specified confidence level. Default fits use independent
    validation counts only. Reserve the full planned maximum before acquisition.
    """
    if policy not in POLICIES:
        raise ValueError('Unknown policy')
    if not d.finite_number(candidate) or not 0 < candidate <= .5:
        raise ValueError('Candidate or verification points outside [0,1]')
    if type(shots_budget) is not int or shots_budget < 0 or not d.finite_number(time_budget_s) or time_budget_s < 0:
        raise ValueError('Invalid measurement budget')
    adaptive = policy.startswith('adaptive')
    maximum = 8 if adaptive else int(policy.split('_')[1])//BLOCK_SHOTS
    result = {'policy':policy,'verification_version':VERSION,'accepted':False,
              'shots':0,'elapsed_s':0.0,'blocks_acquired':0,'history':[]}
    if not search_fit['quality_gate']:
        return dict(result, status='rejected_search_quality')
    if shots_budget < maximum*BLOCK_SHOTS or time_budget_s+1e-12 < maximum*BLOCK_SECONDS:
        return dict(result, status='rejected_budget')
    scans=[]
    fit_fn = fit_fn or (lambda scans, confidence:d.fit_rabi(scans,confidence=confidence))
    for index in range(1,maximum+1):
        scan = acquire(index)
        check_block(candidate, scan, index)
        scans.append(deepcopy(scan))
        result.update(shots=index*BLOCK_SHOTS, elapsed_s=index*BLOCK_SECONDS, blocks_acquired=index)
        if (adaptive and index in LOOK_BLOCKS) or (not adaptive and index == maximum):
            alpha = LOOK_ALPHA[LOOK_BLOCKS.index(index)] if adaptive else .05
            fit = fit_fn(scans, 1-2*alpha)
            status, band = decide(candidate, fit)
            result['history'].append({'blocks':index,'alpha_per_boundary':alpha,
                'confidence':1-2*alpha,'candidate_band':band,
                'estimate':fit['a_pi_estimate'],'intervals':fit.get('confidence_components',[]),
                'gof_p':fit.get('gof_p'),'checks':fit.get('checks',{}),'decision':status})
            if status != 'continue':
                result.update(accepted=status=='accepted',status=status)
                return result
    return dict(result, status='rejected_insufficient_evidence')
