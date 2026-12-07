"""Real v4 domain behavior; these tests never use a database."""
from pathlib import Path
from datetime import datetime
from enum import Enum
import importlib.util
import sys
import pytest

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'artifacts/code/20261028_class_alignment_v4_r002/application/traceability_app'


@pytest.fixture(scope='session')
def v4():
    name='v4_product'
    spec=importlib.util.spec_from_file_location(name,APP/'__init__.py',submodule_search_locations=[str(APP)])
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
    return module


def test_explicit_domain_objects_and_unpublished_factory_drafts(v4):
    assert issubclass(v4.ArtifactType,Enum)
    expected=['RequirementArtifact','ModelArtifact','CodeArtifact','TestArtifact','HardwareArtifact','GenericArtifact','DocumentArtifact','GenericArtifact']
    for kind,want in zip(v4.ArtifactType,expected):
        a=v4.ArtifactFactory.create('A','name','v1',kind)
        assert type(a).__name__==want and a.getType() is kind
        assert a.getVersions()[0].getVersionId()=='v1'
        with pytest.raises(v4.DomainError):a.validateForPersistence()
        a.setLocationURI('');a.getVersions()[0].completeCreation(v4.StructuredTimestamp(2024,2,29,23,59),v4.Stakeholder('s',''))
        a.validateForPersistence()
        versions=a.getVersions();versions.clear();assert len(a.getVersions())==1
    with pytest.raises(TypeError):v4.Artifact('x','x',v4.ArtifactType.DOCUMENT)


@pytest.mark.parametrize('args,code',[
    ((None,'n','v',None),'INVALID_TYPE'),
    (('','n','v','DOCUMENT'),'INVALID_TYPE'),
    (('','n','v','enum'),'INVALID_TYPE'),
])
def test_factory_rejects_bad_type_before_other_fields(v4,args,code):
    with pytest.raises(v4.DomainError) as exc:v4.ArtifactFactory.create(*args)
    assert exc.value.code==code


@pytest.mark.parametrize('index,code',[(0,'INVALID_ARTIFACT_ID'),(1,'INVALID_NAME'),(2,'INVALID_VERSION_ID')])
def test_factory_invalid_identity_contract(v4,index,code):
    values=['a','n','v',v4.ArtifactType.DOCUMENT];values[index]=''
    with pytest.raises(v4.DomainError) as exc:v4.ArtifactFactory.create(*values)
    assert exc.value.code==code


@pytest.mark.parametrize('values,code',[
    ((True,1,1,1,1),'INVALID_YEAR'),((0,1,1,1,1),'INVALID_YEAR'),
    ((2023,2,29,1,1),'INVALID_DAY'),((2024,13,1,1,1),'INVALID_MONTH'),
    ((2024,2,29,24,1),'INVALID_HOUR'),((2024,2,29,23,60),'INVALID_MINUTE')])
def test_timestamp_rejects_invalid_component_with_specific_code(v4,values,code):
    with pytest.raises(v4.DomainError) as exc:v4.StructuredTimestamp(*values)
    assert exc.value.code==code


def test_clock_and_nullable_source_text_validation(v4):
    ts=v4.StructuredTimestamp.fromClock(lambda:datetime(2024,2,29,12,34))
    assert [ts.getYear(),ts.getMonth(),ts.getDay(),ts.getHour(),ts.getMinute()]==[2024,2,29,12,34]
    s=v4.Stakeholder('标识 / id','',contactId='')
    s.setTitle('');s.setRole(None);assert s.getTitle()=='' and s.getRole() is None
    with pytest.raises(v4.DomainError):s.setName(None)
    with pytest.raises(v4.DomainError):s.setContactId('x'*101)
    a=v4.CodeArtifact('a','n');assert a.setLanguage('') is True
    with pytest.raises(v4.DomainError):a.setLanguage('x'*51)


def test_rule_uses_bound_kind_and_both_typed_endpoints(v4):
    a=v4.RequirementArtifact('a','n');b=v4.CodeArtifact('b','n')
    kinds=frozenset([v4.TraceLinkKind.SATISFIES]);types=frozenset([v4.ArtifactType.REQUIREMENT_SPEC,v4.ArtifactType.SOURCE_CODE])
    assert not v4.TraceabilityRule('r',kinds,types).isLinkValid(a,b)
    rule=v4.TraceabilityRule('r',kinds,types,v4.TraceLinkKind.SATISFIES)
    assert rule.isLinkValid(a,b) is True and rule.isLinkValid(None,b) is False
    assert v4.TraceabilityRule('r',kinds,frozenset([v4.ArtifactType.REQUIREMENT_SPEC]),v4.TraceLinkKind.SATISFIES).isLinkValid(a,b) is False
    assert v4.TraceabilityRule('r',frozenset(),types,v4.TraceLinkKind.SATISFIES).isLinkValid(a,b) is False


def test_evidence_edit_is_typed_atomic_and_preserves_omissions(v4):
    ts=v4.StructuredTimestamp(2024,2,29,1,1);later=v4.StructuredTimestamp(2024,3,1,2,2)
    creator=v4.Stakeholder('s','n');editor=v4.Stakeholder('e','n');a=v4.DocumentArtifact('a','n')
    link=v4.TraceabilityLink('l',v4.TraceLinkKind.SATISFIES,v4.TraceStatus.PROPOSED,a,a)
    e=v4.TraceEvidence('e',link,ts,creator,'old','keep')
    with pytest.raises(v4.DomainError):e.applyEdit({'rationale':'new','notes':3},editor,later)
    assert e.getRationale()=='old' and e.modifiedAt is None
    e.applyEdit({'rationale':None},editor,later)
    assert e.getRationale() is None and e.getNotes()=='keep'
    assert e.createdBy is creator and e.recordedAt is ts and e.modifiedBy is editor and e.modifiedAt is later
    with pytest.raises(v4.DomainError):e.applyEdit({'traceLink':link},editor,later)
