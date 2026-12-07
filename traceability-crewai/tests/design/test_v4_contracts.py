"""Design acceptance regressions: prove missing/misleading handoffs are rejected."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from traceability_crew.design.v4_contracts import build_v4_package, class_code_contract
from traceability_crew.design.v4_validation import validate_v4_package

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json"
SQL = ROOT / "artifacts/code/20261019_offline_r001/sql/schema.sql"


@pytest.fixture
def baseline():
    return json.loads(BASE.read_text(encoding="utf-8"))


@pytest.fixture
def package(baseline):
    return build_v4_package(baseline, SQL.read_text(encoding="utf-8"))


def test_v4_covers_every_class_method_and_preserves_original_evidence(package, baseline):
    assert validate_v4_package(package, baseline)["status"] == "PASS"
    assert package["source_models"] == baseline["source_models"]
    assert package["requirements"] == baseline["requirements"]
    assert len(package["classes"]) == 23
    assert len(package["use_cases"]) == 12
    assert {c["name"] for c in package["classes"]} >= {
        "Artifact", "GenericArtifact", "TraceabilityApplicationService", "TraceEvidence",
        "Repository", "SQLServerRepository", "SQLServerConfig", "DomainError",
    }
    contract = class_code_contract(package)
    assert len(contract["classes"]) == 23
    assert len(contract["methods"]) == sum(len(c["methods"]) for c in package["classes"])
    assert all(r["class_name"] == r["planned_code_class"] for r in contract["classes"])
    assert all(r["method_name"] == r["planned_code_method"] for r in contract["methods"])
    assert package["scope"]["code_generation_authorized"] is False


def test_creation_aliases_share_one_owner_and_exact_error_catalog(package):
    cases = {u["id"]: u for u in package["use_cases"]}
    a, b = cases["UC-create-artifact"], cases["UC-categorize-artifact"]
    assert a["owner_method"] == b["owner_method"] == "create_artifact"
    assert a["error_contract"] == b["error_contract"]
    assert {e["code"] for e in a["error_contract"]} >= {"MISSING_INPUT", "INVALID_CREATOR"}


def test_domain_api_has_real_constructors_nullability_and_edit_collaboration(package):
    classes = {c["name"]: c for c in package["classes"]}
    assert classes["Artifact"]["abstract"] is True
    assert classes["ArtifactType"]["kind"] == "enum"
    assert classes["ArtifactType"]["enum_literals"][0] == "REQUIREMENT_SPEC"
    assert "__init__" in {m["name"] for m in classes["Stakeholder"]["methods"]}
    get_title = next(m for m in classes["Stakeholder"]["methods"] if m["name"] == "getTitle")
    assert get_title["returns"] == "str | None"
    uc = next(u for u in package["use_cases"] if u["id"] == "UC-modify-trace-evidence")
    assert {"class_id": "CL-traceevidence", "method": "applyEdit"} in uc["collaborator_methods"]


@pytest.mark.parametrize("mutation,expected", [
    (lambda p: p["use_cases"][0].pop("owner_class_id"), "owner"),
    (lambda p: p["use_cases"][0].update(owner_method="hangingFunction"), "owner"),
    (lambda p: p["classes"].pop(), "class"),
    (lambda p: p["classes"][4]["methods"].pop(), "method"),
    (lambda p: p["classes"][4].update(planned_code_class="StakeholderRecord"), "class"),
    (lambda p: p["classes"][0]["enum_literals"].append("INVENTED"), "enum"),
    (lambda p: p["classes"][3]["attributes"].pop(), "attribute"),
    (lambda p: p["use_cases"][1]["error_contract"][1].update(code="INVALID_INPUT"), "error"),
    (lambda p: p["database"].update(sql=p["database"]["sql"] + "\n-- changed"), "SQL"),
    (lambda p: p["database"]["tables"][0]["columns"][0].update(name="wrong"), "database"),
    (lambda p: p["requirements"][0].update(requirement_text="changed"), "requirements"),
    (lambda p: p["source_models"]["classes"][0].update(name="Changed"), "source_models"),
    (lambda p: p["scope"].update(code_generation_authorized=True), "authorization"),
    (lambda p: p["ui"]["screens"].pop(), "UI"),
    (lambda p: p["traceability"][next(iter(p["traceability"]))].update(class_ids=[]), "traceability"),
])
def test_invalid_handoff_fails_closed(package, baseline, mutation, expected):
    candidate = deepcopy(package)
    mutation(candidate)
    report = validate_v4_package(candidate, baseline)
    assert report["status"] == "FAIL"
    assert any(expected.lower() in e.lower() for e in report["errors"]), report


def test_missing_evidence_edit_collaborator_is_rejected(package, baseline):
    u = next(u for u in package["use_cases"] if u["id"] == "UC-modify-trace-evidence")
    u["collaborator_methods"] = []
    assert validate_v4_package(package, baseline)["status"] == "FAIL"


def test_bad_signature_and_non_python_constructor_are_rejected(package, baseline):
    c = next(c for c in package["classes"] if c["name"] == "Stakeholder")
    c["methods"][0]["python_signature"] = "Stakeholder(self) -> None"
    assert validate_v4_package(package, baseline)["status"] == "FAIL"


def test_input_is_not_modified_by_builder_or_validator(baseline):
    before = deepcopy(baseline)
    p = build_v4_package(baseline, SQL.read_text(encoding="utf-8"))
    p_before = deepcopy(p)
    validate_v4_package(p, baseline)
    assert baseline == before
    assert p == p_before


@pytest.mark.parametrize("break_contract", [
    lambda p: p["database"]["sql_artifact"].update(sha256="0"*64),
    lambda p: p["classes"][3]["attributes"][0].update(type="str"),
    lambda p: p["ui"]["screens"][0]["fields"].pop(),
    lambda p: p["traceability"][next(iter(p["traceability"]))].update(class_ids=["CL-traceabilityapplicationservice"]),
])
def test_secondary_views_cannot_diverge_from_their_contract(package, baseline, break_contract):
    break_contract(package)
    assert validate_v4_package(package,baseline)["status"] == "FAIL"


def test_structured_signature_default_cannot_differ_from_python_signature(package,baseline):
    m=next(c for c in package["classes"] if c["name"]=="Stakeholder")["methods"][0]
    m["parameters"][2]["default"]="'invented'"
    assert validate_v4_package(package,baseline)["status"] == "FAIL"


def test_domain_storage_projection_uses_child_rows_not_list_columns(package,baseline):
    mapping=package["domain_storage_mapping"]
    assert mapping["Artifact"]["versions"]["columns"]==["artifact_version.artifact_id"]
    assert mapping["Artifact"]["name"]["columns"]==["artifact.Name"]
    mapping["Artifact"]["versions"]["columns"]=["artifact.versions"]
    assert validate_v4_package(package,baseline)["status"]=="FAIL"


def test_rule_creation_can_construct_an_unbound_rule_without_invented_kind(package):
    c=next(c for c in package['classes'] if c['name']=='TraceabilityRule')
    p=next(p for p in c['methods'][0]['parameters'] if p['name']=='candidateKind')
    assert p['type']=='TraceLinkKind | None' and p['default']=='None'


@pytest.mark.parametrize('mutation',[
    lambda p:p.update(class_relationships=[]),
    lambda p:next(c for c in p['classes'] if c['name']=='GenericArtifact').update(extends='MissingClass'),
    lambda p:next(m for c in p['classes'] if c['name']=='TraceabilityApplicationService' for m in c['methods'] if m['name']=='create_artifact').update(errors=['MADE_UP']),
    lambda p:p['ui']['screens'][0].update(error_feedback=['MADE_UP']),
    lambda p:p['domain_storage_mapping']['Artifact']['artifactId'].update(columns=[]),
])
def test_fresh_review_regressions_fail_closed(package,baseline,mutation):
    mutation(package)
    assert validate_v4_package(package,baseline)['status']=='FAIL'


def test_inherited_collaborator_is_attached_to_declaring_method(package):
    row=next(r for r in class_code_contract(package)['methods'] if r['class_name']=='Artifact' and r['method_name']=='getArtifactId')
    assert 'UC-associate-stakeholders' in row['use_case_ids']


def test_code_target_contract_carries_behavior_and_enum_identity(package):
    contract=class_code_contract(package)
    row=next(r for r in contract['methods'] if r['class_name']=='TraceEvidence' and r['method_name']=='applyEdit')
    assert row['errors']==['INVALID_INPUT','INVALID_REFERENCE']
    assert row['logic']
    enum=next(c for c in contract['classes'] if c['class_name']=='ArtifactType')
    assert 'SOURCE_CODE' in enum['enum_literals']
