"""Deterministic SQL Server collaboration agent, C4-A offline release.

No live backend can be activated by this API. Database deployment remains a
separate future authorization. All current receipts are explicitly simulated.
"""

from datetime import datetime, timezone
import hashlib
import json
from typing import Any

from .backend import BackendExecutionError, ExecutionBackend, RecordingBackend
from .baseline import AcceptedBaseline, BaselineSnapshot, DESIGN_SHA256, DDL_SHA256, SCRIPT_REFERENCE
from .contracts import AgentError, SQLExecutionRequest, StagePolicy, TargetProfile, fingerprint
from .store import ReceiptStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _receipt_digest(receipt: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class SQLServerAgent:
    """Coordinate a frozen Code Agent delivery with a controlled SQL executor."""

    def __init__(
        self,
        baseline: AcceptedBaseline,
        profile: TargetProfile,
        backend: ExecutionBackend,
        store: ReceiptStore,
        policy: StagePolicy | None = None,
    ):
        self.baseline = baseline
        self.profile = profile
        self.backend = backend
        self.store = store
        self.policy = policy or StagePolicy()

    def _preflight(self, request: SQLExecutionRequest) -> BaselineSnapshot:
        if type(self.policy) is not StagePolicy:
            raise AgentError("STAGE_NOT_AUTHORIZED", "Only the locked C4-A stage policy is accepted.")
        self.policy.require_recording(getattr(self.backend, "kind", ""))
        # A duck-typed or subclassed backend could conceal a live connection.
        # The current authorization therefore admits this exact trusted class.
        if type(self.backend) is not RecordingBackend:
            raise AgentError("STAGE_NOT_AUTHORIZED", "Only the built-in connection-free recording backend is permitted.")
        if type(request) is not SQLExecutionRequest:
            raise AgentError("INVALID_REQUEST", "A validated SQLExecutionRequest is required.")
        if type(self.profile) is not TargetProfile:
            raise AgentError("TARGET_NOT_CONFIGURED", "A fixed approved target profile is required.")
        self.profile.validate()
        if request.operation != "PROVISION_EMPTY_SCHEMA":
            code = "OPERATION_NOT_IMPLEMENTED" if request.operation == "INITIALIZE_LOOKUPS" else "INVALID_REQUEST"
            raise AgentError(code, "This release supports empty-schema provisioning simulation only.")
        if request.target_profile_reference != self.profile.reference or request.database_name != self.profile.database:
            raise AgentError("TARGET_NOT_CONFIGURED", "Request target differs from the approved profile.")
        if request.script_reference != SCRIPT_REFERENCE:
            raise AgentError("INVALID_REQUEST", "Only the pinned Code Agent DDL reference is permitted.")
        if request.design_sha256 != DESIGN_SHA256 or request.script_sha256 != DDL_SHA256:
            raise AgentError("DIGEST_MISMATCH", "Request is not bound to the accepted Design and DDL.")
        return self.baseline.verify()

    def _identity(self, actual: dict[str, Any]) -> None:
        expected = {
            "server": self.profile.server,
            "database": self.profile.database,
            "windows_user": self.profile.windows_user,
            "engine_major": self.profile.engine_major,
            "is_localdb": True,
            "transaction_count": 0,
        }
        if not isinstance(actual, dict) or any(type(actual.get(k)) is not type(v) or actual.get(k) != v for k, v in expected.items()):
            raise AgentError("TARGET_NOT_CONFIGURED", "Observed target identity differs from the approved LocalDB target.")

    def _public_identity(self, actual: dict[str, Any]) -> dict[str, Any]:
        return {key: actual[key] for key in ("server", "database", "windows_user", "engine_major", "is_localdb", "transaction_count")}

    def _verify_empty(self, snapshot: BaselineSnapshot, receipt: dict[str, Any]) -> None:
        from .catalog import compare_catalog

        names = list(snapshot.expected_catalog["tables"])
        actual = self.backend.catalog_snapshot(names)
        differences = compare_catalog(snapshot.expected_catalog, actual)
        receipt["schema_evidence"] = {
            "evidence_kind": "RECORDING_DOUBLE",
            "comparison": "SIMULATED_MATCH" if not differences else "SIMULATED_MISMATCH",
            "differences": differences,
            "actual_catalog": actual,
        }
        if differences:
            raise AgentError("SCHEMA_MISMATCH", "Recorded catalog differs from the accepted SQL projection.")
        counts = self.backend.row_counts(names)
        receipt["row_counts"] = counts
        if not isinstance(counts, dict) or set(counts) != set(names) or any(type(n) is not int or n != 0 for n in counts.values()):
            raise AgentError("NOT_EMPTY", "A recorded row count is missing, invalid or nonzero.")
        receipt["object_results"] = [{"object": "dbo." + name, "status": "SIMULATED_VERIFIED_EMPTY"} for name in names]

    def _prior_success(self, record: dict[str, Any], request: SQLExecutionRequest, request_fingerprint: str) -> None:
        receipt = record.get("receipt")
        if record.get("request") != request.as_dict() or not isinstance(receipt, dict):
            raise AgentError("OUTCOME_UNKNOWN", "Stored request or receipt is invalid; automatic replay is prohibited.")
        if record.get("receipt_sha256") != _receipt_digest(receipt):
            raise AgentError("OUTCOME_UNKNOWN", "Stored receipt integrity check failed; automatic replay is prohibited.")
        expected = {
            "request_id": request.request_id, "operation": request.operation,
            "script_sha256": request.script_sha256, "design_sha256": request.design_sha256,
            "request_fingerprint": request_fingerprint, "status": "SIMULATED_PASS",
            "simulation": True, "database_activity": "NOT_RUN",
            "outcome": "SIMULATED_VERIFIED",
        }
        if any(type(receipt.get(k)) is not type(v) or receipt.get(k) != v for k, v in expected.items()):
            raise AgentError("OUTCOME_UNKNOWN", "Stored receipt is not correlated simulated success.")
        if receipt.get("errors") != []:
            raise AgentError("OUTCOME_UNKNOWN", "Stored success receipt contains errors; explicit review is required.")
        self._identity(receipt.get("target_identity"))

    def execute(self, request: SQLExecutionRequest) -> dict[str, Any]:
        """Execute the controlled *simulation*, durably journaling unknown results.

        Invalid scope, target and baseline requests fail before connect and
        before claiming a journal. An existing non-success claim never replays.
        """
        snapshot = self._preflight(request)
        request_fingerprint = fingerprint(request, self.profile)
        prior = self.store.claim(request, request_fingerprint)
        if prior is not None:
            if prior.get("journal_state") == "FAILED":
                raise AgentError("REPLAY_REQUIRES_REVIEW", "The earlier request failed; explicit review is required before a new attempt.")
            if prior.get("journal_state") != "COMPLETED":
                raise AgentError("OUTCOME_UNKNOWN", "An earlier request was not independently completed; automatic replay is prohibited.")
            self._prior_success(prior, request, request_fingerprint)
        receipt: dict[str, Any] = {
            "request_id": request.request_id,
            "operation": request.operation,
            "script_sha256": request.script_sha256,
            "target_identity": None,
            "status": "SIMULATED_FAIL",
            "object_results": [], "errors": [], "schema_evidence": {}, "row_counts": {},
            "design_sha256": request.design_sha256,
            "request_fingerprint": request_fingerprint,
            "simulation": True, "database_activity": "NOT_RUN",
            "started_at_utc": _now(), "outcome": "NOT_EXECUTED", "idempotent_recheck": prior is not None,
            "limitation": "Python recording double only; no SQL Server connection, SQL parsing/execution or real catalog verification.",
        }
        execution_started = False
        try:
            identity = self.backend.connect(self.profile)
            self._identity(identity)
            receipt["target_identity"] = self._public_identity(identity)
            if prior is None:
                objects = self.backend.list_objects()
                if not isinstance(objects, list) or objects:
                    receipt["object_results"] = [{"object": str(name), "status": "SIMULATED_EXISTING"} for name in (objects if isinstance(objects, list) else [])]
                    raise AgentError("OBJECT_ALREADY_EXISTS", "Target contains recorded objects; destructive reset is prohibited.")
                execution_started = True
                receipt["outcome"] = "UNKNOWN"
                # Decode exactly the byte sequence that passed the pinned digest.
                self.backend.execute_ddl(snapshot.ddl_bytes.decode("utf-8"))
                receipt["outcome"] = "SIMULATED_APPLIED"
            self._verify_empty(snapshot, receipt)
            receipt["status"] = "SIMULATED_PASS"
            receipt["outcome"] = "SIMULATED_VERIFIED"
        except AgentError as exc:
            receipt["errors"].append({"code": exc.code, "message": exc.message})
            if receipt["outcome"] == "SIMULATED_APPLIED" or prior is not None:
                receipt["outcome"] = "SIMULATED_APPLIED_VERIFICATION_FAILED"
        except BackendExecutionError as exc:
            receipt["errors"].append({"code": "EXECUTION_FAILED" if execution_started else "CONNECTION_FAILED", "message": "The recording backend reported a failure; no driver message is published.", "backend_code": exc.code})
            if execution_started:
                receipt["outcome"] = "UNKNOWN" if exc.outcome_unknown else "SIMULATED_APPLIED_VERIFICATION_FAILED"
        except Exception:
            receipt["errors"].append({"code": "EXECUTION_FAILED", "message": "An unexpected backend or verification error occurred; details are withheld from the receipt."})
            if execution_started:
                receipt["outcome"] = "UNKNOWN"
        finally:
            try:
                self.backend.close()
            except Exception:
                receipt["errors"].append({"code": "CLOSE_FAILED", "message": "Backend close did not complete cleanly."})
                receipt["status"] = "SIMULATED_FAIL"
                if execution_started:
                    receipt["outcome"] = "UNKNOWN"
        receipt["finished_at_utc"] = _now()
        receipt["backend_events"] = list(self.backend.events)
        state = "COMPLETED" if receipt["status"] == "SIMULATED_PASS" else ("UNKNOWN" if receipt["outcome"] == "UNKNOWN" else "FAILED")
        self.store.write(request.request_id, {
            "journal_state": state, "request_fingerprint": request_fingerprint,
            "request": request.as_dict(), "receipt_sha256": _receipt_digest(receipt), "receipt": receipt,
        })
        return receipt
