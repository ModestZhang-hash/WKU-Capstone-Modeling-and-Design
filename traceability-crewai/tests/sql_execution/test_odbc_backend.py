"""ODBC cursor doubles only; no driver connection and no SQL engine."""
from dataclasses import replace
from pathlib import Path
import re

import pytest

from traceability_sql_agent.backend import BackendExecutionError
from traceability_sql_agent.baseline import SCRIPT_REFERENCE
from traceability_sql_agent.contracts import AgentError, TargetProfile
from traceability_sql_agent.odbc_backend import ODBCSession, PyodbcBackend


ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / SCRIPT_REFERENCE).read_text(encoding="utf-8")


class Cursor:
    def __init__(self, connection):
        self.owner = connection
        self.description = None
        self.rows = []
        self.closed = False

    def execute(self, sql, parameters=()):
        self.owner.calls.append((sql, parameters))
        marker = re.search(r"SQL_AGENT:(\w+)", sql)
        self.marker = marker.group(1) if marker else "DDL"
        if self.owner.fail == self.marker:
            raise RuntimeError("SECRET driver message password=never-publish")
        rows = self.owner.responses.get(self.marker, [])
        if rows:
            self.description = [(key,) for key in rows[0]]
            self.rows = [tuple(row.values()) for row in rows]
        return self

    def fetchall(self):
        return self.rows

    def nextset(self):
        self.owner.nextsets += 1
        if self.owner.fail == "NEXTSET":
            raise RuntimeError("SECRET late batch error")
        return self.owner.nextsets == 1

    def close(self):
        self.closed = True


class Connection:
    autocommit = True

    def __init__(self, responses=None, fail=None):
        self.responses = responses or {}
        self.fail = fail
        self.calls = []
        self.cursors = []
        self.nextsets = 0
        self.closed = False

    def cursor(self):
        cursor = Cursor(self)
        self.cursors.append(cursor)
        return cursor

    def close(self):
        self.closed = True


def identity_row(**changes):
    row = dict(database_name="CapstoneTraceability", engine_server_name=r"DELL\LOCALDB#observed",
        engine_major=15, is_localdb=1, windows_user=r"DELL\WIN", transaction_count=0,
        can_view_definition=1, can_create_table=1, can_alter_schema=1, can_select_schema=1,
        updateability="READ_WRITE")
    row.update(changes)
    return row


def test_native_backend_rejects_before_driver_even_when_kind_forged(monkeypatch):
    import pyodbc
    calls = []
    monkeypatch.setattr(pyodbc, "connect", lambda *a, **k: calls.append(a))
    backend = PyodbcBackend()
    backend.kind = "recording"
    with pytest.raises(AgentError) as caught:
        backend.connect(TargetProfile())
    assert caught.value.code == "STAGE_NOT_AUTHORIZED"
    assert calls == []


@pytest.mark.parametrize("operation", [
    lambda b: b.list_objects(), lambda b: b.execute_ddl(DDL),
    lambda b: b.catalog_snapshot(["artifact"]), lambda b: b.row_counts(["artifact"]),
])
def test_native_backend_operations_require_session(operation):
    with pytest.raises(AgentError):
        operation(PyodbcBackend())


def test_manual_commit_connection_rejected_without_cursor_calls():
    c = Connection()
    c.autocommit = False
    with pytest.raises(AgentError):
        ODBCSession(c, TargetProfile())
    assert c.calls == []


def test_actual_identity_evidence_not_replaced_by_endpoint_alias():
    c = Connection({"IDENTITY": [identity_row()]})
    actual = ODBCSession(c, TargetProfile()).identity()
    assert actual["engine_server_name"] == r"DELL\LOCALDB#observed"
    assert actual["server"] == r"(localdb)\CapstoneLocalDB"
    assert actual["database"] == "CapstoneTraceability"
    assert actual["is_localdb"] is True
    assert c.cursors[0].closed


@pytest.mark.parametrize("changes", [
    {"can_view_definition": 0}, {"can_create_table": 0}, {"can_alter_schema": 0},
    {"can_select_schema": 0}, {"can_view_definition": None}, {"updateability": "READ_ONLY"},
])
def test_permissions_must_be_explicit_before_catalog_is_trusted(changes):
    c = Connection({"IDENTITY": [identity_row(**changes)]})
    with pytest.raises(BackendExecutionError) as caught:
        ODBCSession(c, TargetProfile()).identity()
    assert caught.value.code == "TARGET_PERMISSIONS_INCOMPLETE"


def test_exact_ddl_recorded_as_one_batch_and_late_results_consumed():
    c = Connection()
    ODBCSession(c, TargetProfile()).execute_ddl(DDL)
    assert c.calls == [(DDL, ())]
    assert c.nextsets == 2
    assert c.cursors[0].closed


def test_modified_or_arbitrary_ddl_rejected_before_cursor():
    c = Connection()
    with pytest.raises(AgentError) as caught:
        ODBCSession(c, TargetProfile()).execute_ddl(DDL + "\n")
    assert caught.value.code == "DIGEST_MISMATCH"
    assert c.calls == []


@pytest.mark.parametrize("fail", ["DDL", "NEXTSET"])
def test_batch_failure_is_unknown_and_driver_details_are_suppressed(fail):
    c = Connection(fail=fail)
    with pytest.raises(BackendExecutionError) as caught:
        ODBCSession(c, TargetProfile()).execute_ddl(DDL)
    assert caught.value.outcome_unknown is True
    assert "SECRET" not in str(caught.value)
    assert c.cursors[0].closed


def test_metadata_cursor_errors_are_suppressed_and_closed():
    c = Connection(fail="OBJECTS")
    with pytest.raises(BackendExecutionError) as caught:
        ODBCSession(c, TargetProfile()).list_objects()
    assert caught.value.outcome_unknown is False
    assert "SECRET" not in str(caught.value)
    assert c.cursors[0].closed


def test_object_inventory_does_not_filter_away_non_table_conflicts():
    c = Connection({"OBJECTS": [dict(schema_name="dbo", object_name="artifact", object_type="V ")]})
    assert ODBCSession(c, TargetProfile()).list_objects() == ["dbo.artifact"]


def test_catalog_projection_reads_types_keys_directions_and_trust():
    c = Connection({
        "TABLES": [dict(schema_name="dbo", table_name="artifact")],
        "COLUMNS": [dict(table_name="artifact", column_name="artifact_id", ordinal=1,
            type_name="nvarchar", max_length=256, is_nullable=False,
            collation_name="Latin1_General_100_CI_AS_SC", computed_definition=None,
            is_persisted=None, seed_value=None, increment_value=None, default_definition=None)],
        "INDEXES": [dict(table_name="artifact", index_name="PK_artifact", type_desc="CLUSTERED",
            is_unique=True, is_primary_key=True, is_unique_constraint=False, is_disabled=False,
            filter_definition=None, column_name="__exact_artifact_id", key_ordinal=1,
            is_descending_key=False, is_included_column=False)],
        "FOREIGN_KEYS": [dict(table_name="artifact", constraint_name="FK_artifact_type", column_name="artifact_type_id",
            referenced_schema="dbo", referenced_table="artifact_type", referenced_column="artifact_type_id",
            constraint_column_id=1, delete_action="NO_ACTION", update_action="NO_ACTION", is_disabled=False, is_not_trusted=False)],
        "CHECKS": [dict(table_name="artifact", constraint_name="CK_name", definition="([Name] IS NOT NULL)", is_disabled=False, is_not_trusted=True)],
        "OTHER_OBJECTS": [dict(schema_name="dbo", object_name="unexpected_view", object_type="V ")],
    })
    actual = ODBCSession(c, TargetProfile()).catalog_snapshot(["artifact"])
    t = actual["tables"]["artifact"]
    assert t["columns"]["artifact_id"]["max_length"] == 256
    assert t["columns"]["artifact_id"]["nullable"] is False
    assert t["primary_key"]["columns"] == ["__exact_artifact_id"]
    assert t["primary_key"]["directions"] == ["ASC"]
    assert t["foreign_keys"]["FK_artifact_type"]["trusted"] is True
    assert t["checks"]["CK_name"]["trusted"] is False
    assert actual["other_objects"] == ["dbo.unexpected_view:V"]
    assert all(cursor.closed for cursor in c.cursors)
    assert all(sql.lstrip().startswith("/* SQL_AGENT:") for sql, _ in c.calls)


def test_exact_count_uses_count_big_and_safe_identifiers():
    c = Connection({"ROW_COUNT": [dict(row_count=0)]})
    assert ODBCSession(c, TargetProfile()).row_counts(["artifact"]) == {"artifact": 0}
    assert "COUNT_BIG(*)" in c.calls[0][0]
    assert "[dbo].[artifact]" in c.calls[0][0]
    with pytest.raises(AgentError):
        ODBCSession(c, TargetProfile()).row_counts(["artifact];DROP TABLE x"])
    assert len(c.calls) == 1


@pytest.mark.parametrize("value", [-1, True, None, "0"])
def test_invalid_count_evidence_is_rejected(value):
    c = Connection({"ROW_COUNT": [dict(row_count=value)]})
    with pytest.raises(BackendExecutionError):
        ODBCSession(c, TargetProfile()).row_counts(["artifact"])
