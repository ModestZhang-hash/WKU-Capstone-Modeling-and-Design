"""FR-only input selection, immutable sources, and v2 provenance contracts."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from traceability_crew.design.inputs import load_design_inputs, load_inputs
from traceability_crew.design.input_scope import INPUT_CONTRACT_VERSION


SUBMISSION = Path(__file__).resolve().parents[2] / "submission" / "assignment3"


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def mixed_inputs(tmp_path: Path) -> tuple[Path, dict]:
    requirements = [
        {"requirement_id": "REQ-F1", "requirement_text": "Create a record", "requirement_type": "FR"},
        {"requirement_id": "REQ-N1", "requirement_text": "SECRET_NFR: respond within 100 milliseconds", "requirement_type": "NFR"},
        {"requirement_id": "REQ-F2", "requirement_text": "Store record name", "requirement_type": None},
    ]
    req_path = tmp_path / "requirements" / "reviewed_requirements.jsonl"
    req_path.parent.mkdir(parents=True)
    req_path.write_text("\n".join(json.dumps(item) for item in requirements) + "\n", encoding="utf-8")
    _write_json(tmp_path / "models" / "use_cases.json", {"use_cases": [{"name": "Create Record", "requirement_ids": ["REQ-F1", "REQ-N1"]}], "actors": [], "modelling_notes": []})
    _write_json(tmp_path / "models" / "classes_revised.json", {"classes": [{"name": "Record"}], "relationships": []})
    _write_json(tmp_path / "models" / "tables.json", {"tables": [{"name": "record", "columns": []}]})
    _write_json(tmp_path / "communication" / "instructor_supplement_provenance.json", {"id": "historical-guidance", "statements": ["SECRET_GUIDANCE"]})
    (tmp_path / "EVALUATION.md").write_text("SECRET_EVALUATION", encoding="utf-8")
    (tmp_path / "diagrams").mkdir()
    for name in ("class.png", "use_case.png", "erd.png"):
        (tmp_path / "diagrams" / name).write_bytes(b"registered visual fixture")
    manifest = {
        "schema_version": "design-input-scope-v1",
        "source_requirements_sha256": sha256(req_path.read_bytes()).hexdigest(),
        "classifications": [{
            "requirement_id": item["requirement_id"],
            "classification": item["requirement_type"] or "FR",
            "requirement_text_sha256": sha256(item["requirement_text"].encode()).hexdigest(),
            "status": "approved_for_design_scope", "classified_by": "test reviewer",
            "rationale": "Concrete capability" if item["requirement_type"] != "NFR" else "Measured latency target",
        } for item in requirements],
    }
    return tmp_path, manifest


def test_current_bundle_is_fr_only_with_registered_diagrams_and_unchanged_sources() -> None:
    source_bytes = (SUBMISSION / "requirements" / "reviewed_requirements.jsonl").read_bytes()
    original = load_inputs(SUBMISSION)
    inputs = load_design_inputs(SUBMISSION)
    assert len(inputs["requirements"]) == 33
    assert all(item["requirement_type"] == "FR" and item["source_requirement_type"] is None for item in inputs["requirements"])
    assert len(inputs["diagrams"]) == 3
    assert {item["type"] for item in inputs["diagrams"]} == {"class_diagram", "use_case_diagram", "er_diagram"}
    assert [len(item["normalized_element_ids"]) for item in inputs["diagrams"]] == [17, 8, 19]
    assert inputs["input_contract_version"] == INPUT_CONTRACT_VERSION
    assert inputs["input_set_sha256"] != original["input_set_sha256"]
    assert inputs["source_input_set_sha256"] == original["input_set_sha256"]
    assert inputs["evaluation"] == "" and inputs["guidance"]["provenance_only"] is True
    assert "statements" not in inputs["guidance"]
    assert set(inputs["auxiliary_provenance"]) == {"evaluation", "guidance"}
    assert (SUBMISSION / "requirements" / "reviewed_requirements.jsonl").read_bytes() == source_bytes
    assert all(item["requirement_type"] is None for item in load_inputs(SUBMISSION)["requirements"])


def test_mixed_fr_nfr_scope_excludes_nfr_text_and_auxiliary_prose(mixed_inputs: tuple[Path, dict]) -> None:
    root, manifest = mixed_inputs
    before = {str(path.relative_to(root)): sha256(path.read_bytes()).hexdigest() for path in root.rglob("*") if path.is_file()}
    inputs = load_design_inputs(root, manifest)
    assert [item["requirement_id"] for item in inputs["requirements"]] == ["REQ-F1", "REQ-F2"]
    assert inputs["input_scope"]["excluded_nfr_ids"] == ["REQ-N1"]
    assert inputs["use_cases"][0]["requirement_ids"] == ["REQ-F1"]
    assert inputs["excluded_model_requirement_references"] == [{"use_case_id": "UC-create-record", "excluded_requirement_ids": ["REQ-N1"]}]
    assert "SECRET_NFR" not in json.dumps(inputs)
    assert "SECRET_GUIDANCE" not in json.dumps(inputs)
    assert "SECRET_EVALUATION" not in json.dumps(inputs)
    assert manifest["classifications"][1]["classification"] == "NFR"
    after = {str(path.relative_to(root)): sha256(path.read_bytes()).hexdigest() for path in root.rglob("*") if path.is_file()}
    assert before == after


@pytest.mark.parametrize("classification", ["UNKNOWN", "", None])
def test_unknown_requirement_classification_is_rejected(mixed_inputs: tuple[Path, dict], classification: object) -> None:
    root, manifest = mixed_inputs
    manifest["classifications"][2]["classification"] = classification
    with pytest.raises(ValueError, match="Unknown requirement classification"):
        load_design_inputs(root, manifest)


def test_unreviewed_requirement_classification_is_rejected(mixed_inputs: tuple[Path, dict]) -> None:
    root, manifest = mixed_inputs
    manifest["classifications"][2]["status"] = "pending"
    with pytest.raises(ValueError, match="Unreviewed"):
        load_design_inputs(root, manifest)


def test_explicit_upstream_type_cannot_be_silently_reclassified(mixed_inputs: tuple[Path, dict]) -> None:
    root, manifest = mixed_inputs
    manifest["classifications"][1]["classification"] = "FR"
    with pytest.raises(ValueError, match="conflicts with explicit upstream type"):
        load_design_inputs(root, manifest)


@pytest.mark.parametrize("problem", ["source", "text", "missing", "extra", "duplicate"])
def test_stale_or_inexact_scope_is_rejected(mixed_inputs: tuple[Path, dict], problem: str) -> None:
    root, manifest = mixed_inputs
    if problem == "source":
        manifest["source_requirements_sha256"] = "0" * 64
    elif problem == "text":
        manifest["classifications"][0]["requirement_text_sha256"] = "0" * 64
    elif problem == "missing":
        manifest["classifications"].pop()
    elif problem == "extra":
        manifest["classifications"].append({**manifest["classifications"][0], "requirement_id": "REQ-EXTRA"})
    else:
        manifest["classifications"].append(deepcopy(manifest["classifications"][0]))
    with pytest.raises(ValueError):
        load_design_inputs(root, manifest)


def test_required_visual_diagram_cannot_be_silently_omitted(mixed_inputs: tuple[Path, dict]) -> None:
    root, manifest = mixed_inputs
    (root / "diagrams" / "erd.png").unlink()
    with pytest.raises(FileNotFoundError, match="er_diagram"):
        load_design_inputs(root, manifest)


def test_scope_change_invalidates_contract_hash(mixed_inputs: tuple[Path, dict]) -> None:
    root, manifest = mixed_inputs
    first = load_design_inputs(root, manifest)
    manifest["classifications"][2]["rationale"] = "Reviewed concrete data-storage behavior"
    second = load_design_inputs(root, manifest)
    assert first["input_set_sha256"] != second["input_set_sha256"]
    assert first["source_input_set_sha256"] == second["source_input_set_sha256"]
