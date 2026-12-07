"""Author-written generation specification, not a generated SQL adapter.

The Code Agent consumes this specification together with the accepted physical
schema.  Keep the model's adapter response and any later repairs as separate
provenance; do not report this deterministic prompt as model-authored code.
"""

from __future__ import annotations

import json
from typing import Any

from .sqlserver import schema_contract


STORAGE_INSTRUCTIONS = r'''
Implement traceability_app/storage.py as Python, using stdlib plus a lazy pyodbc
import exclusively inside the explicit connection factory. This is generated
application data-access code, NOT a SQL execution Agent or a Test Agent.

OFFLINE BOUNDARY: import, configuration, repository construction and tests MUST
NOT open any connection. Do not connect, execute SQL, run DDL/DML, install a
driver, use SQLite, initialize lookup data or send an Agent message now. Tests
may invoke methods only using a recording DB-API double which records strings,
returns prepared rows and never executes them. Do not put sample/live connection
code at module scope, in defaults, __init__, __main__, or tests.

Use the exact schema_contract JSON supplied below as the identifier whitelist.
No table or column identifier may come from a request without checking that
whitelist. Output selected LOGICAL columns explicitly, never SELECT *, so helper
columns are not exposed as business fields. Values ALWAYS use pyodbc ? binding.
Do not interpolate string/integer values into SQL, even for supposedly safe IDs.

Public types/API:
  @dataclass SQLServerConfig:
      server: str
      database: str
      driver: str = 'ODBC Driver 18 for SQL Server'
      authentication: str = 'windows'  # windows or sql
      username: str | None = None
      password: str | None = field(default=None, repr=False)
      encrypt: bool = True
      trust_server_certificate: bool = False
      timeout: int = 10
  SQLServerConfig.from_env(prefix='TRACEABILITY_SQL_') -> SQLServerConfig
  SQLServerConfig.connection_string() -> str
  create_sqlserver_connection(config) -> DB-API connection
      ONLY this explicit future call imports pyodbc and calls pyodbc.connect;
      autocommit=False, timeout=config.timeout. Do not invoke it anywhere.

Environment names: SERVER, DATABASE, DRIVER, AUTHENTICATION, USERNAME, PASSWORD,
ENCRYPT, TRUST_SERVER_CERTIFICATE, TIMEOUT prefixed TRACEABILITY_SQL_. Required
server/database and SQL auth credentials must be nonempty. Windows auth uses
Trusted_Connection=yes; SQL auth uses UID and PWD. Brace ODBC attribute values
and double closing braces (}) so an embedded semicolon cannot inject another
attribute. Validate boolean/environment forms and timeout as positive integer.
Do not log or include the connection string/password in exceptions or repr.

class SQLServerRepository:
  def __init__(self, connection, schema=None): ...
      Store an already supplied DB-API connection (or recording double) and the
      supplied schema contract. No connect/cursor/execute/commit/rollback here.
      When schema is None, load sibling schema_contract.json locally.
  def get(self, table, keydict) -> dict | None: ...
  def find(self, table, filters=None) -> list[dict]: ...
  def insert(self, table, row) -> dict: ...
  def update(self, table, keydict, changes) -> dict: ...
  @contextmanager
  def transaction(self): ...  # yields self, commits once or rolls back once

get/update keydict must contain exactly the table's complete LOGICAL primary
key; reject empty, partial or extra keys. find permits zero or more whitelisted
equality filters, with None using IS NULL (never = ?). Use schema-order fields
so statements and params are deterministic. For every text equality use exact
UTF-16-byte comparison, NOT raw string equality or merely a BIN2 collation:
  (CONVERT(VARBINARY(MAX), [column]) + 0x01) =
  (CONVERT(VARBINARY(MAX), CAST(? AS NVARCHAR(MAX))) + 0x01)
The sentinel protects trailing spaces and binary terminal-zero differences;
no normalization, stripping or case-folding. Integers use [column] = ?.
find ordering is deterministic by all physical PK columns (exact helpers for
string PK components, logical columns for integer components).

get returns None for no row, otherwise a full LOGICAL row dict using selected
column order; convert cursor rows using cursor.description when necessary.
get should not collapse keys differing only by case/trailing spaces. find returns
all full logical rows; mapping must use actual logical column names incl Name,
Year, Month, Day, Hour, Minute without changing case.

insert must validate keys are schema columns and no identity/computed key is
caller-supplied. Check every required nonidentity field is present/non-NULL;
nullable omission may be absent in INSERT (SQL NULL); pass supplied None through.
Validate integer values (reject bool) within SQL Server signed INT range, and
strings as actual str with len(value) <= max_chars when bounded. Unknown names,
wrong types, excess length, missing required values and empty rows fail before
cursor execution. No invented identifier regex, trimming or nonempty-text rule.
Use INSERT ... OUTPUT INSERTED.[logical columns] VALUES (?, ...), or DEFAULT
VALUES for a table with no required nonidentity field. Return the full inserted
row dict including generated ts_id/lookup identity; never return only an ID.

update must reject empty changes, identity/PK mutations and unknown fields;
validate type/NULL/length as above, use UPDATE ... SET ... OUTPUT INSERTED.[all
logical columns] WHERE ..., and return full modified row dict. If no row is
updated, raise DomainError('NOT_FOUND', '...') without returning success. Enforce
evidence immutability: trace_evidence only rationale, notes,
modified_by_stakeholder_id, ts_modified_at can change. For stakeholder, the PK
cannot change; its remaining logical fields are editable. Service layer owns
other business checks and paired Evidence update assembly.

No auto-commit from get/find/insert/update. transaction is the only boundary:
entering outer transaction issues SET XACT_ABORT ON, SET ANSI_NULLS ON,
SET ANSI_PADDING ON, SET ANSI_WARNINGS ON, SET ARITHABORT ON,
SET CONCAT_NULL_YIELDS_NULL ON, SET QUOTED_IDENTIFIER ON,
SET NUMERIC_ROUNDABORT OFF and SET TRANSACTION ISOLATION LEVEL SERIALIZABLE
(recorded, not executed by tests). The seven indexed-computed-column settings
are REQUIRED for later SQL Server DML on this projected schema; do not rely on
driver defaults or options set only by the separate DDL connection. Commits on successful
outermost exit and rolls back on any BaseException. SERIALIZABLE protects
read/check/write workflows and stable multi-query reconstructions. Nested calls
share outer transaction, never commit independently. If a nested context fails
and an outer caller catches it, mark rollback-only and raise a DomainError on
outer successful exit after rollback; do not silently commit partial effects.
Always close cursors using finally, including errors. Do not close caller-owned
connection. No retry, delete API, schema provisioning or seed API is required.

Import DomainError from .common and raise it with code,message for explicit
validation/NOT_FOUND/rollback-only conditions. Driver errors may propagate for
the service boundary's STORAGE_ERROR mapping; preserve original as cause without
exposing credentials. There are no Requirement IDs assigned to generic storage;
do not falsely claim a storage helper alone fulfills a business FR.
'''.strip()


def storage_blueprint(design: dict[str, Any]) -> dict[str, Any]:
    """Produce a task specification and accepted schema without generating code."""
    return {
        "task_id": "generate-sqlserver-storage",
        "output_path": "traceability_app/storage.py",
        "authorship": "author-written generation contract, not generated application code",
        "instructions": STORAGE_INSTRUCTIONS,
        "schema_contract": schema_contract(design),
        "verification": "Only AST/static and recording DB-API double checks; database_execution=NOT_RUN",
    }


def storage_prompt(design: dict[str, Any]) -> str:
    """Prompt payload for a real model invocation by the Code Agent runner."""
    return STORAGE_INSTRUCTIONS + "\n\nSCHEMA_CONTRACT_JSON:\n" + json.dumps(schema_contract(design), ensure_ascii=False, indent=2)
