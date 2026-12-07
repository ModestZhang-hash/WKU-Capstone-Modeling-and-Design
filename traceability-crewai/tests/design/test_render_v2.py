"""Executed DDL invariants and faithful projections of explicit specifications."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sqlite3

import pytest

from traceability_crew.design.render_v2 import (
    render_component_diagram,
    render_package,
    render_schema_sql,
    render_ui_wireframes,
    schema_adaptations,
    verify_sqlite_schema,
)


SOURCE = Path(__file__).resolve().parents[2] / "submission/assignment3/models/tables.json"


@pytest.fixture
def tables():
    return json.loads(SOURCE.read_text(encoding="utf-8"))["tables"]


@pytest.fixture
def database(tables):
    conn = sqlite3.connect(":memory:")
    conn.executescript(render_schema_sql(tables, timestamp_checks=True))
    conn.execute("INSERT INTO artifact_type(type_name) VALUES ('REQUIREMENT_SPEC')")
    conn.execute("INSERT INTO trace_link_kind(kind_name) VALUES ('SATISFIES')")
    conn.execute("INSERT INTO trace_status(status_name) VALUES ('PROPOSED')")
    conn.execute("INSERT INTO stakeholder(stakeholder_id,name,role) VALUES ('S1','Alex',NULL)")
    conn.execute('INSERT INTO structured_timestamp("Year","Month","Day","Hour","Minute") VALUES (2024,2,29,12,34)')
    conn.execute('INSERT INTO artifact(artifact_id,"Name",location_uri,artifact_type_id) VALUES (\'A1\',\'Requirement\',\'file:///requirement\',1)')
    conn.execute("INSERT INTO artifact_requirement(artifact_id,priority) VALUES ('A1',NULL)")
    conn.execute("INSERT INTO artifact_version(version_id,artifact_id,ts_created_at,created_by_stakeholder_id) VALUES ('V1','A1',1,'S1')")
    conn.execute("INSERT INTO traceability_link(link_id,source_artifact_id,target_artifact_id,link_kind_id,trace_status_id) VALUES ('L1','A1','A1',1,1)")
    conn.execute("INSERT INTO trace_evidence(evidence_id,trace_link_id,ts_recorded_at,created_by_stakeholder_id) VALUES ('E1','L1',1,'S1')")
    conn.execute("INSERT INTO traceability_rule(rule_id) VALUES ('R1')")
    conn.execute("INSERT INTO rule_allowed_link_kind_junction(rule_id,link_kind_id) VALUES ('R1',1)")
    conn.execute("INSERT INTO trace_rule_artifacttype_junction(rule_id,artifact_type_id) VALUES ('R1',1)")
    conn.execute("INSERT INTO req_stakeholder_junction(req_artifact_id,stakeholder_id) VALUES ('A1','S1')")
    conn.commit()
    yield conn
    conn.close()


def test_all_source_tables_columns_and_foreign_keys_execute(tables):
    original = deepcopy(tables)
    sql = render_schema_sql(tables)
    verification = verify_sqlite_schema(sql, tables)
    assert verification["status"] == "PASS", verification["errors"]
    assert (verification["table_count"], verification["column_count"], verification["foreign_key_count"]) == (19, 60, 23)
    assert tables == original
    assert "CASCADE" not in sql and "DEFAULT" not in sql
    assert "AUTO_INCREMENT" in render_schema_sql(tables, dialect="mysql")
    assert "AUTOINCREMENT" in sql
    assert "approved_timestamp_checks" not in {item["rule"] for item in schema_adaptations(tables)}
    assert "approved_timestamp_checks" in {item["rule"] for item in schema_adaptations(tables, timestamp_checks=True)}


@pytest.mark.parametrize(("statement", "parameters", "error"), [
    ("INSERT INTO stakeholder(stakeholder_id,name) VALUES (?,?)", ("S2", None), "NOT NULL"),
    ("INSERT INTO stakeholder(stakeholder_id,name) VALUES (?,?)", (None, "Alex"), "NOT NULL"),
    ("INSERT INTO stakeholder(stakeholder_id,name) VALUES (?,?)", ("S1", "Alex"), "UNIQUE"),
    ("INSERT INTO artifact_type(type_name) VALUES (?)", ("REQUIREMENT_SPEC",), "UNIQUE"),
    ("INSERT INTO stakeholder(stakeholder_id,name) VALUES (?,?)", ("S2", "x" * 101), "CHECK"),
    ("INSERT INTO artifact_version(version_id,artifact_id,ts_created_at,created_by_stakeholder_id) VALUES (?,?,?,?)", ("V2", "missing", 1, "S1"), "FOREIGN KEY"),
    ("INSERT INTO req_stakeholder_junction(req_artifact_id,stakeholder_id) VALUES (?,?)", ("A1", "S1"), "UNIQUE"),
    ("INSERT INTO req_stakeholder_junction(req_artifact_id,stakeholder_id) VALUES (?,?)", ("A1", None), "NOT NULL"),
    ('INSERT INTO structured_timestamp("Year","Month","Day","Hour","Minute") VALUES (?,?,?,?,?)', ("not-an-integer", 1, 1, 0, 0), "CHECK"),
])
def test_real_sql_rejects_invalid_integrity_data(database, statement, parameters, error):
    with pytest.raises(sqlite3.IntegrityError, match=error):
        database.execute(statement, parameters)


def test_sql_retains_nullable_values_and_valid_self_reference(database):
    assert database.execute("SELECT role FROM stakeholder WHERE stakeholder_id='S1'").fetchone() == (None,)
    assert database.execute("SELECT priority FROM artifact_requirement WHERE artifact_id='A1'").fetchone() == (None,)
    assert database.execute("SELECT rationale,notes FROM trace_evidence WHERE evidence_id='E1'").fetchone() == (None, None)
    assert database.execute("SELECT change_comment FROM artifact_version WHERE version_id='V1'").fetchone() == (None,)
    assert database.execute("SELECT rule_description FROM traceability_rule WHERE rule_id='R1'").fetchone() == (None,)
    assert database.execute("SELECT source_artifact_id=target_artifact_id FROM traceability_link WHERE link_id='L1'").fetchone() == (1,)
    assert database.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("parts", [
    (0, 1, 1, 0, 0), (10000, 1, 1, 0, 0), (2024, 0, 1, 0, 0), (2024, 13, 1, 0, 0),
    (2024, 1, 0, 0, 0), (2024, 4, 31, 0, 0), (2023, 2, 29, 0, 0), (1900, 2, 29, 0, 0),
    (2024, 2, 30, 0, 0), (2024, 1, 1, 24, 0), (2024, 1, 1, 0, 60),
])
def test_sql_rejects_invalid_calendar_components(database, parts):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        database.execute('INSERT INTO structured_timestamp("Year","Month","Day","Hour","Minute") VALUES (?,?,?,?,?)', parts)


@pytest.mark.parametrize("parts", [(1, 1, 1, 0, 0), (9999, 12, 31, 23, 59), (2000, 2, 29, 0, 0), (2024, 2, 29, 0, 0)])
def test_sql_accepts_approved_year_bounds_and_leap_days(database, parts):
    database.execute('INSERT INTO structured_timestamp("Year","Month","Day","Hour","Minute") VALUES (?,?,?,?,?)', parts)


def test_unknown_constraints_or_fk_targets_fail_instead_of_disappearing(tables):
    invalid = deepcopy(tables)
    invalid[0]["columns"][1]["constraints"] += ", UNRECOGNIZED"
    with pytest.raises(ValueError, match="Unsupported source constraints"):
        render_schema_sql(invalid)
    invalid = deepcopy(tables)
    invalid[5]["columns"][-1]["constraints"] = "FOREIGN KEY REFERENCES missing(id), NOT NULL"
    with pytest.raises(ValueError, match="Unknown source FK target"):
        render_schema_sql(invalid)


def _architecture():
    return {
        "components": [
            {"id": "CMP-ui", "name": "Presentation", "layer": "presentation", "responsibility": "Capture artifact data and present operation feedback."},
            {"id": "CMP-service", "name": "Artifact service", "layer": "application", "responsibility": "Validate creation inputs and coordinate the atomic transaction."},
        ],
        "connections": [{"from": "CMP-ui", "to": "CMP-service", "interface_ids": ["IF-create"], "message": "Creation request and result"}],
        "interfaces": [{"id": "IF-create", "name": "Artifact creation", "provider": "CMP-service", "consumer": "CMP-ui", "operation": "createArtifact",
                        "request_fields": ["artifactId", "name"], "response_fields": ["artifactId", "versionId"], "errors": ["ID_CONFLICT"]}],
    }


def _ui_specs():
    return {"screens": [{"id": "UI-create", "name": "Create Artifact", "use_case_ids": ["UC-create-artifact"],
                         "fields": [{"name": "artifactId", "label": "Artifact identifier", "type": "String", "required": True, "nullable": False,
                                     "control": "text", "source_field": "artifact.artifact_id"}],
                         "actions": ["Submit creation"], "success_feedback": ["Return artifactId and versionId"],
                         "error_feedback": ["ID_CONFLICT: preserve entered values"], "navigation": ["Artifact overview"]}]}


def test_component_and_ui_projection_preserves_explicit_contract(tmp_path):
    pytest.importorskip("PIL")
    architecture, ui = _architecture(), _ui_specs()
    original = deepcopy((architecture, ui))
    diagram = render_component_diagram(architecture, tmp_path)
    assert diagram["component_count"] == 2 and diagram["connection_count"] == 1
    ledger = Path(diagram["interfaces"]["svg"]).read_text(encoding="utf-8")
    assert "IF-create" in ledger and "versionId" in ledger and "ID_CONFLICT" in ledger
    screens = render_ui_wireframes(ui, tmp_path)
    svg = Path(screens[0]["svg"]).read_text(encoding="utf-8")
    assert "Artifact identifier" in svg and "required: true" in svg and "nullable: false" in svg
    assert "ID_CONFLICT" in svg and "preserve entered values" in svg
    assert Path(screens[0]["png"]).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert (architecture, ui) == original
    assert all(path.parent == tmp_path for path in tmp_path.iterdir())


def test_render_rejects_unknown_interface_instead_of_inventing_message(tmp_path):
    architecture = _architecture()
    architecture["connections"][0]["interface_ids"] = ["IF-missing"]
    with pytest.raises(ValueError, match="Unknown interface"):
        render_component_diagram(architecture, tmp_path)
    assert not list(tmp_path.iterdir())


def test_render_package_has_executed_sql_proof_and_declares_adaptations(tables, tmp_path):
    pytest.importorskip("PIL")
    package = {"architecture": _architecture(), "ui": _ui_specs()}
    manifest = render_package(package, tables, tmp_path, timestamp_checks=True)
    assert manifest["sql_verification"]["status"] == "PASS"
    assert "approved_timestamp_checks" in {entry["rule"] for entry in manifest["sql_adaptations"]}
    assert Path(manifest["sqlite_sql"]).is_file()
    assert Path(manifest["mysql_sql"]).is_file()
    assert len(manifest["ui_wireframes"]) == 1
    assert manifest["ui_wireframes"][0]["id"] == "UI-create"


def test_wireframes_project_conditional_metadata_and_omission_policy_without_mutation(tmp_path):
    pytest.importorskip("PIL")
    ui = _ui_specs()
    ui["screens"][0]["fields"].append({"name": "priority", "label": "Priority", "type": "String", "required": False,
                                        "nullable": True, "control": "text", "source_field": "priority"})
    ui["screens"].append({"id": "UI-links", "name": "Manage Links", "use_case_ids": ["UC-manage-traceability-links"],
                          "fields": [{"name": "traceStatus", "label": "Trace Status", "type": "TraceStatus", "required": False,
                                      "nullable": False, "control": "select", "source_field": "traceStatus"}],
                          "actions": ["Submit"], "success_feedback": [], "error_feedback": [], "navigation": []})
    mapping = [{"type": "REQUIREMENT_SPEC", "metadata_field": "priority"},
               {"type": "SIMULATION_OUTPUT", "metadata_field": None}]
    policy = {"fields": [{"name": "traceStatus", "omission_policy": "Omission selects PROPOSED; explicit NULL is rejected"}]}
    original = deepcopy((ui, mapping, policy))
    rendered = render_ui_wireframes(ui, tmp_path, artifact_type_mapping=mapping, field_policy=policy)
    create_svg = Path(rendered[0]["svg"]).read_text(encoding="utf-8")
    links_svg = Path(rendered[1]["svg"]).read_text(encoding="utf-8")
    assert "Field catalog / conditional states" in create_svg
    assert "Show only when Type = REQUIREMENT_SPEC." in create_svg
    assert "PROPOSED" in links_svg and "explicit NULL is rejected" in links_svg
    assert (ui, mapping, policy) == original
