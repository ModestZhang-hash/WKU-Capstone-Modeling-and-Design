"""Build and compare the pinned SQL Server catalog without database access.

This deliberately supports only the accepted, SHA-256-pinned DDL. It is not a
general SQL parser and does not execute SQL, import a database driver, or open a
connection. Catalog expressions are compared conservatively: whitespace and
unquoted token case are normalized, but parentheses, quoted identifiers and
string literal contents are retained. SQL Server may rewrite equivalent
expressions (for example CAST/CONVERT or extra parentheses); those differences
must be reviewed as failures rather than silently accepted as equivalent.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any


PINNED_DDL_SHA256 = "addaabc88e4efa715869b772a2b500561b2993f264c5c32d0f3930ff45fe3585"
_ID = r"\[([A-Za-z_][A-Za-z0-9_]*)\]"
_TOKEN = re.compile(
    r"\s+|N?'(?:''|[^'])*'|\[(?:\]\]|[^\]])*\]|0[xX][0-9a-fA-F]+|"
    r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|<=|>=|<>|!=|[()+*/%,.;=<>-]"
)


class CatalogDefinitionError(ValueError):
    """The input is outside the pinned, fully understood catalog contract."""


def _tokens(expression: str) -> list[str]:
    result: list[str] = []
    end = 0
    for match in _TOKEN.finditer(expression):
        if match.start() != end:
            raise CatalogDefinitionError("Unsupported expression token")
        token = match.group()
        if not token.isspace():
            result.append(token)
        end = match.end()
    if end != len(expression):
        raise CatalogDefinitionError("Unsupported expression suffix")
    return result


def normalize_expression(expression: str) -> str:
    """Normalize lexical spacing/case without changing literals or grouping."""
    if not isinstance(expression, str):
        raise CatalogDefinitionError("Catalog expression must be text")
    tokens = _tokens(expression)
    return " ".join(
        token if token.startswith(("'", "N'", "n'", "[")) else token.upper()
        for token in tokens
    )


def _split_definitions(body: str) -> list[str]:
    tokens = _tokens(body)
    definitions: list[str] = []
    current: list[str] = []
    depth = 0
    for token in tokens:
        if token == "(":
            depth += 1
        elif token == ")":
            depth -= 1
            if depth < 0:
                raise CatalogDefinitionError("Unbalanced table definition")
        if token == "," and depth == 0:
            definitions.append(" ".join(current))
            current = []
        else:
            current.append(token)
    if depth != 0 or not current:
        raise CatalogDefinitionError("Incomplete table definition")
    definitions.append(" ".join(current))
    return definitions


def _column_names(text: str) -> list[str]:
    names = re.findall(_ID, text)
    if not names or not re.fullmatch(rf"\s*{_ID}(?:\s*,\s*{_ID})*\s*", text):
        raise CatalogDefinitionError("Unsupported key column list")
    return names


def _insert(target: dict, name: str, value: Any) -> None:
    if name in target:
        raise CatalogDefinitionError(f"Duplicate catalog object: {name}")
    target[name] = value


def _parse_column(definition: str, ordinal: int) -> tuple[str, dict]:
    computed = re.fullmatch(
        rf"{_ID}\s+AS\s+\((.*)\)\s+PERSISTED(\s+NOT\s+NULL)?", definition
    )
    if computed:
        name, expression, not_null = computed.groups()
        expression = expression.strip()
        conversion = re.fullmatch(
            rf"CONVERT\s*\(\s*VARBINARY\s*\(\s*([0-9]+)\s*\)\s*,\s*{_ID}\s*\)\s*\+\s*0x01",
            expression,
        )
        if not conversion:
            raise CatalogDefinitionError("Unknown computed-column projection")
        return name, {
            "ordinal": ordinal,
            "type": "varbinary",
            "max_length": int(conversion.group(1)) + 1,
            "nullable": not bool(not_null),
            "identity": None,
            "computed": normalize_expression(expression),
            "persisted": True,
            "collation": None,
            "default": None,
        }
    column = re.fullmatch(
        rf"{_ID}\s+(INT|NVARCHAR\s*\(\s*(?:[0-9]+|MAX)\s*\))"
        r"(?:\s+COLLATE\s+([A-Za-z_][A-Za-z0-9_]*))?"
        r"(?:\s+IDENTITY\s*\(\s*([0-9]+)\s*,\s*([0-9]+)\s*\))?"
        r"\s+(NOT\s+NULL|NULL)", definition
    )
    if not column:
        raise CatalogDefinitionError(f"Unknown column definition: {definition}")
    name, sql_type, collation, seed, increment, nullability = column.groups()
    if sql_type == "INT":
        type_name, max_length = "int", 4
    else:
        capacity = re.search(r"\(\s*([0-9]+|MAX)\s*\)", sql_type).group(1)
        type_name, max_length = "nvarchar", -1 if capacity == "MAX" else 2 * int(capacity)
    return name, {
        "ordinal": ordinal,
        "type": type_name,
        "max_length": max_length,
        "nullable": nullability == "NULL",
        "identity": {"seed": int(seed), "increment": int(increment)} if seed else None,
        "computed": None,
        "persisted": False,
        "collation": collation,
        "default": None,
    }


def _parse_table(body: str) -> dict:
    table: dict = {
        "columns": {}, "primary_key": None, "foreign_keys": {}, "checks": {},
        "unique_constraints": {}, "indexes": {},
    }
    for definition in _split_definitions(body):
        constraint = re.fullmatch(rf"CONSTRAINT\s+{_ID}\s+(.*)", definition)
        if not constraint:
            name, column = _parse_column(definition, len(table["columns"]) + 1)
            _insert(table["columns"], name, column)
            continue
        name, detail = constraint.groups()
        key = re.fullmatch(r"(PRIMARY\s+KEY|UNIQUE)\s*\((.*)\)", detail)
        if key:
            columns = _column_names(key.group(2))
            value = {"columns": columns, "directions": ["ASC"] * len(columns),
                     "type": "CLUSTERED" if key.group(1) == "PRIMARY KEY" else "NONCLUSTERED",
                     "enabled": True}
            if key.group(1) == "PRIMARY KEY":
                if table["primary_key"] is not None:
                    raise CatalogDefinitionError("Multiple primary keys")
                table["primary_key"] = {"name": name, **value}
            else:
                _insert(table["unique_constraints"], name, value)
            continue
        check = re.fullmatch(r"CHECK\s*\((.*)\)", detail)
        if not check:
            raise CatalogDefinitionError(f"Unknown table constraint: {name}")
        _insert(table["checks"], name, {"definition": normalize_expression(check.group(1)),
                                        "enabled": True, "trusted": True})
    if not table["columns"] or table["primary_key"] is None:
        raise CatalogDefinitionError("Table lacks expected columns or primary key")
    return table


def build_expected_catalog(ddl: str) -> dict:
    """Return the complete pinned physical schema; reject all unapproved DDL.

    Input must be the UTF-8 decoded, unmodified accepted schema.sql (LF line
    endings). No file reads or SQL/database operations occur in this function.
    SQL Server computed VARBINARY concatenation adds one byte for the sentinel.
    All dictionary field sets, ordered key lists, and names form the contract.
    """
    if not isinstance(ddl, str):
        raise CatalogDefinitionError("DDL must be text")
    if hashlib.sha256(ddl.encode("utf-8")).hexdigest() != PINNED_DDL_SHA256:
        raise CatalogDefinitionError("DDL does not match the accepted SHA-256")
    sql = re.sub(r"--[^\n]*", "", ddl)
    result = {"schema": "dbo", "tables": {}, "other_objects": []}
    tables = result["tables"]
    table_pattern = re.compile(rf"CREATE TABLE \[dbo\]\.{_ID}\s*\((.*?)\);", re.S)
    for match in table_pattern.finditer(sql):
        name, body = match.groups()
        _insert(tables, name, _parse_table(body))
    sql = table_pattern.sub("", sql)

    index_pattern = re.compile(
        rf"CREATE\s+(UNIQUE\s+)?NONCLUSTERED INDEX\s+{_ID}\s+ON\s+\[dbo\]\.{_ID}"
        r"\s*\((.*?)\)(?:\s+WHERE\s+(.*?))?;", re.S
    )
    for match in index_pattern.finditer(sql):
        unique, name, table_name, keys, filter_expression = match.groups()
        columns = _column_names(keys)
        _insert(tables[table_name]["indexes"], name, {
            "columns": columns, "directions": ["ASC"] * len(columns),
            "included_columns": [], "enabled": True, "unique": bool(unique),
            "type": "NONCLUSTERED",
            "filter": normalize_expression(filter_expression) if filter_expression else None,
        })
    sql = index_pattern.sub("", sql)

    foreign_pattern = re.compile(
        rf"ALTER TABLE\s+\[dbo\]\.{_ID}\s+WITH CHECK ADD CONSTRAINT\s+{_ID}\s+"
        rf"FOREIGN KEY\s*\((.*?)\)\s+REFERENCES\s+\[dbo\]\.{_ID}\s*\((.*?)\)\s+"
        r"ON DELETE NO ACTION ON UPDATE NO ACTION;", re.S
    )
    for match in foreign_pattern.finditer(sql):
        table_name, name, keys, ref_table, ref_keys = match.groups()
        _insert(tables[table_name]["foreign_keys"], name, {
            "columns": _column_names(keys), "referenced_schema": "dbo",
            "referenced_table": ref_table, "referenced_columns": _column_names(ref_keys),
            "delete_action": "NO_ACTION", "update_action": "NO_ACTION",
            "enabled": True, "trusted": True,
        })
    sql = foreign_pattern.sub("", sql)
    # The entire script is pinned. Still validate that only its known safety
    # wrapper remains after every catalog definition has been consumed.
    guards = re.findall(r"IF OBJECT_ID\(N'dbo\.([A-Za-z_][A-Za-z0-9_]*)', N'U'\) IS NOT NULL\s+"
                        r"THROW 51001, N'OBJECT_ALREADY_EXISTS: dbo\.\1', 1;", sql)
    if guards != list(tables):
        raise CatalogDefinitionError("Table guards do not match the catalog")
    sql = re.sub(r"IF OBJECT_ID\(N'dbo\.([A-Za-z_][A-Za-z0-9_]*)', N'U'\) IS NOT NULL\s+"
                 r"THROW 51001, N'OBJECT_ALREADY_EXISTS: dbo\.\1', 1;", "", sql)
    wrapper = " ".join(sql.split())
    expected_wrapper = (
        "SET ANSI_NULLS ON; SET ANSI_PADDING ON; SET ANSI_WARNINGS ON; SET ARITHABORT ON; "
        "SET CONCAT_NULL_YIELDS_NULL ON; SET QUOTED_IDENTIFIER ON; SET NUMERIC_ROUNDABORT OFF; "
        "SET XACT_ABORT ON; BEGIN TRY BEGIN TRANSACTION; COMMIT TRANSACTION; END TRY "
        "BEGIN CATCH IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION; THROW; END CATCH;"
    )
    if wrapper != expected_wrapper:
        raise CatalogDefinitionError("Unparsed SQL outside catalog definitions")
    counts = (len(tables), sum(len(t["columns"]) for t in tables.values()),
              sum(len(t["foreign_keys"]) for t in tables.values()),
              sum(len(t["checks"]) for t in tables.values()),
              sum(len(t["unique_constraints"]) for t in tables.values()),
              sum(len(t["indexes"]) for t in tables.values()))
    if counts != (19, 89, 25, 42, 3, 14):
        raise CatalogDefinitionError(f"Incomplete physical catalog: {counts}")
    return result


def compare_catalog(expected: dict, actual: dict) -> list[dict]:
    """Return all structural differences; absent/extra fields fail closed.

    Catalog collection must include ALL non-system objects, not only requested
    tables. Extra tables go in tables, and non-table user objects are listed in
    other_objects. A collector unable to see complete metadata must fail before
    comparison. Comparison is case-sensitive for object names and literals.
    """
    differences: list[dict] = []

    def visit(left: Any, right: Any, path: str) -> None:
        if type(left) is not type(right):
            differences.append({"code": "TYPE_MISMATCH", "path": path,
                                "expected": left, "actual": right})
        elif isinstance(left, dict):
            for key in sorted(set(left) | set(right)):
                child = f"{path}.{key}" if path else key
                if key not in right:
                    differences.append({"code": "MISSING", "path": child,
                                        "expected": left[key], "actual": None})
                elif key not in left:
                    differences.append({"code": "UNEXPECTED", "path": child,
                                        "expected": None, "actual": right[key]})
                else:
                    visit(left[key], right[key], child)
        elif isinstance(left, list):
            if len(left) != len(right):
                differences.append({"code": "LENGTH_MISMATCH", "path": path,
                                    "expected": left, "actual": right})
            else:
                for index, (left_value, right_value) in enumerate(zip(left, right)):
                    visit(left_value, right_value, f"{path}[{index}]")
        elif isinstance(left, str) and path.rsplit(".", 1)[-1] in {"computed", "definition", "filter"}:
            try:
                matches = normalize_expression(left) == normalize_expression(right)
            except CatalogDefinitionError:
                matches = False
            if not matches:
                differences.append({"code": "EXPRESSION_MISMATCH", "path": path,
                                    "expected": left, "actual": right})
        elif left != right:
            differences.append({"code": "VALUE_MISMATCH", "path": path,
                                "expected": left, "actual": right})

    visit(expected, actual, "")
    return differences
