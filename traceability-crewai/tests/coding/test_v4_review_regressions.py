"""Concrete reproductions from the single independent Task 4 review."""
from hashlib import sha256
import importlib
import json
from types import SimpleNamespace
import pytest
from .test_v4_domain import v4
from .test_generated_storage import RecordingConnection,stakeholder


def test_generation_records_hash_saved_bytes_on_windows(tmp_path,monkeypatch):
    from traceability_crew.coding import v4_runner, v4_agent, agent
    target=tmp_path/'fresh_run';monkeypatch.setattr(v4_runner,'RUN',target)
    monkeypatch.setattr(v4_agent,'create_v4_agent',lambda *_:(object(),SimpleNamespace(task_label='')))
    source="from enum import Enum\nclass ArtifactType(Enum):\n    DOCUMENT='DOCUMENT'\n"
    monkeypatch.setattr(agent,'run_code_task',lambda *_:source)
    records=v4_runner.generate(['domain.artifact_type']);row=records['domain.artifact_type']
    prefix=target/'generation/domain.artifact_type'
    assert row['candidate_sha256']==sha256(prefix.with_name(prefix.name+'.candidate.py').read_bytes()).hexdigest()
    assert row['execution_prompt_sha256']==sha256(prefix.with_name(prefix.name+'.execution.prompt.txt').read_bytes()).hexdigest()


def test_nested_application_write_rejected_before_any_service_io(v4):
    storage=importlib.import_module('v4_product.storage')
    connection=RecordingConnection();repo=storage.SQLServerRepository(connection)
    app=v4.TraceabilityApplicationService(repo)
    connection.prepare([]);connection.prepare(stakeholder('new'))
    with repo.transaction():
        before=len(connection.calls)
        with pytest.raises(v4.DomainError) as exc:app.create_stakeholder({'stakeholder_id':'new','name':'n'})
        assert exc.value.code=='PERSISTENCE_FAILURE'
        assert len(connection.calls)==before and connection.commits==0
    assert connection.commits==1


def test_rule_candidate_binding_cannot_be_reassigned(v4):
    rule=v4.TraceabilityRule('r',frozenset([v4.TraceLinkKind.SATISFIES]),frozenset([v4.ArtifactType.DOCUMENT]),v4.TraceLinkKind.SATISFIES)
    a=v4.DocumentArtifact('a','n');assert rule.isLinkValid(a,a) is True
    with pytest.raises(AttributeError):rule.candidateKind=v4.TraceLinkKind.VERIFIES
    assert rule.isLinkValid(a,a) is True


@pytest.mark.parametrize('authentication',[[],{},True,None])
def test_malformed_authentication_raises_declared_configuration_error(v4,authentication):
    with pytest.raises(v4.DomainError) as exc:v4.SQLServerConfig('s','d',authentication=authentication)
    assert exc.value.code=='INVALID_CONFIGURATION'
