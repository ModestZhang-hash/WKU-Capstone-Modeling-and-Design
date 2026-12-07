"""Cross-deliverable acceptance rejects drift independently of ID counts."""
import ast
from copy import deepcopy
import pytest
from traceability_crew.coding.v4_alignment import load_alignment_inputs, structural_audit, validate_execution_evidence


@pytest.fixture(scope='module')
def inputs():return load_alignment_inputs()


def test_accepted_cross_deliverable_structure_and_schema_align(inputs):
    result=structural_audit(inputs.design,inputs.sources,inputs.schema,inputs.sql)
    assert result['status']=='PASS' and result['issues']==[]
    assert result['counts']=={'classes':23,'methods':99,'tables':19,'logical_columns':62,'use_cases':12,'requirements':33}


def test_missing_method_cannot_hide_behind_matching_class_count(inputs):
    sources=inputs.sources;module='traceability_app/domain/trace_evidence.py';tree=ast.parse(sources[module])
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TraceEvidence')
    cls.body=[n for n in cls.body if not (isinstance(n,ast.FunctionDef) and n.name=='applyEdit')]
    sources[module]=ast.unparse(tree)
    result=structural_audit(inputs.design,sources,inputs.schema,inputs.sql)
    assert result['status']=='FAIL' and any(x['code']=='CODE_API_MISMATCH' for x in result['issues'])


def test_nonexistent_owner_is_a_semantic_error_not_just_a_hash_change(inputs):
    design=inputs.design;design['use_cases'][0]['owner_class_id']='CL-missing'
    result=structural_audit(design,inputs.sources,inputs.schema,inputs.sql)
    assert result['status']=='FAIL' and any(x['code']=='UC_OWNER_MISMATCH' for x in result['issues'])


def test_error_code_drift_is_observed_by_calling_the_candidate(inputs):
    sources=inputs.sources;module='traceability_app/application_service.py'
    sources[module]=sources[module].replace("'MISSING_INPUT'","'INVALID_INPUT'")
    result=structural_audit(inputs.design,sources,inputs.schema,inputs.sql)
    assert result['status']=='FAIL' and any(x['code']=='ERROR_CONTRACT_MISMATCH' for x in result['issues'])


def test_replaced_sql_or_changed_runtime_constraint_blocks_alignment(inputs):
    result=structural_audit(inputs.design,inputs.sources,inputs.schema,inputs.sql+b'\n-- replacement\n')
    assert any(x['code']=='SQL_BINDING_MISMATCH' for x in result['issues'])
    schema=inputs.schema;schema['tables']['stakeholder']['columns'][1]['nullable']=True
    result=structural_audit(inputs.design,inputs.sources,schema,inputs.sql)
    assert any(x['code']=='SCHEMA_CONTRACT_MISMATCH' for x in result['issues'])


def test_count_only_or_stale_test_evidence_cannot_claim_behavior_pass(inputs):
    report=validate_execution_evidence(inputs,{'exit_code':0,'passed':999})
    assert report['status']=='FAIL' and report['issues']


def test_changed_test_source_is_explicitly_rejected(inputs):
    report=validate_execution_evidence(inputs,{'test_sources_changed_during_execution':['tests/edited.py']})
    assert any(i['code']=='TEST_SOURCE_CHANGED_DURING_EXECUTION' for i in report['issues'])


def test_evidence_timestamp_obligation_requires_exact_service_scenarios(inputs):
    from traceability_crew.coding.alignment_matrix import build_traceability
    report=build_traceability(inputs,{})
    assert any(i['code']=='DESIGN_TIMESTAMP_SCENARIO_MISSING' for i in report['issues'])


def test_fabricated_passing_test_name_cannot_certify_all_methods(inputs):
    from hashlib import sha256
    from pathlib import Path
    testfile='tests/coding/test_design_code_alignment.py'
    node=testfile+'::test_this_definition_does_not_exist'
    sources=inputs.sources
    evidence={'bindings':inputs.bindings,'product_source_sha256':{n:sha256(s.encode()).hexdigest() for n,s in sources.items()},'run_exit_code':0,
        'collected_nodeids':[node],'collection_failures':[],
        'executed_tests':{node:{'setup':'passed','call':'passed','teardown':'passed'}},
        'test_source_sha256':{testfile:sha256((Path(__file__).resolve().parents[2]/testfile).read_bytes()).hexdigest()},
        'test_definitions':{node:{'definition_file':testfile,'collector_file':testfile,'function_name':'test_this_definition_does_not_exist','first_line':1}},
        'method_calls':{c['name']+'.'+m['name']:{'source_file':c['planned_module'],'source_sha256':sha256(sources[c['planned_module']].encode()).hexdigest(),'test_ids':[node]} for c in inputs.design['classes'] if c['kind']!='protocol' for m in c['methods']}}
    report=validate_execution_evidence(inputs,evidence)
    assert report['status']=='FAIL' and any(i['code']=='EXECUTED_TEST_IDENTITY_MISMATCH' for i in report['issues'])


def test_old_design_hash_cannot_be_used_with_the_new_code():
    from traceability_crew.coding.handoff_contract import ROOT,HandoffError
    with pytest.raises(HandoffError):load_alignment_inputs(design_root=ROOT/'artifacts/design/20261019_coding_readiness_v3_r001')


def test_removed_prompt_field_fails_after_file_hashes_are_updated(inputs,tmp_path):
    from hashlib import sha256
    import json,shutil
    from traceability_crew.coding.v4_alignment import CODE_ROOT,audit_prepared_inputs
    out=tmp_path/'core';shutil.copytree(CODE_ROOT/'inputs/accepted_task3_core',out)
    id_='application_service.create_artifact';payload=out/'inputs/task_payloads'/f'{id_}.json';prompt=out/'prompts'/f'{id_}.prompt.txt'
    data=json.loads(payload.read_text(encoding='utf-8'));data['use_cases'][0]['inputs'][0].pop('required')
    payload.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    marker='ACCEPTED DESIGN INPUT JSON:\n';prefix=prompt.read_text(encoding='utf-8').split(marker,1)[0]
    prompt.write_text(prefix+marker+json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    manifest=out/'preparation_manifest.json';m=json.loads(manifest.read_text())
    for row in m['files']:
        if row['path'] in {payload.relative_to(out).as_posix(),prompt.relative_to(out).as_posix()}:row['sha256']=sha256((out/row['path']).read_bytes()).hexdigest()
    manifest.write_text(json.dumps(m))
    result=audit_prepared_inputs(inputs,out)
    assert result['status']=='FAIL' and result['issues'][0]['code']=='PROMPT_INPUT_MISMATCH'


def test_inverse_edge_or_source_line_tampering_cannot_pass_graph_validation(inputs):
    from traceability_crew.coding.alignment_matrix import build_traceability
    from traceability_crew.coding.alignment_graph import validate_traceability_graph
    # This is a graph fixture only: empty execution evidence is deliberately not
    # accepted as a behavioral run. The negative must name its graph violation.
    matrix=build_traceability(inputs,{})
    key=next(k for k,v in matrix['inverse']['code_method_to_requirements'].items() if v)
    matrix['inverse']['code_method_to_requirements'][key]=[]
    result=validate_traceability_graph(inputs,matrix)
    assert any(x['code']=='GRAPH_INVERSE_MISMATCH' for x in result['issues'])
    matrix['methods'][0]['code']['line']+=1
    result=validate_traceability_graph(inputs,matrix)
    assert any(x['code']=='GRAPH_CODE_LOCATION_MISMATCH' for x in result['issues'])
