"""Static Design mutation tests; none execute SQL, application code or an Agent."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from traceability_crew.design.inputs import load_design_inputs
from traceability_crew.design.v3_contracts import (
    CONTRACT_VERSION, data_dictionary_v3, prepare_baseline_v3, traceability_v3,
)
from traceability_crew.design.v3_prompts import architecture_candidate, field_policy_candidate, ui_candidate
from traceability_crew.design.v3_validation import validate_v3_package, validate_v3_task


ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "artifacts/design/20261016_instructor_v2_r006/design_handoff.json"


@pytest.fixture
def design():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    inputs = load_design_inputs(ROOT / "submission/assignment3")
    package, effective, _ = prepare_baseline_v3(baseline, inputs)
    package["architecture"] = architecture_candidate(package)
    package["field_policy"] = field_policy_candidate(package["use_cases"])
    package["ui"] = ui_candidate(package["use_cases"])
    package["data_dictionary"] = data_dictionary_v3(effective, package["use_cases"], package["field_policy"])
    package["traceability"] = traceability_v3(effective, package["use_cases"])
    package["scope"] = {"all_33_functional_requirements": True,
                        "stakeholder_operations": ["create", "query", "update"],
                        "evidence_editable_fields": ["rationale", "notes"], "running_ui": False}
    package["database"]["semantic_policies"] = {
        "nullable_contact_unique": "Non-NULL contact_id is unique; multiple NULL values are allowed via filtered uniqueness.",
        "identity": "Preserve generated integer identity and caller-supplied source key semantics.",
        "transaction": "Application writes and server timestamp allocation are atomic and roll back on failure.",
        "modifier_pair": "Both modifier columns are NULL together on creation or non-NULL together after an edit.",
    }
    package["tooling_contract"] = {
        "status": "DESIGN_ONLY",
        "roles": {"code_agent": {"responsibilities": ["Future design-to-code and FR traceability."]},
                  "sql_execution_agent": {"responsibilities": ["Future approved target execution and receipts."]}},
        "messages": [{"type": "ddl_submission", "required_fields": ["request_id", "target", "ddl"],
                      "result_fields": ["request_id", "status", "schema_receipt"],
                      "error_codes": ["INVALID_TARGET", "DDL_FAILURE"]}],
    }
    package["verification"] = {key: "NOT_RUN" for key in (
        "database_operations", "application_code_generation", "code_agent_implementation", "sql_server_execution")}
    return package, inputs, baseline, effective


def _errors(design):
    package, inputs, baseline, _ = design
    return validate_v3_package(package, inputs, baseline)["errors"]


def _case(package, ident):
    return next(c for c in package["use_cases"] if c["id"] == ident)


def test_complete_author_candidate_passes_without_executing_any_material(design):
    package, inputs, baseline, _ = design
    report = validate_v3_package(package, inputs, baseline)
    assert report["errors"] == []
    assert report["status"] == "PASS"
    assert report["counts"]["requirements"] == 33
    assert report["counts"]["use_cases"] == 12
    assert report["counts"]["physical_columns"] == 62
    assert report["counts"]["foreign_keys"] == 25
    assert report["validation_mode"] == "PURE_STATIC_NO_DATABASE_OR_APPLICATION_EXECUTION"


def test_static_acceptance_does_not_mutate_evidence(design):
    package, inputs, baseline, _ = design
    before = deepcopy((package, inputs, baseline))
    validate_v3_package(package, inputs, baseline)
    assert (package, inputs, baseline) == before


@pytest.mark.parametrize("field", ["actors", "trigger", "postconditions", "metadata_provenance"])
def test_missing_required_use_case_metadata_is_rejected(design, field):
    case = _case(design[0], "UC-create-stakeholder")
    del case[field]
    assert any(field in error for error in _errors(design))


def test_field_policy_keeps_same_named_different_length_occurrences_separate(design):
    package, _, _, effective = design
    fields = package["field_policy"]["fields"]
    stakeholder_name = next(f for f in fields if f["use_case_id"] == "UC-create-stakeholder" and f["direction"] == "inputs" and f["name"] == "name")
    artifact_name = next(f for f in fields if f["use_case_id"] == "UC-create-artifact" and f["direction"] == "inputs" and f["name"] == "name")
    assert stakeholder_name["format"] != artifact_name["format"]
    assert validate_v3_task("field_policy", package["field_policy"], {"inputs": effective, "use_cases": package["use_cases"]}) == []
    stakeholder_name["format"] = artifact_name["format"]
    assert any("format differs" in error for error in _errors(design))


def test_legacy_nullable_contract_cannot_be_silently_tightened(design):
    case = _case(design[0], "UC-create-artifact")
    next(f for f in case["inputs"] if f["name"] == "description")["nullable"] = False
    assert any("legacy nullable changed" in error for error in _errors(design))


def test_requirement_relabel_without_test_and_operation_mapping_is_rejected(design):
    row = design[0]["traceability"]["REQ-023"]
    row["test_ids"] = []
    row["service_operations"] = ["inventedFunction"]
    assert any("REQ-023.test_ids" in error for error in _errors(design))
    assert any("unresolved UC/test/service/table" in error for error in _errors(design))


def test_original_partial_coverage_cannot_survive(design):
    design[0]["traceability"]["REQ-040"]["coverage"] = "partial"
    design[0]["traceability"]["REQ-040"]["gap"] = "Modifier workflow deferred"
    assert any("REQ-040: complete Design coverage" in error for error in _errors(design))


def test_rule_inputs_and_tests_both_require_integer_ids(design):
    test = next(t for t in design[0]["tests"] if t["id"] == "TEST-REQ-041")
    test["input_examples"]["permitted_link_kinds"] = ["SATISFIES"]
    assert any("positive integer lookup-ID" in error for error in _errors(design))
    test["input_examples"]["permitted_link_kinds"] = [True]
    assert any("positive integer lookup-ID" in error for error in _errors(design))


def test_rule_enum_input_contract_is_rejected(design):
    case = _case(design[0], "UC-define-traceability-rules")
    next(f for f in case["inputs"] if f["name"] == "permitted_link_kinds")["type"] = "array<TraceLinkKind>"
    assert any("integer lookup ID array" in error for error in _errors(design))


def test_missing_modifier_foreign_key_and_mixed_null_pair_policy_are_rejected(design):
    database = design[0]["database"]
    evidence = next(t for t in database["tables"] if t["name"] == "trace_evidence")
    next(c for c in evidence["columns"] if c["name"] == "modified_by_stakeholder_id")["constraints"] = "NULLABLE"
    database["semantic_policies"]["modifier_pair"] = "Track only modifier; timestamp optional"
    errors = _errors(design)
    assert any("required foreign key missing" in error for error in errors)
    assert any("both be NULL or both be present" in error for error in errors)


def test_creator_and_link_cannot_be_editable_evidence_inputs(design):
    case = _case(design[0], "UC-modify-trace-evidence")
    case["inputs"].append({"name": "created_by_stakeholder_id", "type": "string", "format": "String(64)", "required": False, "nullable": False})
    assert any("creator, creation timestamp and link are immutable" in error for error in _errors(design))


def test_dictionary_rejects_invented_storage_mapping(design):
    field = next(f for f in design[0]["data_dictionary"]["fields"] if f.get("use_case_id") == "UC-modify-trace-evidence")
    field["storage_mapping"] = ["evidence_history.revision_id"]
    assert any("unknown storage mapping" in error for error in _errors(design))


def test_historical_hashes_and_source_models_cannot_change(design):
    design[0]["input_files"]["tables"]["sha256"] = "altered"
    design[0]["source_models"]["tables"][0]["name"] = "replaced"
    errors = _errors(design)
    assert any("original input-file paths/hashes changed" in error for error in errors)
    assert any("historical source_models changed" in error for error in errors)


def test_design_cannot_claim_sql_execution_or_include_generated_ddl(design):
    design[0]["database"]["sql"] = "CREATE TABLE invented (id INT);"
    design[0]["verification"]["sql_server_execution"] = "PASS"
    errors = _errors(design)
    assert any("SQL generation/execution must remain deferred" in error for error in errors)
    assert any("sql_server_execution: must honestly remain NOT_RUN" in error for error in errors)


def test_scope_cannot_add_delete_history_or_live_ui(design):
    design[0]["scope"]["stakeholder_operations"].append("delete")
    design[0]["scope"]["running_ui"] = True
    assert any("scope: must retain" in error for error in _errors(design))


def test_two_distinct_tooling_roles_and_receipt_contract_are_required(design):
    design[0]["tooling_contract"]["roles"].pop("sql_execution_agent")
    design[0]["tooling_contract"]["messages"][0]["result_fields"] = []
    errors = _errors(design)
    assert any("two distinct DESIGN_ONLY agent roles" in error for error in errors)
    assert any("result_fields" in error for error in errors)


def test_uncited_derived_requirement_mapping_needs_recorded_provenance(design):
    design[0]["traceability"]["REQ-024"]["mapping_basis"] = {}
    assert any("REQ-024:" in error and "derived mapping provenance" in error for error in _errors(design))


def test_new_use_case_contract_cannot_be_redefined_consistently_but_without_approval(design):
    case = _case(design[0], "UC-update-stakeholder")
    next(p for p in case["inputs"] if p["name"] == "name")["nullable"] = True
    assert any("UC-update-stakeholder.name: approved nullable changed" in error for error in _errors(design))


def test_extension_manifest_cannot_claim_another_source_hash(design):
    design[0]["model_extensions"][0]["original_input_set_sha256"] = "another source"
    assert any("model extension provenance differs" in error for error in _errors(design))


def test_evidence_class_cannot_keep_uncontrolled_setters(design):
    evidence = next(c for c in design[0]["classes"] if c["id"] == "CL-traceevidence")
    evidence["methods"].append({"name": "setRationale", "logic": ["Assign directly without modifier."]})
    assert any("CL-traceevidence: bounded applyEdit" in error for error in _errors(design))


def test_shared_creation_aliases_cannot_have_different_error_contracts(design):
    _case(design[0], "UC-create-artifact")["service"]["errors"].append("Unshared error")
    assert any("error catalogs must be identical" in error for error in _errors(design))


def test_invalid_top_level_returns_report_instead_of_raising():
    assert validate_v3_package(None, {})["status"] == "FAIL"
    assert validate_v3_task("use_case", None) == ["response must be a JSON object"]


def test_contract_version_is_canonical():
    assert CONTRACT_VERSION == "design.coding_readiness.20261019.v3"
