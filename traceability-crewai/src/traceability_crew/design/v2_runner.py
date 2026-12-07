"""Instructor-aligned Design revision, with real local inference and lineage.

Run separately from the historical entry point. Never overwrites an old run.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen

from traceability_crew.assignment3.schema_agent import _parse_json
from traceability_crew.assignment3.ollama_llm import LocalOllamaLLM
from traceability_crew.config import LocalLLMSettings
from traceability_crew.design.agent import create_design_agent, run_design_task
from traceability_crew.design.inputs import load_design_inputs
from traceability_crew.design.revision import APPROVED_DECISIONS, SUBTYPE_FIELDS, prepare_baseline, data_dictionary
from traceability_crew.design.v2_prompts import CONTRACT_VERSION, build_revision_prompt
from traceability_crew.design.v2_validation import validate_revision, validate_package_v2
from traceability_crew.design.v2_schema import response_schema


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class AuditedLocalLLM(LocalOllamaLLM):
    """Same native local backend, with context control and saved call evidence."""
    def __init__(self, settings: LocalLLMSettings, audit_dir: Path):
        super().__init__(settings, max_tokens=6144, json_mode=True)
        self.audit_dir = audit_dir
        self.task_label = "initial"
        self.calls = len(list(audit_dir.glob("*.request.json"))) if audit_dir.exists() else 0

    def call(self, messages, tools=None, callbacks=None, available_functions=None,
             from_task=None, from_agent=None, response_model=None):
        if tools:
            raise ValueError("Design inference does not execute arbitrary tool calls")
        self.calls += 1
        sent = [{"role": "user", "content": messages}] if isinstance(messages, str) else [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))} for m in messages]
        # This installed DeepSeek template does not stop reasoning when only
        # think=False is supplied. Use its inspected native role delimiters and
        # an explicitly closed thinking prefix; never use thinking as an answer.
        system = "\n".join(m["content"] for m in sent if m["role"] == "system")
        raw_prompt = "<｜begin▁of▁sentence｜>" + system
        for message in sent:
            if message["role"] != "system":
                raw_prompt += ("<｜User｜>" if message["role"] == "user" else "<｜Assistant｜>") + message["content"]
        raw_prompt += "<｜Assistant｜><think>\n</think>\n"
        payload = {"model": self.model.removeprefix("ollama/"), "prompt": raw_prompt, "raw": True,
                   "stream": False, "think": False, "format": getattr(self, "output_schema", "json"), "keep_alive": "10m",
                   "options": {"temperature": 0.1, "num_predict": 6144, "num_ctx": getattr(self, "context_window", 16384)}}
        prefix = self.audit_dir / f"{self.task_label}.call{self.calls:03d}"
        write(Path(str(prefix) + ".request.json"), payload)
        started = time.monotonic()
        request = Request(f"{str(self.base_url).rstrip('/')}/api/generate", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=900) as response:
            result = json.load(response)
        result["wall_seconds"] = round(time.monotonic() - started, 3)
        write(Path(str(prefix) + ".response.json"), result)
        content = str(result.get("response", "")).strip()
        if not content:
            raise RuntimeError("Local model returned no final answer")
        return content


def _task(label: str, kind: str, inputs: dict, legacy: dict, context: dict,
          agent, llm: AuditedLocalLLM, root: Path, fingerprints: dict) -> dict:
    prompt = build_revision_prompt(kind, inputs, legacy, context)
    llm.output_schema = response_schema(kind)
    llm.context_window = 32768 if kind == "consistency_review" else 16384
    key = sha256(json.dumps({"prompt": prompt, "fingerprints": fingerprints}, sort_keys=True).encode()).hexdigest()
    taskfile = root / "tasks" / f"{label}.json"
    recordfile = root / "tasks" / f"{label}.record.json"
    if taskfile.exists() and recordfile.exists():
        record = json.loads(recordfile.read_text(encoding="utf-8"))
        value = json.loads(taskfile.read_text(encoding="utf-8"))
        if record.get("fingerprint") == key and not validate_revision(kind, value, inputs, context):
            print(f"REUSE {label} (matching contract and prompt)", flush=True)
            return value
        # A code-only validator/renderer fix can revalidate a response to the
        # exact same task prompt. Preserve its original generation fingerprint.
        accepted_prompt = root / "tasks" / f"{label}.attempt{record.get('attempt', 1)}.prompt.txt"
        sent_prompt = accepted_prompt.read_text(encoding="utf-8") if accepted_prompt.exists() else ""
        same_logical_prompt = sent_prompt == prompt or sent_prompt.startswith(prompt + "\nCorrect these validation failures: ")
        if same_logical_prompt and not validate_revision(kind, value, inputs, context):
            record.setdefault("generation_fingerprint", record.get("fingerprint"))
            record["revalidated_fingerprint"] = key
            record["revalidation_note"] = "Same exact logical prompt and input set; original response retained with current contract validation"
            write(recordfile, record)
            print(f"REVALIDATED {label} (unchanged prompt; original generation lineage retained)", flush=True)
            return value
    errors = []
    previous = ""
    existing_attempts = [int(p.name.split(".attempt", 1)[1].split(".", 1)[0]) for p in (root / "tasks").glob(f"{label}.attempt*.raw.txt")] if (root / "tasks").exists() else []
    first_attempt = max(existing_attempts, default=0) + 1
    for attempt in range(first_attempt, first_attempt + 3):
        llm.task_label = f"{label}.attempt{attempt}"
        request = prompt
        if errors:
            request += "\nCorrect these validation failures: " + json.dumps(errors) + "\nPrevious JSON:\n" + previous[:28000]
        (root / "tasks").mkdir(exist_ok=True)
        (root / "tasks" / f"{label}.attempt{attempt}.prompt.txt").write_text(request, encoding="utf-8")
        print(f"RUN {label} attempt {attempt}", flush=True)
        try:
            previous = run_design_task(agent, request)
            (root / "tasks" / f"{label}.attempt{attempt}.raw.txt").write_text(previous, encoding="utf-8")
            value = _parse_json(previous)
            errors = validate_revision(kind, value, inputs, context)
        except Exception as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
        if not errors:
            write(taskfile, value)
            write(recordfile, {"status": "PASS", "kind": kind, "fingerprint": key, "attempt": attempt, "producer": "Real local CrewAI Design Agent", "contract_version": CONTRACT_VERSION})
            print(f"PASS {label}", flush=True)
            return value
        write(root / "tasks" / f"{label}.attempt{attempt}.errors.json", errors)
        print(f"RETRY {label}: {errors[:4]}", flush=True)
    raise RuntimeError(f"{label} failed bounded model repair: {errors}")


def _traceability(inputs: dict, use_cases: list[dict], legacy: dict) -> dict:
    result = {}
    extra = {"REQ-002": ["UC-manage-traceability-links", "UC-validate-trace-links"],
             "REQ-003": ["UC-add-trace-evidence"], "REQ-024": ["UC-add-trace-evidence", "UC-manage-artifact-versions"],
             "REQ-045": ["UC-associate-stakeholders"], "REQ-040": ["UC-add-trace-evidence"]}
    for req in inputs["requirements"]:
        ident = req["requirement_id"]
        ucs = [u["id"] for u in use_cases if ident in u.get("source_ids", [])]
        ucs = sorted(set(ucs + extra.get(ident, [])))
        gap = ("Stakeholder storage is modeled; a stakeholder management workflow is absent from the supplied use cases."
               if ident == "REQ-023" else
               "Evidence creator attribution is designed; evidence modification attribution is not modeled."
               if ident == "REQ-040" else None)
        result[ident] = {"use_case_ids": ucs, "test_ids": ["TEST-" + ident],
                        "coverage": "partial" if gap else "designed", "gap": gap,
                        "basis": "Source mappings plus explicit Design-side correction; not new business requirements"}
    return result


def review_projection(package: dict) -> dict:
    """Remove repeated representations while retaining all five review contracts.

    The full DDL and every use-case flow are retained. Field formats have their
    own exact source-comparison gate; the review receives typed presence/NULL
    contracts and storage mappings without duplicating those long descriptions.
    """
    def pick(row: dict, keys: tuple[str, ...]) -> dict:
        return {key: row[key] for key in keys if key in row}

    use_cases = []
    for case in package["use_cases"]:
        row = pick(case, ("id", "name", "preconditions", "main_flow", "alternate_flows", "errors", "service", "source_ids"))
        for direction in ("inputs", "outputs"):
            row[direction] = [pick(field, ("name", "type", "required", "nullable")) for field in case[direction]]
        use_cases.append(row)
    physical = []
    mappings: dict[str, dict[str, list[str]]] = {}
    for field in package["data_dictionary"]["fields"]:
        if field["context"] == "database":
            physical.append(pick(field, ("table", "name", "type", "required", "nullable")))
        elif field.get("storage_mapping"):
            mappings.setdefault(field["use_case_id"], {})[field["name"]] = field["storage_mapping"]
    screens = []
    for screen in package["ui"]["screens"]:
        row = pick(screen, ("id", "name", "use_case_ids", "actions", "success_feedback", "error_feedback", "navigation"))
        row["fields"] = [pick(field, ("name", "label", "type", "required", "nullable", "control", "source_field")) for field in screen["fields"]]
        screens.append(row)
    return {"package": {
        "review_scope": "All use-case flows and typed presence/NULL contracts, all physical fields and API storage mappings, component interfaces, full SQLite DDL and all UI contracts. Long field format descriptions are checked separately against source-derived canonical formats.",
        "use_cases": use_cases,
        "architecture": pick(package["architecture"], ("components", "interfaces", "connections", "decisions")),
        "database": {"dialect": package["database"]["dialect"], "sql": package["database"]["sql"]},
        "data_dictionary": {"physical_fields": physical, "api_storage_mappings": mappings},
        "artifact_type_mapping": package.get("artifact_type_mapping", []),
        "ui": {"screens": screens},
        "known_gaps": [value["gap"] for value in package["traceability"].values() if value["gap"]],
    }}


def run(input_root: Path, baseline: Path, output: Path, resume: bool = False, stop_after: str | None = None, stop_before: str | None = None) -> dict:
    inputs = load_design_inputs(input_root)
    if output.resolve().is_relative_to(input_root.resolve()):
        raise ValueError("Output must be outside the upstream submission")
    if output.exists() and any(output.iterdir()) and not resume:
        raise FileExistsError("Use a fresh output directory or explicit --resume")
    output.mkdir(parents=True, exist_ok=True)
    baseline_bytes = baseline.read_bytes()
    old = json.loads(baseline_bytes)
    revised, changes = prepare_baseline(old, inputs)
    files = [Path(__file__), Path(__file__).with_name("revision.py"), Path(__file__).with_name("v2_prompts.py"), Path(__file__).with_name("v2_validation.py"), Path(__file__).with_name("v2_schema.py"), Path(__file__).with_name("render_v2.py"), Path(__file__).with_name("agent.py")]
    fingerprints = {"contract": CONTRACT_VERSION, "inputs": inputs["input_set_sha256"],
                    "baseline": sha256(baseline_bytes).hexdigest(),
                    "implementation": {p.name: sha256(p.read_bytes()).hexdigest() for p in files}}
    fpfile = output / "run_fingerprints.json"
    if fpfile.exists():
        old_fp = json.loads(fpfile.read_text(encoding="utf-8"))
        if any(old_fp.get(key) != fingerprints.get(key) for key in ("contract", "inputs", "baseline")):
            raise ValueError("Inputs, contract or historical baseline changed: start a new revision run")
        if old_fp != fingerprints:
            write(output / "execution_versions" / (sha256(json.dumps(old_fp, sort_keys=True).encode()).hexdigest() + ".json"), old_fp)
    write(fpfile, fingerprints)
    write(output / "approved_decisions.json", APPROVED_DECISIONS)
    write(output / "input_manifest.json", {k: inputs.get(k) for k in ("input_files", "diagrams", "auxiliary_provenance", "scope_manifest", "input_set_sha256")})
    write(output / "baseline_transformations.json", changes)
    agent = create_design_agent()
    agent.goal = "Use functional requirements and class/use-case/ER models to produce five instructor-required design outputs with explicit sources."
    llm = AuditedLocalLLM(LocalLLMSettings.from_env(), output / "inference")
    agent.llm = llm
    architecture = _task("architecture", "architecture", inputs, revised, {}, agent, llm, output, fingerprints)
    if stop_after == "architecture":
        print("Architecture inference saved; later tasks have not run.", flush=True)
        return {"status": "PARTIAL", "completed": "architecture"}
    # Resolve the eight behaviors before generating shared field/UI projections.
    use_cases = []
    for item in revised["use_cases"]:
        if stop_before == item["id"]:
            print(f"Stopped before {stop_before}; business decision is pending.", flush=True)
            return {"status": "PARTIAL", "stopped_before": stop_before}
        context = {"use_case": item, "architecture": architecture, "approved_decisions": APPROVED_DECISIONS}
        payload = _task(item["id"], "use_case", inputs, revised, context, agent, llm, output, fingerprints)
        for design in payload["designs"]:
            design["name"] = item["name"]
            for field in design["outputs"]:
                field.setdefault("nullable", field["name"] == "change_comment")
        use_cases.extend(payload["designs"])
    operation_contracts = {}
    for case in use_cases:
        endpoint = case["service"]["path"]
        if endpoint not in operation_contracts:
            operation_contracts[endpoint] = {"use_case_ids": [], **deepcopy(case["service"]), "error_contracts_by_use_case": []}
        operation = operation_contracts[endpoint]
        operation["use_case_ids"].append(case["id"])
        operation["errors"] = list(dict.fromkeys(operation["errors"] + case["service"]["errors"]))
        operation["error_contracts_by_use_case"].append({"use_case_id": case["id"], "errors": deepcopy(case["service"]["errors"])})
    architecture["operation_contracts"] = list(operation_contracts.values())
    context = {"use_cases": use_cases, "approved_decisions": APPROVED_DECISIONS}
    policy = _task("field_policy", "field_policy", inputs, revised, context, agent, llm, output, fingerprints)
    ui = _task("ui", "ui", inputs, revised, context, agent, llm, output, fingerprints)
    dictionary = data_dictionary(inputs, use_cases, policy)
    from traceability_crew.design.render_v2 import render_schema_sql, schema_adaptations, verify_sqlite_schema, render_package
    sql = render_schema_sql(inputs["tables"], revised["tables"], dialect="sqlite", timestamp_checks=True)
    database = {"dialect": "SQLite", "sql": sql, "tables": inputs["tables"],
                "adaptations": schema_adaptations(inputs["tables"], dialect="sqlite", timestamp_checks=True)}
    package = {
        "schema_version": CONTRACT_VERSION, "agent": "Local CrewAI Design AI Agent",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "model": LocalLLMSettings.from_env().model, "input_set_sha256": inputs["input_set_sha256"],
        "input_files": inputs["input_files"], "diagrams": inputs["diagrams"],
        "requirements": inputs["requirements"], "approved_decisions": APPROVED_DECISIONS,
        "architecture": architecture, "use_cases": use_cases, "field_policy": policy,
        "artifact_type_mapping": deepcopy(next(case["subtype_mapping"] for case in revised["use_cases"] if case["id"] == "UC-create-artifact")),
        "data_dictionary": dictionary, "database": database, "ui": ui,
        "classes": revised["classes"], "tables": revised["tables"], "tests": revised["tests"],
        "source_models": {"classes": inputs["classes"], "class_relationships": inputs["class_relationships"], "tables": inputs["tables"]},
        "traceability": _traceability(inputs, use_cases, revised),
        "lineage": {"baseline": str(baseline.resolve()), "baseline_sha256": sha256(baseline_bytes).hexdigest(),
                    "fresh_agent_sections": ["architecture", "use_cases", "field_policy", "ui", "agent_review"],
                    "retained_with_recorded_corrections": ["classes", "table narratives", "test obligations"],
                    "deterministic_projections": ["data_dictionary", "artifact type and conditional metadata mapping", "database SQL", "diagrams", "wireframes", "per-operation interface catalog"],
                    "transformations": changes},
        "review_status": "Own-group Design revision; approved design policies recorded; final report acceptance pending",
    }
    review_context = review_projection(package)
    package["agent_review"] = _task("consistency_review", "consistency_review", inputs, revised, review_context, agent, llm, output, fingerprints)
    report = validate_package_v2(package, inputs)
    report["real_model_call_count"] = len(list((output / "inference").glob("*.response.json")))
    write(output / "validation_report.json", report)
    if report["status"] != "PASS":
        write(output / "candidate_handoff.json", package)
        raise RuntimeError("New Design contract did not pass: " + str(report["errors"][:12]))
    # SQL is executed only in a newly allocated in-memory database.
    sql_check = verify_sqlite_schema(sql, inputs["tables"])
    write(output / "sql_verification.json", sql_check)
    if sql_check.get("status") != "PASS":
        raise RuntimeError("SQL verification failed: " + str(sql_check))
    if load_design_inputs(input_root)["input_set_sha256"] != inputs["input_set_sha256"] or baseline.read_bytes() != baseline_bytes:
        raise RuntimeError("Frozen input or historical baseline changed during the run")
    write(output / "design_handoff.json", package)
    rendered = render_package(package, inputs["tables"], output / "rendered", timestamp_checks=True)
    write(output / "render_manifest.json", rendered)
    write(output / "completion.json", {"status": "PASS", "contract": CONTRACT_VERSION,
          "real_model_calls": report["real_model_call_count"], "sql_status": sql_check["status"],
          "application_test_execution": False, "cross_group_work": False})
    print(json.dumps({"status": "PASS", "output": str(output), "counts": report.get("counts"), "model_calls": report["real_model_call_count"]}), flush=True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_root", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", choices=["architecture"])
    parser.add_argument("--stop-before", help="Save completed independent tasks before a named pending use case")
    args = parser.parse_args()
    try:
        run(args.input_root, args.baseline, args.output, args.resume, args.stop_after, args.stop_before)
    except Exception as exc:
        write(args.output / "failure_report_v2.json", {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"})
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
