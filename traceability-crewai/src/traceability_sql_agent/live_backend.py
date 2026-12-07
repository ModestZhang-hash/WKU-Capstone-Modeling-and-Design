"""Explicitly authorized native adapter for the dedicated LocalDB target.

The C4-A adapter remains closed. This separate adapter binds native activity to
the new authorization digest and to the running instance's observed pipe. It
uses the accepted alias for connection and independently correlates the physical
server name with the pipe token. Driver diagnostics publish classifications and
numeric identifiers only, never raw connection strings or exception messages.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from typing import Any

from .backend import BackendExecutionError
from .baseline import DDL_SHA256, digest
from .contracts import AgentError, TargetProfile
from .odbc_backend import ODBCSession, _connection_string


_PIPE = re.compile(r"np:\\\\\.\\pipe\\(LOCALDB#[0-9A-F]+)\\tsql\\query", re.IGNORECASE)
_VERSION = re.compile(r"15\.\d+\.\d+\.\d+")


def _native_driver():
    import pyodbc
    return pyodbc


def _windows_identity() -> str:
    """Read the process account from Windows, not environment variables."""
    import ctypes
    import os
    from ctypes import wintypes
    if os.name != "nt":
        raise AgentError("TARGET_IDENTITY_UNAVAILABLE", "Native Windows identity is required.")
    function = ctypes.WinDLL("secur32", use_last_error=True).GetUserNameExW
    function.argtypes = [ctypes.c_int, wintypes.LPWSTR, ctypes.POINTER(wintypes.ULONG)]
    function.restype = wintypes.BOOLEAN
    size = wintypes.ULONG(32768)
    buffer = ctypes.create_unicode_buffer(size.value)
    if not function(2, buffer, ctypes.byref(size)) or not buffer.value:
        raise AgentError("TARGET_IDENTITY_UNAVAILABLE", "Windows account lookup failed.")
    return buffer.value


def safe_driver_diagnostics(error: Exception) -> dict[str, Any]:
    """Extract bounded SQLSTATE/native codes without retaining driver text."""
    states: set[str] = set()
    native_codes: set[int] = set()
    tls = False
    for item in error.args:
        if not isinstance(item, str):
            continue
        # A bounded scan avoids publishing or storing arbitrary driver payloads.
        value = item[:16384]
        if re.fullmatch(r"[A-Z0-9]{5}", value):
            states.add(value)
        states.update(re.findall(r"\[([A-Z0-9]{5})\]", value))
        native_codes.update(int(code) for code in re.findall(r"\((-?\d{1,11})\)", value))
        lowered = value.lower()
        tls = tls or any(term in lowered for term in (
            "certificate", "ssl provider", "tls", "证书", "certification path",
        ))
    return {
        "category": "TLS_VALIDATION_FAILED" if tls else "ODBC_CONNECTION_FAILED",
        "sqlstates": sorted(states), "native_codes": sorted(native_codes),
    }


def _validated_lifecycle(value: dict[str, Any], profile: TargetProfile) -> dict[str, str]:
    if type(value) is not dict:
        raise AgentError("INSTANCE_EVIDENCE_INVALID", "Observed LocalDB lifecycle evidence is required.")
    keys = ("name", "owner", "version", "state", "pipe")
    if any(type(value.get(key)) is not str or not value[key] for key in keys):
        raise AgentError("INSTANCE_EVIDENCE_INVALID", "LocalDB lifecycle evidence is incomplete.")
    evidence = {key: value[key] for key in keys}
    if (evidence["name"] != "CapstoneLocalDB"
        or evidence["owner"].casefold() != profile.windows_user.casefold()
        or not _VERSION.fullmatch(evidence["version"])
        or evidence["state"] != "Running"
        or not _PIPE.fullmatch(evidence["pipe"])):
        raise AgentError("INSTANCE_EVIDENCE_INVALID", "Observed instance differs from the approved running target.")
    return evidence


class LivePyodbcBackend:
    """One native attempt; no retries, DML, initialization, or instance lifecycle."""

    kind = "live"

    def __init__(self, *, authorization_sha256: str, lifecycle_evidence: dict[str, Any]):
        if type(authorization_sha256) is not str or not re.fullmatch(r"[a-f0-9]{64}", authorization_sha256):
            raise AgentError("STAGE_NOT_AUTHORIZED", "A recorded live authorization SHA-256 is required.")
        self.authorization_sha256 = authorization_sha256
        self._lifecycle = _validated_lifecycle(lifecycle_evidence, TargetProfile())
        self.lifecycle_sha256 = hashlib.sha256(json.dumps(self._lifecycle, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.events: list[dict[str, Any]] = []
        self.session: ODBCSession | None = None
        self._attempted = False
        self._ddl_attempted = False

    def _record(self, call: str, **values: Any) -> None:
        self.events.append({"call": call, "simulation": False, **values})

    def connect(self, profile: TargetProfile) -> dict[str, Any]:
        profile.validate()
        if self._attempted:
            raise AgentError("RETRY_FORBIDDEN", "A native adapter permits one connection attempt only.")
        if _windows_identity().casefold() != profile.windows_user.casefold():
            raise AgentError("TARGET_IDENTITY_MISMATCH", "Current Windows account differs from the approved owner.")
        self._attempted = True
        self._record("connect", target_profile_reference=profile.reference,
                     authorization_sha256=self.authorization_sha256, lifecycle_sha256=self.lifecycle_sha256)
        connection = None
        try:
            connection = _native_driver().connect(_connection_string(profile), autocommit=True, timeout=10)
        except Exception as error:
            diagnostics = safe_driver_diagnostics(error)
            self._record("connection_error", **diagnostics)
            raise BackendExecutionError(diagnostics["category"], outcome_unknown=False) from None
        try:
            self.session = ODBCSession(connection, profile)
            return self.identity()
        except Exception:
            # Identity rejection still closes the acquired native connection.
            try:
                connection.close()
                self._record("close", reason="identity_rejected")
            except Exception:
                self._record("close_error", code="CONNECTION_CLOSE_FAILED")
                self.session = None
                raise BackendExecutionError("IDENTITY_REJECTED_AND_CLOSE_FAILED", outcome_unknown=False) from None
            self.session = None
            raise

    def _connected(self) -> ODBCSession:
        if self.session is None:
            raise AgentError("NATIVE_SESSION_REQUIRED", "No validated native target session exists.")
        return self.session

    def identity(self) -> dict[str, Any]:
        session = self._connected()
        identity = session.identity()
        profile = session.profile
        pipe_match = _PIPE.fullmatch(self._lifecycle["pipe"])
        expected_physical = pipe_match.group(1) if pipe_match else ""
        physical = identity.get("engine_server_name")
        matches = (
            type(physical) is str and "\\" in physical
            and physical.rsplit("\\", 1)[1].casefold() == expected_physical.casefold()
            and identity.get("server") == profile.server
            and identity.get("database") == profile.database
            and type(identity.get("engine_major")) is int and identity["engine_major"] == 15
            and identity.get("is_localdb") is True
            and type(identity.get("windows_user")) is str
            and identity["windows_user"].casefold() == profile.windows_user.casefold()
            and type(identity.get("transaction_count")) is int and identity["transaction_count"] == 0
            and identity.get("evidence_kind") == "SQL_SERVER_CATALOG"
        )
        if not matches:
            self._record("identity_error", code="TARGET_IDENTITY_MISMATCH")
            raise BackendExecutionError("TARGET_IDENTITY_MISMATCH", outcome_unknown=False)
        identity.update({
            "localdb_instance_name": self._lifecycle["name"],
            "localdb_pipe": self._lifecycle["pipe"],
            "instance_correlation": "PHYSICAL_NAME_MATCHES_OBSERVED_PIPE",
            "lifecycle_sha256": self.lifecycle_sha256,
        })
        self._record("identity", identity=deepcopy(identity))
        return identity

    def list_objects(self) -> list[str]:
        result = self._connected().list_objects()
        self._record("list_objects", count=len(result))
        return result

    def execute_ddl(self, script_text: str) -> None:
        if type(script_text) is not str or digest(script_text.encode("utf-8")) != DDL_SHA256:
            raise AgentError("DIGEST_MISMATCH", "Only the exact accepted DDL may be submitted.")
        session = self._connected()
        if self._ddl_attempted:
            raise AgentError("RETRY_FORBIDDEN", "A native adapter permits one DDL submission only.")
        self._ddl_attempted = True
        self._record("execute_ddl", script_sha256=DDL_SHA256, submission="ATTEMPTED")
        try:
            session.execute_ddl(script_text)
        except BackendExecutionError:
            self._record("execute_ddl_result", outcome="UNKNOWN", automatic_retry=False)
            raise
        self._record("execute_ddl_result", outcome="BATCH_RESULTS_CONSUMED")

    def catalog_snapshot(self, table_names: list[str]) -> dict[str, Any]:
        result = self._connected().catalog_snapshot(table_names)
        payload = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self._record("catalog_snapshot", catalog_sha256=hashlib.sha256(payload).hexdigest(), table_count=len(result["tables"]))
        return result

    def row_counts(self, table_names: list[str]) -> dict[str, int]:
        result = self._connected().row_counts(table_names)
        self._record("row_counts", counts=deepcopy(result))
        return result

    def close(self) -> None:
        if self.session is None:
            return
        try:
            self.session.close()
        except Exception:
            self._record("close_error", code="CONNECTION_CLOSE_FAILED")
            raise BackendExecutionError("CONNECTION_CLOSE_FAILED", outcome_unknown=False) from None
        self.session = None
        self._record("close")
