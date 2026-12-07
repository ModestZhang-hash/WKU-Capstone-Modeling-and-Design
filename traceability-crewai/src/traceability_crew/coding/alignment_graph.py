"""Independent graph and execution-receipt consistency checks for Task 5."""
from __future__ import annotations
import ast
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from .v4_alignment import digest


def validate_traceability_graph(inputs,matrix):
    issues=[]
    def add(code,detail):issues.append({'code':code,'detail':detail})
    d=inputs.design
    try:
        expected={
            'requirements':{r['requirement_id'] for r in d['requirements']},'use_cases':{u['id'] for u in d['use_cases']},
            'classes':{c['id'] for c in d['classes']},'methods':{c['id']+'.'+m['name'] for c in d['classes'] for m in c['methods']},
            'tables':{t['design_input_id'] for t in d['database']['tables']},
            'field_contracts':{f['data_dictionary_id'] for u in d['use_cases'] for direction in ('inputs','outputs') for f in u[direction]}}
        keys={'requirements':'requirement_id','use_cases':'use_case_id','classes':'class_id','methods':'design_method_id','tables':'table_id','field_contracts':'field_id'}
        for collection,ids in expected.items():
            actual=[r[keys[collection]] for r in matrix[collection]]
            if len(actual)!=len(set(actual)) or set(actual)!=ids:add('GRAPH_NODE_INVENTORY_MISMATCH',collection)
        if matrix['bindings']!=inputs.bindings:add('GRAPH_BINDING_MISMATCH','Version/hash proof differs')
        classes={c['id']:c for c in d['classes']};names={c['name']:c for c in d['classes']};methods={m['design_method_id']:m for m in matrix['methods']}
        def declaring(mid):
            cid,name=mid.split('.',1);c=classes[cid];seen=set()
            while not any(m['name']==name for m in c['methods']):
                if c['id'] in seen:raise ValueError('Inheritance cycle')
                seen.add(c['id']);c=names[c['extends']]
            return c['id']+'.'+name
        for row in matrix['methods']:
            cls=classes[row['class_id']];source=inputs.sources[cls['planned_module']];tree=ast.parse(source)
            owner=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls['name'])
            method=next(n for n in owner.body if isinstance(n,ast.FunctionDef) and n.name==row['method_name'])
            expected_code={'code_version':inputs.bindings['code_version'],'file':'application/'+cls['planned_module'],'line':method.lineno,'sha256':digest(source.encode())}
            if row['code']!=expected_code:add('GRAPH_CODE_LOCATION_MISMATCH',row['design_method_id'])
            spec=next(m for m in cls['methods'] if m['name']==row['method_name'])
            if row['design_signature']!=spec['python_signature'] or row['errors']!=spec['errors'] or row['logic']!=spec['logic']:add('GRAPH_METHOD_CONTRACT_MISMATCH',row['design_method_id'])
        expected_methods={mid:[] for mid in expected['methods']};expected_tables={tid:[] for tid in expected['tables']};expected_tests={}
        table_columns={t['design_input_id']:{t['name']+'.'+c['name'] for c in t['columns']} for t in d['database']['tables']}
        for row in matrix['requirements']:
            rid=row['requirement_id'];trace=d['traceability'][rid]
            if row['use_case_ids']!=trace['use_case_ids'] or {x['requested_method_id'] for x in row['design_class_method_refs']}!=set(trace['class_methods']) or {t['table_id'] for t in row['tables']}!=set(trace['table_ids']):add('GRAPH_FR_FORWARD_MISMATCH',rid)
            for ref in row['design_class_method_refs']:
                mid=declaring(ref['requested_method_id'])
                if ref['declaring_method_id']!=mid or ref['code']!=methods[mid]['code']:add('GRAPH_CODE_LOCATION_MISMATCH',rid+' -> '+mid)
                expected_methods[mid].append(rid)
            for ref in row['tables']:
                tid=ref['table_id'];expected_tables[tid].append(rid)
                if set(ref['logical_columns'])!=table_columns[tid]:add('GRAPH_TABLE_COLUMN_MISMATCH',rid+' -> '+tid)
            for node in row['executed_test_ids']:expected_tests.setdefault(node,[]).append(rid)
            if {t['id'] for t in row['test_obligations']}!=set(trace['test_ids']):add('GRAPH_TEST_OBLIGATION_MISMATCH',rid)
            for obligation in row['test_obligations']:
                original=next(t for t in d['tests'] if t['id']==obligation['id'])
                if any(obligation.get(k)!=v for k,v in original.items()):add('GRAPH_TEST_OBLIGATION_MISMATCH',obligation['id'])
        expected_methods={k:sorted(set(v)) for k,v in expected_methods.items()};expected_tables={k:sorted(set(v)) for k,v in expected_tables.items()}
        expected_columns={column:expected_tables[tid] for tid,columns in table_columns.items() for column in columns}
        expected_tests={k:sorted(set(v)) for k,v in expected_tests.items()}
        for key,want in [('code_method_to_requirements',expected_methods),('table_to_requirements',expected_tables),('column_to_requirements',expected_columns),('test_to_requirements',expected_tests)]:
            if matrix['inverse'][key]!=want:add('GRAPH_INVERSE_MISMATCH',key)
        for row in matrix['methods']:
            if row['mapped_requirement_ids']!=expected_methods[row['design_method_id']]:add('GRAPH_INVERSE_MISMATCH','method annotation '+row['design_method_id'])
        dictionary={f['id']:f for f in d['data_dictionary']['fields']}
        for field in matrix['field_contracts']:
            original=dictionary[field['field_id']]
            for key in ('name','type','required','nullable','format','storage_mapping','omission_policy'):
                if field.get(key)!=original.get(key):add('GRAPH_FIELD_CONTRACT_MISMATCH',field['field_id']+': '+key)
        for uc in matrix['use_cases']:
            original=next(u for u in d['use_cases'] if u['id']==uc['use_case_id'])
            if uc['owner_method_id']!=original['owner_class_id']+'.'+original['owner_method'] or uc['owner_code']!=methods[uc['owner_method_id']]['code']:add('GRAPH_UC_OWNER_MISMATCH',uc['use_case_id'])
            for key in ('main_flow','preconditions','postconditions'):
                if uc[key]!=original[key]:add('GRAPH_UC_FLOW_MISMATCH',uc['use_case_id']+': '+key)
            if [{k:v for k,v in r.items() if k!='test_ids'} for r in uc['error_contract']]!=original['error_contract']:add('GRAPH_UC_ERROR_MISMATCH',uc['use_case_id'])
            if uc['ui_status']!='DESIGNED/DEFERRED' or uc['http_design']['status']!='DESIGNED/DEFERRED':add('GRAPH_RUNTIME_OVERCLAIM',uc['use_case_id'])
    except (KeyError,TypeError,ValueError,StopIteration,IndexError,SyntaxError) as exc:add('GRAPH_SCHEMA_INVALID',str(exc))
    return {'status':'FAIL' if issues else 'PASS','issues':issues}


def verify_execution_receipt(folder,inputs):
    folder=Path(folder);issues=[]
    def add(code,detail):issues.append({'code':code,'detail':detail})
    try:
        read=lambda name:json.loads((folder/name).read_text(encoding='utf-8'))
        request=read('execution_request.json');receipt=read('execution_receipt.json');evidence=read('execution_evidence.json')
        if request['bindings']!=inputs.bindings or not request['run_nonce'] or request['task']!=5 or request['task6_authorized'] is not False:add('RUN_RECEIPT_BINDING_MISMATCH','Wrong test request authority/version')
        checks={'execution_request.json':'request_sha256','pytest.log':'log_sha256','execution_evidence.json':'evidence_sha256','pytest_results.xml':'junit_sha256'}
        for name,key in checks.items():
            if digest((folder/name).read_bytes())!=receipt[key]:add('RUN_RECEIPT_DIGEST_MISMATCH',name)
        if type(receipt['return_code']) is not int or receipt['return_code']!=0 or evidence['run_exit_code']!=0:add('RUN_RECEIPT_FAILED','Subprocess/pytest failed')
        if receipt['task6_authorized'] is not False:add('RUN_RECEIPT_BINDING_MISMATCH','Unexpected next-task grant')
        suites=ET.parse(folder/'pytest_results.xml').getroot();cases=suites.findall('.//testcase')
        actual={c.attrib['classname'].replace('.','/')+'.py::'+c.attrib['name'] for c in cases}
        collected=set(evidence['collected_nodeids'])
        if len(actual)!=len(cases) or actual!=collected:add('RUN_JUNIT_TEST_INVENTORY_MISMATCH','JUnit/pytest identities differ')
        if any(c.find('failure') is not None or c.find('error') is not None or c.find('skipped') is not None for c in cases):add('RUN_JUNIT_NOT_ALL_PASS','A test failed or was skipped')
        if not any(n.startswith('tests/design/test_v3_contracts.py::') for n in collected):add('RUN_BASELINE_PRESERVATION_NOT_RUN','Old Design preservation checks missing')
    except (OSError,ValueError,KeyError,TypeError,ET.ParseError) as exc:add('RUN_RECEIPT_INVALID',str(exc))
    return {'status':'FAIL' if issues else 'PASS','issues':issues}
