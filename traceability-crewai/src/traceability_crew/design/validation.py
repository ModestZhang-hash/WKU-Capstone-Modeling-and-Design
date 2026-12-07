"""Deterministic gates for the Design Agent handoff."""

from __future__ import annotations

import re


PLACEHOLDER = re.compile(r"\b(?:TBD|TODO|FIXME|N/A|lorem ipsum)\b", re.I)
LANGUAGE_SPECIFIC = re.compile(r"\b(?:IllegalArgumentException|NullPointerException|RuntimeException|ValueError|KeyError|SQLException)\b")


def _filled(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not PLACEHOLDER.search(value)


def validate_task(kind: str, payload: dict, expected_ids: list[str], inputs: dict) -> list[str]:
    errors: list[str] = []
    req_ids = {r["requirement_id"] for r in inputs["requirements"]}
    source_ids = req_ids | {u["design_input_id"] for u in inputs["use_cases"]} | {c["design_input_id"] for c in inputs["classes"]} | {t["design_input_id"] for t in inputs["tables"]} | {inputs["guidance"]["id"]}
    if kind == "architecture":
        components = payload.get("components")
        if not isinstance(components, list) or not components:
            return ["architecture.components must be nonempty"]
        ids = {c.get("id") for c in components if isinstance(c, dict)}
        layers = {c.get("layer") for c in components if isinstance(c, dict)}
        if not {"presentation", "application", "domain", "persistence"} <= layers:
            errors.append("architecture must cover presentation, application, domain, persistence layers")
        for component in components:
            if not isinstance(component, dict) or not all(_filled(component.get(k)) for k in ("id", "name", "responsibility")):
                errors.append("component needs id, name, responsibility")
            elif not set(component.get("source_ids", [])) <= source_ids:
                errors.append(f"component {component['id']} has unknown source ID")
        for connection in payload.get("connections", []):
            if connection.get("from") not in ids or connection.get("to") not in ids or not _filled(connection.get("purpose")):
                errors.append("connection has unresolved component or missing purpose")
        if not payload.get("decisions"):
            errors.append("architecture needs recorded decisions")
        for decision in payload.get("decisions", []):
            if not isinstance(decision, dict) or decision.get("basis") not in {"derived", "inferred"} or not all(_filled(decision.get(k)) for k in ("id", "choice", "rationale", "alternative")) or not set(decision.get("source_ids", [])) <= source_ids:
                errors.append("architecture has incomplete decision provenance")
        policy = payload.get("creation_metadata_policy")
        if not isinstance(policy, dict) or not all(_filled(policy.get(k)) for k in ("location_uri", "creator_id", "version_timestamp")):
            errors.append("architecture must specify creation metadata sourcing")
        return errors
    designs = payload.get("designs")
    if not isinstance(designs, list):
        return ["designs must be a list"]
    found = [d.get("id") for d in designs if isinstance(d, dict)]
    if sorted(found) != sorted(expected_ids):
        errors.append(f"expected exactly {expected_ids}; received {found}")
    by_id = {d.get("id"): d for d in designs if isinstance(d, dict)}
    for design_id in expected_ids:
        design = by_id.get(design_id)
        if not design:
            continue
        if kind == "use_case":
            for field in ("summary",):
                if not _filled(design.get(field)):
                    errors.append(f"{design_id}.{field} is empty")
            for field in ("preconditions", "inputs", "outputs", "main_flow", "alternate_flows", "errors", "state_changes", "source_ids", "decisions"):
                if not isinstance(design.get(field), list):
                    errors.append(f"{design_id}.{field} must be a list")
            if not design.get("main_flow"):
                errors.append(f"{design_id} has no normal flow")
            if not design.get("errors"):
                errors.append(f"{design_id} has no error flow")
            for error in design.get("errors", []):
                if not isinstance(error, dict) or not _filled(error.get("condition")) or not _filled(error.get("response")):
                    errors.append(f"{design_id} has an incomplete error condition/response")
            executable_parts = [str(step) for step in design.get("main_flow", [])]
            executable_parts.extend(str(step) for alt in design.get("alternate_flows", []) if isinstance(alt, dict) for step in alt.get("steps", []))
            executable_parts.extend(str(step) for step in design.get("state_changes", []))
            executable_parts.extend(str(err.get("response", "")) for err in design.get("errors", []) if isinstance(err, dict))
            executable_text = " ".join(executable_parts).lower()
            known_tables = {table["name"] for table in inputs["tables"]}
            for table_name in re.findall(r"\b([a-z][a-z0-9]*_[a-z0-9_]+) table\b", executable_text):
                if table_name not in known_tables:
                    errors.append(f"{design_id} references unknown table {table_name}")
            if re.search(r"\b(may|might|could (?:be|use|choose|also)|prompt|if available|if requested|based on (?:system )?configuration|or (?:default|prompt|omit|handle))\b", executable_text):
                errors.append(f"{design_id} executable contract has unresolved behavior")
            security_text = " ".join(str(x) for x in design.get("preconditions", [])) + " " + " ".join(
                str(error) for error in design.get("errors", [])) + " " + " ".join(
                str(decision.get("choice", "")) for decision in design.get("decisions", []) if isinstance(decision, dict))
            if re.search(r"\b(authenticat\w*|authoriz\w*|permission\w*|403 forbidden)\b", security_text, re.I):
                errors.append(f"{design_id} adds access control without an upstream identity model")
            for field in ("service", "ui"):
                if not isinstance(design.get(field), dict):
                    errors.append(f"{design_id}.{field} missing")
            service = design.get("service", {})
            if isinstance(service, dict) and not all(_filled(service.get(k)) for k in ("operation", "method", "path")):
                errors.append(f"{design_id}.service contract incomplete")
            expected_req_ids = set(next(u["requirement_ids"] for u in inputs["use_cases"] if u["design_input_id"] == design_id))
            actual_sources = set(design.get("source_ids", [])) if isinstance(design.get("source_ids"), list) else set()
            if not expected_req_ids <= actual_sources or not actual_sources <= req_ids | {design_id}:
                errors.append(f"{design_id} missing mapped requirements or has unknown source ID")
            if design_id == "UC-associate-stakeholders":
                if any("performing_stakeholder" in str(field.get("name", "")).lower() for field in design.get("inputs", []) if isinstance(field, dict)):
                    errors.append("Stakeholder association has an unused performer ID input")
                if "traceability_link" in executable_text or "trace_evidence" in executable_text:
                    errors.append("Stakeholder association must not write trace links or evidence")
                if "disassociat" in executable_text:
                    errors.append("Stakeholder association must not invent a disassociation operation")
                if re.search(r"traceability links? between|existing traceability links?", executable_text, re.I):
                    errors.append("Stakeholder junction rows are associations, not traceability links")
            if design_id == "UC-manage-traceability-links":
                request_fields = service.get("request_fields", []) if isinstance(service, dict) else []
                request_names = {str(field.get("name", "")) if isinstance(field, dict) else str(field) for field in request_fields}
                if "traceStatus" not in request_names:
                    errors.append("Manage Traceability Links service must expose optional traceStatus request field")
            if design_id == "UC-define-traceability-rules":
                description_inputs = [field for field in design.get("inputs", []) if isinstance(field, dict) and str(field.get("name", "")).replace("_", "").lower() in {"description", "ruledescription"}]
                if not description_inputs or any(field.get("required") is not False for field in description_inputs):
                    errors.append("Rule description input must be optional")
                rule_error_text = " ".join(str(error.get("condition", "")) + " " + str(error.get("response", "")) for error in design.get("errors", []) if isinstance(error, dict))
                rule_error_text += " " + " ".join(str(error) for error in (service.get("errors", []) if isinstance(service, dict) else []))
                if re.search(r"description.{0,60}(?:not provided|missing|omitted)|(?:not provided|missing|omitted).{0,60}description|description is required", rule_error_text, re.I):
                    errors.append("Rule definition must not reject an omitted nullable description")
                if "rule_description" not in executable_text or "null" not in executable_text:
                    errors.append("Rule definition must persist omitted rule_description as NULL")
                rule_generation = " ".join(str(step) for step in design.get("main_flow", [])) + " " + " ".join(str(decision.get("choice", "")) for decision in design.get("decisions", []) if isinstance(decision, dict))
                if re.search(r"\bhash\b|hashing|hash function|derive.{0,35}description|based on (?:the )?description|such as", rule_generation, re.I) or not re.search(r"uuid\s*v?4|uuidv4", rule_generation, re.I):
                    errors.append("Rule definition must generate an independent UUIDv4 rule_id")
                if not re.search(r"collision|uniqueness|unique", rule_generation, re.I):
                    errors.append("Rule definition must handle rule_id uniqueness")
            if design_id == "UC-categorize-artifact":
                main_text = " ".join(str(step) for step in design.get("main_flow", [])).lower()
                error_text = " ".join(str(err) for err in design.get("errors", [])).lower()
                create_fields = {"artifactId", "name", "versionId", "type", "locationUri", "createdByStakeholderId"}
                if str(service.get("operation", "")).lower() != "createartifact" or service.get("method") != "POST" or service.get("path") != "/artifacts/create" or set(service.get("request_fields") or []) != create_fields:
                    errors.append("Categorization must reuse the exact Create Artifact service contract")
                if {field.get("name") for field in design.get("inputs", []) if isinstance(field, dict)} != create_fields or any(not field.get("required") for field in design.get("inputs", []) if isinstance(field, dict)):
                    errors.append("Categorization input fields must match the six required Create Artifact inputs")
                if not {"artifactId", "versionId"} <= set(service.get("response_fields") or []) or not {"artifactId", "versionId"} <= {field.get("name") for field in design.get("outputs", []) if isinstance(field, dict)}:
                    errors.append("Categorization must return artifactId and versionId from createArtifact")
                selected_types = set(next(c["literals"] for c in inputs["classes"] if c["name"] == "ArtifactType"))
                if set(design.get("category_options") or []) != selected_types:
                    errors.append("Categorization must offer all eight ArtifactType literals")
                if not re.search(r"call|invoke|delegate", main_text) or "createartifact" not in re.sub(r"\s+", "", main_text) or "type" not in main_text:
                    errors.append("Categorization must select a type and delegate to createArtifact")
                if "subtype" not in main_text or "initial version" not in main_text or "timestamp" not in main_text:
                    errors.append("Categorization must state that delegated creation persists subtype and initial version")
                if re.search(r"type \(the mapped artifact_type_id\)|pass.{0,60}artifact_type_id|generat.{0,40}artifactid if not provided", main_text):
                    errors.append("Categorization must pass an explicit ArtifactType literal and artifactId to createArtifact")
                if re.search(r"(?:update|change|reclassify|modify).{0,90}(?:artifact_type_id|existing artifact|artifact.?s? (?:type|category))", executable_text):
                    errors.append("Categorization must not mutate the type of an existing artifact")
                if "reclass" not in error_text or not re.search(r"reject|error|conflict|not allowed", error_text):
                    errors.append("Categorization must reject reclassification of an existing artifact")
                if re.search(r"(?:same|duplicate|unique).{0,100}(?:name|location.?uri)|(?:name|location.?uri).{0,100}(?:same|duplicate|unique|already exists)", executable_text + " " + error_text):
                    errors.append("Categorization must not invent uniqueness of artifact name or location URI")
                if "default value or null" in executable_text:
                    errors.append("Categorization must choose a concrete optional-field policy")
                error_literals = set(re.findall(r"\b[A-Z][A-Z0-9_]{4,}\b", error_text)) & selected_types
                if error_literals and error_literals != selected_types:
                    errors.append("Categorization error choices must not omit ArtifactType literals")
            if design_id == "UC-add-trace-evidence" and ("default stakeholder" in executable_text or "default timestamp" in executable_text):
                errors.append("Trace evidence must not use a default creator or timestamp")
            if design_id == "UC-add-trace-evidence":
                alternate_text = " ".join(str(alt) for alt in design.get("alternate_flows", [])).lower()
                if re.search(r"infer|session|context|configur|default", alternate_text):
                    errors.append("Trace evidence must not infer creator in an alternate flow")
                input_names = {str(field.get("name", "")).replace("_", "").lower() for field in design.get("inputs", []) if isinstance(field, dict)}
                if "createdbystakeholderid" not in input_names:
                    errors.append("Trace evidence must take explicit creator ID input")
                if "structured_timestamp" not in executable_text or "stakeholder" not in executable_text:
                    errors.append("Trace evidence must create timestamp and validate creator")
                optional_fields = {str(field.get("name", "")).replace("_", "").lower(): field.get("required") for field in design.get("inputs", []) if isinstance(field, dict)}
                if optional_fields.get("rationale") is not False or optional_fields.get("notes") is not False:
                    errors.append("Trace evidence rationale and notes inputs must be optional")
                evidence_errors = " ".join(str(error.get("condition", "")) + " " + str(error.get("response", "")) for error in design.get("errors", []) if isinstance(error, dict))
                if re.search(r"\b(?:rationale|notes)\b.{0,35}\b(?:empty|null|missing|omitted)\b|\b(?:empty|null|missing|omitted)\b.{0,35}\b(?:rationale|notes)\b", evidence_errors, re.I):
                    errors.append("Trace evidence must not reject omitted nullable rationale or notes")
                if not re.search(r"\bnull\b", executable_text) or not all(name in executable_text for name in ("rationale", "notes")):
                    errors.append("Trace evidence must store omitted rationale and notes as NULL")
            if design_id == "UC-validate-trace-links" and ("default rule" in executable_text or "predefined rule" in executable_text):
                errors.append("Link validation must not use an unspecified fallback rule")
            if design_id == "UC-validate-trace-links":
                if re.search(r"\btrace_link record\b", executable_text, re.I):
                    errors.append("Link validation must read the supplied traceability_link table")
                if "multiple rules" in executable_text:
                    errors.append("Link validation has explicit ruleId and must not select among multiple rules")
                method_steps = [str(step).lower() for step in design.get("main_flow", []) if "islinkvalid" in str(step).lower()]
                if not method_steps or not any("source" in step and "target" in step for step in method_steps):
                    errors.append("Link validation must call isLinkValid(source:Artifact, target:Artifact)")
                main_text = " ".join(str(step) for step in design.get("main_flow", [])).lower()
                if not ("candidate" in main_text and "kind" in main_text and re.search(r"bind|bound|construct", main_text)):
                    errors.append("Link validation must bind candidate link kind to a request-scoped rule before isLinkValid")
                if "valid" not in executable_text or "broken" not in executable_text:
                    errors.append("Link validation must map Boolean outcome to VALID/BROKEN")
            if design_id == "UC-manage-artifact-versions" and "default change_comment" in executable_text:
                errors.append("Artifact version comment default is unspecified")
            if design_id == "UC-manage-artifact-versions":
                input_names = {str(field.get("name", "")).replace("_", "").lower() for field in design.get("inputs", []) if isinstance(field, dict)}
                if "createdbystakeholderid" not in input_names:
                    errors.append("Artifact version creation must take explicit creator ID input")
                if not re.search(r"(?:insert|create).{0,80}structured_timestamp", executable_text):
                    errors.append("Artifact version creation must insert a structured_timestamp record")
                main_text = " ".join(str(step) for step in design.get("main_flow", [])).lower()
                if "uuid" not in main_text or "sequence" in main_text or "e.g." in main_text:
                    errors.append("Artifact version creation must choose UUID v4, not multiple ID strategies")
                if "null" not in main_text:
                    errors.append("Artifact version creation must store NULL for omitted change_comment")
            if design_id == "UC-create-artifact":
                request_fields = " ".join(service.get("request_fields", [])) if isinstance(service, dict) else ""
                normalized_fields = re.sub(r"[^a-z]", "", request_fields.lower())
                if "locationuri" not in normalized_fields or "createdbystakeholderid" not in normalized_fields:
                    errors.append("Create Artifact request must supply locationUri and createdByStakeholderId")
                steps = design.get("main_flow", [])
                if not all(isinstance(step, str) for step in steps):
                    errors.append("Create Artifact main_flow steps must be strings")
                    flow = ""
                else:
                    flow = " ".join(steps).lower()
                decisions_text = " ".join(str(d.get("choice", "")) for d in design.get("decisions", []) if isinstance(d, dict)).lower()
                if not all(word in flow for word in ("timestamp", "version")) or not ("atomic" in flow or "atomic" in decisions_text or "transaction" in flow):
                    errors.append("Create Artifact must generate timestamp and atomically create artifact plus version")
                if "traceability link" in flow or "trace link" in flow:
                    errors.append("Create Artifact must not invent automatic trace link creation")
                executable = " ".join(
                    [str(step) for alternate in design.get("alternate_flows", []) if isinstance(alternate, dict)
                     for step in alternate.get("steps", [])]
                    + [str(step) for step in design.get("state_changes", [])]
                ).lower()
                if re.search(r"\b(may|might|could|prompt|if necessary|as needed|or handle|if provided|default values or null|default or null)\b", flow + " " + executable):
                    errors.append("Create Artifact executable flows contain unresolved optional behavior")
                if "update the status" in executable or "created with status" in executable:
                    errors.append("Create Artifact invents an artifact status")
                expected_mapping = {
                    "REQUIREMENT_SPEC": "artifact_requirement", "ARCHITECTURE_MODEL": "artifact_model",
                    "SOURCE_CODE": "artifact_code", "TEST_CASE": "artifact_test",
                    "HARDWARE_SPEC": "artifact_hardware", "DOCUMENT": "artifact_document",
                    "SIMULATION_OUTPUT": None, "INTERFACE_DEFINITION": None,
                }
                actual_mapping = {entry.get("type"): entry.get("table") for entry in design.get("subtype_mapping", []) if isinstance(entry, dict)}
                if actual_mapping != expected_mapping:
                    errors.append("Create Artifact subtype mapping must match the six source tables and two base-only types")
                if "base artifact name" not in str(design.get("hardware_name_source", "")).lower():
                    errors.append("Create Artifact must specify hardware_name_source as base artifact name")
                for decision in design.get("decisions", []):
                    if not isinstance(decision, dict):
                        continue
                    choice = str(decision.get("choice", "")).lower()
                    rationale = str(decision.get("rationale", "")).lower()
                    if ("locationuri" in choice or "createdbystakeholderid" in choice) and "instructor guidance" in rationale:
                        errors.append("Create Artifact must not attribute additional URI/creator inputs to instructor guidance")
                    if ("locationuri" in choice or "createdbystakeholderid" in choice) and decision.get("basis") != "inferred":
                        errors.append("Create Artifact explicit URI/creator input choice must be marked inferred")
                enum_class = next(c for c in inputs["classes"] if c["name"] == "ArtifactType")
                allowed_types = set(enum_class["literals"])
                for alternate in design.get("alternate_flows", []):
                    if not isinstance(alternate, dict) or "type" not in str(alternate.get("condition", "")).lower():
                        continue
                    literals = re.findall(r"['\"]([A-Z][A-Z0-9_]+)['\"]", str(alternate["condition"]))
                    if any(value not in allowed_types for value in literals):
                        errors.append(f"Create Artifact alternate flow uses invalid ArtifactType literal: {literals}")
                def insert_position(term: str) -> int:
                    return next((index for index, step in enumerate(steps) if isinstance(step, str)
                                 and term in step.lower() and re.search(r"\b(insert|create|persist|write)\b", step.lower())), -1)
                base_at = insert_position("artifact table")
                subtype_at = insert_position("subtype")
                timestamp_at = insert_position("structured_timestamp")
                version_at = insert_position("artifact_version")
                if base_at < 0 or subtype_at < 0 or timestamp_at < 0 or version_at < 0 or not (base_at < subtype_at < timestamp_at < version_at):
                    errors.append("Create Artifact persistence order must be artifact, subtype, structured_timestamp, artifact_version")
        elif kind == "classes":
            if not _filled(design.get("responsibility")) or not isinstance(design.get("methods"), list) or not isinstance(design.get("invariants"), list):
                errors.append(f"{design_id} class contract incomplete")
            source_class = next(c for c in inputs["classes"] if c["design_input_id"] == design_id)
            if source_class["kind"] == "enum":
                source_literals = set(source_class["literals"])
                if set(design.get("enum_literals") or []) != source_literals:
                    errors.append(f"{design_id} enum_literals must exactly preserve every source literal")
                invariant_text = " ".join(str(item) for item in design.get("invariants", []))
                if any(literal not in invariant_text for literal in source_literals):
                    errors.append(f"{design_id} invariant omits a source enum literal")
            method_names = {m.get("name") for m in design.get("methods", []) if isinstance(m, dict)}
            if not {m["name"] for m in source_class.get("operations", [])} <= method_names:
                errors.append(f"{design_id} omitted a declared method")
            if design_id == "CL-artifactfactory":
                dispatch = {entry.get("type"): entry.get("target_class") for entry in design.get("type_dispatch", []) if isinstance(entry, dict)}
                expected_dispatch = {
                    "REQUIREMENT_SPEC": "RequirementArtifact", "ARCHITECTURE_MODEL": "ModelArtifact",
                    "SOURCE_CODE": "CodeArtifact", "TEST_CASE": "TestArtifact",
                    "HARDWARE_SPEC": "HardwareArtifact", "DOCUMENT": "DocumentArtifact",
                    "SIMULATION_OUTPUT": "GenericArtifact", "INTERFACE_DEFINITION": "GenericArtifact",
                }
                if dispatch != expected_dispatch:
                    errors.append("ArtifactFactory must dispatch all eight types to six modeled subclasses plus GenericArtifact")
                support = next((entry for entry in design.get("supporting_classes", []) if isinstance(entry, dict) and entry.get("name") == "GenericArtifact"), None)
                if not support or support.get("extends") != "Artifact" or support.get("basis") != "inferred" or set(support.get("handled_types", [])) != {"SIMULATION_OUTPUT", "INTERFACE_DEFINITION"} or not _filled(support.get("purpose")):
                    errors.append("ArtifactFactory must define an inferred GenericArtifact supporting class")
                if "getDocument" in str(design):
                    errors.append("ArtifactFactory calls an undeclared ArtifactType method")
            if design_id == "CL-traceabilityrule":
                context = design.get("validation_context")
                if not isinstance(context, dict) or not _filled(context.get("candidate_kind_binding")) or not _filled(context.get("lifecycle")) or "request" not in str(context.get("lifecycle", "")).lower():
                    errors.append("TraceabilityRule must define an inferred request-scoped candidate kind binding")
                rule_method = next((method for method in design.get("methods", []) if isinstance(method, dict) and method.get("name") == "isLinkValid"), {})
                logic = " ".join(str(step) for step in rule_method.get("logic", [])).lower()
                if "candidate" not in logic or "permittedlinkkinds" not in logic or "source" not in logic or "target" not in logic:
                    errors.append("isLinkValid must check bound candidate kind and both artifacts")
                if "trace_rule_artifacttype_junction" not in logic or "both" not in logic or "artifacttype" not in logic or not re.search(r"member|contained|present|in the allowed", logic):
                    errors.append("isLinkValid must check both artifact types against the rule-artifact-type junction")
                if re.search(r"(?:determine|derive|infer).{0,30}link kind.{0,45}(?:source|target)|link kind.{0,30}from.{0,20}(?:source|target)", logic):
                    errors.append("isLinkValid cannot infer link kind from source and target Artifacts")
            for method in design.get("methods", []):
                if not isinstance(method, dict) or not _filled(method.get("name")) or not _filled(method.get("returns")) or not isinstance(method.get("parameters"), list) or not isinstance(method.get("logic"), list) or not method.get("logic") or not isinstance(method.get("errors"), list):
                    errors.append(f"{design_id} method lacks a complete signature, logic, or errors contract")
                if LANGUAGE_SPECIFIC.search(str(method)) or "simplified validation" in str(method).lower():
                    errors.append(f"{design_id} method contains implementation-specific or incomplete logic")
            table_for_class = {
                "CL-traceevidence": "trace_evidence", "CL-requirementartifact": "artifact_requirement",
                "CL-modelartifact": "artifact_model", "CL-codeartifact": "artifact_code",
                "CL-testartifact": "artifact_test", "CL-hardwareartifact": "artifact_hardware",
                "CL-documentartifact": "artifact_document", "CL-version": "artifact_version",
                "CL-artifact": "artifact", "CL-stakeholder": "stakeholder",
                "CL-traceabilityrule": "traceability_rule", "CL-traceabilitylink": "traceability_link",
            }.get(design_id)
            if table_for_class:
                table = next(t for t in inputs["tables"] if t["name"] == table_for_class)
                nullable = [col["name"].lower() for col in table["columns"] if "NULLABLE" in col.get("constraints", "").upper()]
                raw_claims = [str(x).lower() for x in design.get("invariants", [])]
                raw_claims.extend(str(error).lower() for method in design.get("methods", []) if isinstance(method, dict)
                                  and str(method.get("name", "")).lower() in {source_class["name"].lower(), "new", "constructor", "init"}
                                  for error in method.get("errors", []))
                claims = [sentence for claim in raw_claims for sentence in re.split(r"(?<=[.!?])\s+|;\s*", claim)]
                for column in nullable:
                    if any(column in claim and re.search(r"must (?:not be null|be non-null)|required|cannot be null", claim) for claim in claims):
                        errors.append(f"{design_id} treats nullable column {column} as required")
        elif kind == "tables":
            if not _filled(design.get("purpose")) or not isinstance(design.get("keys"), list) or not isinstance(design.get("indexes"), list) or not isinstance(design.get("invariants"), list):
                errors.append(f"{design_id} data contract incomplete")
            source_table = next(t for t in inputs["tables"] if t["design_input_id"] == design_id)
            columns = {c["name"] for c in source_table["columns"]}
            key_columns = {c["name"] for c in source_table["columns"] if "PRIMARY KEY" in c.get("constraints", "").upper() or "UNIQUE" in c.get("constraints", "").upper()}
            for index in design.get("indexes", []):
                if not isinstance(index, dict) or not set(index.get("columns", [])) <= columns:
                    errors.append(f"{design_id} index references unknown column")
                elif len(index.get("columns", [])) == 1 and index["columns"][0] in key_columns:
                    errors.append(f"{design_id} proposes a redundant index on a primary/unique key")
            enacted_table_text = " ".join([str(design.get("purpose", ""))] + [str(value) for key in ("keys", "invariants", "transactions") for value in design.get(key, [])] + [str(choice.get("choice", "")) for choice in design.get("decisions", []) if isinstance(choice, dict)]).lower()
            if design_id in {"TB-artifact-version", "TB-trace-evidence"}:
                if re.search(r"authenticat\w*|logged.?in|session", enacted_table_text):
                    errors.append(f"{design_id} invents an authenticated creator source")
                if "created_by_stakeholder_id" not in enacted_table_text or not re.search(r"(?:explicit|supplied|provided|provides|caller|request|input).{0,100}created_by_stakeholder_id|created_by_stakeholder_id.{0,100}(?:explicit|supplied|provided|provides|caller|request|input)", enacted_table_text):
                    errors.append(f"{design_id} must use explicit creator ID input")
            if design_id == "TB-artifact-version":
                version_transaction = " ".join(str(step) for step in design.get("transactions", [])).lower()
                if "structured_timestamp" not in version_transaction or not re.search(r"(?:server|system).{0,55}(?:generat|creat|insert).{0,55}structured_timestamp|(?:generat|creat|insert).{0,55}structured_timestamp.{0,55}(?:server|system)", version_transaction):
                    errors.append("artifact_version must use a server-created structured_timestamp")
                if "change_comment" not in version_transaction or "null" not in version_transaction:
                    errors.append("artifact_version must preserve nullable change_comment")
            if design_id == "TB-traceability-rule":
                if re.search(r"rule_id.{0,30}\b(?:int|integer)\b|\b(?:int|integer)\b.{0,30}rule_id", enacted_table_text):
                    errors.append("traceability_rule.rule_id must remain VARCHAR(64), not integer")
                if "varchar(64)" not in enacted_table_text:
                    errors.append("traceability_rule must preserve rule_id VARCHAR(64)")
                if not re.search(r"rule_description.{0,45}(?:nullable|null)|(?:nullable|null).{0,45}rule_description", enacted_table_text):
                    errors.append("traceability_rule.rule_description must remain nullable")
                if re.search(r"rule_description.{0,55}(?:required|must be provided|should be provided)|description.{0,30}(?:required|must be provided|should be provided)", enacted_table_text):
                    errors.append("traceability_rule must not require optional description")
                if re.search(r"update\s+traceability_rule\s+set\s+rule_id|modify\s+rule_id|change\s+rule_id", enacted_table_text):
                    errors.append("traceability_rule must not mutate a referenced rule_id")
            if design_id == "TB-trace-status":
                claims = [str(design.get("purpose", ""))] + [str(x) for x in design.get("invariants", [])] + [str(x) for x in design.get("transactions", [])]
                claims.extend(str(d.get(k, "")) for d in design.get("decisions", []) if isinstance(d, dict) for k in ("choice", "rationale"))
                if any(re.search(r"\btransition\w*\b", claim, re.I) and not re.search(r"\b(without|not|outside|does not|no)\b", claim, re.I) for claim in claims):
                    errors.append("trace_status lookup table does not define status transition rules")
        elif kind == "tests":
            req_id = design_id.removeprefix("TEST-")
            if design.get("requirement_id") != req_id or req_id not in req_ids:
                errors.append(f"{design_id} requirement link invalid")
            if not all(_filled(design.get(k)) for k in ("design_rule", "scenario", "setup", "action", "expected")):
                errors.append(f"{design_id} test obligation incomplete")
            if design.get("basis") not in {"derived", "inferred"}:
                errors.append(f"{design_id} must use a canonical derived or inferred basis")
            expected_text = str(design.get("expected", ""))
            rule_text = str(design.get("design_rule", ""))
            enacted_test = " ".join(str(design.get(k, "")) for k in ("design_rule", "scenario", "setup", "action", "expected"))
            if req_id in {"REQ-004", "REQ-010", "REQ-045"}:
                association_claim = re.sub(r"\bwithout\s+(?:using|creating|altering)\s+(?:any\s+)?traceability[_ ]links?\b", "", enacted_test, flags=re.I)
                if "req_stakeholder_junction" not in enacted_test or re.search(r"traceability_link|source_req_id|target_stake_id|stakeholder artifacts?", association_claim, re.I):
                    errors.append(f"{design_id} must use req_stakeholder_junction, not a traceability link")
                if req_id in {"REQ-004", "REQ-010"} and not re.search(r"multiple|two|more than one", expected_text, re.I):
                    errors.append(f"{design_id} must verify multiple stakeholder associations")
            if req_id in {"REQ-006", "REQ-007"}:
                if re.search(r"\b(?:inherit|traceTo|invalidType)\b", enacted_test, re.I) or not any(literal in enacted_test for literal in next(c["literals"] for c in inputs["classes"] if c["name"] == "TraceLinkKind")):
                    errors.append(f"{design_id} must use actual TraceLinkKind literals")
                if req_id == "REQ-007":
                    action_text = str(design.get("action", ""))
                    setup_action = str(design.get("setup", "")) + " " + action_text
                    if "isLinkValid" not in action_text or not all(word in action_text.lower() for word in ("source", "target")) or not re.search(r"bind|bound|instantiat\w*.{0,90}candidate", setup_action, re.I):
                        errors.append("TEST-REQ-007 must bind candidate kind and call isLinkValid(source, target)")
                    if re.search(r"isLinkValid\s*\([^)]*,[^)]*,|call\s+isLinkValid.{0,85}(?:with|and)\s+(?:a\s+)?(?:permitted|forbidden|candidate|link)\s+kind", action_text, re.I):
                        errors.append("TEST-REQ-007 must not pass link kind as a third method argument")
            if req_id == "REQ-009" and not ("changecomment" in re.sub(r"[_ ]", "", expected_text.lower()) and "null" in expected_text.lower()) or req_id == "REQ-009" and re.search(r"(?:missing|omitted) changecomment.{0,65}(?:reject|error|not create)", enacted_test, re.I):
                errors.append("TEST-REQ-009 must accept omitted nullable changeComment as NULL")
            if req_id == "REQ-009":
                request_text = str(design.get("setup", "")) + " " + str(design.get("action", ""))
                if re.search(r"(?:provid(?:e|ing)|suppl(?:y|ying)|with)\s+(?:a\s+)?version_?id\b|(?:provid(?:e|ing)|suppl(?:y|ying)|with)\s+(?:a\s+)?structuredtimestamp\b", request_text, re.I):
                    errors.append("TEST-REQ-009 must use server-generated versionId and StructuredTimestamp")
                if not re.search(r"server.{0,35}(?:generat|creat).{0,35}version_?id|version_?id.{0,35}server.{0,35}generat", enacted_test, re.I) or not (re.search(r"\bstructured_?timestamp\b", enacted_test, re.I) and re.search(r"\b(?:insert|creat|generat|set)\w*\b.{0,65}\bstructured_?timestamp\b|\bstructured_?timestamp\b.{0,65}\b(?:insert|creat|generat|set)\w*\b", enacted_test, re.I)):
                    errors.append("TEST-REQ-009 must assert server-generated version ID and structured timestamp")
                if not re.search(r"any existing artifact version|all (?:artifact )?versions|globally unique|entire (?:version )?table", expected_text, re.I) or re.search(r"\bdeterministic process\b", enacted_test, re.I):
                    errors.append("TEST-REQ-009 must assert global version ID uniqueness without changing the UUIDv4 policy")
            if req_id == "REQ-023" and re.search(r"\bcrud\b|\bdelete stakeholder\b", enacted_test, re.I):
                errors.append("TEST-REQ-023 invents stakeholder CRUD beyond the source field requirement")
            if req_id == "REQ-043":
                setup_text = str(design.get("setup", ""))
                action_text = str(design.get("action", ""))
                if not re.search(r"\brule_allowed_link_kind_junction\b", setup_text, re.I) or not all(word in expected_text.lower() for word in ("broken", "false")):
                    errors.append("TEST-REQ-043 must verify forbidden kind yields BROKEN and false via the supplied junction")
                rule_on_link = re.finditer(r"(?:traceability[_ ]link|trace link)\s+(?:with|has|stores|contains|including)\s+(?:a\s+)?rule_?id\b|\b(?:store|stores|stored|persist|persists|persisted)\s+rule_?id\s+(?:on|in)\s+(?:the\s+)?(?:traceability[_ ]link|trace link)|\brule_?id\s+(?:is\s+)?(?:stored|persisted)\s+(?:on|in)\s+(?:the\s+)?(?:traceability[_ ]link|trace link)", enacted_test, re.I)
                if any(not re.search(r"\b(?:no|not|never|without)\s*$", enacted_test[max(0, claim.start() - 18):claim.start()], re.I) for claim in rule_on_link):
                    errors.append("TEST-REQ-043 must not invent rule_id on a link or reject the existing link")
                if re.search(r"\btraceability_rule_id\b", setup_text + " " + action_text, re.I):
                    errors.append("TEST-REQ-043 must not invent traceability_rule_id on a link")
                if re.search(r"\btrace_rule_allowed_link_kind_junction\b|\btrace_rule\b", enacted_test, re.I):
                    errors.append("TEST-REQ-043 must use the supplied traceability_rule and rule_allowed_link_kind_junction tables")
                if re.search(r"\blink_kind\s*(?:=|:|['\"])", setup_text, re.I) or re.search(r"\brule_allowed_link_kind_junction\b.{0,80}\blink_kind\b(?!_id)", setup_text, re.I):
                    errors.append("TEST-REQ-043 must use rule_allowed_link_kind_junction.link_kind_id, not a link_kind column")
                if re.search(r"\btraceability_link_id\b|(?:traceability[_ ]link|\blink\b)\s+(?:has|with|stores|contains)\s+trace_link_kind\b", setup_text + " " + action_text + " " + rule_text, re.I):
                    errors.append("TEST-REQ-043 must use traceability_link.link_id and link_kind_id, not invented link field names")
                if re.search(r"\blink_kind_id\s*(?:=|:)?\s*['\"](?:SATISFIES|CONFLICTS_WITH)['\"]", setup_text, re.I):
                    errors.append("TEST-REQ-043 must resolve TraceLinkKind literals to integer link_kind_id foreign keys")
                if re.search(r"\btrace_status_id\s*(?:=|=>|:)?\s*NULL\b|\bno\s+trace_status_id\s+initially\b", setup_text, re.I):
                    errors.append("TEST-REQ-043 must not create a link with NULL trace_status_id")
                if re.search(r"\brule_id\s*(?:=|=>|:)\s*\d+\b|\b(?:link_kind_id|trace_status_id)\s*(?:=|=>|:)\s*\d+\b", setup_text + " " + action_text + " " + expected_text, re.I):
                    errors.append("TEST-REQ-043 must not assume numeric IDs for rules or lookup rows")
                if re.search(r"\bcreat(?:e|es)\b.{0,90}\b(?:traceability[_ ]link|trace link)\b.{0,65}\blink_id\s*(?:=|=>|:)", setup_text, re.I):
                    errors.append("TEST-REQ-043 must capture server-generated linkId rather than supply link_id")
                if not re.search(r"define traceability rules|definetraceabilityrule", setup_text, re.I) or re.search(r"(?:create|define).{0,45}\brule\b.{0,55}(?:using|via)\s+(?:the\s+)?manage traceability links", setup_text, re.I):
                    errors.append("TEST-REQ-043 must create the rule through Define Traceability Rules")
                if not re.search(r"manage traceability links|managetraceabilitylink", setup_text, re.I) or not re.search(r"validate trace links|validatetracelink", action_text, re.I) or not re.search(r"\blinkId\b|\blink_id\b|\bID\s+of\s+(?:the\s+)?(?:[A-Z_]+\s+)?link\b", action_text, re.I) or not re.search(r"\bruleId\b|\brule_id\b", action_text, re.I) or re.search(r"\bif available\b|\boptionally\b|\bif tested\b", enacted_test, re.I):
                    errors.append("TEST-REQ-043 must validate an existing link with separate ruleId")
                has_link_status_column = re.search(r"\btrace_status_id\b", expected_text, re.I)
                if not has_link_status_column or not all(re.search(r"\b" + term + r"\b", expected_text, re.I) for term in ("VALID", "BROKEN", "true", "false")) or re.search(r"\b(?:keep|leave|remain)\b.{0,30}\bstatus\b.{0,20}\b(?:unchanged|valid)\b", expected_text, re.I):
                    errors.append("TEST-REQ-043 must assert VALID/true and BROKEN/false in traceability_link.trace_status_id")
                if re.search(r"traceability_link\.status\b", enacted_test, re.I) or re.search(r"\b(?:link\s+)?kinds?\s*(?:are|is|=|:)?\s*['\"]?(?:VALID|BROKEN|OBSOLETE|PROPOSED)\b", setup_text + " " + action_text, re.I):
                    errors.append("TEST-REQ-043 must distinguish TraceLinkKind from TraceStatus and use the existing status column")
            if req_id == "REQ-041":
                request_text = str(design.get("setup", "")) + " " + str(design.get("action", ""))
                if re.search(r"\btraceability_rules\b", enacted_test, re.I) or re.search(r"\b(?:creat(?:e|ing)|suppl(?:y|ying)|provid(?:e|ing)).{0,65}\brule_id\s*(?:=|:)\s*['\"]", request_text, re.I):
                    errors.append("TEST-REQ-041 must use traceability_rule and server-generated rule_id")
                if not re.search(r"define traceability rules|definetraceabilityrule", enacted_test, re.I) or not re.search(r"distinct|different|unique", expected_text, re.I) or not re.search(r"server.{0,40}generat|uuidv?4", enacted_test, re.I):
                    errors.append("TEST-REQ-041 must verify distinct server-generated rule IDs through Define Traceability Rules")
                two_returned = re.search(r"(?:two|2|first two).{0,45}(?:success|distinct|different)|(?:success|distinct|different).{0,45}(?:two|2)", expected_text, re.I) or (re.search(r"\bfirst call\b", expected_text, re.I) and re.search(r"\bsecond call\b.{0,55}\bdistinct\b", expected_text, re.I))
                if not two_returned or re.search(r"\bdoes not expose rule_id\b|\bno rule_id in (?:the )?(?:public )?(?:api|response)\b", expected_text, re.I):
                    errors.append("TEST-REQ-041 must return two distinct IDs from successful rule creations")
                if not all(table in enacted_test for table in ("traceability_rule", "rule_allowed_link_kind_junction", "trace_rule_artifacttype_junction")) or not re.search(r"\bthird call\b.{0,180}\bno (?:new|partial|additional) rows\b|\bcollision\b.{0,150}\bno (?:new|partial|additional) rows\b", expected_text, re.I):
                    errors.append("TEST-REQ-041 must roll back rule and both junctions on generated ID collision")
                if re.search(r"\b(?:VALID|BROKEN)\b", enacted_test) or re.search(r"\bdescription\b.{0,45}\b(?:required|not nullable|non-nullable)\b", enacted_test, re.I) or re.search(r"\binputs?\s*:\s*description\s*,\s*kind\s*,\s*artifact_type\b", request_text, re.I):
                    errors.append("TEST-REQ-041 must use optional rule_description and permitted_link_kinds/applicable_artifact_types inputs")
                if re.search(r"\b(?:length|exactly|fixed)\s*(?:of\s*)?64\s*characters\b|\b64-character\b", expected_text, re.I):
                    errors.append("TEST-REQ-041 UUIDv4 fits within VARCHAR(64); its value is not 64 characters long")
                first_case = re.search(r"\bfirst call\b(.+?)\bsecond call\b", expected_text, re.I | re.S)
                second_case = re.search(r"\bsecond call\b(.+?)\bthird call\b", expected_text, re.I | re.S)
                both_junctions = re.search(r"(?:first two|two successful|first and second).{0,90}(?:junction|association)|(?:junction|association).{0,90}(?:first two|two successful|first and second)", expected_text, re.I) or (first_case and second_case and re.search(r"junction|association", first_case.group(1), re.I) and re.search(r"junction|association", second_case.group(1), re.I))
                if not both_junctions:
                    errors.append("TEST-REQ-041 successful rules must persist both association junctions")
            if req_id == "REQ-044" and ("trace_rule_artifacttype_junction" not in enacted_test or re.search(r"new field or table|dedicated association mechanism|updating the rule or", enacted_test, re.I)):
                errors.append("TEST-REQ-044 must use the existing rule-artifact-type junction")
            if req_id == "REQ-045" and re.search(r"\brole\b", enacted_test, re.I):
                errors.append("TEST-REQ-045 must not test unrelated stakeholder role")
            enum_for_req = {"REQ-001": "ArtifactType", "REQ-002": "TraceStatus", "REQ-012": "TraceLinkKind"}.get(req_id)
            if enum_for_req:
                literals = set(next(c["literals"] for c in inputs["classes"] if c["name"] == enum_for_req))
                if not any(value in expected_text for value in literals):
                    errors.append(f"{design_id} must assert an actual {enum_for_req} literal")
                invalid_examples = re.findall(r"['\"]([A-Za-z][A-Za-z_]+)['\"]", expected_text)
                if any(value not in literals and not (value.startswith("INVALID_") and re.search(r"reject|error|invalid", expected_text, re.I)) for value in invalid_examples):
                    errors.append(f"{design_id} invents an enum example: {invalid_examples}")
            if req_id == "REQ-003" and not all(part in expected_text.lower() for part in ("year", "month", "day", "hour", "minute")):
                errors.append("TEST-REQ-003 must inspect all structured timestamp components")
            if req_id == "REQ-001" and re.search(r"\b(file extension|content type|based on (?:their|its|artifact) attributes)\b", str(design), re.I):
                errors.append("TEST-REQ-001 must use an explicit selected ArtifactType, not infer one from artifact attributes")
            if req_id == "REQ-005":
                claim = rule_text + " " + expected_text
                if re.search(r"\b(no overlap|must differ|different artifact ids|ids? (?:are|must be) unique|references? (?:are|must be) different|references? (?:are|must be) the same|if (?:the )?references? are the same)\b", claim, re.I):
                    errors.append("TEST-REQ-005 invents a restriction on equal source and target IDs")
                elif not any(phrase in expected_text.lower() for phrase in ("same artifact", "same id", "identical", "same source and target")):
                    errors.append("TEST-REQ-005 must show that separate fields may contain the same artifact ID")
            if req_id == "REQ-011" and "uuid" in str(design).lower():
                errors.append("TEST-REQ-011 imposes a UUID format absent from the link creation design")
            if req_id == "REQ-011":
                combined = str(design).lower()
                if design.get("id_generation_policy") != "server-generated" or not re.search(r"(?:two|2|multiple).{0,90}links?", combined):
                    errors.append("TEST-REQ-011 must compare two server-generated link IDs")
                if re.search(r"\bwith\s+(?:a\s+|an\s+|the\s+)?linkid\b|\b(?:supply|provide|input)\b.{0,20}\blinkid\b|\bwith\s+the\s+same\s+id\b|\bwith\s+(?:a\s+)?(?:same|different)\s+ids?\b", str(design.get("action", "") + " " + expected_text), re.I):
                    errors.append("TEST-REQ-011 must not submit a caller-chosen linkId")
            if req_id == "REQ-013" and re.search(r"\b(events?|predefined rules|simulate events)\b", str(design), re.I):
                errors.append("TEST-REQ-013 invents event-driven status transitions")
            if req_id == "REQ-013" and ("trace_evidence" in str(design).lower() or "traceability_link" not in str(design).lower()):
                errors.append("TEST-REQ-013 must store status on traceability_link, not trace_evidence")
            if req_id == "REQ-014" and re.search(r"(?:rationale|notes).{0,100}(?:should not allow|must reject|must be non.?empty|are required|cause rejection)|(?:should not allow|must reject).{0,100}(?:rationale|notes)", str(design), re.I):
                errors.append("TEST-REQ-014 must not reject nullable rationale or notes")
            if req_id == "REQ-014" and not all(word in expected_text.lower() for word in ("rationale", "notes", "null")):
                errors.append("TEST-REQ-014 must assert omitted rationale and notes are stored as NULL")
            if req_id == "REQ-015":
                combined = str(design).lower()
                if "ruleid" not in combined and "rule_id" not in combined:
                    errors.append("TEST-REQ-015 must select an explicit ruleId")
                if not all(word in expected_text.lower() for word in ("valid", "broken", "true", "false")):
                    errors.append("TEST-REQ-015 must assert both VALID/true and BROKEN/false outcomes")
                if re.search(r"(?:traceability_link|trace link)(?:\.rule_?id|.{0,25}(?:has|with|its)\s+(?:a\s+)?rule_?id)|rule_?id\s+(?:in|on)\s+(?:the\s+)?(?:traceability_link|trace link)", combined):
                    errors.append("TEST-REQ-015 invents rule_id on traceability_link")
                if re.search(r"\bor (?:the )?(?:function|sets?|reject|returns?|require)|require manual validation", combined):
                    errors.append("TEST-REQ-015 leaves validation outcome ambiguous")
            nullable_subtype = {"REQ-016": "priority", "REQ-017": "modelingtool", "REQ-018": "language",
                                "REQ-019": "testtype", "REQ-020": "partnumber", "REQ-021": "fileformat",
                                "REQ-023": "role", "REQ-042": "ruledescription"}.get(req_id)
            if nullable_subtype:
                normalized_expected = re.sub(r"[^a-z]", "", expected_text.lower())
                if nullable_subtype not in normalized_expected or "null" not in expected_text.lower():
                    errors.append(f"{design_id} must test nullable {nullable_subtype} as NULL when omitted")
            if req_id in {"REQ-016", "REQ-017", "REQ-018", "REQ-019", "REQ-021"}:
                combined = str(design).lower()
                if re.search(r"\b(?:priority|modelingtool|language|testtype|fileformat)\b.{0,45}\b(?:is|must be|uses|requires|limited to|restricted to)\s+(?:an?\s+)?(?:artifacttype|enum|enumeration|predefined list)\b", re.sub(r"_", "", combined)):
                    errors.append(f"{design_id} invents an enum for a free-form nullable subtype field")
                if re.search(r"invalid.{0,30}(?:priority|modelingtool|language|testtype|fileformat).{0,100}(?:reject|error)|based on input validation", re.sub(r"_", "", combined)):
                    errors.append(f"{design_id} leaves subtype string validation unspecified")
                if re.search(r"\bempty(?: string| value)?\b.{0,35}\b(?:null|none)\b|\b(?:null|none)\b.{0,35}\bempty(?: string| value)?\b", str(design.get("design_rule", "")) + " " + expected_text, re.I):
                    errors.append(f"{design_id} invents empty-string normalization for a nullable field")
            if req_id == "REQ-024" and (
                re.search(r"\bor\s+store\s+(?:a\s+)?default|\b(?:store|substitute|use|apply)\s+(?:a\s+)?default\s+values?\b", rule_text + " " + str(design.get("action", "")) + " " + expected_text, re.I)
                or not re.search(r"\b(?:reject\w*|error|failure)\b", expected_text, re.I)
                or not re.search(r"\b(?:no|not)\b.{0,45}\bstor", expected_text, re.I)
            ):
                errors.append("TEST-REQ-024 must reject invalid components without default substitution")
            if req_id == "REQ-037":
                action = str(design.get("action", "")).lower()
                if not ("create" in action and "link" in action and ("add trace evidence" in action or "add evidence" in action)) or "rationale" not in expected_text.lower() or "trace_evidence" not in expected_text.lower():
                    errors.append("TEST-REQ-037 must create link then add justification as trace_evidence.rationale")
            if req_id == "REQ-038" and not ("notes" in expected_text.lower() and "null" in expected_text.lower()):
                errors.append("TEST-REQ-038 must preserve nullable freeform notes")
            if req_id == "REQ-039":
                combined = str(design).lower()
                if "capture_time" in combined or "iso 8601" in combined:
                    errors.append("TEST-REQ-039 invents a capture_time ISO string column")
                if not all(part in combined for part in ("structured_timestamp", "ts_recorded_at")) or not all(part in expected_text.lower() for part in ("year", "month", "day", "hour", "minute")):
                    errors.append("TEST-REQ-039 must test the structured_timestamp FK and components")
            if req_id == "REQ-040":
                combined = str(design).lower()
                if re.search(r"\blog.?in|\bsession|modif(?:y|ication)", combined):
                    errors.append("TEST-REQ-040 invents a login or evidence modification flow")
                if "created_by_stakeholder_id" not in combined and "createdbystakeholderid" not in combined:
                    errors.append("TEST-REQ-040 must test explicit creator stakeholder FK")
            if req_id == "REQ-041":
                enacted_rule = rule_text.split("Alternative:", 1)[0]
                enacted_test = " ".join(str(design.get(k, "")) for k in ("setup", "action", "expected"))
                if "uml:" in (enacted_rule + " " + enacted_test).lower():
                    errors.append("TEST-REQ-041 invents a UML ruleId prefix")
                if "duplicate" not in str(design).lower() and "unique" not in expected_text.lower():
                    errors.append("TEST-REQ-041 must test unique rule_id")
        if kind in {"classes", "tables"} and design_id not in design.get("source_ids", []):
            errors.append(f"{design_id} missing its source ID")
        for decision in design.get("decisions", []):
            if not isinstance(decision, dict) or decision.get("basis") not in {"derived", "inferred"} or not all(_filled(decision.get(k)) for k in ("choice", "rationale", "alternative")):
                errors.append(f"{design_id} has incomplete decision provenance")
    return errors


def validate_package(package: dict, inputs: dict) -> dict:
    errors: list[str] = []
    expected = {
        "use_cases": {u["design_input_id"] for u in inputs["use_cases"]},
        "classes": {c["design_input_id"] for c in inputs["classes"]},
        "tables": {t["design_input_id"] for t in inputs["tables"]},
        "tests": {"TEST-" + r["requirement_id"] for r in inputs["requirements"]},
    }
    for section, ids in expected.items():
        found = {item.get("id") for item in package.get(section, [])}
        if ids != found:
            errors.append(f"{section}: missing={sorted(ids-found)}, unexpected={sorted(found-ids)}")
    if not package.get("architecture", {}).get("components"):
        errors.append("architecture missing")
    if package.get("input_set_sha256") != inputs["input_set_sha256"]:
        errors.append("input hash mismatch")
    if PLACEHOLDER.search(str(package)):
        errors.append("formal package contains placeholder text")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors,
            "counts": {section: len(package.get(section, [])) for section in expected}}
