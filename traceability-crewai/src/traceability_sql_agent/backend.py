"""Connection-free recording double and backend protocol.

execute_ddl records a digest and projects an in-memory Python dictionary. It
does not interpret or execute SQL and does not use any database, including
SQLite. Simulated catalog matching cannot establish SQL Server compatibility.
"""

from copy import deepcopy
import hashlib
from typing import Any, Protocol

from .contracts import TargetProfile


class ExecutionBackend(Protocol):
    kind: str

    def connect(self, profile: TargetProfile) -> dict[str, Any]: ...
    def list_objects(self) -> list[str]: ...
    def execute_ddl(self, script_text: str) -> None: ...
    def catalog_snapshot(self, table_names: list[str]) -> dict[str, Any]: ...
    def row_counts(self, table_names: list[str]) -> dict[str, int]: ...
    def close(self) -> None: ...


class BackendExecutionError(RuntimeError):
    """Safe error classification, without embedding a driver error message."""

    def __init__(self, code: str, *, outcome_unknown: bool = True):
        self.code = code
        self.outcome_unknown = outcome_unknown
        super().__init__("Backend execution failed; no raw exception text is published.")


class RecordingBackend:
    """Python-only scripted backend for evidence of call order and error paths."""

    kind = "recording"

    def __init__(
        self,
        expected_catalog: dict[str, Any],
        *,
        identity: dict[str, Any] | None = None,
        fail_at: str | None = None,
        row_counts_override: dict[str, int] | None = None,
        existing_objects: list[str] | None = None,
        catalog_override: dict[str, Any] | None = None,
    ):
        self.expected = deepcopy(expected_catalog)
        p = TargetProfile()
        self.identity = identity or {
            "server": p.server, "database": p.database,
            "windows_user": p.windows_user, "engine_major": p.engine_major,
            "is_localdb": True, "transaction_count": 0,
            "evidence_kind": "RECORDING_DOUBLE",
        }
        self.fail_at = fail_at
        self.existing_objects = list(existing_objects or [])
        self.catalog_override = deepcopy(catalog_override)
        self.row_counts_override = deepcopy(row_counts_override)
        self.events: list[dict[str, Any]] = []
        self.provisioned = False

    def _record(self, name: str, **values: Any) -> None:
        self.events.append({"call": name, **values})
        if self.fail_at == name:
            raise BackendExecutionError("SIMULATED_BACKEND_ERROR", outcome_unknown=(name == "execute_ddl"))

    def connect(self, profile: TargetProfile) -> dict[str, Any]:
        self._record("connect", target_profile_reference=profile.reference, simulation=True)
        return deepcopy(self.identity)

    def list_objects(self) -> list[str]:
        self._record("list_objects")
        if self.provisioned:
            return ["dbo." + name for name in self.expected["tables"]]
        return list(self.existing_objects)

    def execute_ddl(self, script_text: str) -> None:
        self._record("execute_ddl", script_sha256=hashlib.sha256(script_text.encode("utf-8")).hexdigest(), simulation=True)
        self.provisioned = True

    def catalog_snapshot(self, table_names: list[str]) -> dict[str, Any]:
        self._record("catalog_snapshot", table_names=list(table_names))
        if self.catalog_override is not None:
            return deepcopy(self.catalog_override)
        if not self.provisioned:
            return {"schema": "dbo", "tables": {}, "other_objects": []}
        return deepcopy(self.expected)

    def row_counts(self, table_names: list[str]) -> dict[str, int]:
        self._record("row_counts", table_names=list(table_names))
        return deepcopy(self.row_counts_override) if self.row_counts_override is not None else {name: 0 for name in table_names}

    def close(self) -> None:
        self._record("close")
