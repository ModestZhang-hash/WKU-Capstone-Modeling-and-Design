"""Design-only coding-readiness revision with audited local inference.

This entry point never generates application code or executable DDL and never
opens a database. Historical runners and published outputs remain unchanged.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from traceability_crew.assignment3.schema_agent import _parse_json
from traceability_crew.config import LocalLLMSettings
from traceability_crew.design.agent import create_design_agent, run_design_task
from traceability_crew.design.inputs import load_design_inputs
from traceability_crew.design.v2_runner import AuditedLocalLLM
from traceability_crew.design.v3_contracts import (
    APPROVED_DECISIONS, CONTRACT_VERSION, data_dictionary_v3,
    prepare_baseline_v3, traceability_v3,
)
from traceability_crew.design.v3_prompts import (
    build_revision_prompt, response_schema, field_policy_candidate, ui_candidate,
)
from traceability_crew.design.v3_validation import validate_v3_package, validate_v3_task


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def normalize_review_ids(value: dict) -> tuple[dict, list[dict]]:
    """Assign review-local identifiers without altering any review assertion.

    Models sometimes repeat a decision identifier as every finding's ID. This
    is report metadata, not a business correction; retain its original value and
    record each deterministic rename alongside the untouched native response.
    """
    result, changes = deepcopy(value), []
    for index, finding in enumerate(result.get("findings", []), 1):
        if not isinstance(finding, dict):
            continue
        ident = f"REVIEW-{index:03d}"
        if finding.get("id") != ident:
            old_id = finding.get("id")
            finding["source_model_id"] = old_id
            finding["id"] = ident
            changes.append({"path": f"findings[{index - 1}].id", "from": old_id, "to": ident,
                            "reason": "Deterministic unique report identifier; observation/severity/recommendation unchanged"})
    for key in ("strengths", "limitations"):
        values = result.get(key)
        if isinstance(values, list) and all(isinstance(v, str) for v in values):
            unique = list(dict.fromkeys(values))
            if values != unique:
                result[key] = unique
                changes.append({"path": key, "from": values, "to": unique,
                                "reason": "Remove exact repeated report strings; no assertion changed or removed semantically"})
    return result, changes


def scope_contract() -> dict:
    return {
        "authority": "Project owner confirmations 1A/2A/3A/4B/5B/6A/7A and authorization for steps 1-3 on 2026-10-19",
        "all_33_functional_requirements": True,
        "stakeholder_operations": ["create", "query", "update"],
        "stakeholder_delete": False,
        "evidence_editable_fields": ["rationale", "notes"],
        "evidence_attribution": "Latest modifier and modification time; retain original creator, recorded time and parent link",
        "full_modification_history": False,
        "sql_execution_agent": "New independent project collaboration agent; design only in this release",
        "database_environment": "Not yet provided; offline implementation and later SQL Server integration are separate future stages",
        "lookup_initialization": "Independent operation strictly after empty-schema acceptance",
        "running_ui": False,
        "current_authorization": ["revise Design Agent", "complete Design Outputs", "static Design consistency acceptance"],
        "not_authorized": ["Code Agent implementation", "application code generation", "executable DDL generation", "database operations"],
    }


def tooling_contract() -> dict:
    return {
        "status": "DESIGN_ONLY",
        "business_requirement_ids": [],
        "roles": {
            "code_agent": {
                "status": "NOT_IMPLEMENTED",
                "responsibilities": [
                    "Validate the versioned Design handoff and all 33 FR mappings",
                    "Generate one identifiable Python function per FR with REQ/UC comments; reuse shared logic",
                    "Generate SQL Server connection logic, T-SQL DDL, implementation tests and the FR/function/UC/table report",
                    "Submit the exact generated DDL to the independent SQL execution agent only in an authorized future stage",
                ],
            },
            "sql_execution_agent": {
                "status": "NOT_IMPLEMENTED",
                "identity": "New project collaboration agent, not the SQL Server built-in job scheduler",
                "responsibilities": [
                    "Validate request identity, target configuration reference, operation and script digest",
                    "Execute the supplied script against the explicitly configured target without rewriting the business schema",
                    "Return correlated object-level success or errors and actual schema/row-count evidence",
                    "Keep empty-schema provisioning and lookup initialization as separate requests",
                ],
            },
        },
        "messages": [
            {
                "type": "DesignHandoff",
                "required_fields": ["request_id", "contract_version", "design_artifact_reference", "design_sha256", "scope_decision_id"],
                "result_fields": ["request_id", "accepted_design_sha256", "mapping_validation", "errors"],
                "error_codes": ["MISSING_REQUIREMENT", "UNKNOWN_USE_CASE", "MISMATCHED_ENTITY", "UNSUPPORTED_SQL_TYPE", "INVALID_CONTRACT"],
            },
            {
                "type": "SQLExecutionRequest",
                "required_fields": ["request_id", "operation", "target_profile_reference", "database_name", "script_reference", "script_sha256", "design_sha256"],
                "operations": ["PROVISION_EMPTY_SCHEMA", "INITIALIZE_LOOKUPS"],
                "result_fields": ["request_id", "operation", "script_sha256", "target_identity", "status", "object_results", "errors", "schema_evidence", "row_counts"],
                "error_codes": ["INVALID_REQUEST", "TARGET_NOT_CONFIGURED", "DIGEST_MISMATCH", "OBJECT_ALREADY_EXISTS", "CONNECTION_FAILED", "EXECUTION_FAILED", "SCHEMA_MISMATCH", "NOT_EMPTY"],
            },
        ],
        "connection_configuration": {
            "status": "DEFERRED_UNTIL_SQL_SERVER_ENVIRONMENT_AVAILABLE",
            "required_before_execution": ["server_or_instance", "database_name", "authentication_mode", "driver", "credential_reference_if_required"],
            "actual_values": None,
            "secrets": "Resolve credentials from configuration references; never include secret values in the design or traceability report",
        },
        "retry_and_failure_policy": [
            "Correlate results with request_id, script digest and target; never treat an uncorrelated receipt as success",
            "For an already completed matching request return its verified receipt; do not execute the script twice blindly",
            "Existing target objects require explicit report/compatibility handling; no automatic destructive reset",
            "Return execution failures without claiming all objects were provisioned; report partial target state explicitly",
        ],
        "lookup_initialization": {
            "status": "SPECIFICATION_ONLY",
            "precondition": "Empty-schema creation was independently accepted and its evidence saved",
            "catalogs": {
                "artifact_type": ["REQUIREMENT_SPEC", "ARCHITECTURE_MODEL", "SOURCE_CODE", "TEST_CASE", "HARDWARE_SPEC", "SIMULATION_OUTPUT", "DOCUMENT", "INTERFACE_DEFINITION"],
                "trace_link_kind": ["SATISFIES", "IMPLEMENTS", "VERIFIES", "DERIVES_FROM", "REFINES", "CONFLICTS_WITH", "DEPENDS_ON"],
                "trace_status": ["PROPOSED", "VALID", "BROKEN", "OBSOLETE"],
            },
            "identity_policy": "Resolve generated integer IDs by unique catalog name; do not assume fixed numbers or overwrite established identities",
            "repeat_policy": "Existing identical entries are retained; add missing approved literals; conflicts are reported",
            "business_rows": "No stakeholder, artifact, link or evidence samples are part of lookup initialization",
        },
        "acceptance_order": ["Design consistency", "future offline implementation", "future SQL Server empty schema", "independent lookup initialization", "future business integration"],
    }


def database_contract(effective: dict) -> dict:
    return {
        "target_dialect": "Microsoft SQL Server",
        "dialect": "Microsoft SQL Server (design target; DDL deferred)",
        "tables": deepcopy(effective["tables"]),
        "sql": None,
        "execution_status": "NOT_RUN",
        "ddl_generation_status": "DEFERRED_TO_CODE_AGENT",
        "semantic_policies": {
            "primary_keys": "All primary-key components are non-null and unique, including composite keys",
            "foreign_keys": "Preserve all original references and the two user-approved evidence-modification references; no cascade deletion is introduced",
            "generated_integer_keys": "Map source auto-increment integer identities to SQL Server identity semantics in the later DDL generator",
            "string_identity_keys": "Keep source string key lengths and documented caller/server ownership; SQL does not generate those keys implicitly",
            "text": "Preserve Unicode text and source character-count limits; the Code Agent must choose adequate SQL Server Unicode storage and enforce those limits without silently shortening the accepted input domain",
            "unbounded_text": "Free-form nullable text has no invented enumeration or source maximum; use a suitable SQL Server large Unicode text representation later",
            "nullable_unique_contact": "Multiple stakeholders may omit contact_id; non-NULL contact_id values are unique. Later SQL Server DDL must use non-NULL filtered uniqueness rather than a plain nullable UNIQUE constraint",
            "contact_comparison": "Non-NULL contact_id equality is exact and case-sensitive; no Unicode normalization, case folding or trimming is added, and empty text is distinct from NULL. Later target comparison/index adaptation must preserve this rule including trailing spaces, rather than relying on SQL Server defaults",
            "timestamp": "StructuredTimestamp retains year 1-9999 and Gregorian date/hour/minute validation; timestamps are server-generated within their owner transaction",
            "evidence_modification_pair": "modified_by_stakeholder_id and ts_modified_at are both NULL before modification and both populated after a successful modification",
            "evidence_immutability": "evidence_id, trace_link_id, created_by_stakeholder_id and ts_recorded_at remain unchanged by evidence modification",
            "patch_presence": "On update, omitted editable fields retain existing values; explicit NULL clears nullable fields; require at least one editable field",
            "transaction": "Related writes commit together before a successful response; any failure rolls back all writes in the operation",
            "initialization": "Do not seed any row during empty-schema acceptance; initialize approved lookup catalogs separately afterwards",
        },
    }


def _task(label: str, kind: str, effective: dict, revised: dict, context: dict,
          agent, llm: AuditedLocalLLM, output: Path, fingerprints: dict) -> dict:
    prompt = build_revision_prompt(kind, effective, revised, context)
    schema = response_schema(kind)
    llm.output_schema = schema
    llm.context_window = 32768 if kind == "consistency_review" else 16384
    prompt_hash = sha256(prompt.encode()).hexdigest()
    key = sha256(json.dumps({"prompt": prompt, "schema": schema, "fingerprints": fingerprints}, sort_keys=True).encode()).hexdigest()
    taskfile = output / "tasks" / f"{label}.json"
    recordfile = output / "tasks" / f"{label}.record.json"
    validation_context = {**context, "inputs": effective}
    if taskfile.exists() and recordfile.exists():
        value = json.loads(taskfile.read_text(encoding="utf-8"))
        record = json.loads(recordfile.read_text(encoding="utf-8"))
        if record.get("logical_prompt_sha256") == prompt_hash and not validate_v3_task(kind, value, validation_context):
            record.setdefault("generation_fingerprint", record["fingerprint"])
            record["revalidated_fingerprint"] = key
            write(recordfile, record)
            print(f"REUSE {label}: identical logical prompt and passing current static validation", flush=True)
            return value
    attempts = [int(p.name.split(".attempt", 1)[1].split(".", 1)[0]) for p in (output / "tasks").glob(f"{label}.attempt*.prompt.txt")]
    errors: list[str] = []
    previous = ""
    normalizations = []
    for attempt in range(max(attempts, default=0) + 1, max(attempts, default=0) + 4):
        llm.task_label = f"{label}.attempt{attempt}"
        request = prompt
        if errors:
            request += "\nCorrect exactly these static validation failures: " + json.dumps(errors) + "\nPrevious response:\n" + previous[:30000]
        promptfile = output / "tasks" / f"{label}.attempt{attempt}.prompt.txt"
        promptfile.parent.mkdir(parents=True, exist_ok=True)
        promptfile.write_text(request, encoding="utf-8")
        print(f"RUN {label} attempt {attempt}", flush=True)
        try:
            previous = run_design_task(agent, request)
            (output / "tasks" / f"{label}.attempt{attempt}.raw.txt").write_text(previous, encoding="utf-8")
            value = _parse_json(previous)
            if kind == "consistency_review":
                value, normalizations = normalize_review_ids(value)
            errors = validate_v3_task(kind, value, validation_context)
        except Exception as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
        if not errors:
            write(taskfile, value)
            write(recordfile, {
                "status": "PASS", "kind": kind, "attempt": attempt,
                "fingerprint": key, "logical_prompt_sha256": prompt_hash,
                "raw_sha256": sha256(previous.encode()).hexdigest(),
                "deterministic_normalizations": normalizations,
                "producer": "Real local CrewAI Design Agent", "contract_version": CONTRACT_VERSION,
            })
            print(f"PASS {label}", flush=True)
            return value
        write(output / "tasks" / f"{label}.attempt{attempt}.errors.json", errors)
        print(f"RETRY {label}: {errors[:5]}", flush=True)
    raise RuntimeError(f"{label} failed bounded local-model repair: {errors}")


def _operations(use_cases: list[dict]) -> list[dict]:
    operations: dict[tuple[str, str], dict] = {}
    for case in use_cases:
        service = case["service"]
        key = (service["method"], service["path"])
        if key not in operations:
            operations[key] = {**deepcopy(service), "use_case_ids": [], "error_contracts_by_use_case": []}
        operation = operations[key]
        operation["use_case_ids"].append(case["id"])
        operation["errors"] = list(dict.fromkeys(operation["errors"] + service["errors"]))
        operation["error_contracts_by_use_case"].append({"use_case_id": case["id"], "errors": deepcopy(service["errors"])})
    return list(operations.values())


def _review_projection(package: dict, focus: str = "workflows") -> dict:
    cases = []
    for case in package["use_cases"]:
        row = {key: case[key] for key in ("id", "name", "actors", "trigger", "preconditions", "postconditions", "main_flow", "alternate_flows", "errors", "state_changes", "source_ids")}
        row["service"] = {key: case["service"][key] for key in ("operation", "method", "path")}
        for direction in ("inputs", "outputs"):
            row[direction] = [{key: field[key] for key in ("name", "type", "required", "nullable")} for field in case[direction]]
        cases.append(row)
    requirements = [{"id": r["requirement_id"], "text": r["requirement_text"]} for r in package["requirements"]]
    trace = {rid: {key: row[key] for key in ("use_case_ids", "test_ids", "service_operations", "table_ids", "coverage")} for rid, row in package["traceability"].items()}
    physical = [{"name": table["name"], "id": table["design_input_id"], "columns": [{key: column[key] for key in ("name", "data_type", "constraints")} for column in table["columns"]]} for table in package["database"]["tables"]]
    evidence = {"scope": package["scope"], "verification": package["verification"]}
    if focus == "workflows":
        evidence.update({"requirements": requirements, "use_cases": cases, "traceability": trace,
                         "database_tables": physical, "artifact_type_mapping": package["artifact_type_mapping"],
                         "class_rules": [c for c in package["classes"] if c["id"] in {"CL-artifactfactory", "CL-traceabilityrule", "CL-traceevidence"}],
                         "database_semantics": package["database"]["semantic_policies"]})
    elif focus.startswith("tests_"):
        midpoint = (len(package["tests"]) + 1) // 2
        selected = package["tests"][:midpoint] if focus == "tests_1" else package["tests"][midpoint:]
        req_ids = {test["requirement_id"] for test in selected}
        case_ids = {uc for rid in req_ids for uc in trace[rid]["use_case_ids"]}
        evidence.update({"requirements": [r for r in requirements if r["id"] in req_ids],
                         "use_cases": [c for c in cases if c["id"] in case_ids],
                         "tests": selected, "database_tables": physical,
                         "database_semantics": package["database"]["semantic_policies"]})
    elif focus == "integration":
        evidence.update({"architecture": package["architecture"], "database_tables": physical,
                         "database_semantics": package["database"]["semantic_policies"],
                         "tooling_contract": package["tooling_contract"], "ui": package["ui"],
                         "operation_contracts": [{"id": c["id"], "service": c["service"],
                             "inputs": c["inputs"], "outputs": c["outputs"]} for c in package["use_cases"]]})
    else:
        raise ValueError(f"Unknown review focus: {focus}")
    return {"package": evidence, "review_focus": focus}


def run(input_root: Path, baseline: Path, output: Path, resume: bool = False, stop_after: str | None = None) -> dict:
    original = load_design_inputs(input_root)
    target = output.resolve()
    for protected in (input_root.resolve(), baseline.parent.resolve()):
        if target.is_relative_to(protected) or protected.is_relative_to(target):
            raise ValueError("Output cannot overlap upstream inputs or historical r006, including their ancestors")
    if output.exists() and any(output.iterdir()) and not resume:
        raise FileExistsError("Use a fresh output directory or explicit --resume")
    output.mkdir(parents=True, exist_ok=True)
    baseline_bytes = baseline.read_bytes()
    old = json.loads(baseline_bytes)
    revised, effective, changes = prepare_baseline_v3(old, original)
    files = [Path(__file__), *[Path(__file__).with_name(n) for n in ("v3_contracts.py", "v3_prompts.py", "v3_validation.py", "v3_delivery.py", "agent.py", "v2_runner.py")]]
    fingerprints = {
        "contract": CONTRACT_VERSION, "inputs": original["input_set_sha256"],
        "baseline": sha256(baseline_bytes).hexdigest(),
        "approved_decisions": sha256(json.dumps(APPROVED_DECISIONS, sort_keys=True).encode()).hexdigest(),
        "implementation": {p.name: digest(p) for p in files},
    }
    fpfile = output / "run_fingerprints.json"
    if fpfile.exists():
        prior = json.loads(fpfile.read_text(encoding="utf-8"))
        for key in ("contract", "inputs", "baseline", "approved_decisions"):
            if prior.get(key) != fingerprints[key]:
                raise ValueError(f"Frozen {key} changed; start a new run")
        if prior != fingerprints:
            write(output / "execution_versions" / (sha256(json.dumps(prior, sort_keys=True).encode()).hexdigest() + ".json"), prior)
    write(fpfile, fingerprints)
    write(output / "approved_decisions.json", APPROVED_DECISIONS)
    write(output / "input_manifest.json", {"original_inputs": original["input_files"], "input_set_sha256": original["input_set_sha256"], "baseline": {"path": str(baseline.resolve()), "sha256": fingerprints["baseline"]}, "model_extensions": effective.get("model_extensions", [])})
    write(output / "baseline_transformations.json", changes)
    write(output / "design_candidate_baseline.json", revised)
    settings = LocalLLMSettings.from_env()
    agent = create_design_agent(settings)
    agent.goal = "Complete all 33 functional requirements as a Design-only specification, with no code generation or database operations."
    llm = AuditedLocalLLM(settings, output / "inference")
    agent.llm = llm
    use_cases = []
    for case in revised["use_cases"]:
        context = {"use_case": case, "approved_decisions": APPROVED_DECISIONS}
        payload = _task(case["id"], "use_case", effective, revised, context, agent, llm, output, fingerprints)
        use_cases.extend(payload["designs"])
        if stop_after == case["id"]:
            return {"status": "PARTIAL", "last_completed": case["id"]}
    context = {"use_cases": use_cases, "approved_decisions": APPROVED_DECISIONS}
    architecture = _task("architecture", "architecture", effective, revised, context, agent, llm, output, fingerprints)
    architecture["operation_contracts"] = _operations(use_cases)
    # Presence/NULL/format and wireframe catalogs are exact projections of the
    # accepted use cases, not another large model answer that can drift or truncate.
    policy = field_policy_candidate(use_cases)
    ui = ui_candidate(use_cases)
    for kind, value in (("field_policy", policy), ("ui", ui)):
        errors = validate_v3_task(kind, value, {**context, "inputs": effective})
        if errors:
            raise RuntimeError(f"Deterministic {kind} projection failed: {errors}")
        write(output / "projections" / f"{kind}.json", value)
    package = {
        "schema_version": CONTRACT_VERSION, "agent": "Local CrewAI Design AI Agent",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "model": settings.model,
        "input_set_sha256": original["input_set_sha256"], "input_files": original["input_files"],
        "diagrams": [{**deepcopy(d), "role": "historical_source_view", "current_design_view": False} for d in old["diagrams"]],
        "current_design_diagrams": {"role": "effective_v3_design", "location": "diagrams/", "generation": "Deterministic views of this accepted package"},
        "requirements": deepcopy(effective["requirements"]),
        "approved_decisions": deepcopy(APPROVED_DECISIONS), "scope": scope_contract(),
        "architecture": architecture, "use_cases": use_cases, "field_policy": policy,
        "artifact_type_mapping": deepcopy(old["artifact_type_mapping"]),
        "data_dictionary": data_dictionary_v3(effective, use_cases, policy),
        "database": database_contract(effective), "ui": ui,
        "classes": revised["classes"], "tables": revised["tables"], "tests": revised["tests"],
        "source_models": deepcopy(old["source_models"]),
        "source_use_case_model": {"actors": deepcopy(original.get("actors", [])), "use_cases": deepcopy(original["use_cases"])},
        "model_extensions": deepcopy(effective.get("model_extensions", [])),
        "traceability": traceability_v3(effective, use_cases),
        "tooling_contract": tooling_contract(),
        "verification": {"database_operations": "NOT_RUN", "application_code_generation": "NOT_RUN", "code_agent_implementation": "NOT_RUN", "sql_execution_agent_implementation": "NOT_RUN", "sql_server_execution": "NOT_RUN", "lookup_initialization": "NOT_RUN", "application_tests": "NOT_RUN"},
        "lineage": {
            "baseline": str(baseline.resolve()), "baseline_sha256": fingerprints["baseline"],
            "fresh_agent_sections": ["use_cases", "architecture", "agent_review"],
            "retained_with_recorded_corrections": ["classes", "table designs", "test obligations"],
            "deterministic_projections": ["contextual field_policy", "ui specifications", "data_dictionary", "per-operation catalog", "traceability", "database semantic model", "tooling contract", "diagrams", "wireframes"],
            "transformations": changes,
        },
        "review_status": "Project-owner-authorized Design revision; static acceptance only; implementation remains unauthorized",
    }
    write(output / "candidate_handoff.json", package)
    reviews = {}
    for focus in ("workflows", "tests_1", "tests_2", "integration"):
        reviews[focus] = _task("review_" + focus, "consistency_review", effective, revised, _review_projection(package, focus), agent, llm, output, fingerprints)
    package["agent_review_passes"] = reviews
    package["agent_review"] = {
        "findings": [{**deepcopy(f), "id": focus.upper() + "-" + f["id"], "review_pass": focus} for focus, result in reviews.items() for f in result["findings"]],
        "strengths": list(dict.fromkeys(s for result in reviews.values() for s in result["strengths"])),
        "limitations": list(dict.fromkeys(s for result in reviews.values() for s in result["limitations"])),
        "authorship": "Deterministic aggregation of four bounded, retained native local Design Agent reviews; not author acceptance",
    }
    report = validate_v3_package(package, original, baseline=old)
    report["counts"]["dictionary_fields"] = len(package["data_dictionary"]["fields"])
    report["counts"]["parameter_fields"] = report["counts"]["dictionary_fields"] - report["counts"]["physical_columns"]
    report["real_model_call_count"] = len(list((output / "inference").glob("*.response.json")))
    write(output / "validation_report.json", report)
    write(output / "candidate_handoff.json", package)
    if report["status"] != "PASS":
        raise RuntimeError("Static Design acceptance failed: " + str(report["errors"][:15]))
    if load_design_inputs(input_root)["input_set_sha256"] != original["input_set_sha256"] or baseline.read_bytes() != baseline_bytes:
        raise RuntimeError("Frozen upstream inputs or historical baseline changed")
    write(output / "design_handoff.json", package)
    from traceability_crew.design.v3_delivery import render_v3_package
    manifest = render_v3_package(package, output)
    write(output / "render_manifest.json", manifest)
    write(output / "completion.json", {
        "status": "PASS", "contract": CONTRACT_VERSION, "scope": "Design steps 1-3 only",
        "static_design_validation": "PASS", "counts": report.get("counts", {}),
        "real_model_calls": report["real_model_call_count"], "database_operations": "NOT_RUN",
        "application_code_generation": "NOT_RUN", "code_agent_implementation": "NOT_RUN",
        "sql_execution_agent_implementation": "NOT_RUN", "sql_server_execution": "NOT_RUN",
    })
    recovered = output / "failure_report_v3.json"
    if recovered.exists():
        recovered.rename(output / ("failure_report_v3.recovered." + digest(recovered)[:12] + ".json"))
    print(json.dumps({"status": "PASS", "output": str(output), "counts": report.get("counts"), "model_calls": report["real_model_call_count"]}), flush=True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_root", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after")
    args = parser.parse_args()
    try:
        run(args.input_root, args.baseline, args.output, args.resume, args.stop_after)
    except Exception as exc:
        write(args.output / "failure_report_v3.json", {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}", "scope": "Static Design; no DB operations"})
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
