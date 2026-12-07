"""Single-attempt, read-only diagnosis and acceptance of the existing target.

The earlier failed publication remains immutable. This coordinator never uses
the provisioning backend and never exposes a database-creation or DDL method.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from . import bootstrap as b
from .resume import ReusingLocalDBBootstrap
from traceability_sql_agent.backend import BackendExecutionError
from traceability_sql_agent.baseline import AcceptedBaseline, DDL_SHA256, DESIGN_SHA256
from traceability_sql_agent.catalog import compare_catalog as compare_lexical_catalog
from traceability_sql_agent.catalog_semantics import compare_live_catalog as compare_catalog
from traceability_sql_agent.contracts import AgentError, TargetProfile
from traceability_sql_agent.live_backend import safe_driver_diagnostics
from traceability_sql_agent.odbc_backend import _connection_string


PRIOR_STAGE = "artifacts/database/20261020_localdb_live_r002"
CURRENT_STAGE = "artifacts/database/20261020_localdb_catalog_r001"
REQUIRED_SOURCES = {
    "src/traceability_localdb_runtime/bootstrap.py",
    "src/traceability_localdb_runtime/resume.py",
    "src/traceability_localdb_runtime/catalog_workflow.py",
    "src/traceability_localdb_runtime/catalog_readonly.py",
    "src/traceability_sql_agent/odbc_backend.py",
    "src/traceability_sql_agent/catalog.py",
    "src/traceability_sql_agent/catalog_semantics.py",
    "tools/inspect_localdb_catalog.py",
    "tools/verify_sql_agent_live_readiness.py",
}
FLAGS = {
    "allow_existing_instance_reuse": True, "allow_start_if_stopped": True,
    "allow_readonly_diagnosis": True, "allow_structure_verification": True,
    "allow_exact_row_counts": True,
    "allow_create_database_if_absent": False, "allow_exact_approved_ddl": False,
    "allow_data_initialization": False, "allow_business_dml": False,
    "allow_test_agent": False, "allow_reset_or_delete": False, "allow_tls_fallback": False,
}
ORIGINAL_COLUMNS_SHA256 = "ad0db9abef1c0d375c740e9b77b502f3c66c99d4b2195f6dae2c440493fe8f82"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except Exception:
        raise AgentError("EVIDENCE_INVALID", "Retained JSON evidence is unavailable or invalid.") from None


def _target() -> dict:
    profile = TargetProfile()
    return {"instance": b.INSTANCE, "server": profile.server, "database": profile.database,
        "windows_user": profile.windows_user, "engine_major": 15,
        "data_directory": "D:/WKU_CIS/Capstone/runtime/localdb/"}


def _require_authorization(authorization: Any) -> None:
    target = _target()
    actual = authorization.get("target") if type(authorization) is dict else None
    if (type(authorization) is not dict or authorization.get("stage") != "LOCALDB_CATALOG_READONLY"
        or authorization.get("prior_stage_reference") != PRIOR_STAGE
        or type(actual) is not dict or set(actual) != set(target)
        or any(type(actual[key]) is not type(value) or actual[key] != value for key, value in target.items())
        or any(type(authorization.get(key)) is not bool or authorization[key] is not value
            for key, value in FLAGS.items())):
        raise AgentError("STAGE_NOT_AUTHORIZED", "Authorization differs from the fixed read-only scope.")


def _require_prior(project: Path, authorization: dict) -> dict:
    """Require proof of applied DDL, closed session and unchanged publication."""
    prior = project / PRIOR_STAGE
    result_path, receipt_path = prior / "live_result.json", prior / "handoff/live_receipt.json"
    for key, path in (("prior_result_sha256", result_path), ("prior_receipt_sha256", receipt_path)):
        expected = authorization.get(key)
        if type(expected) is not str or len(expected) != 64 or _digest(path.read_bytes()) != expected:
            raise AgentError("PRIOR_STAGE_INVALID", "Prior approved outcome bytes do not match the authorization.")
    result, receipt = _json(result_path), _json(receipt_path)
    claim = _json(prior / "live_run_claim.json")
    old_auth_digest = _digest((prior / "inputs/authorization.json").read_bytes())
    if (type(result) is not dict or type(receipt) is not dict or type(claim) is not dict
        or claim.get("state") != "STOPPED_REVIEW_REQUIRED"
        or claim.get("result_sha256") != _digest(result_path.read_bytes())
        or claim.get("authorization_sha256") != old_auth_digest
        or result.get("authorization_sha256") != old_auth_digest
        or receipt.get("authorization_evidence_sha256") != old_auth_digest):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior outcome and authorization integrity cannot be established.")
    exact = {"status": "LIVE_FAIL", "simulation": False, "ddl_execution": "APPLIED_VERIFICATION_FAILED",
        "database_created": True, "data_initialization": "NOT_RUN", "business_dml": "NOT_RUN", "test_agent": "NOT_RUN"}
    if any(type(result.get(key)) is not type(value) or result.get(key) != value for key, value in exact.items()):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior outcome is not the reviewed applied-but-unverified state.")
    receipt_exact = {"status": "LIVE_FAIL", "simulation": False, "outcome": "APPLIED_VERIFICATION_FAILED",
        "database_activity": "EXECUTED", "script_sha256": DDL_SHA256, "design_sha256": DESIGN_SHA256}
    if any(type(receipt.get(key)) is not type(value) or receipt.get(key) != value for key, value in receipt_exact.items()):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior DDL receipt differs from the reviewed state.")
    errors = receipt.get("errors")
    if (type(errors) is not list or len(errors) != 1 or type(errors[0]) is not dict
        or errors[0].get("code") != "CATALOG_READ_FAILED"
        or errors[0].get("phase") != "STRUCTURE_VERIFICATION"):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior stop was not the reviewed catalog-read failure.")
    events = receipt.get("backend_events")
    if type(events) is not list or any(type(event) is not dict for event in events):
        raise AgentError("PRIOR_STAGE_INVALID", "Prior native event evidence is invalid.")
    submissions = [event for event in events if event.get("call") == "execute_ddl"]
    outcomes = [event for event in events if event.get("call") == "execute_ddl_result"]
    if (len(submissions) != 1 or submissions[0].get("submission") != "ATTEMPTED"
        or submissions[0].get("script_sha256") != DDL_SHA256
        or len(outcomes) != 1 or outcomes[0].get("outcome") != "BATCH_RESULTS_CONSUMED"
        or not events or events[-1].get("call") != "close"):
        raise AgentError("PRIOR_STAGE_INVALID", "A single completed DDL batch and closed session are required.")
    identity = receipt.get("post_ddl_identity", {})
    if type(identity.get("transaction_count")) is not int or identity["transaction_count"] != 0:
        raise AgentError("PRIOR_STAGE_INVALID", "Prior post-DDL transaction state is not known to be clear.")
    entries = _json(prior / "file_manifest.json").get("files")
    if type(entries) is not list or not entries:
        raise AgentError("PRIOR_STAGE_INVALID", "Prior publication manifest is missing.")
    for entry in entries:
        if type(entry) is not dict or type(entry.get("path")) is not str:
            raise AgentError("PRIOR_STAGE_INVALID", "Prior publication manifest entry is invalid.")
        path = (prior / entry["path"]).resolve()
        if (not path.is_relative_to(prior.resolve()) or not path.is_file()
            or path.stat().st_size != entry.get("size_bytes") or _digest(path.read_bytes()) != entry.get("sha256")):
            raise AgentError("PRIOR_STAGE_INVALID", "A retained prior publication file changed.")
    instance = _json(prior / "environment/localdb_instance.json")
    ReusingLocalDBBootstrap.validate_instance(instance, require_running=True)
    if instance.get("authorization_sha256") != old_auth_digest:
        raise AgentError("PRIOR_STAGE_INVALID", "Prior instance evidence has another authorization.")
    return {"instance": instance, "prior_result_sha256": _digest(result_path.read_bytes()),
        "prior_receipt_sha256": _digest(receipt_path.read_bytes())}


def _require_readiness(project: Path, output: Path, mode: str) -> None:
    readiness = _json(output / "validation" / mode / "test_results.json")
    guards = readiness.get("guards", {}) if type(readiness) is dict else {}
    counters = guards.get("blocked_attempts", {}) if type(guards) is dict else {}
    hashes = readiness.get("source_hashes_after", {}) if type(readiness) is dict else {}
    if (type(readiness) is not dict or readiness.get("status") != "PASS"
        or readiness.get("source_unchanged") is not True or guards.get("installed") is not True
        or guards.get("pyodbc_connect_replaced") is not True
        or type(counters) is not dict or set(counters) != {
            "native_odbc_connect", "sqlite_connect", "network_connect", "database_process"}
        or any(type(value) is not int or value != 0 for value in counters.values())
        or type(hashes) is not dict or not hashes):
        raise AgentError("LIVE_READINESS_FAILED", "Guarded read-only readiness evidence is missing or failed.")
    normalized = {key.replace("\\", "/"): value for key, value in hashes.items()}
    if not REQUIRED_SOURCES.issubset(normalized) or len(normalized) != len(hashes):
        raise AgentError("LIVE_READINESS_FAILED", "Read-only source files were not all covered by guarded verification.")
    for relative, expected in normalized.items():
        path = (project / relative).resolve()
        if (not path.is_relative_to(project) or not path.is_file()
            or type(expected) is not str or _digest(path.read_bytes()) != expected):
            raise AgentError("LIVE_READINESS_FAILED", "Source bytes changed after guarded verification.")


def _require_correction(output: Path, authorization_sha256: str) -> dict:
    """Bind the repair to the single retained, closed native diagnosis."""
    result_path = output / "diagnose_result.json"
    event_path = output / "diagnose/query_diagnostics.json"
    result, claim = _json(result_path), _json(output / "diagnose_run_claim.json")
    events, correction = _json(event_path), _json(output / "inputs/correction.json")
    if (type(result) is not dict or type(claim) is not dict or type(correction) is not dict
        or result.get("status") != "READONLY_FAIL" or result.get("mode") != "diagnose"
        or result.get("simulation") is not False or result.get("connection_closed") is not True
        or result.get("authorization_sha256") != authorization_sha256
        or claim.get("state") != "STOPPED_REVIEW_REQUIRED" or claim.get("mode") != "diagnose"
        or claim.get("authorization_sha256") != authorization_sha256
        or claim.get("result_sha256") != _digest(result_path.read_bytes())
        or correction.get("diagnostic_events_sha256") != _digest(event_path.read_bytes())
        or correction.get("diagnose_result_sha256") != _digest(result_path.read_bytes())
        or correction.get("repair") != "CAST_IDENTITY_METADATA_TO_BIGINT"
        or correction.get("source_query_sha256") != ORIGINAL_COLUMNS_SHA256):
        raise AgentError("CORRECTION_EVIDENCE_INVALID", "Repair is not bound to the retained closed diagnosis.")
    errors = result.get("errors")
    if (type(errors) is not list or len(errors) != 1 or type(errors[0]) is not dict
        or errors[0].get("code") != "CATALOG_READ_FAILED"
        or any(result.get(key) != "NOT_RUN" for key in (
            "database_creation", "ddl_execution", "data_initialization", "business_dml", "test_agent", "row_count_verification"))):
        raise AgentError("CORRECTION_EVIDENCE_INVALID", "Diagnosis outcome differs from the read-only metadata stop.")
    if (type(events) is not list or len(events) != 4 or any(type(event) is not dict for event in events)
        or [event.get("marker") for event in events] != ["IDENTITY", "TABLES", "COLUMNS", "CONNECTION_CLOSE"]
        or events[0].get("status") != "PASS" or events[1].get("status") != "PASS"
        or type(events[1].get("row_count")) is not int or events[1]["row_count"] != 19
        or events[3].get("status") != "PASS"):
        raise AgentError("CORRECTION_EVIDENCE_INVALID", "Diagnosis contains unapproved query order or an unclosed session.")
    failure = events[2]
    columns = failure.get("columns")
    diagnostic = failure.get("diagnostic")
    message = failure.get("message")
    if (failure.get("status") != "FAIL" or failure.get("phase") != "fetch"
        or failure.get("mode") != "diagnose" or failure.get("exception_type") != "ProgrammingError"
        or failure.get("source_sha256") != ORIGINAL_COLUMNS_SHA256
        or failure.get("query_sha256") != ORIGINAL_COLUMNS_SHA256
        or type(diagnostic) is not dict or diagnostic.get("sqlstates") != ["HY106"]
        or type(columns) is not list or len(columns) != 12 or type(columns[9]) is not dict
        or columns[9].get("name") != "seed_value" or columns[9].get("python_type") != "<class 'bytearray'>"
        or type(message) is not str or not re.search(r"column-index\s*=\s*9\b", message)
        or not re.search(r"type\s*=\s*-16\b", message)):
        raise AgentError("CORRECTION_EVIDENCE_INVALID", "Native evidence does not establish the reviewed identity metadata conversion failure.")
    return {"diagnostic_events_sha256": _digest(event_path.read_bytes()),
        "diagnose_result_sha256": _digest(result_path.read_bytes()),
        "correction_sha256": _digest((output / "inputs/correction.json").read_bytes()),
        "repair": "CAST_IDENTITY_METADATA_TO_BIGINT"}


def _native_connection(profile: TargetProfile):
    import pyodbc
    return pyodbc.connect(_connection_string(profile), autocommit=True, timeout=10)


def _new_session(connection, profile, *, mode, evidence_dir):
    from .catalog_readonly import ReadOnlyCatalogSession
    return ReadOnlyCatalogSession(connection, profile, mode=mode, evidence_dir=evidence_dir)


def _identity(session, lifecycle: dict) -> dict:
    identity = session.identity()
    profile = TargetProfile()
    if (type(identity) is not dict or identity.get("server") != profile.server
        or identity.get("database") != profile.database
        or type(identity.get("windows_user")) is not str
        or identity["windows_user"].casefold() != profile.windows_user.casefold()
        or type(identity.get("engine_major")) is not int or identity["engine_major"] != 15
        or identity.get("is_localdb") is not True
        or type(identity.get("transaction_count")) is not int or identity["transaction_count"] != 0
        or identity.get("evidence_kind") != "SQL_SERVER_CATALOG"
        or not b.physical_instance_matches(identity, lifecycle)):
        raise AgentError("TARGET_IDENTITY_MISMATCH", "Connected identity differs from the observed approved instance.")
    return {**identity, "localdb_instance_name": b.INSTANCE, "localdb_pipe": lifecycle["pipe"],
        "instance_correlation": "PHYSICAL_NAME_MATCHES_OBSERVED_PIPE"}


def inspect_catalog(project: Path, output: Path, authorization_path: Path, *, mode: str) -> int:
    """One connection attempt per explicit mode; never execute provisioning SQL."""
    project, output, authorization_path = project.resolve(), output.resolve(), authorization_path.resolve()
    if (mode not in {"diagnose", "verify"} or output != (project / CURRENT_STAGE).resolve()
        or authorization_path != output / "inputs/authorization.json"):
        raise AgentError("INVALID_REQUEST", "Read-only inspection requires its fixed stage and explicit mode.")
    authorization_bytes = authorization_path.read_bytes()
    authorization = _json(authorization_path)
    _require_authorization(authorization)
    prior = _require_prior(project, authorization)
    digest = _digest(authorization_bytes)
    correction = _require_correction(output, digest) if mode == "verify" else None
    _require_readiness(project, output, mode)
    claim = output / f"{mode}_run_claim.json"
    with claim.open("x", encoding="utf-8") as stream:
        json.dump({"state": "IN_PROGRESS", "mode": mode, "authorization_sha256": digest,
            "started_at_utc": b.now()}, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    evidence_dir = output / mode
    evidence_dir.mkdir(exist_ok=False)
    bootstrap = ReusingLocalDBBootstrap(digest)
    connection = session = None
    result: dict[str, Any] = {"status": "READONLY_FAIL", "simulation": False, "mode": mode,
        "authorization_sha256": digest, **{key: value for key, value in prior.items() if key != "instance"},
        "started_at_utc": b.now(), "completed_steps": ["PRIOR_APPLIED_DDL_RECORD_VERIFIED", "GUARDED_READINESS_VERIFIED"],
        "errors": [], "connection_attempted": False, "connection_closed": False,
        "instance_created": False, "database_creation": "NOT_RUN", "ddl_execution": "NOT_RUN",
        "data_initialization": "NOT_RUN", "business_dml": "NOT_RUN", "test_agent": "NOT_RUN",
        "row_count_verification": "NOT_RUN"}
    if correction is not None:
        result["correction_evidence"] = correction
        result["completed_steps"].append("REVIEWED_CORRECTION_EVIDENCE_VERIFIED")
    try:
        snapshot = AcceptedBaseline(project).verify()
        b.write_json(evidence_dir / "baseline_inspection.json", snapshot.evidence)
        result["completed_steps"].append("ACCEPTED_BASELINE_VERIFIED")
        lifecycle = bootstrap.prepare_existing_instance(prior["instance"])
        lifecycle["prior_stage_reference"] = PRIOR_STAGE
        b.write_json(evidence_dir / "localdb_instance.json", lifecycle)
        result["completed_steps"].append("EXISTING_LOCALDB_REVERIFIED")
        if b.current_windows_user().casefold() != TargetProfile().windows_user.casefold():
            raise AgentError("TARGET_IDENTITY_MISMATCH", "Current Windows account differs from the approved user.")
        result["connection_attempted"] = True
        try:
            connection = _native_connection(TargetProfile())
        except Exception as exc:
            details = safe_driver_diagnostics(exc)
            b.write_json(evidence_dir / "connection_error.json", details)
            raise AgentError(details["category"], "The single read-only connection attempt failed.") from None
        session = _new_session(connection, TargetProfile(), mode="diagnose" if mode == "diagnose" else "fixed", evidence_dir=evidence_dir)
        result["initial_identity"] = _identity(session, lifecycle)
        result["completed_steps"].append("TARGET_IDENTITY_VERIFIED")
        names = sorted(snapshot.expected_catalog["tables"])
        actual = session.catalog_snapshot(names)
        b.write_json(evidence_dir / "actual_catalog.json", actual)
        result["completed_steps"].append("CATALOG_COLLECTED")
        if mode == "diagnose":
            result["status"] = "READONLY_DIAGNOSIS_COMPLETED"
        else:
            lexical_differences = compare_lexical_catalog(snapshot.expected_catalog, actual)
            differences = compare_catalog(snapshot.expected_catalog, actual)
            b.write_json(evidence_dir / "structure_comparison.json", {"status": "PASS" if not differences else "FAIL",
                "differences": differences, "serialization_differences": lexical_differences,
                "comparison_method": "strict structure plus proven expression AST equivalence",
                "expected_table_count": len(names), "actual_table_count": len(actual.get("tables", {}))})
            if differences:
                raise AgentError("SCHEMA_MISMATCH", "Actual catalog differs from the approved DDL; no row-count queries were issued.")
            result["completed_steps"].append("SCHEMA_MATCH")
            counts = session.row_counts(names)
            b.write_json(evidence_dir / "row_counts.json", counts)
            if (type(counts) is not dict or set(counts) != set(names)
                or any(type(value) is not int or value != 0 for value in counts.values())):
                raise AgentError("TABLES_NOT_EMPTY", "Exact row counts do not show all approved tables empty.")
            result["row_count_verification"] = "ALL_19_TABLES_EMPTY"
            result["completed_steps"].append("ALL_TABLES_EMPTY")
            result["final_identity"] = _identity(session, lifecycle)
            result["completed_steps"].append("FINAL_IDENTITY_VERIFIED")
            result["status"] = "READONLY_VERIFICATION_PASS"
    except AgentError as exc:
        result["errors"].append({"code": exc.code, "message": exc.message})
    except BackendExecutionError as exc:
        result["errors"].append({"code": exc.code, "message": "Read-only catalog collection stopped on a native query failure."})
    except Exception:
        result["errors"].append({"code": "UNEXPECTED_FAILURE", "message": "Read-only inspection stopped; raw native details are not published."})
    finally:
        if connection is not None:
            try:
                if session is not None:
                    session.close()
                else:
                    connection.close()
                result["connection_closed"] = True
            except Exception:
                result["status"] = "READONLY_FAIL"
                result["errors"].append({"code": "CONNECTION_CLOSE_FAILED", "message": "The acquired connection did not close cleanly."})
        result.update(finished_at_utc=b.now(), instance_started=bootstrap.instance_started)
        b.write_json(evidence_dir / "bootstrap_events.json", bootstrap.events)
        b.write_json(evidence_dir / "query_events.json", getattr(session, "events", []))
        result_path = output / f"{mode}_result.json"
        b.write_json(result_path, result)
        b.write_json(claim, {"state": "COMPLETED" if not result["errors"] else "STOPPED_REVIEW_REQUIRED",
            "mode": mode, "authorization_sha256": digest, "result_sha256": _digest(result_path.read_bytes())})
    return 0 if not result["errors"] else 1
