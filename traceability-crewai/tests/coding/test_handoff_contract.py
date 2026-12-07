"""Accepted v4 binding and task coverage; no model or business code generation."""
from copy import deepcopy
import json
from pathlib import Path
import shutil

import pytest

from traceability_crew.coding.handoff_contract import load_accepted_design, normalized_catalog, HandoffError
from traceability_crew.coding.contracts import build_tasks, validate_tasks

ROOT=Path(__file__).resolve().parents[2]
DESIGN=ROOT/'artifacts/design/20261027_class_alignment_v4_r001'


@pytest.fixture(scope='module')
def snapshot(): return load_accepted_design(DESIGN)


def test_verified_v4_has_class_owned_operations_and_real_enum_types(snapshot):
    c=normalized_catalog(snapshot)
    assert len(c['classes'])==23 and len(c['methods'])==99
    assert len(c['uc_functions'])==12 and len(c['service_map'])==11
    assert c['uc_functions']['UC-create-artifact']=={
        'module':'traceability_app/application_service.py','class':'TraceabilityApplicationService','method':'create_artifact'}
    assert c['uc_functions']['UC-categorize-artifact']==c['uc_functions']['UC-create-artifact']
    assert {c['classes'][x]['kind'] for x in ('CL-artifacttype','CL-tracelinkkind','CL-tracestatus')}=={'enum'}


def test_all_declared_methods_assigned_once_and_each_class_defined_once(snapshot):
    tasks=build_tasks(snapshot)
    validate_tasks(snapshot,tasks)
    method_keys=[(m['class_id'],m['method_name']) for t in tasks for m in t['assigned_methods']]
    assert len(method_keys)==len(set(method_keys))==99
    classes=[c for t in tasks for c in t['declares_class_ids']]
    assert len(classes)==len(set(classes))==23
    assert len({t['module'] for t in tasks})==21
    assert len(tasks)==32
    assert all(t['output_stage']=='TASK4_PENDING_AUTHORIZATION' for t in tasks)


@pytest.mark.parametrize('mutation',[
    lambda ts:ts.pop(),
    lambda ts:ts[0].update(module='traceability_app/hanging.py'),
    lambda ts:next(t for t in ts if t['assigned_methods'])['assigned_methods'][0].update(method_name='invented'),
    lambda ts:ts[0].update(declares_class_ids=[]),
    lambda ts:ts[0].update(id='../escape'),
    lambda ts:ts[0].update(kind='class_method'),
    lambda ts:ts[0]['assembly'].update(class_owners=['Fake']),
    lambda ts:next(t for t in ts if t['id']=='application_service.create_artifact').update(requirement_ids=[]),
])
def test_missing_or_relabelled_task_fails_before_model(snapshot,mutation):
    tasks=deepcopy(build_tasks(snapshot));mutation(tasks)
    with pytest.raises(HandoffError):validate_tasks(snapshot,tasks)


def test_changed_handoff_is_rejected_even_if_json_is_valid(tmp_path):
    dest=tmp_path/DESIGN.name;dest.mkdir()
    x=json.loads((DESIGN/'design_handoff.json').read_text(encoding='utf-8'))
    x['classes'][0]['name']='Fake'
    (dest/'design_handoff.json').write_text(json.dumps(x))
    with pytest.raises(HandoffError,match='hash'):load_accepted_design(dest)


def test_v3_cannot_supply_v4_generation_inputs():
    with pytest.raises(HandoffError):load_accepted_design(ROOT/'artifacts/design/20261019_coding_readiness_v3_r001')


def test_snapshot_does_not_expose_mutable_authoritative_state(snapshot):
    d=snapshot.handoff;d['classes'].clear()
    assert len(snapshot.handoff['classes'])==23


def test_task4_generation_entry_is_blocked_before_any_output(tmp_path):
    from traceability_crew.coding.runner import generate
    with pytest.raises(HandoffError,match='Task 4'):generate(DESIGN,tmp_path/'forbidden')
    assert not (tmp_path/'forbidden').exists()
