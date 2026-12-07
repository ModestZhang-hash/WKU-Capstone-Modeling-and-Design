"""Design publication boundaries and inference evidence; no database operations."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from traceability_crew.design import v3_runner


@pytest.mark.parametrize("location", ["upstream", "inside_upstream", "historical", "inside_historical", "ancestor"])
def test_publication_cannot_write_to_preserved_evidence(tmp_path, monkeypatch, location):
    upstream = tmp_path / "upstream"
    historical = tmp_path / "historical"
    upstream.mkdir()
    historical.mkdir()
    baseline = historical / "design_handoff.json"
    baseline.write_text("{}", encoding="utf-8")
    targets = {"upstream": upstream, "inside_upstream": upstream / "new",
               "historical": historical, "inside_historical": historical / "new",
               "ancestor": tmp_path}
    monkeypatch.setattr(v3_runner, "load_design_inputs", lambda _: {})
    before = baseline.read_bytes()
    with pytest.raises(ValueError, match="cannot overlap"):
        v3_runner.run(upstream, baseline, targets[location], resume=True)
    assert baseline.read_bytes() == before
    assert not (targets[location] / "run_fingerprints.json").exists()


@pytest.fixture
def task_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(v3_runner, "build_revision_prompt", lambda *args: "fixed logical Design task")
    monkeypatch.setattr(v3_runner, "response_schema", lambda _: {"type": "object"})
    monkeypatch.setattr(v3_runner, "validate_v3_task", lambda kind, value, context: [] if value.get("complete") is True else ["incomplete Design"])
    return tmp_path, SimpleNamespace(), {"implementation": {"validator": "first"}}


def test_identical_prompt_reuses_accepted_response_and_preserves_generation_lineage(task_runtime, monkeypatch):
    output, llm, fp = task_runtime
    calls = []
    monkeypatch.setattr(v3_runner, "run_design_task", lambda *args: calls.append(1) or '{"complete": true}')
    result = v3_runner._task("case", "use_case", {}, {}, {}, object(), llm, output, fp)
    record_path = output / "tasks/case.record.json"
    first = json.loads(record_path.read_text(encoding="utf-8"))
    assert first["raw_sha256"] == sha256(b'{"complete": true}').hexdigest()
    second = v3_runner._task("case", "use_case", {}, {}, {}, object(), llm, output, {"implementation": {"validator": "second"}})
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert result == second and calls == [1]
    assert record["generation_fingerprint"] == first["fingerprint"]
    assert record["revalidated_fingerprint"] != first["fingerprint"]


def test_changed_prompt_gets_new_inference_instead_of_old_accepted_json(task_runtime, monkeypatch):
    output, llm, fp = task_runtime
    calls = []
    monkeypatch.setattr(v3_runner, "run_design_task", lambda *args: calls.append(1) or '{"complete": true}')
    v3_runner._task("case", "use_case", {}, {}, {}, object(), llm, output, fp)
    monkeypatch.setattr(v3_runner, "build_revision_prompt", lambda *args: "changed logical task")
    v3_runner._task("case", "use_case", {}, {}, {}, object(), llm, output, fp)
    assert calls == [1, 1]
    assert (output / "tasks/case.attempt2.prompt.txt").exists()


def test_failed_bounded_repair_never_publishes_accepted_task(task_runtime, monkeypatch):
    output, llm, fp = task_runtime
    calls = []
    monkeypatch.setattr(v3_runner, "run_design_task", lambda *args: calls.append(1) or '{"complete": false}')
    with pytest.raises(RuntimeError, match="bounded local-model repair"):
        v3_runner._task("bad", "use_case", {}, {}, {}, object(), llm, output, fp)
    assert len(calls) == 3
    assert not (output / "tasks/bad.json").exists()
    assert not (output / "tasks/bad.record.json").exists()
    assert not (output / "design_handoff.json").exists()
    assert len(list((output / "tasks").glob("bad.attempt*.errors.json"))) == 3


def test_authorized_design_boundary_does_not_enable_runtime_agents_or_sql():
    scope = v3_runner.scope_contract()
    tooling = v3_runner.tooling_contract()
    database = v3_runner.database_contract({"tables": []})
    assert set(scope["current_authorization"]) == {"revise Design Agent", "complete Design Outputs", "static Design consistency acceptance"}
    assert all(role["status"] == "NOT_IMPLEMENTED" for role in tooling["roles"].values())
    assert tooling["status"] == "DESIGN_ONLY"
    assert tooling["connection_configuration"]["actual_values"] is None
    assert database["sql"] is None and database["execution_status"] == "NOT_RUN"
    assert database["ddl_generation_status"] == "DEFERRED_TO_CODE_AGENT"


def test_review_identifier_normalization_preserves_model_assertions_and_raw_input():
    finding = {"id": "DECISION-20261019", "severity": "high", "artifact_ids": ["REQ-040"],
               "observation": "An actual review assertion", "recommendation": "An actual recommendation"}
    raw = {"findings": [dict(finding), dict(finding)], "strengths": ["Observed strength"], "limitations": ["Design only"]}
    normalized, changes = v3_runner.normalize_review_ids(raw)
    assert raw["findings"][0] == finding
    assert [f["id"] for f in normalized["findings"]] == ["REVIEW-001", "REVIEW-002"]
    for result in normalized["findings"]:
        assert result["source_model_id"] == finding["id"]
        assert all(result[k] == finding[k] for k in ("severity", "artifact_ids", "observation", "recommendation"))
    assert len(changes) == 2


def test_report_catalog_normalization_only_removes_exact_repetitions():
    raw = {"findings": [], "strengths": ["One observed strength", "One observed strength"],
           "limitations": ["No SQL executed", "No application executed", "No SQL executed"]}
    normalized, changes = v3_runner.normalize_review_ids(raw)
    assert normalized["strengths"] == ["One observed strength"]
    assert normalized["limitations"] == ["No SQL executed", "No application executed"]
    assert len(raw["limitations"]) == 3
    assert {change["path"] for change in changes} == {"strengths", "limitations"}
