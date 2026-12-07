"""Versioned, explicitly authorized LocalDB empty-schema coordination.

The accepted C4-A simulation implementation remains closed to live execution.
This separate coordinator admits only the new approved native backend, keeps
durable outcome evidence, and never initializes data or repairs a target.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any

from .backend import BackendExecutionError
from .baseline import AcceptedBaseline, DDL_SHA256, DESIGN_SHA256, SCRIPT_REFERENCE
from .catalog import compare_catalog
from .contracts import AgentError, SQLExecutionRequest, TargetProfile, fingerprint
from .store import ReceiptStore


@dataclass(frozen=True)
class LiveAuthorization:
    """Record the human approval for this exact, non-destructive live stage.

    The digest identifies the separately retained human authorization evidence;
    it is provenance, not a password or an authorization inferred by the agent.
    """

    authorization_evidence_sha256: str
    scope: str = "CAPSTONE_LOCALDB_EMPTY_SCHEMA_20261020"
    allow_connection: bool = True
    allow_approved_ddl: bool = True
    allow_data_initialization: bool = False
    allow_business_dml: bool = False
    allow_destructive_reset: bool = False
    allow_test_agent: bool = False

    def validate(self) -> None:
        if type(self.authorization_evidence_sha256) is not str or not re.fullmatch(
            r"[a-f0-9]{64}", self.authorization_evidence_sha256
        ):
            raise AgentError("STAGE_NOT_AUTHORIZED", "Live execution requires the retained human authorization evidence digest.")
        expected = {
            "scope": "CAPSTONE_LOCALDB_EMPTY_SCHEMA_20261020",
            "allow_connection": True, "allow_approved_ddl": True,
            "allow_data_initialization": False, "allow_business_dml": False,
            "allow_destructive_reset": False, "allow_test_agent": False,
        }
        if any(type(getattr(self, key)) is not type(value) or getattr(self, key) != value for key, value in expected.items()):
            raise AgentError("STAGE_NOT_AUTHORIZED", "The authorization scope must match the approved empty-schema stage exactly.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _receipt_digest(receipt: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class LiveSQLServerAgent:
    """Execute the pinned DDL once, then independently inspect the empty schema.

    Instance lifecycle and CREATE DATABASE are separately authorized bootstrap
    operations. This coordinator accepts only an already prepared, empty target
    and performs no create/drop database, data initialization or business DML.
    """

    def __init__(self, baseline: AcceptedBaseline, profile: TargetProfile, backend: Any,
                 store: ReceiptStore, authorization: LiveAuthorization):
        self.baseline = baseline
        self.profile = profile
        self.backend = backend
        self.store = store
        self.authorization = authorization

    def _preflight(self, request: SQLExecutionRequest):
        # Lazy import keeps the immutable C4-A modules independent of this stage.
        from .live_backend import LivePyodbcBackend

        if type(self.authorization) is not LiveAuthorization:
            raise AgentError("STAGE_NOT_AUTHORIZED", "An explicit validated live authorization is required.")
        self.authorization.validate()
        if type(self.backend) is not LivePyodbcBackend:
            raise AgentError("STAGE_NOT_AUTHORIZED", "Only the approved native live backend is admitted.")
        if getattr(self.backend, "authorization_sha256", None) != self.authorization.authorization_evidence_sha256:
            raise AgentError("STAGE_NOT_AUTHORIZED", "Backend and coordinator must reference the same human authorization.")
        if type(self.baseline) is not AcceptedBaseline:
            raise AgentError("DIGEST_MISMATCH", "Only the pinned accepted baseline verifier is admitted.")
        if type(self.store) is not ReceiptStore:
            raise AgentError("INVALID_REQUEST", "A durable native JSON receipt store is required.")
        if type(request) is not SQLExecutionRequest:
            raise AgentError("INVALID_REQUEST", "A validated seven-field Design execution request is required.")
        # Reconstruct to validate even an object deliberately changed after its
        # frozen dataclass initialization. The Design contract has seven fields.
        SQLExecutionRequest.from_dict(request.as_dict())
        if type(self.profile) is not TargetProfile:
            raise AgentError("TARGET_NOT_CONFIGURED", "A fixed approved target profile is required.")
        self.profile.validate()
        if request.operation != "PROVISION_EMPTY_SCHEMA":
            raise AgentError("OPERATION_NOT_IMPLEMENTED", "This live stage only provisions the approved empty schema.")
        if request.target_profile_reference != self.profile.reference or request.database_name != self.profile.database:
            raise AgentError("TARGET_NOT_CONFIGURED", "Request target differs from the approved LocalDB target.")
        if request.script_reference != SCRIPT_REFERENCE:
            raise AgentError("INVALID_REQUEST", "Only the pinned Code Agent DDL reference is admitted.")
        if request.design_sha256 != DESIGN_SHA256 or request.script_sha256 != DDL_SHA256:
            raise AgentError("DIGEST_MISMATCH", "Request differs from the accepted Design or DDL digest.")
        snapshot = self.baseline.verify()
        if hashlib.sha256(snapshot.ddl_bytes).hexdigest() != DDL_SHA256:
            raise AgentError("DIGEST_MISMATCH", "Verified execution bytes do not match the pinned DDL.")
        return snapshot

    def _identity(self, actual: Any) -> None:
        expected = {
            "server": self.profile.server, "database": self.profile.database,
            "windows_user": self.profile.windows_user, "engine_major": self.profile.engine_major,
            "is_localdb": True, "transaction_count": 0, "evidence_kind": "SQL_SERVER_CATALOG",
            "localdb_instance_name": "CapstoneLocalDB",
            "instance_correlation": "PHYSICAL_NAME_MATCHES_OBSERVED_PIPE",
        }
        if type(actual) is not dict or any(type(actual.get(k)) is not type(v) or actual.get(k) != v for k, v in expected.items()):
            raise AgentError("TARGET_NOT_CONFIGURED", "Observed native identity differs from the approved LocalDB target.")
        if any(type(actual.get(key)) is not str or not actual[key] for key in ("engine_server_name", "localdb_pipe")):
            raise AgentError("TARGET_NOT_CONFIGURED", "Physical LocalDB identity correlation evidence is required.")

    def _public_identity(self, actual: dict[str, Any]) -> dict[str, Any]:
        return {key: actual[key] for key in (
            "server", "database", "windows_user", "engine_major", "is_localdb", "transaction_count",
            "evidence_kind", "engine_server_name", "localdb_instance_name", "localdb_pipe", "instance_correlation",
        )}

    def _prior_success(self, record: dict[str, Any], request: SQLExecutionRequest, request_fingerprint: str) -> None:
        receipt = record.get("receipt")
        if record.get("request") != request.as_dict() or type(receipt) is not dict:
            raise AgentError("OUTCOME_UNKNOWN", "Stored request or receipt is invalid; automatic replay is prohibited.")
        if record.get("receipt_sha256") != _receipt_digest(receipt):
            raise AgentError("OUTCOME_UNKNOWN", "Stored receipt integrity failed; automatic replay is prohibited.")
        expected = {
            "request_id": request.request_id, "operation": request.operation,
            "script_sha256": request.script_sha256, "design_sha256": request.design_sha256,
            "request_fingerprint": request_fingerprint, "status": "LIVE_PASS", "simulation": False,
            "database_activity": "EXECUTED", "outcome": "VERIFIED_EMPTY",
            "authorization_evidence_sha256": self.authorization.authorization_evidence_sha256,
        }
        if any(type(receipt.get(key)) is not type(value) or receipt.get(key) != value for key, value in expected.items()) or receipt.get("errors") != []:
            raise AgentError("OUTCOME_UNKNOWN", "Stored receipt is not a correlated, error-free live success.")
        self._identity(receipt.get("target_identity"))
        evidence = receipt.get("schema_evidence")
        if type(evidence) is not dict or evidence.get("evidence_kind") != "SQL_SERVER_CATALOG" or evidence.get("comparison") != "MATCH" or evidence.get("differences") != []:
            raise AgentError("OUTCOME_UNKNOWN", "Stored success lacks complete actual catalog evidence.")

    def _verify_empty(self, snapshot, receipt: dict[str, Any]) -> None:
        names = list(snapshot.expected_catalog["tables"])
        actual = self.backend.catalog_snapshot(names)
        differences = compare_catalog(snapshot.expected_catalog, actual)
        receipt["schema_evidence"] = {
            "evidence_kind": "SQL_SERVER_CATALOG", "comparison": "MATCH" if not differences else "MISMATCH",
            "differences": differences, "actual_catalog": actual,
        }
        if differences:
            raise AgentError("SCHEMA_MISMATCH", "Actual SQL Server catalog differs from the accepted DDL projection.")
        counts = self.backend.row_counts(names)
        receipt["row_counts"] = counts
        if type(counts) is not dict or set(counts) != set(names) or any(type(n) is not int or n != 0 for n in counts.values()):
            raise AgentError("NOT_EMPTY", "An actual row count is missing, invalid or nonzero.")
        identity = self.backend.identity()
        self._identity(identity)
        receipt["final_target_identity"] = self._public_identity(identity)
        receipt["object_results"] = [{"object": "dbo." + name, "status": "VERIFIED_EMPTY"} for name in names]

    def _safe_events(self) -> list[dict[str, Any]]:
        """Keep only the backend's structured, non-secret execution metadata."""
        events = getattr(self.backend, "events", [])
        if type(events) is not list:
            return [{"call": "INVALID_EVENT_COLLECTION"}]
        result = []
        allowed_calls = {
            "connect", "identity", "list_objects", "execute_ddl", "catalog_snapshot", "row_counts", "close",
            "connection_error", "identity_error", "close_error", "execute_ddl_result",
        }
        for event in events:
            if type(event) is not dict:
                result.append({"call": "INVALID_EVENT"})
                continue
            call = event.get("call")
            public = {"call": call if type(call) is str and call in allowed_calls else "UNRECOGNIZED_EVENT"}
            for key in ("script_sha256", "authorization_sha256", "lifecycle_sha256", "catalog_sha256"):
                value = event.get(key)
                if type(value) is str and re.fullmatch(r"[a-f0-9]{64}", value):
                    public[key] = value
            if event.get("target_profile_reference") == self.profile.reference:
                public["target_profile_reference"] = self.profile.reference
            if event.get("simulation") is False:
                public["simulation"] = False
            for key in ("count", "table_count"):
                if type(event.get(key)) is int and event[key] >= 0:
                    public[key] = event[key]
            if event.get("submission") == "ATTEMPTED":
                public["submission"] = "ATTEMPTED"
            if type(event.get("outcome")) is str and event["outcome"] in {"UNKNOWN", "BATCH_RESULTS_CONSUMED"}:
                public["outcome"] = event["outcome"]
            if event.get("automatic_retry") is False:
                public["automatic_retry"] = False
            if type(event.get("code")) is str and event["code"] in {"TARGET_IDENTITY_MISMATCH", "CONNECTION_CLOSE_FAILED"}:
                public["code"] = event["code"]
            diagnostic = event.get("diagnostic", event)
            if type(diagnostic) is dict:
                state = diagnostic.get("sqlstate")
                native = diagnostic.get("native_codes")
                safe = {}
                if type(state) is str and re.fullmatch(r"[A-Z0-9]{5}", state):
                    safe["sqlstate"] = state
                states = diagnostic.get("sqlstates")
                if type(states) is list and all(type(s) is str and re.fullmatch(r"[A-Z0-9]{5}", s) for s in states):
                    safe["sqlstates"] = states
                if type(native) is list and all(type(n) is int for n in native):
                    safe["native_codes"] = native
                if type(diagnostic.get("category")) is str and diagnostic["category"] in {"TLS_VALIDATION_FAILED", "ODBC_CONNECTION_FAILED"}:
                    safe["category"] = diagnostic["category"]
                if safe:
                    public["diagnostic"] = safe
            result.append(public)
        return result

    def execute(self, request: SQLExecutionRequest) -> dict[str, Any]:
        """Execute once or recheck trusted success; unknown/failed never retries."""
        snapshot = self._preflight(request)
        request_fingerprint = fingerprint(request, self.profile)
        prior = self.store.claim(request, request_fingerprint)
        if prior is not None:
            if prior.get("journal_state") == "FAILED":
                raise AgentError("REPLAY_REQUIRES_REVIEW", "The prior request failed; explicit review is required.")
            if prior.get("journal_state") != "COMPLETED":
                raise AgentError("OUTCOME_UNKNOWN", "The prior request outcome is unresolved; automatic replay is prohibited.")
            self._prior_success(prior, request, request_fingerprint)
        receipt: dict[str, Any] = {
            "request_id": request.request_id, "operation": request.operation,
            "script_sha256": request.script_sha256, "design_sha256": request.design_sha256,
            "request_fingerprint": request_fingerprint,
            "authorization_evidence_sha256": self.authorization.authorization_evidence_sha256,
            "authorization_scope": asdict(self.authorization), "target_identity": None,
            "status": "LIVE_FAIL", "simulation": False, "database_activity": "NOT_EXECUTED",
            "outcome": "NOT_EXECUTED", "idempotent_recheck": prior is not None,
            "object_results": [], "errors": [], "schema_evidence": {}, "row_counts": {},
            "baseline_evidence": snapshot.evidence, "started_at_utc": _now(),
        }
        execution_attempted = False
        execution_returned = False
        phase = "CONNECTION"

        def failed_outcome() -> str:
            if execution_attempted and not execution_returned:
                return "UNKNOWN"
            if execution_returned or prior is not None:
                return "APPLIED_VERIFICATION_FAILED"
            return "NOT_EXECUTED"

        try:
            identity = self.backend.connect(self.profile)
            self._identity(identity)
            receipt["target_identity"] = self._public_identity(identity)
            receipt["database_activity"] = "READ_ONLY_RECHECK" if prior is not None else "CONNECTED"
            if prior is None:
                phase = "EMPTY_TARGET_CHECK"
                objects = self.backend.list_objects()
                if type(objects) is not list or objects:
                    raise AgentError("OBJECT_ALREADY_EXISTS", "Target is not independently confirmed empty; no overwrite or reset is permitted.")
                phase = "DDL_EXECUTION"
                execution_attempted = True
                receipt["database_activity"] = "EXECUTION_ATTEMPTED"
                receipt["outcome"] = "UNKNOWN"
                self.backend.execute_ddl(snapshot.ddl_bytes.decode("utf-8"))
                execution_returned = True
                receipt["database_activity"] = "EXECUTED"
                receipt["outcome"] = "APPLIED"
                identity = self.backend.identity()
                self._identity(identity)
                receipt["post_ddl_identity"] = self._public_identity(identity)
            phase = "STRUCTURE_VERIFICATION"
            self._verify_empty(snapshot, receipt)
            receipt["status"] = "LIVE_PASS"
            receipt["outcome"] = "VERIFIED_EMPTY"
            # A trusted replay carries historical DDL execution provenance while
            # this invocation is explicitly marked as a read-only recheck.
            if prior is not None:
                receipt["database_activity"] = "EXECUTED"
                receipt["current_invocation_activity"] = "READ_ONLY_RECHECK"
                receipt["prior_receipt_sha256"] = prior["receipt_sha256"]
        except AgentError as exc:
            receipt["errors"].append({"code": exc.code, "message": exc.message, "phase": phase})
            receipt["status"] = "LIVE_FAIL"
            receipt["outcome"] = failed_outcome()
        except BackendExecutionError as exc:
            code = exc.code if type(exc.code) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", exc.code) else "BACKEND_ERROR"
            receipt["errors"].append({"code": code, "message": "The native backend reported a failure; raw driver details are withheld.", "phase": phase})
            receipt["status"] = "LIVE_FAIL"
            receipt["outcome"] = failed_outcome()
        except Exception:
            receipt["errors"].append({"code": "UNEXPECTED_EXECUTION_ERROR", "message": "Execution or verification did not complete; no raw exception text is published.", "phase": phase})
            receipt["status"] = "LIVE_FAIL"
            receipt["outcome"] = failed_outcome()
        finally:
            try:
                self.backend.close()
            except Exception:
                receipt["errors"].append({"code": "CLOSE_FAILED", "message": "The native connection did not close cleanly."})
                receipt["status"] = "LIVE_FAIL"
                receipt["outcome"] = failed_outcome()
        receipt["finished_at_utc"] = _now()
        receipt["backend_events"] = self._safe_events()
        state = "COMPLETED" if receipt["status"] == "LIVE_PASS" else ("UNKNOWN" if receipt["outcome"] == "UNKNOWN" else "FAILED")
        self.store.write(request.request_id, {
            "journal_state": state, "request_fingerprint": request_fingerprint,
            "request": request.as_dict(), "receipt_sha256": _receipt_digest(receipt), "receipt": receipt,
        })
        return receipt
