"""Lossy projections and stale/mutated prepared prompts must fail closed."""
from copy import deepcopy
from pathlib import Path
import pytest

from traceability_crew.coding.handoff_contract import load_accepted_design, HandoffError
from traceability_crew.coding.contracts import build_tasks
from traceability_crew.coding.prompts import build_prompt, validate_prompt, validate_prompt_set

ROOT=Path(__file__).resolve().parents[2]


@pytest.fixture(scope='module')
def prepared():
    s=load_accepted_design(ROOT/'artifacts/design/20261027_class_alignment_v4_r001')
    ts=build_tasks(s)
    return s,ts,{t['id']:build_prompt(s,t) for t in ts}


def test_every_class_method_and_uc_is_in_required_prompt_inputs(prepared):
    s,ts,packets=prepared
    r=validate_prompt_set(s,ts,packets)
    assert r['status']=='PASS'
    assert r['assigned_classes']==23 and r['assigned_methods']==99 and r['use_cases']==12
    assert r['requirements']==33
    assert all(len(p['text'].encode())<=p['context_policy']['max_prompt_utf8_bytes'] for p in packets.values())


def test_enum_prompt_demands_real_same_named_enum(prepared):
    _,ts,packets=prepared
    p=packets[next(t['id'] for t in ts if 'CL-artifacttype' in t['declares_class_ids'])]
    assert p['payload']['assigned_classes'][0]['kind']=='enum'
    assert p['payload']['assigned_classes'][0]['enum_literals'][0]=='REQUIREMENT_SPEC'


@pytest.mark.parametrize('damage',[
    lambda p:p['payload']['assigned_classes'][0].update(methods=[]),
    lambda p:p['payload']['use_cases'][0].pop('alternate_flows'),
    lambda p:p['payload']['use_cases'][0]['error_contract'][0].update(code='MADE_UP'),
    lambda p:p['payload']['use_cases'][0]['inputs'][0].update(nullable=True),
    lambda p:p['payload']['field_policy'][0].pop('omission_policy'),
    lambda p:p.update(text=p['text']+'\nUnrecorded instruction'),
    lambda p:p['receipts'].pop(),
])
def test_changed_required_input_cannot_be_hidden_by_existing_receipt(prepared,damage):
    import json
    s,ts,packets=prepared
    t=next(t for t in ts if t['id']=='application_service.create_artifact')
    original=packets[t['id']];p=deepcopy(original);damage(p)
    if p['payload']!=original['payload']:
        # Keep text and damaged payload consistent: the source receipt check must catch it.
        marker='ACCEPTED DESIGN INPUT JSON:\n'
        p['text']=original['text'].split(marker,1)[0]+marker+json.dumps(p['payload'],ensure_ascii=False,separators=(',',':'))
    with pytest.raises(HandoffError):validate_prompt(s,t,p)


def test_prepare_only_writes_reviewable_inputs_no_application_or_inference(tmp_path,monkeypatch):
    import socket,sqlite3
    def forbidden(*args,**kwargs):raise AssertionError('Task 3 must not connect to a model/network/database')
    monkeypatch.setattr(socket.socket,'connect',forbidden)
    monkeypatch.setattr(sqlite3,'connect',forbidden)
    from traceability_crew.coding.runner import prepare_inputs
    out=tmp_path/'task3'
    result=prepare_inputs(ROOT/'artifacts/design/20261027_class_alignment_v4_r001',out)
    assert result['status']=='TASK3_INPUTS_PREPARED_NOT_GENERATED'
    assert (out/'inputs/task_contracts.json').exists()
    assert (out/'inputs/prompt_input_manifest.json').exists()
    assert not (out/'application').exists() and not (out/'inference').exists()
    assert not list(out.rglob('*.py'))


def test_preparation_refuses_old_run_or_changed_input_receipt(tmp_path):
    from traceability_crew.coding.runner import prepare_inputs
    out=tmp_path/'legacy';(out/'generation').mkdir(parents=True)
    with pytest.raises(HandoffError):prepare_inputs(ROOT/'artifacts/design/20261027_class_alignment_v4_r001',out)


def test_secondary_mapping_report_cannot_claim_a_different_owner(tmp_path):
    import json
    from traceability_crew.coding.runner import prepare_inputs,verify_prepared_inputs
    source=ROOT/'artifacts/design/20261027_class_alignment_v4_r001';out=tmp_path/'checked'
    prepare_inputs(source,out)
    p=out/'inputs/operation_maps.json';d=json.loads(p.read_text(encoding='utf-8'))
    d['uc_functions']['UC-create-artifact']['class']='Fake'
    p.write_text(json.dumps(d),encoding='utf-8')
    from hashlib import sha256
    manifest=out/'preparation_manifest.json';m=json.loads(manifest.read_text())
    next(x for x in m['files'] if x['path']=='inputs/operation_maps.json')['sha256']=sha256(p.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(m))
    with pytest.raises(HandoffError):verify_prepared_inputs(load_accepted_design(source),out)


def test_owner_method_receives_collaborator_storage_mappings(prepared):
    _,_,packets=prepared
    m=packets['application_service.create_artifact']['payload']['domain_storage_mapping']
    assert m['Artifact']['artifactId']['columns']==['artifact.artifact_id']
    assert m['Version']['$owner_artifact']['columns']==['artifact_version.artifact_id']
    assert m['HardwareArtifact']['$inherited_name']['columns']==['artifact.Name','artifact_hardware.name']
    assert m['TraceabilityApplicationService']['repo']['disposition']=='transient'
    for id_,packet in packets.items():
        if not id_.startswith('application_service.'):continue
        payload=packet['payload']
        columns={t['name']+'.'+c['name'] for t in payload['database_tables'] for c in t['columns']}
        required={col for mapping in payload['domain_storage_mapping'].values() for row in mapping.values() for col in row['columns']}
        assert required<=columns,(id_,required-columns)


@pytest.fixture(scope='module')
def finalized_inputs(tmp_path_factory):
    from traceability_crew.coding.runner import prepare_inputs
    source=ROOT/'artifacts/design/20261027_class_alignment_v4_r001';out=tmp_path_factory.mktemp('finalized')/'inputs'
    prepare_inputs(source,out)
    return load_accepted_design(source),out


@pytest.mark.parametrize('damage',['missing_manifest','empty_manifest','duplicate_row','wrong_status','stale_candidate','unlisted_file','wrong_saved_report'])
def test_finalized_inventory_cannot_hide_missing_or_extra_inputs(finalized_inputs,damage):
    import json
    from traceability_crew.coding.runner import verify_prepared_inputs
    s,out=finalized_inputs;manifest=out/'preparation_manifest.json'
    target=manifest
    if damage=='stale_candidate':target=out/'generation/v3_candidate.json'
    elif damage=='unlisted_file':target=out/'unlisted.json'
    elif damage=='wrong_saved_report':target=out/'input_verification.json'
    original=target.read_bytes() if target.exists() else None
    try:
        if damage=='missing_manifest':target.unlink()
        elif damage=='empty_manifest':target.write_text('{"files":[],"status":"INPUTS_ONLY_NO_GENERATION"}')
        elif damage=='duplicate_row':
            d=json.loads(original);d['files'].append(d['files'][0]);target.write_text(json.dumps(d))
        elif damage=='wrong_status':
            d=json.loads(original);d['status']='GENERATED';target.write_text(json.dumps(d))
        elif damage=='wrong_saved_report':
            from hashlib import sha256
            target.write_text('{"status":"MADE_UP"}')
            m=json.loads(manifest.read_text());old_manifest=manifest.read_bytes()
            next(x for x in m['files'] if x['path']=='input_verification.json')['sha256']=sha256(target.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(m))
        else:
            target.parent.mkdir(exist_ok=True);target.write_text('{}')
        with pytest.raises(HandoffError):verify_prepared_inputs(s,out)
    finally:
        if original is None:
            target.unlink()
            if damage=='stale_candidate':target.parent.rmdir()
        else:target.write_bytes(original)
        if damage=='wrong_saved_report':manifest.write_bytes(old_manifest)
