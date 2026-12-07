"""Pure static gates for the project-owner-approved Design revision.

This module neither connects to a database nor imports a SQL executor.  PASS
means the Design handoff is internally consistent; it never means application
tests or SQL Server execution have happened.
"""

from __future__ import annotations

from copy import deepcopy
import json
import re

from traceability_crew.design.v2_validation import validate_revision
from traceability_crew.design.v3_contracts import CONTRACT_VERSION, new_use_cases


NEW_CASES = {
    "UC-create-stakeholder", "UC-query-stakeholders",
    "UC-update-stakeholder", "UC-modify-trace-evidence",
}
MODIFIER_COLUMNS = {
    "modified_by_stakeholder_id": ("VARCHAR(64)", "stakeholder", "stakeholder_id"),
    "ts_modified_at": ("INT", "structured_timestamp", "ts_id"),
}
PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|FIXME|placeholder)\b", re.I)
FK = re.compile(r"REFERENCES\s+([a-z_][a-z_0-9]*)\s*\(\s*([a-z_][a-z_0-9]*)\s*\)", re.I)


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _obj(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _ids(value: object) -> list[str]:
    return [item for item in value if _text(item)] if isinstance(value, list) else []


def _strings(value: object, label: str, errors: list[str], *, empty: bool = False) -> list[str]:
    if not isinstance(value, list) or (not value and not empty) or any(not _text(v) for v in value):
        errors.append(f"{label}: expected {'possibly empty' if empty else 'nonempty'} string array")
        return []
    if len(value) != len(set(value)):
        errors.append(f"{label}: duplicate values")
    return value


def _index(rows: object, key: str, label: str, errors: list[str]) -> dict[str, dict]:
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        errors.append(f"{label}: object array required")
    result = {}
    for row in _rows(rows):
        ident = row.get(key)
        if not _text(ident):
            errors.append(f"{label}: nonempty {key} required")
        elif ident in result:
            errors.append(f"{label}: duplicate {key} {ident}")
        else:
            result[ident] = row
    return result


def _cases(value: object) -> list[dict]:
    return _rows(value.get("designs")) if isinstance(value, dict) else _rows(value)


def _known_sources(inputs: dict, context: dict) -> set[str]:
    result = {"DECISION-20261019", "DECISION-20261016"}
    result.update(_ids(context.get("source_ids", [])))
    for key, field in (("requirements", "requirement_id"), ("use_cases", "design_input_id"),
                       ("classes", "design_input_id"), ("tables", "design_input_id")):
        for row in _rows(inputs.get(key)):
            value = row.get(field, row.get("id"))
            if _text(value):
                result.add(value)
    guidance = _obj(inputs.get("guidance")).get("id")
    if _text(guidance):
        result.add(guidance)
    def source_references(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "source_reference" and _text(child):
                    result.add(child)
                elif key == "source_references":
                    result.update(_ids(child))
                else:
                    source_references(child)
        elif isinstance(value, list):
            for child in value:
                source_references(child)
    source_references(inputs)
    result.update(NEW_CASES)
    return result


def _sources(value: dict, allowed: set[str], label: str, errors: list[str]) -> None:
    refs = _strings(value.get("source_ids"), label + ".source_ids", errors)
    if set(refs) - allowed:
        errors.append(f"{label}: unknown source IDs {sorted(set(refs) - allowed)}")


def _case_metadata(case: dict, errors: list[str]) -> None:
    label = str(case.get("id", "use_case"))
    _strings(case.get("actors"), label + ".actors", errors)
    if not _text(case.get("trigger")):
        errors.append(f"{label}.trigger: nonempty text required")
    posts = _obj(case.get("postconditions"))
    for outcome in ("success", "failure"):
        _strings(posts.get(outcome), label + ".postconditions." + outcome, errors)
    provenance = _obj(case.get("metadata_provenance"))
    if not provenance:
        errors.append(f"{label}.metadata_provenance: explicit provenance required")
    _strings(case.get("preconditions"), label + ".preconditions", errors)


def _business_contract(case: dict, errors: list[str]) -> None:
    ident = case.get("id")
    params = {r.get("name"): r for r in _rows(case.get("inputs"))}
    flow = " ".join(_ids(case.get("main_flow")))
    all_behavior = flow + " " + " ".join(_ids(case.get("state_changes"))) + " " + json.dumps(case.get("postconditions", {}))
    if ident in {"UC-create-stakeholder", "UC-update-stakeholder"}:
        if not re.search(r"contact", all_behavior, re.I) or not re.search(r"unique|duplicate|conflict", all_behavior, re.I):
            errors.append(f"{ident}: contact uniqueness and conflict behavior must be explicit")
        if not re.search(r"commit", flow, re.I) or not re.search(r"roll\s*back|rollback", flow, re.I):
            errors.append(f"{ident}: write flow must define commit and rollback")
    if ident == "UC-update-stakeholder":
        if not re.search(r"preserv|unchanged|immutable|retain", all_behavior, re.I) or not re.search(r"stakeholder.?id|identit", all_behavior, re.I):
            errors.append(f"{ident}: stakeholder identity and existing references must be preserved")
    if ident == "UC-query-stakeholders":
        if not re.search(r"empty|no match|zero", all_behavior, re.I):
            errors.append(f"{ident}: no-match result must be defined")
        if not re.search(r"read.only|no.*writ|unchanged", all_behavior, re.I):
            errors.append(f"{ident}: query must explicitly preserve stored state")
    if ident == "UC-modify-trace-evidence":
        for name in ("rationale", "notes"):
            if name not in params:
                errors.append(f"{ident}: missing editable input {name}")
            elif params[name].get("required") is not False or params[name].get("nullable") is not True:
                errors.append(f"{ident}.{name}: optional presence and explicit NULL clearing required")
        if any(name in params for name in ("traceLinkId", "trace_link_id", "createdByStakeholderId", "created_by_stakeholder_id", "ts_recorded_at")):
            errors.append(f"{ident}: creator, creation timestamp and link are immutable, not editable inputs")
        for pattern, meaning in (
            (r"omitt|omission|absen|unsupplied", "omission preserves the current value"),
            (r"NULL", "explicit NULL clears nullable text"),
            (r"modifier|modified.by|modifiedByStakeholderId|modified_by_stakeholder_id", "last modifier"),
            (r"timestamp|modified.at|modifiedAt|ts_modified_at", "service-generated modification timestamp"),
            (r"preserv|unchanged|immutable|retain", "immutable creation/link fields"),
            (r"\batomic|same transaction|one transaction", "atomic content and attribution update"),
            (r"roll\s*back|rollback", "failure rollback"),
        ):
            if not re.search(pattern, all_behavior, re.I):
                errors.append(f"{ident}: must define {meaning}")
        if not all(re.search(word, all_behavior, re.I) for word in ("creat", "link")):
            errors.append(f"{ident}: both creation attribution and link preservation must be explicit")
    if ident == "UC-define-traceability-rules":
        for name in ("permitted_link_kinds", "applicable_artifact_types"):
            param = params.get(name, {})
            if not re.search(r"(?:integer|int).*\[\]|\b(?:list|array).*\b(?:int|integer)|\b(?:int|integer).*\b(?:list|array)", str(param.get("type", "")), re.I):
                errors.append(f"REQ-041: {name} must be an integer lookup ID array")


def _ui(value: dict, cases: list[dict], errors: list[str]) -> None:
    by_case = {r.get("id", r.get("design_input_id")): r for r in cases}
    screens = _index(value.get("screens"), "id", "ui.screens", errors)
    coverage = []
    for ident, screen in screens.items():
        refs = _strings(screen.get("use_case_ids"), ident + ".use_case_ids", errors)
        coverage.extend(refs)
        if set(refs) - set(by_case):
            errors.append(f"{ident}: unknown use case reference")
        expected = {p["name"]: p for ref in refs for p in _rows(by_case.get(ref, {}).get("inputs")) if _text(p.get("name"))}
        fields = _index(screen.get("fields"), "name", ident + ".fields", errors)
        if set(fields) != set(expected):
            errors.append(f"{ident}: UI fields must match linked use-case inputs")
        for name in fields.keys() & expected.keys():
            for flag in ("required", "nullable"):
                if fields[name].get(flag) != expected[name].get(flag):
                    errors.append(f"{ident}.{name}: {flag} differs from use case")
        for key in ("actions", "success_feedback", "error_feedback", "navigation"):
            _strings(screen.get(key), ident + "." + key, errors)
    if set(coverage) != set(by_case) or len(coverage) != len(set(coverage)):
        errors.append("ui: each use case must appear exactly once")
    pair = {"UC-create-artifact", "UC-categorize-artifact"}
    if pair <= set(by_case) and not any(set(_ids(s.get("use_case_ids"))) == pair for s in screens.values()):
        errors.append("ui: Create and Categorize must retain a shared screen")


def validate_v3_task(kind: str, value: dict, context: dict | None = None) -> list[str]:
    """Validate a model response as data, without executing generated material.

    ``context`` contains ``inputs`` and optional ``use_case``/``use_cases``.
    It also accepts ``original_inputs`` as an alias for callers with that name.
    """
    if not isinstance(value, dict):
        return ["response must be a JSON object"]
    ctx = context or {}
    inputs = _obj(ctx.get("inputs", ctx.get("original_inputs", {})))
    cases = _cases(ctx.get("use_cases", inputs.get("use_cases", [])))
    errors: list[str] = []
    allowed = _known_sources(inputs, ctx)
    safe_inputs = deepcopy(inputs)
    safe_inputs.setdefault("guidance", {"id": "DECISION-20261019"})
    augmented_ctx = dict(ctx, source_ids=sorted(allowed))
    if kind in {"architecture", "consistency_review"}:
        errors.extend(validate_revision(kind, value, safe_inputs, augmented_ctx))
    elif kind in {"use_case", "use_cases"}:
        errors.extend(validate_revision(kind, value, safe_inputs, augmented_ctx))
        for case in _rows(value.get("designs")):
            _case_metadata(case, errors)
            _business_contract(case, errors)
    elif kind == "ui":
        _ui(value, cases, errors)
    elif kind == "field_policy":
        fields = {}
        for field in _rows(value.get("fields")):
            identity = (field.get("use_case_id"), field.get("direction"), field.get("name"))
            if not all(_text(v) for v in identity) or identity[1] not in {"inputs", "outputs"}:
                errors.append("field_policy: each field needs use_case_id/direction/name identity")
                continue
            if identity in fields:
                errors.append(f"field_policy: duplicate occurrence {identity}")
            fields[identity] = field
        expected = {(c.get("id", c.get("design_input_id")), direction, p.get("name")): p for c in cases for direction in ("inputs", "outputs") for p in _rows(c.get(direction))}
        if set(fields) != set(expected):
            errors.append(f"field_policy: occurrences differ, missing={sorted(set(expected) - set(fields))}, extra={sorted(set(fields) - set(expected))}")
        for identity, field in fields.items():
            name = ".".join(identity)
            for key in ("type", "format", "omission_policy"):
                if not _text(field.get(key)):
                    errors.append(f"field_policy.{name}.{key}: nonempty text required")
            for key in ("type", "format", "required", "nullable"):
                if identity in expected and field.get(key) != expected[identity].get(key):
                    errors.append(f"field_policy.{name}: {key} differs from use-case occurrence")
            _strings(field.get("validation_rules"), f"field_policy.{name}.validation_rules", errors)
            _sources(field, allowed, f"field_policy.{name}", errors)
            if field.get("source_ids") != [identity[0]]:
                errors.append(f"field_policy.{name}: source_ids must identify the exact use-case occurrence")
    else:
        errors.append(f"unknown v3 task kind: {kind}")
    if PLACEHOLDER.search(json.dumps(value, ensure_ascii=False)):
        errors.append("response contains unresolved placeholder text")
    return errors


def _dictionary(package: dict, cases: list[dict], tables: list[dict], errors: list[str]) -> None:
    raw = package.get("data_dictionary")
    raw = raw.get("fields") if isinstance(raw, dict) else raw
    fields = _index(raw, "id", "data_dictionary", errors)
    physical = {(t.get("name"), c.get("name")): c for t in tables for c in _rows(t.get("columns"))}
    mapped = set()
    for row in fields.values():
        ident = row.get("id")
        for key in ("type", "format", "omission_policy"):
            if not _text(row.get(key)):
                errors.append(f"{ident}.{key}: nonempty text required")
        for key in ("required", "nullable"):
            if not isinstance(row.get(key), bool):
                errors.append(f"{ident}.{key}: boolean required")
        if row.get("context") == "database":
            key = (row.get("table"), row.get("name"))
            if key not in physical:
                errors.append(f"{ident}: unknown physical column")
                continue
            mapped.add(key)
            column = physical[key]
            constraints = str(column.get("constraints", ""))
            nullable = not bool(re.search(r"NOT NULL|PRIMARY KEY", constraints, re.I))
            required = not nullable and not bool(re.search(r"AUTO_INCREMENT|IDENTITY", constraints, re.I))
            if row.get("nullable") != nullable or row.get("required") != required:
                errors.append(f"{ident}: required/nullable differs from physical constraints")
            if row.get("type") != column.get("data_type"):
                errors.append(f"{ident}: type differs from physical column")
    if mapped != set(physical):
        errors.append(f"data_dictionary: missing physical fields {sorted(set(physical) - mapped)}")
    references = {f"{table}.{column}" for table, column in physical}
    for case in cases:
        for direction in ("inputs", "outputs"):
            for param in _rows(case.get(direction)):
                label = f"{case.get('id')}.{direction}.{param.get('name')}"
                row = fields.get(param.get("data_dictionary_id"), {})
                if not row or row.get("use_case_id") != case.get("id") or row.get("context") != direction or row.get("name") != param.get("name"):
                    errors.append(f"{label}: missing exact data_dictionary reference")
                    continue
                for key in ("type", "format", "required", "nullable"):
                    if row.get(key) != param.get(key):
                        errors.append(f"{label}: dictionary {key} differs from use-case parameter")
                mappings = _strings(row.get("storage_mapping"), label + ".storage_mapping", errors)
                if any(m not in references and not m.startswith("derived:") for m in mappings):
                    errors.append(f"{label}: unknown storage mapping")


def _database(package: dict, original: dict, baseline: dict | None, errors: list[str]) -> tuple[list[dict], int, int]:
    database = _obj(package.get("database"))
    tables = _rows(database.get("tables"))
    names = _index(database.get("tables"), "name", "database.tables", errors)
    original_tables = _rows(original.get("tables"))
    if {t.get("name") for t in original_tables} != set(names):
        errors.append("database: preserve the original entity set")
    expected = {(t.get("name"), c.get("name")): c for t in original_tables for c in _rows(t.get("columns"))}
    actual = {(t.get("name"), c.get("name")): c for t in tables for c in _rows(t.get("columns"))}
    permitted = {("trace_evidence", name) for name in MODIFIER_COLUMNS}
    if set(actual) != set(expected) | permitted:
        errors.append("database: column set must equal source columns plus the two approved evidence-modification columns")
    for key in set(expected) & set(actual):
        for field in ("data_type", "constraints"):
            if actual[key].get(field) != expected[key].get(field):
                errors.append(f"database.{key[0]}.{key[1]}: original {field} changed")
    for name, (datatype, table, column) in MODIFIER_COLUMNS.items():
        value = actual.get(("trace_evidence", name), {})
        constraints = str(value.get("constraints", ""))
        target = FK.search(constraints)
        if value.get("data_type") != datatype or re.search(r"NOT NULL|PRIMARY KEY", constraints, re.I) or not re.search(r"NULL", constraints, re.I):
            errors.append(f"trace_evidence.{name}: approved nullable {datatype} required")
        if not target or target.groups() != (table, column):
            errors.append(f"trace_evidence.{name}: required foreign key missing or changed")
    fk_count = 0
    for key, column in actual.items():
        for match in FK.finditer(str(column.get("constraints", ""))):
            fk_count += 1
            if match.groups() not in actual:
                errors.append(f"database.{key[0]}.{key[1]}: unresolved foreign key target")
    if database.get("target_dialect") != "Microsoft SQL Server":
        errors.append("database: target_dialect must be Microsoft SQL Server")
    if database.get("sql") is not None or database.get("execution_status") != "NOT_RUN":
        errors.append("database: SQL generation/execution must remain deferred in this Design-only revision")
    policies = _obj(database.get("semantic_policies"))
    text = json.dumps(policies)
    if not policies or not all(re.search(pattern, text, re.I) for pattern in ("NULL", "uniqu", "identity|generated", "transaction|atomic", "modif")):
        errors.append("database.semantic_policies: NULL, uniqueness, identity, atomicity and modifier-pair semantics required")
    pair_text = " ".join(str(v) for k, v in policies.items() if re.search(r"modif|pair|evidence", k, re.I))
    if not re.search(r"both|pair|together", pair_text, re.I) or not re.search(r"NULL", pair_text, re.I):
        errors.append("database: modifier and modification timestamp must both be NULL or both be present")
    return tables, len(actual), fk_count


def _retained_models(package: dict, original: dict, errors: list[str]) -> None:
    """Check that narrative class/table designs were revised with the model."""
    allowed = _known_sources(original, {})
    for key in ("classes", "tables"):
        designs = _index(package.get(key), "id", key, errors)
        expected = {r.get("design_input_id", r.get("id")) for r in _rows(original.get(key))}
        if set(designs) != expected:
            errors.append(f"{key}: preserve exactly the original design identities")
        for ident, row in designs.items():
            _sources(row, allowed, ident, errors)
            _strings(row.get("invariants"), ident + ".invariants", errors)
            if key == "tables":
                _strings(row.get("transactions"), ident + ".transactions", errors)
    classes = {r.get("id"): r for r in _rows(package.get("classes"))}
    evidence = classes.get("CL-traceevidence", {})
    methods = {m.get("name") for m in _rows(evidence.get("methods"))}
    if "applyEdit" not in methods or methods & {"setEvidenceId", "setTraceLink", "setCreatedBy", "setRecordedAt", "setRationale", "setNotes"}:
        errors.append("CL-traceevidence: bounded applyEdit must replace setters that bypass immutable fields or paired attribution")
    added = {r.get("name"): r for r in _rows(_obj(evidence.get("design_extension")).get("added_attributes"))}
    if set(added) != {"modifiedBy", "modifiedAt"} or any(r.get("nullable") is not True for r in added.values()):
        errors.append("CL-traceevidence: the two nullable latest-modification attributes must match the physical model extension")


def validate_v3_package(package: dict, original_inputs: dict, baseline: dict | None = None) -> dict:
    """Return a deterministic, read-only Design acceptance report."""
    if not isinstance(package, dict) or not isinstance(original_inputs, dict):
        return {"status": "FAIL", "errors": ["package and original_inputs must be objects"], "counts": {}}
    errors: list[str] = []
    if package.get("schema_version") != CONTRACT_VERSION:
        errors.append("package: contract version mismatch")
    if package.get("input_set_sha256") != original_inputs.get("input_set_sha256"):
        errors.append("package: original input hash mismatch")
    if package.get("input_files") != original_inputs.get("input_files"):
        errors.append("package: original input-file paths/hashes changed")
    if package.get("requirements") != original_inputs.get("requirements"):
        errors.append("package: original requirements changed")
    expected_source = {key: original_inputs.get(key, []) for key in ("classes", "class_relationships", "tables")}
    if _obj(package.get("source_models")) != expected_source:
        errors.append("package: historical source_models changed")
    if baseline is not None and package.get("source_models") != baseline.get("source_models"):
        errors.append("package: r006 source_models must remain unchanged")
    extensions = _rows(package.get("model_extensions"))
    if not extensions:
        errors.append("package: approved model extensions must be recorded separately")
    elif len(extensions) != 1 or extensions[0].get("decision_id") != "DECISION-20261019" or extensions[0].get("source_models_unchanged") is not True or extensions[0].get("original_input_set_sha256") != original_inputs.get("input_set_sha256") or set(_ids(extensions[0].get("added_use_cases"))) != NEW_CASES:
        errors.append("package: model extension provenance differs from the approved four-use-case Design scope")
    requirements = _index(package.get("requirements"), "requirement_id", "requirements", errors)
    expected_req = {r.get("requirement_id") for r in _rows(original_inputs.get("requirements"))}
    if len(requirements) != 33 or set(requirements) != expected_req:
        errors.append("requirements: exactly the original 33 FRs required")
    cases = _cases(package.get("use_cases"))
    by_case = _index(cases, "id", "use_cases", errors)
    original_case_ids = {r.get("design_input_id", r.get("id")) for r in _rows(original_inputs.get("use_cases"))}
    if set(by_case) != original_case_ids | NEW_CASES or len(cases) != 12:
        errors.append("use_cases: original eight plus four approved use cases required")
    for candidate in new_use_cases():
        case = by_case.get(candidate["id"], {})
        for direction in ("inputs", "outputs"):
            expected_params = {p["name"]: p for p in candidate[direction]}
            actual_params = {p.get("name"): p for p in _rows(case.get(direction))}
            if set(actual_params) != set(expected_params):
                errors.append(f"{candidate['id']}.{direction}: approved parameter set changed")
            for name in set(expected_params) & set(actual_params):
                for field in ("type", "format", "required", "nullable"):
                    if actual_params[name].get(field) != expected_params[name].get(field):
                        errors.append(f"{candidate['id']}.{name}: approved {field} changed")
        for field in ("operation", "method", "path"):
            if _obj(case.get("service")).get(field) != candidate["service"][field]:
                errors.append(f"{candidate['id']}.service: approved {field} changed")
    effective = deepcopy(original_inputs)
    effective["use_cases"] = [dict(c, design_input_id=c.get("id")) for c in cases]
    ctx = {"inputs": effective, "use_cases": cases, "package": package}
    for kind in ("architecture", "field_policy", "ui"):
        errors.extend(f"{kind}: {e}" for e in validate_v3_task(kind, _obj(package.get(kind)), ctx))
    errors.extend(validate_v3_task("use_cases", {"designs": cases}, ctx))
    if baseline:
        old_cases = {r.get("id"): r for r in _cases(baseline.get("use_cases"))}
        for ident in old_cases.keys() & by_case.keys():
            for direction in ("inputs", "outputs"):
                old_fields = {p.get("name"): p for p in _rows(old_cases[ident].get(direction))}
                new_fields = {p.get("name"): p for p in _rows(by_case[ident].get(direction))}
                if set(old_fields) != set(new_fields):
                    errors.append(f"{ident}.{direction}: legacy parameter set changed")
                for name in old_fields.keys() & new_fields.keys():
                    for key in ("type", "format", "required", "nullable"):
                        if ident == "UC-define-traceability-rules" and name in {"permitted_link_kinds", "applicable_artifact_types"} and key == "type":
                            continue  # Approved explicit spelling of the existing integer-ID-array contract.
                        if old_fields[name].get(key) != new_fields[name].get(key):
                            errors.append(f"{ident}.{name}: legacy {key} changed")
    tables, column_count, fk_count = _database(package, original_inputs, baseline, errors)
    _dictionary(package, cases, tables, errors)
    _retained_models(package, original_inputs, errors)
    shared_creation = [by_case.get(i, {}) for i in ("UC-create-artifact", "UC-categorize-artifact")]
    if _obj(shared_creation[0].get("service")).get("errors") != _obj(shared_creation[1].get("service")).get("errors"):
        errors.append("shared createArtifact operation: error catalogs must be identical for both use-case aliases")
    tests = _index(package.get("tests"), "id", "tests", errors)
    trace = _obj(package.get("traceability"))
    if set(trace) != expected_req:
        errors.append("traceability: exactly one entry per original FR required")
    table_ids = {r.get("design_input_id") for r in tables}
    operations = {r.get("service", {}).get("operation") for r in cases if isinstance(r.get("service"), dict)}
    for req in expected_req:
        row = _obj(trace.get(req))
        if row.get("coverage") != "designed" or row.get("gap") not in (None, ""):
            errors.append(f"{req}: complete Design coverage with no unresolved gap required")
        ucs = _strings(row.get("use_case_ids"), req + ".use_case_ids", errors)
        refs = _strings(row.get("test_ids"), req + ".test_ids", errors)
        ops = _strings(row.get("service_operations"), req + ".service_operations", errors)
        mapped_tables = _strings(row.get("table_ids"), req + ".table_ids", errors)
        if set(ucs) - set(by_case) or set(refs) - set(tests) or set(ops) - operations or set(mapped_tables) - table_ids:
            errors.append(f"{req}: unresolved UC/test/service/table mapping")
        for ref in refs:
            test = tests.get(ref, {})
            if test.get("requirement_id") != req or any(not _text(test.get(k)) for k in ("scenario", "setup", "action", "expected")):
                errors.append(f"{req}: test obligation {ref} is incomplete or maps another requirement")
        for uc in ucs:
            if req not in by_case.get(uc, {}).get("source_ids", []):
                basis = _obj(_obj(row.get("mapping_basis")).get(uc))
                if basis.get("basis") != "derived" or not _text(basis.get("rationale")) or set(_ids(basis.get("source_ids"))) != {req, uc}:
                    errors.append(f"{req}: mapped use case {uc} needs direct citation or explicit derived mapping provenance")
        if not set(ops) <= {by_case[u].get("service", {}).get("operation") for u in ucs if u in by_case}:
            errors.append(f"{req}: service mapping does not belong to mapped use cases")
    if set(trace.get("REQ-023", {}).get("use_case_ids", [])) != NEW_CASES - {"UC-modify-trace-evidence"}:
        errors.append("REQ-023: create, query and update Stakeholder design coverage required")
    if not {"UC-add-trace-evidence", "UC-modify-trace-evidence"} <= set(trace.get("REQ-040", {}).get("use_case_ids", [])):
        errors.append("REQ-040: creator and latest-modifier workflows both required")
    req041 = tests.get("TEST-REQ-041", {})
    examples = _obj(req041.get("input_examples"))
    for name in ("permitted_link_kinds", "applicable_artifact_types"):
        values = examples.get(name)
        if not isinstance(values, list) or not values or any(type(v) is not int or v <= 0 for v in values):
            errors.append(f"TEST-REQ-041.{name}: positive integer lookup-ID example required")
    action = str(req041.get("action", ""))
    if re.search(r"(?:permitted_link_kinds|applicable_artifact_types)\s*[=:]\s*\[[^\]]*[\"']", action):
        errors.append("TEST-REQ-041: action still sends string arrays to integer-ID inputs")
    scope = _obj(package.get("scope"))
    if scope.get("all_33_functional_requirements") is not True or set(_ids(scope.get("stakeholder_operations"))) != {"create", "query", "update"} or set(_ids(scope.get("evidence_editable_fields"))) != {"rationale", "notes"} or scope.get("running_ui") is not False:
        errors.append("scope: must retain all 33 FRs, approved Stakeholder/Evidence operations and no running UI")
    tooling = _obj(package.get("tooling_contract"))
    roles = _obj(tooling.get("roles"))
    if tooling.get("status") != "DESIGN_ONLY" or set(roles) != {"code_agent", "sql_execution_agent"}:
        errors.append("tooling_contract: two distinct DESIGN_ONLY agent roles required")
    for role in ("code_agent", "sql_execution_agent"):
        if not _obj(roles.get(role)).get("responsibilities"):
            errors.append(f"tooling_contract.{role}: responsibilities required")
    messages = _rows(tooling.get("messages"))
    if not messages:
        errors.append("tooling_contract: request/result/error message contracts required")
    for message in messages:
        for key in ("required_fields", "result_fields", "error_codes"):
            _strings(message.get(key), f"tooling_contract.{message.get('type')}.{key}", errors)
    verification = _obj(package.get("verification"))
    for key in ("database_operations", "application_code_generation", "code_agent_implementation", "sql_server_execution"):
        if verification.get(key) != "NOT_RUN":
            errors.append(f"verification.{key}: must honestly remain NOT_RUN")
    if PLACEHOLDER.search(json.dumps(package, ensure_ascii=False)):
        errors.append("package contains unresolved placeholder text")
    return {
        "status": "FAIL" if errors else "PASS", "errors": errors,
        "validation_mode": "PURE_STATIC_NO_DATABASE_OR_APPLICATION_EXECUTION",
        "counts": {"requirements": len(requirements), "designed_requirements": sum(_obj(v).get("coverage") == "designed" for v in trace.values()),
                   "use_cases": len(cases), "tables": len(tables), "physical_columns": column_count,
                   "foreign_keys": fk_count, "test_obligations": len(tests), "screens": len(_rows(_obj(package.get("ui")).get("screens")))},
    }
