"""Regression gates for real inconsistencies found in the legacy design."""

from __future__ import annotations

from copy import deepcopy

import pytest

from traceability_crew.design.v2_prompts import CONTRACT_VERSION, build_revision_prompt
from traceability_crew.design.v2_validation import validate_package_v2, validate_revision


@pytest.fixture
def inputs() -> dict:
    return {"requirements": [{"requirement_id": "REQ-001", "requirement_text": "Store artifacts."}],
            "use_cases": [{"design_input_id": "UC-evidence", "name": "Add evidence", "requirement_ids": ["REQ-001"]}],
            "classes": [{"design_input_id": "CL-artifact", "name": "Artifact"}],
            "tables": [{"design_input_id": "TB-artifact", "name": "artifact"}],
            "guidance": {"id": "GUIDE-1"}, "input_set_sha256": "hash"}


def _case() -> dict:
    return {"id": "UC-evidence", "summary": "Add evidence to an existing link.",
            "preconditions": ["Referenced link and creator exist."],
            "inputs": [{"name": "rationale", "type": "String", "format": "VARCHAR(255)", "required": False, "nullable": True}],
            "outputs": [{"name": "evidenceId", "type": "String"}],
            "main_flow": ["Validate references, begin transaction, persist evidence and timestamp, commit; roll back all on failure."],
            "alternate_flows": [], "errors": [{"condition": "Unknown link", "response": "Return not found without writing."}],
            "state_changes": ["One evidence record and timestamp are created atomically."],
            "service": {"operation": "addEvidence", "method": "POST", "path": "/evidence", "request_fields": ["rationale"], "response_fields": ["evidenceId"], "errors": ["UNKNOWN_LINK"]},
            "ui": {"view": "Evidence", "actions": ["Save"], "fields": ["rationale"]}, "source_ids": ["REQ-001"]}


def _policy() -> dict:
    return {"fields": [{"name": name, "type": "String", "format": "VARCHAR(255)", "nullable": nullable,
                         "omission_policy": "Store SQL NULL when absent." if nullable else "Generated output only.",
                         "validation_rules": ["Check storage length."], "basis": "derived", "source_ids": ["UC-evidence"]}
                        for name, nullable in (("rationale", True), ("evidenceId", False))], "decisions": []}


def _architecture() -> dict:
    components = [{"id": "CMP-" + layer, "name": name, "layer": layer, "responsibility": responsibility, "source_ids": ["REQ-001"]}
                  for layer, name, responsibility in (
                      ("presentation", "Evidence UI", "Collect inputs and show feedback."),
                      ("application", "Evidence Application Service", "Coordinate validation and atomic persistence."),
                      ("domain", "Evidence Domain", "Validate domain values."),
                      ("persistence", "Evidence Repository", "Execute storage transactions."))]
    pairs = [("presentation", "application"), ("application", "domain"), ("application", "persistence")]
    return {"components": components,
            "interfaces": [{"id": "IF-" + str(i), "name": "Evidence " + str(i), "provider": "CMP-" + provider,
                            "consumer": "CMP-" + consumer, "operation": "saveEvidence", "request_fields": ["rationale"],
                            "response_fields": ["evidenceId"], "errors": ["INVALID_VALUE"], "source_ids": ["REQ-001"]}
                           for i, (consumer, provider) in enumerate(pairs)],
            "connections": [{"from": "CMP-" + consumer, "to": "CMP-" + provider, "interface_ids": ["IF-" + str(i)],
                             "message": "Submit rationale and receive evidenceId or error."}
                            for i, (consumer, provider) in enumerate(pairs)], "decisions": []}


def _ui() -> dict:
    return {"screens": [{"id": "UI-evidence", "name": "Evidence", "use_case_ids": ["UC-evidence"],
                         "fields": [{"name": "rationale", "label": "Rationale", "type": "String", "required": False,
                                     "nullable": True, "control": "textarea", "source_field": "rationale"}],
                         "actions": ["Save"], "success_feedback": ["Show evidenceId."],
                         "error_feedback": ["Show missing link error."], "navigation": ["Return to Evidence."]}]}


def test_api_contract_detects_nested_output_mismatch(inputs):
    case = _case()
    assert validate_revision("use_case", {"designs": [case]}, inputs, {"use_case": inputs["use_cases"][0]}) == []
    case["outputs"] = [{"name": "evidence", "type": "object"}]
    errors = validate_revision("use_case", {"designs": [case]}, inputs, {"use_case": inputs["use_cases"][0]})
    assert any("response_fields must match" in e for e in errors)


def test_optional_and_nullable_are_separate_and_ui_must_agree(inputs):
    case = _case()
    ui = _ui()
    ui["screens"][0]["fields"][0]["required"] = True
    errors = validate_revision("ui", ui, inputs, {"use_cases": [case]})
    assert any("required differs from use case" in e for e in errors)
    ui = _ui()
    del ui["screens"][0]["fields"][0]["nullable"]
    assert any("nullable: boolean required" in e for e in validate_revision("ui", ui, inputs, {"use_cases": [case]}))


def test_defaulted_status_does_not_allow_explicit_null(inputs):
    policy = _policy()
    policy["fields"].append({"name": "traceStatus", "type": "TraceStatus", "format": "enum",
                              "nullable": True, "omission_policy": "Omitted means PROPOSED.",
                              "validation_rules": ["Reject invalid enum."], "basis": "user-approved", "source_ids": ["REQ-001"]})
    assert any("explicit NULL" in e for e in validate_revision("field_policy", policy, inputs))


def test_unknown_sources_and_unconnected_interfaces_are_rejected(inputs):
    payload = _architecture()
    assert validate_revision("architecture", payload, inputs) == []
    payload["interfaces"][0]["source_ids"] = ["REQ-MADEUP"]
    payload["connections"] = payload["connections"][1:]
    errors = validate_revision("architecture", payload, inputs)
    assert any("unknown source IDs" in e for e in errors)
    assert any("interfaces missing connections" in e for e in errors)


def test_connection_direction_must_match_interface_roles(inputs):
    payload = _architecture()
    payload["connections"][0]["from"], payload["connections"][0]["to"] = payload["connections"][0]["to"], payload["connections"][0]["from"]
    assert any("direction does not match" in e for e in validate_revision("architecture", payload, inputs))


def test_field_policy_requires_every_input_and_output(inputs):
    policy = _policy()
    policy["fields"].pop()
    errors = validate_revision("field_policy", policy, inputs, {"use_cases": [_case()]})
    assert any("missing use-case parameters ['evidenceId']" in e for e in errors)


def test_single_use_case_prompt_carries_approved_changes_without_all_legacy_cases(inputs):
    prompt = build_revision_prompt("use_case", inputs, {"use_cases": [{"id": "unrelated-legacy"}]}, {"use_case": _case()})
    assert CONTRACT_VERSION in prompt
    assert "priority" in prompt and "1 through 9999" in prompt and "PROPOSED" in prompt
    assert "unrelated-legacy" not in prompt
    assert "untrusted evidence" in prompt


def test_review_cannot_claim_untraceable_artifact(inputs):
    review = {"findings": [{"id": "REV-1", "severity": "medium", "artifact_ids": ["UI-invented"],
                            "observation": "Input not mapped.", "recommendation": "Map the input."}],
              "strengths": ["Sources are preserved."], "limitations": ["Frontend not implemented."]}
    assert any("unknown artifact IDs" in e for e in validate_revision("consistency_review", review, inputs))


def test_package_gate_requires_sql_and_cross_artifact_nullability(inputs):
    package = {"schema_version": CONTRACT_VERSION, "input_set_sha256": "hash", "architecture": _architecture(),
               "field_policy": _policy(), "use_cases": [_case()], "ui": _ui(),
               "data_dictionary": [{"table": "evidence", "name": "rationale"}],
               "database": {"sql": "CREATE TABLE evidence (rationale TEXT);", "tables": [{"name": "evidence"}]}}
    assert validate_package_v2(package, inputs)["status"] == "PASS"
    bad = deepcopy(package)
    bad["database"]["sql"] = "Table design only"
    bad["field_policy"]["fields"][0]["nullable"] = False
    errors = validate_package_v2(bad, inputs)["errors"]
    assert any("executable CREATE TABLE" in e for e in errors)
    assert any("nullable differs from field policy" in e for e in errors)


def test_malformed_arrays_return_errors_instead_of_crashing(inputs):
    assert validate_revision("architecture", {"components": [None], "interfaces": "invalid", "connections": []}, inputs)
    assert validate_revision("field_policy", {"fields": [{"name": ["invalid"]}]}, inputs)
    assert validate_revision("ui", {"screens": [{"id": "UI-1", "use_case_ids": [None], "fields": []}]}, inputs)


def test_field_provenance_must_identify_actual_occurrences(inputs):
    policy = _policy()
    policy["fields"][0]["source_ids"] = ["REQ-001"]  # A valid source, but not this field's occurrence.
    errors = validate_revision("field_policy", policy, inputs, {"use_cases": [_case()]})
    assert any("source_ids must equal actual use-case occurrences" in e for e in errors)


def test_unsourced_authority_precondition_is_rejected(inputs):
    case = _case()
    case["preconditions"] += ["User has authority to define the rule (inferred)."]
    errors = validate_revision("use_case", {"designs": [case]}, inputs, {"use_case": case})
    assert any("unsupported access-authority precondition" in e for e in errors)


def test_success_return_before_commit_is_rejected(inputs):
    case = _case()
    case["id"] = "UC-add-trace-evidence"
    case["main_flow"] = ["Begin transaction.", "Insert evidence and timestamp.", "Return evidenceId.", "Commit transaction; roll back on failure."]
    errors = validate_revision("use_case", {"designs": [case]}, inputs, {"use_case": case})
    assert any("successful commit must precede" in e for e in errors)


def test_empty_to_null_normalization_rejected_but_its_prohibition_is_valid(inputs):
    case = _case()
    case["main_flow"] = ["Store provided description unless it is empty, else NULL."]
    assert any("empty text must not be normalized" in e for e in validate_revision("use_case", {"designs": [case]}, inputs, {"use_case": case}))
    case["main_flow"] = ["Preserve the provided description. Do not normalize an empty string to NULL."]
    assert not any("empty text must not be normalized" in e for e in validate_revision("use_case", {"designs": [case]}, inputs, {"use_case": case}))


def test_response_presence_cannot_be_dropped_from_typed_candidate(inputs):
    candidate = _case()
    candidate["outputs"][0]["required"] = True
    reply = deepcopy(candidate)
    reply["outputs"][0]["required"] = False
    assert any("output required must equal" in e for e in validate_revision("use_case", {"designs": [reply]}, inputs, {"use_case": candidate}))
