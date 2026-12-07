"""Structural and cross-artifact gates for the instructor Design contract.

These checks demonstrate completeness and consistency, not business correctness
or execution of generated SQL. SQL execution has its own isolated evidence.
"""

from __future__ import annotations

import json
import re

from traceability_crew.design.v2_prompts import CONTRACT_VERSION, CREATE_OPTIONAL, CREATE_REQUIRED
from traceability_crew.design.revision import MULTIROW_CASES, UNSOURCED_ACCESS, success_return_position


PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|FIXME|placeholder)\b|(?<!\.)\.{3}(?!\.)", re.I)
BASES = {"derived", "inferred", "user-approved", "approved", "source", "explicit"}
LAYERS = {"presentation", "application", "domain", "persistence"}


def _filled(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _names(items: object) -> list[str]:
    if not isinstance(items, list):
        return []
    return [item if isinstance(item, str) else item.get("name", "") if isinstance(item, dict) else "" for item in items]


def _source_ids(inputs: dict, context: dict) -> set[str]:
    found = {r.get("requirement_id") for r in inputs.get("requirements", [])}
    for section in ("use_cases", "classes", "tables"):
        found.update(item.get("design_input_id", item.get("id")) for item in inputs.get(section, []))
    found.add(inputs.get("guidance", {}).get("id"))
    found.update(context.get("source_ids", []))
    return {value for value in found if isinstance(value, str)}


def _rows(payload: dict, key: str, errors: list[str], *, empty: bool = False) -> list[dict]:
    value = payload.get(key)
    if not isinstance(value, list) or (not empty and not value):
        errors.append(f"{key}: expected {'possibly empty' if empty else 'nonempty'} array")
        return []
    if any(not isinstance(item, dict) for item in value):
        errors.append(f"{key}: every item must be an object")
    return [item for item in value if isinstance(item, dict)]


def _strings(value: object, label: str, errors: list[str], *, empty: bool = False) -> list[str]:
    if not isinstance(value, list) or (not empty and not value) or any(not _filled(v) for v in value):
        errors.append(f"{label}: expected {'possibly empty' if empty else 'nonempty'} string array")
        return []
    if len(value) != len(set(value)):
        errors.append(f"{label}: duplicate values")
    return value


def _required(row: dict, keys: tuple[str, ...], label: str, errors: list[str]) -> None:
    for key in keys:
        if not _filled(row.get(key)):
            errors.append(f"{label}.{key}: nonempty text required")


def _unique(rows: list[dict], key: str, label: str, errors: list[str]) -> set[str]:
    values = [r.get(key) for r in rows]
    if any(not _filled(v) for v in values):
        errors.append(f"{label}: every {key} must be nonempty text")
    valid = [v for v in values if _filled(v)]
    if len(valid) != len(set(valid)):
        errors.append(f"{label}: duplicate {key}")
    return set(valid)


def _sources(row: dict, allowed: set[str], label: str, errors: list[str]) -> None:
    values = _strings(row.get("source_ids"), label + ".source_ids", errors)
    unknown = set(values) - allowed
    if unknown:
        errors.append(f"{label}: unknown source IDs {sorted(unknown)}")


def _cases(inputs: dict, context: dict) -> list[dict]:
    value = context.get("use_cases", inputs.get("use_cases", []))
    return value if isinstance(value, list) else value.get("designs", [])


def _link_contract(row: dict, errors: list[str]) -> None:
    """Preserve the approved distinction between link identity and its tuple."""
    label = "UC-manage-traceability-links"
    parameters = {p.get("name"): p for p in row.get("inputs", []) if isinstance(p, dict)}
    if set(parameters) != {"sourceArtifactId", "targetArtifactId", "linkKind", "traceStatus"}:
        errors.append(f"{label}: preserve the four request fields; linkId is server generated")
    for name in ("sourceArtifactId", "targetArtifactId", "linkKind"):
        if parameters.get(name, {}).get("required") is not True or parameters.get(name, {}).get("nullable") is not False:
            errors.append(f"{label}.{name}: required and non-nullable")
    status = parameters.get("traceStatus", {})
    if status.get("required") is not False or status.get("nullable") is not False:
        errors.append(f"{label}.traceStatus: optional request presence but explicit NULL rejected")
    outputs = [p for p in row.get("outputs", []) if isinstance(p, dict)]
    if len(outputs) != 1 or outputs[0].get("name") != "linkId" or outputs[0].get("required") is not True or outputs[0].get("nullable") is not False:
        errors.append(f"{label}: successful response is required non-null linkId only")
    flow = "\n".join(p for p in row.get("main_flow", []) if isinstance(p, str))
    if "PROPOSED" not in flow or not re.search(r"\bomitt\w*\b", flow, re.I):
        errors.append(f"{label}: omission must explicitly select PROPOSED")
    if not any(re.search(r"allow|permit", step, re.I) and all(word in step.lower() for word in ("source", "target", "kind")) for step in row.get("main_flow", []) if isinstance(step, str)):
        errors.append(f"{label}: explicitly allow repeated source/target/kind combinations")
    commit = re.search(r"\bcommit\b", flow, re.I)
    success = success_return_position(flow)
    if not re.search(r"\batomic\w*\b", flow, re.I) or commit is None or not re.search(r"\broll\s*back\b|\brollback\b", flow, re.I):
        errors.append(f"{label}: one atomic insert, commit and failure rollback required")
    if success is not None and (commit is None or success < commit.start()):
        errors.append(f"{label}: successful commit must precede the success return")
    error_texts = [json.dumps(error) for error in row.get("errors", [])] + [str(error) for error in row.get("service", {}).get("errors", [])]
    for text in error_texts:
        key_collision = re.search(r"link_?id|primary.?key|generated.?key", text, re.I)
        if not key_collision and re.search(r"already exists|duplicate.{0,30}link|same.{0,45}source.{0,45}target|combination", text, re.I):
            errors.append(f"{label}: errors must not reject an approved repeated link combination")
    for step in row.get("main_flow", []):
        if not isinstance(step, str):
            continue
        enacted = re.sub(r"\b(?:do|must|shall)\s+not\s+(?:reject|deduplicat\w*)[^.;]*", "", step, flags=re.I)
        if re.search(r"combination|duplicate\s+link|same.{0,45}source.{0,45}target", enacted, re.I) and re.search(r"\breject\w*\b|\b409\b|\bmust be unique\b|if no duplicate|checks? if.{0,80}already exists", enacted, re.I) and not re.search(r"link_?id.{0,35}collis|primary.?key", enacted, re.I):
            errors.append(f"{label}: creation flow must not reject or gate on combination uniqueness")


def validate_revision(kind: str, payload: dict, inputs: dict, context: dict | None = None) -> list[str]:
    """Validate one local-model response without modifying or normalizing it."""
    if not isinstance(payload, dict):
        return ["Response must be a JSON object"]
    errors: list[str] = []
    ctx = context or {}
    allowed = _source_ids(inputs, ctx)
    if PLACEHOLDER.search(json.dumps(payload, ensure_ascii=False)):
        errors.append("Response contains placeholder text")
    if kind == "architecture":
        components = _rows(payload, "components", errors)
        component_ids = _unique(components, "id", "components", errors)
        for row in components:
            label = str(row.get("id", "component"))
            _required(row, ("name", "responsibility"), label, errors)
            if row.get("layer") not in LAYERS:
                errors.append(f"{label}: invalid layer")
            _sources(row, allowed, label, errors)
        if {r.get("layer") for r in components} != LAYERS:
            errors.append("architecture must cover presentation, application, domain and persistence")
        services = [r for r in components if r.get("layer") == "application" and re.search(r"service", str(r.get("name", "")), re.I)]
        if not services or any("factory" in str(r.get("name", "")).lower() for r in services):
            errors.append("architecture requires an application service separate from ArtifactFactory")
        interfaces = _rows(payload, "interfaces", errors)
        interface_ids = _unique(interfaces, "id", "interfaces", errors)
        by_interface = {r.get("id"): r for r in interfaces}
        for row in interfaces:
            label = str(row.get("id", "interface"))
            _required(row, ("name", "operation", "provider", "consumer"), label, errors)
            if row.get("provider") not in component_ids or row.get("consumer") not in component_ids:
                errors.append(f"{label}: unknown component reference")
            if row.get("provider") == row.get("consumer"):
                errors.append(f"{label}: provider and consumer must differ")
            for key in ("request_fields", "response_fields", "errors"):
                _strings(row.get(key), label + "." + key, errors)
            _sources(row, allowed, label, errors)
        used: set[str] = set()
        connected: set[str] = set()
        for row in _rows(payload, "connections", errors):
            _required(row, ("from", "to", "message"), "connection", errors)
            if row.get("from") not in component_ids or row.get("to") not in component_ids:
                errors.append("connection: unknown component reference")
            connected.update(v for v in (row.get("from"), row.get("to")) if isinstance(v, str))
            refs = _strings(row.get("interface_ids"), "connection.interface_ids", errors)
            for ref in refs:
                if ref not in interface_ids:
                    errors.append(f"connection: unknown interface {ref}")
                else:
                    interface = by_interface[ref]
                    if (row.get("from"), row.get("to")) != (interface.get("consumer"), interface.get("provider")):
                        errors.append(f"connection: direction does not match {ref} consumer/provider")
            used.update(refs)
        if interface_ids - used:
            errors.append(f"interfaces missing connections: {sorted(interface_ids - used)}")
        if component_ids - connected:
            errors.append(f"components missing connections: {sorted(component_ids - connected)}")
    elif kind == "field_policy":
        fields = _rows(payload, "fields", errors)
        names = _unique(fields, "name", "fields", errors)
        for row in fields:
            label = str(row.get("name", "field"))
            _required(row, ("type", "format", "omission_policy"), label, errors)
            if not isinstance(row.get("nullable"), bool):
                errors.append(f"{label}.nullable: boolean required")
            if row.get("basis") not in BASES:
                errors.append(f"{label}.basis: invalid provenance")
            _strings(row.get("validation_rules"), label + ".validation_rules", errors)
            _sources(row, allowed, label, errors)
            if label == "traceStatus" and (row.get("nullable") is not False or "PROPOSED" not in str(row.get("omission_policy"))):
                errors.append("traceStatus: omission must default to PROPOSED and explicit NULL is not allowed")
        cases = _cases(inputs, ctx)
        prescribed_formats = {p["name"]: p["format"] for case in cases for direction in ("inputs", "outputs") for p in case.get(direction, []) if isinstance(p, dict) and p.get("format")}
        actual_sources: dict[str, set[str]] = {}
        for case in cases:
            case_id = case.get("id", case.get("design_input_id"))
            for direction in ("inputs", "outputs"):
                for field in case.get(direction, []):
                    if isinstance(field, dict) and isinstance(field.get("name"), str) and isinstance(case_id, str):
                        actual_sources.setdefault(field["name"], set()).add(case_id)
        for row in fields:
            if isinstance(row.get("name"), str) and row["name"] in prescribed_formats and row.get("format") != prescribed_formats[row["name"]]:
                errors.append(f"{row['name']}: format must preserve source-derived use-case format")
            if isinstance(row.get("name"), str) and row["name"] in actual_sources and set(row.get("source_ids", [])) != actual_sources[row["name"]]:
                errors.append(f"{row['name']}: source_ids must equal actual use-case occurrences {sorted(actual_sources[row['name']])}")
        expected = {n for case in cases for key in ("inputs", "outputs") for n in _names(case.get(key, []))}
        if expected - names:
            errors.append(f"field_policy: missing use-case parameters {sorted(expected - names)}")
    elif kind in {"use_case", "use_cases"}:
        designs = _rows(payload, "designs", errors)
        ids = _unique(designs, "id", "designs", errors)
        expected_items = [ctx["use_case"]] if "use_case" in ctx else _cases(inputs, ctx)
        expected = {u.get("design_input_id", u.get("id")) for u in expected_items}
        if ids != expected:
            errors.append(f"use_cases: missing={sorted(expected-ids)}, unexpected={sorted(ids-expected)}")
        for row in designs:
            label = str(row.get("id", "use_case"))
            original = next((u for u in expected_items if u.get("design_input_id", u.get("id")) == label), {})
            expected_parameters = {p["name"]: p for p in original.get("inputs", []) if isinstance(p, dict)}
            expected_outputs = {p["name"]: p for p in original.get("outputs", []) if isinstance(p, dict)}
            _required(row, ("summary",), label, errors)
            parameters = _rows(row, "inputs", errors)
            names = _unique(parameters, "name", label + ".inputs", errors)
            for param in parameters:
                _required(param, ("type", "format"), label + "." + str(param.get("name")), errors)
                for flag in ("required", "nullable"):
                    if not isinstance(param.get(flag), bool):
                        errors.append(f"{label}.{param.get('name')}.{flag}: boolean required")
                prescribed = expected_parameters.get(param.get("name"), {}) if isinstance(param.get("name"), str) else {}
                for key in ("type", "format", "required", "nullable"):
                    if key in prescribed and param.get(key) != prescribed[key]:
                        errors.append(f"{label}.{param.get('name')}: {key} must equal source-derived candidate {prescribed[key]!r}")
            outputs = _rows(row, "outputs", errors)
            output_names = _unique(outputs, "name", label + ".outputs", errors)
            for output in outputs:
                _required(output, ("type",), label + ".output", errors)
                prescribed = expected_outputs.get(output.get("name"), {}) if isinstance(output.get("name"), str) else {}
                for key in ("type", "format", "required", "nullable"):
                    if key in prescribed and output.get(key) != prescribed[key]:
                        errors.append(f"{label}.{output.get('name')}: output {key} must equal source-derived candidate {prescribed[key]!r}")
            _strings(row.get("main_flow"), label + ".main_flow", errors)
            _strings(row.get("preconditions"), label + ".preconditions", errors, empty=True)
            if any(UNSOURCED_ACCESS.search(p) for p in row.get("preconditions", []) if isinstance(p, str)):
                errors.append(f"{label}: unsupported access-authority precondition")
            flow = "\n".join(p for p in row.get("main_flow", []) if isinstance(p, str))
            if label in MULTIROW_CASES:
                commit = re.search(r"\bcommit\b", flow, re.I)
                success = success_return_position(flow)
                if not re.search(r"\bbegin\b", flow, re.I) or commit is None or not re.search(r"\broll\s*back\b|\brollback\b", flow, re.I):
                    errors.append(f"{label}: multirow writes require begin/commit/rollback")
                if success is not None and (commit is None or success < commit.start()):
                    errors.append(f"{label}: successful commit must precede the success return")
            enacted = re.sub(r"\b(?:do|must|should|shall)\s+not\s+normaliz\w*[^.;\n]*", "", flow, flags=re.I)
            if re.search(r"\bempty(?:\s+string)?\b[^.;\n]{0,45}\b(?:else|to|as|becomes?|into)\s+(?:SQL\s+)?NULL\b", enacted, re.I):
                errors.append(f"{label}: supplied empty text must not be normalized to NULL")
            _strings(row.get("state_changes"), label + ".state_changes", errors)
            for alt in _rows(row, "alternate_flows", errors, empty=True):
                _required(alt, ("condition",), label + ".alternate", errors)
                _strings(alt.get("steps"), label + ".alternate.steps", errors)
            for error in _rows(row, "errors", errors):
                _required(error, ("condition", "response"), label + ".error", errors)
            service = row.get("service", {})
            if not isinstance(service, dict):
                errors.append(f"{label}.service: object required")
                service = {}
            _required(service, ("operation", "method", "path"), label + ".service", errors)
            for key, target in (("request_fields", names), ("response_fields", output_names)):
                values = _strings(service.get(key), label + ".service." + key, errors)
                if set(values) != target:
                    errors.append(f"{label}: {key} must match declared {'inputs' if key == 'request_fields' else 'outputs'}")
            _strings(service.get("errors"), label + ".service.errors", errors)
            ui = row.get("ui", {})
            if not isinstance(ui, dict) or set(_names(ui.get("fields"))) != names:
                errors.append(f"{label}: ui.fields must match declared inputs")
            _sources(row, allowed, label, errors)
            if label == "UC-manage-traceability-links":
                _link_contract(row, errors)
            if label in {"UC-create-artifact", "UC-categorize-artifact"}:
                if names != set(CREATE_REQUIRED + CREATE_OPTIONAL):
                    errors.append(f"{label}: creation requires six required and seven optional fields")
                for param in parameters:
                    if param.get("name") in CREATE_REQUIRED and (param.get("required") is not True or param.get("nullable") is not False):
                        errors.append(f"{label}.{param.get('name')}: required and non-nullable")
                    if param.get("name") in CREATE_OPTIONAL and (param.get("required") is not False or param.get("nullable") is not True):
                        errors.append(f"{label}.{param.get('name')}: optional and nullable")
                if service.get("operation") != "createArtifact" or service.get("path") != "/artifacts/create":
                    errors.append(f"{label}: must delegate to the shared createArtifact endpoint")
    elif kind == "ui":
        screens = _rows(payload, "screens", errors)
        _unique(screens, "id", "screens", errors)
        expected_cases = _cases(inputs, ctx)
        by_case = {u.get("design_input_id", u.get("id")): u for u in expected_cases}
        expected_ids = set(by_case)
        coverage: list[str] = []
        if len(screens) != max(1, len(expected_ids) - 1):
            errors.append("ui: expected seven screens for eight use cases with Create/Categorize shared")
        for screen in screens:
            label = str(screen.get("id", "screen"))
            _required(screen, ("name",), label, errors)
            refs = _strings(screen.get("use_case_ids"), label + ".use_case_ids", errors)
            coverage.extend(refs)
            if set(refs) - expected_ids:
                errors.append(f"{label}: unknown use case IDs {sorted(set(refs)-expected_ids)}")
            fields = _rows(screen, "fields", errors)
            names = _unique(fields, "name", label + ".fields", errors)
            for field in fields:
                _required(field, ("label", "type", "control", "source_field"), label + ".field", errors)
                if field.get("source_field") != field.get("name"):
                    errors.append(f"{label}: source_field must identify the exact API field")
                for flag in ("required", "nullable"):
                    if not isinstance(field.get(flag), bool):
                        errors.append(f"{label}.{field.get('name')}.{flag}: boolean required")
            for key in ("actions", "success_feedback", "error_feedback", "navigation"):
                _strings(screen.get(key), label + "." + key, errors)
            source_fields = {p.get("name"): p for ref in refs for p in by_case.get(ref, {}).get("inputs", [])}
            if source_fields and names != set(source_fields):
                errors.append(f"{label}: fields must match linked use-case inputs")
            for field in fields:
                if field.get("name") in source_fields:
                    for flag in ("required", "nullable"):
                        source = source_fields[field["name"]]
                        if flag in source and field.get(flag) != source[flag]:
                            errors.append(f"{label}.{field['name']}: {flag} differs from use case")
        if set(coverage) != expected_ids or len(coverage) != len(set(coverage)):
            errors.append("ui: every use case must appear exactly once")
        pair = {"UC-create-artifact", "UC-categorize-artifact"}
        if pair <= expected_ids and not any(set(s.get("use_case_ids", [])) == pair for s in screens):
            errors.append("ui: Create and Categorize must share one screen")
    elif kind == "consistency_review":
        findings = _rows(payload, "findings", errors, empty=True)
        _unique(findings, "id", "findings", errors)
        artifacts = _artifact_ids(ctx.get("package", ctx.get("assembled", ctx))) | allowed
        for row in findings:
            label = str(row.get("id", "finding"))
            _required(row, ("observation", "recommendation"), label, errors)
            if row.get("severity") not in {"high", "medium", "low"}:
                errors.append(f"{label}: invalid severity")
            refs = _strings(row.get("artifact_ids"), label + ".artifact_ids", errors)
            if set(refs) - artifacts:
                errors.append(f"{label}: unknown artifact IDs {sorted(set(refs)-artifacts)}")
        for key in ("strengths", "limitations"):
            _strings(payload.get(key), key, errors)
    else:
        errors.append(f"Unknown v2 task kind: {kind}")
    for decision in _rows(payload, "decisions", errors, empty=True) if "decisions" in payload else []:
        _required(decision, ("choice", "rationale", "alternative"), "decision", errors)
        if decision.get("basis") not in BASES:
            errors.append("decision: invalid provenance basis")
        if "source_ids" in decision:
            _sources(decision, allowed, "decision", errors)
    return errors


def _artifact_ids(value: object) -> set[str]:
    if isinstance(value, dict):
        return ({value["id"]} if _filled(value.get("id")) else set()) | set().union(*(_artifact_ids(v) for v in value.values()), set())
    if isinstance(value, list):
        return set().union(*(_artifact_ids(v) for v in value), set())
    return set()


def validate_package_v2(package: dict, inputs: dict) -> dict:
    """Gate the five deliverables plus their basic cross-artifact references.

    Recognizes SQL/data dictionary names used by the v2 orchestrator; execution
    evidence is intentionally not inferred from the mere existence of SQL.
    """
    errors: list[str] = []
    if not isinstance(package, dict):
        return {"status": "FAIL", "errors": ["package must be an object"], "counts": {}}
    cases = package.get("use_cases", [])
    if isinstance(cases, dict):
        cases = cases.get("designs", [])
    ctx = {"use_cases": cases}
    for kind in ("architecture", "field_policy", "ui"):
        errors.extend(f"{kind}: {e}" for e in validate_revision(kind, package.get(kind, {}), inputs, ctx))
    errors.extend(validate_revision("use_cases", {"designs": cases}, inputs))
    if package.get("schema_version", package.get("contract_version")) != CONTRACT_VERSION:
        errors.append("package contract version mismatch")
    if package.get("input_set_sha256") != inputs.get("input_set_sha256"):
        errors.append("package input hash mismatch")
    dictionary = package.get("data_dictionary", [])
    if isinstance(dictionary, dict):
        dictionary = dictionary.get("fields", dictionary.get("columns", []))
    if not isinstance(dictionary, list) or not dictionary:
        errors.append("data_dictionary: nonempty physical field dictionary required")
    database = package.get("database", package.get("database_design", {}))
    if not isinstance(database, dict):
        database = {}
    sql = database.get("sql", database.get("sql_code", package.get("sql")))
    if not _filled(sql) or not re.search(r"\bCREATE\s+TABLE\b", str(sql), re.I):
        errors.append("database: executable CREATE TABLE SQL required")
    tables = database.get("tables", package.get("tables", []))
    if not isinstance(tables, list) or not tables:
        errors.append("database: table and constraint descriptions required")
    field_rows = package.get("field_policy", {}).get("fields", [])
    policy = {r.get("name"): r for r in field_rows if isinstance(r, dict)}
    for case in cases:
        if not isinstance(case, dict):
            continue
        for param in case.get("inputs", []):
            if not isinstance(param, dict):
                continue
            if param.get("name") in policy and param.get("nullable") != policy[param["name"]].get("nullable"):
                errors.append(f"{case.get('id')}.{param.get('name')}: nullable differs from field policy")
    if package.get("approved_decisions", {}).get("use_case_scope"):
        if len(cases) != 8:
            errors.append("approved scope retains exactly the eight supplied use cases")
        for ident in ("REQ-023", "REQ-040"):
            entry = package.get("traceability", {}).get(ident, {})
            if entry.get("coverage") != "partial" or not entry.get("gap"):
                errors.append(f"{ident}: approved partial coverage and its gap must remain explicit")
    if PLACEHOLDER.search(json.dumps(package, ensure_ascii=False)):
        errors.append("package contains placeholder text")
    return {"status": "FAIL" if errors else "PASS", "errors": errors, "counts": {"use_cases": len(cases), "screens": len(package.get("ui", {}).get("screens", [])), "fields": len(dictionary), "tables": len(tables)}}
