"""Pure cursor doubles for the read-only diagnostic boundary and evidence."""
from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from traceability_localdb_runtime import catalog_readonly as c
from traceability_sql_agent.contracts import AgentError, TargetProfile
from traceability_sql_agent.backend import BackendExecutionError


class Cursor:
    description=[('value',int,None,4,10,0,False)]
    def __init__(self, owner): self.owner=owner
    def execute(self, query):
        self.owner.queries.append(query)
        if self.owner.failure=='execute': raise RuntimeError('42000','fake execute failure')
    def fetchall(self):
        if self.owner.failure=='fetch': raise RuntimeError('HY106','ODBC SQL type 0 password=secret')
        return [(1,)]
    def close(self): self.owner.cursor_closed=True


class Connection:
    autocommit=True
    def __init__(self, failure=None): self.failure=failure;self.queries=[];self.cursor_closed=False;self.closed=False
    def cursor(self): return Cursor(self)
    def close(self): self.closed=True


@pytest.fixture
def session(tmp_path,monkeypatch):
    monkeypatch.setattr(c,'PROJECT',tmp_path)
    monkeypatch.setattr(c,'AcceptedBaseline',lambda root:SimpleNamespace(verify=lambda:SimpleNamespace(expected_catalog={'tables':{'artifact':{}}})))
    conn=Connection()
    return c.ReadOnlyCatalogSession(conn,TargetProfile(),mode='diagnose',evidence_dir=tmp_path/'artifacts/database/test')


def test_pinned_source_supplies_nine_select_families():
    assert len(c.approved_queries())==9


@pytest.mark.parametrize('sql',['DROP TABLE dbo.artifact','CREATE DATABASE x','UPDATE dbo.artifact SET Name=1','SELECT 1','SELECT * FROM dbo.artifact','/* SQL_AGENT:TABLES */ SELECT 1'])
def test_arbitrary_and_mutating_sql_rejected_before_cursor(session,sql):
    with pytest.raises(AgentError):session._rows(sql)
    assert session.connection.queries==[]


def test_ddl_method_is_unconditionally_blocked(session):
    with pytest.raises(AgentError):session.execute_ddl('anything')
    assert not session.connection.queries


def test_parameters_cannot_modify_allowlisted_query(session):
    with pytest.raises(AgentError):session._rows(session.queries['TABLES'],('x',))
    assert not session.connection.queries


def test_query_phase_schema_and_count_are_recorded(session):
    assert session._rows(session.queries['TABLES'])==[{'value':1}]
    event=session.events[-1]
    assert event['marker']=='TABLES' and event['phase']=='complete' and event['row_count']==1
    assert event['columns'][0]['python_type']=="<class 'int'>"
    assert session.connection.cursor_closed
    assert json.loads((session.evidence_dir/'query_diagnostics.json').read_text())==session.events


@pytest.mark.parametrize('phase',['execute','fetch'])
def test_failure_keeps_stage_native_state_and_closes_cursor(session,phase):
    session.connection.failure=phase
    with pytest.raises(BackendExecutionError):session._rows(session.queries['COLUMNS'])
    event=session.events[-1]
    assert event['status']=='FAIL' and event['phase']==phase and event['marker']=='COLUMNS'
    assert event['diagnostic']['sqlstates']==(['42000'] if phase=='execute' else ['HY106'])
    assert 'secret' not in event['message']
    assert session.connection.cursor_closed


def test_only_approved_exact_row_count_can_be_executed(session):
    session._rows('/* SQL_AGENT:ROW_COUNT */ SELECT COUNT_BIG(*) AS row_count FROM [dbo].[artifact];')
    with pytest.raises(AgentError):session._rows('/* SQL_AGENT:ROW_COUNT */ SELECT COUNT_BIG(*) AS row_count FROM [dbo].[unapproved];')
    assert len(session.connection.queries)==1


def test_close_is_persisted(session):
    session.close()
    assert session.connection.closed and session.events[-1]=={'marker':'CONNECTION_CLOSE','status':'PASS'}


def test_diagnostic_mode_retains_original_native_reproduction_query(session):
    query=session.queries['COLUMNS']
    assert session._query_text(query,'COLUMNS')==query


def test_fixed_projection_changes_only_the_two_identity_transport_values(session):
    session.mode='fixed'
    query=session.queries['COLUMNS']
    fixed=session._query_text(query,'COLUMNS')
    assert fixed.replace('CONVERT(bigint,ic.seed_value) AS seed_value,CONVERT(bigint,ic.increment_value) AS increment_value,dc.definition','ic.seed_value,ic.increment_value,dc.definition')==query
    assert 'COALESCE' not in fixed and 'ISNULL' not in fixed
    session._rows(query)
    assert session.connection.queries==[fixed]
    assert session.events[-1]['source_sha256']!=session.events[-1]['query_sha256']


def test_fixed_projection_keeps_all_other_selects_exact(session):
    session.mode='fixed'
    for marker,query in session.queries.items():
        if marker not in {'ROW_COUNT','COLUMNS'}:assert session._query_text(query,marker)==query


def test_transformed_query_cannot_be_submitted_as_arbitrary_input(session):
    session.mode='fixed'
    query=session._query_text(session.queries['COLUMNS'],'COLUMNS')
    with pytest.raises(AgentError):session._rows(query)
    assert not session.connection.queries
