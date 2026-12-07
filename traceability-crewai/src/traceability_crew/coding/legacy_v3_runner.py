"""Audited local Code Agent pipeline. No generated code or SQL runs here.

Generation and repair preserve every input, prompt, raw response and candidate.
The separate selected offline pytest invocation uses only recording/dictionary doubles.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from traceability_crew.config import LocalLLMSettings
from .agent import create_code_agent, run_code_task
from .legacy_v3_contracts import DESIGN_VERSION, TASKS, SERVICE_MAP, build_tasks, task_by_name
from .infrastructure import COMMON_SOURCE, facade_source
from .legacy_v3_prompts import build_prompt, repair_prompt
from .sqlserver import render_sqlserver, schema_contract
from .storage_blueprint import storage_prompt


EXPECTED_DESIGN_SHA256 = "5b6ff6c5dac96d8f4b9d0a1e7510d7a53906e8ed36b51eb9da1941d836601762"


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def verify_design(design_dir: Path) -> tuple[dict, dict]:
    if design_dir.name != DESIGN_VERSION:
        raise ValueError("Only the explicitly accepted v3 design version is authorized")
    path = design_dir / "design_handoff.json"
    if digest(path) != EXPECTED_DESIGN_SHA256:
        raise ValueError("Accepted design handoff hash mismatch")
    manifest = json.loads((design_dir / "delivery_manifest.json").read_text(encoding="utf-8"))
    checked = []
    for entry in manifest["files"]:
        file = (design_dir / entry["path"]).resolve()
        if not file.is_relative_to(design_dir.resolve()) or digest(file) != entry["sha256"]:
            raise ValueError(f"Design publication hash mismatch: {entry['path']}")
        checked.append(entry)
    # These approved records are read and retained as evidence, never executable instructions.
    records = {name: {"sha256": digest(design_dir / name), "content": json.loads((design_dir / name).read_text(encoding="utf-8"))}
               for name in ("approved_decisions.json", "author_review.json", "validation_report.json", "delivery_verification.json", "completion.json")}
    report = {"status": "PASS", "version": DESIGN_VERSION, "design_handoff_sha256": digest(path),
              "manifest_files_checked": len(checked), "files": checked, "approval_and_acceptance_records": records}
    return json.loads(path.read_text(encoding="utf-8")), report


def _parse(raw: str) -> dict:
    raw = raw.strip()
    if not raw.startswith("{"):
        fenced = re.search(r"```(?:python|py)?\s*\n([\s\S]*?)\n```", raw)
        return {"source": fenced.group(1) if fenced else raw, "notes": []}
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    value = json.loads(raw)
    if not isinstance(value, dict) or not isinstance(value.get("source"), str):
        raise ValueError("Expected JSON source string")
    return value


def _syntax(source: str, module: str) -> list[str]:
    try:
        compile(source, module, "exec")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [v.name for v in node.names]
                if any(n.split('.')[0] in {"sqlite3", "subprocess", "requests", "urllib", "socket", "sqlalchemy", "pymssql"} for n in names):
                    return ["Forbidden import in offline application: " + str(names)]
        return []
    except Exception as exc:
        return [f"{type(exc).__name__}: {exc}"]


def decode_source(source: str) -> tuple[str, list[dict]]:
    """Recover only the model's detectable whole-module newline over-escaping.

    Preserve the exact original in .model.py. No identifiers/logic are changed.
    An ambiguous/mixed representation is left for model repair.
    """
    if "\n" not in source.rstrip("\n") and "\\n" in source:
        recovered = source.replace("\\n", "\n")
        try:
            ast.parse(recovered)
        except SyntaxError:
            return source, []
        return recovered, [{"kind": "whole_module_newline_serialization", "occurrences": source.count("\\n"),
                            "origin": "Deterministic protocol recovery, original response retained"}]
    return source, []


def prepare(design_dir: Path, output: Path) -> dict:
    project = Path(__file__).resolve().parents[3]
    if not output.resolve().is_relative_to((project / "artifacts/code").resolve()):
        raise ValueError("Code outputs must use a new/resumed run under artifacts/code, outside protected Design/upstream history")
    design, verified = verify_design(design_dir)
    output.mkdir(parents=True, exist_ok=True)
    existing = output / "inputs/design_verification.json"
    if existing.exists() and json.loads(existing.read_text(encoding="utf-8"))["design_handoff_sha256"] != EXPECTED_DESIGN_SHA256:
        raise ValueError("Cannot resume against a changed design")
    write(existing, verified)
    write(output / "inputs/task_contracts.json", build_tasks(design))
    write(output / "inputs/authorized_scope.json", {
        "stage": "Code Agent offline development and code generation", "design_version": DESIGN_VERSION,
        "requirements": 33, "use_cases": 12, "language": "Python", "database_target": "SQL Server",
        "database_connections": "PROHIBITED", "sql_execution_including_sqlite": "PROHIBITED", "data_initialization": "PROHIBITED",
        "runtime_gui": "OUT_OF_SCOPE", "delete": "OUT_OF_SCOPE", "full_edit_history": "OUT_OF_SCOPE",
        "sql_execution_agent": "NOT_IMPLEMENTED", "test_agent": "NOT_IMPLEMENTED", "test_agent_delivery": "NOT_SENT"})
    package = output / "application/traceability_app"
    package.mkdir(parents=True, exist_ok=True)
    deterministic = {"common.py": COMMON_SOURCE, "application.py": facade_source(SERVICE_MAP),
                     "__init__.py": '"""Offline generated traceability application. Import never connects to a database."""\nfrom .application import Application\nfrom .common import DomainError\n\n__all__ = ["Application", "DomainError"]\n'}
    for filename, source in deterministic.items():
        write(package / filename, source)
    write(package / "schema_contract.json", schema_contract(design))
    ddl, sql_manifest = render_sqlserver(design)
    write(output / "sql/schema.sql", ddl)
    write(output / "sql/sqlserver_manifest.json", sql_manifest)
    write(output / "generation/infrastructure_lineage.json", {
        "origin": "Author-written deterministic infrastructure, not model business implementations",
        "files": {f"application/traceability_app/{name}": digest(package / name) for name in deterministic},
        "schema_contract": {"origin": "Deterministic accepted Design projection", "sha256": digest(package / "schema_contract.json")},
        "ddl": {"origin": "Deterministic SQL Server dialect projection of accepted Design", "sha256": digest(output / "sql/schema.sql")}})
    fingerprints = {p.name: digest(p) for p in Path(__file__).parent.glob("*.py")}
    tooling_path = output / "inputs/code_agent_tooling.json"
    if tooling_path.exists():
        old = tooling_path.read_text(encoding="utf-8")
        if json.loads(old) != fingerprints:
            write(output / "execution_versions" / (sha256(old.encode()).hexdigest() + ".tooling.json"), old)
    write(tooling_path, fingerprints)
    return design


def generate(design_dir: Path, output: Path, names: list[str] | None = None, diagnostics: str | None = None) -> dict:
    from .validation import normalize_trace_comments
    design = prepare(design_dir, output)
    selected = names or [task.name for task in TASKS] + ["storage"]
    records_path = output / "generation/records.json"
    records = json.loads(records_path.read_text(encoding="utf-8")) if records_path.exists() else {}
    agent, llm = create_code_agent(LocalLLMSettings.from_env(), output / "inference")
    for name in selected:
        task = None if name == "storage" else task_by_name(name)
        module = "storage.py" if name == "storage" else task.module
        target = output / "application/traceability_app" / module
        if target.exists() and name in records and diagnostics is None:
            print(f"REUSE {name}: retained model/author lineage; offline acceptance remains a separate gate", flush=True)
            continue
        history = records.get(name, {}).get("attempts", [])
        prior_selection = records.get(name, {}).get("selected_attempt")
        previous = target.read_text(encoding="utf-8") if target.exists() else ""
        errors = [diagnostics] if diagnostics else []
        for _ in range(2):
            attempt = len(history) + 1
            stem = output / "generation" / f"{name}.attempt{attempt:02d}"
            if name == "storage":
                prompt = storage_prompt(design)
                if errors:
                    prompt += "\nREPAIR FULL MODULE. Concrete independent diagnostics:\n" + json.dumps(errors) + "\nPrevious source:\n" + previous
            else:
                prompt = repair_prompt(design, task, previous[:16000], errors) if errors else build_prompt(design, task)
            write(Path(str(stem) + ".prompt.txt"), prompt)
            llm.task_label = f"{name}.attempt{attempt:02d}"
            print(f"GENERATE {name} attempt {attempt}", flush=True)
            started = datetime.now(timezone.utc).isoformat()
            candidate = ""
            try:
                raw = run_code_task(agent, prompt)
                write(Path(str(stem) + ".raw.txt"), raw)
                parsed = _parse(raw)
                previous = parsed["source"]
                write(Path(str(stem) + ".model.py"), previous)
                previous, normalization = decode_source(previous)
                candidate, annotations = normalize_trace_comments(previous, module)
                errors = _syntax(candidate, module)
                write(Path(str(stem) + ".candidate.py"), candidate)
            except Exception as exc:
                errors, annotations, normalization = [f"{type(exc).__name__}: {exc}"], [], []
                # A syntax-invalid model draft is retained for explicit author
                # repair, never treated as an accepted implementation.
                if previous:
                    candidate = previous
                    write(Path(str(stem) + ".candidate.py"), candidate)
            entry = {"attempt": attempt, "started_utc": started, "origin": "Real local CrewAI Code Agent / Ollama DeepSeek",
                     "prompt_sha256": digest(Path(str(stem) + ".prompt.txt")), "errors": errors,
                     "annotation_normalization": annotations, "behavioral_author_corrections": [],
                     "source_serialization_normalization": normalization,
                     "candidate_sha256": sha256(candidate.encode()).hexdigest() if candidate else None,
                     "syntax_status": "PASS" if not errors else "FAIL", "behavior_status": "NOT_YET_VERIFIED"}
            history.append(entry)
            records[name] = {"module": module, "attempts": history, "selected_attempt": attempt if not errors else prior_selection}
            write(Path(str(stem) + ".record.json"), entry)
            write(records_path, records)
            if not errors:
                write(target, candidate)
                print(f"CANDIDATE {name}: syntax checked; independent behavior validation pending", flush=True)
                break
            print(f"REPAIR {name}: {errors[:2]}", flush=True)
        else:
            if prior_selection is not None and target.exists():
                records[name]["status"] = "MODEL_REPAIR_FAILED_EXISTING_DELIVERY_RETAINED"
                write(records_path, records)
                print(f"FAILED REPAIR {name}: retained earlier delivery; new failed attempts are audit evidence only", flush=True)
                continue
            if not candidate:
                raise RuntimeError(f"No model draft received for {name}: {errors}")
            write(target, candidate)
            records[name]["selected_attempt"] = attempt
            records[name]["status"] = "FAILED_MODEL_DRAFT_RETAINED_FOR_AUTHOR_REPAIR"
            write(records_path, records)
            print(f"FAILED DRAFT {name}: NOT ACCEPTED; author repair and full static/behavior checks required", flush=True)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--modules", nargs="*")
    parser.add_argument("--diagnostics-file", type=Path)
    args = parser.parse_args()
    records = generate(args.design.resolve(), args.output.resolve(), args.modules,
                       args.diagnostics_file.read_text(encoding="utf-8") if args.diagnostics_file else None)
    failed = [name for name, record in records.items() if record.get("status", "").startswith(("FAILED_", "MODEL_REPAIR_FAILED"))]
    print(json.dumps({"stage": "CANDIDATE_GENERATION_ONLY_NOT_REQUIREMENT_ACCEPTANCE",
                      "failed_or_unaccepted_model_drafts": failed,
                      "required_next_gate": "Independent static, behavior and provenance verification; no database execution"}))
    if failed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
