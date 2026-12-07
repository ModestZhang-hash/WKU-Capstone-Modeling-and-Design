"""Allowlisted SELECT-only catalog collection with durable native diagnostics."""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from traceability_sql_agent.baseline import AcceptedBaseline
from traceability_sql_agent.backend import BackendExecutionError
from traceability_sql_agent.contracts import AgentError
from traceability_sql_agent.live_backend import safe_driver_diagnostics
from traceability_sql_agent.odbc_backend import ODBCSession


PROJECT = Path(__file__).resolve().parents[2]
SOURCE = PROJECT / "src/traceability_sql_agent/odbc_backend.py"
SOURCE_SHA256 = "4397251dece6b6231bf49a16df591263d72316f8d1c1b7720e45b01549796c8e"


def approved_queries() -> dict[str, str]:
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise AgentError("SOURCE_CHANGED", "Original collector source differs from its preserved C4-A digest.")
    result = {}
    for node in ast.walk(ast.parse(data)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found = re.match(r"/\* SQL_AGENT:(\w+) \*/\s*SELECT\b", node.value)
            if found:
                result[found.group(1)] = node.value
    expected = {"IDENTITY", "OBJECTS", "TABLES", "COLUMNS", "INDEXES", "FOREIGN_KEYS", "CHECKS", "OTHER_OBJECTS", "ROW_COUNT"}
    if set(result) != expected:
        raise AgentError("QUERY_ALLOWLIST_INVALID", "Pinned collector SELECT inventory differs from its expected set.")
    return result


class ReadOnlyCatalogSession(ODBCSession):
    def __init__(self, connection, profile, *, mode: str, evidence_dir: Path):
        super().__init__(connection, profile)
        if mode not in {"diagnose", "fixed"}:
            raise AgentError("INVALID_REQUEST", "Unsupported read-only collection mode.")
        self.mode = mode
        self.evidence_dir = Path(evidence_dir).resolve()
        if not self.evidence_dir.is_relative_to((PROJECT / "artifacts/database").resolve()):
            raise AgentError("INVALID_REQUEST", "Read-only diagnostics must remain in the database artifact tree.")
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.events: list[dict[str, Any]] = []
        self.queries = approved_queries()
        self.names = set(AcceptedBaseline(PROJECT).verify().expected_catalog["tables"])

    def _persist(self):
        target = self.evidence_dir / "query_diagnostics.json"
        temporary = target.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(self.events, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)

    def _approved(self, sql: str, parameters: tuple) -> str:
        if parameters:
            raise AgentError("READ_ONLY_SCOPE_VIOLATION", "Parameterized or arbitrary diagnostic SQL is not admitted.")
        for name, original in self.queries.items():
            if name != "ROW_COUNT" and sql == original:
                return name
        for name in self.names:
            if sql == "/* SQL_AGENT:ROW_COUNT */ SELECT COUNT_BIG(*) AS row_count FROM [dbo].[" + name + "];":
                return "ROW_COUNT:" + name
        raise AgentError("READ_ONLY_SCOPE_VIOLATION", "Only pinned catalog SELECTs and exact approved table counts are admitted.")

    def _query_text(self, sql: str, marker: str) -> str:
        # Native original-query evidence: COLUMNS/fetch failed HY106 at
        # column-index=9 (seed_value, sql_variant from the LEFT JOIN). The
        # accepted DDL has integer identities. Cast only their metadata transport
        # values, preserving NULL, aliases, joins and every other catalog field.
        if self.mode == "fixed" and marker == "COLUMNS":
            before = "ic.seed_value,ic.increment_value,dc.definition"
            after = "CONVERT(bigint,ic.seed_value) AS seed_value,CONVERT(bigint,ic.increment_value) AS increment_value,dc.definition"
            if sql.count(before) != 1:
                raise AgentError("QUERY_ALLOWLIST_INVALID", "Pinned identity metadata projection has changed.")
            return sql.replace(before, after)
        return sql

    def _rows(self, sql: str, parameters: tuple = ()) -> list[dict[str, Any]]:
        marker = self._approved(sql, parameters)
        query = self._query_text(sql, marker)
        event = {"marker": marker, "source_sha256": hashlib.sha256(sql.encode()).hexdigest(),
            "query_sha256": hashlib.sha256(query.encode()).hexdigest(), "mode": self.mode,
            "status": "IN_PROGRESS", "phase": "cursor"}
        self.events.append(event)
        self._persist()
        cursor = None
        try:
            cursor = self.connection.cursor()
            event["phase"] = "execute"
            cursor.execute(query)
            event["phase"] = "description"
            description = cursor.description or []
            event["columns"] = [{"name": str(c[0]), "python_type": str(c[1]),
                "internal_size": c[3], "precision": c[4], "scale": c[5], "nullable": c[6]} for c in description]
            names = [str(c[0]) for c in description]
            event["phase"] = "fetch"
            rows = cursor.fetchall()
            event["phase"] = "materialize"
            result = [dict(zip(names, row)) for row in rows]
            event.update(status="PASS", row_count=len(result), phase="complete")
            return result
        except Exception as exc:
            event.update(status="FAIL", exception_type=type(exc).__name__, diagnostic=safe_driver_diagnostics(exc))
            message = " | ".join(str(v) for v in getattr(exc, "args", ()))[:8192]
            message = re.sub(r"(?i)(password|pwd|access_token)\s*=\s*[^;\s]+", r"\1=[REDACTED]", message)
            event["message"] = message
            raise BackendExecutionError("CATALOG_READ_FAILED", outcome_unknown=False) from None
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    event["cursor_close"] = "FAILED"
                    event["status"] = "FAIL"
                    self._persist()
                    raise BackendExecutionError("CURSOR_CLOSE_FAILED", outcome_unknown=False) from None
            self._persist()

    def execute_ddl(self, script_text):
        raise AgentError("READ_ONLY_SCOPE_VIOLATION", "DDL is forbidden in the catalog inspection stage.")

    def close(self):
        try:
            self.connection.close()
            self.events.append({"marker": "CONNECTION_CLOSE", "status": "PASS"})
        except Exception:
            self.events.append({"marker": "CONNECTION_CLOSE", "status": "FAIL"})
            raise BackendExecutionError("CONNECTION_CLOSE_FAILED", outcome_unknown=False) from None
        finally:
            self._persist()
