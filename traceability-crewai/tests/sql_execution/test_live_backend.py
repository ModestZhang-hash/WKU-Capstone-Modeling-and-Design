"""Native adapter contract tests use injected driver/cursor doubles exclusively."""
from dataclasses import replace
from pathlib import Path
import json
import re
from types import SimpleNamespace

import pytest

from traceability_sql_agent import live_backend as native
from traceability_sql_agent.backend import BackendExecutionError
from traceability_sql_agent.baseline import SCRIPT_REFERENCE
from traceability_sql_agent.contracts import AgentError, TargetProfile


ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / SCRIPT_REFERENCE).read_text(encoding="utf-8")


def evidence(**changes):
    value = {"name": "CapstoneLocalDB", "owner": r"DELL\WIN", "version": "15.0.4382.1",
             "state": "Running", "pipe": r"np:\\.\pipe\LOCALDB#ABC01234\tsql\query"}
    value.update(changes)
    return value


def identity(**changes):
    value = {"database_name": "CapstoneTraceability", "engine_server_name": r"DELL\LOCALDB#ABC01234",
             "engine_major": 15, "is_localdb": 1, "windows_user": r"DELL\WIN", "transaction_count": 0,
             "can_view_definition": 1, "can_create_table": 1, "can_alter_schema": 1,
             "can_select_schema": 1, "updateability": "READ_WRITE"}
    value.update(changes)
    return value


class Cursor:
    def __init__(self, connection):
        self.owner = connection
        self.description = []
        self.rows = []

    def execute(self, sql, parameters=()):
        self.owner.calls.append((sql, parameters))
        marker = re.search(r"SQL_AGENT:(\w+)", sql)
        marker = marker.group(1) if marker else "DDL"
        if self.owner.fail == marker:
            raise RuntimeError("PRIVATE password=secret")
        records = self.owner.responses.get(marker, [])
        self.description = [(key,) for key in records[0]] if records else []
        self.rows = [tuple(row.values()) for row in records]
        return self

    def fetchall(self):
        return self.rows

    def nextset(self):
        self.owner.nextsets += 1
        if self.owner.fail == "NEXTSET":
            raise RuntimeError("PRIVATE late error")
        return self.owner.nextsets == 1

    def close(self):
        self.owner.closed_cursors += 1


class Connection:
    autocommit = True

    def __init__(self, row=None):
        self.responses = {"IDENTITY": [identity() if row is None else row]}
        self.calls = []
        self.fail = None
        self.closed = False
        self.close_fail = False
        self.closed_cursors = 0
        self.nextsets = 0

    def cursor(self):
        return Cursor(self)

    def close(self):
        if self.close_fail:
            raise RuntimeError("PRIVATE close failure")
        self.closed = True


def adapter(monkeypatch, connection=None, observed=None):
    connection = connection or Connection()
    driver_calls = []

    def fake_connect(*args, **kwargs):
        driver_calls.append((args, kwargs))
        return connection

    monkeypatch.setattr(native, "_native_driver", lambda: SimpleNamespace(connect=fake_connect))
    monkeypatch.setattr(native, "_windows_identity", lambda: r"DELL\WIN")
    backend = native.LivePyodbcBackend(authorization_sha256="a" * 64, lifecycle_evidence=observed or evidence())
    return backend, connection, driver_calls


@pytest.mark.parametrize("value", [None, "", "a" * 63, "A" * 64, 7, True])
def test_authorization_digest_required(value):
    with pytest.raises(AgentError) as caught:
        native.LivePyodbcBackend(authorization_sha256=value, lifecycle_evidence=evidence())
    assert caught.value.code == "STAGE_NOT_AUTHORIZED"


@pytest.mark.parametrize("changes", [
    {"name": "MSSQLLocalDB"}, {"name": "capstonelocaldb"}, {"owner": r"OTHER\USER"},
    {"version": "16.0.1.1"}, {"version": "15"}, {"state": "Stopped"},
    {"pipe": r"np:\\.\pipe\OTHER#ABC01234\tsql\query"}, {"pipe": ""},
    {"pipe": r"np:\\remote\pipe\LOCALDB#ABC01234\tsql\query"},
    {"pipe": r"np:\\.\pipe\LOCALDB#ABC01234\tsql\query;Encrypt=no"},
    {"owner": None}, {"version": 15}, {"state": True},
])
def test_lifecycle_evidence_fail_closed(changes):
    with pytest.raises(AgentError) as caught:
        native.LivePyodbcBackend(authorization_sha256="a" * 64, lifecycle_evidence=evidence(**changes))
    assert caught.value.code == "INSTANCE_EVIDENCE_INVALID"


def test_missing_lifecycle_and_mutation_not_accepted():
    for value in ({}, [], None, {"name": "CapstoneLocalDB"}):
        with pytest.raises(AgentError):
            native.LivePyodbcBackend(authorization_sha256="a" * 64, lifecycle_evidence=value)
    observed = evidence()
    backend = native.LivePyodbcBackend(authorization_sha256="a" * 64, lifecycle_evidence=observed)
    observed["owner"] = "other"
    assert backend._lifecycle["owner"] == r"DELL\WIN"


def test_live_connect_retains_alias_and_correlated_physical_name(monkeypatch):
    backend, connection, calls = adapter(monkeypatch)
    actual = backend.connect(TargetProfile())
    assert actual["server"] == r"(localdb)\CapstoneLocalDB"
    assert actual["engine_server_name"] == r"DELL\LOCALDB#ABC01234"
    assert actual["localdb_pipe"] == evidence()["pipe"]
    assert actual["instance_correlation"] == "PHYSICAL_NAME_MATCHES_OBSERVED_PIPE"
    assert actual["evidence_kind"] == "SQL_SERVER_CATALOG"
    assert calls[0][1] == {"autocommit": True, "timeout": 10}
    assert "Encrypt=yes;TrustServerCertificate=no;" in calls[0][0][0]
    assert "Trusted_Connection=yes" in calls[0][0][0]
    assert "SERVER={(localdb)\\CapstoneLocalDB}" in calls[0][0][0]
    assert all(event["simulation"] is False for event in backend.events)
    assert "DRIVER=" not in json.dumps(backend.events)
    assert not connection.closed
    backend.close()
    assert connection.closed


@pytest.mark.parametrize("changes", [
    {"engine_server_name": r"DELL\LOCALDB#FFFFFFFF"}, {"engine_server_name": "LOCALDB#ABC01234"},
    {"database_name": "master"}, {"engine_major": 16}, {"is_localdb": 0},
    {"windows_user": r"OTHER\USER"}, {"transaction_count": 1},
])
def test_wrong_engine_or_identity_closes_acquired_connection(monkeypatch, changes):
    backend, connection, _ = adapter(monkeypatch, Connection(identity(**changes)))
    with pytest.raises(BackendExecutionError) as caught:
        backend.connect(TargetProfile())
    assert caught.value.code == "TARGET_IDENTITY_MISMATCH"
    assert connection.closed and backend.session is None


def test_case_insensitive_windows_and_physical_instance_comparison(monkeypatch):
    row = identity(engine_server_name=r"dell\localdb#abc01234", windows_user=r"dell\win")
    backend, _, _ = adapter(monkeypatch, Connection(row), evidence(owner=r"dell\win"))
    assert backend.connect(TargetProfile())["is_localdb"] is True


def test_wrong_windows_account_and_target_block_before_native_driver(monkeypatch):
    backend, _, calls = adapter(monkeypatch)
    monkeypatch.setattr(native, "_windows_identity", lambda: r"OTHER\USER")
    with pytest.raises(AgentError) as caught:
        backend.connect(TargetProfile())
    assert caught.value.code == "TARGET_IDENTITY_MISMATCH" and calls == []
    with pytest.raises(AgentError):
        backend.connect(replace(TargetProfile(), database="master"))
    assert calls == []


def test_reconnect_never_automatic_even_after_close(monkeypatch):
    backend, _, calls = adapter(monkeypatch)
    backend.connect(TargetProfile())
    backend.close()
    with pytest.raises(AgentError) as caught:
        backend.connect(TargetProfile())
    assert caught.value.code == "RETRY_FORBIDDEN" and len(calls) == 1


@pytest.mark.parametrize("error,expected", [
    (RuntimeError("08001", "[08001] [Microsoft] SSL Provider certificate chain (-2146893019) PRIVATE"),
     {"category": "TLS_VALIDATION_FAILED", "sqlstates": ["08001"], "native_codes": [-2146893019]}),
    (RuntimeError("HYT00", "[HYT00] PRIVATE timeout (0)"),
     {"category": "ODBC_CONNECTION_FAILED", "sqlstates": ["HYT00"], "native_codes": [0]}),
    (RuntimeError(7, "PRIVATE password=secret"),
     {"category": "ODBC_CONNECTION_FAILED", "sqlstates": [], "native_codes": []}),
])
def test_driver_diagnostics_publish_only_classification(error, expected):
    assert native.safe_driver_diagnostics(error) == expected


def test_tls_connection_failure_sanitized_and_no_retry(monkeypatch):
    backend, _, _ = adapter(monkeypatch)
    calls = []

    def fail(*args, **kwargs):
        calls.append(True)
        raise RuntimeError("08001", "[08001] certificate PRIVATE password=secret (-2146893019)")

    monkeypatch.setattr(native, "_native_driver", lambda: SimpleNamespace(connect=fail))
    with pytest.raises(BackendExecutionError) as caught:
        backend.connect(TargetProfile())
    assert caught.value.code == "TLS_VALIDATION_FAILED" and not caught.value.outcome_unknown
    assert "PRIVATE" not in str(caught.value) + json.dumps(backend.events)
    assert backend.events[-1]["native_codes"] == [-2146893019]
    with pytest.raises(AgentError):
        backend.connect(TargetProfile())
    assert len(calls) == 1


def test_permissions_and_autocommit_failures_close_acquired_session(monkeypatch):
    for connection in (Connection(identity(can_view_definition=0)), Connection()):
        if connection.responses["IDENTITY"][0]["can_view_definition"]:
            connection.autocommit = False
        backend, _, _ = adapter(monkeypatch, connection)
        with pytest.raises((BackendExecutionError, AgentError)):
            backend.connect(TargetProfile())
        assert connection.closed and backend.session is None


def test_ddl_exact_immutable_digest_and_results_consumed(monkeypatch):
    backend, connection, _ = adapter(monkeypatch)
    backend.connect(TargetProfile())
    before = len(connection.calls)
    with pytest.raises(AgentError):
        backend.execute_ddl(DDL + "\n")
    assert len(connection.calls) == before
    backend.execute_ddl(DDL)
    assert connection.calls[-1] == (DDL, ())
    assert connection.nextsets == 2
    assert DDL not in json.dumps(backend.events)
    assert backend.events[-1]["outcome"] == "BATCH_RESULTS_CONSUMED"
    assert backend.identity()["transaction_count"] == 0
    with pytest.raises(AgentError) as caught:
        backend.execute_ddl(DDL)
    assert caught.value.code == "RETRY_FORBIDDEN"
    assert sum(sql == DDL for sql, _ in connection.calls) == 1


@pytest.mark.parametrize("failure", ["DDL", "NEXTSET"])
def test_ddl_unknown_outcome_never_claims_rollback(monkeypatch, failure):
    backend, connection, _ = adapter(monkeypatch)
    backend.connect(TargetProfile())
    connection.fail = failure
    with pytest.raises(BackendExecutionError) as caught:
        backend.execute_ddl(DDL)
    assert caught.value.outcome_unknown and caught.value.code == "EXECUTION_FAILED"
    assert backend.events[-1]["outcome"] == "UNKNOWN"
    assert backend.events[-1]["automatic_retry"] is False
    assert "PRIVATE" not in json.dumps(backend.events)
    with pytest.raises(AgentError) as repeated:
        backend.execute_ddl(DDL)
    assert repeated.value.code == "RETRY_FORBIDDEN"


def test_catalog_and_counts_use_reused_session_and_no_unapproved_sql(monkeypatch):
    backend, connection, _ = adapter(monkeypatch)
    backend.connect(TargetProfile())
    connection.responses.update({"OBJECTS": [{"schema_name": "dbo", "object_name": "artifact", "object_type": "U"}],
                                 "TABLES": [], "ROW_COUNT": [{"row_count": 0}]})
    assert backend.list_objects() == ["dbo.artifact"]
    assert backend.catalog_snapshot([]) == {"schema": "dbo", "tables": {}, "other_objects": []}
    assert backend.row_counts(["artifact"]) == {"artifact": 0}
    assert backend.events[-1]["counts"] == {"artifact": 0}
    assert all("SQL_AGENT:" in sql for sql, _ in connection.calls)


def test_close_failure_is_not_suppressed(monkeypatch):
    backend, connection, _ = adapter(monkeypatch)
    backend.connect(TargetProfile())
    connection.close_fail = True
    with pytest.raises(BackendExecutionError) as caught:
        backend.close()
    assert caught.value.code == "CONNECTION_CLOSE_FAILED"
    assert backend.events[-1]["call"] == "close_error"


def test_identity_rejection_with_close_failure_is_explicit(monkeypatch):
    connection = Connection(identity(engine_major=16))
    connection.close_fail = True
    backend, _, _ = adapter(monkeypatch, connection)
    with pytest.raises(BackendExecutionError) as caught:
        backend.connect(TargetProfile())
    assert caught.value.code == "IDENTITY_REJECTED_AND_CLOSE_FAILED"
    assert backend.events[-1]["code"] == "CONNECTION_CLOSE_FAILED"


@pytest.mark.parametrize("operation", [
    lambda b: b.identity(), lambda b: b.list_objects(), lambda b: b.execute_ddl(DDL),
    lambda b: b.catalog_snapshot([]), lambda b: b.row_counts([]),
])
def test_no_operation_without_validated_native_session(operation):
    backend = native.LivePyodbcBackend(authorization_sha256="a" * 64, lifecycle_evidence=evidence())
    with pytest.raises(AgentError) as caught:
        operation(backend)
    assert caught.value.code == "NATIVE_SESSION_REQUIRED"
