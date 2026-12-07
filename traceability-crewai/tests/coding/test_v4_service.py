"""Task 4 class-owned use-case behavior and atomic failure checks."""
from contextlib import contextmanager
from datetime import datetime
from copy import deepcopy
import pytest
from .test_v4_domain import v4
from .fakes import MemoryRepository,SequenceIds


@pytest.fixture
def system(v4):
    repo=MemoryRepository();repo.seed_lookups();repo.seed_stakeholder('owner');repo.seed_stakeholder('editor')
    app=v4.TraceabilityApplicationService(repo,clock=lambda:datetime(2024,2,29,12,34),id_factory=SequenceIds())
    return v4,app,repo


def request(identity='A',kind='REQUIREMENT_SPEC',**extra):
    return {'artifactId':identity,'name':'name','versionId':'v:'+identity,'type':kind,'locationUri':'','createdByStakeholderId':'owner',**extra}


@pytest.mark.parametrize('kind,table,field,column',[
    ('REQUIREMENT_SPEC','artifact_requirement','priority','priority'),('ARCHITECTURE_MODEL','artifact_model','modelingTool','modeling_tool'),
    ('SOURCE_CODE','artifact_code','language','language'),('TEST_CASE','artifact_test','testType','test_type'),
    ('HARDWARE_SPEC','artifact_hardware','partNumber','part_number'),('DOCUMENT','artifact_document','fileFormat','file_format'),
    ('SIMULATION_OUTPUT',None,None,None),('INTERFACE_DEFINITION',None,None,None)])
def test_artifact_categories_persist_exact_subtype_and_completed_version(system,kind,table,field,column):
    v4,app,repo=system
    result=app.create_artifact(request(kind=kind,**({field:''} if field else {})))
    assert result=={'artifactId':'A','versionId':'v:A'}
    if table:assert repo.rows[table][0][column]==''
    if kind=='HARDWARE_SPEC':assert repo.rows[table][0]['name']=='name'
    version=repo.rows['artifact_version'][0]
    assert version['created_by_stakeholder_id']=='owner' and version['change_comment'] is None
    assert repo.rows['structured_timestamp'][0]['Day']==29 and repo.events[-1][0]=='commit'


@pytest.mark.parametrize('mutation,code',[
    (lambda q:q.pop('locationUri'),'MISSING_INPUT'),(lambda q:q.update(type=None),'INVALID_TYPE'),
    (lambda q:q.update(type='document'),'INVALID_TYPE'),(lambda q:q.update(createdByStakeholderId='missing'),'INVALID_CREATOR'),
    (lambda q:q.update(locationUri=None),'INVALID_INPUT'),(lambda q:q.update(unknown='x'),'INVALID_INPUT'),
    (lambda q:q.update(name=''),'INVALID_INPUT')])
def test_exact_create_error_contract_no_writes(system,mutation,code):
    v4,app,repo=system;q=request();mutation(q);before=repo.snapshot()
    with pytest.raises(v4.DomainError) as exc:app.create_artifact(q)
    assert exc.value.code==code and repo.snapshot()==before


def test_existing_artifact_category_is_immutable_and_same_id_conflicts(system):
    v4,app,repo=system;app.create_artifact(request())
    for kind,code in [('REQUIREMENT_SPEC','ID_CONFLICT'),('SOURCE_CODE','TYPE_IMMUTABLE')]:
        with pytest.raises(v4.DomainError) as exc:app.create_artifact(request(kind=kind))
        assert exc.value.code==code


def _link(app,**extra):
    return app.create_traceability_link({'sourceArtifactId':'A','targetArtifactId':'A','linkKind':'SATISFIES',**extra})['linkId']


def test_parallel_self_links_and_bound_rule_validation_use_domain_objects(system,monkeypatch):
    v4,app,repo=system;app.create_artifact(request());one=_link(app);two=_link(app)
    assert one!=two and len(repo.rows['traceability_link'])==2
    kind=repo.find('trace_link_kind',{'kind_name':'SATISFIES'})[0]['link_kind_id']
    typ=repo.find('artifact_type',{'type_name':'REQUIREMENT_SPEC'})[0]['artifact_type_id']
    rule=app.create_traceability_rule({'permitted_link_kinds':[kind,kind],'applicable_artifact_types':[typ]})['rule_id']
    original=v4.TraceabilityRule.isLinkValid;calls=[]
    def observe(self,source,target):
        assert isinstance(source,v4.Artifact) and isinstance(target,v4.Artifact)
        calls.append((self.candidateKind,source.getType(),target.getType()))
        return original(self,source,target)
    monkeypatch.setattr(v4.TraceabilityRule,'isLinkValid',observe)
    assert app.validate_trace_link({'link_id':one,'rule_id':rule})=={'is_valid':True}
    assert len(calls)==1 and calls[0][0] is v4.TraceLinkKind.SATISFIES
    empty=app.create_traceability_rule({'permitted_link_kinds':[],'applicable_artifact_types':[],'rule_description':''})['rule_id']
    assert app.validate_trace_link({'link_id':one,'rule_id':empty})=={'is_valid':False}
    status=repo.get('traceability_link',{'link_id':one})['trace_status_id']
    assert repo.get('trace_status',{'trace_status_id':status})['status_name']=='BROKEN'
    assert repo.get('traceability_rule',{'rule_id':empty})['rule_description']==''


def test_stakeholder_create_query_and_patch_call_declared_setters(system,monkeypatch):
    v4,app,repo=system
    row=app.create_stakeholder({'stakeholder_id':'a','name':'','contact_id':''})
    assert row=={'stakeholder_id':'a','name':'','title':None,'role':None,'affiliation':None,'contact_id':''}
    original=v4.Stakeholder.setTitle;calls=[]
    def observe(self,newTitle):calls.append(newTitle);return original(self,newTitle)
    monkeypatch.setattr(v4.Stakeholder,'setTitle',observe)
    updated=app.update_stakeholder({'stakeholder_id':'a','title':'','contact_id':None})
    assert updated['name']=='' and updated['title']=='' and updated['contact_id'] is None and calls==['']
    assert [r['stakeholder_id'] for r in app.query_stakeholders({})['stakeholders']]==['a','editor','owner']
    assert app.query_stakeholders({'stakeholder_id':'absent'})=={'stakeholders':[]}


def test_association_deduplicates_and_retains_existing_rows(system):
    _,app,repo=system;app.create_artifact(request())
    q={'requirement_artifact_id':'A','stakeholder_ids':['owner','editor','owner']}
    assert app.associate_stakeholders(q)['status']=='success'
    assert app.associate_stakeholders(q)['status']=='partial_success'
    assert len(repo.rows['req_stakeholder_junction'])==2


def test_evidence_edit_calls_domain_method_preserves_creation_and_version_output(system,monkeypatch):
    v4,app,repo=system;app.create_artifact(request());lid=_link(app)
    version=app.create_artifact_version({'artifact_id':'A','created_by_stakeholder_id':'owner','change_comment':''})
    assert set(version)=={'version_id','change_comment','ts_created_at','created_by_stakeholder_id'} and version['change_comment']==''
    eid=app.add_trace_evidence({'trace_link_id':lid,'created_by_stakeholder_id':'owner','rationale':'old','notes':'keep'})['evidence_id']
    old=repo.get('trace_evidence',{'evidence_id':eid});calls=[];original=v4.TraceEvidence.applyEdit
    def observe(self,presentEditableFields,modifier,modifiedAt):
        calls.append((deepcopy(presentEditableFields),modifier.stakeholderId))
        return original(self,presentEditableFields,modifier,modifiedAt)
    monkeypatch.setattr(v4.TraceEvidence,'applyEdit',observe)
    result=app.modify_trace_evidence({'evidence_id':eid,'modified_by_stakeholder_id':'editor','rationale':None})
    assert result['rationale'] is None and result['notes']=='keep' and calls==[({'rationale':None},'editor')]
    new=repo.get('trace_evidence',{'evidence_id':eid})
    assert all(new[k]==old[k] for k in ['evidence_id','trace_link_id','created_by_stakeholder_id','ts_recorded_at'])
    assert new['modified_by_stakeholder_id']=='editor' and new['ts_modified_at'] is not None


@pytest.mark.parametrize('table',['artifact','artifact_requirement','structured_timestamp','artifact_version'])
def test_artifact_write_failure_rolls_back_every_related_row(system,table):
    v4,app,repo=system;before=repo.snapshot();repo.fail_on('insert',table)
    with pytest.raises(v4.DomainError) as exc:app.create_artifact(request())
    assert exc.value.code=='PERSISTENCE_FAILURE' and repo.snapshot()==before


def test_evidence_edit_failure_and_commit_failure_publish_no_success(system):
    v4,app,repo=system;app.create_artifact(request());lid=_link(app)
    eid=app.add_trace_evidence({'trace_link_id':lid,'created_by_stakeholder_id':'owner'})['evidence_id']
    before=repo.snapshot();repo.fail_on('update','trace_evidence')
    with pytest.raises(v4.DomainError) as exc:app.modify_trace_evidence({'evidence_id':eid,'modified_by_stakeholder_id':'editor','notes':'edit'})
    assert exc.value.code=='PERSISTENCE_FAILURE' and repo.snapshot()==before
    original=repo.transaction
    @contextmanager
    def failed_commit():
        with original():
            yield repo
            raise RuntimeError('driver password=secret')
    repo.transaction=failed_commit
    with pytest.raises(v4.DomainError) as exc:app.create_stakeholder({'stakeholder_id':'new','name':'n'})
    assert exc.value.code=='PERSISTENCE_FAILURE' and 'secret' not in str(exc.value) and repo.snapshot()==before


def test_invalid_server_clock_is_persistence_failure_not_client_input_error(system):
    v4,app,repo=system;app.clock=lambda:'not a datetime';before=repo.snapshot()
    with pytest.raises(v4.DomainError) as exc:app.create_artifact(request())
    assert exc.value.code=='PERSISTENCE_FAILURE' and repo.snapshot()==before
