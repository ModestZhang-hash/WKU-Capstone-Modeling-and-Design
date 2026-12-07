"""Pure retained-file, process and coordinator doubles for the reviewed resume."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from traceability_localdb_runtime import bootstrap as b
from traceability_localdb_runtime import resume as r
from traceability_sql_agent.contracts import AgentError


PIPE = r"np:\\.\pipe\LOCALDB#ABCD1234\tsql\query"
INSTANCE = {"name": "CapstoneLocalDB", "owner": r"DELL\WIN", "version": "15.0.4382.1",
    "state": "Running", "pipe": PIPE, "authorization_sha256": ""}


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def evidence(tmp_path):
    project = tmp_path
    prior = project / r.PRIOR_STAGE
    auth_path = prior / "inputs/authorization.json"
    put(auth_path, {"prior": "human approval"})
    digest = sha(auth_path)
    instance = {**INSTANCE, "authorization_sha256": digest}
    put(prior / "environment/localdb_instance.json", instance)
    result = {"status": "LIVE_FAIL", "simulation": False, "instance_created": True,
        "instance_started": True, "master_connected": True, "master_identity_verified": True,
        "database_creation_attempted": False, "database_created": False,
        "ddl_execution": "NOT_ATTEMPTED", "data_initialization": "NOT_RUN",
        "business_dml": "NOT_RUN", "test_agent": "NOT_RUN", "authorization_sha256": digest,
        "errors": [{"code": "TARGET_PERMISSIONS_INCOMPLETE"}]}
    put(prior / "live_result.json", result)
    put(prior / "live_run_claim.json", {"state": "STOPPED_REVIEW_REQUIRED",
        "authorization_sha256": digest, "result_sha256": sha(prior / "live_result.json")})
    events = [{"operation": "LOCALDB_UTILITY", "arguments": args, "state": "COMPLETED", "exit_code": 0}
        for args in [["create", "CapstoneLocalDB", "15.0"], ["start", "CapstoneLocalDB"]]]
    put(prior / "environment/bootstrap_events.json", events)
    files = [auth_path, prior / "environment/localdb_instance.json", prior / "live_result.json",
        prior / "live_run_claim.json", prior / "environment/bootstrap_events.json"]
    put(prior / "file_manifest.json", {"files": [{"path": p.relative_to(prior).as_posix(),
        "size_bytes": p.stat().st_size, "sha256": sha(p)} for p in files]})
    output = project / r.CURRENT_STAGE
    for folder in ["inputs", "environment", "handoff", "validation/readiness"]:
        (output / folder).mkdir(parents=True)
    authorization = {"stage": "LOCALDB_LIVE_EMPTY_SCHEMA_RESUME", "prior_stage_reference": r.PRIOR_STAGE,
        "prior_instance_evidence_sha256": sha(prior / "environment/localdb_instance.json"),
        "target": {"instance": "CapstoneLocalDB", "server": r"(localdb)\CapstoneLocalDB",
            "database": "CapstoneTraceability", "windows_user": r"DELL\WIN", "engine_major": 15,
            "data_directory": "D:/WKU_CIS/Capstone/runtime/localdb/"},
        "allow_existing_instance_reuse": True, "allow_start_if_stopped": True,
        "allow_create_database_if_absent": True, "allow_exact_approved_ddl": True,
        "allow_data_initialization": False, "allow_business_dml": False,
        "allow_test_agent": False, "allow_reset_or_delete": False, "allow_tls_fallback": False}
    authorization_path = output / "inputs/authorization.json"
    put(authorization_path, authorization)
    for relative in r.REQUIRED_SOURCES:
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("pure fake source\n")
    readiness = {"status": "PASS", "source_unchanged": True,
        "guards": {"installed": True, "pyodbc_connect_replaced": True, "blocked_attempts": {
            key: 0 for key in ["native_odbc_connect", "sqlite_connect", "network_connect", "database_process"]}},
        "source_hashes_after": {relative: sha(project / relative) for relative in r.REQUIRED_SOURCES}}
    put(output / "validation/readiness/test_results.json", readiness)
    return SimpleNamespace(project=project, prior=prior, output=output, authorization=authorization,
        authorization_path=authorization_path, readiness=readiness, instance=instance)


def info(value):
    return "\n".join(f"{key}: {value[field]}" for key, field in [
        ("Name", "name"), ("Owner", "owner"), ("Version", "version"), ("State", "state"), ("Instance pipe name", "pipe")])


@pytest.fixture
def bootstrap(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "current_windows_user", lambda: r"DELL\WIN")
    executable = tmp_path / "SqlLocalDB.exe"
    executable.write_text("fake only")
    monkeypatch.setattr(b, "LOCALDB_EXE", executable)
    return r.ReusingLocalDBBootstrap("a" * 64)


def test_prior_stopped_record_is_integrity_correlated(evidence):
    assert r._require_prior(evidence.project, evidence.authorization)["instance"] == evidence.instance


@pytest.mark.parametrize("field,value", [("database_creation_attempted", True), ("database_created", True),
    ("ddl_execution", "UNKNOWN"), ("instance_created", False), ("simulation", 0), ("business_dml", "RUN")])
def test_prior_outcome_unknown_or_not_exactly_reviewed_is_rejected(evidence, field, value):
    path = evidence.prior / "live_result.json"
    result = json.loads(path.read_bytes())
    result[field] = value
    put(path, result)
    claim_path = evidence.prior / "live_run_claim.json"
    claim = json.loads(claim_path.read_bytes())
    claim["result_sha256"] = sha(path)
    put(claim_path, claim)
    with pytest.raises(AgentError): r._require_prior(evidence.project, evidence.authorization)


@pytest.mark.parametrize("path", ["live_result.json", "live_run_claim.json", "environment/localdb_instance.json",
    "environment/bootstrap_events.json", "inputs/authorization.json"])
def test_mutated_prior_evidence_is_rejected(evidence, path):
    with (evidence.prior / path).open("a") as stream: stream.write(" ")
    with pytest.raises(AgentError): r._require_prior(evidence.project, evidence.authorization)


def test_prior_ddl_evidence_is_never_silently_reused(evidence):
    put(evidence.prior / "handoff/live_receipt.json", {})
    with pytest.raises(AgentError): r._require_prior(evidence.project, evidence.authorization)


def test_fresh_source_readiness_requires_unchanged_bytes(evidence):
    r._require_readiness(evidence.project, evidence.output)
    (evidence.project / "src/traceability_localdb_runtime/resume.py").write_text("changed")
    with pytest.raises(AgentError): r._require_readiness(evidence.project, evidence.output)


@pytest.mark.parametrize("counter", ["native_odbc_connect", "sqlite_connect", "network_connect", "database_process"])
def test_offline_guard_attempt_blocks_live_continuation(evidence, counter):
    evidence.readiness["guards"]["blocked_attempts"][counter] = 1
    put(evidence.output / "validation/readiness/test_results.json", evidence.readiness)
    with pytest.raises(AgentError): r._require_readiness(evidence.project, evidence.output)


def test_required_entrypoint_must_be_guarded(evidence):
    del evidence.readiness["source_hashes_after"]["tools/resume_localdb_live.py"]
    put(evidence.output / "validation/readiness/test_results.json", evidence.readiness)
    with pytest.raises(AgentError): r._require_readiness(evidence.project, evidence.output)


def test_running_instance_is_inspected_without_create_or_start(bootstrap, monkeypatch):
    calls = []
    def command(*args):
        calls.append(args)
        return info(INSTANCE)
    monkeypatch.setattr(bootstrap, "_command", command)
    result = bootstrap.prepare_existing_instance(INSTANCE)
    assert result["instance_reused"] is True
    assert calls == [("info", "CapstoneLocalDB")]
    assert not bootstrap.instance_created and not bootstrap.instance_started


def test_stopped_instance_starts_after_identity_then_refreshes_pipe(bootstrap, monkeypatch):
    calls = []
    fresh = {**INSTANCE, "pipe": PIPE.replace("ABCD1234", "ABCDEF99")}
    def command(*args):
        calls.append(args)
        if args[0] == "start": return "started"
        return info({**INSTANCE, "state": "Stopped", "pipe": ""}) if len(calls) == 1 else info(fresh)
    monkeypatch.setattr(bootstrap, "_command", command)
    result = bootstrap.prepare_existing_instance(INSTANCE)
    assert result["pipe"] == fresh["pipe"]
    assert calls == [("info", "CapstoneLocalDB"), ("start", "CapstoneLocalDB"), ("info", "CapstoneLocalDB")]
    assert bootstrap.instance_started and not bootstrap.instance_created


@pytest.mark.parametrize("field,value", [("owner", r"OTHER\USER"), ("version", "16.0.1000.1"),
    ("version", "15.0.9999.1"), ("name", "MSSQLLocalDB"), ("state", "Unknown")])
def test_wrong_current_owner_version_or_state_stops_before_start(bootstrap, monkeypatch, field, value):
    calls = []
    monkeypatch.setattr(bootstrap, "_command", lambda *args: calls.append(args) or info({**INSTANCE, field: value}))
    with pytest.raises(AgentError): bootstrap.prepare_existing_instance(INSTANCE)
    assert calls == [("info", "CapstoneLocalDB")]


@pytest.mark.parametrize("args", [("create", "CapstoneLocalDB", "15.0"), ("delete", "CapstoneLocalDB"),
    ("stop", "CapstoneLocalDB"), ("info",), ("versions",)])
def test_resume_command_allowlist_never_admits_create_delete_or_stop(bootstrap, args):
    with pytest.raises(AgentError): bootstrap._command(*args)


@pytest.mark.parametrize("pipe", [r"np:\\X\pipe\LOCALDB#ABCD1234\tsql\query",
    r"np:\\remote\pipe\LOCALDB#ABCD1234\tsql\query", "", PIPE + "extra"])
def test_only_literal_local_pipe_is_accepted(pipe):
    with pytest.raises(AgentError):
        r.ReusingLocalDBBootstrap.validate_instance({**INSTANCE, "pipe": pipe}, require_running=True)


def install_coordinator_doubles(monkeypatch, *, failure=None, receipt=None):
    calls = []
    class FakeBootstrap:
        instance_created = False
        instance_started = False
        connection_attempted = False
        master_connected = False
        master_identity_verified = False
        database_creation_attempted = False
        database_created = False
        events = []
        def __init__(self, digest): pass
        def prepare_existing_instance(self, prior):
            calls.append("inspect_instance")
            return dict(INSTANCE)
        def create_database(self, lifecycle):
            calls.append("check_master_create_database")
            self.connection_attempted = self.master_connected = self.master_identity_verified = True
            if failure: raise AgentError(failure, "review required")
            self.database_creation_attempted = self.database_created = True
            return {"status": "DATABASE_CREATED_VERIFIED"}
    class FakeBaseline:
        def __init__(self, project): pass
        def verify(self): return SimpleNamespace(evidence={"baseline": "verified"})
    class FakeAgent:
        def __init__(self, *args): pass
        def execute(self, request):
            calls.append("approved_ddl_verify_empty")
            return receipt or {"status": "LIVE_PASS", "outcome": "VERIFIED_EMPTY", "errors": []}
    monkeypatch.setattr(r, "ReusingLocalDBBootstrap", FakeBootstrap)
    monkeypatch.setattr(r, "AcceptedBaseline", FakeBaseline)
    monkeypatch.setattr(r, "LiveSQLServerAgent", FakeAgent)
    monkeypatch.setattr(r, "LivePyodbcBackend", lambda **kwargs: object())
    monkeypatch.setattr(r, "prepare_request", lambda *args: SimpleNamespace(as_dict=lambda: {"request_id": "fake"}))
    monkeypatch.setattr(r, "ReceiptStore", lambda path: object())
    return calls


def test_one_continuation_records_live_empty_success_without_instance_creation(evidence, monkeypatch):
    # Validate genuine retained-file gates first; coordinator doubles then avoid every native call.
    prior = r._require_prior(evidence.project, evidence.authorization)
    calls = install_coordinator_doubles(monkeypatch)
    monkeypatch.setattr(r, "_require_prior", lambda *args: prior)
    assert r.resume(evidence.project, evidence.output, evidence.authorization_path) == 0
    result = json.loads((evidence.output / "live_result.json").read_bytes())
    assert result["status"] == "LIVE_PASS" and result["ddl_execution"] == "VERIFIED_EMPTY"
    assert result["database_created"] is True and result["instance_created"] is False
    assert calls == ["inspect_instance", "check_master_create_database", "approved_ddl_verify_empty"]
    assert json.loads((evidence.output / "live_run_claim.json").read_bytes())["state"] == "COMPLETED"
    with pytest.raises(FileExistsError): r.resume(evidence.project, evidence.output, evidence.authorization_path)
    assert len(calls) == 3


@pytest.mark.parametrize("failure", ["PERMISSION_CHECK_INDETERMINATE", "TARGET_PERMISSIONS_INCOMPLETE",
    "DATABASE_ALREADY_EXISTS", "DATABASE_FILE_ALREADY_EXISTS", "TARGET_IDENTITY_MISMATCH"])
def test_master_check_failure_stops_before_ddl(evidence, monkeypatch, failure):
    prior = r._require_prior(evidence.project, evidence.authorization)
    calls = install_coordinator_doubles(monkeypatch, failure=failure)
    monkeypatch.setattr(r, "_require_prior", lambda *args: prior)
    assert r.resume(evidence.project, evidence.output, evidence.authorization_path) == 1
    result = json.loads((evidence.output / "live_result.json").read_bytes())
    assert result["ddl_execution"] == "NOT_ATTEMPTED" and result["errors"][0]["code"] == failure
    assert "approved_ddl_verify_empty" not in calls


def test_applied_but_schema_failure_keeps_real_outcome_and_requires_review(evidence, monkeypatch):
    prior = r._require_prior(evidence.project, evidence.authorization)
    install_coordinator_doubles(monkeypatch, receipt={"status": "LIVE_FAIL", "outcome": "APPLIED_VERIFICATION_FAILED",
        "errors": [{"code": "SCHEMA_MISMATCH"}]})
    monkeypatch.setattr(r, "_require_prior", lambda *args: prior)
    assert r.resume(evidence.project, evidence.output, evidence.authorization_path) == 1
    result = json.loads((evidence.output / "live_result.json").read_bytes())
    assert result["ddl_execution"] == "APPLIED_VERIFICATION_FAILED" and result["database_created"]
    assert json.loads((evidence.output / "live_run_claim.json").read_bytes())["state"] == "STOPPED_REVIEW_REQUIRED"


@pytest.mark.parametrize("flag,value", [("allow_data_initialization", True), ("allow_business_dml", True),
    ("allow_tls_fallback", True), ("allow_test_agent", True), ("allow_existing_instance_reuse", 1)])
def test_authorization_scope_cannot_expand_or_coerce(evidence, flag, value):
    evidence.authorization[flag] = value
    put(evidence.authorization_path, evidence.authorization)
    with pytest.raises(AgentError): r.resume(evidence.project, evidence.output, evidence.authorization_path)
    assert not (evidence.output / "live_run_claim.json").exists()
