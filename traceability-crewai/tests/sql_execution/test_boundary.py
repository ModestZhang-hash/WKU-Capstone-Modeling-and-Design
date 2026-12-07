"""Independent C4-A request, target, journal and evidence boundary checks.

Only the trusted Python recording double is exercised. No SQL is interpreted,
no database driver is imported here, and no database connection is opened.
"""

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

import traceability_sql_agent.baseline as baseline_module
from traceability_sql_agent.agent import SQLServerAgent
from traceability_sql_agent.backend import RecordingBackend
from traceability_sql_agent.baseline import AcceptedBaseline
from traceability_sql_agent.contracts import (
    AgentError, SQLExecutionRequest, StagePolicy, TargetProfile, fingerprint,
)
from traceability_sql_agent.handoff import prepare_request
from traceability_sql_agent.store import ReceiptStore


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def baseline():
    return AcceptedBaseline(PROJECT_ROOT)


@pytest.fixture(scope="module")
def snapshot(baseline):
    return baseline.verify()


@pytest.fixture(scope="module")
def sql_request(baseline):
    return prepare_request(baseline, "independent-sql_request")


def make_agent(baseline, snapshot, tmp_path, **backend_options):
    backend = RecordingBackend(snapshot.expected_catalog, **backend_options)
    store = ReceiptStore(tmp_path / "journal", allowed_root=tmp_path)
    agent = SQLServerAgent(baseline, TargetProfile(), backend, store)
    return agent, backend, store


@pytest.mark.parametrize("identifier", [
    "", "../escape", "a/b", "a\\b", "x" * 81,
    "CON", "nul", "AUX", "PRN", "COM1", "LPT9",
])
def test_unsafe_request_identifiers_are_rejected(sql_request, identifier):
    with pytest.raises(AgentError) as error:
        replace(sql_request, request_id=identifier)
    assert error.value.code == "INVALID_REQUEST"


@pytest.mark.parametrize("field", list(SQLExecutionRequest.__dataclass_fields__))
def test_each_design_contract_field_is_required(sql_request, field):
    value = sql_request.as_dict()
    del value[field]
    with pytest.raises(AgentError) as error:
        SQLExecutionRequest.from_dict(value)
    assert error.value.code == "INVALID_REQUEST"


def test_extra_fields_and_non_string_fields_are_rejected(sql_request):
    with pytest.raises(AgentError):
        SQLExecutionRequest.from_dict({**sql_request.as_dict(), "sql": "unapproved"})
    with pytest.raises(AgentError):
        replace(sql_request, database_name=1)
    with pytest.raises(AgentError):
        replace(sql_request, script_sha256="A" * 64)


@pytest.mark.parametrize("value", [False, 0, None, "true", 1])
def test_policy_cannot_be_changed_to_enable_live_activity(value):
    with pytest.raises(AgentError) as error:
        StagePolicy(offline_only=value)
    assert error.value.code == "STAGE_NOT_AUTHORIZED"


@pytest.mark.parametrize("field,value", [
    ("reference", "different-profile"), ("server", "remote.example"),
    ("database", "other_database"), ("windows_user", "OTHER\\USER"),
    ("driver", "ODBC Driver 17 for SQL Server"),
    ("authentication", "sql"), ("encrypt", False),
    ("trust_server_certificate", True), ("engine_major", 16),
    ("is_localdb", False), ("data_directory", "C:/elsewhere/"),
    ("encrypt", 1), ("trust_server_certificate", 0),
    ("engine_major", 15.0), ("is_localdb", 1),
])
def test_every_approved_target_attribute_is_locked(
    baseline, snapshot, sql_request, tmp_path, field, value,
):
    agent, backend, store = make_agent(baseline, snapshot, tmp_path)
    agent.profile = replace(TargetProfile(), **{field: value})
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "TARGET_NOT_CONFIGURED"
    assert backend.events == []
    assert list(store.root.iterdir()) == []


@pytest.mark.parametrize("field,value,code", [
    ("operation", "INITIALIZE_LOOKUPS", "OPERATION_NOT_IMPLEMENTED"),
    ("operation", "DROP_DATABASE", "INVALID_REQUEST"),
    ("script_reference", "../schema.sql", "INVALID_REQUEST"),
    ("target_profile_reference", "other", "TARGET_NOT_CONFIGURED"),
    ("database_name", "OtherDatabase", "TARGET_NOT_CONFIGURED"),
    ("script_sha256", "0" * 64, "DIGEST_MISMATCH"),
    ("design_sha256", "0" * 64, "DIGEST_MISMATCH"),
])
def test_unapproved_request_is_rejected_before_any_backend_call(
    baseline, snapshot, sql_request, tmp_path, field, value, code,
):
    agent, backend, store = make_agent(baseline, snapshot, tmp_path)
    with pytest.raises(AgentError) as error:
        agent.execute(replace(sql_request, **{field: value}))
    assert error.value.code == code
    assert backend.events == []
    assert list(store.root.iterdir()) == []


@pytest.mark.parametrize("changed_relative", [
    "artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json",
    "artifacts/code/20261019_offline_r001/sql/schema.sql",
    "application/traceability_app/common.py",
])
def test_changed_accepted_source_bytes_block_execution_without_editing_baseline(
    baseline, snapshot, sql_request, tmp_path, monkeypatch, changed_relative,
):
    # The real accepted files remain untouched: only the read adapter returns
    # different bytes for the selected input in this isolated test.
    original_read = baseline_module._read_bound

    def changed_read(root, relative):
        data = original_read(root, relative)
        return data + b"\n" if relative == changed_relative else data

    monkeypatch.setattr(baseline_module, "_read_bound", changed_read)
    agent, backend, store = make_agent(baseline, snapshot, tmp_path)
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "DIGEST_MISMATCH"
    assert backend.events == []
    assert list(store.root.iterdir()) == []


def test_forged_recording_marker_does_not_authorize_a_backend(
    baseline, snapshot, sql_request, tmp_path,
):
    class ForgedBackend:
        kind = "recording"
        invoked = False

        def connect(self, profile):
            self.invoked = True
            raise AssertionError("An unsafe backend must never be called")

    agent, _, _ = make_agent(baseline, snapshot, tmp_path)
    forged = ForgedBackend()
    agent.backend = forged
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "STAGE_NOT_AUTHORIZED"
    assert forged.invoked is False


def test_subclass_cannot_override_the_trusted_recording_backend(
    baseline, snapshot, sql_request, tmp_path,
):
    class UnsafeSubclass(RecordingBackend):
        def connect(self, profile):
            raise AssertionError("Subclass code must not be called")

    agent, _, _ = make_agent(baseline, snapshot, tmp_path)
    agent.backend = UnsafeSubclass(snapshot.expected_catalog)
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "STAGE_NOT_AUTHORIZED"


@pytest.mark.parametrize("field,value", [
    ("server", "unexpected"), ("database", "unexpected"),
    ("windows_user", "unexpected"), ("engine_major", 16),
    ("is_localdb", False), ("transaction_count", 1),
    ("engine_major", True),
])
def test_observed_identity_must_match_before_recorded_ddl(
    baseline, snapshot, sql_request, tmp_path, field, value,
):
    agent, backend, _ = make_agent(baseline, snapshot, tmp_path)
    backend.identity[field] = value
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["errors"][0]["code"] == "TARGET_NOT_CONFIGURED"
    assert "execute_ddl" not in [event["call"] for event in backend.events]


def test_existing_objects_are_reported_without_reset(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, backend, _ = make_agent(
        baseline, snapshot, tmp_path, existing_objects=["dbo.unrelated_view"],
    )
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["errors"][0]["code"] == "OBJECT_ALREADY_EXISTS"
    assert [event["call"] for event in backend.events] == ["connect", "list_objects", "close"]


@pytest.mark.parametrize("case", ["missing", "extra", "negative", "bool", "nonzero", "text"])
def test_zero_count_evidence_requires_exact_table_set_and_integer_zero(
    baseline, snapshot, sql_request, tmp_path, case,
):
    names = list(snapshot.expected_catalog["tables"])
    counts = {name: 0 for name in names}
    if case == "missing":
        del counts[names[0]]
    elif case == "extra":
        counts["unapproved"] = 0
    else:
        counts[names[0]] = {"negative": -1, "bool": False, "nonzero": 1, "text": "0"}[case]
    agent, _, _ = make_agent(baseline, snapshot, tmp_path, row_counts_override=counts)
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["errors"][0]["code"] == "NOT_EMPTY"
    assert result["outcome"] == "SIMULATED_APPLIED_VERIFICATION_FAILED"


def test_schema_difference_cannot_pass_from_matching_table_count(
    baseline, snapshot, sql_request, tmp_path,
):
    wrong = deepcopy(snapshot.expected_catalog)
    first = next(iter(wrong["tables"].values()))
    first["primary_key"]["columns"].reverse()
    first["columns"][next(iter(first["columns"]))]["nullable"] = True
    agent, _, _ = make_agent(baseline, snapshot, tmp_path, catalog_override=wrong)
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["errors"][0]["code"] == "SCHEMA_MISMATCH"
    assert result["schema_evidence"]["differences"]


def test_success_is_labeled_simulated_and_exact_bytes_are_recorded(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, backend, _ = make_agent(baseline, snapshot, tmp_path)
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_PASS"
    assert result["simulation"] is True
    assert result["database_activity"] == "NOT_RUN"
    assert len(result["object_results"]) == 19
    assert set(result["row_counts"].values()) == {0}
    execution = [event for event in backend.events if event["call"] == "execute_ddl"]
    assert len(execution) == 1
    assert execution[0]["script_sha256"] == hashlib.sha256(snapshot.ddl_bytes).hexdigest()
    assert all(item["status"] == "SIMULATED_VERIFIED_EMPTY" for item in result["object_results"])


def test_duplicate_success_rechecks_evidence_without_reapplying_ddl(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, backend, _ = make_agent(baseline, snapshot, tmp_path)
    assert agent.execute(sql_request)["status"] == "SIMULATED_PASS"
    backend.events.clear()
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_PASS"
    assert result["idempotent_recheck"] is True
    assert [event["call"] for event in backend.events] == [
        "connect", "catalog_snapshot", "row_counts", "close",
    ]


def test_stale_success_cannot_hide_changed_catalog(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, backend, _ = make_agent(baseline, snapshot, tmp_path)
    assert agent.execute(sql_request)["status"] == "SIMULATED_PASS"
    backend.events.clear()
    backend.catalog_override = {"schema": "dbo", "tables": {}, "other_objects": []}
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["errors"][0]["code"] == "SCHEMA_MISMATCH"
    assert "execute_ddl" not in [event["call"] for event in backend.events]


@pytest.mark.parametrize("kind", ["empty", "invalid_json", "array", "null", "in_progress"])
def test_crashed_or_malformed_journal_never_replays(
    baseline, snapshot, sql_request, tmp_path, kind,
):
    agent, backend, store = make_agent(baseline, snapshot, tmp_path)
    path = store.root / (sql_request.request_id + ".json")
    if kind == "in_progress":
        store.claim(sql_request, fingerprint(sql_request, TargetProfile()))
    else:
        path.write_text({"empty": "", "invalid_json": "{", "array": "[]", "null": "null"}[kind], encoding="utf-8")
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_same_id_cannot_be_rebound_to_another_request(sql_request, tmp_path):
    store = ReceiptStore(tmp_path / "journal", allowed_root=tmp_path)
    store.claim(sql_request, fingerprint(sql_request, TargetProfile()))
    changed = replace(sql_request, database_name="another_database")
    with pytest.raises(AgentError) as error:
        store.claim(changed, fingerprint(changed, TargetProfile()))
    assert error.value.code == "REQUEST_CONFLICT"


@pytest.mark.parametrize("field,value", [
    ("status", "PASS"), ("request_id", "another-sql_request"),
    ("script_sha256", "0" * 64), ("database_activity", "PASS"),
])
def test_tampered_receipt_is_rejected_before_backend_calls(
    baseline, snapshot, sql_request, tmp_path, field, value,
):
    agent, backend, store = make_agent(baseline, snapshot, tmp_path)
    assert agent.execute(sql_request)["status"] == "SIMULATED_PASS"
    path = store.root / (sql_request.request_id + ".json")
    record = json.loads(path.read_text(encoding="utf-8"))
    record["receipt"][field] = value
    path.write_text(json.dumps(record), encoding="utf-8")
    backend.events.clear()
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_execute_failure_unknown_cannot_be_automatically_retried(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, backend, store = make_agent(baseline, snapshot, tmp_path, fail_at="execute_ddl")
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["outcome"] == "UNKNOWN"
    record = json.loads((store.root / (sql_request.request_id + ".json")).read_text(encoding="utf-8"))
    assert record["journal_state"] == "UNKNOWN"
    backend.fail_at = None
    backend.events.clear()
    with pytest.raises(AgentError) as error:
        agent.execute(sql_request)
    assert error.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_close_failure_never_leaves_a_success_receipt(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, _, _ = make_agent(baseline, snapshot, tmp_path, fail_at="close")
    result = agent.execute(sql_request)
    assert result["status"] == "SIMULATED_FAIL"
    assert result["outcome"] == "UNKNOWN"
    assert result["errors"][-1]["code"] == "CLOSE_FAILED"


def test_target_identity_does_not_publish_extra_credentials(
    baseline, snapshot, sql_request, tmp_path,
):
    agent, backend, store = make_agent(baseline, snapshot, tmp_path)
    backend.identity["password"] = "DO_NOT_PUBLISH_IDENTITY_SECRET"
    result = agent.execute(sql_request)
    serialized = json.dumps(result)
    journal = (store.root / (sql_request.request_id + ".json")).read_text(encoding="utf-8")
    assert "DO_NOT_PUBLISH_IDENTITY_SECRET" not in serialized
    assert "DO_NOT_PUBLISH_IDENTITY_SECRET" not in journal
