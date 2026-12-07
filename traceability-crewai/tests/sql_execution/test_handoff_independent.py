"""Independent source/handoff checks without importing the legacy AI runtime."""

import ast
from dataclasses import fields
import hashlib
from pathlib import Path
import sys

import pytest

from traceability_sql_agent.baseline import (
    AcceptedBaseline, DESIGN_SHA256, DDL_SHA256, SCRIPT_REFERENCE,
)
from traceability_sql_agent.contracts import AgentError, SQLExecutionRequest, TargetProfile
from traceability_sql_agent.handoff import prepare_request


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = PROJECT_ROOT / "src" / "traceability_sql_agent"


def test_handoff_has_exact_accepted_design_fields():
    assert [field.name for field in fields(SQLExecutionRequest)] == [
        "request_id", "operation", "target_profile_reference", "database_name",
        "script_reference", "script_sha256", "design_sha256",
    ]


def test_handoff_consumes_the_verified_frozen_code_delivery():
    baseline = AcceptedBaseline(PROJECT_ROOT)
    snapshot = baseline.verify()
    request = prepare_request(baseline, "independent-handoff")
    assert request.operation == "PROVISION_EMPTY_SCHEMA"
    assert request.target_profile_reference == TargetProfile().reference
    assert request.database_name == TargetProfile().database
    assert request.script_reference == SCRIPT_REFERENCE
    assert request.script_sha256 == DDL_SHA256 == hashlib.sha256(snapshot.ddl_bytes).hexdigest()
    assert request.design_sha256 == DESIGN_SHA256
    assert snapshot.evidence["database_activity"] == "NOT_RUN"
    assert len(snapshot.evidence["requirements"]) == 33
    assert len(snapshot.evidence["use_cases"]) == 12
    assert len(snapshot.expected_catalog["tables"]) == 19


def test_missing_accepted_baseline_cannot_create_a_request(tmp_path):
    with pytest.raises(AgentError) as error:
        prepare_request(AcceptedBaseline(tmp_path), "missing-baseline")
    assert error.value.code == "DIGEST_MISMATCH"


def test_handoff_never_imports_the_old_crewai_package():
    assert not any(name == "traceability_crew" or name.startswith("traceability_crew.") for name in sys.modules)


def test_new_package_has_no_legacy_imports_or_import_time_driver_loading():
    forbidden = {"traceability_crew", "crewai", "sqlite3", "pymssql", "subprocess"}
    checked = []
    for path in sorted(PACKAGE_ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        checked.append(path.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] not in forbidden for alias in node.names), path.name
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in forbidden, path.name
        for node in tree.body:
            if isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] != "pyodbc" for alias in node.names), path.name
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "pyodbc", path.name
    assert {"agent.py", "backend.py", "baseline.py", "catalog.py", "contracts.py", "handoff.py", "store.py"} <= set(checked)


def test_request_field_types_and_validation_are_not_bypassed_by_dict_adapter():
    request = prepare_request(AcceptedBaseline(PROJECT_ROOT), "dict-roundtrip")
    assert SQLExecutionRequest.from_dict(request.as_dict()) == request
    value = request.as_dict()
    value["script_sha256"] = None
    with pytest.raises(AgentError) as error:
        SQLExecutionRequest.from_dict(value)
    assert error.value.code == "INVALID_REQUEST"
