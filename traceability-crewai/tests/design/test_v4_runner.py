"""Design invocation and publication boundaries, with explicit offline doubles."""
import json
from pathlib import Path

from traceability_crew.design.v4_agent import run_design_review
from traceability_crew.design.v4_delivery import render_package
from traceability_crew.design.v4_contracts import build_v4_package
import pytest

ROOT=Path(__file__).resolve().parents[2]


def test_design_crewai_lifecycle_cannot_initialize_default_sqlite(monkeypatch):
    from crewai import Agent, BaseLLM
    from crewai.memory.storage.kickoff_task_outputs_storage import KickoffTaskOutputsSQLiteStorage
    def forbidden(*args,**kwargs):
        raise AssertionError("Design must not initialize CrewAI SQLite task storage")
    monkeypatch.setattr(KickoffTaskOutputsSQLiteStorage,"__init__",forbidden)
    class Double(BaseLLM):
        def call(self,*args,**kwargs):
            return 'Final Answer: {"findings":[],"strengths":["test"],"limitations":["offline double"]}'
    a=Agent(role="Design lifecycle test",goal="Return prepared review JSON",backstory="Explicit test double",
            llm=Double(model="offline-double"),max_iter=1,verbose=False,allow_delegation=False)
    assert '"findings":[]' in run_design_review(a,"Return prepared JSON")


def test_published_catalog_and_diagrams_cover_actual_classes_and_signatures(tmp_path):
    d=json.loads((ROOT/'artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json').read_text(encoding='utf-8'))
    sql=(ROOT/'artifacts/code/20261019_offline_r001/sql/schema.sql').read_text(encoding='utf-8')
    p=build_v4_package(d,sql)
    result=render_package(p,tmp_path)
    assert result['classes']==23
    contract=json.loads((tmp_path/'class_code_contract.json').read_text(encoding='utf-8'))
    assert len(contract['classes'])==23
    assert (tmp_path/'sql/schema.sql').read_bytes()==sql.encode()
    for c in p['classes']:
        diagram=(tmp_path/'diagrams'/f"{c['id']}.svg").read_text(encoding='utf-8')
        assert c['name'] in diagram
        import html
        assert all(html.escape(m['python_signature']) in diagram for m in c['methods'])
    assert (tmp_path/'REVIEW.html').exists()


@pytest.mark.parametrize('name',['20260929_r002','20261019_coding_readiness_v3_r001/nested_v4','other','20261027_class_alignment_v4_r001'])
def test_output_guard_rejects_historical_nested_or_unmarked_existing_directory(tmp_path,name):
    from traceability_crew.design.v4_runner import validate_output_path
    root=tmp_path/'project';p=root/'artifacts/design'/name
    p.mkdir(parents=True)
    (p/'design_handoff.json').write_text('{}')
    with pytest.raises(ValueError):validate_output_path(root,p)
