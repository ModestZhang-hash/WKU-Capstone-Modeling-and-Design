"""ODBC deployment adapter with the C4-A live connection boundary closed.

ODBCSession consumes an already supplied connection. Offline tests supply only
recording cursors, never a database. Catalog SQL is implemented for a later
authorized target run; its compatibility has NOT been established by these tests.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from .backend import BackendExecutionError
from .baseline import DDL_SHA256, digest
from .contracts import AgentError, StagePolicy, TargetProfile


def _identifier(value: str) -> str:
    import re
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", value):
        raise AgentError("INVALID_REQUEST", "Invalid catalog identifier.")
    return "[" + value + "]"


def _connection_string(profile: TargetProfile) -> str:
    profile.validate()
    def quoted(value: str) -> str:
        return "{" + value.replace("}", "}}") + "}"
    return ";".join([
        "DRIVER=" + quoted(profile.driver), "SERVER=" + quoted(profile.server),
        "DATABASE=" + quoted(profile.database), "Trusted_Connection=yes",
        "Encrypt=yes", "TrustServerCertificate=no",
    ]) + ";"


class ODBCSession:
    """Own one explicit-DDL-transaction session; no implicit outer transaction."""

    def __init__(self, connection: Any, profile: TargetProfile):
        profile.validate()
        if getattr(connection, "autocommit", None) is not True:
            raise AgentError("INVALID_REQUEST", "DDL session requires autocommit=True; script owns its transaction.")
        self.connection = connection
        self.profile = profile

    def _rows(self, sql: str, parameters: tuple = ()) -> list[dict[str, Any]]:
        cursor = None
        try:
            cursor = self.connection.cursor()
            cursor.execute(sql, parameters)
            names = [str(c[0]) for c in (cursor.description or [])]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
        except Exception:
            raise BackendExecutionError("CATALOG_READ_FAILED", outcome_unknown=False) from None
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass

    def identity(self) -> dict[str, Any]:
        rows = self._rows("""/* SQL_AGENT:IDENTITY */
SELECT DB_NAME() AS database_name,
       CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')) AS engine_server_name,
       CONVERT(int, SERVERPROPERTY('ProductMajorVersion')) AS engine_major,
       CONVERT(int, SERVERPROPERTY('IsLocalDB')) AS is_localdb,
       ORIGINAL_LOGIN() AS windows_user, @@TRANCOUNT AS transaction_count,
       HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','VIEW DEFINITION') AS can_view_definition,
       HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','CREATE TABLE') AS can_create_table,
       HAS_PERMS_BY_NAME(N'dbo','SCHEMA','ALTER') AS can_alter_schema,
       HAS_PERMS_BY_NAME(N'dbo','SCHEMA','SELECT') AS can_select_schema,
       CONVERT(nvarchar(60),DATABASEPROPERTYEX(DB_NAME(),'Updateability')) AS updateability;""")
        if len(rows) != 1:
            raise BackendExecutionError("TARGET_IDENTITY_UNAVAILABLE", outcome_unknown=False)
        row = rows[0]
        if any(row.get(key) != 1 for key in (
            "can_view_definition", "can_create_table", "can_alter_schema", "can_select_schema"
        )) or row.get("updateability") != "READ_WRITE":
            raise BackendExecutionError("TARGET_PERMISSIONS_INCOMPLETE", outcome_unknown=False)
        return {
            # The approved connection argument is an alias; LocalDB's reported
            # physical server name is dynamic and is retained separately.
            "server": self.profile.server, "database": row["database_name"],
            "engine_server_name": row["engine_server_name"],
            "engine_major": int(row["engine_major"]),
            "is_localdb": row["is_localdb"] == 1,
            "windows_user": row["windows_user"],
            "transaction_count": int(row["transaction_count"]),
            "evidence_kind": "SQL_SERVER_CATALOG",
        }

    def list_objects(self) -> list[str]:
        rows = self._rows("""/* SQL_AGENT:OBJECTS */
SELECT s.name AS schema_name, o.name AS object_name, o.type AS object_type
FROM sys.objects AS o JOIN sys.schemas AS s ON s.schema_id=o.schema_id
WHERE o.is_ms_shipped=0 ORDER BY s.name,o.name;""")
        return [row["schema_name"] + "." + row["object_name"] for row in rows]

    def execute_ddl(self, script_text: str) -> None:
        if not isinstance(script_text, str) or digest(script_text.encode("utf-8")) != DDL_SHA256:
            raise AgentError("DIGEST_MISMATCH", "Only the exact accepted DDL may be submitted.")
        cursor = None
        try:
            cursor = self.connection.cursor()
            cursor.execute(script_text)
            # Late errors can be delivered while consuming the remaining batch
            # results. Never mark a batch successful from execute() alone.
            while cursor.nextset():
                pass
        except Exception:
            # A client failure does not prove whether the script COMMIT happened.
            # The agent records UNKNOWN and forbids an automatic retry.
            raise BackendExecutionError("EXECUTION_FAILED", outcome_unknown=True) from None
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass

    def catalog_snapshot(self, table_names: list[str]) -> dict[str, Any]:
        if len(set(table_names)) != len(table_names):
            raise AgentError("INVALID_REQUEST", "Duplicate table names.")
        for name in table_names:
            _identifier(name)
        tables: dict[str, Any] = {}
        table_rows = self._rows("""/* SQL_AGENT:TABLES */
SELECT s.name AS schema_name,t.name AS table_name FROM sys.tables AS t
JOIN sys.schemas AS s ON s.schema_id=t.schema_id
WHERE t.is_ms_shipped=0 ORDER BY s.name,t.name;""")
        for row in table_rows:
            if row["schema_name"] == "dbo":
                tables[row["table_name"]] = {"columns": {}, "primary_key": None,
                    "foreign_keys": {}, "checks": {}, "unique_constraints": {}, "indexes": {}}
        columns = self._rows("""/* SQL_AGENT:COLUMNS */
SELECT t.name AS table_name,c.name AS column_name,c.column_id AS ordinal,
ty.name AS type_name,c.max_length,c.is_nullable,c.collation_name,
cc.definition AS computed_definition,cc.is_persisted,
ic.seed_value,ic.increment_value,dc.definition AS default_definition
FROM sys.tables AS t JOIN sys.schemas AS s ON s.schema_id=t.schema_id
JOIN sys.columns AS c ON c.object_id=t.object_id
JOIN sys.types AS ty ON ty.user_type_id=c.user_type_id
LEFT JOIN sys.computed_columns AS cc ON cc.object_id=c.object_id AND cc.column_id=c.column_id
LEFT JOIN sys.identity_columns AS ic ON ic.object_id=c.object_id AND ic.column_id=c.column_id
LEFT JOIN sys.default_constraints AS dc ON dc.object_id=c.default_object_id
WHERE t.is_ms_shipped=0 AND s.name=N'dbo' ORDER BY t.name,c.column_id;""")
        for row in columns:
            tables[row["table_name"]]["columns"][row["column_name"]] = {
                "ordinal": int(row["ordinal"]), "type": row["type_name"],
                "max_length": int(row["max_length"]), "nullable": bool(row["is_nullable"]),
                "identity": None if row["seed_value"] is None else {
                    "seed": int(row["seed_value"]), "increment": int(row["increment_value"])},
                "computed": row["computed_definition"], "persisted": bool(row["is_persisted"]),
                "collation": row["collation_name"], "default": row["default_definition"],
            }
        index_rows = self._rows("""/* SQL_AGENT:INDEXES */
SELECT t.name AS table_name,i.name AS index_name,i.type_desc,i.is_unique,
i.is_primary_key,i.is_unique_constraint,i.is_disabled,i.filter_definition,
c.name AS column_name,ix.key_ordinal,ix.is_descending_key,ix.is_included_column
FROM sys.tables AS t JOIN sys.schemas AS s ON s.schema_id=t.schema_id
JOIN sys.indexes AS i ON i.object_id=t.object_id
LEFT JOIN sys.index_columns AS ix ON ix.object_id=i.object_id AND ix.index_id=i.index_id
LEFT JOIN sys.columns AS c ON c.object_id=ix.object_id AND c.column_id=ix.column_id
WHERE t.is_ms_shipped=0 AND s.name=N'dbo' AND i.index_id>0
ORDER BY t.name,i.index_id,ix.key_ordinal,ix.index_column_id;""")
        grouped: dict[tuple[str, str], list] = defaultdict(list)
        for row in index_rows:
            grouped[(row["table_name"], row["index_name"])].append(row)
        for (table, name), rows in grouped.items():
            first = rows[0]
            keys = sorted((r for r in rows if not r["is_included_column"] and r["key_ordinal"]), key=lambda r: r["key_ordinal"])
            definition = {"columns": [r["column_name"] for r in keys],
                "directions": ["DESC" if r["is_descending_key"] else "ASC" for r in keys],
                "type": first["type_desc"], "enabled": not bool(first["is_disabled"])}
            if first["is_primary_key"]:
                tables[table]["primary_key"] = {"name": name, **definition}
            elif first["is_unique_constraint"]:
                tables[table]["unique_constraints"][name] = definition
            else:
                tables[table]["indexes"][name] = {**definition, "unique": bool(first["is_unique"]),
                    "filter": first["filter_definition"],
                    "included_columns": [r["column_name"] for r in rows if r["is_included_column"]]}
        foreign_rows = self._rows("""/* SQL_AGENT:FOREIGN_KEYS */
SELECT t.name AS table_name,f.name AS constraint_name,c.name AS column_name,
rs.name AS referenced_schema,rt.name AS referenced_table,rc.name AS referenced_column,
fc.constraint_column_id,f.delete_referential_action_desc AS delete_action,
f.update_referential_action_desc AS update_action,f.is_disabled,f.is_not_trusted
FROM sys.foreign_keys AS f JOIN sys.tables AS t ON t.object_id=f.parent_object_id
JOIN sys.schemas AS s ON s.schema_id=t.schema_id
JOIN sys.foreign_key_columns AS fc ON fc.constraint_object_id=f.object_id
JOIN sys.columns AS c ON c.object_id=fc.parent_object_id AND c.column_id=fc.parent_column_id
JOIN sys.tables AS rt ON rt.object_id=fc.referenced_object_id
JOIN sys.schemas AS rs ON rs.schema_id=rt.schema_id
JOIN sys.columns AS rc ON rc.object_id=fc.referenced_object_id AND rc.column_id=fc.referenced_column_id
WHERE s.name=N'dbo' ORDER BY t.name,f.name,fc.constraint_column_id;""")
        foreign: dict[tuple[str, str], list] = defaultdict(list)
        for row in foreign_rows:
            foreign[(row["table_name"], row["constraint_name"])].append(row)
        for (table, name), rows in foreign.items():
            rows.sort(key=lambda r: r["constraint_column_id"])
            first = rows[0]
            tables[table]["foreign_keys"][name] = {
                "columns": [r["column_name"] for r in rows],
                "referenced_schema": first["referenced_schema"], "referenced_table": first["referenced_table"],
                "referenced_columns": [r["referenced_column"] for r in rows],
                "delete_action": first["delete_action"], "update_action": first["update_action"],
                "enabled": not bool(first["is_disabled"]), "trusted": not bool(first["is_not_trusted"]),
            }
        checks = self._rows("""/* SQL_AGENT:CHECKS */
SELECT t.name AS table_name,c.name AS constraint_name,c.definition,c.is_disabled,c.is_not_trusted
FROM sys.check_constraints AS c JOIN sys.tables AS t ON t.object_id=c.parent_object_id
JOIN sys.schemas AS s ON s.schema_id=t.schema_id WHERE s.name=N'dbo'
ORDER BY t.name,c.name;""")
        for row in checks:
            tables[row["table_name"]]["checks"][row["constraint_name"]] = {
                "definition": row["definition"], "enabled": not bool(row["is_disabled"]),
                "trusted": not bool(row["is_not_trusted"])}
        objects = self._rows("""/* SQL_AGENT:OTHER_OBJECTS */
SELECT s.name AS schema_name,o.name AS object_name,o.type AS object_type
FROM sys.objects AS o JOIN sys.schemas AS s ON s.schema_id=o.schema_id
WHERE o.is_ms_shipped=0 AND (s.name<>N'dbo' OR o.type NOT IN ('U','PK','UQ','F','C','D'))
ORDER BY s.name,o.name;""")
        other = [r["schema_name"] + "." + r["object_name"] + ":" + r["object_type"].strip() for r in objects]
        return {"schema": "dbo", "tables": tables, "other_objects": other}

    def row_counts(self, table_names: list[str]) -> dict[str, int]:
        counts = {}
        for name in table_names:
            quoted = _identifier(name)
            rows = self._rows("/* SQL_AGENT:ROW_COUNT */ SELECT COUNT_BIG(*) AS row_count FROM [dbo]." + quoted + ";")
            if len(rows) != 1 or type(rows[0]["row_count"]) is not int or rows[0]["row_count"] < 0:
                raise BackendExecutionError("ROW_COUNT_UNAVAILABLE", outcome_unknown=False)
            counts[name] = rows[0]["row_count"]
        return counts

    def close(self) -> None:
        self.connection.close()


class PyodbcBackend:
    """Future native connection path; C4-A policy rejects before driver import."""

    kind = "live"

    def __init__(self):
        self.session: ODBCSession | None = None

    def connect(self, profile: TargetProfile) -> dict[str, Any]:
        # Never trust a mutable instance attribute as an authorization decision.
        StagePolicy().require_recording("live")
        # A later, explicitly authorized release must replace the stage gate.
        # The driver call below is never reached in this C4-A release.
        profile.validate()
        import pyodbc
        try:
            connection = pyodbc.connect(_connection_string(profile), autocommit=True, timeout=10)
        except Exception:
            raise BackendExecutionError("CONNECTION_FAILED", outcome_unknown=False) from None
        self.session = ODBCSession(connection, profile)
        return self.session.identity()

    def _connected(self) -> ODBCSession:
        if self.session is None:
            raise AgentError("STAGE_NOT_AUTHORIZED", "No authorized native session exists in C4-A.")
        return self.session

    def list_objects(self):
        return self._connected().list_objects()

    def execute_ddl(self, script_text):
        return self._connected().execute_ddl(script_text)

    def catalog_snapshot(self, table_names):
        return self._connected().catalog_snapshot(table_names)

    def row_counts(self, table_names):
        return self._connected().row_counts(table_names)

    def close(self):
        if self.session is not None:
            self.session.close()
            self.session = None
