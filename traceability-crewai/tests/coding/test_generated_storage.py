"""Actual generated SQL adapter checks using recording objects, never an engine.

Put the chosen generated run's application folder on PYTHONPATH.  The recording
double stores SQL/parameters and returns explicitly prepared rows.  It does not
evaluate SQL, enforce a schema, connect, provision or initialize any database.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


class RecordingCursor:
    def __init__(self, connection):
        self.connection = connection
        self.closed = False
        self.response = None
        self.rowcount = -1

    def execute(self, sql, *parameters):
        if len(parameters) == 1 and isinstance(parameters[0], (tuple, list)):
            parameters = tuple(parameters[0])
        self.connection.calls.append((sql, tuple(parameters)))
        if self.connection.fail_next is not None:
            error = self.connection.fail_next
            self.connection.fail_next = None
            raise error
        return self

    def _load(self):
        if self.response is None:
            self.response = self.connection.responses.pop(0) if self.connection.responses else ([], [])
            self.rowcount = len(self.response[1])
        return self.response

    @property
    def description(self):
        return [(name, None, None, None, None, None, None) for name in self._load()[0]]

    def fetchone(self):
        rows = self._load()[1]
        return rows.pop(0) if rows else None

    def fetchall(self):
        rows = self._load()[1]
        result = rows[:]
        rows.clear()
        return result

    def close(self):
        self.closed = True


class RecordingConnection:
    """All outcomes are prepared, not derived from recorded statement text."""

    def __init__(self):
        self.calls = []
        self.responses = []
        self.cursors = []
        self.commits = 0
        self.rollbacks = 0
        self.fail_next = None
        self.autocommit = False

    def cursor(self):
        cursor = RecordingCursor(self)
        self.cursors.append(cursor)
        return cursor

    def prepare(self, row_or_rows):
        rows = row_or_rows if isinstance(row_or_rows, list) else [row_or_rows]
        columns = list(rows[0]) if rows else []
        self.responses.append((columns, [tuple(r[c] for c in columns) for r in rows]))

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


@pytest.fixture
def storage():
    return importlib.import_module("traceability_app.storage")


@pytest.fixture
def schema():
    from traceability_crew.coding.sqlserver import schema_contract
    baseline = Path(__file__).resolve().parents[2] / "artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json"
    return schema_contract(json.loads(baseline.read_text(encoding="utf-8")))


@pytest.fixture
def repository(storage, schema):
    connection = RecordingConnection()
    repo = storage.SQLServerRepository(connection, schema)
    assert not connection.calls and not connection.cursors
    return repo, connection


def stakeholder(identity="user", **changes):
    return {"stakeholder_id": identity, "name": "Name", "title": None, "role": None,
            "affiliation": None, "contact_id": None, **changes}


def test_storage_import_and_config_do_not_import_or_call_driver(storage):
    # The module's lazy connection function is deliberately NOT invoked.
    assert "pyodbc" not in sys.modules
    config = storage.SQLServerConfig(server="configured-later", database="configured-later")
    assert "pyodbc" not in sys.modules
    assert config.server == "configured-later"


def test_odbc_settings_escape_delimiters_and_hide_password(storage):
    config = storage.SQLServerConfig(server="host;UID=bad", database="db}name", authentication="sql",
                                     username="user", password="secret;PWD=other")
    connection_string = config.connection_string()
    assert "{host;UID=bad}" in connection_string
    assert "{db}}name}" in connection_string
    assert "{secret;PWD=other}" in connection_string
    assert "secret" not in repr(config)


def test_sql_auth_requires_credentials_and_env_is_validated(storage, monkeypatch):
    monkeypatch.setenv("TRACEABILITY_SQL_SERVER", "future-server")
    monkeypatch.setenv("TRACEABILITY_SQL_DATABASE", "future-database")
    monkeypatch.setenv("TRACEABILITY_SQL_AUTHENTICATION", "sql")
    monkeypatch.delenv("TRACEABILITY_SQL_PASSWORD", raising=False)
    monkeypatch.delenv("TRACEABILITY_SQL_USERNAME", raising=False)
    with pytest.raises((ValueError, TypeError)):
        storage.SQLServerConfig.from_env()
    monkeypatch.setenv("TRACEABILITY_SQL_AUTHENTICATION", "windows")
    monkeypatch.setenv("TRACEABILITY_SQL_TIMEOUT", "-1")
    with pytest.raises((ValueError, TypeError)):
        storage.SQLServerConfig.from_env()


def test_explicit_factory_uses_only_substituted_driver_and_required_flags(storage, monkeypatch):
    calls = []
    sentinel = object()

    def recording_connect(connection_string, **kwargs):
        calls.append((connection_string, kwargs))
        return sentinel

    # Satisfy Python import from a prepared object; no driver is imported.
    monkeypatch.setitem(sys.modules, "pyodbc", SimpleNamespace(connect=recording_connect))
    config = storage.SQLServerConfig(server="future;host", database="future-db", timeout=23)
    assert storage.create_sqlserver_connection(config) is sentinel
    assert calls == [(config.connection_string(), {"autocommit": False, "timeout": 23})]
    assert "{future;host}" in calls[0][0]


def test_factory_redacts_driver_exception_credentials(storage, monkeypatch):
    def recording_failure(*args, **kwargs):
        raise RuntimeError("Driver repeated PWD=do-not-report")

    monkeypatch.setitem(sys.modules, "pyodbc", SimpleNamespace(connect=recording_failure))
    config = storage.SQLServerConfig(server="future", database="future")
    with pytest.raises(ValueError) as captured:
        storage.create_sqlserver_connection(config)
    assert "do-not-report" not in str(captured.value)


def test_get_uses_binary_parameter_filter_and_returns_full_row(repository):
    repo, connection = repository
    value = "用户🧪 ' OR 1=1 -- "
    expected = stakeholder(value)
    connection.prepare(expected)
    assert repo.get("stakeholder", {"stakeholder_id": value}) == expected
    sql, parameters = connection.calls[-1]
    assert value not in sql
    assert parameters == (value,)
    assert "VARBINARY" in sql.upper() and "0x01" in sql
    assert "*" not in sql
    assert connection.commits == 0
    assert all(c.closed for c in connection.cursors)


def test_autocommit_connection_is_rejected_without_sql(storage, schema):
    connection = RecordingConnection()
    connection.autocommit = True
    with pytest.raises(ValueError):
        storage.SQLServerRepository(connection, schema)
    assert not connection.calls and not connection.cursors
    assert connection.commits == connection.rollbacks == 0


def test_changed_autocommit_is_rejected_before_transaction_sql(repository):
    repo, connection = repository
    connection.autocommit = True
    with pytest.raises(ValueError):
        with repo.transaction():
            raise AssertionError("Body must not run")
    assert not connection.calls and not connection.cursors
    assert connection.commits == connection.rollbacks == 0


def test_find_preserves_null_empty_case_and_trailing_spaces_in_parameters(repository):
    repo, connection = repository
    connection.prepare([stakeholder("A", contact_id="Name ")])
    assert repo.find("stakeholder", {"contact_id": "Name "})[0]["contact_id"] == "Name "
    sql, parameters = connection.calls[-1]
    assert parameters == ("Name ",)
    assert "VARBINARY" in sql.upper() and "0x01" in sql
    assert "ORDER BY" in sql.upper()
    connection.prepare([])
    assert repo.find("stakeholder", {"contact_id": None}) == []
    assert "[contact_id] IS NULL" in connection.calls[-1][0]
    assert connection.calls[-1][1] == ()


def test_insert_output_includes_generated_timestamp_identity_and_caps(repository):
    repo, connection = repository
    row = {"Year": 1, "Month": 1, "Day": 1, "Hour": 0, "Minute": 0}
    connection.prepare({"ts_id": 417, **row})
    result = repo.insert("structured_timestamp", row)
    assert result == {"ts_id": 417, **row}
    sql, parameters = connection.calls[-1]
    assert "OUTPUT" in sql.upper() and "INSERTED.[TS_ID]" in sql.upper()
    assert "[Year]" in sql and "[Minute]" in sql
    assert parameters == (1, 1, 1, 0, 0)
    assert connection.commits == 0


@pytest.mark.parametrize("table,keys", [
    ("stakeholder;DROP", {"stakeholder_id": "x"}),
    ("stakeholder", {}),
    ("stakeholder", {"stakeholder_id": "x", "name": "x"}),
    ("req_stakeholder_junction", {"req_artifact_id": "x"}),
])
def test_unknown_identifiers_and_incomplete_keys_fail_before_cursor(repository, table, keys):
    repo, connection = repository
    with pytest.raises((ValueError, KeyError)):
        repo.get(table, keys)
    assert not connection.calls and not connection.cursors


@pytest.mark.parametrize("row", [
    {"stakeholder_id": "x"},
    {"stakeholder_id": "x", "name": None},
    {"stakeholder_id": "x", "name": "🧪" * 101},
    {"stakeholder_id": "x", "name": "ok", "unknown": "bad"},
])
def test_invalid_inserts_fail_before_cursor(repository, row):
    repo, connection = repository
    with pytest.raises((ValueError, KeyError)):
        repo.insert("stakeholder", row)
    assert not connection.calls and not connection.cursors


def test_identity_and_bool_integer_are_rejected_before_cursor(repository):
    repo, connection = repository
    with pytest.raises((ValueError, KeyError)):
        repo.insert("structured_timestamp", {"ts_id": 1, "Year": 2000, "Month": 1, "Day": 1, "Hour": 0, "Minute": 0})
    with pytest.raises((ValueError, KeyError)):
        repo.insert("structured_timestamp", {"Year": True, "Month": 1, "Day": 1, "Hour": 0, "Minute": 0})
    assert not connection.calls


def test_sql_int_overflow_is_rejected_before_cursor(repository):
    repo, connection = repository
    for invalid_year in [-2147483649, 2147483648]:
        with pytest.raises((ValueError, KeyError)):
            repo.insert("structured_timestamp", {"Year": invalid_year, "Month": 1, "Day": 1, "Hour": 0, "Minute": 0})
    assert not connection.calls


def test_update_returns_full_row_and_preserves_explicit_null(repository):
    repo, connection = repository
    expected = stakeholder("A", contact_id=None)
    connection.prepare(expected)
    assert repo.update("stakeholder", {"stakeholder_id": "A"}, {"contact_id": None}) == expected
    sql, parameters = connection.calls[-1]
    assert "OUTPUT" in sql.upper() and parameters == (None, "A")
    assert "VARBINARY" in sql.upper()
    assert connection.commits == 0


def test_update_missing_row_cannot_report_success(repository):
    repo, connection = repository
    connection.prepare([])
    with pytest.raises(ValueError) as captured:
        repo.update("stakeholder", {"stakeholder_id": "missing"}, {"title": "edited"})
    assert captured.value.code == "NOT_FOUND"
    assert all(c.closed for c in connection.cursors)


@pytest.mark.parametrize("table,key,changes", [
    ("stakeholder", {"stakeholder_id": "A"}, {}),
    ("stakeholder", {"stakeholder_id": "A"}, {"stakeholder_id": "B"}),
    ("trace_evidence", {"evidence_id": "E"}, {"trace_link_id": "L"}),
    ("trace_evidence", {"evidence_id": "E"}, {"created_by_stakeholder_id": "B"}),
    ("trace_evidence", {"evidence_id": "E"}, {"ts_recorded_at": 42}),
])
def test_empty_or_immutable_updates_fail_before_cursor(repository, table, key, changes):
    repo, connection = repository
    with pytest.raises((ValueError, KeyError)):
        repo.update(table, key, changes)
    assert not connection.calls


def test_cursor_closed_when_driver_double_raises(repository):
    repo, connection = repository
    connection.fail_next = RuntimeError("prepared recording failure")
    with pytest.raises(Exception):
        repo.find("stakeholder")
    assert all(c.closed for c in connection.cursors)


def test_outer_transaction_commits_once_and_nested_joins(repository):
    repo, connection = repository
    with repo.transaction():
        with repo.transaction():
            pass
        assert connection.commits == 0
    assert connection.commits == 1 and connection.rollbacks == 0
    assert any("SERIALIZABLE" in text.upper() for text, _ in connection.calls)
    assert any("XACT_ABORT" in text.upper() for text, _ in connection.calls)
    recorded = "\n".join(text.upper() for text, _ in connection.calls)
    for option in ["ANSI_NULLS", "ANSI_PADDING", "ANSI_WARNINGS", "ARITHABORT", "CONCAT_NULL_YIELDS_NULL", "QUOTED_IDENTIFIER"]:
        assert f"SET {option} ON" in recorded
    assert "SET NUMERIC_ROUNDABORT OFF" in recorded


def test_transaction_rolls_back_baseexception(repository):
    repo, connection = repository
    with pytest.raises(KeyboardInterrupt):
        with repo.transaction():
            raise KeyboardInterrupt("prepared cancellation")
    assert connection.commits == 0 and connection.rollbacks == 1


def test_caught_nested_failure_cannot_commit_partial_operation(repository):
    repo, connection = repository
    with pytest.raises(Exception):
        with repo.transaction():
            try:
                with repo.transaction():
                    raise ValueError("prepared nested failure")
            except ValueError:
                pass
    assert connection.commits == 0 and connection.rollbacks == 1
