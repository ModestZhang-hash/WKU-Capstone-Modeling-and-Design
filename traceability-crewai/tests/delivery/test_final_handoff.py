"""Final local publication preserves independent accepted versions and authority."""
import json
from hashlib import sha256
import pytest
from traceability_crew.handoff_release import verify_component, require_authority, choose_samples, junit_matches, new_output, business_projection, TASK5_SHA


def test_component_manifest_and_bytes_are_both_pinned(tmp_path):
    payload=tmp_path/'source.py';payload.write_text('class Item: pass\n')
    manifest=tmp_path/'file_manifest.json';manifest.write_text(json.dumps({'files':[{'path':'source.py','sha256':sha256(payload.read_bytes()).hexdigest()}]}))
    pin=sha256(manifest.read_bytes()).hexdigest()
    assert verify_component(tmp_path,'file_manifest.json',pin)['status']=='PASS'
    payload.write_text('class Different: pass\n')
    assert verify_component(tmp_path,'file_manifest.json',pin)['status']=='FAIL'
    manifest.write_text(json.dumps({'files':[{'path':'source.py','sha256':sha256(payload.read_bytes()).hexdigest()}]}))
    assert verify_component(tmp_path,'file_manifest.json',pin)['status']=='FAIL'


@pytest.mark.parametrize('path',['../outside','file_manifest.json'])
def test_component_rejects_escaping_or_self_inventoried_entries(tmp_path,path):
    manifest=tmp_path/'file_manifest.json';manifest.write_text(json.dumps({'files':[{'path':path,'sha256':'x'}]}))
    assert verify_component(tmp_path,'file_manifest.json',sha256(manifest.read_bytes()).hexdigest())['status']=='FAIL'


def test_task5_acceptance_is_not_itself_task6_authority():
    with pytest.raises(ValueError):require_authority({'task':5,'authorized':True,'accepted_task5_manifest_sha256':TASK5_SHA})
    with pytest.raises(ValueError):require_authority({'task':6,'authorized':True,'accepted_task5_manifest_sha256':'wrong'})
    assert require_authority({'task':6,'authorized':True,'accepted_task5_manifest_sha256':TASK5_SHA,'database_execution_authorized':False,'model_generation_authorized':False})


def test_sample_selection_has_three_required_and_three_reproducible_other_use_cases():
    ids=['UC-create-artifact','UC-create-stakeholder','UC-modify-trace-evidence']+['UC-other-'+str(i) for i in range(9)]
    first=choose_samples(ids,'owner-authority-hash')
    assert first==choose_samples(ids,'owner-authority-hash')
    assert first['required']==ids[:3] and len(first['random'])==3
    assert len(set(first['required']+first['random']))==6


@pytest.mark.parametrize('body,ids,expected',[
    ('<testcase classname="tests.coding.test_one" name="test_ok"/>',['tests/coding/test_one.py::test_ok'],True),
    ('<testcase classname="tests.coding.test_one" name="test_ok"><skipped/></testcase>',['tests/coding/test_one.py::test_ok'],False),
    ('<testcase classname="tests.coding.test_one" name="test_ok"/>',['tests/coding/test_one.py::test_other'],False),
    ('<testcase classname="tests.coding.test_one" name="test_ok"/><testcase classname="tests.coding.test_one" name="test_ok"/>',['tests/coding/test_one.py::test_ok'],False)])
def test_junit_inventory_requires_same_unique_and_passing_tests(tmp_path,body,ids,expected):
    path=tmp_path/'tests.xml';path.write_text('<testsuites><testsuite>'+body+'</testsuite></testsuites>')
    assert junit_matches(path,ids)==expected


def test_release_destination_cannot_overwrite_or_escape_publication_root(tmp_path):
    parent=tmp_path/'delivery';parent.mkdir();existing=parent/'accepted';existing.mkdir()
    with pytest.raises(ValueError):new_output(existing,parent)
    with pytest.raises(ValueError):new_output(tmp_path/'outside',parent)
    assert new_output(parent/'new',parent)==(parent/'new').resolve()


def test_contract_comparison_preserves_required_assertions_but_not_incidental_call_order():
    from copy import deepcopy
    first={'counts':{},'bindings':{},'requirements':[],'classes':[],'tables':[],'field_contracts':[],
        'methods':[{'design_method_id':'CL-stakeholder.setName','test_ids':['valid','invalid-other-field']}],
        'use_cases':[{'main_flow_test_ids':['required-main'],'collaborators':[{'method_id':'CL-stakeholder.setName','test_ids':['valid','invalid-other-field']}]}]}
    second=deepcopy(first);second['methods'][0]['test_ids']=['valid'];second['use_cases'][0]['collaborators'][0]['test_ids']=['valid']
    assert business_projection(first)==business_projection(second)
    second['use_cases'][0]['main_flow_test_ids']=[]
    assert business_projection(first)!=business_projection(second)


def test_deep_windows_copy_and_inventory_preserve_original_component_bytes(tmp_path):
    from traceability_crew.handoff_release import copy_tree,fs_path,packet_inventory
    source=tmp_path/'src';nested=source/('a'*85);fs_path(nested).mkdir(parents=True)
    fs_path(nested/'data.txt').write_bytes(b'original deep payload')
    manifest=source/'file_manifest.json'
    manifest.write_text(json.dumps({'files':[{'path':'a'*85+'/data.txt','sha256':sha256(b'original deep payload').hexdigest()}]}))
    pin=sha256(manifest.read_bytes()).hexdigest();target=tmp_path/('b'*85)/'copied'
    copy_tree(source,target)
    assert verify_component(target,'file_manifest.json',pin)['status']=='PASS'
    assert fs_path(target/('a'*85)/'data.txt').read_bytes()==b'original deep payload'
    inventory=packet_inventory(target)
    assert {row['path'] for row in inventory}=={'file_manifest.json','a'*85+'/data.txt'}


def test_lineage_reads_actual_v3_names_without_rewriting_historical_schema():
    from traceability_crew.handoff_release import lineage,ROOT
    current=json.loads((ROOT/'artifacts/design/20261027_class_alignment_v4_r001/design_handoff.json').read_text(encoding='utf-8'))
    result=lineage(current)
    assert result['original']=={'requirements':33,'use_cases':12,'tables':19,'classes':17,'methods':57}
    assert result['final']=={'classes':23,'methods':99}
    assert all(result['preserved_inventory'].values())
    assert {row['class'] for row in result['classes'] if row['new_class']}=={'GenericArtifact','TraceabilityApplicationService','DomainError','Repository','SQLServerConfig','SQLServerRepository'}


def test_review_gate_requires_exactly_six_distinct_sample_results(tmp_path):
    from traceability_crew.handoff_release import verify_review
    selection={'required':['one','two','three'],'random':['four','five','six']}
    (tmp_path/'sample_selection.json').write_text(json.dumps(selection))
    review={'reviewer_role':'fresh_context_read_only','status':'PASS','unresolved_important':0,'samples':[{'use_case_id':id_,'status':'PASS'} for id_ in selection['required']+selection['random']]}
    path=tmp_path/'independent_review.json';path.write_text(json.dumps(review))
    assert verify_review(tmp_path)['status']=='PASS'
    review['samples'].append(dict(review['samples'][0]));path.write_text(json.dumps(review))
    with pytest.raises(ValueError):verify_review(tmp_path)


def test_publication_authority_preserves_original_crlf_bytes(tmp_path):
    from traceability_crew.handoff_release import copy_authority
    source=tmp_path/'authorization.json';source.write_bytes(b'{\r\n  "task": 6\r\n}\r\n')
    target=tmp_path/'published.json';copy_authority(target,source)
    assert target.read_bytes()==source.read_bytes()
