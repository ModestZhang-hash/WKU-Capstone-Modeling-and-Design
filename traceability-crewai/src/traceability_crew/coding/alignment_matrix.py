"""Bidirectional Design/Code/storage/test rows from pinned inputs and live receipts."""
from __future__ import annotations
import ast
from collections import defaultdict
from pathlib import Path
import json
from .handoff_contract import ROOT
from .v4_alignment import CODE_ROOT,SQL_SHA,digest,structural_audit,audit_prepared_inputs,validate_execution_evidence

BEHAVIOR_FILE='tests/coding/test_alignment_contract_behavior.py'


def _node(function,parameter=None):
    return BEHAVIOR_FILE+'::'+function+('['+parameter+']' if parameter is not None else '')


def _source_ref(inputs,module,line):
    return {'code_version':inputs.bindings['code_version'],'file':'application/'+module,'line':line,'sha256':digest(inputs.sources[module].encode())}


def historical_sql_evidence(inputs):
    """Read old files only. A historical catalog PASS is never today's DB PASS."""
    base=ROOT/'artifacts/database/20261020_localdb_catalog_r001'
    manifest=json.loads((base/'file_manifest.json').read_text(encoding='utf-8'))
    indexed={row['path']:row['sha256'] for row in manifest['files']}
    names=['verify_result.json','delivery_report.json','verify/structure_comparison.json','verify/baseline_inspection.json','verify/schema_metrics.json']
    files=[]
    for name in names:
        path=base/name
        if digest(path.read_bytes())!=indexed[name]:raise ValueError('Historical catalog evidence hash changed: '+name)
        files.append({'path':path.relative_to(ROOT).as_posix(),'sha256':indexed[name]})
    result=json.loads((base/'verify_result.json').read_text(encoding='utf-8'));report=json.loads((base/'delivery_report.json').read_text(encoding='utf-8'))
    receipt_path=ROOT/'artifacts/database/20261020_localdb_live_r002/handoff/live_receipt.json';receipt=json.loads(receipt_path.read_text(encoding='utf-8'))
    if digest(receipt_path.read_bytes())!=result['prior_receipt_sha256'] or receipt['script_sha256']!=SQL_SHA or digest(inputs.sql)!=SQL_SHA:raise ValueError('Historical SQL version differs')
    if result['status']!='READONLY_VERIFICATION_PASS' or report['status']!='PASS' or report['unresolved_schema_differences']!=0:raise ValueError('No successful historical readonly catalog verification')
    return {'status':'HISTORICAL_READONLY_CATALOG_PASS_SQL_BYTES_UNCHANGED','sql_sha256':SQL_SHA,'original_design_version':report['approved_design'],'original_code_version':report['approved_code'],
        'historical_verified_at_utc':report['completed_at_utc'],'current_database_activity':'NOT_RUN','current_business_integration_status':'NOT_VERIFIED',
        'files':files,'catalog_manifest_sha256':digest((base/'file_manifest.json').read_bytes()),'prior_applied_receipt':{'path':receipt_path.relative_to(ROOT).as_posix(),'sha256':digest(receipt_path.read_bytes()),'original_status':receipt['status'],'note':'Original receipt status retained; the later readonly catalog result is the historical PASS evidence.'},
        'limits':'No current connection, DDL, initialization, business DML or driver/concurrency check. SQL bytes equal the accepted old script; the old empty-schema catalog does not certify current business operations.'}


def build_traceability(inputs,evidence):
    d=inputs.design;issues=[]
    structural=structural_audit(d,inputs.sources,inputs.schema,inputs.sql);execution=validate_execution_evidence(inputs,evidence);prepared=audit_prepared_inputs(inputs)
    for report in [structural,execution,prepared]:issues.extend(report['issues'])
    passing=set(execution['successful_test_ids']);calls=evidence.get('method_calls',{});classes={c['id']:c for c in d['classes']};names={c['name']:c for c in d['classes']}
    def require_test(node,owner=None):
        if node not in passing:issues.append({'code':'DESIGN_SCENARIO_TEST_MISSING','detail':node});return []
        if owner and node not in calls.get(owner,{}).get('test_ids',[]):issues.append({'code':'OWNER_NOT_EXECUTED_BY_SCENARIO','detail':node+' -> '+owner});return []
        return [node]
    def resolve(cid,name):
        cls=classes[cid];seen=set()
        while True:
            if any(m['name']==name for m in cls['methods']):return cls
            if cls['id'] in seen or cls.get('extends') not in names:raise ValueError('Unresolved inherited operation '+cid+'.'+name)
            seen.add(cls['id']);cls=names[cls['extends']]
    method_rows=[];method_by_id={};class_rows=[]
    for cls in d['classes']:
        module=cls['planned_module'];tree=ast.parse(inputs.sources[module]);node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls['name'])
        assigned={n.attr:n.lineno for n in ast.walk(node) if isinstance(n,ast.Attribute) and isinstance(n.ctx,ast.Store) and isinstance(n.value,ast.Name) and n.value.id=='self'}
        class_rows.append({'class_id':cls['id'],'class_name':cls['name'],'kind':cls['kind'],'abstract':cls['abstract'],'extends':cls['extends'],'enum_members':cls['enum_literals'],
            'attributes':[dict(a,code_assignment_line=assigned.get(a['name'])) for a in cls['attributes']],
            'code':_source_ref(inputs,module,node.lineno),'status':'DIRECT_SOURCE_VERIFIED','database_mapping':d['domain_storage_mapping'].get(cls['name'],{})})
        for method in cls['methods']:
            code=next(n for n in node.body if isinstance(n,ast.FunctionDef) and n.name==method['name']);key=cls['name']+'.'+method['name']
            row={'design_method_id':cls['id']+'.'+method['name'],'class_id':cls['id'],'class_name':cls['name'],'method_name':method['name'],'design_signature':method['python_signature'],'kind':method['kind'],
                'code':_source_ref(inputs,module,code.lineno),'test_ids':sorted(set(calls.get(key,{}).get('test_ids',[]))&passing),'mapped_requirement_ids':[],
                'behavior_status':'INTERFACE_DECLARATION' if cls['kind']=='protocol' else ('OBSERVED_IN_PASSED_ASSERTION_TESTS' if key in execution['observed_concrete_methods'] else 'MISSING_EXECUTION'),
                'logic':method['logic'],'errors':method['errors']}
            if cls['kind']=='protocol':
                implementation='SQLServerRepository.'+method['name'];row['interface_implementation']={'method':implementation,'test_ids':sorted(set(calls.get(implementation,{}).get('test_ids',[]))&passing),'status':'CONCRETE_IMPLEMENTATION_OFFLINE_TESTED'}
            method_rows.append(row);method_by_id[row['design_method_id']]=row
    schema=inputs.schema['tables'];logical_columns={t['name']+'.'+c['name'] for t in d['database']['tables'] for c in t['columns']}
    db_dictionary={f['table']+'.'+f['name']:f for f in d['data_dictionary']['fields'] if f.get('context')=='database'}
    table_rows=[];table_by_id={};column_by_name={};sql_lines=inputs.sql.decode('utf-8-sig').splitlines()
    for table in d['database']['tables']:
        name=table['name'];tableline=next(i+1 for i,line in enumerate(sql_lines) if line.startswith('CREATE TABLE [dbo].['+name+']'))
        row={'table_id':table['design_input_id'],'name':name,'primary_key':schema[name]['primary_key'],'columns':[],
            'schema_file':'application/traceability_app/schema_contract.json','schema_sha256':digest(inputs.code_files['application/traceability_app/schema_contract.json']),
            'ddl_file':'sql/schema.sql','ddl_sha256':digest(inputs.sql),'ddl_table_line':tableline,'status':'STATIC_SCHEMA_MATCH','database_runtime_status':'NOT_RUN','mapped_requirement_ids':[]}
        for index,col in enumerate(table['columns']):
            runtime=next(c for c in schema[name]['columns'] if c['name']==col['name']);qualified=name+'.'+col['name']
            line=next(i+1 for i in range(tableline,len(sql_lines)) if sql_lines[i].lstrip().startswith('['+col['name']+'] '))
            entry={'qualified_name':qualified,'name':col['name'],'source_type':col['data_type'],'source_constraints':col['constraints'],'runtime_schema_column':runtime,
                'code_schema_pointer':'/tables/'+name+'/columns/'+str(index),'ddl_column_line':line,'data_dictionary':db_dictionary[qualified],'status':'STATIC_LOGICAL_AND_ADOPTED_PHYSICAL_CONTRACT_MATCH','mapped_requirement_ids':[]}
            row['columns'].append(entry);column_by_name[qualified]=entry
        table_rows.append(row);table_by_id[row['table_id']]=row
    field_rows=[];uc_rows=[];uc_dict={u['id']:u for u in d['use_cases']};dictionary={f['id']:f for f in d['data_dictionary']['fields']}
    for ui,uc in enumerate(d['use_cases']):
        owner=classes[uc['owner_class_id']]['name']+'.'+uc['owner_method'];owner_ref=method_by_id[uc['owner_class_id']+'.'+uc['owner_method']]
        main=require_test(_node('test_use_case_main_flow_exact_outputs_and_commit_boundary',uc['id']),owner)
        unknown=require_test(_node('test_use_case_unknown_fields_are_rejected_without_writes',uc['id']),owner)
        receipt_file='inputs/accepted_task3_core/inputs/receipts/application_service.'+uc['owner_method']+'.json';receipts=json.loads(inputs.code_files[receipt_file])
        errors=[]
        for error in uc['error_contract']:
            nodeid=_node('test_each_declared_use_case_error_code_and_unchanged_state',uc['id']+'-'+error['code'])
            errors.append(dict(error,test_ids=require_test(nodeid,owner)))
        transaction_tests=[]
        if uc['owner_method']!='query_stakeholders':transaction_tests=require_test(_node('test_every_write_use_case_commit_failure_rolls_back_before_response',uc['id']),owner)
        collaborators=[]
        for collaborator in uc['collaborator_methods']:
            declaring=resolve(collaborator['class_id'],collaborator['method']);mid=declaring['id']+'.'+collaborator['method']
            collaborators.append({'receiver_class_id':collaborator['class_id'],'declaring_class_id':declaring['id'],'method_id':mid,'code':method_by_id[mid]['code'],'test_ids':method_by_id[mid]['test_ids']})
        ur={'use_case_id':uc['id'],'name':uc['name'],'owner_method_id':owner_ref['design_method_id'],'owner_code':owner_ref['code'],'collaborators':collaborators,
            'input_field_ids':[],'output_field_ids':[],'main_flow':uc['main_flow'],'main_flow_test_ids':main,'unknown_field_test_ids':unknown,'alternate_flows':[],
            'preconditions':uc['preconditions'],'postconditions':uc['postconditions'],'error_contract':errors,'transaction_test_ids':transaction_tests,
            'service_aliases':uc['service'].get('operation_aliases',[]),'http_design':{'method':uc['service']['method'],'path':uc['service']['path'],'status':'DESIGNED/DEFERRED'},'ui_status':'DESIGNED/DEFERRED',
            'status':'OFFLINE_BUSINESS_CONTRACT_VERIFIED','mapped_requirement_ids':[]}
        for direction in ('inputs','outputs'):
            for fi,field in enumerate(uc[direction]):
                info=dictionary[field['data_dictionary_id']];storage=info.get('storage_mapping',[])
                for column in storage:
                    if not column.startswith('derived:') and column not in logical_columns:issues.append({'code':'UNRESOLVED_FIELD_STORAGE_MAPPING','detail':field['data_dictionary_id']+' -> '+column})
                prefix='/use_cases/'+str(ui)+'/'+direction+'/'+str(fi)+'/'
                coverage=[r for r in receipts if r['source_file']=='design_handoff.json' and r['source_pointer'].startswith(prefix)]
                if not coverage:issues.append({'code':'OWNER_FIELD_INPUT_RECEIPT_MISSING','detail':field['data_dictionary_id']})
                cases=[]
                if direction=='inputs':
                    for mode in ('omit','null','wrong_type'):
                        cases.extend(require_test(_node('test_use_case_field_required_null_omission_and_type_policy','-'.join([uc['id'],field['name'],mode])),owner))
                else:cases=main[:]
                fr={'field_id':field['data_dictionary_id'],'use_case_id':uc['id'],'direction':direction,'name':field['name'],'type':field['type'],'required':field['required'],'nullable':field['nullable'],
                    'format':field['format'],'omission_policy':info['omission_policy'],'validation_rules':info.get('validation_rules',[]),'storage_mapping':storage,'owner_code':owner_ref['code'],
                    'source_pointer':prefix.rstrip('/'),'prompt_receipt_file':receipt_file,'prompt_receipt_sha256':digest(inputs.code_files[receipt_file]),'source_leaf_receipts':len(coverage),'test_ids':cases,'status':'DESIGN_INPUT_AND_ASSERTED_FIELD_CONTRACT_VERIFIED'}
                field_rows.append(fr);ur['input_field_ids' if direction=='inputs' else 'output_field_ids'].append(fr['field_id'])
        # Explicit per-branch selection. A generic test with a similar name is
        # not evidence that an alternate condition was actually asserted.
        legacy='tests/coding/test_v4_use_case_regression.py::'
        policy='test_use_case_field_required_null_omission_and_type_policy'
        for ai,alt in enumerate(uc['alternate_flows']):
            operation=uc['owner_method'];nodes=[]
            if operation=='create_artifact' and ai==0:
                nodes=[legacy+'test_all_artifact_types_and_subtypes['+kind+']' for kind in ('SIMULATION_OUTPUT','INTERFACE_DEFINITION')]
            elif operation=='create_traceability_link':
                nodes=[legacy+'test_parallel_links_and_self_reference_preserve_distinct_columns'] if ai==0 else [_node(policy,uc['id']+'-traceStatus-omit')]
            elif operation=='validate_trace_link':nodes=[_node('test_validation_transitions_same_link_valid_broken_valid')]
            elif operation=='associate_stakeholders':nodes=[legacy+'test_multiple_requirement_associations_are_idempotent']
            elif operation=='create_traceability_rule':
                nodes=[legacy+'test_rule_creation_uses_integer_lookup_ids_and_unique_identity'] if ai==0 else [_node(policy,uc['id']+'-rule_description-'+mode) for mode in ('omit','null')]
            elif operation in {'update_stakeholder','modify_trace_evidence'}:
                nodes=[_node(policy,uc['id']+'-'+f['name']+'-'+mode) for f in uc['inputs'] if f['nullable'] for mode in ('omit','null')]
            nodes=sorted(n for candidate in nodes for n in require_test(candidate,owner))
            if not nodes:issues.append({'code':'ALTERNATE_FLOW_EVIDENCE_MISSING','detail':uc['id']+': '+alt['condition']})
            ur['alternate_flows'].append(dict(alt,test_ids=nodes,evidence_basis='Author-reviewed scenario selection, not automatic prose understanding'))
        uc_rows.append(ur)
    # Keep the existing reviewed FR scenario selectors, then bind only executions
    # of the new product (the v4 regression fixture), not the old r001 fixture.
    selector_path=ROOT/'tests/coding/test_generated_app.py';tree=ast.parse(selector_path.read_text(encoding='utf-8'))
    selectors=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FR_TESTS' for t in n.targets)))
    replacements={'test_validation_uses_request_scoped_rule_once':'test_parallel_self_links_and_bound_rule_validation_use_domain_objects','test_timestamp_rejects_invalid_gregorian_components':'test_full_gregorian_invalid_component_obligations'}
    requirement_rows=[];requirements={r['requirement_id']:r for r in d['requirements']};obligations={t['id']:t for t in d['tests']}
    for rid,trace in d['traceability'].items():
        selected=[]
        if rid=='REQ-003':
            # This obligation names Add Evidence, not merely timestamp primitive
            # validation. Require all exact service boundary/invalid-clock nodes.
            timestamp_cases={
                'test_evidence_creation_preserves_controlled_boundary_clock_components':3,
                'test_evidence_creation_invalid_clock_rejects_without_timestamp_or_evidence':9,
                'test_full_gregorian_invalid_component_obligations':16}
            for name,count in timestamp_cases.items():
                nodes=sorted(n for n in passing if n.startswith(_node(name)+'['))
                if len(nodes)!=count:issues.append({'code':'DESIGN_TIMESTAMP_SCENARIO_MISSING','detail':name+': expected '+str(count)+' actual '+str(len(nodes))})
                for node in nodes:selected.extend(require_test(node,None if name=='test_full_gregorian_invalid_component_obligations' else 'TraceabilityApplicationService.add_trace_evidence'))
        for oldname in selectors[rid]:
            name=replacements.get(oldname,oldname)
            matches=[n for n in passing if ('::'+name+'[' in n or n.endswith('::'+name)) and (n.startswith('tests/coding/test_v4_use_case_regression.py::') or n.startswith('tests/coding/test_v4_service.py::') or n.startswith(BEHAVIOR_FILE+'::'))]
            # A shared parametrized subtype test is selected by its actual metadata case.
            subtype={'REQ-016':'REQUIREMENT_SPEC-priority','REQ-017':'ARCHITECTURE_MODEL-modelingTool','REQ-018':'SOURCE_CODE-language','REQ-019':'TEST_CASE-testType','REQ-020':'HARDWARE_SPEC-partNumber','REQ-021':'DOCUMENT-fileFormat'}.get(rid)
            if subtype and oldname=='test_subtype_metadata_is_optional_free_text_with_source_limits':matches=[n for n in matches if subtype in n]
            if not matches:issues.append({'code':'DESIGN_TEST_OBLIGATION_NOT_EXECUTED','detail':rid+': '+name})
            selected.extend(matches)
        for uc_id in trace['use_case_ids']:
            ur=next(u for u in uc_rows if u['use_case_id']==uc_id);ur['mapped_requirement_ids'].append(rid)
            selected.extend(ur['main_flow_test_ids']+ur['unknown_field_test_ids']+ur['transaction_test_ids'])
            for item in ur['error_contract']+ur['alternate_flows']:selected.extend(item['test_ids'])
            for field in field_rows:
                if field['use_case_id']==uc_id:selected.extend(field['test_ids'])
        method_refs=[]
        for mid in trace['class_methods']:
            cid,method=mid.split('.',1);declaring=resolve(cid,method);actual_id=declaring['id']+'.'+method
            if actual_id not in method_by_id:issues.append({'code':'UNRESOLVED_FR_METHOD','detail':rid+' -> '+mid});continue
            method_by_id[actual_id]['mapped_requirement_ids'].append(rid)
            method_refs.append({'requested_method_id':mid,'declaring_method_id':actual_id,'code':method_by_id[actual_id]['code']})
        table_refs=[]
        for tid in trace['table_ids']:
            if tid not in table_by_id:issues.append({'code':'UNRESOLVED_FR_TABLE','detail':rid+' -> '+tid});continue
            table=table_by_id[tid];table['mapped_requirement_ids'].append(rid)
            table_refs.append({'table_id':tid,'table_name':table['name'],'logical_columns':[c['qualified_name'] for c in table['columns']],'basis':'Design-declared supporting table dependency; not a claim that every column is accessed by this FR'})
            for col in table['columns']:col['mapped_requirement_ids'].append(rid)
        test_obligations=[]
        for tid in trace['test_ids']:
            if tid not in obligations or obligations[tid]['requirement_id']!=rid:issues.append({'code':'UNRESOLVED_TEST_OBLIGATION','detail':rid+' -> '+tid});continue
            test_obligations.append(dict(obligations[tid],executed_test_ids=sorted(set(selected)),selection_basis='Explicit reviewed FR selector + source-bound use-case execution; not ID-count equivalence'))
        requirement_rows.append({'requirement_id':rid,'requirement':requirements[rid],'use_case_ids':trace['use_case_ids'],'design_class_method_refs':method_refs,'tables':table_refs,'test_obligations':test_obligations,'executed_test_ids':sorted(set(selected)),
            'design_and_code_bindings':inputs.bindings,'status':'OFFLINE_BUSINESS_ALIGNMENT_VERIFIED','ui_http_status':'DESIGNED/DEFERRED','current_database_status':'NOT_RUN'})
    for row in method_rows:
        row['mapped_requirement_ids']=sorted(set(row['mapped_requirement_ids']))
        row['mapping_disposition']='DIRECT_FR_DESIGN_MAPPING' if row['mapped_requirement_ids'] else 'DESIGNED_SUPPORT_API_NO_DIRECT_FR_ANNOTATION'
    # Inverse traversal covers every explicit public code API and logical column.
    inverse={'code_method_to_requirements':{m['design_method_id']:m['mapped_requirement_ids'] for m in method_rows},
        'table_to_requirements':{t['table_id']:sorted(set(t['mapped_requirement_ids'])) for t in table_rows},
        'column_to_requirements':{name:sorted(set(c['mapped_requirement_ids'])) for name,c in column_by_name.items()},
        'test_to_requirements':{test:sorted(r['requirement_id'] for r in requirement_rows if test in r['executed_test_ids']) for test in sorted({n for r in requirement_rows for n in r['executed_test_ids']})}}
    inverse['executed_test_dispositions']={node:{'requirement_ids':inverse['test_to_requirements'].get(node,[]),
        'disposition':'FR_LINKED_BUSINESS_TEST' if node in inverse['test_to_requirements'] else ('DESIGNED_SUPPORT_API_OR_CONTRACT_TEST' if any(node in row.get('test_ids',[]) for row in calls.values()) else 'TOOLING_OR_HISTORICAL_BASELINE_REGRESSION')}
        for node in sorted(passing)}
    sql_history=historical_sql_evidence(inputs)
    return {'schema':'design_code_alignment.task5.v1','status':'FAIL' if issues else 'PASS','bindings':inputs.bindings,'scope':'Static and offline business alignment; not full runtime/UI/HTTP/DB acceptance or Task 6 publication',
        'counts':dict(structural['counts'],concrete_methods_executed=len(execution['observed_concrete_methods']),interface_declarations=len(execution['interface_declarations']),design_test_obligations=len(obligations),fields=len(field_rows),input_fields=sum(f['direction']=='inputs' for f in field_rows)),
        'requirements':requirement_rows,'use_cases':uc_rows,'classes':class_rows,'methods':method_rows,'tables':table_rows,'field_contracts':field_rows,'inverse':inverse,
        'observed_offline_storage_accesses':evidence.get('storage_accesses',[]),'sql_history':sql_history,'test_selection_map':{'source':selector_path.relative_to(ROOT).as_posix(),'sha256':digest(selector_path.read_bytes()),'basis':'Explicit author test mapping, reviewed rather than inferred from matching IDs'},
        'issues':issues,'unresolved_required_findings':len(issues),'current_database_activity':'NOT_RUN','task6_authorization':'NOT_GRANTED'}
