"""Independent delivery regressions; fixtures are written only to pytest temp."""

from __future__ import annotations

from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pytest

from traceability_crew.design.inputs import load_design_inputs
from traceability_crew.design.render_v2 import render_schema_sql, verify_sqlite_schema
from traceability_crew.design.revision import data_dictionary, prepare_baseline


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("revision_delivery", ROOT / "tools/verify_design_revision_delivery.py")
delivery = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(delivery)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def complete_run(tmp_path):
    """A static synthetic delivery, never represented as actual model evidence."""
    inputs = load_design_inputs(ROOT / "submission/assignment3")
    original = ROOT / "artifacts/design/20260929_r002/design_handoff.json"
    baseline = tmp_path / "baseline.json"
    baseline.write_bytes(original.read_bytes())
    package, changes = prepare_baseline(json.loads(original.read_text()), inputs)
    package["schema_version"] = "design.instructor.20261016.v2"
    package["requirements"] = inputs["requirements"]
    package["source_models"] = {"tables": inputs["tables"], "classes": inputs["classes"]}
    package["data_dictionary"] = data_dictionary(inputs, package["use_cases"], {"fields": []})
    package["traceability"] = {ident: {"coverage": "partial", "gap": "Missing upstream workflow."} for ident in ("REQ-023", "REQ-040")}
    package["lineage"] = {"baseline": str(baseline), "baseline_sha256": sha256(baseline.read_bytes()).hexdigest(),
                          "fresh_agent_sections": ["architecture", "use_cases", "field_policy", "ui", "agent_review"],
                          "retained_with_recorded_corrections": ["classes", "table narratives", "test obligations"],
                          "deterministic_projections": ["data_dictionary", "database SQL", "diagrams", "wireframes"], "transformations": changes}
    screens = []
    create_pair = ["UC-create-artifact", "UC-categorize-artifact"]
    for case in package["use_cases"]:
        if case["id"] == "UC-categorize-artifact":
            continue
        screens.append({"id": "UI-" + case["id"][3:], "name": case["name"], "use_case_ids": create_pair if case["id"] == create_pair[0] else [case["id"]],
                        "fields": [{k: f[k] for k in ("name", "type", "required", "nullable")} for f in case["inputs"]],
                        "actions": ["Submit"], "success_feedback": ["Show result."], "error_feedback": ["Show validation error."], "navigation": ["Return to form."]})
    package["ui"] = {"screens": screens}
    sql = render_schema_sql(inputs["tables"], timestamp_checks=True)
    package["database"] = {"dialect": "SQLite", "sql": sql}
    run = tmp_path / "run"
    run.mkdir()
    write(run / "design_handoff.json", package)
    sql_record = verify_sqlite_schema(sql, inputs["tables"])
    write(run / "sql_verification.json", sql_record)
    (run / "schema.sqlite.sql").write_text(sql, encoding="utf-8")
    (run / "schema.mysql.sql").write_text("-- Not executed\n", encoding="utf-8")
    (run / "image.png").write_bytes(b"synthetic-image-fixture")
    (run / "image.svg").write_text("<svg/>", encoding="utf-8")
    visual = {"png": "image.png", "svg": "image.svg"}
    manifest = {"sqlite_sql": "schema.sqlite.sql", "mysql_sql": "schema.mysql.sql", "sql_verification_file": "sql_verification.json",
                "component_diagram": {"overview": visual, "interfaces": visual},
                "ui_wireframes": [{"id": s["id"], "use_case_ids": s["use_case_ids"], **visual} for s in screens]}
    write(run / "render_manifest.json", manifest)
    tasks = ["architecture", *delivery.EXPECTED_CASES, "field_policy", "ui", "consistency_review"]
    for name in tasks:
        write(run / "tasks" / (name + ".record.json"), {"status": "PASS", "fingerprint": "synthetic-fixture", "producer": "Real local CrewAI Design Agent", "attempt": 1})
        write(run / "tasks" / (name + ".json"), {"fixture": True})
        write(run / "inference" / (name + ".attempt1.call001.response.json"), {"done": True, "response": '{"fixture":true}'})
        write(run / "inference" / (name + ".attempt1.call001.request.json"), {"model": "deepseek-synthetic-fixture", "raw": True, "format": {"type": "object"}})
    write(run / "validation_report.json", {"status": "PASS", "real_model_call_count": len(tasks)})
    write(run / "completion.json", {"status": "PASS", "real_model_calls": len(tasks), "application_test_execution": False, "cross_group_work": False})
    frozen = tmp_path / "historical.txt"
    frozen.write_bytes(b"preserve original")
    preservation = tmp_path / "preservation.json"
    write(preservation, {"files": [{"path": str(frozen), "size_bytes": len(frozen.read_bytes()), "sha256": sha256(frozen.read_bytes()).hexdigest()}]})
    return run, preservation, package, frozen


def test_complete_gate_is_read_only_and_discloses_limits(complete_run):
    run, preservation, _, _ = complete_run
    before = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    result = delivery.verify(run, preservation)
    assert result["status"] == "PASS", result["errors"]
    assert result["evidence"]["dictionary"]["physical_fields"] == 60
    assert result["evidence"]["sql"]["actual_foreign_key_count"] == 23
    assert result["evidence"]["preservation"]["unchanged_file_count"] == 1
    assert any("application services" in w for w in result["warnings"])
    assert before == {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    assert not (run / "delivery_verification.json").exists()


def test_missing_physical_column_or_bad_mapping_fails(complete_run):
    run, preservation, package, _ = complete_run
    fields = package["data_dictionary"]["fields"]
    fields.pop(0)
    parameter = next(f for f in fields if f["context"] == "inputs")
    parameter["storage_mapping"] = ["artifact.invented_column"]
    write(run / "design_handoff.json", package)
    errors = delivery.verify(run, preservation)["errors"]
    assert any("exact 60 source columns" in e for e in errors)
    assert any("invalid physical storage mapping" in e for e in errors)


def test_auto_generated_primary_key_not_required_input(complete_run):
    run, preservation, package, _ = complete_run
    auto = next(f for f in package["data_dictionary"]["fields"] if f["id"] == "DATA-structured_timestamp.ts_id")
    auto["required"] = True
    write(run / "design_handoff.json", package)
    assert any("insert presence/nullability conflicts" in e for e in delivery.verify(run, preservation)["errors"])


def test_ui_mismatch_and_hidden_partial_requirement_fail(complete_run):
    run, preservation, package, _ = complete_run
    package["ui"]["screens"][0]["fields"][0]["type"] = "Integer"
    package["traceability"]["REQ-040"]["coverage"] = "designed"
    write(run / "design_handoff.json", package)
    errors = delivery.verify(run, preservation)["errors"]
    assert any("type differs from use case" in e for e in errors)
    assert any("remaining partial coverage" in e for e in errors)


def test_old_year_sql_is_detected_by_actual_execution(complete_run):
    run, preservation, package, _ = complete_run
    package["database"]["sql"] = package["database"]["sql"].replace('"Year" BETWEEN 1 AND 9999', '"Year" BETWEEN 1900 AND 2100')
    write(run / "design_handoff.json", package)
    assert any("calendar boundary not enforced" in e for e in delivery.verify(run, preservation)["errors"])


def test_changed_history_and_missing_inference_are_core_failures(complete_run):
    run, preservation, _, frozen = complete_run
    frozen.write_text("changed fixture", encoding="utf-8")
    (run / "inference/architecture.attempt1.call001.response.json").unlink()
    errors = delivery.verify(run, preservation)["errors"]
    assert any("frozen file missing or changed" in e for e in errors)
    assert any("accepted attempt inference missing" in e for e in errors)


def test_inherited_nullable_and_enum_mistakes_are_rejected(complete_run):
    run, preservation, package, _ = complete_run
    cls = next(c for c in package["classes"] if c["id"] == "CL-modelartifact")
    cls["methods"][0]["errors"] = ["Reject null modelingTool."]
    link = next(c for c in package["classes"] if c["id"] == "CL-traceabilitylink")
    next(m for m in link["methods"] if m["name"] == "getKind")["returns"] = "String"
    write(run / "design_handoff.json", package)
    errors = delivery.verify(run, preservation)["errors"]
    assert any("nullable metadata still rejected" in e for e in errors)
    assert any("getKind must return TraceLinkKind" in e for e in errors)


def test_changed_model_answer_cannot_be_presented_as_accepted_output(complete_run):
    run, preservation, _, _ = complete_run
    write(run / "tasks/architecture.json", {"changed_after_inference": True})
    assert any("accepted task differs from saved model answer" in e for e in delivery.verify(run, preservation)["errors"])


@pytest.mark.parametrize("class_id", sorted(delivery.NULLABLE_CLASSES))
def test_accept_null_plus_non_null_type_error_is_valid(complete_run, class_id):
    run, preservation, package, _ = complete_run
    cls = next(c for c in package["classes"] if c["id"] == class_id)
    cls["methods"][0]["logic"] = ["Accept NULL or a string; preserve a supplied empty string."]
    cls["methods"][0]["errors"] = ["LENGTH_EXCEEDED if a supplied string exceeds the source limit; TYPE_ERROR for a non-string non-NULL value."]
    write(run / "design_handoff.json", package)
    errors = delivery.verify(run, preservation)["errors"]
    assert not any("nullable metadata still rejected" in e for e in errors), errors


@pytest.mark.parametrize("class_id", sorted(delivery.NULLABLE_CLASSES))
def test_actual_null_rejection_is_detected_in_every_subtype(complete_run, class_id):
    run, preservation, package, _ = complete_run
    cls = next(c for c in package["classes"] if c["id"] == class_id)
    cls["methods"][0]["errors"] = ["TYPE_ERROR when the metadata value is NULL."]
    write(run / "design_handoff.json", package)
    assert any("nullable metadata still rejected: " + class_id in e for e in delivery.verify(run, preservation)["errors"])


def test_invented_regex_and_length_fail_source_format_gate(complete_run):
    run, preservation, package, _ = complete_run
    case = next(c for c in package["use_cases"] if c["id"] == "UC-create-artifact")
    case["inputs"][0]["format"] = "^[A-Za-z0-9_-]{1,255$"
    write(run / "design_handoff.json", package)
    assert any("use-case parameter format conflicts with canonical source format" in e for e in delivery.verify(run, preservation)["errors"])


def test_raw_generate_json_mode_remains_valid(complete_run):
    run, preservation, _, _ = complete_run
    path = run / "inference/architecture.attempt1.call001.request.json"
    write(path, {"model": "deepseek-synthetic-fixture", "raw": True, "format": "json"})
    assert delivery.verify(run, preservation)["status"] == "PASS"


def test_hardware_required_name_null_rejection_is_not_part_number_rejection(complete_run):
    run, preservation, package, _ = complete_run
    hardware = next(c for c in package["classes"] if c["id"] == "CL-hardwareartifact")
    name_method = next(m for m in hardware["methods"] if m["name"] == "setName")
    name_method["errors"] = ["Reject NULL name because its source column is NOT NULL."]
    write(run / "design_handoff.json", package)
    assert delivery.verify(run, preservation)["status"] == "PASS"
