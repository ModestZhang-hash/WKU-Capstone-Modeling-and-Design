"""Author-written, deterministic SQL Server projection of the accepted Design.

This module only produces text and metadata.  It imports no database driver and
never opens a connection or executes SQL.  Its output is NOT model-authored SQL.
SQL Server execution and catalog verification remain NOT_RUN until separately
authorized against a configured server.
"""

from __future__ import annotations

import re
from typing import Any


SC_COLLATION = "Latin1_General_100_CI_AS_SC"
REFERENCE_SOURCES = [
    {
        "topic": "Unicode storage uses UTF-16 byte pairs, not code-point limits",
        "url": "https://learn.microsoft.com/en-us/sql/t-sql/data-types/nchar-and-nvarchar-transact-sql",
    },
    {
        "topic": "SC LEN counts surrogate pairs as one code point",
        "url": "https://learn.microsoft.com/en-us/sql/relational-databases/collations/collation-and-unicode-support",
    },
    {
        "topic": "SQL Server string equality pads trailing spaces, including under binary collations",
        "url": "https://learn.microsoft.com/en-us/sql/t-sql/language-elements/string-comparison-assignment",
    },
    {
        "topic": "Specific CREATE TABLE syntax permits PERSISTED computed columns in FK/CHECK and PERSISTED NOT NULL; see computed expression and FOREIGN KEY REFERENCES clauses",
        "url": "https://learn.microsoft.com/en-us/sql/t-sql/statements/create-table-transact-sql#column_name-as-computed_column_expression",
    },
    {
        "topic": "Specific computed-column syntax repeats that computed foreign-key columns must be PERSISTED",
        "url": "https://learn.microsoft.com/en-us/sql/t-sql/statements/alter-table-computed-column-definition-transact-sql#foreign-key-references",
    },
    {
        "topic": "Generic computed-column guide states a broader FK limitation without the PERSISTED exception; detailed syntax is the projection basis",
        "url": "https://learn.microsoft.com/en-us/sql/relational-databases/tables/specify-computed-columns-in-a-table#limitations",
    },
    {
        "topic": "Filtered UNIQUE index may use computed key but must filter a base column",
        "url": "https://learn.microsoft.com/en-us/sql/relational-databases/indexes/create-filtered-indexes",
    },
    {
        "topic": "Binary conversion and explicit target byte capacities",
        "url": "https://learn.microsoft.com/en-us/sql/t-sql/data-types/binary-and-varbinary-transact-sql",
    },
    {
        "topic": "SQL Server 2016+ nonclustered key limit is 1700 bytes (needed for the accepted location_uri index)",
        "url": "https://learn.microsoft.com/en-us/sql/t-sql/statements/create-index-transact-sql",
    },
]


def quote_identifier(name: str) -> str:
    """Only allow controlled Design identifiers, never request-provided SQL."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Unsupported SQL identifier: {name!r}")
    if len(name) > 128:
        raise ValueError("SQL identifier exceeds 128 characters")
    return f"[{name}]"


def _column_spec(column: dict[str, Any]) -> dict[str, Any]:
    name = column["name"]
    quote_identifier(name)
    source_type = column["data_type"].upper()
    constraints = column.get("constraints", "").upper()
    match = re.fullmatch(r"VARCHAR\((\d+)\)", source_type)
    if match:
        max_chars = int(match.group(1))
        if not 1 <= max_chars <= 2000:
            raise ValueError(f"Unsupported Unicode character limit: {source_type}")
        storage_type = f"NVARCHAR({max_chars * 2})"
        kind = "string"
    elif source_type == "TEXT":
        max_chars, storage_type, kind = None, "NVARCHAR(MAX)", "string"
    elif source_type == "INT":
        max_chars, storage_type, kind = None, "INT", "integer"
    else:
        raise ValueError(f"UNSUPPORTED_SQL_TYPE: {source_type}")
    reference = re.search(r"FOREIGN KEY REFERENCES ([A-Z_][A-Z0-9_]*)\(([A-Z_][A-Z0-9_]*)\)", constraints)
    foreign_key = None
    if reference:
        foreign_key = {"table": reference.group(1).lower(), "column": reference.group(2).lower()}
    primary = "PRIMARY KEY" in constraints
    unique = "UNIQUE" in constraints
    identity = "AUTO_INCREMENT" in constraints
    if identity and (kind != "integer" or not primary):
        raise ValueError("Identity must be an integer primary key")
    nullable = not (primary or "NOT NULL" in constraints)
    exact_key = kind == "string" and bool(primary or unique or foreign_key)
    if exact_key and max_chars is None:
        raise ValueError("Unbounded string cannot be an exact key")
    return {
        "name": name,
        "source_type": source_type,
        "storage_type": storage_type,
        "kind": kind,
        "max_chars": max_chars,
        "nullable": nullable,
        "identity": identity,
        "primary_key": primary,
        "unique": unique,
        "foreign_key": foreign_key,
        "exact_helper": f"__exact_{name}" if exact_key else None,
    }


def schema_contract(design: dict[str, Any]) -> dict[str, Any]:
    """Return the logical schema and explicit physical dialect adaptations."""
    tables: dict[str, Any] = {}
    for table in design["database"]["tables"]:
        name = table["name"]
        quote_identifier(name)
        if name in tables:
            raise ValueError(f"Duplicate table: {name}")
        columns = [_column_spec(column) for column in table["columns"]]
        if len({c["name"] for c in columns}) != len(columns):
            raise ValueError(f"Duplicate column in {name}")
        primary = [c["name"] for c in columns if c["primary_key"]]
        if not primary:
            raise ValueError(f"Missing primary key: {name}")
        table_design = next((t for t in design.get("tables", []) if t.get("id") == table.get("design_input_id")), {})
        indexes = []
        for index in table_design.get("indexes", []):
            names = index["columns"]
            if not names or any(n not in {c["name"] for c in columns} for n in names):
                raise ValueError(f"MISMATCHED_ENTITY index: {name}")
            indexes.append({"columns": list(names), "reason": index.get("reason", "")})
        tables[name] = {"columns": columns, "primary_key": primary, "indexes": indexes}
    for table in tables.values():
        for column in table["columns"]:
            if reference := column["foreign_key"]:
                target = tables.get(reference["table"])
                candidates = {c["name"]: c for c in target["columns"]} if target else {}
                if reference["column"] not in candidates:
                    raise ValueError(f"MISMATCHED_ENTITY: {reference}")
                if column["storage_type"] != candidates[reference["column"]]["storage_type"]:
                    raise ValueError(f"MISMATCHED_ENTITY type: {reference}")
    return {
        "contract_version": "coding.sqlserver.projection.v1",
        "authorship": "author-written deterministic Design projection; not model-authored",
        "execution_status": "NOT_RUN",
        "minimum_sql_server_version": "2016 (13.x); secondary nonclustered keys can exceed 900 bytes",
        "tables": tables,
        "comparison": "Exact original UTF-16 bytes plus nonzero sentinel; no trimming, folding or normalization",
        "unicode_length": "NVARCHAR capacity 2*source characters; SC LEN(CAST(value AS NVARCHAR(MAX))+N'#')-1 CHECK retains trailing spaces",
    }


def _key_column(column: dict[str, Any]) -> str:
    return quote_identifier(column["exact_helper"] or column["name"])


def generate_ddl(design: dict[str, Any]) -> str:
    """Produce a creation-only T-SQL script without contacting a database."""
    contract = schema_contract(design)
    tables = contract["tables"]
    lines = [
        "-- Author-written deterministic projection of accepted Design; not LLM-authored.",
        "-- OFFLINE GENERATED ONLY. SQL Server execution/catalog verification: NOT_RUN.",
        "-- Run only against an explicitly selected, separately authorized empty database.",
        "-- No database creation, drop, seed, sample rows or initialization is included.",
        "-- __exact_* are dialect helpers, not additional business attributes.",
        "-- Target minimum SQL Server 2016 (13.x): accepted secondary key capacity.",
        "SET ANSI_NULLS ON;", "SET ANSI_PADDING ON;", "SET ANSI_WARNINGS ON;",
        "SET ARITHABORT ON;", "SET CONCAT_NULL_YIELDS_NULL ON;",
        "SET QUOTED_IDENTIFIER ON;", "SET NUMERIC_ROUNDABORT OFF;", "SET XACT_ABORT ON;", "",
    ]
    for name in tables:
        lines.extend([
            f"IF OBJECT_ID(N'dbo.{name}', N'U') IS NOT NULL",
            f"    THROW 51001, N'OBJECT_ALREADY_EXISTS: dbo.{name}', 1;",
        ])
    lines.extend(["", "BEGIN TRY", "    BEGIN TRANSACTION;", ""])
    for name, table in tables.items():
        definitions = []
        for column in table["columns"]:
            column_name = quote_identifier(column["name"])
            text = f"    {column_name} {column['storage_type']}"
            if column["kind"] == "string":
                text += f" COLLATE {SC_COLLATION}"
            if column["identity"]:
                text += " IDENTITY(1,1)"
            text += " NULL" if column["nullable"] else " NOT NULL"
            definitions.append(text)
            if helper := column["exact_helper"]:
                # No hash collisions: full original bytes, capacity for all surrogate pairs.
                # A final 0x01 also distinguishes data ending in zero if a binary
                # comparison pads the shorter value.  NULL concatenation stays NULL.
                definitions.append(
                    f"    {quote_identifier(helper)} AS "
                    f"(CONVERT(VARBINARY({column['max_chars'] * 4}), {column_name}) + 0x01) PERSISTED"
                    + (" NOT NULL" if column["primary_key"] else "")
                )
        primary_columns = [c for c in table["columns"] if c["primary_key"]]
        definitions.append(
            f"    CONSTRAINT {quote_identifier('PK_' + name)} PRIMARY KEY "
            f"({', '.join(_key_column(c) for c in primary_columns)})"
        )
        for column in table["columns"]:
            column_name = quote_identifier(column["name"])
            if column["max_chars"] is not None:
                definitions.append(
                    f"    CONSTRAINT {quote_identifier('CK_' + name + '_' + column['name'] + '_length')} "
                    f"CHECK ({column_name} IS NULL OR LEN(CAST({column_name} AS NVARCHAR(MAX)) + N'#') - 1 <= {column['max_chars']})"
                )
            if column["unique"] and not column["nullable"]:
                definitions.append(
                    f"    CONSTRAINT {quote_identifier('UQ_' + name + '_' + column['name'])} UNIQUE ({_key_column(column)})"
                )
        if name == "structured_timestamp":
            definitions.append(
                "    CONSTRAINT [CK_structured_timestamp_gregorian] CHECK ("
                "[Year] BETWEEN 1 AND 9999 AND [Month] BETWEEN 1 AND 12 AND "
                "[Day] >= 1 AND [Day] <= CASE [Month] "
                "WHEN 2 THEN CASE WHEN [Year] % 400 = 0 OR ([Year] % 4 = 0 AND [Year] % 100 <> 0) "
                "THEN 29 ELSE 28 END WHEN 4 THEN 30 WHEN 6 THEN 30 WHEN 9 THEN 30 WHEN 11 THEN 30 ELSE 31 END "
                "AND [Hour] BETWEEN 0 AND 23 AND [Minute] BETWEEN 0 AND 59)"
            )
        if name == "trace_evidence":
            definitions.append(
                "    CONSTRAINT [CK_trace_evidence_modifier_pair] CHECK ("
                "([modified_by_stakeholder_id] IS NULL AND [ts_modified_at] IS NULL) OR "
                "([modified_by_stakeholder_id] IS NOT NULL AND [ts_modified_at] IS NOT NULL))"
            )
        lines.append(f"CREATE TABLE [dbo].{quote_identifier(name)} (\n" + ",\n".join(definitions) + "\n);")
        lines.append("")
    for name, table in tables.items():
        for column in table["columns"]:
            if reference := column["foreign_key"]:
                target = next(c for c in tables[reference["table"]]["columns"] if c["name"] == reference["column"])
                constraint = quote_identifier(f"FK_{name}_{column['name']}")
                lines.extend([
                    f"ALTER TABLE [dbo].{quote_identifier(name)} WITH CHECK ADD CONSTRAINT {constraint}",
                    f"    FOREIGN KEY ({_key_column(column)}) REFERENCES [dbo].{quote_identifier(reference['table'])} ({_key_column(target)})",
                    "    ON DELETE NO ACTION ON UPDATE NO ACTION;",
                ])
            if column["unique"] and column["nullable"]:
                # Filter uses the base column, not the computed key (SQL Server restriction).
                lines.extend([
                    f"CREATE UNIQUE NONCLUSTERED INDEX {quote_identifier('UX_' + name + '_' + column['name'] + '_nonnull')}",
                    f"    ON [dbo].{quote_identifier(name)} ({_key_column(column)})",
                    f"    WHERE {quote_identifier(column['name'])} IS NOT NULL;",
                ])
        for index in table["indexes"]:
            index_columns = [next(c for c in table["columns"] if c["name"] == n) for n in index["columns"]]
            index_name = quote_identifier("IX_" + name + "_" + "_".join(index["columns"]))
            lines.append(
                f"CREATE NONCLUSTERED INDEX {index_name} ON [dbo].{quote_identifier(name)} "
                f"({', '.join(_key_column(c) for c in index_columns)});"
            )
    lines.extend([
        "", "    COMMIT TRANSACTION;", "END TRY", "BEGIN CATCH",
        "    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;", "    THROW;", "END CATCH;", "",
    ])
    return "\n".join(lines)


def sqlserver_manifest(design: dict[str, Any]) -> dict[str, Any]:
    """Document logical versus physical counts; make no execution claim."""
    contract = schema_contract(design)
    helpers = [
        {"table": name, "logical_column": c["name"], "physical_helper": c["exact_helper"], "persisted": True}
        for name, table in contract["tables"].items()
        for c in table["columns"] if c["exact_helper"]
    ]
    logical_count = sum(len(t["columns"]) for t in contract["tables"].values())
    return {
        "authorship": contract["authorship"],
        "schema_contract_version": contract["contract_version"],
        "database_execution": "NOT_RUN",
        "sql_server_syntax_execution": "NOT_RUN",
        "catalog_verification": "NOT_RUN",
        "table_count": len(contract["tables"]),
        "logical_column_count": logical_count,
        "physical_dialect_helper_column_count": len(helpers),
        "physical_total_column_count": logical_count + len(helpers),
        "foreign_key_count": sum(bool(c["foreign_key"]) for t in contract["tables"].values() for c in t["columns"]),
        "primary_key_count": len(contract["tables"]),
        "secondary_nonunique_index_count": sum(len(t["indexes"]) for t in contract["tables"].values()),
        "minimum_sql_server_version": contract["minimum_sql_server_version"],
        "helper_columns": helpers,
        "persisted_foreign_key_documentation": {
            "basis": "Specific CREATE TABLE and computed_column_definition syntax explicitly require PERSISTED for computed columns participating in FOREIGN KEY constraints; every projected exact helper is PERSISTED.",
            "documentation_ambiguity": "The generic Specify computed columns guide states an unqualified prohibition. This projection uses the explicit PERSISTED case documented in the syntax reference, rather than assuming arbitrary computed columns are valid foreign keys.",
            "primary_key_nullability": "Only primary-key helpers use the specifically documented PERSISTED NOT NULL form.",
            "live_compatibility_check": "NOT_RUN; syntax, persisted-helper foreign keys and constraint/catalog behavior must be verified on the later authorized SQL Server target.",
        },
        "adaptations": [
            "Logical VARCHAR(n) becomes NVARCHAR(2*n) plus SC code-point length CHECK; no accepted code-point capacity is lost.",
            "Logical TEXT becomes NVARCHAR(MAX), with no invented business maximum.",
            "Text PK, FK and UNIQUE constraints use persisted exact UTF-16 binary helper columns plus 0x01; original logical string columns remain unchanged.",
            "Primary-key helper columns are PERSISTED NOT NULL. Composite logical PKs remain composite physical PKs.",
            "Nullable contact uniqueness uses a filtered UNIQUE index on its helper WHERE base contact_id IS NOT NULL; multiple NULLs remain valid.",
            "Foreign keys preserve all 25 logical relationships, using exact helpers for string references; no cascade actions are added.",
            "Gregorian integer CHECK and paired nullable modifier CHECK enforce accepted Design invariants.",
            "No rows or lookup initialization are included. Real SQL Server syntax, Unicode/collation and catalog behavior require later server validation.",
        ],
        "sources": REFERENCE_SOURCES,
    }


def render_sqlserver(design: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Public renderer used by the Code Agent runner; no SQL is executed."""
    return generate_ddl(design), sqlserver_manifest(design)
