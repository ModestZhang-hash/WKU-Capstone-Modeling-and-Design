"""Selected offline verification orchestration; never a Test Agent.

Only pure Python and recording-double tests are selected. Historical Design
tests that execute SQLite are deliberately absent from this command.
"""
from __future__ import annotations

import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

from .legacy_v3_runner import write, verify_design
from .sqlserver import render_sqlserver, schema_contract
from .validation import static_validate


SELECTED = ["tests/coding/test_generated_app.py", "tests/coding/test_generated_storage.py", "tests/coding/test_sqlserver_static.py", "tests/coding/test_identifier_contracts.py", "tests/coding/test_pipeline_safety.py"]


def verify(repo: Path, run: Path, design_dir: Path, snapshot: Path) -> dict:
    if not run.resolve().is_relative_to((repo / "artifacts/code").resolve()):
        raise ValueError("Offline reports may only be written inside an artifacts/code run, never protected Design/history")
    design, verified = verify_design(design_dir)
    validation = run / "validation"
    # Earlier failures are durable evidence; final reports have stable paths.
    validation.mkdir(parents=True, exist_ok=True)
    for name in ("pytest.xml", "pytest.log", "static.json", "test_results.json", "function_execution.json"):
        path = validation / name
        if path.exists():
            fingerprint = sha256(path.read_bytes()).hexdigest()[:12]
            write(validation / "history" / (path.stem + "." + fingerprint + path.suffix), path.read_text(encoding="utf-8"))
    static = static_validate(run / "application/traceability_app")
    write(validation / "static.json", static)
    if static["status"] != "PASS":
        return {"status": "STATIC_FAILED", "errors": static["errors"]}
    expected_sql, expected_manifest = render_sqlserver(design)
    binding = {"ddl_equals_design_projection": (run / "sql/schema.sql").read_text(encoding="utf-8") == expected_sql,
               "sql_manifest_equals_projection": json.loads((run / "sql/sqlserver_manifest.json").read_text(encoding="utf-8")) == expected_manifest,
               "schema_equals_design_projection": json.loads((run / "application/traceability_app/schema_contract.json").read_text(encoding="utf-8")) == schema_contract(design),
               "database_execution": "NOT_RUN"}
    binding["status"] = "PASS" if all(binding[key] for key in ("ddl_equals_design_projection", "sql_manifest_equals_projection", "schema_equals_design_projection")) else "FAIL"
    write(validation / "sql_delivery_binding.json", binding)
    if binding["status"] != "PASS":
        return {"status": "STATIC_FAILED", "errors": ["Delivered schema/DDL text does not match the statically checked Design projection"]}
    code_hashes = {path.relative_to(run).as_posix(): sha256(path.read_bytes()).hexdigest()
                   for path in (run / "application/traceability_app").glob("*.py")}
    for name in ("application/traceability_app/schema_contract.json", "sql/schema.sql", "sql/sqlserver_manifest.json"):
        code_hashes[name] = sha256((run / name).read_bytes()).hexdigest()
    test_hashes = {str((repo / name).resolve()): sha256((repo / name).read_bytes()).hexdigest() for name in SELECTED}
    for name in ("tests/coding/fakes.py", "tests/coding/__init__.py"):
        test_hashes[str((repo / name).resolve())] = sha256((repo / name).read_bytes()).hexdigest()
    env = os.environ.copy()
    env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                "PYTHONPATH": str(run / "application") + os.pathsep + str(repo / "src"),
                "CODE_AGENT_APPLICATION_ROOT": str(run / "application"),
                "CODE_AGENT_TRACE_PATH": str(validation / "function_execution.json")})
    args = [sys.executable, "-B", "-m", "pytest", *SELECTED, "-q", "--tb=short", "-p", "no:cacheprovider",
            "-p", "traceability_crew.coding.coverage_plugin", "--junitxml=" + str(validation / "pytest.xml"),
            "--basetemp=" + str(validation / "pytest_temp")]
    result = subprocess.run(args, cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8")
    write(validation / "pytest.log", result.stdout + result.stderr)
    suites = ET.parse(validation / "pytest.xml").getroot().findall(".//testsuite")
    totals = {key: sum(int(suite.attrib.get(key, 0)) for suite in suites) for key in ("tests", "failures", "errors", "skipped")}
    execution = json.loads((validation / "function_execution.json").read_text(encoding="utf-8"))
    unchanged = all(sha256((run / name).read_bytes()).hexdigest() == value for name, value in code_hashes.items())
    unchanged = unchanged and all(sha256(Path(name).read_bytes()).hexdigest() == value for name, value in test_hashes.items())
    boundary = execution.get("boundary", {})
    boundary_ok = boundary.get("driver_import_and_sqlite_network_audit_barrier") == "ENFORCED" and not boundary.get("blocked_events")
    obligations = {}
    for node in ast.parse((repo / SELECTED[0]).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in {"FR_TESTS", "UC_TESTS"}:
            obligations[node.targets[0].id] = ast.literal_eval(node.value)
    report = {"status": "PASS" if result.returncode == 0 and unchanged and boundary_ok else "FAIL", "exit_code": result.returncode,
              "total": totals["tests"], "passed": totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"],
              "failed": totals["failures"], "errors": totals["errors"], "skipped": totals["skipped"],
              "suites": SELECTED, "command": args, "fr_tests": obligations["FR_TESTS"], "uc_tests": obligations["UC_TESTS"],
              "passed_nodeids": [node for node, outcome in execution.get("test_outcomes", {}).items() if outcome == "passed"],
              "code_state_unchanged_during_tests": unchanged, "verified_code_hashes": code_hashes,
              "verified_test_hashes": test_hashes, "offline_boundary": boundary, "sql_delivery_binding": binding,
              "database_execution": "NOT_RUN", "test_agent": "NOT_IMPLEMENTED", "test_agent_delivery": "NOT_SENT"}
    write(validation / "test_results.json", report)
    before = json.loads(snapshot.read_text(encoding="utf-8"))
    mismatches = [name for name, expected in before["files"].items()
                  if not Path(name).exists() or sha256(Path(name).read_bytes()).hexdigest() != expected]
    preserved = {"status": "PASS" if not mismatches else "FAIL", "checked_files": len(before["files"]), "mismatches": mismatches,
                 "snapshot_sha256": sha256(snapshot.read_bytes()).hexdigest(), "baseline_sha256": verified["design_handoff_sha256"]}
    write(validation / "preservation.json", preserved)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--design", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    args = parser.parse_args()
    report = verify(Path.cwd(), args.run.resolve(), args.design.resolve(), args.snapshot.resolve())
    print(json.dumps({key: report[key] for key in ("status", "total", "passed", "failed", "errors", "skipped", "code_state_unchanged_during_tests", "offline_boundary", "database_execution") if key in report}, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
