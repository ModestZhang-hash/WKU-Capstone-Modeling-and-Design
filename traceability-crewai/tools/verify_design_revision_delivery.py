"""Independent, read-only checks of a finished own-group Design revision.

The callable does not write, run an Agent or inspect other groups' work. The CLI
writes only delivery_verification.json into the explicitly supplied run folder.
SQL is exercised in a fresh in-memory SQLite database, never a project database.
This gate does not replace page-by-page visual QA of the Word/PDF report.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from traceability_crew.design.revision import canonical_format


PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_PRESERVATION = PROJECT / "artifacts/design_revision_20261016/inputs/preservation_baseline.json"
EXPECTED_CASES = {
    "UC-create-artifact": "Create Artifact",
    "UC-categorize-artifact": "Categorize Artifact",
    "UC-manage-traceability-links": "Manage Traceability Links",
    "UC-validate-trace-links": "Validate Trace Links",
    "UC-associate-stakeholders": "Associate Stakeholders",
    "UC-add-trace-evidence": "Add Trace Evidence",
    "UC-manage-artifact-versions": "Manage Artifact Versions",
    "UC-define-traceability-rules": "Define Traceability Rules",
}
OPTIONAL_CREATE = {"description", "priority", "modelingTool", "language", "testType", "partNumber", "fileFormat"}
REQUIRED_CREATE = {"artifactId", "name", "versionId", "type", "locationUri", "createdByStakeholderId"}
FK = re.compile(r"FOREIGN KEY REFERENCES ([A-Za-z_][A-Za-z_0-9]*)\(([A-Za-z_][A-Za-z_0-9]*)\)", re.I)
NULLABLE_CLASSES = {
    "CL-requirementartifact": "priority", "CL-modelartifact": "modelingTool",
    "CL-codeartifact": "language", "CL-testartifact": "testType",
    "CL-hardwareartifact": "partNumber", "CL-documentartifact": "fileFormat",
}


def _read(path: Path, errors: list[str]) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("expected an object")
        return value
    except (OSError, ValueError) as exc:
        errors.append(f"{path.name}: {type(exc).__name__}: {exc}")
        return {}


def _path(value: str | Path, run: Path) -> Path:
    target = Path(value)
    return target if target.is_absolute() else run / target


def _text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _rows(value: object) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _quote(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
        raise ValueError(f"invalid source SQL identifier: {name}")
    return '"' + name + '"'


def _rejects_nullable_value(value: object) -> bool:
    """Find actual NULL rejection, without joining unrelated method statements.

    A rejection of a non-string *non-NULL* value is valid type validation. It
    must not be mistaken for rejecting NULL merely because another sentence
    explicitly accepts NULL. This is a narrow prose regression check, not a
    general natural-language theorem prover.
    """
    statements = value if isinstance(value, list) else [value]
    for item in statements:
        if not isinstance(item, str):
            continue
        for statement in re.split(r"[;.\n]+", item):
            # Required non-NULL metadata would directly contradict its source.
            if re.search(r"\b(?:must|shall|should|needs?\s+to)\s+be\s+non[- ]null\b|\bnon[- ]null\s+(?:value\s+)?(?:is\s+)?required\b|\bnull\s+(?:is\s+)?not\s+allowed\b", statement, re.I):
                return True
            # 'Do not reject NULL' describes acceptance, not a failure branch.
            statement = re.sub(r"\b(?:do|must|should|shall)\s+not\s+(?:reject|throw|error)\b[^;.]*", "", statement, flags=re.I)
            statement = re.sub(r"\bnon[- ]null\b", "NONNULL_VALUE", statement, flags=re.I)
            if re.search(r"\b(?:reject\w*|\w*error\w*|\w*invalid\w*|throw\w*|must\s+not|cannot|can't)\b.{0,80}\b(?:null|none)\b|\b(?:null|none)\b.{0,80}\b(?:reject\w*|\w*error\w*|\w*invalid\w*|throw\w*)\b", statement, re.I):
                return True
    return False


def _preserved(manifest_path: Path, errors: list[str]) -> dict:
    manifest = _read(manifest_path, errors)
    files = _rows(manifest.get("files"))
    if not files:
        errors.append("preservation: no frozen history/upstream/report records")
    paths = [str(row.get("path", "")) for row in files]
    if len(set(paths)) != len(paths):
        errors.append("preservation: duplicate frozen path")
    unchanged = 0
    changed = []
    for row in files:
        target = Path(str(row.get("path", "")))
        try:
            content = target.read_bytes()
            matches = sha256(content).hexdigest() == row.get("sha256")
            matches = matches and len(content) == row.get("size_bytes")
        except OSError:
            matches = False
        if matches:
            unchanged += 1
        else:
            changed.append(str(target))
            errors.append(f"preservation: frozen file missing or changed: {target}")
    return {"manifest": str(manifest_path.resolve()), "expected_file_count": len(files), "unchanged_file_count": unchanged, "changed_or_missing": changed}


def _dictionary(package: dict, tables: list[dict], errors: list[str]) -> dict:
    dictionary = package.get("data_dictionary", {})
    fields = _rows(dictionary.get("fields")) if isinstance(dictionary, dict) else _rows(dictionary)
    ids = [row.get("id") for row in fields]
    if len(ids) != len(set(ids)):
        errors.append("dictionary: duplicate field ID")
    by_id = {row.get("id"): row for row in fields}
    source = {f"{table['name']}.{column['name']}": column for table in tables for column in _rows(table.get("columns"))}
    physical = [row for row in fields if row.get("context") == "database"]
    physical_ids = {row.get("id") for row in physical}
    expected_ids = {"DATA-" + key for key in source}
    if physical_ids != expected_ids or len(physical) != 60:
        errors.append(f"dictionary: exact 60 source columns required, missing={sorted(expected_ids-physical_ids)}, unexpected={sorted(physical_ids-expected_ids)}")
    for row in physical:
        key = str(row.get("id", ""))[5:]
        col = source.get(key)
        if not col:
            continue
        raw = str(col.get("constraints", "")).upper()
        nullable = "NOT NULL" not in raw and "PRIMARY KEY" not in raw
        required = not nullable and "AUTO_INCREMENT" not in raw
        if row.get("nullable") is not nullable or row.get("required") is not required:
            errors.append(f"dictionary: insert presence/nullability conflicts with source: {key}")
        if row.get("type") != col.get("data_type"):
            errors.append(f"dictionary: source type changed: {key}")
        if row.get("name") != col.get("name") or row.get("table") != key.rsplit(".", 1)[0]:
            errors.append(f"dictionary: physical field identity mismatch: {key}")
        if "insert" not in str(row.get("required_context", "")).lower():
            errors.append(f"dictionary: SQL insert required-context absent: {key}")
        if not row.get("format") or not row.get("omission_policy"):
            errors.append(f"dictionary: format/omission policy absent: {key}")
    cases = _rows(package.get("use_cases"))
    source_inputs = {"classes": package.get("source_models", {}).get("classes", []), "tables": tables}
    expected_context_ids = set()
    computed = {"is_valid", "isValid", "status", "message"}
    for case in cases:
        for direction in ("inputs", "outputs"):
            for field in _rows(case.get(direction)):
                expected_id = f"DATA-{case['id']}.{direction}.{field.get('name')}"
                expected_context_ids.add(expected_id)
                if field.get("data_dictionary_id") != expected_id:
                    errors.append(f"dictionary: {case['id']}.{direction}.{field.get('name')} reference missing or wrong")
                row = by_id.get(expected_id)
                if row is None:
                    errors.append(f"dictionary: use-case parameter absent: {expected_id}")
                    continue
                if row.get("context") != direction or row.get("use_case_id") != case["id"] or row.get("name") != field.get("name"):
                    errors.append(f"dictionary: parameter context mismatch: {expected_id}")
                for flag, default in (("required", True), ("nullable", False)):
                    if not isinstance(row.get(flag), bool) or row.get(flag) != field.get(flag, default):
                        errors.append(f"dictionary: parameter {flag} mismatch: {expected_id}")
                if row.get("type") != field.get("type") or not row.get("format"):
                    errors.append(f"dictionary: parameter type/format mismatch: {expected_id}")
                try:
                    expected_format = canonical_format(case["id"], field, source_inputs)
                except (KeyError, StopIteration) as exc:
                    errors.append(f"dictionary: source format unavailable: {expected_id}: {type(exc).__name__}")
                else:
                    if field.get("format") != expected_format:
                        errors.append(f"dictionary: use-case parameter format conflicts with canonical source format: {expected_id}")
                    if row.get("format") != expected_format:
                        errors.append(f"dictionary: dictionary parameter format conflicts with canonical source format: {expected_id}")
                mappings = row.get("storage_mapping")
                if not isinstance(mappings, list) or any(not isinstance(v, str) or v not in source for v in mappings):
                    errors.append(f"dictionary: invalid physical storage mapping: {expected_id}")
                elif not mappings and not (direction == "outputs" and field.get("name") in computed):
                    errors.append(f"dictionary: unexplained empty storage mapping: {expected_id}")
    actual_context_ids = {r.get("id") for r in fields if r.get("context") in {"inputs", "outputs"}}
    if actual_context_ids != expected_context_ids:
        errors.append("dictionary: request/response dictionary set differs from use cases")
    return {"physical_fields": len(physical), "parameter_fields": len(expected_context_ids), "total_fields": len(fields)}


def _cases_and_ui(package: dict, errors: list[str]) -> dict:
    cases = _rows(package.get("use_cases"))
    by_case = {row.get("id"): row for row in cases}
    if set(by_case) != set(EXPECTED_CASES) or len(cases) != 8:
        errors.append("use cases: exactly eight expected source use cases required")
    for ident, name in EXPECTED_CASES.items():
        if by_case.get(ident, {}).get("name") != name:
            errors.append(f"use cases: source name missing or changed: {ident}")
    for case in cases:
        if not case.get("summary") or not case.get("main_flow") or not case.get("errors"):
            errors.append(f"use cases: detailed logic/error contract missing: {case.get('id')}")
        service = case.get("service", {})
        for key, direction in (("request_fields", "inputs"), ("response_fields", "outputs")):
            names = [row.get("name") for row in _rows(case.get(direction))]
            values = service.get(key, [])
            if not isinstance(values, list) or set(v for v in values if isinstance(v, str)) != set(names) or len(values) != len(names):
                errors.append(f"use cases: {case.get('id')} service {key} differs from declared parameters")
    for ident in ("UC-create-artifact", "UC-categorize-artifact"):
        case = by_case.get(ident, {})
        fields = {row.get("name"): row for row in _rows(case.get("inputs"))}
        if set(fields) != REQUIRED_CREATE | OPTIONAL_CREATE:
            errors.append(f"use cases: {ident} must expose six required and seven optional fields")
        for name in REQUIRED_CREATE:
            if fields.get(name, {}).get("required") is not True or fields.get(name, {}).get("nullable") is not False:
                errors.append(f"use cases: {ident}.{name} must be required/non-nullable")
        for name in OPTIONAL_CREATE:
            if fields.get(name, {}).get("required") is not False or fields.get(name, {}).get("nullable") is not True:
                errors.append(f"use cases: {ident}.{name} must be optional/nullable")
    screens = _rows(package.get("ui", {}).get("screens"))
    if len(screens) != 7 or len({s.get("id") for s in screens}) != 7:
        errors.append("UI: exactly seven distinct screens required")
    coverage = []
    for screen in screens:
        refs = screen.get("use_case_ids", [])
        coverage.extend(refs)
        expected_fields = {f["name"]: f for ref in refs for f in _rows(by_case.get(ref, {}).get("inputs"))}
        fields = _rows(screen.get("fields"))
        if {f.get("name") for f in fields} != set(expected_fields) or len(fields) != len(expected_fields):
            errors.append(f"UI: {screen.get('id')} field coverage differs from linked use cases")
        for field in fields:
            source = expected_fields.get(field.get("name"))
            if source:
                for key in ("required", "nullable", "type"):
                    if field.get(key) != source.get(key):
                        errors.append(f"UI: {screen.get('id')}.{field.get('name')} {key} differs from use case")
        for key in ("actions", "success_feedback", "error_feedback", "navigation"):
            if not screen.get(key):
                errors.append(f"UI: {screen.get('id')} missing {key}")
    if Counter(coverage) != Counter(EXPECTED_CASES.keys()):
        errors.append("UI: every source use case must occur exactly once")
    pair = {"UC-create-artifact", "UC-categorize-artifact"}
    if not any(set(screen.get("use_case_ids", [])) == pair for screen in screens):
        errors.append("UI: Create/Categorize must share one screen")
    return {"use_cases": len(cases), "screens": len(screens)}


def _corrected_design(package: dict, errors: list[str]) -> None:
    classes = {row.get("id"): row for row in _rows(package.get("classes"))}
    tables = {row.get("id"): row for row in _rows(package.get("tables"))}
    for ident in ("CL-structuredtimestamp", "TB-structured-timestamp"):
        row = classes.get(ident, tables.get(ident, {}))
        if not re.search(r"\b1\s*(?:-|–|through|to)\s*9999\b", _text(row)):
            errors.append(f"corrected design: year 1-9999 absent: {ident}")
        if re.search(r"\b(?:1900|1970|9998)\s*(?:-|–|through|to)\s*(?:2100|9999)\b", _text(row)):
            errors.append(f"corrected design: conflicting legacy year range: {ident}")
    for ident in sorted(NULLABLE_CLASSES):
        row = classes.get(ident, {})
        if not row or "nullable" not in _text(row.get("invariants", [])).lower():
            errors.append(f"corrected design: nullable metadata invariant absent: {ident}")
        nullable_name = NULLABLE_CLASSES[ident].lower()
        relevant_methods = [method for method in _rows(row.get("methods"))
                            if nullable_name in str(method.get("name", "")).lower()
                            or nullable_name in {str(p).split(":", 1)[0].lower() for p in method.get("parameters", [])}]
        if any(_rejects_nullable_value(method.get(key, [])) for method in relevant_methods for key in ("logic", "errors")):
            errors.append(f"corrected design: nullable metadata still rejected: {ident}")
    link = classes.get("CL-traceabilitylink", {})
    methods = {m.get("name"): m for m in _rows(link.get("methods"))}
    for name, expected in (("getKind", "TraceLinkKind"), ("getStatus", "TraceStatus")):
        if methods.get(name, {}).get("returns") != expected:
            errors.append(f"corrected design: {name} must return {expected}")
    for name, expected in (("setKind", "TraceLinkKind"), ("setStatus", "TraceStatus")):
        if not any(expected in str(value) for value in methods.get(name, {}).get("parameters", [])):
            errors.append(f"corrected design: {name} must accept {expected}")
    for ident in ("REQ-023", "REQ-040"):
        entry = package.get("traceability", {}).get(ident, {})
        if entry.get("coverage") != "partial" or not entry.get("gap"):
            errors.append(f"traceability: remaining partial coverage must be disclosed: {ident}")


def _sql(package: dict, tables: list[dict], record: dict, errors: list[str]) -> dict:
    sql = package.get("database", {}).get("sql", "")
    if package.get("database", {}).get("dialect", "").lower() != "sqlite":
        errors.append("SQL: executable dialect must be declared SQLite")
    if not sql:
        errors.append("SQL: full SQL missing")
        return {}
    counts = {"table_count": len(tables), "column_count": sum(len(_rows(t.get("columns"))) for t in tables),
              "foreign_key_count": sum(bool(FK.search(str(c.get("constraints", "")))) for t in tables for c in _rows(t.get("columns")))}
    if counts != {"table_count": 19, "column_count": 60, "foreign_key_count": 23}:
        errors.append(f"SQL: expected 19 source tables, 60 columns and 23 FKs, got {counts}")
    if record.get("status") != "PASS" or any(record.get(k) != value for k, value in counts.items()):
        errors.append("SQL: recorded verification does not confirm exact source schema counts")
    try:
        with sqlite3.connect(":memory:") as conn:
            conn.set_authorizer(lambda action, _a, _b, _db, _source: sqlite3.SQLITE_DENY if action in {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH} else sqlite3.SQLITE_OK)
            conn.executescript(sql)
            actual_tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if actual_tables != {t["name"] for t in tables}:
                errors.append("SQL: executed table set differs from source")
            if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                errors.append("SQL: foreign key enforcement disabled")
            actual_fk_count = 0
            for table in tables:
                table_name = table["name"]
                actual_columns = list(conn.execute(f"PRAGMA table_info({_quote(table_name)})"))
                columns = _rows(table.get("columns"))
                if [r[1] for r in actual_columns] != [c["name"] for c in columns]:
                    errors.append(f"SQL: columns differ: {table_name}")
                by_name = {row[1]: row for row in actual_columns}
                expected_fks = set()
                for column in columns:
                    flags = str(column.get("constraints", "")).upper()
                    actual = by_name.get(column["name"])
                    if actual is None:
                        continue
                    primary = "PRIMARY KEY" in flags
                    automatic = "AUTO_INCREMENT" in flags
                    not_null = "NOT NULL" in flags or primary
                    if bool(actual[3] or (automatic and actual[5])) != not_null or bool(actual[5]) != primary:
                        errors.append(f"SQL: null/primary-key semantics differ: {table_name}.{column['name']}")
                    expected_type = "INTEGER" if automatic else column["data_type"].upper()
                    if actual[2].upper() != expected_type:
                        errors.append(f"SQL: column type differs: {table_name}.{column['name']}")
                    target = FK.search(str(column.get("constraints", "")))
                    if target:
                        expected_fks.add((column["name"], *target.groups()))
                actual_fks = {(r[3], r[2], r[4]) for r in conn.execute(f"PRAGMA foreign_key_list({_quote(table_name)})")}
                actual_fk_count += len(actual_fks)
                if actual_fks != expected_fks:
                    errors.append(f"SQL: FK targets differ: {table_name}")
            if actual_fk_count != 23:
                errors.append("SQL: executed FK count differs from 23")
            probes = []
            for values, expected in (((1, 1, 1, 0, 0), True), ((9999, 12, 31, 23, 59), True), ((2000, 2, 29, 12, 0), True),
                                     ((0, 1, 1, 0, 0), False), ((10000, 1, 1, 0, 0), False), ((1900, 2, 29, 12, 0), False), ((2026, 4, 31, 0, 0), False)):
                conn.execute("SAVEPOINT date_probe")
                accepted = True
                try:
                    conn.execute('INSERT INTO "structured_timestamp" ("Year","Month","Day","Hour","Minute") VALUES (?,?,?,?,?)', values)
                except sqlite3.IntegrityError:
                    accepted = False
                finally:
                    conn.execute("ROLLBACK TO date_probe")
                    conn.execute("RELEASE date_probe")
                probes.append({"components": list(values), "expected_accept": expected, "accepted": accepted})
                if accepted != expected:
                    errors.append(f"SQL: approved calendar boundary not enforced: {values}")
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or list(conn.execute("PRAGMA foreign_key_check")):
                errors.append("SQL: SQLite integrity checks failed")
            return {**counts, "actual_foreign_key_count": actual_fk_count, "execution": "fresh in-memory SQLite database", "calendar_probes": probes}
    except (sqlite3.Error, ValueError, TypeError) as exc:
        errors.append(f"SQL: independent execution failed: {type(exc).__name__}: {exc}")
        return counts


def _renders(run: Path, package: dict, manifest: dict, errors: list[str]) -> dict:
    def asset(value: object, label: str, suffix: str | None = None) -> None:
        if not isinstance(value, str):
            errors.append(f"render: {label} path missing")
            return
        target = _path(value, run)
        if not target.is_file() or not target.stat().st_size:
            errors.append(f"render: {label} file missing/empty: {target}")
            return
        if suffix and target.suffix.lower() != suffix:
            errors.append(f"render: {label} wrong file extension")
    for key in ("sqlite_sql", "mysql_sql", "sql_verification_file"):
        asset(manifest.get(key), key)
    if isinstance(manifest.get("sqlite_sql"), str):
        sql_path = _path(manifest["sqlite_sql"], run)
        if sql_path.is_file() and sql_path.read_text(encoding="utf-8") != package.get("database", {}).get("sql"):
            errors.append("render: rendered SQLite SQL differs from package SQL")
    component = manifest.get("component_diagram", {})
    for kind in ("overview", "interfaces"):
        for extension in ("png", "svg"):
            asset(component.get(kind, {}).get(extension), f"component {kind} {extension}", "." + extension)
    screens = _rows(package.get("ui", {}).get("screens"))
    rendered = _rows(manifest.get("ui_wireframes"))
    if {row.get("id") for row in rendered} != {row.get("id") for row in screens} or len(rendered) != 7:
        errors.append("render: exactly seven matching UI wireframes required")
    by_screen = {row.get("id"): row for row in screens}
    for row in rendered:
        for extension in ("png", "svg"):
            asset(row.get(extension), str(row.get("id")) + " " + extension, "." + extension)
        if row.get("use_case_ids") != by_screen.get(row.get("id"), {}).get("use_case_ids"):
            errors.append(f"render: UI coverage differs for {row.get('id')}")
    return {"ui_wireframes": len(rendered), "component_visuals": 4}


def _lineage(run: Path, package: dict, errors: list[str], warnings: list[str]) -> dict:
    lineage = package.get("lineage", {})
    if not lineage.get("baseline") or not lineage.get("baseline_sha256"):
        errors.append("lineage: saved baseline identity/hash absent")
    elif not Path(lineage["baseline"]).is_file():
        errors.append("lineage: saved baseline file missing")
    elif sha256(Path(lineage["baseline"]).read_bytes()).hexdigest() != lineage["baseline_sha256"]:
        errors.append("lineage: saved baseline hash changed")
    for key in ("fresh_agent_sections", "retained_with_recorded_corrections", "deterministic_projections", "transformations"):
        if not lineage.get(key):
            errors.append(f"lineage: explicit authorship category missing: {key}")
    if not {"architecture", "use_cases", "field_policy", "ui", "agent_review"} <= set(lineage.get("fresh_agent_sections", [])):
        errors.append("lineage: refreshed Agent sections not completely identified")
    if not {"classes", "table narratives", "test obligations"} <= set(lineage.get("retained_with_recorded_corrections", [])):
        errors.append("lineage: inherited sections must not be described as fresh model output")
    if not {"data_dictionary", "database SQL", "diagrams", "wireframes"} <= set(lineage.get("deterministic_projections", [])):
        errors.append("lineage: deterministic projections must not be described as model authored")
    task_names = ["architecture", *EXPECTED_CASES, "field_policy", "ui", "consistency_review"]
    accepted_evidence = []
    for name in task_names:
        record = _read(run / "tasks" / f"{name}.record.json", errors)
        if record.get("status") != "PASS" or not record.get("fingerprint") or record.get("producer") != "Real local CrewAI Design Agent":
            errors.append(f"lineage: successful real Agent task evidence missing: {name}")
        if not (run / "tasks" / f"{name}.json").is_file():
            errors.append(f"lineage: accepted task output missing: {name}")
        responses = list((run / "inference").glob(f"{name}.attempt*.response.json"))
        if not responses:
            errors.append(f"lineage: local inference response missing: {name}")
        accepted = list((run / "inference").glob(f"{name}.attempt{record.get('attempt')}.call*.response.json"))
        if not accepted:
            errors.append(f"lineage: accepted attempt inference missing: {name}")
        for response_path in accepted:
            response = _read(response_path, errors)
            request_path = response_path.with_name(response_path.name.replace(".response.json", ".request.json"))
            request = _read(request_path, errors)
            if not response.get("done") or not str(response.get("response", "")).strip():
                errors.append(f"lineage: accepted attempt has no completed model answer: {name}")
            if not str(request.get("model", "")).lower().startswith("deepseek") or not request.get("raw"):
                errors.append(f"lineage: native DeepSeek request evidence missing: {name}")
            if request.get("format") != "json" and not isinstance(request.get("format"), dict):
                errors.append(f"lineage: native JSON or JSON-schema grammar missing: {name}")
            task_path = run / "tasks" / f"{name}.json"
            task_value = _read(task_path, errors)
            try:
                model_value = json.loads(response.get("response", ""))
            except (ValueError, TypeError):
                errors.append(f"lineage: accepted model answer is not a JSON object: {name}")
            else:
                if model_value != task_value:
                    errors.append(f"lineage: accepted task differs from saved model answer: {name}")
            accepted_evidence.append({"task": name, "attempt": record.get("attempt"),
                                      "request_sha256": sha256(request_path.read_bytes()).hexdigest() if request_path.is_file() else None,
                                      "response_sha256": sha256(response_path.read_bytes()).hexdigest(),
                                      "accepted_task_sha256": sha256(task_path.read_bytes()).hexdigest() if task_path.is_file() else None})
    response_count = len(list((run / "inference").glob("*.response.json")))
    completion = _read(run / "completion.json", errors)
    validation = _read(run / "validation_report.json", errors)
    for label, record in (("completion", completion), ("validation", validation)):
        if record.get("status") != "PASS":
            errors.append(f"lineage: {label} gate not PASS")
    if completion.get("real_model_calls") != response_count or validation.get("real_model_call_count") != response_count:
        errors.append("lineage: recorded local inference count differs from saved responses")
    if completion.get("application_test_execution") is not False or completion.get("cross_group_work") is not False:
        errors.append("lineage: own-group scope/application-execution limitation must be explicit")
    warnings.extend(["REQ-023 remains partial: no stakeholder management workflow in the supplied use cases.",
                     "REQ-040 remains partial: evidence modification attribution is not modeled.",
                     "SQL validation covers SQLite DDL/schema/calendar checks; application services, frontend and MySQL deployment were not executed.",
                     "Agent self-review is separate from the author/human-Codex evaluation; final report visual QA is a separate gate."])
    return {"local_model_responses": response_count, "expected_accepted_tasks": len(task_names), "authorship_explicit": bool(lineage), "accepted_task_evidence": accepted_evidence}


def verify(run_dir: str | Path, preservation_manifest: str | Path = DEFAULT_PRESERVATION) -> dict:
    """Return independent evidence/errors/warnings without modifying any file."""
    run = Path(run_dir).resolve()
    errors: list[str] = []
    warnings: list[str] = []
    package = _read(run / "design_handoff.json", errors)
    tables = _rows(package.get("source_models", {}).get("tables"))
    sql_record = _read(run / "sql_verification.json", errors)
    manifest = _read(run / "render_manifest.json", errors)
    evidence = {"preservation": _preserved(Path(preservation_manifest), errors)}
    if package.get("schema_version") != "design.instructor.20261016.v2":
        errors.append("package: instructor v2 contract absent")
    requirements = _rows(package.get("requirements"))
    if not requirements or any(r.get("requirement_type") != "FR" for r in requirements):
        errors.append("package: Design business requirement input must contain only classified FRs")
    try:
        evidence["dictionary"] = _dictionary(package, tables, errors)
        evidence["coverage"] = _cases_and_ui(package, errors)
        _corrected_design(package, errors)
        evidence["sql"] = _sql(package, tables, sql_record, errors)
        evidence["renders"] = _renders(run, package, manifest, errors)
        evidence["lineage"] = _lineage(run, package, errors, warnings)
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"Malformed delivery structure: {type(exc).__name__}: {exc}")
    return {"status": "FAIL" if errors else "PASS", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "scope": "Own-group Design delivery; independent completeness/preservation checks, not cross-group integration or application execution",
            "run_dir": str(run), "errors": errors, "warnings": warnings, "evidence": evidence}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--preservation-manifest", type=Path, default=DEFAULT_PRESERVATION)
    args = parser.parse_args()
    result = verify(args.run_dir, args.preservation_manifest)
    destination = args.run_dir / "delivery_verification.json"
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "errors": len(result["errors"]), "warnings": len(result["warnings"]), "output": str(destination.resolve())}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
