"""Run only the Design AI Agent on a frozen Req–Modeling deliverable bundle."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

from traceability_crew.assignment3.schema_agent import _parse_json
from traceability_crew.design.agent import create_design_agent, run_design_task
from traceability_crew.design.inputs import load_inputs
from traceability_crew.design import prompts
from traceability_crew.design.validation import validate_package, validate_task


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _batches(items: list[dict], size: int) -> list[list[dict]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _normalize_task(kind: str, payload: dict, inputs: dict | None = None) -> dict:
    """Normalize JSON shape and exception notation without changing error conditions."""
    if kind in {"use_case", "classes", "tables", "tests"} and "designs" not in payload and isinstance(payload.get("id"), str):
        payload = {"designs": [payload], "normalizations": [{"id": payload["id"], "change": "single design object wrapped in designs list"}]}
    if kind == "use_case":
        for design in payload.get("designs", []):
            if not isinstance(design, dict):
                continue
            if design.get("id") == "UC-validate-trace-links":
                for step_index, step in enumerate(design.get("main_flow", [])):
                    if isinstance(step, str) and re.search(r"\btrace_link record\b", step, re.I):
                        design["main_flow"][step_index] = re.sub(r"\btrace_link record\b", "traceability_link record", step, flags=re.I)
                        payload.setdefault("normalizations", []).append({"id": design["id"], "change": "use the supplied traceability_link table name"})
            if design.get("id") != "UC-associate-stakeholders":
                continue
            if "req_stakeholder_junction" not in json.dumps(design) or "traceability_link" in json.dumps(design):
                continue
            changed = False
            for step_index, step in enumerate(design.get("main_flow", [])):
                if not isinstance(step, str):
                    continue
                revised = re.sub(r"\btraceability links\b|\bexisting links\b", "requirement-stakeholder associations", step, flags=re.I)
                if revised != step:
                    design["main_flow"][step_index] = revised
                    changed = True
            for error in design.get("errors", []):
                if not isinstance(error, dict):
                    continue
                for field in ("condition", "response"):
                    original = error.get(field)
                    if isinstance(original, str):
                        revised = re.sub(r"\btraceability links\b|\bexisting links\b", "requirement-stakeholder associations", original, flags=re.I)
                        if revised != original:
                            error[field] = revised
                            changed = True
            if changed:
                payload.setdefault("normalizations", []).append({"id": design["id"], "change": "use association terminology for req_stakeholder_junction rows"})
    if kind == "classes":
        for design in payload.get("designs", []):
            if isinstance(design, dict) and isinstance(design.get("invariants"), str):
                design["invariants"] = [design["invariants"]]
                payload.setdefault("normalizations", []).append({"id": design.get("id"), "change": "invariants string to one-item list"})
            for method in design.get("methods", []) if isinstance(design, dict) else []:
                if not isinstance(method, dict):
                    continue
                for field in ("logic", "errors"):
                    if not isinstance(method.get(field), list):
                        continue
                    normalized = []
                    for statement in method[field]:
                        if not isinstance(statement, str):
                            normalized.append(statement)
                            continue
                        changed = re.sub(r'throw new IllegalArgumentException\("([^"]+)"\)', r'signal INVALID_ARGUMENT: \1', statement)
                        changed = re.sub(r"\bIllegalArgumentException\b", "INVALID_ARGUMENT", changed)
                        if changed != statement:
                            payload.setdefault("normalizations", []).append({"id": design.get("id"), "method": method.get("name"), "change": "Java argument exception notation to INVALID_ARGUMENT"})
                        normalized.append(changed)
                    method[field] = normalized
    if kind == "tables":
        for design in payload.get("designs", []):
            if isinstance(design, dict) and design.get("id", "").startswith("TB-") and design["id"] not in design.get("source_ids", []):
                design["source_ids"] = [*design.get("source_ids", []), design["id"]]
                payload.setdefault("normalizations", []).append({"id": design["id"], "change": "add normalized table ID beside original source reference"})
            if isinstance(design, dict) and inputs is not None:
                source = next((t for t in inputs["tables"] if t["design_input_id"] == design.get("id")), None)
                if source is not None:
                    covered_keys = {col["name"] for col in source["columns"] if "PRIMARY KEY" in col.get("constraints", "").upper() or "UNIQUE" in col.get("constraints", "").upper()}
                    indexes = design.get("indexes", [])
                    if isinstance(indexes, list):
                        keep = [index for index in indexes if not (isinstance(index, dict) and len(index.get("columns", [])) == 1 and index["columns"][0] in covered_keys)]
                        if len(keep) != len(indexes):
                            design["indexes"] = keep
                            payload.setdefault("normalizations", []).append({"id": design["id"], "change": "remove duplicate primary/unique-key indexes"})
    if kind == "tests":
        for design in payload.get("designs", []):
            if not isinstance(design, dict):
                continue
            basis = design.get("basis")
            if isinstance(basis, str) and basis not in {"derived", "inferred"} and basis.lower().startswith(("derived", "inferred")):
                design["basis_explanation"] = basis
                design["basis"] = "inferred" if "inferred" in basis.lower() else "derived"
                payload.setdefault("normalizations", []).append({"id": design.get("id"), "change": "separate basis label from its explanation"})
    return payload


def _tasks(inputs: dict) -> list[tuple[str, str, list[str], str]]:
    work = [("architecture", "architecture", [], prompts.architecture(inputs))]
    for item in inputs["use_cases"]:
        work.append((item["design_input_id"], "use_case", [item["design_input_id"]], prompts.use_case(inputs, item)))
    for index, batch in enumerate(_batches(inputs["classes"], 4), 1):
        work.append((f"classes-{index:02}", "classes", [c["design_input_id"] for c in batch], prompts.classes(inputs, batch)))
    for index, batch in enumerate(_batches(inputs["tables"], 4), 1):
        work.append((f"tables-{index:02}", "tables", [t["design_input_id"] for t in batch], prompts.tables(batch)))
    for index, batch in enumerate(_batches(inputs["requirements"], 5), 1):
        work.append((f"tests-{index:02}", "tests", ["TEST-" + r["requirement_id"] for r in batch], prompts.tests(inputs, batch)))
    return work


def _focused_prompt(kind: str, design_id: str, inputs: dict) -> str:
    if kind == "classes":
        source = next(item for item in inputs["classes"] if item["design_input_id"] == design_id)
        return prompts.classes(inputs, [source])
    if kind == "tables":
        source = next(item for item in inputs["tables"] if item["design_input_id"] == design_id)
        return prompts.tables([source])
    if kind == "tests":
        source = next(item for item in inputs["requirements"] if "TEST-" + item["requirement_id"] == design_id)
        prompt = prompts.tests(inputs, [source])
        if design_id == "TEST-REQ-043":
            return (
                prompts.COMMON + " Generate one executable test obligation as JSON with shape "
                "{\"designs\":[{\"id\":\"TEST-REQ-043\",\"requirement_id\":\"REQ-043\",\"design_rule\":\"...\",\"scenario\":\"...\",\"setup\":\"...\",\"action\":\"...\",\"expected\":\"...\",\"basis\":\"derived\"}]}. "
                "REQ-043: The system shall enforce allowed link kinds for specific traceability rules. "
                "The actual tables are traceability_rule(rule_id), trace_link_kind(link_kind_id, kind_name), "
                "rule_allowed_link_kind_junction(rule_id, link_kind_id), "
                "traceability_link(link_id, link_kind_id, trace_status_id), and trace_status(trace_status_id, status_name). "
                "SATISFIES and CONFLICTS_WITH are link kind enum labels, resolved through trace_link_kind to integer link_kind_id values. "
                "VALID and BROKEN are status labels, resolved through trace_status to trace_status_id values. "
                "In setup, call Define Traceability Rules to create rule1 as an opaque VARCHAR(64) ID and allow SATISFIES via rule_allowed_link_kind_junction; call Manage Traceability Links to create two existing links of kinds SATISFIES and CONFLICTS_WITH without supplying linkId or ruleId, using two different artifact pairs to avoid a duplicate. Capture the two server-returned linkIds. Each created link starts with non-NULL PROPOSED status per the existing Design use case. "
                "In action, call Validate Trace Links twice, each with a captured linkId and separate ruleId=rule1. "
                "In expected, assert the CONFLICTS_WITH link remains stored, returns false and gets traceability_link.trace_status_id corresponding to BROKEN; the SATISFIES link remains stored, returns true and gets traceability_link.trace_status_id corresponding to VALID. "
                "Use exact identifiers link_id, link_kind_id, trace_status_id, traceability_rule, rule_allowed_link_kind_junction. "
                "Never write traceability_link_id, trace_link_kind_id, trace_rule, trace_rule_allowed_link_kind_junction, traceability_link.status, or a rule_id column on traceability_link. "
                "Do not place quoted enum labels directly in integer foreign key columns. Do not invent numeric ID values; use lookup results and captured IDs. Do not initialize trace_status_id to NULL."
            )
        if design_id == "TEST-REQ-007":
            prompt += "\nFor this one test, the action must say: bind the candidate TraceLinkKind to a new request-scoped rule, then call isLinkValid(sourceArtifact, targetArtifact) with exactly two arguments. Repeat with a forbidden bound kind. The expected field must distinguish Boolean true and false."
        if design_id == "TEST-REQ-009":
            prompt += "\nReturn only TEST-REQ-009. Use the existing Manage Artifact Versions contract: setup has an existing artifact and valid creator stakeholder; action invokes version creation with artifactId, createdByStakeholderId, and optionally changeComment, NEVER caller-supplied versionId or StructuredTimestamp. The server generates unique versionId and inserts structured_timestamp. Expected checks both generated values and that omitted changeComment is SQL NULL without rejection."
        if design_id == "TEST-REQ-010":
            prompt += "\nReturn exactly TEST-REQ-010. Create one requirement Artifact and at least two stakeholder RECORDS (not stakeholder artifacts). Insert two req_stakeholder_junction rows with the same req_artifact_id and distinct stakeholder_id values. Expected must state that multiple stakeholder IDs are retrieved from this junction."
        if design_id == "TEST-REQ-041":
            prompt += "\nReturn only TEST-REQ-041. The real table is traceability_rule, not traceability_rules. The exact Define Traceability Rules request inputs are OPTIONAL rule_description, REQUIRED permitted_link_kinds array, and REQUIRED applicable_artifact_types array. Use actual TraceLinkKind SATISFIES and an actual ArtifactType such as REQUIREMENT_SPEC; VALID/BROKEN are statuses and are invalid here. The server generates an opaque UUIDv4 rule_id; its usual string is 36 characters and fits within VARCHAR(64), so NEVER claim it has exactly 64 characters. In setup/action, call service THREE times WITHOUT supplying rule_id: first two use distinct generated UUIDs and succeed, each inserting traceability_rule plus rows in BOTH rule_allowed_link_kind_junction and trace_rule_artifacttype_junction; third is a unit-level collision test by injecting the FIRST UUID into the server generator and must fail. Expected: first two responses RETURN DISTINCT rule IDs and their two junction associations persist; third returns a collision error and creates NO ADDITIONAL row in traceability_rule or either junction. The response exposes generated rule_id; the request does not contain it."
        if design_id == "TEST-REQ-045":
            prompt += "\nReturn exactly TEST-REQ-045. Use Associate Stakeholders to insert and retrieve req_stakeholder_junction(req_artifact_id,stakeholder_id). Stakeholder role is irrelevant; omit it completely from this test."
        return prompt
    raise ValueError(f"No focused prompt for {kind}")


def _repair_batch(task_id: str, kind: str, expected_ids: list[str], inputs: dict, task_dir: Path, agent: object) -> dict | None:
    """Keep valid Agent designs and ask the same Agent only for failed batch members."""
    if kind not in {"classes", "tables", "tests"}:
        return None
    saved_files = sorted(task_dir.glob(f"{task_id}.attempt*.txt"))
    saved_files += sorted(task_dir.glob(f"{task_id}.*.repair*.txt"))
    if not saved_files:
        return None
    best: dict[str, tuple[dict, list[str], str]] = {}
    for saved in saved_files:
        try:
            raw = saved.read_text(encoding="utf-8")
            payload = _normalize_task(kind, _parse_json(raw), inputs)
        except Exception:
            continue
        for design in payload.get("designs", []):
            if not isinstance(design, dict) or design.get("id") not in expected_ids:
                continue
            design_id = design["id"]
            failures = validate_task(kind, {"designs": [design]}, [design_id], inputs)
            if design_id not in best or len(failures) <= len(best[design_id][1]):
                best[design_id] = (design, failures, raw)
    if not best:
        return None
    repaired: list[dict] = []
    repair_log: list[dict] = []
    for design_id in expected_ids:
        candidate, failures, previous_raw = best.get(design_id, (None, ["missing design"], ""))
        if failures:
            prompt = _focused_prompt(kind, design_id, inputs)
            if candidate is not None and design_id not in {"TEST-REQ-007", "TEST-REQ-009", "TEST-REQ-010", "TEST-REQ-041", "TEST-REQ-043", "TEST-REQ-045"}:
                prompt += "\nRevise only this previous design to fix: " + "; ".join(failures) + "\nPrevious design: " + json.dumps(candidate, ensure_ascii=False)
            existing_repairs = [int(path.stem.rsplit("repair", 1)[1]) for path in task_dir.glob(f"{task_id}.{design_id}.repair*.txt") if path.stem.rsplit("repair", 1)[-1].isdigit()]
            first_attempt = max(existing_repairs, default=0) + 1
            for attempt in range(first_attempt, first_attempt + 3):
                print(f"Focused repair {task_id} {design_id} attempt {attempt}", flush=True)
                try:
                    raw = run_design_task(agent, prompt)
                    (task_dir / f"{task_id}.{design_id}.repair{attempt}.txt").write_text(raw, encoding="utf-8")
                    parsed = _normalize_task(kind, _parse_json(raw), inputs)
                    failures = validate_task(kind, parsed, [design_id], inputs)
                    if not failures:
                        candidate = parsed["designs"][0]
                        repair_log.append({"id": design_id, "attempt": attempt, "source": f"{task_id}.{design_id}.repair{attempt}.txt"})
                        break
                    prompt = _focused_prompt(kind, design_id, inputs) + "\nFix these validation errors: " + "; ".join(failures)
                    if design_id not in {"TEST-REQ-007", "TEST-REQ-009", "TEST-REQ-010", "TEST-REQ-041", "TEST-REQ-043", "TEST-REQ-045"}:
                        prompt += "\nPrevious JSON: " + raw[:16000]
                except Exception as exc:
                    failures = [f"{type(exc).__name__}: {exc}"]
            if failures:
                return None
        repaired.append(candidate)
    result = {"designs": repaired, "focused_repairs": repair_log}
    return result if not validate_task(kind, result, expected_ids, inputs) else None


def _document(package: dict, report: dict) -> str:
    lines = ["# Design AI Agent handoff", "", f"Status: **{report['status']}**", "",
             f"Input set SHA-256: `{package['input_set_sha256']}`", "",
             "The source requirements are active reviewed candidates. The inferred actor and use cases remain inferred.", "",
             "## Architecture", ""]
    for component in package["architecture"]["components"]:
        lines.append(f"- **{component['id']} — {component['name']}**: {component['responsibility']}")
    lines += ["", "## Design decisions", ""]
    for decision in package["architecture"].get("decisions", []):
        lines.append(f"- **{decision.get('id', 'decision')}** ({decision.get('basis', 'inferred')}): {decision.get('choice')}. Reason: {decision.get('rationale')}. Alternative: {decision.get('alternative')}.")
    lines += ["", "## Use cases and service contracts", ""]
    for item in package["use_cases"]:
        service = item["service"]
        lines += [f"### {item['id']}", "", item["summary"], "",
                  f"Service: `{service['method']} {service['path']}` — {service['operation']}", "",
                  "Normal flow:", ""]
        lines += [f"{i}. {step}" for i, step in enumerate(item["main_flow"], 1)]
        lines += ["", "Errors:", ""] + [f"- {e['condition']}: {e['response']}" for e in item["errors"]]
        lines += [""]
    lines += ["## Class and data coverage", "",
              f"Classes: {len(package['classes'])}; tables: {len(package['tables'])}; test obligations: {len(package['tests'])}.", "",
              "The complete machine-readable specifications and traceability are in `design_handoff.json`.", ""]
    return "\n".join(lines)


def _dot(architecture: dict) -> str:
    """Render only the validated component graph; JSON remains authoritative."""
    components = architecture["components"]
    names = {item["id"]: item["name"] for item in components}
    lines = ["digraph DesignArchitecture {", "  rankdir=LR;"]
    for component_id, name in names.items():
        lines.append(f"  {json.dumps(component_id)} [label={json.dumps(name)}];")
    for edge in architecture.get("connections", []):
        lines.append(f"  {json.dumps(edge['from'])} -> {json.dumps(edge['to'])} [label={json.dumps(edge['purpose'])}];")
    return "\n".join(lines + ["}", ""])


def run(input_root: Path, output_root: Path, *, resume: bool = False) -> dict:
    inputs = load_inputs(input_root)
    root = output_root.resolve()
    if root.is_relative_to(input_root.resolve()):
        raise ValueError("Design output must be outside the upstream deliverable directory")
    if root.exists() and any(root.iterdir()) and not resume:
        raise FileExistsError(f"Output directory is not empty: {root}; pass --resume")
    root.mkdir(parents=True, exist_ok=True)
    checkpoint = root / "checkpoint.json"
    if checkpoint.is_file():
        state = json.loads(checkpoint.read_text(encoding="utf-8"))
        if state["input_set_sha256"] != inputs["input_set_sha256"]:
            raise ValueError("Upstream deliverable changed; start a new Design run directory")
        state["status"] = "RUNNING"
        _write(checkpoint, state)
    else:
        state = {"schema_version": "design.checkpoint.v1", "input_set_sha256": inputs["input_set_sha256"], "tasks": {}, "status": "RUNNING"}
        _write(checkpoint, state)
    task_dir = root / "tasks"
    task_dir.mkdir(exist_ok=True)
    agent = create_design_agent()
    for task_id, kind, expected_ids, prompt in _tasks(inputs):
        if state["tasks"].get(task_id, {}).get("status") == "PASS":
            try:
                cached = json.loads((task_dir / f"{task_id}.json").read_text(encoding="utf-8"))
                stale_errors = validate_task(kind, cached, expected_ids, inputs)
            except Exception as exc:
                stale_errors = [str(exc)]
            if not stale_errors:
                continue
            state["tasks"][task_id] = {"status": "STALE", "kind": kind, "errors": stale_errors}
            _write(checkpoint, state)
        # A revised validator may accept a previously saved full model response.
        # Recheck the evidence before spending another local inference call.
        previous_raw: str | None = None
        previous_errors: list[str] = []
        for saved in sorted(task_dir.glob(f"{task_id}.attempt*.txt"), reverse=True):
            try:
                saved_raw = saved.read_text(encoding="utf-8")
                payload = _normalize_task(kind, _parse_json(saved_raw), inputs)
                saved_errors = validate_task(kind, payload, expected_ids, inputs)
                if saved_errors:
                    if previous_raw is None:
                        previous_raw, previous_errors = saved_raw, saved_errors
                    continue
            except Exception:
                continue
            _write(task_dir / f"{task_id}.json", payload)
            state["tasks"][task_id] = {"status": "PASS", "kind": kind, "recovered_from": saved.name}
            _write(checkpoint, state)
            print(f"PASS {task_id} (revalidated saved response)", flush=True)
            break
        if state["tasks"].get(task_id, {}).get("status") == "PASS":
            continue
        focused = _repair_batch(task_id, kind, expected_ids, inputs, task_dir, agent)
        if focused is not None:
            _write(task_dir / f"{task_id}.json", focused)
            state["tasks"][task_id] = {"status": "PASS", "kind": kind, "focused_repairs": focused.get("focused_repairs", [])}
            _write(checkpoint, state)
            print(f"PASS {task_id} (focused repair)", flush=True)
            continue
        print(f"Design task {task_id} ({kind})", flush=True)
        errors: list[str] = previous_errors
        prior_attempts = [int(path.stem.rsplit("attempt", 1)[1]) for path in task_dir.glob(f"{task_id}.attempt*.txt") if path.stem.rsplit("attempt", 1)[-1].isdigit()]
        for repair_round in range(1, 4):
            attempt = max(prior_attempts, default=0) + repair_round
            request = prompt
            if errors:
                request += "\nYour previous JSON failed validation: " + "; ".join(errors) + "."
                if previous_raw and task_id not in {"UC-categorize-artifact", "UC-define-traceability-rules"}:
                    request += "\nRevise this previous JSON while preserving its valid decisions:\n" + previous_raw[:18000]
                request += "\nReturn a corrected COMPLETE JSON object."
            try:
                raw = run_design_task(agent, request)
                (task_dir / f"{task_id}.attempt{attempt}.txt").write_text(raw, encoding="utf-8")
                previous_raw = raw
                payload = _normalize_task(kind, _parse_json(raw), inputs)
                errors = validate_task(kind, payload, expected_ids, inputs)
            except Exception as exc:
                errors = [f"{type(exc).__name__}: {exc}"]
            if not errors:
                _write(task_dir / f"{task_id}.json", payload)
                state["tasks"][task_id] = {"status": "PASS", "kind": kind, "attempts": attempt}
                _write(checkpoint, state)
                print(f"PASS {task_id}", flush=True)
                break
            print(f"RETRY {task_id} attempt {attempt}: {'; '.join(errors)[:800]}", flush=True)
        else:
            state["tasks"][task_id] = {"status": "FAIL", "kind": kind, "attempts": 3, "errors": errors}
            state["status"] = "FAIL"
            _write(checkpoint, state)
            _write(root / "failure_report.json", {"status": "FAIL", "task": task_id, "errors": errors, "input_set_sha256": inputs["input_set_sha256"]})
            raise RuntimeError(f"Design task {task_id} failed after two repair rounds")
    collected = {"architecture": {}, "use_cases": [], "classes": [], "tables": [], "tests": []}
    for task_id, kind, _, _ in _tasks(inputs):
        payload = json.loads((task_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        if kind == "architecture":
            collected["architecture"] = payload
        else:
            collected["use_cases" if kind == "use_case" else kind].extend(payload["designs"])
    package = {
        "schema_version": "design.handoff.v1",
        "agent": "Design AI Agent",
        "model": "local CrewAI + Ollama DeepSeek",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_set_sha256": inputs["input_set_sha256"],
        "input_files": inputs["input_files"],
        "review_status": inputs["review_status"],
        **collected,
        "source_models": {"classes": inputs["classes"], "class_relationships": inputs["class_relationships"], "tables": inputs["tables"]},
    }
    package["supplemental_classes"] = [support for class_design in package["classes"] for support in class_design.get("supporting_classes", [])]
    package["traceability"] = {
        r["requirement_id"]: {
            "use_case_ids": [u["id"] for u in package["use_cases"] if r["requirement_id"] in u.get("source_ids", [])],
            "test_ids": [t["id"] for t in package["tests"] if t["requirement_id"] == r["requirement_id"]],
        } for r in inputs["requirements"]
    }
    report = validate_package(package, inputs)
    if load_inputs(input_root)["input_set_sha256"] != inputs["input_set_sha256"]:
        report["status"] = "FAIL"
        report["errors"].append("upstream deliverable changed during Design generation")
    _write(root / "validation_report.json", report)
    if report["status"] != "PASS":
        state["status"] = "FAIL"
        _write(checkpoint, state)
        raise RuntimeError("Design package failed final validation")
    _write(root / "design_handoff.json", package)
    (root / "DESIGN.md").write_text(_document(package, report), encoding="utf-8")
    (root / "architecture.dot").write_text(_dot(package["architecture"]), encoding="utf-8")
    previous_failure = root / "failure_report.json"
    if previous_failure.is_file():
        previous_failure.replace(root / "failure_report.recovered.json")
    state["status"] = "PASS"
    _write(checkpoint, state)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_root", type=Path, help="Existing Req–Modeling submission directory")
    parser.add_argument("output_root", type=Path, help="New Design-only output directory")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run(args.input_root, args.output_root, resume=args.resume)
    except Exception as exc:
        print(f"Design run failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
