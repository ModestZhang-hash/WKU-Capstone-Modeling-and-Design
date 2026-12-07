"""Pure fake tests for the newly authorized live coordinator; no driver calls."""

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

import traceability_sql_agent.live_agent as module
from traceability_sql_agent.backend import BackendExecutionError
from traceability_sql_agent.baseline import AcceptedBaseline, DDL_SHA256, DESIGN_SHA256, SCRIPT_REFERENCE
from traceability_sql_agent.contracts import AgentError, SQLExecutionRequest, TargetProfile, fingerprint
from traceability_sql_agent.live_agent import LiveAuthorization, LiveSQLServerAgent
from traceability_sql_agent.store import ReceiptStore


PROJECT = Path(__file__).resolve().parents[2]
AUTH = hashlib.sha256(b"Human authorization fixture; fake tests only").hexdigest()


@pytest.fixture(scope="module")
def snapshot():
    return AcceptedBaseline(PROJECT).verify()


@pytest.fixture
def setup(tmp_path, monkeypatch, snapshot):
    import traceability_sql_agent.live_backend as native_module

    class CachedBaseline:
        def verify(self):
            return snapshot

    class FakeNative:
        """An admitted fake only because this test monkeypatches the class."""
        authorization_sha256 = AUTH

        def __init__(self):
            self.events = []
            p = TargetProfile()
            self.actual_identity = {
                "server": p.server, "database": p.database, "windows_user": p.windows_user,
                "engine_major": 15, "is_localdb": True, "transaction_count": 0,
                "evidence_kind": "SQL_SERVER_CATALOG", "engine_server_name": r"DELL\LOCALDB#123ABC",
                "localdb_instance_name": "CapstoneLocalDB",
                "localdb_pipe": r"np:\\.\pipe\LOCALDB#123ABC\tsql\query",
                "instance_correlation": "PHYSICAL_NAME_MATCHES_OBSERVED_PIPE",
            }
            self.existing = []
            self.catalog = deepcopy(snapshot.expected_catalog)
            self.counts = {name: 0 for name in snapshot.expected_catalog["tables"]}
            self.failure = None
            self.failure_exception = BackendExecutionError("NATIVE_FAILURE")
            self.scripts = []

        def _call(self, name):
            self.events.append({"call": name, "simulation": False})
            if self.failure == name:
                raise self.failure_exception

        def connect(self, profile):
            self._call("connect")
            return deepcopy(self.actual_identity)

        def identity(self):
            self._call("identity")
            return deepcopy(self.actual_identity)

        def list_objects(self):
            self._call("list_objects")
            return deepcopy(self.existing)

        def execute_ddl(self, script):
            self._call("execute_ddl")
            self.scripts.append(script)

        def catalog_snapshot(self, names):
            self._call("catalog_snapshot")
            return deepcopy(self.catalog)

        def row_counts(self, names):
            self._call("row_counts")
            return deepcopy(self.counts)

        def close(self):
            self._call("close")

    monkeypatch.setattr(module, "AcceptedBaseline", CachedBaseline)
    monkeypatch.setattr(native_module, "LivePyodbcBackend", FakeNative)
    backend = FakeNative()
    store = ReceiptStore(tmp_path / "journal", allowed_root=tmp_path)
    request = SQLExecutionRequest("live-coordination-fake", "PROVISION_EMPTY_SCHEMA", TargetProfile().reference,
                                  TargetProfile().database, SCRIPT_REFERENCE, DDL_SHA256, DESIGN_SHA256)
    agent = LiveSQLServerAgent(CachedBaseline(), TargetProfile(), backend, store, LiveAuthorization(AUTH))
    return agent, request, backend, store


def test_fixed_ddl_actual_receipt_and_clean_transaction_checks(setup, snapshot):
    agent, request, backend, store = setup
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_PASS"
    assert receipt["simulation"] is False
    assert receipt["database_activity"] == "EXECUTED"
    assert receipt["outcome"] == "VERIFIED_EMPTY"
    assert receipt["schema_evidence"]["evidence_kind"] == "SQL_SERVER_CATALOG"
    assert len(receipt["object_results"]) == 19
    assert len(receipt["row_counts"]) == 19
    assert set(receipt["row_counts"].values()) == {0}
    assert backend.scripts == [snapshot.ddl_bytes.decode("utf-8")]
    assert hashlib.sha256(backend.scripts[0].encode()).hexdigest() == DDL_SHA256
    assert [e["call"] for e in backend.events] == ["connect", "list_objects", "execute_ddl", "identity", "catalog_snapshot", "row_counts", "identity", "close"]
    assert receipt["target_identity"]["engine_server_name"] == backend.actual_identity["engine_server_name"]
    record = json.loads((store.root / (request.request_id + ".json")).read_text())
    assert record["journal_state"] == "COMPLETED"
    assert record["receipt_sha256"] == module._receipt_digest(receipt)


@pytest.mark.parametrize("changes", [
    {"authorization_evidence_sha256": ""}, {"authorization_evidence_sha256": "0" * 63},
    {"scope": "ALL_DATABASES"}, {"allow_connection": False}, {"allow_connection": 1},
    {"allow_approved_ddl": False}, {"allow_data_initialization": True},
    {"allow_business_dml": True}, {"allow_destructive_reset": True}, {"allow_test_agent": True},
])
def test_authorization_scope_cannot_be_broadened_or_implicitly_enabled(setup, changes):
    agent, request, backend, store = setup
    agent.authorization = replace(agent.authorization, **changes)
    with pytest.raises(AgentError, match="authorization|scope|evidence"):
        agent.execute(request)
    assert backend.events == []
    assert not list(store.root.glob("*.json"))


def test_backend_cannot_use_another_authorization(setup):
    agent, request, backend, _ = setup
    backend.authorization_sha256 = "0" * 64
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "STAGE_NOT_AUTHORIZED"
    assert backend.events == []


def test_recording_or_subclass_backend_never_admitted(setup):
    agent, request, backend, _ = setup
    class Derived(type(backend)):
        pass
    agent.backend = Derived()
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "STAGE_NOT_AUTHORIZED"
    assert agent.backend.events == []


@pytest.mark.parametrize("changes,code", [
    ({"operation": "INITIALIZE_LOOKUPS"}, "OPERATION_NOT_IMPLEMENTED"),
    ({"operation": "DROP_DATABASE"}, "OPERATION_NOT_IMPLEMENTED"),
    ({"target_profile_reference": "other"}, "TARGET_NOT_CONFIGURED"),
    ({"database_name": "master"}, "TARGET_NOT_CONFIGURED"),
    ({"script_reference": "../other.sql"}, "INVALID_REQUEST"),
    ({"script_sha256": "0" * 64}, "DIGEST_MISMATCH"),
    ({"design_sha256": "0" * 64}, "DIGEST_MISMATCH"),
])
def test_bad_request_stops_before_connect_and_claim(setup, changes, code):
    agent, request, backend, store = setup
    with pytest.raises(AgentError) as caught:
        agent.execute(replace(request, **changes))
    assert caught.value.code == code
    assert backend.events == []
    assert not list(store.root.glob("*.json"))


def test_no_profile_change_to_skip_tls_validation(setup):
    agent, request, backend, _ = setup
    agent.profile = replace(agent.profile, trust_server_certificate=True)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "TARGET_NOT_CONFIGURED"
    assert backend.events == []


@pytest.mark.parametrize("key,value", [
    ("server", "other"), ("database", "master"), ("windows_user", r"OTHER\WIN"),
    ("engine_major", 16), ("engine_major", "15"), ("is_localdb", 1),
    ("transaction_count", 1), ("evidence_kind", "RECORDING_DOUBLE"),
    ("engine_server_name", ""), ("localdb_pipe", None),
    ("localdb_instance_name", "MSSQLLocalDB"), ("instance_correlation", "UNVERIFIED"),
])
def test_wrong_identity_never_executes_ddl(setup, key, value):
    agent, request, backend, _ = setup
    backend.actual_identity[key] = value
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["outcome"] == "NOT_EXECUTED"
    assert receipt["errors"][0]["code"] == "TARGET_NOT_CONFIGURED"
    assert [e["call"] for e in backend.events] == ["connect", "close"]


@pytest.mark.parametrize("objects", [["dbo.existing"], {"unexpected": "mapping"}, None])
def test_existing_or_uncertain_target_never_overwritten(setup, objects):
    agent, request, backend, _ = setup
    backend.existing = objects
    receipt = agent.execute(request)
    assert receipt["outcome"] == "NOT_EXECUTED"
    assert receipt["errors"][0]["code"] == "OBJECT_ALREADY_EXISTS"
    assert backend.scripts == []


@pytest.mark.parametrize("unknown", [True, False])
def test_any_execution_exception_is_unknown_without_independent_proof(setup, unknown):
    agent, request, backend, store = setup
    backend.failure = "execute_ddl"
    backend.failure_exception = BackendExecutionError("NATIVE_FAILURE", outcome_unknown=unknown)
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["outcome"] == "UNKNOWN"
    assert not any(e["call"] == "catalog_snapshot" for e in backend.events)
    record = json.loads((store.root / (request.request_id + ".json")).read_text())
    assert record["journal_state"] == "UNKNOWN"
    calls = len(backend.events)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "OUTCOME_UNKNOWN"
    assert len(backend.events) == calls


def test_catalog_difference_is_applied_verification_failure(setup):
    agent, request, backend, _ = setup
    backend.catalog["tables"].pop(next(iter(backend.catalog["tables"])))
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["outcome"] == "APPLIED_VERIFICATION_FAILED"
    assert receipt["schema_evidence"]["comparison"] == "MISMATCH"
    assert receipt["errors"][0]["code"] == "SCHEMA_MISMATCH"
    assert not any(e["call"] == "row_counts" for e in backend.events)


@pytest.mark.parametrize("value", [1, -1, False, "0", None])
def test_no_seed_or_invalid_count_can_pass(setup, value):
    agent, request, backend, _ = setup
    backend.counts[next(iter(backend.counts))] = value
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["outcome"] == "APPLIED_VERIFICATION_FAILED"
    assert receipt["errors"][0]["code"] == "NOT_EMPTY"


@pytest.mark.parametrize("phase,outcome", [
    ("connect", "NOT_EXECUTED"), ("list_objects", "NOT_EXECUTED"),
    ("identity", "APPLIED_VERIFICATION_FAILED"), ("catalog_snapshot", "APPLIED_VERIFICATION_FAILED"),
    ("row_counts", "APPLIED_VERIFICATION_FAILED"), ("close", "APPLIED_VERIFICATION_FAILED"),
])
def test_failure_phase_never_looks_like_pass(setup, phase, outcome):
    agent, request, backend, _ = setup
    backend.failure = phase
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["outcome"] == outcome
    assert receipt["errors"]


def test_raw_driver_message_and_extra_fields_are_not_in_receipt(setup):
    agent, request, backend, _ = setup
    backend.actual_identity["password"] = "top-secret-credential"
    backend.events.append({"call": "connect", "connection_string": "PWD=top-secret-credential", "diagnostic": {
        "sqlstate": "08001", "native_codes": [-1], "message": "PWD=top-secret-credential"}})
    backend.failure = "execute_ddl"
    backend.failure_exception = RuntimeError("PWD=top-secret-credential")
    receipt = agent.execute(request)
    text = json.dumps(receipt)
    assert "top-secret-credential" not in text
    assert "connection_string" not in text
    assert receipt["backend_events"][0]["diagnostic"] == {"sqlstate": "08001", "native_codes": [-1]}
    assert receipt["outcome"] == "UNKNOWN"


def test_top_level_native_tls_diagnostics_remain_safe_and_visible(setup):
    agent, request, backend, _ = setup
    backend.events.append({"call": "connection_error", "category": "TLS_VALIDATION_FAILED",
                           "sqlstates": ["08001"], "native_codes": [-2146893019],
                           "raw": "secret-connection-details"})
    backend.failure = "connect"
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["backend_events"][0] == {"call": "connection_error", "diagnostic": {
        "category": "TLS_VALIDATION_FAILED", "sqlstates": ["08001"], "native_codes": [-2146893019]}}
    assert "secret-connection-details" not in json.dumps(receipt)


def test_trusted_success_is_rechecked_without_second_ddl(setup):
    agent, request, backend, _ = setup
    first = agent.execute(request)
    count = len(backend.events)
    second = agent.execute(request)
    assert first["status"] == second["status"] == "LIVE_PASS"
    assert second["idempotent_recheck"] is True
    assert second["current_invocation_activity"] == "READ_ONLY_RECHECK"
    assert len(backend.scripts) == 1
    assert [e["call"] for e in backend.events[count:]] == ["connect", "catalog_snapshot", "row_counts", "identity", "close"]


def test_failed_success_recheck_stops_all_later_replays(setup):
    agent, request, backend, _ = setup
    agent.execute(request)
    backend.counts[next(iter(backend.counts))] = 1
    failure = agent.execute(request)
    assert failure["status"] == "LIVE_FAIL"
    assert failure["outcome"] == "APPLIED_VERIFICATION_FAILED"
    calls = len(backend.events)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "REPLAY_REQUIRES_REVIEW"
    assert len(backend.events) == calls
    assert len(backend.scripts) == 1


@pytest.mark.parametrize("kind", ["tampered", "simulation", "wrong_authorization", "errors", "evidence"])
def test_untrustworthy_completed_receipt_stops_before_connect(setup, kind):
    agent, request, backend, store = setup
    agent.execute(request)
    path = store.root / (request.request_id + ".json")
    record = json.loads(path.read_text())
    if kind == "tampered":
        record["receipt"]["outcome"] = "forged"
    else:
        if kind == "simulation":
            record["receipt"]["simulation"] = True
        elif kind == "wrong_authorization":
            record["receipt"]["authorization_evidence_sha256"] = "0" * 64
        elif kind == "errors":
            record["receipt"]["errors"] = [{"code": "FAILED"}]
        elif kind == "evidence":
            record["receipt"]["schema_evidence"] = {}
        record["receipt_sha256"] = module._receipt_digest(record["receipt"])
    path.write_text(json.dumps(record))
    calls = len(backend.events)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "OUTCOME_UNKNOWN"
    assert len(backend.events) == calls
    assert len(backend.scripts) == 1


def test_crashed_in_progress_claim_is_not_replayed(setup):
    agent, request, backend, store = setup
    store.claim(request, fingerprint(request, TargetProfile()))
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "OUTCOME_UNKNOWN"
    assert backend.events == []


def test_changed_baseline_fails_before_native_connect(setup, monkeypatch, snapshot):
    agent, request, backend, _ = setup
    corrupt = replace(snapshot, ddl_bytes=snapshot.ddl_bytes + b"\n")
    monkeypatch.setattr(agent.baseline, "verify", lambda: corrupt)
    with pytest.raises(AgentError) as caught:
        agent.execute(request)
    assert caught.value.code == "DIGEST_MISMATCH"
    assert backend.events == []


def test_post_ddl_open_transaction_prevents_success(setup, monkeypatch):
    agent, request, backend, _ = setup
    original = backend.execute_ddl
    def open_transaction(script):
        original(script)
        backend.actual_identity["transaction_count"] = 1
    monkeypatch.setattr(backend, "execute_ddl", open_transaction)
    receipt = agent.execute(request)
    assert receipt["status"] == "LIVE_FAIL"
    assert receipt["outcome"] == "APPLIED_VERIFICATION_FAILED"
    assert receipt["errors"][0]["code"] == "TARGET_NOT_CONFIGURED"
    assert not any(e["call"] == "catalog_snapshot" for e in backend.events)
