"""File, process, connection and session doubles; no native database operations."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from traceability_localdb_runtime import catalog_workflow as w
from traceability_sql_agent.backend import BackendExecutionError
from traceability_sql_agent.contracts import AgentError


PIPE = r"np:\\.\pipe\LOCALDB#ABCD1234\tsql\query"
INSTANCE = {"name": "CapstoneLocalDB", "owner": r"DELL\WIN", "version": "15.0.4382.1",
    "state": "Running", "pipe": PIPE}
IDENTITY = {"server": r"(localdb)\CapstoneLocalDB", "database": "CapstoneTraceability",
    "windows_user": r"DELL\WIN", "engine_major": 15, "is_localdb": True,
    "transaction_count": 0, "evidence_kind": "SQL_SERVER_CATALOG", "engine_server_name": r"DELL\LOCALDB#ABCD1234"}


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def evidence(tmp_path):
    prior = tmp_path / w.PRIOR_STAGE
    put(prior / "inputs/authorization.json", {"scope": "retained human authorization"})
    old_digest = sha(prior / "inputs/authorization.json")
    put(prior / "environment/localdb_instance.json", {**INSTANCE, "authorization_sha256": old_digest})
    result = {"status": "LIVE_FAIL", "simulation": False, "ddl_execution": "APPLIED_VERIFICATION_FAILED",
        "database_created": True, "data_initialization": "NOT_RUN", "business_dml": "NOT_RUN", "test_agent": "NOT_RUN",
        "authorization_sha256": old_digest}
    receipt = {"status": "LIVE_FAIL", "simulation": False, "outcome": "APPLIED_VERIFICATION_FAILED",
        "database_activity": "EXECUTED", "script_sha256": w.DDL_SHA256, "design_sha256": w.DESIGN_SHA256,
        "authorization_evidence_sha256": old_digest, "post_ddl_identity": IDENTITY,
        "errors": [{"code": "CATALOG_READ_FAILED", "phase": "STRUCTURE_VERIFICATION"}],
        "backend_events": [{"call": "execute_ddl", "submission": "ATTEMPTED", "script_sha256": w.DDL_SHA256},
            {"call": "execute_ddl_result", "outcome": "BATCH_RESULTS_CONSUMED"}, {"call": "close"}]}
    put(prior / "live_result.json", result)
    put(prior / "handoff/live_receipt.json", receipt)
    put(prior / "live_run_claim.json", {"state": "STOPPED_REVIEW_REQUIRED", "authorization_sha256": old_digest,
        "result_sha256": sha(prior / "live_result.json")})
    files = [path for path in prior.rglob("*") if path.is_file()]
    put(prior / "file_manifest.json", {"files": [{"path": path.relative_to(prior).as_posix(),
        "size_bytes": path.stat().st_size, "sha256": sha(path)} for path in files]})
    output = tmp_path / w.CURRENT_STAGE
    authorization = {"stage": "LOCALDB_CATALOG_READONLY", "prior_stage_reference": w.PRIOR_STAGE,
        "target": w._target(), **w.FLAGS, "prior_result_sha256": sha(prior / "live_result.json"),
        "prior_receipt_sha256": sha(prior / "handoff/live_receipt.json")}
    authorization_path = output / "inputs/authorization.json"
    put(authorization_path, authorization)
    for relative in w.REQUIRED_SOURCES:
        source = tmp_path / relative
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("pure fake source\n")
    readiness = {"status": "PASS", "source_unchanged": True,
        "guards": {"installed": True, "pyodbc_connect_replaced": True,
            "blocked_attempts": {key: 0 for key in ["native_odbc_connect", "sqlite_connect", "network_connect", "database_process"]}},
        "source_hashes_after": {relative: sha(tmp_path / relative) for relative in w.REQUIRED_SOURCES}}
    for mode in ("diagnose", "verify"):
        put(output / "validation" / mode / "test_results.json", readiness)
    return SimpleNamespace(project=tmp_path, prior=prior, output=output, authorization=authorization,
        authorization_path=authorization_path, readiness=readiness, receipt=receipt, result=result)


def invoke(evidence, mode="verify"):
    if mode == "verify" and not getattr(evidence, "diagnostic_fixture_ready", False):
        retained_diagnosis(evidence)
    return w.inspect_catalog(evidence.project, evidence.output, evidence.authorization_path, mode=mode)


def retained_diagnosis(evidence):
    digest = sha(evidence.authorization_path)
    result = {"status": "READONLY_FAIL", "mode": "diagnose", "simulation": False,
        "connection_closed": True, "authorization_sha256": digest,
        "errors": [{"code": "CATALOG_READ_FAILED"}], **{key: "NOT_RUN" for key in (
            "database_creation", "ddl_execution", "data_initialization", "business_dml", "test_agent", "row_count_verification")}}
    columns = [{"name": f"Column{i}"} for i in range(12)]
    columns[9] = {"name": "seed_value", "python_type": "<class 'bytearray'>"}
    events = [{"marker": "IDENTITY", "status": "PASS"}, {"marker": "TABLES", "status": "PASS", "row_count": 19},
        {"marker": "COLUMNS", "status": "FAIL", "phase": "fetch", "mode": "diagnose",
            "exception_type": "ProgrammingError", "source_sha256": w.ORIGINAL_COLUMNS_SHA256,
            "query_sha256": w.ORIGINAL_COLUMNS_SHA256, "diagnostic": {"sqlstates": ["HY106"]},
            "columns": columns, "message": "ODBC SQL type -16 is not yet supported. column-index=9 type=-16 | HY106"},
        {"marker": "CONNECTION_CLOSE", "status": "PASS"}]
    result_path = evidence.output / "diagnose_result.json"
    event_path = evidence.output / "diagnose/query_diagnostics.json"
    put(result_path, result)
    put(event_path, events)
    put(evidence.output / "diagnose_run_claim.json", {"state": "STOPPED_REVIEW_REQUIRED", "mode": "diagnose",
        "authorization_sha256": digest, "result_sha256": sha(result_path)})
    put(evidence.output / "inputs/correction.json", {"diagnostic_events_sha256": sha(event_path),
        "diagnose_result_sha256": sha(result_path), "repair": "CAST_IDENTITY_METADATA_TO_BIGINT",
        "source_query_sha256": w.ORIGINAL_COLUMNS_SHA256})
    evidence.diagnostic_fixture_ready = True


@pytest.fixture
def native(evidence, monkeypatch):
    state = SimpleNamespace(calls=[], identity=deepcopy(IDENTITY), catalog={"schema": "dbo", "tables": {
        f"Table{index:02d}": {} for index in range(19)}, "other_objects": []}, counts=None, fail=None, close_fail=False)

    class Bootstrap:
        instance_started = False
        events = []
        validate_instance = staticmethod(w.ReusingLocalDBBootstrap.validate_instance)
        def __init__(self, authorization_sha256):
            state.calls.append("bootstrap")
        def prepare_existing_instance(self, prior):
            state.calls.append("inspect_instance")
            return INSTANCE

    class Connection:
        def close(self):
            state.calls.append("close_connection")
    state.connection = Connection()

    class Session:
        events = []
        def identity(self):
            state.calls.append("identity")
            return deepcopy(state.identity)
        def catalog_snapshot(self, names):
            state.calls.append("catalog")
            if state.fail == "catalog":
                raise BackendExecutionError("CATALOG_READ_FAILED", outcome_unknown=False)
            return deepcopy(state.catalog)
        def row_counts(self, names):
            state.calls.append("row_counts")
            return dict.fromkeys(names, 0) if state.counts is None else state.counts
        def close(self):
            state.calls.append("close_session")
            if state.close_fail:
                raise RuntimeError("secret native close text")

    def connect(profile):
        state.calls.append("connect")
        if state.fail == "connect":
            raise RuntimeError("secret native connect text")
        return state.connection

    def new_session(connection, profile, **kwargs):
        state.calls.append("session_" + kwargs["mode"])
        if state.fail == "construct":
            raise RuntimeError("secret session text")
        return Session()

    monkeypatch.setattr(w, "ReusingLocalDBBootstrap", Bootstrap)
    monkeypatch.setattr(w.b, "current_windows_user", lambda: r"DELL\WIN")
    monkeypatch.setattr(w, "_native_connection", connect)
    monkeypatch.setattr(w, "_new_session", new_session)
    expected = deepcopy(state.catalog)
    monkeypatch.setattr(w, "AcceptedBaseline", lambda project: SimpleNamespace(verify=lambda: SimpleNamespace(
        expected_catalog=expected, evidence={"status": "VERIFIED_READ_ONLY"})))
    return state


def test_authorized_verification_collects_then_counts_and_closes(evidence, native):
    assert invoke(evidence) == 0
    assert native.calls == ["bootstrap", "inspect_instance", "connect", "session_fixed", "identity", "catalog",
        "row_counts", "identity", "close_session"]
    result = json.loads((evidence.output / "verify_result.json").read_bytes())
    assert result["status"] == "READONLY_VERIFICATION_PASS"
    assert result["row_count_verification"] == "ALL_19_TABLES_EMPTY"
    assert result["ddl_execution"] == result["database_creation"] == "NOT_RUN"
    assert result["connection_closed"] is True
    claim = json.loads((evidence.output / "verify_run_claim.json").read_bytes())
    assert claim["state"] == "COMPLETED" and claim["result_sha256"] == sha(evidence.output / "verify_result.json")


def test_diagnosis_never_issues_row_counts(evidence, native):
    assert invoke(evidence, "diagnose") == 0
    assert "session_diagnose" in native.calls
    assert "row_counts" not in native.calls
    assert native.calls[-1] == "close_session"
    assert json.loads((evidence.output / "diagnose_result.json").read_bytes())["status"] == "READONLY_DIAGNOSIS_COMPLETED"


def test_first_catalog_error_stops_diagnosis_and_retains_failure(evidence, native):
    native.fail = "catalog"
    assert invoke(evidence, "diagnose") == 1
    assert native.calls[-2:] == ["catalog", "close_session"]
    assert native.calls.count("identity") == 1 and "row_counts" not in native.calls
    result = json.loads((evidence.output / "diagnose_result.json").read_bytes())
    assert result["errors"][0]["code"] == "CATALOG_READ_FAILED"
    assert result["connection_closed"] is True


def test_schema_mismatch_saves_actual_and_never_counts(evidence, native):
    native.catalog["other_objects"] = ["dbo.Unapproved:V"]
    assert invoke(evidence) == 1
    assert "row_counts" not in native.calls
    assert (evidence.output / "verify/actual_catalog.json").is_file()
    comparison = json.loads((evidence.output / "verify/structure_comparison.json").read_bytes())
    assert comparison["status"] == "FAIL" and comparison["differences"]


@pytest.mark.parametrize("counts", [{}, {"Table00": 0}, {f"Table{i:02d}": (1 if i == 0 else 0) for i in range(19)},
    {f"Table{i:02d}": False for i in range(19)}])
def test_missing_nonzero_or_boolean_counts_do_not_pass(evidence, native, counts):
    native.counts = counts
    assert invoke(evidence) == 1
    result = json.loads((evidence.output / "verify_result.json").read_bytes())
    assert result["errors"][0]["code"] == "TABLES_NOT_EMPTY"
    assert native.calls.count("identity") == 1


@pytest.mark.parametrize("field,value", [("database", "master"), ("engine_major", 16), ("engine_major", True),
    ("is_localdb", 1), ("transaction_count", 1), ("transaction_count", False),
    ("windows_user", r"OTHER\USER"), ("engine_server_name", r"DELL\LOCALDB#OTHER"),
    ("evidence_kind", "RECORDING_DOUBLE")])
def test_identity_rejection_stops_before_catalog(evidence, native, field, value):
    native.identity[field] = value
    assert invoke(evidence) == 1
    assert "catalog" not in native.calls and native.calls[-1] == "close_session"


@pytest.mark.parametrize("failure", ["connect", "construct"])
def test_native_failure_one_attempt_no_raw_text(evidence, native, failure):
    native.fail = failure
    assert invoke(evidence) == 1
    assert native.calls.count("connect") == 1 and "catalog" not in native.calls
    text = (evidence.output / "verify_result.json").read_text()
    assert "secret" not in text
    if failure == "construct":
        assert native.calls[-1] == "close_connection"


def test_close_failure_downgrades_an_otherwise_pass(evidence, native):
    native.close_fail = True
    assert invoke(evidence) == 1
    result = json.loads((evidence.output / "verify_result.json").read_bytes())
    assert result["status"] == "READONLY_FAIL" and result["connection_closed"] is False
    assert result["errors"][-1]["code"] == "CONNECTION_CLOSE_FAILED"


def test_exclusive_claim_blocks_second_mode_attempt(evidence, native):
    assert invoke(evidence) == 0
    native.calls.clear()
    with pytest.raises(FileExistsError):
        invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("flag", list(w.FLAGS))
def test_opposite_scope_flag_is_rejected_before_native(evidence, native, flag):
    evidence.authorization[flag] = not w.FLAGS[flag]
    put(evidence.authorization_path, evidence.authorization)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("flag", list(w.FLAGS))
def test_numeric_scope_flag_is_not_a_boolean_authorization(evidence, native, flag):
    evidence.authorization[flag] = int(w.FLAGS[flag])
    put(evidence.authorization_path, evidence.authorization)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


def test_wrong_windows_process_account_never_connects(evidence, native, monkeypatch):
    monkeypatch.setattr(w.b, "current_windows_user", lambda: r"OTHER\USER")
    assert invoke(evidence) == 1
    assert "connect" not in native.calls


@pytest.mark.parametrize("relative", list(w.REQUIRED_SOURCES))
def test_source_change_after_readiness_rejected_before_native(evidence, native, relative):
    (evidence.project / relative).write_text("changed")
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("counter", ["native_odbc_connect", "sqlite_connect", "network_connect", "database_process"])
def test_guard_attempt_rejects_readiness(evidence, native, counter):
    evidence.readiness["guards"]["blocked_attempts"][counter] = 1
    put(evidence.output / "validation/verify/test_results.json", evidence.readiness)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("path", ["live_result.json", "handoff/live_receipt.json", "inputs/authorization.json",
    "environment/localdb_instance.json", "live_run_claim.json"])
def test_changed_historical_bytes_are_never_repaired_or_replayed(evidence, native, path):
    candidate = evidence.prior / path
    candidate.write_text(candidate.read_text() + " ")
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("key,value", [("stage", "LOCALDB_LIVE_EMPTY_SCHEMA_RESUME"),
    ("prior_stage_reference", "artifacts/database/20261020_localdb_live_r001")])
def test_wrong_stage_or_predecessor_rejected(evidence, native, key, value):
    evidence.authorization[key] = value
    put(evidence.authorization_path, evidence.authorization)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


def test_invalid_mode_and_output_rejected(evidence, native):
    with pytest.raises(AgentError): invoke(evidence, "provision")
    with pytest.raises(AgentError):
        w.inspect_catalog(evidence.project, evidence.prior, evidence.authorization_path, mode="verify")
    assert native.calls == []


def refresh_correction(evidence):
    result_path = evidence.output / "diagnose_result.json"
    event_path = evidence.output / "diagnose/query_diagnostics.json"
    claim_path = evidence.output / "diagnose_run_claim.json"
    correction_path = evidence.output / "inputs/correction.json"
    claim = json.loads(claim_path.read_bytes())
    claim["result_sha256"] = sha(result_path)
    put(claim_path, claim)
    correction = json.loads(correction_path.read_bytes())
    correction.update(diagnose_result_sha256=sha(result_path), diagnostic_events_sha256=sha(event_path))
    put(correction_path, correction)


def test_native_diagnosis_is_required_before_any_fixed_verification_claim(evidence, native):
    with pytest.raises(AgentError):
        w.inspect_catalog(evidence.project, evidence.output, evidence.authorization_path, mode="verify")
    assert native.calls == []
    assert not (evidence.output / "verify_run_claim.json").exists()


@pytest.mark.parametrize("key,value", [("status", "READONLY_DIAGNOSIS_COMPLETED"), ("mode", "verify"),
    ("simulation", 0), ("connection_closed", False), ("authorization_sha256", "0" * 64),
    ("ddl_execution", "EXECUTED"), ("business_dml", "RUN"), ("errors", [{"code": "OTHER_ERROR"}])])
def test_wrong_diagnosis_state_rejected_even_with_refreshed_hashes(evidence, native, key, value):
    retained_diagnosis(evidence)
    path = evidence.output / "diagnose_result.json"
    value_json = json.loads(path.read_bytes())
    value_json[key] = value
    put(path, value_json)
    refresh_correction(evidence)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("key,value", [("phase", "execute"), ("status", "PASS"), ("mode", "fixed"),
    ("exception_type", "Error"), ("diagnostic", {"sqlstates": ["42000"]}),
    ("source_sha256", "0" * 64), ("query_sha256", "0" * 64),
    ("message", "column-index=10 type=-16"), ("message", "column-index=9 type=-150")])
def test_unrelated_native_failure_cannot_enable_the_repair(evidence, native, key, value):
    retained_diagnosis(evidence)
    path = evidence.output / "diagnose/query_diagnostics.json"
    events = json.loads(path.read_bytes())
    events[2][key] = value
    put(path, events)
    refresh_correction(evidence)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("change", ["wrong_column", "wrong_python_type", "extra_query", "close_failed", "wrong_table_count"])
def test_diagnostic_shape_and_closed_readonly_query_order_are_required(evidence, native, change):
    retained_diagnosis(evidence)
    path = evidence.output / "diagnose/query_diagnostics.json"
    events = json.loads(path.read_bytes())
    if change == "wrong_column": events[2]["columns"][9]["name"] = "increment_value"
    elif change == "wrong_python_type": events[2]["columns"][9]["python_type"] = "<class 'int'>"
    elif change == "extra_query": events.insert(3, {"marker": "ROW_COUNT:Artifact", "status": "PASS"})
    elif change == "close_failed": events[3]["status"] = "FAIL"
    else: events[1]["row_count"] = 18
    put(path, events)
    refresh_correction(evidence)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("file", ["diagnose_result.json", "diagnose/query_diagnostics.json", "diagnose_run_claim.json"])
def test_changed_diagnosis_bytes_do_not_match_the_pinned_repair(evidence, native, file):
    retained_diagnosis(evidence)
    path = evidence.output / file
    if file == "diagnose_run_claim.json":
        claim = json.loads(path.read_bytes())
        claim["state"] = "IN_PROGRESS"
        put(path, claim)
    else: path.write_text(path.read_text() + " ")
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []


@pytest.mark.parametrize("key,value", [("repair", "IGNORE_IDENTITY_METADATA"), ("source_query_sha256", "0" * 64),
    ("diagnostic_events_sha256", "0" * 64), ("diagnose_result_sha256", "0" * 64)])
def test_unapproved_or_unbound_repair_is_rejected(evidence, native, key, value):
    retained_diagnosis(evidence)
    path = evidence.output / "inputs/correction.json"
    correction = json.loads(path.read_bytes())
    correction[key] = value
    put(path, correction)
    with pytest.raises(AgentError): invoke(evidence)
    assert native.calls == []
