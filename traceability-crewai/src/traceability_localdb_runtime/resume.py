"""One reviewed continuation of the stopped LocalDB empty-schema attempt.

The prior stopped record is evidence, not a replay instruction. A new formal
authorization and freshly guarded source verification are required. This layer
can inspect/start the already attributed instance but never create or delete it.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from . import bootstrap as b
from traceability_sql_agent.baseline import AcceptedBaseline
from traceability_sql_agent.contracts import AgentError, TargetProfile
from traceability_sql_agent.handoff import prepare_request
from traceability_sql_agent.live_agent import LiveAuthorization, LiveSQLServerAgent
from traceability_sql_agent.live_backend import LivePyodbcBackend
from traceability_sql_agent.store import ReceiptStore


PRIOR_STAGE = "artifacts/database/20261020_localdb_live_r001"
CURRENT_STAGE = "artifacts/database/20261020_localdb_live_r002"
ENGINE_VERSION = "15.0.4382.1"
REQUIRED_SOURCES = {
    "src/traceability_localdb_runtime/bootstrap.py",
    "src/traceability_localdb_runtime/resume.py",
    "src/traceability_sql_agent/live_agent.py",
    "src/traceability_sql_agent/live_backend.py",
    "tools/resume_localdb_live.py",
    "tools/verify_sql_agent_live_readiness.py",
}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except Exception:
        raise AgentError("EVIDENCE_INVALID", "A required retained JSON evidence file is unavailable or invalid.") from None


def _require_prior(project: Path, authorization: dict) -> dict:
    """Validate the retained stopped record before any current native action."""
    if authorization.get("prior_stage_reference") != PRIOR_STAGE:
        raise AgentError("PRIOR_STAGE_INVALID", "Only the explicitly reviewed stopped attempt may be continued.")
    prior = project / PRIOR_STAGE
    claim = _json(prior / "live_run_claim.json")
    result_bytes = (prior / "live_result.json").read_bytes()
    result = _json(prior / "live_result.json")
    prior_authorization = (prior / "inputs/authorization.json").read_bytes()
    prior_digest = _digest(prior_authorization)
    if (type(claim) is not dict or type(result) is not dict
        or claim.get("state") != "STOPPED_REVIEW_REQUIRED"
        or claim.get("authorization_sha256") != prior_digest
        or result.get("authorization_sha256") != prior_digest
        or claim.get("result_sha256") != _digest(result_bytes)):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior stopped request/result integrity could not be established.")
    expected = {
        "status": "LIVE_FAIL", "simulation": False, "instance_created": True,
        "instance_started": True, "master_connected": True, "master_identity_verified": True,
        "database_creation_attempted": False, "database_created": False,
        "ddl_execution": "NOT_ATTEMPTED", "data_initialization": "NOT_RUN",
        "business_dml": "NOT_RUN", "test_agent": "NOT_RUN",
    }
    if any(type(result.get(key)) is not type(value) or result.get(key) != value for key, value in expected.items()):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior database/DDL outcome is not the reviewed unattempted state.")
    errors = result.get("errors")
    if (type(errors) is not list or len(errors) != 1 or type(errors[0]) is not dict
        or errors[0].get("code") != "TARGET_PERMISSIONS_INCOMPLETE"):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior failure differs from the reviewed permission-probe stop.")
    path = prior / "environment/localdb_instance.json"
    evidence_bytes = path.read_bytes()
    evidence = _json(path)
    expected_hash = authorization.get("prior_instance_evidence_sha256")
    if (type(expected_hash) is not str or not re.fullmatch(r"[a-f0-9]{64}", expected_hash)
        or _digest(evidence_bytes) != expected_hash or type(evidence) is not dict
        or evidence.get("authorization_sha256") != prior_digest):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior instance evidence differs from the explicitly approved bytes.")
    ReusingLocalDBBootstrap.validate_instance(evidence, require_running=True)
    events = _json(prior / "environment/bootstrap_events.json")
    if type(events) is not list or any(type(event) is not dict for event in events):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior lifecycle audit is invalid.")
    for arguments in (["create", b.INSTANCE, "15.0"], ["start", b.INSTANCE]):
        matches = [event for event in events if event.get("operation") == "LOCALDB_UTILITY" and event.get("arguments") == arguments]
        if len(matches) != 1 or matches[0].get("state") != "COMPLETED" or matches[0].get("exit_code") != 0:
            raise AgentError("PRIOR_STAGE_INVALID", "Prior instance creation/start is not independently recorded as complete.")
    if any(event.get("operation") == "CREATE_DATABASE" for event in events):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior lifecycle audit contains a database creation attempt.")
    if any((prior / "handoff").rglob("*receipt*.json")) or any((prior / "handoff/journal").glob("*.json")):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior DDL evidence is unexpectedly present; no continuation is permitted.")
    manifest = _json(prior / "file_manifest.json")
    entries = manifest.get("files") if type(manifest) is dict else None
    if type(entries) is not list or not entries:
        raise AgentError("PRIOR_STAGE_INVALID", "Prior stage publication manifest is unavailable.")
    for entry in entries:
        if type(entry) is not dict or type(entry.get("path")) is not str:
            raise AgentError("PRIOR_STAGE_INVALID", "Prior stage publication manifest is invalid.")
        candidate = (prior / entry["path"]).resolve()
        if (not candidate.is_relative_to(prior.resolve()) or not candidate.is_file()
            or candidate.stat().st_size != entry.get("size_bytes")
            or _digest(candidate.read_bytes()) != entry.get("sha256")):
            raise AgentError("PRIOR_STAGE_INVALID", "A retained prior-stage publication file changed.")
    return {"instance": evidence, "prior_result_sha256": _digest(result_bytes),
        "prior_authorization_sha256": prior_digest, "prior_instance_evidence_sha256": expected_hash}


def _require_readiness(project: Path, output: Path) -> None:
    readiness = _json(output / "validation/readiness/test_results.json")
    if type(readiness) is not dict:
        raise AgentError("LIVE_READINESS_FAILED", "Guarded offline readiness evidence is invalid.")
    guards = readiness.get("guards", {})
    counters = guards.get("blocked_attempts", {}) if type(guards) is dict else {}
    expected_counters = {"native_odbc_connect", "sqlite_connect", "network_connect", "database_process"}
    hashes = readiness.get("source_hashes_after", {})
    if (readiness.get("status") != "PASS" or readiness.get("source_unchanged") is not True
        or guards.get("installed") is not True or guards.get("pyodbc_connect_replaced") is not True
        or type(counters) is not dict or set(counters) != expected_counters
        or any(type(value) is not int or value != 0 for value in counters.values())
        or type(hashes) is not dict or not hashes):
        raise AgentError("LIVE_READINESS_FAILED", "The guarded offline readiness check is missing or failed.")
    normalized = {key.replace("\\", "/"): value for key, value in hashes.items()}
    if not REQUIRED_SOURCES.issubset(normalized) or len(normalized) != len(hashes):
        raise AgentError("LIVE_READINESS_FAILED", "Guarded verification does not cover the current continuation source files.")
    for relative, expected in normalized.items():
        candidate = (project / relative).resolve()
        if (not candidate.is_relative_to(project) or not candidate.is_file()
            or type(expected) is not str or _digest(candidate.read_bytes()) != expected):
            raise AgentError("LIVE_READINESS_FAILED", "Source bytes changed after guarded offline readiness verification.")


class ReusingLocalDBBootstrap(b.LocalDBBootstrap):
    """Inspect or start the attributed instance; never create/delete an instance."""

    @staticmethod
    def validate_instance(evidence: dict, *, require_running: bool) -> None:
        if (type(evidence) is not dict or evidence.get("name") != b.INSTANCE
            or evidence.get("owner") != TargetProfile().windows_user
            or evidence.get("version") != ENGINE_VERSION
            or evidence.get("state") not in ({"Running"} if require_running else {"Running", "Stopped"})):
            raise AgentError("INSTANCE_IDENTITY_MISMATCH", "Existing instance owner, version or state differs from the reviewed target.")
        if require_running and (type(evidence.get("pipe")) is not str or not re.fullmatch(
            r"np:\\\\\.\\pipe\\LOCALDB#[A-Za-z0-9]+\\tsql\\query", evidence["pipe"], re.I)):
            raise AgentError("INSTANCE_IDENTITY_MISMATCH", "Running instance lacks a valid local pipe identity.")

    def _command(self, *arguments: str) -> str:
        if tuple(arguments) not in {("info", b.INSTANCE), ("start", b.INSTANCE)}:
            raise AgentError("INVALID_REQUEST", "Continuation may only inspect/start the already attributed instance.")
        return super()._command(*arguments)

    def prepare_existing_instance(self, prior_evidence: dict) -> dict:
        self.validate_instance(prior_evidence, require_running=True)
        if b.current_windows_user() != TargetProfile().windows_user:
            raise AgentError("TARGET_IDENTITY_MISMATCH", "Current Windows user differs from the approved owner.")
        if not b.LOCALDB_EXE.is_file():
            raise AgentError("LOCALDB_NOT_INSTALLED", "The approved LocalDB utility is unavailable.")
        evidence = self.parse_info(self._command("info", b.INSTANCE))
        self.validate_instance(evidence, require_running=False)
        if evidence["state"] == "Stopped":
            self._command("start", b.INSTANCE)
            self.instance_started = True
            evidence = self.parse_info(self._command("info", b.INSTANCE))
        self.validate_instance(evidence, require_running=True)
        evidence.update(observed_at_utc=b.now(), authorization_sha256=self.authorization_sha256,
            instance_reused=True, prior_stage_reference=PRIOR_STAGE)
        return evidence


def resume(project: Path, output: Path, authorization_path: Path) -> int:
    """Run one explicitly approved continuation, retaining every native outcome."""
    project, output, authorization_path = project.resolve(), output.resolve(), authorization_path.resolve()
    if output != (project / CURRENT_STAGE).resolve() or authorization_path != output / "inputs/authorization.json":
        raise AgentError("INVALID_REQUEST", "Continuation requires its dedicated new stage and retained authorization file.")
    authorization_bytes = authorization_path.read_bytes()
    authorization = _json(authorization_path)
    target = {"instance": b.INSTANCE, "server": TargetProfile().server, "database": TargetProfile().database,
        "windows_user": TargetProfile().windows_user, "engine_major": 15,
        "data_directory": "D:/WKU_CIS/Capstone/runtime/localdb/"}
    flags = {"allow_existing_instance_reuse": True, "allow_start_if_stopped": True,
        "allow_create_database_if_absent": True, "allow_exact_approved_ddl": True,
        "allow_data_initialization": False, "allow_business_dml": False,
        "allow_test_agent": False, "allow_reset_or_delete": False, "allow_tls_fallback": False}
    actual_target = authorization.get("target") if type(authorization) is dict else None
    if (type(authorization) is not dict or authorization.get("stage") != "LOCALDB_LIVE_EMPTY_SCHEMA_RESUME"
        or type(actual_target) is not dict or set(actual_target) != set(target)
        or any(type(actual_target[key]) is not type(value) or actual_target[key] != value for key, value in target.items())
        or any(type(authorization.get(key)) is not bool or authorization[key] is not value for key, value in flags.items())):
        raise AgentError("STAGE_NOT_AUTHORIZED", "Formal continuation authorization does not describe the fixed live scope.")
    prior = _require_prior(project, authorization)
    _require_readiness(project, output)
    digest = _digest(authorization_bytes)
    claim = output / "live_run_claim.json"
    with claim.open("x", encoding="utf-8") as stream:
        json.dump({"state": "IN_PROGRESS", "authorization_sha256": digest, "started_at_utc": b.now()}, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    bootstrap = ReusingLocalDBBootstrap(digest)
    result: dict[str, Any] = {"status": "LIVE_FAIL", "simulation": False,
        "authorization_sha256": digest, "prior_stage_reference": PRIOR_STAGE,
        "prior_result_sha256": prior["prior_result_sha256"], "started_at_utc": b.now(),
        "completed_steps": ["PRIOR_STOPPED_ATTEMPT_VERIFIED", "GUARDED_READINESS_VERIFIED"],
        "errors": [], "ddl_execution": "NOT_ATTEMPTED", "data_initialization": "NOT_RUN",
        "business_dml": "NOT_RUN", "test_agent": "NOT_RUN", "instance_reused": False}
    try:
        snapshot = AcceptedBaseline(project).verify()
        result["completed_steps"].append("ACCEPTED_BASELINE_VERIFIED")
        b.write_json(output / "inputs/baseline_inspection.json", snapshot.evidence)
        lifecycle = bootstrap.prepare_existing_instance(prior["instance"])
        result["instance_reused"] = True
        result["completed_steps"].append("EXISTING_LOCALDB_REVERIFIED")
        b.write_json(output / "environment/localdb_instance.json", lifecycle)
        database = bootstrap.create_database(lifecycle)
        result["completed_steps"].extend(["MASTER_CONNECTION_VERIFIED", "DATABASE_CREATED_VERIFIED"])
        b.write_json(output / "environment/database_creation.json", database)
        request = prepare_request(AcceptedBaseline(project), "localdb-live-20261020-r002")
        b.write_json(output / "handoff/request.json", request.as_dict())
        agent = LiveSQLServerAgent(AcceptedBaseline(project), TargetProfile(),
            LivePyodbcBackend(authorization_sha256=digest, lifecycle_evidence=lifecycle),
            ReceiptStore(output / "handoff/journal"), LiveAuthorization(authorization_evidence_sha256=digest))
        result["ddl_execution"] = "UNKNOWN"
        receipt = agent.execute(request)
        result["ddl_execution"] = receipt.get("outcome", "UNKNOWN")
        if receipt.get("status") == "LIVE_PASS":
            result["completed_steps"].extend(["APPROVED_DDL_EXECUTED", "SCHEMA_MATCH", "ALL_TABLES_EMPTY"])
        else:
            result["errors"].extend(receipt.get("errors", []))
        b.write_json(output / "handoff/live_receipt.json", receipt)
        if receipt.get("status") == "LIVE_PASS":
            result["status"] = "LIVE_PASS"
    except AgentError as exc:
        result["errors"].append({"code": exc.code, "message": exc.message})
    except Exception:
        result["errors"].append({"code": "UNEXPECTED_FAILURE", "message": "Continuation stopped; private native details are withheld."})
    finally:
        result.update(finished_at_utc=b.now(), instance_created=bootstrap.instance_created,
            instance_started=bootstrap.instance_started, connection_attempted=bootstrap.connection_attempted,
            master_connected=bootstrap.master_connected, master_identity_verified=bootstrap.master_identity_verified,
            database_creation_attempted=bootstrap.database_creation_attempted, database_created=bootstrap.database_created)
        b.write_json(output / "environment/bootstrap_events.json", bootstrap.events)
        b.write_json(output / "live_result.json", result)
        b.write_json(claim, {"state": "COMPLETED" if result["status"] == "LIVE_PASS" else "STOPPED_REVIEW_REQUIRED",
            "authorization_sha256": digest, "result_sha256": _digest((output / "live_result.json").read_bytes())})
    return 0 if result["status"] == "LIVE_PASS" else 1
