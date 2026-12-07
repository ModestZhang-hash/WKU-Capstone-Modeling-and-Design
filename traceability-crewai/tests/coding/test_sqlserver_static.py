"""No database engine/driver is used: these checks inspect projected text only."""

from __future__ import annotations

import ast
import copy
import json
import re
from pathlib import Path

import pytest

from traceability_crew.coding.sqlserver import (
    generate_ddl,
    quote_identifier,
    render_sqlserver,
    schema_contract,
    sqlserver_manifest,
)
from traceability_crew.coding.storage_blueprint import storage_blueprint, storage_prompt


ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json"


@pytest.fixture
def design():
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def test_logical_structure_and_physical_adaptations_are_explicit(design):
    script, manifest = render_sqlserver(design)
    assert manifest["table_count"] == 19
    assert manifest["logical_column_count"] == 62
    assert manifest["foreign_key_count"] == 25
    assert manifest["primary_key_count"] == 19
    assert manifest["physical_dialect_helper_column_count"] == 27
    assert manifest["physical_total_column_count"] == 89
    assert manifest["secondary_nonunique_index_count"] == 13
    assert script.count("CREATE TABLE ") == 19
    assert script.count("FOREIGN KEY (") == 25
    assert script.count(" PRIMARY KEY (") == 19
    assert script.count(" AS (CONVERT(VARBINARY(") == 27
    assert script.count("CREATE NONCLUSTERED INDEX ") == 13
    assert "not LLM-authored" in script
    assert "not model-authored" in manifest["authorship"]
    assert manifest["database_execution"] == "NOT_RUN"
    assert manifest["sql_server_syntax_execution"] == "NOT_RUN"
    assert manifest["catalog_verification"] == "NOT_RUN"


def test_unicode_capacity_length_and_exact_contact_filter(design):
    script = generate_ddl(design)
    # 100 Python codepoints may require 200 UTF-16 code units (400 bytes).
    assert "[contact_id] NVARCHAR(200) COLLATE Latin1_General_100_CI_AS_SC NULL" in script
    assert "[__exact_contact_id] AS (CONVERT(VARBINARY(400), [contact_id]) + 0x01) PERSISTED" in script
    assert "LEN(CAST([contact_id] AS NVARCHAR(MAX)) + N'#') - 1 <= 100" in script
    assert "CREATE UNIQUE NONCLUSTERED INDEX [UX_stakeholder_contact_id_nonnull]" in script
    assert "ON [dbo].[stakeholder] ([__exact_contact_id])\n    WHERE [contact_id] IS NOT NULL;" in script
    assert "WHERE [__exact_contact_id] IS NOT NULL" not in script
    assert "UNIQUE ([contact_id])" not in script
    assert "[description] NVARCHAR(MAX)" in script


def test_every_exact_foreign_key_points_to_compatible_persisted_key(design):
    script = generate_ddl(design)
    schema = schema_contract(design)
    for table in schema["tables"].values():
        for column in table["columns"]:
            if reference := column["foreign_key"]:
                target = next(c for c in schema["tables"][reference["table"]]["columns"] if c["name"] == reference["column"])
                assert target["storage_type"] == column["storage_type"]
                assert bool(target["exact_helper"]) == bool(column["exact_helper"])
                source_name = column["exact_helper"] or column["name"]
                target_name = target["exact_helper"] or target["name"]
                assert f"FOREIGN KEY ([{source_name}]) REFERENCES [dbo].[{reference['table']}] ([{target_name}])" in script
    assert "[__exact_stakeholder_id] AS (CONVERT(VARBINARY(256), [stakeholder_id]) + 0x01) PERSISTED NOT NULL" in script
    assert "PRIMARY KEY ([__exact_req_artifact_id], [__exact_stakeholder_id])" in script
    assert "ON DELETE CASCADE" not in script


def test_gregorian_date_and_modification_pair_constraints(design):
    script = generate_ddl(design)
    assert "[Year] BETWEEN 1 AND 9999" in script
    assert "[Month] BETWEEN 1 AND 12" in script
    assert "[Year] % 400 = 0 OR ([Year] % 4 = 0 AND [Year] % 100 <> 0)" in script
    assert "WHEN 4 THEN 30 WHEN 6 THEN 30 WHEN 9 THEN 30 WHEN 11 THEN 30" in script
    assert "[Hour] BETWEEN 0 AND 23 AND [Minute] BETWEEN 0 AND 59" in script
    assert "([modified_by_stakeholder_id] IS NULL AND [ts_modified_at] IS NULL) OR" in script
    assert "([modified_by_stakeholder_id] IS NOT NULL AND [ts_modified_at] IS NOT NULL)" in script
    assert "IDENTITY(1,1)" in script


def test_script_contains_no_business_rows_or_destructive_setup(design):
    script = generate_ddl(design)
    # Output is a string. Nothing parses/executes the generated SQL here.
    executable_text = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("--"))
    for pattern in [r"\bINSERT\s+INTO\b", r"\bUPDATE\s+\[", r"\bDELETE\s+FROM\b", r"\bDROP\b", r"\bCREATE\s+DATABASE\b", r"\bUSE\s+\["]:
        assert re.search(pattern, executable_text, re.I) is None
    assert "OBJECT_ALREADY_EXISTS" in script
    assert "BEGIN TRANSACTION;" in script
    assert "ROLLBACK TRANSACTION;" in script


def test_projection_is_deterministic_and_does_not_mutate_baseline(design):
    before = copy.deepcopy(design)
    assert generate_ddl(design) == generate_ddl(copy.deepcopy(design))
    assert sqlserver_manifest(design) == sqlserver_manifest(copy.deepcopy(design))
    assert design == before


@pytest.mark.parametrize("identifier", ["x;DROP", "x]", "dbo.table", "../x", "", "x" * 129])
def test_unsafe_sql_identifiers_are_rejected(identifier):
    with pytest.raises(ValueError):
        quote_identifier(identifier)


def test_invalid_type_and_unknown_reference_fail_closed(design):
    modified = copy.deepcopy(design)
    modified["database"]["tables"][0]["columns"][0]["data_type"] = "MONEY"
    with pytest.raises(ValueError, match="UNSUPPORTED_SQL_TYPE"):
        generate_ddl(modified)
    modified = copy.deepcopy(design)
    modified["database"]["tables"][5]["columns"][-1]["constraints"] = "FOREIGN KEY REFERENCES absent(id), NOT NULL"
    with pytest.raises(ValueError, match="MISMATCHED_ENTITY"):
        generate_ddl(modified)


def test_renderer_source_has_no_database_or_subprocess_imports():
    source = ROOT / "src/traceability_crew/coding/sqlserver.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    imported = {node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported <= {"__future__", "re", "typing"}


def test_generation_blueprint_requires_recording_doubles_and_full_rows(design):
    blueprint = storage_blueprint(design)
    prompt = storage_prompt(design)
    assert blueprint["output_path"] == "traceability_app/storage.py"
    assert blueprint["schema_contract"] == schema_contract(design)
    assert "def insert(self, table, row) -> dict" in prompt
    assert "def update(self, table, keydict, changes) -> dict" in prompt
    assert "recording DB-API double" in prompt
    assert "Do not invoke it anywhere" in prompt
    assert "do not silently commit partial effects" in prompt
    assert "SCHEMA_CONTRACT_JSON" in prompt


def test_manifest_records_official_sources_and_unexecuted_status(design):
    manifest = sqlserver_manifest(design)
    assert all(s["url"].startswith("https://learn.microsoft.com/") for s in manifest["sources"])
    assert any("PERSISTED computed" in s["topic"] for s in manifest["sources"])
    assert all(h["persisted"] for h in manifest["helper_columns"])
    assert "NOT_RUN" in manifest["persisted_foreign_key_documentation"]["live_compatibility_check"]
    assert "unqualified prohibition" in manifest["persisted_foreign_key_documentation"]["documentation_ambiguity"]
