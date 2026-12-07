"""Offline delivery projection from saved code and independent test evidence.

This author-written reporting module never imports generated business modules,
connects to a database, executes SQL or dispatches any Agent. It distinguishes
function execution evidence from complete correctness or real SQL Server proof.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from typing import Any
import xml.etree.ElementTree as ET

from .legacy_v3_contracts import DESIGN_VERSION, FR_FUNCTIONS, TASKS, UC_FUNCTIONS


PROJECT_ROOT = Path(__file__).resolve().parents[3]
OFFLINE_LIMIT = (
    "Passing is limited to saved static checks and actual generated-function "
    "execution in independent passed offline tests using Python/recording doubles. "
    "It is not SQL Server execution, catalog verification, exhaustive correctness "
    "or a completed Test Agent stage."
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path, default: Any = None) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    path.write_text(value, encoding="utf-8", newline="\n")


def _passed(record: dict) -> bool:
    status = str(record.get("status", "")).upper()
    return status in {"PASS", "PASSED", "VERIFIED", "SUCCESS", "OK"} or any(
        record.get(key) is True for key in ("valid", "passed", "verified", "all_unchanged")
    )


def _metadata(name: str, tests: dict) -> dict:
    if isinstance(tests.get(name), dict):
        return tests[name]
    # Read constants without importing the test module or generated application.
    source = PROJECT_ROOT / "tests/coding/test_generated_app.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    variable = name.upper()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == variable for target in node.targets
        ):
            return ast.literal_eval(node.value)
    return {}


def _framework_boundary_incident(run: Path) -> dict | None:
    """Keep a recorded historical violation visible across later test passes."""
    reference = "validation/framework_boundary_incident.json"
    path = run / reference
    previous = _json(run / "delivery_report.json", {}).get("framework_boundary_incident")
    if not path.is_file() and not previous:
        return None
    details = _json(path, {}) if path.is_file() else previous.get("details", {})
    return {
        "record_reference": reference,
        "record_sha256": _sha(path) if path.is_file() else None,
        "record_missing": not path.is_file(),
        "historical_boundary_compliance": "FAILED_RECORDED",
        "historical_deviation_cleared": False,
        "corrected_pipeline_status": details.get("corrected_pipeline_status", "NOT_YET_VERIFIED"),
        "summary": (
            "Earlier real generation used CrewAI 1.15.21's default SQLite task-output storage, "
            "whose default initialization and task-log read/write SQLite operations violated "
            "the explicit prohibition on all database operations. The incident is permanently "
            "recorded; later passing tests do not make the historical run compliant. "
            "Exact operation counts and whether deletion occurred were not instrumented. "
            "Application business database and SQL Server operations remain NOT_RUN. "
            "Investigation used source/filesystem evidence without opening or deleting a database."
        ),
        "details": details,
    }


def _boundary_disclosure(report: dict) -> str:
    incident = report.get("framework_boundary_incident")
    if not incident:
        return ""
    correction = (
        "The Code Agent source now replaces the Crew task-output handler with a list-only "
        "in-memory handler before Crew construction and disables memory. The corrected pipeline "
        "regression and actual generation probe passed."
        if incident["corrected_pipeline_status"] == "PASS" else
        "The corrective pipeline has not yet passed all required verification; see the incident record."
    )
    return ("Historical boundary deviation — **FAILED_RECORDED**. " + incident["summary"] + " " + correction +
            " See `" + incident["record_reference"] + "`. Current deliverable validation is separate "
            "from historical boundary compliance.\n\n")


def _test_function(nodeid: str) -> str:
    return nodeid.rsplit("::", 1)[-1].split("[", 1)[0]


def _outcomes(run: Path, tests: dict, execution: dict) -> tuple[set[str], set[str]]:
    passed = set(tests.get("passed_nodeids", []))
    failed = set(tests.get("failed_nodeids", []))
    passed.update(key for key, value in execution.get("test_outcomes", {}).items() if value == "passed")
    failed.update(key for key, value in execution.get("test_outcomes", {}).items() if value == "failed")
    xml_path = run / "validation/pytest.xml"
    if xml_path.is_file():
        for case in ET.parse(xml_path).iter("testcase"):
            name = case.get("name", "")
            module = case.get("classname", "").replace(".", "/")
            candidate = module + ".py::" + name
            candidates = [key for key in execution.get("test_functions", {})
                          if key.rsplit("::", 1)[-1] == name
                          and (not module or key.split("::", 1)[0].removesuffix(".py").endswith(module))]
            targets = candidates or [candidate]
            if case.find("failure") is not None or case.find("error") is not None:
                failed.update(targets)
            elif case.find("skipped") is None:
                passed.update(targets)
    return passed, failed


def _definitions(package: Path) -> dict:
    result = {}
    for path in sorted(package.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        lines = source.splitlines(keepends=True)

        def visit(nodes, prefix=""):
            for node in nodes:
                if isinstance(node, ast.ClassDef):
                    visit(node.body, prefix + node.name + ".")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qualified = prefix + node.name
                    segment = "".join(lines[node.lineno - 1:node.end_lineno])
                    result[(path.name, qualified)] = {
                        "file": "application/traceability_app/" + path.name,
                        "qualified_name": qualified,
                        "definition_line": node.lineno,
                        "end_line": node.end_lineno,
                        "source_sha256": hashlib.sha256(segment.encode("utf-8")).hexdigest(),
                        "execution_key": "traceability_app/" + path.name + ":" + qualified,
                    }
        visit(tree.body)
    return result


def _execution_evidence(function: dict | None, linked: list[str], execution: dict,
                        passed: set[str], failed: set[str]) -> dict:
    calls = execution.get("test_functions", {})
    relevant = {key: value for key, value in calls.items() if _test_function(key) in linked}
    observed = {_test_function(key) for key in relevant}
    executed = []
    if function:
        keys = {function["execution_key"], Path(function["file"]).name + ":" + function["qualified_name"]}
        executed = [key for key, values in relevant.items()
                    if key in passed and keys.intersection(values)]
    failed_linked = sorted(key for key in failed if _test_function(key) in linked)
    missing = sorted(set(linked) - observed)
    return {
        "linked_test_functions": linked,
        "passed_linked_test_cases": sorted(key for key in relevant if key in passed),
        "failed_linked_test_cases": failed_linked,
        "unobserved_linked_test_functions": missing,
        "function_executed_in_passed_linked_tests": sorted(executed),
        "actual_execution_observed": bool(executed),
        "status": "PASS" if function and executed and linked and not failed_linked and not missing else "INCOMPLETE",
        "scope": OFFLINE_LIMIT,
    }


def _records(raw: Any) -> dict:
    if isinstance(raw, dict):
        if isinstance(raw.get("records"), list):
            raw = raw["records"]
        else:
            return raw
    if isinstance(raw, list):
        return {str(item.get("module", item.get("name", index))).removesuffix(".py"): item
                for index, item in enumerate(raw) if isinstance(item, dict)}
    return {}


def _lineage(module: str, package: Path, records: dict) -> dict:
    module = Path(module.replace("\\", "/")).name
    name = module.removesuffix(".py")
    record = records.get(name, records.get(module, {}))
    if not isinstance(record, dict) or not record:
        return {"record_reference": None, "status": "NO_MODEL_RECORD", "scope": "Infrastructure/projection or unresolved lineage"}
    attempts = record.get("attempts", [])
    selected = record.get("selected_attempt")
    chosen = next((item for item in attempts if item.get("attempt") == selected), {})
    expected = chosen.get("candidate_sha256")
    path = package / module
    actual = _sha(path) if path.is_file() else None
    run = package.parents[1]
    candidate_path = run / "generation" / f"{name}.attempt{int(selected or 0):02d}.candidate.py"
    candidate_retained = candidate_path.is_file() and _sha(candidate_path) == expected
    repairs = []
    invalid_repairs = []
    for repair_path in sorted((run / "generation/author_repairs").glob("*.json")):
        repair = _json(repair_path, {})
        if not isinstance(repair, dict) or Path(str(repair.get("module", "")).replace("\\", "/")).name.removesuffix(".py") != name:
            continue
        errors = []
        if repair.get("origin") != "Author code correction" or not repair.get("reason"):
            errors.append("Author correction origin and nonempty reason are required")
        for field, digest_field in (("before_source_path", "before_sha256"), ("after_source_path", "after_sha256")):
            reference = repair.get(field)
            retained = (run / str(reference)).resolve() if reference else None
            if (retained is None or not retained.is_relative_to(run) or not retained.is_file()
                    or _sha(retained) != repair.get(digest_field)):
                errors.append(field + " must reference a retained matching-hash source inside this run")
        projected = {**repair, "record_reference": repair_path.relative_to(run).as_posix()}
        if errors:
            invalid_repairs.append({**projected, "validation_errors": errors})
        else:
            repairs.append(projected)

    def chain(current, seen):
        if current == actual:
            return []
        if current in seen:
            return None
        for repair in repairs:
            if repair.get("before_sha256") == current:
                tail = chain(repair.get("after_sha256"), seen | {current})
                if tail is not None:
                    return [repair, *tail]
        return None

    correction_chain = chain(expected, set()) if expected and actual else None
    verified = candidate_retained and correction_chain is not None
    correction_status = ("RECORDED_CHAIN_VERIFIED" if verified and correction_chain else
                         "NONE" if verified else "UNRESOLVED")
    return {
        "record_reference": "generation/records.json#" + name,
        "selected_attempt": selected,
        "origin": chosen.get("origin"),
        "candidate_sha256": expected,
        "delivered_sha256": actual,
        "candidate_hash_matches_delivered": bool(expected and expected == actual),
        "retained_model_candidate": candidate_path.relative_to(run).as_posix(),
        "retained_model_candidate_hash_matches_record": candidate_retained,
        "final_hash_verified": verified,
        "author_correction_status": correction_status,
        "author_correction_chain": correction_chain or [],
        "other_invalid_author_repair_records": invalid_repairs,
        "annotation_normalization": chosen.get("annotation_normalization"),
        "behavioral_author_corrections": chosen.get("behavioral_author_corrections", []),
        "status": "MATCH" if verified else "UNRESOLVED",
    }


def _cell(value: Any) -> str:
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value)
    return str(value).replace("|", "\\|").replace("\n", " ")


def _markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    return "\n".join([
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *["| " + " | ".join(_cell(value) for value in row) + " |" for row in rows],
    ]) + "\n"


def _test_acceptance_gate(run_dir: Path, test_results: dict, execution: dict,
                          failed_nodeids: set[str] | None = None) -> dict:
    """Bind passing test evidence to the exact current payload and test files.

    This helper only reads files/metadata. It does not import application code,
    run tests, use a model or perform any database operation.
    """
    run = Path(run_dir).resolve()
    errors = []
    if test_results.get("status") != "PASS":
        errors.append("Saved offline test report is not PASS")
    if (test_results.get("exit_code") != 0 or execution.get("exit_status") != 0
            or int(test_results.get("passed", 0)) <= 0
            or int(test_results.get("failed", 0)) != 0 or int(test_results.get("errors", 0)) != 0
            or failed_nodeids):
        errors.append("Test outcome, counts or function-execution session is not a passing run")
    if test_results.get("code_state_unchanged_during_tests") is not True:
        errors.append("Payload and test source stability was not verified during tests")
    for label, boundary in (("saved test report", test_results.get("offline_boundary", {})),
                            ("function execution", execution.get("boundary", {}))):
        if (boundary.get("driver_import_and_sqlite_network_audit_barrier") != "ENFORCED"
                or boundary.get("blocked_events") != []):
            errors.append(label + " lacks an enforced, violation-free offline audit barrier")
    if test_results.get("sql_delivery_binding", {}).get("status") != "PASS":
        errors.append("Delivered SQL/schema artifacts were not bound to the accepted Design before tests")

    def verify_snapshot(values, label, relative_root):
        resolved = {}
        if not isinstance(values, dict) or not values:
            errors.append(label + " snapshot is missing or empty")
            return resolved
        for reference, expected in values.items():
            try:
                path = Path(reference)
                path = (path if path.is_absolute() else relative_root / path).resolve()
                if path in resolved:
                    errors.append(label + " snapshot contains duplicate path aliases: " + str(path))
                resolved[path] = expected
                if not path.is_file() or _sha(path) != expected:
                    errors.append(label + " changed or is missing after the saved tests: " + str(path))
            except (OSError, TypeError, ValueError) as error:
                errors.append(label + " has an invalid snapshot reference: " + str(error))
        return resolved

    payload = verify_snapshot(test_results.get("verified_code_hashes"), "Delivered payload", run)
    package = run / "application/traceability_app"
    current_python = {path.resolve() for path in package.glob("*.py")}
    saved_python = {path for path in payload if path.parent == package and path.suffix == ".py"}
    if not current_python or current_python != saved_python:
        errors.append("Payload snapshot does not cover exactly the current application Python files")
    required_payload = {package / "schema_contract.json", run / "sql/schema.sql", run / "sql/sqlserver_manifest.json"}
    if not required_payload <= set(payload):
        errors.append("Payload snapshot omits a schema-contract or delivered SQL artifact")
    tests = verify_snapshot(test_results.get("verified_test_hashes"), "Offline test source", PROJECT_ROOT)
    suites = test_results.get("suites", [])
    required_suites = {(Path(path) if Path(path).is_absolute() else PROJECT_ROOT / path).resolve() for path in suites}
    if not required_suites or not required_suites <= set(tests):
        errors.append("Test-source snapshot does not cover every selected test suite")
    return {"status": "PASS" if not errors else "FAIL", "errors": sorted(set(errors)),
            "verified_payload_file_count": len(payload), "current_application_python_file_count": len(current_python),
            "verified_test_source_file_count": len(tests),
            "scope": "Exact tested/delivered payload and test-source identity, accepted-Design SQL binding, passing outcome and enforced offline barrier"}


def _copy_behavior_tests(run: Path, design_dir: Path) -> dict:
    destination = run / "test_handoff"
    entries = []
    for name in ("__init__.py", "fakes.py", "test_generated_app.py"):
        source = PROJECT_ROOT / "tests/coding" / name
        target = destination / "tests/coding" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        entries.append({"path": target.relative_to(run).as_posix(), "source": str(source),
                        "sha256": _sha(target), "copied_verbatim": _sha(source) == _sha(target)})
    source = design_dir / "design_handoff.json"
    target = destination / "artifacts/design" / design_dir.name / "design_handoff.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    entries.append({"path": target.relative_to(run).as_posix(), "source": str(source),
                    "sha256": _sha(target), "copied_verbatim": _sha(source) == _sha(target),
                    "purpose": "Read-only accepted Design fixture for the copied business double"})
    _write(destination / "requirements.txt", "pytest>=8.3,<10\n")
    return {"files": entries, "status": "PREPARED_NOT_SENT"}


def build_delivery(run_dir: Path, design_dir: Path, design: dict, static: dict,
                   test_results: dict, preservation: dict) -> dict:
    """Write scoped offline reports and hash manifests from saved evidence only."""
    run = Path(run_dir).resolve()
    baseline = Path(design_dir).resolve()
    package = run / "application/traceability_app"
    definitions = _definitions(package)
    execution = _json(run / "validation/function_execution.json", {})
    records = _records(_json(run / "generation/records.json", {}))
    incident = _framework_boundary_incident(run)
    passed, failed = _outcomes(run, test_results, execution)
    fr_tests = _metadata("fr_tests", test_results)
    uc_tests = _metadata("uc_tests", test_results)
    table_names = {table["design_input_id"]: table["name"] for table in design["database"]["tables"]}
    requirement_rows = {item["requirement_id"]: item for item in design["requirements"]}
    fr_rows = []
    for requirement_id, requirement in sorted(requirement_rows.items()):
        spec = FR_FUNCTIONS.get(requirement_id)
        function = definitions.get(tuple(spec)) if spec else None
        trace = design.get("traceability", {}).get(requirement_id, {})
        evidence = _execution_evidence(function, fr_tests.get(requirement_id, []), execution, passed, failed)
        fr_rows.append({
            "requirement_id": requirement_id,
            "requirement_text": requirement["requirement_text"],
            "primary_function": function,
            "use_case_ids": trace.get("use_case_ids", []),
            "database_tables": [table_names.get(name, name) for name in trace.get("table_ids", [])],
            "database_mapping_scope": "Requirement-level Design relations; a pure primary policy function may perform no direct database I/O",
            "design_test_obligations": trace.get("test_ids", ["TEST-" + requirement_id]),
            "offline_evidence": evidence,
            "source_lineage": _lineage(spec[0], package, records) if spec else None,
            "status": evidence["status"],
        })
    uc_rows = []
    for use_case in design["use_cases"]:
        identity = use_case["id"]
        spec = UC_FUNCTIONS.get(identity)
        function = definitions.get(tuple(spec)) if spec else None
        evidence = _execution_evidence(function, uc_tests.get(identity, []), execution, passed, failed)
        uc_rows.append({"use_case_id": identity, "name": use_case["name"],
                        "operation_function": function,
                        "requirement_ids": sorted(key for key, trace in design.get("traceability", {}).items()
                                                  if identity in trace.get("use_case_ids", [])),
                        "offline_evidence": evidence, "status": evidence["status"]})
    _write(run / "fr_implementation.json", {"scope": OFFLINE_LIMIT, "requirements": fr_rows})
    _write(run / "uc_coverage.json", {"scope": OFFLINE_LIMIT, "use_cases": uc_rows})
    _write(run / "fr_implementation.md", "# FR implementation and offline evidence\n\n" + OFFLINE_LIMIT + "\n\n" +
           _markdown_table(["FR", "Actual Python function / definition line", "Use cases", "Related tables", "Evidence"], [
               [item["requirement_id"], (f"{item['primary_function']['file']}:{item['primary_function']['definition_line']} "
                                          f"({item['primary_function']['qualified_name']})") if item["primary_function"] else "MISSING",
                item["use_case_ids"], item["database_tables"],
                f"{item['status']}; {len(item['offline_evidence']['function_executed_in_passed_linked_tests'])} passed cases executed the primary function"]
               for item in fr_rows]))
    _write(run / "uc_coverage.md", "# Use-case implementation coverage\n\n" + OFFLINE_LIMIT + "\n\n" +
           _markdown_table(["Use case", "Actual operation / definition line", "FRs", "Evidence"], [
               [item["use_case_id"], (f"{item['operation_function']['file']}:{item['operation_function']['definition_line']} "
                                       f"({item['operation_function']['qualified_name']})") if item["operation_function"] else "MISSING",
                item["requirement_ids"], item["status"]] for item in uc_rows]))

    copied = _copy_behavior_tests(run, baseline)
    external = []
    reference_roots = [PROJECT_ROOT / "src/traceability_crew/coding", PROJECT_ROOT / "tests/coding"]
    for folder in reference_roots:
        for path in sorted(folder.glob("*.py")):
            external.append({"path": str(path.resolve()), "sha256": _sha(path),
                             "role": "Author-written Code Agent tooling or independent acceptance test; requires the original project environment"})
    sql_manifest_path = run / "sql/sqlserver_manifest.json"
    if not sql_manifest_path.is_file():
        alternatives = [run / "sql/sql_manifest.json", run / "sql/manifest.json", run / "sql_manifest.json"]
        sql_manifest_path = next((path for path in alternatives if path.is_file()), sql_manifest_path)
    sql_manifest = _json(sql_manifest_path, {})
    design_digest = _sha(baseline / "design_handoff.json")
    handoff = {
        "contract": "CodeToTestHandoff/1.0", "status": "PREPARED_NOT_SENT",
        "test_agent_implemented": False, "test_agent_dispatched": False,
        "design_version": baseline.name, "design_sha256": design_digest,
        "source_root": "application/traceability_app", "payload_manifest": "file_manifest.json",
        "dependency_manifest": "requirements.txt", "configuration_template": "config.example.env",
        "fr_implementation": "fr_implementation.json", "use_case_coverage": "uc_coverage.json",
        "saved_test_results": "validation/test_results.json",
        "actual_function_execution": "validation/function_execution.json",
        "copied_behavior_tests": copied,
        "tooling_and_test_source_references": external,
        "test_obligations": design["tests"],
        "test_obligation_count": len(design["tests"]),
        "historical_boundary_compliance": "FAILED_RECORDED" if incident else "NO_RECORDED_INCIDENT",
        "framework_boundary_incident": incident,
        "database_operations": "FRAMEWORK_SQLITE_DEVIATION_RECORDED" if incident else "NOT_RUN",
        "handoff_boundary_disclosure": _boundary_disclosure({"framework_boundary_incident": incident}),
        "unexecuted": ["Real SQL Server connection", "T-SQL execution and actual catalog constraints",
                       "Empty-table row-count acceptance", "Lookup initialization", "Real SQL Server business integration",
                       "SQL execution Agent implementation", "Test Agent implementation and code dispatch"],
        "scope": OFFLINE_LIMIT,
    }
    _write(run / "test_agent_handoff.json", handoff)
    _write(run / "requirements.txt", "# Python 3.10-3.13; business logic and reports use the standard library.\n"
           "# Optional future SQL Server runtime dependency; no installation or connection was performed.\npyodbc>=5,<6\n")
    _write(run / "config.example.env", "# Template only. Keep credentials outside source control. No target is configured.\n"
           "TRACEABILITY_SQL_SERVER=\nTRACEABILITY_SQL_DATABASE=\nTRACEABILITY_SQL_DRIVER=ODBC Driver 18 for SQL Server\n"
           "TRACEABILITY_SQL_AUTHENTICATION=windows\nTRACEABILITY_SQL_USERNAME=\nTRACEABILITY_SQL_PASSWORD=\n"
           "TRACEABILITY_SQL_ENCRYPT=true\nTRACEABILITY_SQL_TRUST_SERVER_CERTIFICATE=false\nTRACEABILITY_SQL_TIMEOUT=10\n")

    fr_pass = sum(item["status"] == "PASS" for item in fr_rows)
    uc_pass = sum(item["status"] == "PASS" for item in uc_rows)
    model_modules = {task.module for task in TASKS} | {"storage.py"}
    model_modules.update(Path(str(record.get("module", name)).replace("\\", "/")).name.removesuffix(".py") + ".py"
                         for name, record in records.items() if isinstance(record, dict))
    source_lineages = {module: _lineage(module, package, records) for module in sorted(model_modules)}
    lineage_pass = bool(source_lineages) and all(item["status"] == "MATCH" for item in source_lineages.values())
    test_gate = _test_acceptance_gate(run, test_results, execution, failed)
    tests_pass = test_gate["status"] == "PASS"
    mapping_pass = (len(fr_rows) == 33 and fr_pass == 33 and len(uc_rows) == 12 and uc_pass == 12
                    and len(set(FR_FUNCTIONS.values())) == 33)
    baseline_matches = baseline.name == DESIGN_VERSION and _json(baseline / "design_handoff.json") == design
    preservation_pass = _passed(preservation) and not preservation.get("mismatches")
    artifact_gates_pass = all((mapping_pass, _passed(static), tests_pass, preservation_pass, lineage_pass, baseline_matches))
    incident_correction_verified = not incident or (incident["corrected_pipeline_status"] == "PASS" and not incident["record_missing"])
    if artifact_gates_pass and incident_correction_verified:
        status = "OFFLINE_DELIVERABLE_VALIDATED_WITH_BOUNDARY_DEVIATION" if incident else "OFFLINE_ACCEPTANCE_PASSED"
    else:
        status = "OFFLINE_ACCEPTANCE_INCOMPLETE"
    report = {
        "status": status, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": OFFLINE_LIMIT, "design_version": baseline.name, "design_sha256": design_digest,
        "historical_boundary_compliance": "FAILED_RECORDED" if incident else "NO_RECORDED_INCIDENT",
        "framework_boundary_incident": incident,
        "current_deliverable_gates_pass": artifact_gates_pass,
        "database_operations": "FRAMEWORK_SQLITE_DEVIATION_RECORDED" if incident else "NOT_RUN",
        "design_baseline_matches_expected_version": baseline_matches,
        "functional_requirements": {"total": len(fr_rows), "offline_evidence_passed": fr_pass,
                                    "distinct_primary_functions": len(set(FR_FUNCTIONS.values()))},
        "use_cases": {"total": len(uc_rows), "offline_evidence_passed": uc_pass},
        "test_results": {key: value for key, value in test_results.items()
                         if key not in {"fr_tests", "uc_tests", "passed_nodeids"}},
        "test_acceptance_gate": test_gate,
        "static_validation": static, "historical_preservation": preservation,
        "source_lineage": source_lineages,
        "source_lineage_all_hash_chains_verified": lineage_pass,
        "all_delivered_modules_equal_selected_model_candidates": all(
            item.get("candidate_hash_matches_delivered", False) for item in source_lineages.values()),
        "sql_server": {"connection": "NOT_RUN", "ddl_execution": "NOT_RUN", "catalog_verification": "NOT_RUN",
                       "empty_tables": "NOT_RUN", "lookup_initialization": "NOT_RUN", "business_integration": "NOT_RUN",
                       "logical_table_count": len(design["database"]["tables"]),
                       "logical_column_count": sum(len(table["columns"]) for table in design["database"]["tables"]),
                       "dialect_projection": sql_manifest},
        "test_agent": {"implemented": False, "dispatch": "NOT_SENT", "handoff": "test_agent_handoff.json"},
        "sql_execution_agent": "NOT_IMPLEMENTED",
        "all_requirements_fully_met_in_real_environment": "NOT_CLAIMED",
        "remaining": handoff["unexecuted"],
    }
    generated = all(item["primary_function"] for item in fr_rows) and all(item["operation_function"] for item in uc_rows)
    _write(run / "completion.json", {"status": status, "code_agent": "IMPLEMENTED", "python_generation": "COMPLETED" if generated else "INCOMPLETE",
                                    "offline_validation": "PASS" if mapping_pass and tests_pass and _passed(static) else "INCOMPLETE",
                                    "database_operations": "FRAMEWORK_SQLITE_DEVIATION_RECORDED" if incident else "NOT_RUN",
                                    "application_business_database_operations": "NOT_RUN", "sql_server_operations": "NOT_RUN",
                                    "historical_boundary_compliance": "FAILED_RECORDED" if incident else "NO_RECORDED_INCIDENT",
                                    "framework_boundary_incident": incident,
                                    "test_agent_dispatch": "NOT_SENT", "scope": OFFLINE_LIMIT})
    _write(run / "delivery_report.json", report)
    _write(run / "README.md", _readme(run, baseline, report))
    _write(run / "DELIVERY.md", _summary(report))
    files = []
    for path in sorted(run.rglob("*")):
        if (not path.is_file() or path.name == "file_manifest.json" or path.suffix in {".pyc", ".zip"}
                or any(part in {"__pycache__", ".pytest_cache"} for part in path.parts)):
            continue
        relative = path.relative_to(run).as_posix()
        entry = {"path": relative, "sha256": _sha(path), "size_bytes": path.stat().st_size,
                 "authorship": _authorship(relative, records)}
        if relative.startswith("application/traceability_app/") and path.name in source_lineages:
            lineage = source_lineages[path.name]
            entry["source_lineage_reference"] = "delivery_report.json#/source_lineage/" + path.name
            entry["author_correction_status"] = lineage.get("author_correction_status")
            if lineage.get("author_correction_status") == "RECORDED_CHAIN_VERIFIED":
                entry["authorship"] = "Local model candidate followed by separately retained, hash-chain-verified author code corrections"
        files.append(entry)
    _write(run / "file_manifest.json", {"algorithm": "SHA-256", "scope": "All current delivery/audit files except this self-referential manifest, caches and future archives",
                                      "self_hash_included": False, "files": files})
    return report


def _authorship(path: str, records: dict) -> str:
    if path.startswith("application/traceability_app/") and path.endswith(".py"):
        name = Path(path).stem
        return "Local model candidate with recorded normalization/repairs" if name in records else "Author-written infrastructure/projection"
    if path.startswith("generation/") or path.startswith("inference/"):
        return "Retained generation/audit evidence; see per-attempt origin"
    if path.startswith("test_handoff/tests/"):
        return "Verbatim author-written independent offline acceptance test/double"
    if "test_handoff/artifacts/design/" in path:
        return "Verbatim frozen Design fixture; original unchanged"
    return "Author-written or deterministically projected artifact/evidence"


def _readme(run: Path, baseline: Path, report: dict) -> str:
    return f"""# Code Agent offline delivery

Status: **{report['status']}**. Accepted Design: `{baseline.name}`; SHA-256 `{report['design_sha256']}`.

{_boundary_disclosure(report)}
{OFFLINE_LIMIT}

## Contents and provenance

- `application/traceability_app`: initial Python drafts generated by the real local CrewAI/Ollama DeepSeek Code Agent, followed by recorded author corrections of syntax, interfaces and business behavior. Shared infrastructure and the facade are author-written. This delivery does not claim that the model alone produced correct code. `generation/records.json` retains model attempts and `generation/author_repairs` retains every author correction with before/after sources and hashes; prompts, raw responses and inference records are preserved.
- `sql/schema.sql`: deterministic SQL Server projection of the accepted logical model, never executed. Read its SQL manifest for physical dialect helpers and outstanding server checks; logical fields remain the Design fields. Computed helper columns are physical adapter details.
- `fr_implementation.json` / `.md`: 33 dedicated primary functions, actual source lines, linked use cases/tables and passed-test execution evidence.
- `uc_coverage.json` / `.md`: 12 use cases mapped to actual application operations. Categorize Artifact shares the approved creation operation.
- `validation`: saved static/pytest/function-execution evidence. These checks were run by the development workflow; no Test Agent has been implemented or dispatched.
- `test_agent_handoff.json` and `file_manifest.json`: obligations, pending work, code hashes and a prepared **not sent** handoff.

## Offline use and verification

Python 3.10-3.13 is required. Business logic uses the standard library. `requirements.txt` lists pyodbc solely for a future SQL Server runtime; no driver/database is required for the copied offline behavior suite. Install test dependencies in a suitable environment if needed, then set `PYTHONPATH` to this delivery's `application` directory and run:

```text
python -m pytest test_handoff/tests/coding/test_generated_app.py -q
```

The copied suite and dictionary fake are verbatim and have their own byte-identical Design fixture. They perform no database/SQL operations. Original storage-recording, DDL-projection and Code Agent tooling checks are referenced with absolute paths and hashes in the handoff; they require the original project environment at `{PROJECT_ROOT}`. Do not run the historical full project suite for this offline stage because some older Design tests execute SQLite.

The public entry point is `traceability_app.Application(repo, clock=None, id_factory=None)`. Inject a business repository double for offline work. No executable GUI, deletion workflow or complete evidence history is included.

## Deferred SQL Server setup

`config.example.env` is an empty configuration template; nothing loads or connects automatically. `SQLServerConfig.from_env()` reads `TRACEABILITY_SQL_*` configuration when explicitly called. Keep passwords outside code/reports. Server/instance, database, authentication and driver must be decided for the future environment.

The generated explicit connection factory and repository are future runtime capabilities, not a SQL execution Agent. **Do not call the connection factory or execute scripts in this offline stage.** Real connection, DDL execution, catalog/row-count verification and SQL integration are all `NOT_RUN`. Empty-table acceptance must precede any independent lookup initialization. No initialization was performed.

## Remaining work

Prepare the actual SQL Server target and obtain stage authorization; validate server syntax/catalog/Unicode semantics and empty tables; perform independent approved lookup initialization; run real business integration. SQL execution Agent and Test Agent implementation/dispatch remain outside this delivery. The presence of all functions and passed offline cases is not a claim that every behavior has been exhaustively proved.
"""


def _summary(report: dict) -> str:
    counts = report["functional_requirements"]
    use_cases = report["use_cases"]
    return f"""# Offline delivery result

**{report['status']}**

{_boundary_disclosure(report)}
- FRs with actual primary-function execution in linked passed offline cases: **{counts['offline_evidence_passed']}/{counts['total']}**.
- Use cases with actual operation execution in linked passed offline cases: **{use_cases['offline_evidence_passed']}/{use_cases['total']}**.
- Retained model-candidate and author-repair hash chains verified: **{report['source_lineage_all_hash_chains_verified']}**. Delivered modules byte-identical to selected candidates: **{report['all_delivered_modules_equal_selected_model_candidates']}**; separately recorded author corrections explain any difference.
- Historical preservation evidence is retained in `delivery_report.json`.
- SQL Server connection, DDL/DML, catalog checks, empty-table acceptance, initialization and real integration: **NOT_RUN**.
- Test Agent: **not implemented; handoff prepared, NOT_SENT**. SQL execution Agent: **not implemented**.

{OFFLINE_LIMIT}

Review `README.md`, `fr_implementation.md`, `uc_coverage.md`, `delivery_report.json`, `generation/records.json` and `test_agent_handoff.json` for the exact scope and remaining work. `file_manifest.json` hashes current deliverables/audit files and deliberately excludes itself to avoid a circular self-hash.
"""
