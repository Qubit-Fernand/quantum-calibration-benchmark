"""Boundary tests: private truth, independent validation, budgets, paired noise."""
from copy import deepcopy
import json
import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rabi_env as e


@pytest.fixture(scope='module')
def case():
    return e.make_case(810000, 'covered')


def test_private_fields_never_in_public_view(case):
    state, truth = deepcopy(case)
    state.update(truth=truth, seed=810000, reward=1., stratum='covered')
    view=e.public_view(state)
    assert set(view)=={'observation','search_actions','decisions_remaining'}
    assert not any(k in json.dumps(view) for k in ('"truth"','"seed"','"reward"','"stratum"'))
    view['observation']['scans'][0]['excited_counts'][0]=-1
    assert state['observation']['scans'][0]['excited_counts'][0]>=0


def test_full_validation_budget_required(case):
    state,truth=deepcopy(case)
    state['observation']['constraints']['verification_shots_reserved']=1024
    text=e.d.dumps({'action':'submit','a_pi':.35,'evidence_scan_ids':['scan-001']})
    with pytest.raises(e.d.ActionError,match='verification_budget_exceeded'):
        e.validate(text,state)


def test_invalid_prerequisite_blocks_acquisition(case):
    state,truth=deepcopy(case)
    state['observation']['prerequisites']['status']='invalid'
    with pytest.raises(e.d.ActionError,match='prerequisites_not_ready'):
        e.validate(e.d.dumps({'action':'scan','amplitudes':[0,.5,1],'shots_per_point':128}),state)


def test_paired_scan_noise_and_budget(case):
    state,truth=case
    a,b=deepcopy(state),deepcopy(state)
    text=e.d.dumps({'action':'scan','amplitudes':np.linspace(0,1,16).tolist(),'shots_per_point':128})
    ra=e.execute(a,truth,810000,text); rb=e.execute(b,truth,810000,text)
    assert ra==rb
    assert a['observation']['constraints']['search_shots_remaining']==2048
    assert a['search_actions']==1 and len(a['observation']['history'])==1
    assert set(a['observation']['history'][0])=={'action','shots','simulated_time_s'}


def test_validation_uses_only_fresh_blocks(case,monkeypatch):
    state,truth=deepcopy(case)
    observed=[]
    original=e.bb.fit_rabi
    def tracking(scans,*args,**kwargs):
        observed.append([s['scan_id'] for s in scans])
        return original(scans,*args,**kwargs)
    monkeypatch.setattr(e.bb,'fit_rabi',tracking)
    result=e.execute(state,truth,810000,e.script_policy(e.public_view(state)))
    assert result['action']['action']=='submit'
    assert result['shots']==8192
    assert observed[0]==['scan-001']
    assert observed[1]==[f'verification-block-{i}' for i in range(1,9)]
    assert state['terminated']
    assert state['observation']['constraints']['verification_shots_reserved']==0


def test_failed_search_gate_skips_verification(case):
    state,truth=deepcopy(case)
    state['observation']['scans'][0]['amplitudes']=[x*.2 for x in state['observation']['scans'][0]['amplitudes']]
    result=e.execute(state,truth,810000,e.d.dumps({'action':'submit','a_pi':.35,'evidence_scan_ids':['scan-001']}))
    assert not result['verification']['accepted']
    assert result['shots']==0 and not result['verification_blocks']


def test_bad_json_not_repaired(case):
    state,_=case
    for text in ['```json\n{"action":"request_review","reason_code":"insufficient_evidence"}\n```',
                 '{"action":"submit","action":"scan"}']:
        with pytest.raises(e.d.ActionError): e.validate(text,state)
