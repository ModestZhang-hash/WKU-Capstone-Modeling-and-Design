"""Design field contracts and public domain round-trips on accepted real code."""
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import pytest
from .test_v4_domain import v4
from .fakes import MemoryRepository, SequenceIds

ROOT=Path(__file__).resolve().parents[2]
DESIGN=json.loads((ROOT/'artifacts/design/20261027_class_alignment_v4_r001/design_handoff.json').read_text(encoding='utf-8'))
UCS={u['id']:u for u in DESIGN['use_cases']}


def _world(v4,uc_id):
    repo=MemoryRepository();repo.seed_lookups();repo.seed_stakeholder('owner',title='old-title',role='old-role',affiliation='old-org',contact_id='old-contact');repo.seed_stakeholder('editor')
    app=v4.TraceabilityApplicationService(repo,lambda:datetime(2024,2,29,12,34),SequenceIds())
    for identity,kind in [('A','REQUIREMENT_SPEC'),('B','SOURCE_CODE')]:
        app.create_artifact({'artifactId':identity,'name':'name','versionId':'v:'+identity,'type':kind,'locationUri':'','createdByStakeholderId':'owner'})
    link=app.create_traceability_link({'sourceArtifactId':'A','targetArtifactId':'B','linkKind':'SATISFIES'})['linkId']
    rule=app.create_traceability_rule({'permitted_link_kinds':[13],'applicable_artifact_types':[11,33]})['rule_id']
    evidence=app.add_trace_evidence({'trace_link_id':link,'created_by_stakeholder_id':'owner','rationale':'old','notes':'keep'})['evidence_id']
    requests={
        'create_artifact':{'artifactId':'new','name':'new','versionId':'v:new','type':'REQUIREMENT_SPEC','locationUri':'','createdByStakeholderId':'owner','description':'','priority':'','modelingTool':'','language':'','testType':'','partNumber':'','fileFormat':''},
        'create_traceability_link':{'sourceArtifactId':'A','targetArtifactId':'B','linkKind':'SATISFIES','traceStatus':'VALID'},
        'validate_trace_link':{'link_id':link,'rule_id':rule},
        'associate_stakeholders':{'requirement_artifact_id':'A','stakeholder_ids':['owner','editor']},
        'add_trace_evidence':{'trace_link_id':link,'created_by_stakeholder_id':'owner','rationale':'','notes':''},
        'create_artifact_version':{'artifact_id':'A','created_by_stakeholder_id':'owner','change_comment':''},
        'create_traceability_rule':{'permitted_link_kinds':[13],'applicable_artifact_types':[11,33],'rule_description':''},
        'create_stakeholder':{'stakeholder_id':'new','name':'','title':'','role':'','affiliation':'','contact_id':''},
        'query_stakeholders':{'stakeholder_id':'owner'},
        'update_stakeholder':{'stakeholder_id':'owner','name':'updated','title':'','role':None,'affiliation':None,'contact_id':None},
        'modify_trace_evidence':{'evidence_id':evidence,'modified_by_stakeholder_id':'editor','rationale':'new','notes':''},
    }
    method=UCS[uc_id]['owner_method'];repo.clear_events()
    return app,repo,deepcopy(requests[method])


def _assert_output_contract(uc,response):
    assert isinstance(response,dict) and set(response)=={f['name'] for f in uc['outputs']}
    for field in uc['outputs']:
        value=response[field['name']]
        if value is None:
            assert field['nullable'];continue
        kind=field['type'].lower()
        if 'array' in kind:assert isinstance(value,list)
        elif 'int' in kind:assert type(value) is int
        elif 'bool' in kind:assert type(value) is bool
        else:assert isinstance(value,str),(field,value)
    if uc['owner_method']=='query_stakeholders':
        assert all(set(r)=={'stakeholder_id','name','title','role','affiliation','contact_id'} for r in response['stakeholders'])


@pytest.mark.parametrize('uc_id',list(UCS))
def test_use_case_main_flow_exact_outputs_and_commit_boundary(v4,uc_id):
    app,repo,request=_world(v4,uc_id);before=repo.snapshot()
    result=getattr(app,UCS[uc_id]['owner_method'])(request)
    _assert_output_contract(UCS[uc_id],result)
    assert repo.depth==0
    if UCS[uc_id]['owner_method']=='query_stakeholders':assert repo.snapshot()==before and not any(e[0] in {'insert','update','commit'} for e in repo.events)
    else:assert repo.events[-1][0]=='commit'


FIELD_CASES=[(u['id'],f['name'],mode) for u in DESIGN['use_cases'] for f in u['inputs'] for mode in ('omit','null','wrong_type')]


@pytest.mark.parametrize('uc_id,field_name,mode',FIELD_CASES,ids=['-'.join(x) for x in FIELD_CASES])
def test_use_case_field_required_null_omission_and_type_policy(v4,uc_id,field_name,mode):
    uc=UCS[uc_id];field=next(f for f in uc['inputs'] if f['name']==field_name)
    app,repo,request=_world(v4,uc_id);before=repo.snapshot()
    subtype_fields={'priority':('REQUIREMENT_SPEC','artifact_requirement','priority'),'modelingTool':('ARCHITECTURE_MODEL','artifact_model','modeling_tool'),'language':('SOURCE_CODE','artifact_code','language'),'testType':('TEST_CASE','artifact_test','test_type'),'partNumber':('HARDWARE_SPEC','artifact_hardware','part_number'),'fileFormat':('DOCUMENT','artifact_document','file_format')}
    if uc['owner_method']=='create_artifact' and field_name in subtype_fields:request['type']=subtype_fields[field_name][0]
    if mode=='omit':request.pop(field_name,None);invalid=field['required']
    elif mode=='null':request[field_name]=None;invalid=not field['nullable']
    else:request[field_name]=3 if 'array' not in field['type'].lower() else 'not-an-array';invalid=True
    if invalid:
        if mode=='omit' and uc['owner_method']=='create_artifact':code='MISSING_INPUT'
        elif field_name=='type' and uc['owner_method']=='create_artifact':code='INVALID_TYPE'
        else:code='INVALID_INPUT'
        with pytest.raises(v4.DomainError) as exc:getattr(app,uc['owner_method'])(request)
        assert exc.value.code==code and repo.snapshot()==before
    else:
        result=getattr(app,uc['owner_method'])(request);_assert_output_contract(uc,result)
        if field['nullable']:
            owner=uc['owner_method'];value=None
            if owner=='create_artifact' and field_name in subtype_fields:
                _,table,column=subtype_fields[field_name];value=repo.get(table,{'artifact_id':result['artifactId']})[column]
            elif owner=='create_artifact' and field_name=='description':value=repo.get('artifact',{'artifact_id':result['artifactId']})['description']
            elif owner=='create_stakeholder':value=repo.get('stakeholder',{'stakeholder_id':result['stakeholder_id']})[field_name]
            elif owner=='add_trace_evidence':value=repo.get('trace_evidence',{'evidence_id':result['evidence_id']})[field_name]
            elif owner=='create_artifact_version':value=result[field_name]
            elif owner=='create_traceability_rule':value=repo.get('traceability_rule',{'rule_id':result['rule_id']})[field_name]
            elif owner=='update_stakeholder':
                value=result[field_name]
                if mode=='omit':assert value==next(r for r in before['stakeholder'] if r['stakeholder_id']=='owner')[field_name];return
            elif owner=='modify_trace_evidence':
                value=result[field_name]
                if mode=='omit':assert value==next(r for r in before['trace_evidence'] if r['evidence_id']==request['evidence_id'])[field_name];return
            assert value is None
        if uc['owner_method']=='create_traceability_link' and field_name=='traceStatus' and mode=='omit':
            row=repo.get('traceability_link',{'link_id':result['linkId']})
            assert repo.get('trace_status',{'trace_status_id':row['trace_status_id']})['status_name']=='PROPOSED'


@pytest.mark.parametrize('uc_id',list(UCS))
def test_use_case_unknown_fields_are_rejected_without_writes(v4,uc_id):
    app,repo,request=_world(v4,uc_id);before=repo.snapshot();request['unapproved_field']='value'
    with pytest.raises(v4.DomainError) as exc:getattr(app,UCS[uc_id]['owner_method'])(request)
    assert exc.value.code=='INVALID_INPUT' and repo.snapshot()==before


def test_public_domain_apis_roundtrip_known_records(v4):
    # Consumer records use getters after edits, so a missing setter effect,
    # wrong getter or bool return is externally observable in these literals.
    s=v4.Stakeholder('s','initial');s.setName('name');s.setTitle('title');s.setRole('role');s.setAffiliation('org');s.setContactId('contact')
    assert [s.getName(),s.getTitle(),s.getRole(),s.getAffiliation(),s.getContactId()]==['name','title','role','org','contact']
    ts=v4.StructuredTimestamp.fromClock(lambda:datetime(2024,2,29,12,34))
    assert [ts.getYear(),ts.getMonth(),ts.getDay(),ts.getHour(),ts.getMinute()]==[2024,2,29,12,34]
    version=v4.Version('old');version.setVersionId('new');version.setChangeComment('comment');version.completeCreation(ts,s)
    assert [version.getVersionId(),version.getChangeComment(),version.createdAt,version.createdBy]==['new','comment',ts,s]
    cases=[(v4.RequirementArtifact,'setPriority','getPriority'),(v4.ModelArtifact,'setModelingTool','getModelingTool'),(v4.CodeArtifact,'setLanguage','getLanguage'),(v4.TestArtifact,'setTestType','getTestType'),(v4.DocumentArtifact,'setFileFormat','getFileFormat')]
    for cls,setter,getter in cases:
        a=cls('a','name');result=getattr(a,setter)('custom')
        assert getattr(a,getter)()=='custom'
        assert result is (True if cls in {v4.CodeArtifact,v4.TestArtifact,v4.DocumentArtifact} else None)
    a=v4.HardwareArtifact('h','old');a.setName('hardware');assert a.setPartNumber('part') is True
    a.setLocationURI('uri');a.setDescription('description');a.addVersion(version);a.validateForPersistence()
    assert [a.getName(),a.getArtifactId(),a.getLocationURI(),a.getDescription(),a.getType(),a.getVersions()[0].getVersionId(),a.partNumber]==['hardware','h','uri','description',v4.ArtifactType.HARDWARE_SPEC,'new','part']
    link=v4.TraceabilityLink('old',v4.TraceLinkKind.SATISFIES,v4.TraceStatus.PROPOSED,a,a)
    link.setLinkId('new');link.setKind(v4.TraceLinkKind.VERIFIES);link.setStatus(v4.TraceStatus.VALID)
    assert [link.getLinkId(),link.getKind(),link.getStatus()]==['new',v4.TraceLinkKind.VERIFIES,v4.TraceStatus.VALID]


def test_validation_transitions_same_link_valid_broken_valid(v4):
    app,repo,q=_world(v4,'UC-validate-trace-links');link=q['link_id'];permitted=q['rule_id']
    empty=app.create_traceability_rule({'permitted_link_kinds':[],'applicable_artifact_types':[]})['rule_id']
    for rule,want,label in [(permitted,True,'VALID'),(empty,False,'BROKEN'),(permitted,True,'VALID')]:
        assert app.validate_trace_link({'link_id':link,'rule_id':rule})=={'is_valid':want}
        row=repo.get('traceability_link',{'link_id':link})
        assert repo.get('trace_status',{'trace_status_id':row['trace_status_id']})['status_name']==label


ERROR_CASES=[(u['id'],error['code']) for u in DESIGN['use_cases'] for error in u['error_contract']]


@pytest.mark.parametrize('uc_id,code',ERROR_CASES,ids=['-'.join(x) for x in ERROR_CASES])
def test_each_declared_use_case_error_code_and_unchanged_state(v4,uc_id,code):
    uc=UCS[uc_id];owner=uc['owner_method'];app,repo,q=_world(v4,uc_id)
    if code=='INVALID_INPUT':q['unknown']='bad'
    elif code=='MISSING_INPUT':q.pop('artifactId')
    elif code=='INVALID_TYPE':q['type']='unknown'
    elif code=='INVALID_CREATOR':q['createdByStakeholderId']='absent'
    elif code=='TYPE_IMMUTABLE':q.update(artifactId='A',type='SOURCE_CODE')
    elif code=='NOT_FOUND':q['stakeholder_id' if owner=='update_stakeholder' else 'evidence_id']='absent'
    elif code=='CONTACT_CONFLICT':
        repo.update('stakeholder',{'stakeholder_id':'editor'},{'contact_id':'used'});q['contact_id']='used'
    elif code=='INVALID_REFERENCE':
        field={'create_traceability_link':'sourceArtifactId','validate_trace_link':'rule_id','associate_stakeholders':'stakeholder_ids','add_trace_evidence':'created_by_stakeholder_id','create_artifact_version':'artifact_id','create_traceability_rule':'permitted_link_kinds','modify_trace_evidence':'modified_by_stakeholder_id'}[owner]
        q[field]=['absent'] if field=='stakeholder_ids' else ([999] if field=='permitted_link_kinds' else 'absent')
    elif code=='ID_CONFLICT':
        if owner=='create_artifact':q['artifactId']='A'
        elif owner=='create_stakeholder':q['stakeholder_id']='owner'
        else:
            table,key={'create_traceability_link':('traceability_link','link_id'),'create_artifact_version':('artifact_version','version_id'),'create_traceability_rule':('traceability_rule','rule_id')}[owner]
            app.id_factory=lambda:repo.rows[table][0][key]
    elif code=='PERSISTENCE_FAILURE':
        operation,table={'create_artifact':('find','artifact_type'),'create_traceability_link':('get','artifact'),'validate_trace_link':('get','traceability_link'),'associate_stakeholders':('get','artifact_requirement'),'add_trace_evidence':('get','traceability_link'),'create_artifact_version':('get','artifact'),'create_traceability_rule':('get','trace_link_kind'),'create_stakeholder':('get','stakeholder'),'query_stakeholders':('find','stakeholder'),'update_stakeholder':('get','stakeholder'),'modify_trace_evidence':('get','trace_evidence')}[owner]
        repo.fail_on(operation,table)
    else:raise AssertionError('Unassigned Design error condition '+code)
    before=repo.snapshot()
    with pytest.raises(v4.DomainError) as exc:getattr(app,owner)(q)
    assert exc.value.code==code and repo.snapshot()==before


@pytest.mark.parametrize('uc_id',[u['id'] for u in DESIGN['use_cases'] if u['owner_method']!='query_stakeholders'])
def test_every_write_use_case_commit_failure_rolls_back_before_response(v4,uc_id):
    app,repo,q=_world(v4,uc_id);before=repo.snapshot();original=repo.transaction
    @contextmanager
    def fail_commit():
        with original():
            yield repo
            raise RuntimeError('commit failed')
    repo.transaction=fail_commit
    with pytest.raises(v4.DomainError) as exc:getattr(app,UCS[uc_id]['owner_method'])(q)
    assert exc.value.code=='PERSISTENCE_FAILURE' and repo.snapshot()==before


def test_sql_configuration_from_environment_roundtrip_without_driver_import(v4,monkeypatch):
    values={'SERVER':'future-server','DATABASE':'future-db','AUTHENTICATION':'windows','ENCRYPT':'true','TRUST_SERVER_CERTIFICATE':'false','TIMEOUT':'15'}
    for key,value in values.items():monkeypatch.setenv('ALIGNMENT_TEST_'+key,value)
    config=v4.SQLServerConfig.from_env('ALIGNMENT_TEST_')
    assert (config.server,config.database,config.authentication,config.encrypt,config.trust_server_certificate,config.timeout)==('future-server','future-db','windows',True,False,15)
    assert 'SERVER={future-server}' in config.connection_string()


@pytest.mark.parametrize('parts,code',[
    ((0,1,1,0,0),'INVALID_YEAR'),((10000,1,1,0,0),'INVALID_YEAR'),((True,1,1,0,0),'INVALID_YEAR'),
    ((2026,0,1,0,0),'INVALID_MONTH'),((2026,13,1,0,0),'INVALID_MONTH'),((2026,True,1,0,0),'INVALID_MONTH'),
    ((1900,2,29,0,0),'INVALID_DAY'),((2026,4,31,0,0),'INVALID_DAY'),((2026,2,0,0,0),'INVALID_DAY'),((2026,1,True,0,0),'INVALID_DAY'),
    ((2026,1,1,24,0),'INVALID_HOUR'),((2026,1,1,-1,0),'INVALID_HOUR'),((2026,1,1,True,0),'INVALID_HOUR'),
    ((2026,1,1,0,60),'INVALID_MINUTE'),((2026,1,1,0,-1),'INVALID_MINUTE'),((2026,1,1,0,True),'INVALID_MINUTE')])
def test_full_gregorian_invalid_component_obligations(v4,parts,code):
    with pytest.raises(v4.DomainError) as exc:v4.StructuredTimestamp(*parts)
    assert exc.value.code==code


@pytest.mark.parametrize('parts',[(1,1,1,0,0),(9999,12,31,23,59),(2000,2,29,12,34)])
def test_evidence_creation_preserves_controlled_boundary_clock_components(v4,parts):
    app,repo,request=_world(v4,'UC-add-trace-evidence')
    app.clock=lambda:datetime(*parts)
    before=repo.snapshot();response=app.add_trace_evidence(request)
    evidence=repo.get('trace_evidence',{'evidence_id':response['evidence_id']})
    timestamp=repo.get('structured_timestamp',{'ts_id':evidence['ts_recorded_at']})
    assert tuple(timestamp[k] for k in ('Year','Month','Day','Hour','Minute'))==parts
    assert len(repo.rows['trace_evidence'])==len(before['trace_evidence'])+1
    assert len(repo.rows['structured_timestamp'])==len(before['structured_timestamp'])+1
    assert evidence['trace_link_id']==request['trace_link_id'] and evidence['created_by_stakeholder_id']==request['created_by_stakeholder_id']


@pytest.mark.parametrize('parts',[(0,1,1,0,0),(10000,1,1,0,0),(2024,0,1,0,0),(2024,13,1,0,0),
    (1900,2,29,0,0),(2024,4,31,0,0),(2024,1,0,0,0),(2024,1,1,24,0),(2024,1,1,0,60)])
def test_evidence_creation_invalid_clock_rejects_without_timestamp_or_evidence(v4,parts):
    app,repo,request=_world(v4,'UC-add-trace-evidence')
    # datetime itself disallows invalid components. A datetime subclass lets
    # the clock seam deliver those values through the real fromClock contract.
    clock_type=type('InvalidClockValue',(datetime,),{name:property(lambda self,value=value:value) for name,value in zip(('year','month','day','hour','minute'),parts)})
    app.clock=lambda:clock_type(2024,2,29)
    before=repo.snapshot()
    with pytest.raises(v4.DomainError) as exc:app.add_trace_evidence(request)
    assert exc.value.code=='PERSISTENCE_FAILURE' and repo.snapshot()==before
    assert not any(event[0] in {'insert','update','commit'} for event in repo.events)
