"""Regression for loss of an accepted source selection after failed repair.

Model calls here are explicit test doubles, not generation provenance. Real
local model evidence is stored separately in the delivered inference records.
"""
import json
from hashlib import sha256
from types import SimpleNamespace

import pytest


def test_real_crewai_lifecycle_never_constructs_sqlite_output_storage(monkeypatch):
    """Exercise real CrewAI construction/kickoff with an explicit LLM double."""
    from crewai import Agent, BaseLLM
    from crewai.memory.storage.kickoff_task_outputs_storage import KickoffTaskOutputsSQLiteStorage
    from traceability_crew.coding.agent import run_code_task

    def forbidden_storage(*args, **kwargs):
        raise AssertionError("CrewAI's default SQLite storage factory must never be constructed")

    monkeypatch.setattr(KickoffTaskOutputsSQLiteStorage, "__init__", forbidden_storage)

    class OfflineModelDouble(BaseLLM):
        def call(self, *args, **kwargs):
            return "Final Answer: verified offline CrewAI lifecycle"

    agent = Agent(role="Offline lifecycle verification", goal="Return the prepared test response",
                  backstory="A development test double, never real model provenance",
                  llm=OfflineModelDouble(model="explicit-offline-test-double"), max_iter=1,
                  allow_delegation=False, verbose=False)
    assert "verified offline CrewAI lifecycle" in run_code_task(agent, "Return the prepared test response")


def test_failed_model_repair_preserves_prior_selected_source(tmp_path, monkeypatch):
    from traceability_crew.coding import legacy_v3_runner as runner

    output = tmp_path / "isolated_pipeline_double"
    source = output / "application/traceability_app/values.py"
    source.parent.mkdir(parents=True)
    original = "def already_reviewed(value):\n    return value\n"
    source.write_text(original, encoding="utf-8", newline="\n")
    record = output / "generation/records.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"values": {"module": "values.py", "selected_attempt": 1,
                                            "attempts": [{"attempt": 1, "syntax_status": "PASS"}]}}), encoding="utf-8")
    monkeypatch.setattr(runner, "prepare", lambda *_: {})
    monkeypatch.setattr(runner, "create_code_agent", lambda *_: (object(), SimpleNamespace()))
    monkeypatch.setattr(runner, "repair_prompt", lambda *_: "Test double repair request")
    monkeypatch.setattr(runner, "run_code_task", lambda *_: "def invalid python syntax(")

    result = runner.generate(tmp_path / "not_a_real_design", output, ["values"], "Observed repair regression")

    assert source.read_text(encoding="utf-8") == original
    assert result["values"]["selected_attempt"] == 1
    assert result["values"]["status"] == "MODEL_REPAIR_FAILED_EXISTING_DELIVERY_RETAINED"
    assert len(result["values"]["attempts"]) == 3
    assert all(entry["syntax_status"] == "FAIL" for entry in result["values"]["attempts"][1:])
    assert (output / "generation/values.attempt02.raw.txt").is_file()
    assert (output / "generation/values.attempt03.raw.txt").is_file()


def _delivery_gate_fixture(tmp_path):
    """Only inert fixture text is created; no model or application is run."""
    run = tmp_path / "delivery"
    package = run / "application/traceability_app"
    package.mkdir(parents=True)
    (run / "sql").mkdir()
    for name in ("business.py", "common.py"):
        (package / name).write_text("# Inert delivery-gate fixture, never imported.\n", encoding="utf-8")
    (package / "schema_contract.json").write_text("{}\n", encoding="utf-8")
    (run / "sql/schema.sql").write_text("-- Inert script text; never executed.\n", encoding="utf-8")
    (run / "sql/sqlserver_manifest.json").write_text("{}\n", encoding="utf-8")
    suite = tmp_path / "selected_suite.py"
    suite.write_text("# Inert test-source identity fixture.\n", encoding="utf-8")
    payload = {path.relative_to(run).as_posix(): sha256(path.read_bytes()).hexdigest()
               for path in run.rglob("*") if path.is_file()}
    boundary = {"driver_import_and_sqlite_network_audit_barrier": "ENFORCED", "blocked_events": []}
    report = {"status": "PASS", "exit_code": 0, "passed": 1, "failed": 0, "errors": 0,
              "code_state_unchanged_during_tests": True, "offline_boundary": dict(boundary),
              "sql_delivery_binding": {"status": "PASS"}, "verified_code_hashes": payload,
              "verified_test_hashes": {str(suite): sha256(suite.read_bytes()).hexdigest()},
              "suites": [str(suite)]}
    execution = {"exit_status": 0, "boundary": dict(boundary)}
    return run, report, execution, package, suite


def test_delivery_gate_accepts_exact_passing_payload_and_tests(tmp_path):
    from traceability_crew.coding.delivery import _test_acceptance_gate

    run, report, execution, _, _ = _delivery_gate_fixture(tmp_path)
    result = _test_acceptance_gate(run, report, execution)

    assert result["status"] == "PASS"
    assert result["errors"] == []


@pytest.mark.parametrize("regression", [
    "code_changed_after_test", "offline_report_failed", "offline_barrier_violation",
    "missing_payload_hash", "test_source_changed_after_test", "new_application_file_after_test",
])
def test_delivery_gate_rejects_stale_or_failed_evidence(tmp_path, regression):
    from traceability_crew.coding.delivery import _test_acceptance_gate

    run, report, execution, package, suite = _delivery_gate_fixture(tmp_path)
    if regression == "code_changed_after_test":
        (package / "business.py").write_text("# Changed after the recorded passing run.\n", encoding="utf-8")
    elif regression == "offline_report_failed":
        # Counts/exit code alone remain passing; the overall safety gate failed.
        report["status"] = "FAIL"
    elif regression == "offline_barrier_violation":
        report["offline_boundary"]["blocked_events"] = [{"event": "socket.connect"}]
    elif regression == "missing_payload_hash":
        del report["verified_code_hashes"]["application/traceability_app/business.py"]
    elif regression == "test_source_changed_after_test":
        suite.write_text("# Different acceptance test source.\n", encoding="utf-8")
    else:
        (package / "unverified_new_module.py").write_text("# New untested payload.\n", encoding="utf-8")

    result = _test_acceptance_gate(run, report, execution)

    assert result["status"] == "FAIL"
    assert result["errors"]
