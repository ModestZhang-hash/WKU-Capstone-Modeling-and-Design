"""Run only the SQL Agent's connection-free verification under live-stage offline readiness guards."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from xml.etree import ElementTree


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    output = Path(args.output).resolve()
    if not output.is_relative_to((project / "artifacts/database").resolve()):
        raise SystemExit("Verification output must be in the database-stage artifact tree")
    output.mkdir(parents=True, exist_ok=True)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(project / "src"))
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    blocked = {"native_odbc_connect": 0, "sqlite_connect": 0, "network_connect": 0, "database_process": 0}

    def audit(event, values):
        if event.startswith("sqlite3.connect"):
            blocked["sqlite_connect"] += 1
            raise RuntimeError("LIVE_READINESS forbids every SQLite connection")
        if event in {"socket.connect", "socket.connect_ex"}:
            blocked["network_connect"] += 1
            raise RuntimeError("Offline SQL Agent verification forbids network connections")
        if event == "os.system" or (event == "subprocess.Popen" and any(
            word in str(values).lower() for word in ("sqllocaldb", "sqlservr", "sqlcmd", "osql.exe", "msiexec")
        )):
            blocked["database_process"] += 1
            raise RuntimeError("Offline SQL Agent verification forbids database/installer process launches")

    sys.addaudithook(audit)
    import pyodbc

    def forbidden_connect(*args, **kwargs):
        blocked["native_odbc_connect"] += 1
        raise RuntimeError("LIVE_READINESS forbids native ODBC connections")

    pyodbc.connect = forbidden_connect
    import pytest
    suite = project / "tests/sql_execution"
    tracked = sorted((project / "src/traceability_sql_agent").glob("*.py")) + sorted((project / "src/traceability_localdb_runtime").glob("*.py")) + sorted(suite.glob("*.py")) + sorted(project.glob("tools/*localdb*.py")) + [project / "tools/verify_sql_agent_live_readiness.py"]
    before = {str(p.relative_to(project)): sha256(p.read_bytes()).hexdigest() for p in tracked}
    xml_path = output / "pytest.xml"
    status = pytest.main([
        str(suite), "-q", "-p", "no:cacheprovider", "--confcutdir", str(suite),
        "--basetemp", str(output / "pytest_temp"), "--junitxml", str(xml_path),
    ])
    after = {str(p.relative_to(project)): sha256(p.read_bytes()).hexdigest() for p in tracked}
    summary = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    if xml_path.exists():
        root = ElementTree.parse(xml_path).getroot()
        suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
        for testsuite in suites:
            for name in summary:
                summary[name] += int(testsuite.attrib.get(name, 0))
    summary["passed"] = summary["tests"] - summary["failures"] - summary["errors"] - summary["skipped"]
    result = {
        "stage": "LIVE_READINESS", "scope": "Pure Python and recording/cursor doubles only",
        "status": "PASS" if status == 0 and before == after and not any(blocked.values()) else "FAIL",
        "pytest_exit_code": int(status), "summary": summary,
        "guards": {"installed": True, "blocked_attempts": blocked, "pyodbc_connect_replaced": True,
            "pytest_plugin_autoload": False, "historical_suites_collected": False},
        "source_hashes_before": before, "source_hashes_after": after, "source_unchanged": before == after,
        "database_connections": "NOT_RUN", "sql_execution": "NOT_RUN",
        "localdb_instance_creation_or_start": "NOT_RUN", "ddl_execution": "NOT_RUN",
        "test_agent_execution_or_dispatch": "NOT_RUN",
    }
    if result["status"] == "PASS":
        from traceability_sql_agent.cli import main as cli_main
        simulation = output.parent / "handoff" / output.name / "simulation"
        result["simulation_exit_code"] = cli_main([
            "--project-root", str(project), "simulate", "--output", str(simulation),
            "--request-id", "c4a-offline-20261020-r001",
        ])
        if result["simulation_exit_code"] != 0:
            result["status"] = "FAIL"
    result["guards"]["blocked_attempts"] = dict(blocked)
    if any(blocked.values()):
        result["status"] = "FAIL"
    (output / "test_results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "summary", "guards", "source_unchanged")}, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
