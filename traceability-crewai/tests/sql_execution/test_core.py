"""Offline tests only: Python objects and local JSON files, never a database."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

from traceability_sql_agent.agent import SQLServerAgent
from traceability_sql_agent.backend import RecordingBackend
from traceability_sql_agent.baseline import AcceptedBaseline, DDL_SHA256, DESIGN_SHA256, SCRIPT_REFERENCE
from traceability_sql_agent.contracts import AgentError, SQLExecutionRequest, StagePolicy, TargetProfile, fingerprint
from traceability_sql_agent.handoff import prepare_request
from traceability_sql_agent.store import ReceiptStore


PROJECT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def verified():
    return AcceptedBaseline(PROJECT).verify()


@pytest.fixture
def components(tmp_path, verified):
    class CachedBaseline:
        def verify(self):
            return verified

    baseline = CachedBaseline()
    request = SQLExecutionRequest("test-offline", "PROVISION_EMPTY_SCHEMA", TargetProfile().reference,
                                  TargetProfile().database, SCRIPT_REFERENCE, DDL_SHA256, DESIGN_SHA256)
    backend = RecordingBackend(verified.expected_catalog)
    store = ReceiptStore(tmp_path / "journal", allowed_root=tmp_path)
    agent = SQLServerAgent(baseline, TargetProfile(), backend, store)
    return agent, request, backend, store


def test_baseline_is_exact_accepted_33_fr_12_uc(verified):
    assert len(verified.evidence["requirements"]) == 33
    assert len(verified.evidence["use_cases"]) == 12
    assert sorted(verified.evidence["manifest_file_counts"].values()) == [29, 478]
    assert hashlib.sha256(verified.ddl_bytes).hexdigest() == DDL_SHA256
    assert len(verified.expected_catalog["tables"]) == 19


def test_code_delivery_request_has_exact_design_fields():
    request = prepare_request(AcceptedBaseline(PROJECT), "handoff-core-test")
    assert set(request.as_dict()) == {"request_id", "operation", "target_profile_reference", "database_name", "script_reference", "script_sha256", "design_sha256"}
    assert request.script_reference == SCRIPT_REFERENCE
    assert request.script_sha256 == DDL_SHA256


def test_complete_recording_flow_and_receipt(components):
    agent, request, backend, store = components
    receipt = agent.execute(request)
    assert receipt["status"] == "SIMULATED_PASS"
    assert receipt["database_activity"] == "NOT_RUN"
    assert receipt["simulation"] is True
    assert receipt["outcome"] == "SIMULATED_VERIFIED"
    assert len(receipt["object_results"]) == len(receipt["row_counts"]) == 19
    assert set(receipt["row_counts"].values()) == {0}
    assert [e["call"] for e in backend.events] == ["connect", "list_objects", "execute_ddl", "catalog_snapshot", "row_counts", "close"]
    assert backend.events[2]["script_sha256"] == request.script_sha256
    record = json.loads((store.root / (request.request_id + ".json")).read_text())
    assert record["journal_state"] == "COMPLETED"
    assert record["request_fingerprint"] == fingerprint(request, TargetProfile())


def test_matching_completed_request_rechecks_but_never_reexecutes(components):
    agent, request, backend, _ = components
    agent.execute(request)
    first_calls = len(backend.events)
    receipt = agent.execute(request)
    assert receipt["status"] == "SIMULATED_PASS"
    assert receipt["idempotent_recheck"] is True
    assert [e["call"] for e in backend.events[first_calls:]] == ["connect", "catalog_snapshot", "row_counts", "close"]
    assert sum(e["call"] == "execute_ddl" for e in backend.events) == 1


def test_completed_request_recheck_fails_if_rows_changed(components):
    agent, request, backend, _ = components
    agent.execute(request)
    backend.row_counts_override = {name: 0 for name in backend.expected["tables"]}
    backend.row_counts_override["stakeholder"] = 1
    receipt = agent.execute(request)
    assert receipt["status"] == "SIMULATED_FAIL"
    assert receipt["errors"][0]["code"] == "NOT_EMPTY"
    assert sum(e["call"] == "execute_ddl" for e in backend.events) == 1


@pytest.mark.parametrize("changes,code", [
    ({"operation": "INITIALIZE_LOOKUPS"}, "OPERATION_NOT_IMPLEMENTED"),
    ({"operation": "DROP_DATABASE"}, "INVALID_REQUEST"),
    ({"database_name": "another"}, "TARGET_NOT_CONFIGURED"),
    ({"target_profile_reference": "another"}, "TARGET_NOT_CONFIGURED"),
    ({"script_reference": "../../other.sql"}, "INVALID_REQUEST"),
    ({"script_sha256": "0" * 64}, "DIGEST_MISMATCH"),
    ({"design_sha256": "0" * 64}, "DIGEST_MISMATCH"),
])
def test_invalid_request_stops_before_recorded_connect(components, changes, code):
    agent, request, backend, _ = components
    with pytest.raises(AgentError) as caught:
        agent.execute(replace(request, **changes))
    assert caught.value.code == code
    assert backend.events == []


@pytest.mark.parametrize("key,value", [
    ("server", "wrong"), ("database", "wrong"), ("windows_user", r"OTHER\USER"),
    ("engine_major", 16), ("engine_major", "15"), ("is_localdb", False), ("transaction_count", 1),
])
def test_wrong_observed_target_never_reaches_execute(components, key, value):
    agent, request, backend, _ = components
    backend.identity[key] = value
    receipt = agent.execute(request)
    assert receipt["status"] == "SIMULATED_FAIL"
    assert receipt["errors"][0]["code"] == "TARGET_NOT_CONFIGURED"
    assert [e["call"] for e in backend.events] == ["connect", "close"]


def test_any_existing_object_stops_without_destructive_reset(components):
    agent, request, backend, _ = components
    backend.existing_objects = ["dbo.user_existing_table"]
    receipt = agent.execute(request)
    assert receipt["errors"][0]["code"] == "OBJECT_ALREADY_EXISTS"
    assert not any(e["call"] == "execute_ddl" for e in backend.events)


def test_schema_difference_distinguished_from_unknown_commit(components):
    agent, request, backend, _ = components
    backend.catalog_override = {"schema": "dbo", "tables": {}, "other_objects": []}
    receipt = agent.execute(request)
    assert receipt["errors"][0]["code"] == "SCHEMA_MISMATCH"
    assert receipt["outcome"] == "SIMULATED_APPLIED_VERIFICATION_FAILED"


@pytest.mark.parametrize("counts", [{}, {"stakeholder": 0}, {"stakeholder": False}, {"stakeholder": -1}])
def test_incomplete_or_invalid_counts_cannot_pass(components, counts):
    agent, request, backend, _ = components
    backend.row_counts_override = counts
    receipt = agent.execute(request)
    assert receipt["status"] == "SIMULATED_FAIL"
    assert receipt["errors"][0]["code"] == "NOT_EMPTY"


def test_execute_outcome_unknown_is_durable_and_never_replayed(components):
    agent, request, backend, store = components
    backend.fail_at = "execute_ddl"
    receipt = agent.execute(request)
    assert receipt["outcome"] == "UNKNOWN"
    record = json.loads((store.root / (request.request_id + ".json")).read_text())
    assert record["journal_state"] == "UNKNOWN"
    calls = len(backend.events)
    backend.fail_at = None
    with pytest.raises(AgentError, match="automatic replay"):
        agent.execute(request)
    assert len(backend.events) == calls


def test_crash_after_claim_is_unknown_without_connect(components):
    agent, request, backend, store = components
    assert store.claim(request, fingerprint(request, TargetProfile())) is None
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_reused_request_id_different_fingerprint_rejected(components):
    agent, request, backend, store = components
    store.claim(request, "0" * 64)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "REQUEST_CONFLICT"
    assert backend.events == []


def test_receipt_tampering_stops_before_connect(components):
    agent, request, backend, store = components
    agent.execute(request)
    path = store.root / (request.request_id + ".json")
    record = json.loads(path.read_text())
    record["receipt"]["target_identity"]["database"] = "another"
    path.write_text(json.dumps(record))
    backend.events.clear()
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_stage_cannot_be_switched_to_live():
    with pytest.raises(AgentError) as caught:
        StagePolicy(offline_only=False)
    assert caught.value.code == "STAGE_NOT_AUTHORIZED"


@pytest.mark.parametrize("payload", ["", "{", "null", "[]", '"text"'])
def test_incomplete_or_wrong_type_journal_cannot_replay(components, payload):
    agent, request, backend, store = components
    (store.root / (request.request_id + ".json")).write_text(payload)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_journal_claim_is_exclusive(components):
    _, request, _, store = components
    bound = fingerprint(request, TargetProfile())
    assert store.claim(request, bound) is None
    assert store.claim(request, bound)["journal_state"] == "IN_PROGRESS"


def test_identity_secret_extra_is_not_published(components):
    agent, request, backend, _ = components
    backend.identity["password"] = "never-publish-this"
    assert "never-publish-this" not in json.dumps(agent.execute(request))
