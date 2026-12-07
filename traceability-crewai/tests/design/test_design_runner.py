"""Contract tests for the independent Design stage and its handoff gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from traceability_crew.design.inputs import load_inputs
from traceability_crew.design.runner import _normalize_task, _repair_batch, _tasks, run
from traceability_crew.design.validation import validate_package, validate_task


SUBMISSION = Path(__file__).resolve().parents[2] / "submission" / "assignment3"


def _response(kind: str, ids: list[str], inputs: dict) -> dict:
    if kind == "architecture":
        return {"components": [{"id": "CMP-" + layer, "name": layer, "layer": layer, "responsibility": "Enforce traceability rules", "source_ids": ["REQ-006"]} for layer in ("presentation", "application", "domain", "persistence")],
                "connections": [], "decisions": [{"id": "DEC-1", "choice": "Use four layers", "rationale": "Separate responsibilities", "alternative": "One component", "basis": "inferred", "source_ids": ["REQ-006"]}],
                "creation_metadata_policy": {"location_uri": "request", "creator_id": "request", "version_timestamp": "server generated"}}
    designs = []
    for item_id in ids:
        if kind == "use_case":
            uc = next(u for u in inputs["use_cases"] if u["design_input_id"] == item_id)
            flow = (["Insert base artifact row into artifact table", "Insert subtype row with hardware name from base name",
                     "Create structured_timestamp row", "Insert artifact_version row referencing the timestamp",
                     "Commit transaction for atomic creation"] if item_id == "UC-create-artifact" else
                    ["Bind candidate link kind to a request-scoped TraceabilityRule instance", "Call isLinkValid(source Artifact, target Artifact)", "Map true to VALID and false to BROKEN"]
                    if item_id == "UC-validate-trace-links" else
                    ["Validate stakeholder", "Insert structured_timestamp row", "Persist omitted rationale and notes as NULL"]
                    if item_id == "UC-add-trace-evidence" else
                    ["Generate UUID v4 versionId", "Validate stakeholder", "Insert structured_timestamp row", "Insert artifact_version with NULL change_comment when omitted"]
                    if item_id == "UC-manage-artifact-versions" else
                    ["Select ArtifactType during creation", "Call createArtifact with all six inputs and selected type literal; delegated creation persists matching subtype, timestamp, and initial version"]
                    if item_id == "UC-categorize-artifact" else ["Validate input", "Persist result"])
            inputs_for_case = ([{"name": "createdByStakeholderId", "type": "String", "required": True}]
                               if item_id in {"UC-add-trace-evidence", "UC-manage-artifact-versions"} else [])
            if item_id == "UC-add-trace-evidence":
                inputs_for_case += [{"name": name, "type": "String", "required": False} for name in ("rationale", "notes")]
            if item_id == "UC-define-traceability-rules":
                inputs_for_case = [{"name": "description", "type": "String", "required": False}]
                flow = ["Generate a unique UUIDv4 rule_id and reject a collision", "When description is omitted, insert rule_description as NULL", "Insert rule and allowed junction rows"]
            designs.append({"id": item_id, "summary": "Perform the requested operation", "preconditions": [], "inputs": inputs_for_case, "outputs": [],
                            "main_flow": flow, "alternate_flows": [],
                            "errors": [{"condition": "Invalid input", "response": "Return validation error"}] +
                            ([{"condition": "Attempted reclassification of existing artifact", "response": "Reject reclassification with conflict"}]
                             if item_id == "UC-categorize-artifact" else []), "state_changes": [],
                            "service": {"operation": "execute", "method": "POST", "path": "/operations", "request_fields": ["locationUri", "createdByStakeholderId"], "response_fields": [], "errors": []},
                            "ui": {"view": "Operation", "actions": [], "fields": []}, "source_ids": uc["requirement_ids"], "decisions": [],
                            "subtype_mapping": [{"type": key, "table": value} for key, value in {"REQUIREMENT_SPEC": "artifact_requirement", "ARCHITECTURE_MODEL": "artifact_model", "SOURCE_CODE": "artifact_code", "TEST_CASE": "artifact_test", "HARDWARE_SPEC": "artifact_hardware", "DOCUMENT": "artifact_document", "SIMULATION_OUTPUT": None, "INTERFACE_DEFINITION": None}.items()] if item_id == "UC-create-artifact" else [],
                            "hardware_name_source": "base artifact name" if item_id == "UC-create-artifact" else None})
            if item_id == "UC-categorize-artifact":
                designs[-1]["category_options"] = next(c["literals"] for c in inputs["classes"] if c["name"] == "ArtifactType")
                designs[-1]["inputs"] = [{"name": name, "type": "String", "required": True} for name in ("artifactId", "name", "versionId", "type", "locationUri", "createdByStakeholderId")]
                designs[-1]["outputs"] = [{"name": "artifactId", "type": "String"}, {"name": "versionId", "type": "String"}]
                designs[-1]["service"] = {"operation": "createArtifact", "method": "POST", "path": "/artifacts/create",
                                          "request_fields": ["artifactId", "name", "versionId", "type", "locationUri", "createdByStakeholderId"],
                                          "response_fields": ["artifactId", "versionId"], "errors": []}
            if item_id == "UC-manage-traceability-links":
                designs[-1]["service"]["request_fields"].append("traceStatus")
        elif kind == "classes":
            source = next(c for c in inputs["classes"] if c["design_input_id"] == item_id)
            class_design = {"id": item_id, "responsibility": "Hold domain state", "methods": [
                {"name": m["name"], "parameters": [], "returns": "value", "logic": ["Apply rule"], "errors": []} for m in source.get("operations", [])],
                "invariants": [], "source_ids": [item_id], "decisions": []}
            if source["kind"] == "enum":
                class_design["enum_literals"] = source["literals"]
                class_design["invariants"] = ["Values: " + ", ".join(source["literals"])]
            if item_id == "CL-artifactfactory":
                mapping = {"REQUIREMENT_SPEC": "RequirementArtifact", "ARCHITECTURE_MODEL": "ModelArtifact", "SOURCE_CODE": "CodeArtifact", "TEST_CASE": "TestArtifact", "HARDWARE_SPEC": "HardwareArtifact", "DOCUMENT": "DocumentArtifact", "SIMULATION_OUTPUT": "GenericArtifact", "INTERFACE_DEFINITION": "GenericArtifact"}
                class_design["type_dispatch"] = [{"type": key, "target_class": value} for key, value in mapping.items()]
                class_design["supporting_classes"] = [{"id": "CLD-genericartifact", "name": "GenericArtifact", "extends": "Artifact", "handled_types": ["SIMULATION_OUTPUT", "INTERFACE_DEFINITION"], "purpose": "Represent base-only artifacts", "basis": "inferred", "source_ids": ["CL-artifact", "CL-artifacttype"]}]
            if item_id == "CL-traceabilityrule":
                class_design["validation_context"] = {"candidate_kind_binding": "Bind the candidate kind immutably", "lifecycle": "New instance per request"}
                class_design["methods"][0]["logic"] = ["Check bound candidate kind against permittedLinkKinds", "Check both source and target ArtifactType values are members of the allowed set from trace_rule_artifacttype_junction"]
            designs.append(class_design)
        elif kind == "tables":
            designs.append({"id": item_id, "purpose": "Persist domain data", "keys": [], "indexes": [], "invariants": [], "transactions": [], "source_ids": [item_id], "decisions": []})
            if item_id in {"TB-artifact-version", "TB-trace-evidence"}:
                designs[-1]["transactions"] = ["Use the explicit created_by_stakeholder_id input, validate the stakeholder FK, and insert the row"]
            if item_id == "TB-artifact-version":
                designs[-1]["transactions"] = ["Use explicit created_by_stakeholder_id input; server creates and inserts structured_timestamp, then stores ts_created_at; omitted change_comment is NULL"]
            if item_id == "TB-traceability-rule":
                designs[-1]["keys"] = ["rule_id VARCHAR(64) PRIMARY KEY"]
                designs[-1]["invariants"] = ["rule_description is NULLABLE"]
        else:
            req_id = item_id.removeprefix("TEST-")
            expected = {"REQ-001": "Artifact type is REQUIREMENT_SPEC", "REQ-002": "Trace status is PROPOSED",
                        "REQ-004": "Multiple stakeholders are associated through req_stakeholder_junction rows",
                        "REQ-006": "An allowed SATISFIES TraceLinkKind passes and a disallowed kind fails",
                        "REQ-007": "isLinkValid returns true for SATISFIES and false for a forbidden kind",
                        "REQ-003": "Stored year, month, day, hour, minute match server time",
                        "REQ-005": "The source and target fields remain separate even when both contain the same artifact ID",
                        "REQ-009": "Omitted changeComment is stored as NULL while server-generated versionId remains globally unique across all versions and server-created structured_timestamp persists",
                        "REQ-010": "Multiple stakeholders are recorded in req_stakeholder_junction for one requirement artifact",
                        "REQ-011": "Two links created without caller-supplied IDs return distinct server-generated linkIds",
                        "REQ-014": "Omitted rationale and notes are stored as NULL",
                        "REQ-015": "With explicit ruleId, permitted kind yields VALID and true; forbidden kind yields BROKEN and false",
                        "REQ-013": "traceability_link.trace_status_id references the assigned TraceStatus",
                        "REQ-016": "Omitted priority is stored as NULL",
                        "REQ-017": "Omitted modelingTool is stored as NULL",
                        "REQ-018": "Omitted language is stored as NULL",
                        "REQ-019": "Omitted testType is stored as NULL",
                        "REQ-020": "Omitted partNumber is stored as NULL while hardware name is present",
                        "REQ-021": "Omitted fileFormat is stored as NULL",
                        "REQ-023": "Omitted role is stored as NULL",
                        "REQ-024": "Invalid timestamp components are rejected and no timestamp is stored",
                        "REQ-037": "Justification is stored as trace_evidence.rationale",
                        "REQ-038": "Omitted freeform notes are stored as NULL",
                        "REQ-039": "trace_evidence.ts_recorded_at references structured_timestamp with year, month, day, hour, minute components",
                        "REQ-040": "The explicit created_by_stakeholder_id references a valid stakeholder foreign key",
                        "REQ-041": "First two successful Define Traceability Rules calls return distinct server-generated UUIDv4 rule IDs; their junction associations persist in rule_allowed_link_kind_junction and trace_rule_artifacttype_junction with traceability_rule. A generated duplicate collision creates no additional rows in any of those tables",
                        "REQ-042": "Omitted rule_description is stored as NULL",
                        "REQ-043": "For the existing link, a forbidden kind from rule_allowed_link_kind_junction yields false and traceability_link.trace_status_id BROKEN; an allowed kind yields true and traceability_link.trace_status_id VALID",
                        "REQ-044": "The association is stored in trace_rule_artifacttype_junction",
                        "REQ-045": "The requirement and stakeholder association is stored in req_stakeholder_junction",
                        "REQ-012": "Link kind is SATISFIES"}.get(req_id, "State matches requirement")
            designs.append({"id": item_id, "requirement_id": req_id, "design_rule": "Enforce the requirement", "scenario": "Valid request", "setup": "Create records", "action": "Invoke operation", "expected": expected, "basis": "derived"})
            if req_id == "REQ-007":
                designs[-1]["action"] = "Bind the candidate kind on the request-scoped rule, then call isLinkValid(source, target)"
            if req_id == "REQ-009":
                designs[-1]["action"] = "Call Manage Artifact Versions with artifactId and creator, omitting changeComment; server generates versionId and inserts structured_timestamp"
            if req_id == "REQ-041":
                designs[-1]["action"] = "Call Define Traceability Rules twice successfully without supplying rule_id, then inject a duplicate generated UUID for a third call"
            if req_id == "REQ-043":
                designs[-1]["setup"] = "Define Traceability Rules creates rule1 with SATISFIES allowed in rule_allowed_link_kind_junction; Manage Traceability Links creates an existing CONFLICTS_WITH link without ruleId"
                designs[-1]["action"] = "Call Validate Trace Links with existing linkId and separate ruleId"
            if req_id == "REQ-011":
                designs[-1]["id_generation_policy"] = "server-generated"
            if req_id == "REQ-037":
                designs[-1]["action"] = "Create link, then add trace evidence with its justification"
    return {"designs": designs}


def test_existing_deliverable_is_consumable() -> None:
    inputs = load_inputs(SUBMISSION)
    assert (len(inputs["requirements"]), len(inputs["use_cases"]), len(inputs["classes"]), len(inputs["tables"])) == (33, 8, 17, 19)
    assert all(item["design_input_id"] for item in inputs["use_cases"])


def test_task_gate_rejects_missing_and_unknown_design_items() -> None:
    inputs = load_inputs(SUBMISSION)
    first = inputs["use_cases"][0]
    expected = [first["design_input_id"]]
    assert validate_task("use_case", {"designs": []}, expected, inputs)
    malformed = _response("use_case", expected, inputs)
    malformed["designs"][0]["source_ids"] = ["REQ-NONEXISTENT"]
    assert any("source ID" in message for message in validate_task("use_case", malformed, expected, inputs))


def test_create_artifact_gate_rejects_invented_enum_and_unresolved_flow() -> None:
    inputs = load_inputs(SUBMISSION)
    item_id = next(u["design_input_id"] for u in inputs["use_cases"] if u["name"] == "Create Artifact")
    payload = _response("use_case", [item_id], inputs)
    design = payload["designs"][0]
    design["alternate_flows"] = [{"condition": "Artifact type is 'MODEL_ARTIFACT'", "steps": ["User may choose a default."]}]
    messages = validate_task("use_case", payload, [item_id], inputs)
    assert any("invalid ArtifactType" in message for message in messages)
    assert any("unresolved optional" in message for message in messages)


def test_class_gate_normalizes_shape_but_rejects_nullable_conflict() -> None:
    inputs = load_inputs(SUBMISSION)
    item_id = "CL-traceevidence"
    payload = _response("classes", [item_id], inputs)
    payload["designs"][0]["invariants"] = "rationale and notes must be non-null"
    _normalize_task("classes", payload)
    assert isinstance(payload["designs"][0]["invariants"], list)
    assert any("nullable column" in message for message in validate_task("classes", payload, [item_id], inputs))


def test_single_design_object_is_wrapped_without_content_change() -> None:
    inputs = load_inputs(SUBMISSION)
    design = _response("classes", ["CL-traceabilityrule"], inputs)["designs"][0]
    normalized = _normalize_task("classes", dict(design), inputs)
    assert normalized["designs"] == [design]


def test_use_case_gate_rejects_unrecorded_access_policy() -> None:
    inputs = load_inputs(SUBMISSION)
    item_id = "UC-define-traceability-rules"
    payload = _response("use_case", [item_id], inputs)
    payload["designs"][0]["preconditions"] = ["User is authenticated and authorized to configure rules"]
    assert any("access control" in message for message in validate_task("use_case", payload, [item_id], inputs))


def test_association_gate_rejects_unrelated_evidence_write_and_malformed_error() -> None:
    inputs = load_inputs(SUBMISSION)
    item_id = "UC-associate-stakeholders"
    payload = _response("use_case", [item_id], inputs)
    design = payload["designs"][0]
    design["state_changes"] = ["Insert trace_evidence row"]
    design["errors"] = [{"condition": "Invalid stakeholder", "wrong_key": "Reject"}]
    messages = validate_task("use_case", payload, [item_id], inputs)
    assert any("trace links or evidence" in message for message in messages)
    assert any("incomplete error" in message for message in messages)


def test_focused_batch_repair_keeps_valid_agent_member(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    inputs = load_inputs(SUBMISSION)
    ids = ["CL-traceevidence", "CL-traceabilityrule"]
    payload = _response("classes", ids, inputs)
    payload["designs"][0]["invariants"] = ["rationale and notes must be non-null"]
    (tmp_path / "classes-03.attempt1.txt").write_text(json.dumps(payload), encoding="utf-8")
    calls: list[str] = []

    def focused(_agent: object, prompt: str) -> str:
        calls.append(prompt)
        return json.dumps(_response("classes", ["CL-traceevidence"], inputs))

    monkeypatch.setattr("traceability_crew.design.runner.run_design_task", focused)
    repaired = _repair_batch("classes-03", "classes", ids, inputs, tmp_path, object())
    assert repaired is not None
    assert [item["id"] for item in repaired["designs"]] == ids
    assert len(calls) == 1
    assert repaired["designs"][1] == payload["designs"][1]


def test_data_gate_rejects_redundant_key_index_and_invented_transitions() -> None:
    inputs = load_inputs(SUBMISSION)
    item_id = "TB-trace-status"
    payload = _response("tables", [item_id], inputs)
    design = payload["designs"][0]
    design["indexes"] = [{"columns": ["status_name"], "reason": "Lookup"}]
    design["invariants"] = ["Status transitions are enforced by this lookup table"]
    messages = validate_task("tables", payload, [item_id], inputs)
    assert any("redundant index" in message for message in messages)
    assert any("transition rules" in message for message in messages)


def test_factory_gate_requires_dispatch_for_base_only_types() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("classes", ["CL-artifactfactory"], inputs)
    payload["designs"][0]["type_dispatch"] = payload["designs"][0]["type_dispatch"][:-2]
    assert any("all eight types" in message for message in validate_task("classes", payload, ["CL-artifactfactory"], inputs))


def test_enum_gate_rejects_omitted_source_literal() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("classes", ["CL-artifacttype"], inputs)
    payload["designs"][0]["enum_literals"] = payload["designs"][0]["enum_literals"][:-1]
    assert any("exactly preserve" in message for message in validate_task("classes", payload, ["CL-artifacttype"], inputs))


def test_rule_method_gate_requires_bound_candidate_kind() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("classes", ["CL-traceabilityrule"], inputs)
    payload["designs"][0]["validation_context"] = {}
    assert any("request-scoped" in message for message in validate_task("classes", payload, ["CL-traceabilityrule"], inputs))


def test_link_validation_gate_requires_binding_before_declared_method() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("use_case", ["UC-validate-trace-links"], inputs)
    payload["designs"][0]["main_flow"].pop(0)
    assert any("bind candidate" in message for message in validate_task("use_case", payload, ["UC-validate-trace-links"], inputs))


def test_requirement_test_gate_rejects_invented_enum_values() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-002"], inputs)
    payload["designs"][0]["expected"] = "Status is Draft or Approved"
    assert any("actual TraceStatus literal" in message for message in validate_task("tests", payload, ["TEST-REQ-002"], inputs))


def test_categorization_gate_rejects_existing_type_mutation() -> None:
    inputs = load_inputs(SUBMISSION)
    item_id = "UC-categorize-artifact"
    payload = _response("use_case", [item_id], inputs)
    payload["designs"][0]["main_flow"].append("Update artifact_type_id of the existing artifact")
    assert any("must not mutate" in message for message in validate_task("use_case", payload, [item_id], inputs))


def test_requirement_test_gate_rejects_same_id_prohibition_and_attribute_inference() -> None:
    inputs = load_inputs(SUBMISSION)
    same_id = _response("tests", ["TEST-REQ-005"], inputs)
    same_id["designs"][0]["expected"] = "If the references are the same, the system returns an error"
    assert any("equal source and target" in message for message in validate_task("tests", same_id, ["TEST-REQ-005"], inputs))
    category = _response("tests", ["TEST-REQ-001"], inputs)
    category["designs"][0]["setup"] = "Infer the type based on file extension"
    assert any("explicit selected" in message for message in validate_task("tests", category, ["TEST-REQ-001"], inputs))


def test_requirement_test_gate_preserves_nullable_evidence() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-014"], inputs)
    payload["designs"][0]["expected"] = "Omitted rationale or notes cause rejection"
    assert any("nullable" in message for message in validate_task("tests", payload, ["TEST-REQ-014"], inputs))


def test_nullable_subtype_gate_distinguishes_type_input_from_field_enum() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-021"], inputs)
    design = payload["designs"][0]
    design["design_rule"] = "Create a DOCUMENT ArtifactType with a nullable free-form fileFormat string"
    assert not validate_task("tests", payload, ["TEST-REQ-021"], inputs)
    design["design_rule"] += "; an empty string is stored as NULL"
    assert any("empty-string normalization" in message for message in validate_task("tests", payload, ["TEST-REQ-021"], inputs))


def test_timestamp_gate_accepts_explicit_no_default_outcome() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-024"], inputs)
    payload["designs"][0]["expected"] = "An error rejects invalid components; no timestamp is stored and no default values are substituted"
    assert not validate_task("tests", payload, ["TEST-REQ-024"], inputs)
    payload["designs"][0]["expected"] = "Invalid components are rejected or stored with default values"
    assert any("without default substitution" in message for message in validate_task("tests", payload, ["TEST-REQ-024"], inputs))


def test_rule_id_gate_excludes_rejected_prefix_alternative() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-041"], inputs)
    design = payload["designs"][0]
    design["design_rule"] = "rule_id is unique. Alternative: could require a uml: prefix, but it is not adopted."
    design["expected"] = "First two successful calls return distinct server-generated UUIDv4 rule IDs and their junction associations persist in rule_allowed_link_kind_junction and trace_rule_artifacttype_junction with traceability_rule; a generated duplicate collision creates no additional rows"
    assert not validate_task("tests", payload, ["TEST-REQ-041"], inputs)
    design["expected"] = "A duplicate is rejected; every rule_id must start with uml:"
    assert any("prefix" in message for message in validate_task("tests", payload, ["TEST-REQ-041"], inputs))


def test_table_gate_rejects_auth_creator_and_wrong_rule_id_type() -> None:
    inputs = load_inputs(SUBMISSION)
    version = _response("tables", ["TB-artifact-version"], inputs)
    version["designs"][0]["transactions"] = ["Set created_by_stakeholder_id from the authenticated user"]
    assert any("authenticated creator" in message for message in validate_task("tables", version, ["TB-artifact-version"], inputs))
    rule = _response("tables", ["TB-traceability-rule"], inputs)
    rule["designs"][0]["keys"] = ["rule_id INTEGER PRIMARY KEY"]
    assert any("VARCHAR(64)" in message for message in validate_task("tables", rule, ["TB-traceability-rule"], inputs))


def test_rule_definition_gate_rejects_missing_optional_description_error() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("use_case", ["UC-define-traceability-rules"], inputs)
    payload["designs"][0]["errors"].append({"condition": "description not provided", "response": "Return 400 because description is required"})
    assert any("omitted nullable description" in message for message in validate_task("use_case", payload, ["UC-define-traceability-rules"], inputs))


def test_use_case_gate_rejects_optional_field_and_junction_contradictions() -> None:
    inputs = load_inputs(SUBMISSION)
    evidence = _response("use_case", ["UC-add-trace-evidence"], inputs)
    evidence["designs"][0]["errors"].append({"condition": "notes are null", "response": "Reject request"})
    assert any("nullable rationale or notes" in message for message in validate_task("use_case", evidence, ["UC-add-trace-evidence"], inputs))
    links = _response("use_case", ["UC-manage-traceability-links"], inputs)
    links["designs"][0]["service"]["request_fields"].remove("traceStatus")
    assert any("optional traceStatus" in message for message in validate_task("use_case", links, ["UC-manage-traceability-links"], inputs))
    association = _response("use_case", ["UC-associate-stakeholders"], inputs)
    association["designs"][0]["main_flow"].append("Check existing traceability links in req_stakeholder_junction between requirement and stakeholder")
    assert any("junction rows are associations" in message for message in validate_task("use_case", association, ["UC-associate-stakeholders"], inputs))
    normalized = _normalize_task("use_case", association, inputs)
    assert not validate_task("use_case", normalized, ["UC-associate-stakeholders"], inputs)
    assert normalized["normalizations"][0]["change"] == "use association terminology for req_stakeholder_junction rows"
    validation = _response("use_case", ["UC-validate-trace-links"], inputs)
    validation["designs"][0]["main_flow"].append("Read the kind from the trace_link record")
    assert any("traceability_link table" in message for message in validate_task("use_case", validation, ["UC-validate-trace-links"], inputs))
    corrected = _normalize_task("use_case", validation, inputs)
    assert not validate_task("use_case", corrected, ["UC-validate-trace-links"], inputs)


def test_test_gate_rejects_invented_link_and_stakeholder_relations() -> None:
    inputs = load_inputs(SUBMISSION)
    forbidden = _response("tests", ["TEST-REQ-043"], inputs)
    forbidden["designs"][0]["setup"] = "Store rule_id on traceability_link"
    assert any("rule_id on a link" in message for message in validate_task("tests", forbidden, ["TEST-REQ-043"], inputs))
    association = _response("tests", ["TEST-REQ-045"], inputs)
    association["designs"][0]["action"] = "Create traceability_link between a requirement and stakeholder"
    assert any("req_stakeholder_junction" in message for message in validate_task("tests", association, ["TEST-REQ-045"], inputs))


def test_rule_validation_gate_rejects_wrong_workflow_and_status_column() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-043"], inputs)
    payload["designs"][0]["setup"] = "Create rule1 using Manage Traceability Links; create a link with kind VALID"
    payload["designs"][0]["expected"] = "Forbidden kind returns false and traceability_link.status is BROKEN; allowed kind returns true and leaves status unchanged"
    failures = validate_task("tests", payload, ["TEST-REQ-043"], inputs)
    assert any("Define Traceability Rules" in message for message in failures)
    assert any("traceability_link.trace_status_id" in message for message in failures)
    assert any("TraceLinkKind from TraceStatus" in message for message in failures)


def test_rule_validation_gate_distinguishes_negation_and_exact_junction() -> None:
    inputs = load_inputs(SUBMISSION)
    payload = _response("tests", ["TEST-REQ-043"], inputs)
    payload["designs"][0]["design_rule"] = "No rule_id is stored on the traceability_link; do not reject the existing link"
    assert not validate_task("tests", payload, ["TEST-REQ-043"], inputs)


    payload["designs"][0]["setup"] = payload["designs"][0]["setup"].replace("rule_allowed_link_kind_junction", "trace_rule_allowed_link_kind_junction")
    failures = validate_task("tests", payload, ["TEST-REQ-043"], inputs)
    assert any("supplied junction" in message for message in failures)
    assert any("supplied traceability_rule" in message for message in failures)
    payload["designs"][0]["setup"] = "Define Traceability Rules inserts rule_allowed_link_kind_junction(rule_id, link_kind 'SATISFIES'); Manage Traceability Links creates a link without ruleId"
    failures = validate_task("tests", payload, ["TEST-REQ-043"], inputs)
    assert any("link_kind_id" in message for message in failures)
    payload["designs"][0]["setup"] = "Define Traceability Rules inserts rule_allowed_link_kind_junction(rule_id, link_kind_id 'SATISFIES'); Manage Traceability Links creates a link with traceability_link_id"
    failures = validate_task("tests", payload, ["TEST-REQ-043"], inputs)
    assert any("integer link_kind_id" in message for message in failures)
    assert any("link_id and link_kind_id" in message for message in failures)
    payload["designs"][0]["setup"] = "Define Traceability Rules inserts rule_allowed_link_kind_junction; Manage Traceability Links creates a traceability_link with link_id = 'link1' and trace_status_id = NULL"
    failures = validate_task("tests", payload, ["TEST-REQ-043"], inputs)
    assert any("NULL trace_status_id" in message for message in failures)
    assert any("server-generated linkId" in message for message in failures)
    payload = _response("tests", ["TEST-REQ-043"], inputs)
    payload["designs"][0]["setup"] += "; create a link with traceability_rule_id rule1"
    assert any("traceability_rule_id" in message for message in validate_task("tests", payload, ["TEST-REQ-043"], inputs))
    payload = _response("tests", ["TEST-REQ-043"], inputs)
    payload["designs"][0]["expected"] = "The traceability_link retains its trace_status_id, with VALID and true for allowed, BROKEN and false for forbidden"
    assert not validate_task("tests", payload, ["TEST-REQ-043"], inputs)


def test_test_gate_rejects_caller_supplied_generated_ids() -> None:
    inputs = load_inputs(SUBMISSION)
    version = _response("tests", ["TEST-REQ-009"], inputs)
    version["designs"][0]["action"] = "Add a version, providing versionId and StructuredTimestamp"
    assert any("server-generated versionId" in message for message in validate_task("tests", version, ["TEST-REQ-009"], inputs))
    rule = _response("tests", ["TEST-REQ-041"], inputs)
    rule["designs"][0]["setup"] = "Initialize traceability_rules, then create rule_id = 'rule123'"
    assert any("server-generated rule_id" in message for message in validate_task("tests", rule, ["TEST-REQ-041"], inputs))
    rule = _response("tests", ["TEST-REQ-041"], inputs)
    rule["designs"][0]["expected"] = "First rule succeeds; injected duplicate fails; no rule_id in public API response"
    assert any("return two distinct IDs" in message for message in validate_task("tests", rule, ["TEST-REQ-041"], inputs))
    rule = _response("tests", ["TEST-REQ-041"], inputs)
    rule["designs"][0]["action"] = "Call Define Traceability Rules with inputs: description, kind, artifact_type, where kind is VALID"
    rule["designs"][0]["expected"] += "; generated UUIDv4 has length 64 characters"
    failures = validate_task("tests", rule, ["TEST-REQ-041"], inputs)
    assert any("permitted_link_kinds" in message for message in failures)
    assert any("not 64 characters" in message for message in failures)


def test_runner_emits_formal_bundle_only_after_all_design_tasks_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inputs = load_inputs(SUBMISSION)
    tasks = iter(_tasks(inputs))
    monkeypatch.setattr("traceability_crew.design.runner.create_design_agent", lambda: object())

    def fake_run(_agent: object, _prompt: str) -> str:
        import json
        _, kind, ids, _ = next(tasks)
        payload = _response(kind, ids, inputs)
        return json.dumps(payload)

    monkeypatch.setattr("traceability_crew.design.runner.run_design_task", fake_run)
    output = tmp_path / "design"
    hashes_before = inputs["input_files"]
    report = run(SUBMISSION, output)
    assert report["status"] == "PASS"
    assert (output / "design_handoff.json").is_file()
    assert (output / "architecture.dot").is_file()
    assert (output / "DESIGN.md").is_file()
    assert not (output / "failure_report.json").exists()
    assert load_inputs(SUBMISSION)["input_files"] == hashes_before


def test_final_gate_requires_every_requirement_test() -> None:
    inputs = load_inputs(SUBMISSION)
    package = {"input_set_sha256": inputs["input_set_sha256"], "architecture": {"components": [{"id": "x"}]},
               "use_cases": [{"id": u["design_input_id"]} for u in inputs["use_cases"]],
               "classes": [{"id": c["design_input_id"]} for c in inputs["classes"]],
               "tables": [{"id": t["design_input_id"]} for t in inputs["tables"]], "tests": []}
    report = validate_package(package, inputs)
    assert report["status"] == "FAIL"
    assert "tests:" in " ".join(report["errors"])
