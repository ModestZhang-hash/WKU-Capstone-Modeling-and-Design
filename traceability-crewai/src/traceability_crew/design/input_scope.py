"""Explicit FR-only Design input selection over immutable upstream deliverables.

The scope manifest is a Design-stage classification, not an edit or reapproval of
Req output. PNG diagrams are registered as visual sources; the associated model
JSON supplies their structured semantics to the text-only local Design agent.
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


INPUT_CONTRACT_VERSION = "design-inputs-v2-fr-only-20261016"
DEFAULT_SCOPE_MANIFEST = Path(__file__).resolve().parents[3] / "design_specs" / "20261016" / "input_scope.json"
DIAGRAM_FILES = {
    "class_diagram": ("diagrams/class.png", "classes", "classes"),
    "use_case_diagram": ("diagrams/use_case.png", "use_cases", "use_cases"),
    "er_diagram": ("diagrams/erd.png", "tables", "tables"),
}


def _digest(value: object) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _read_manifest(path_or_manifest: str | Path | dict | None) -> tuple[dict, dict]:
    if isinstance(path_or_manifest, dict):
        document = deepcopy(path_or_manifest)
        provenance = {"path": None, "sha256": _digest(document), "hash_encoding": "canonical JSON"}
    else:
        path = Path(path_or_manifest) if path_or_manifest is not None else DEFAULT_SCOPE_MANIFEST
        path = path.resolve()
        document = json.loads(path.read_text(encoding="utf-8"))
        provenance = {"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest(), "hash_encoding": "file bytes"}
    if not isinstance(document, dict):
        raise ValueError("Design scope manifest must be an object")
    if document.get("schema_version") != "design-input-scope-v1":
        raise ValueError("Unsupported Design scope manifest schema_version")
    return document, provenance


def classify_requirements(requirements: list[dict], manifest: dict, source_sha256: str) -> tuple[list[dict], dict]:
    """Select only explicitly reviewed FRs; reject stale, unknown or conflicting scope.

    A null upstream type can be resolved in the separate Design manifest. An
    explicitly typed upstream FR/NFR cannot be silently reclassified. Excluded
    NFR text is never returned in the Design task context.
    """
    if manifest.get("source_requirements_sha256") != source_sha256:
        raise ValueError("Design requirement scope is stale: source SHA-256 mismatch")
    entries = manifest.get("classifications")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Design scope must classify every upstream requirement")
    by_id = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("requirement_id"), str):
            raise ValueError("Every Design scope entry requires a requirement_id")
        req_id = entry["requirement_id"]
        if req_id in by_id:
            raise ValueError(f"Duplicate Design scope requirement ID: {req_id}")
        if entry.get("classification") not in {"FR", "NFR"}:
            raise ValueError(f"Unknown requirement classification: {req_id}")
        if entry.get("status") != "approved_for_design_scope" or not entry.get("rationale") or not entry.get("classified_by"):
            raise ValueError(f"Unreviewed Design requirement classification: {req_id}")
        by_id[req_id] = entry
    req_ids = [item["requirement_id"] for item in requirements]
    if len(req_ids) != len(set(req_ids)):
        raise ValueError("Duplicate upstream requirement IDs")
    if set(by_id) != set(req_ids):
        raise ValueError("Design scope IDs must exactly match upstream requirement IDs")
    selected = []
    selected_scope = []
    excluded_ids = []
    for item in requirements:
        req_id = item["requirement_id"]
        entry = by_id[req_id]
        if entry.get("requirement_text_sha256") != sha256(item["requirement_text"].encode("utf-8")).hexdigest():
            raise ValueError(f"Design scope requirement text hash mismatch: {req_id}")
        original_type = item.get("requirement_type")
        normalized = {"FUNCTIONAL": "FR", "FUNCTIONAL_REQUIREMENT": "FR", "NON_FUNCTIONAL": "NFR", "NON-FUNCTIONAL": "NFR", "NON_FUNCTIONAL_REQUIREMENT": "NFR"}.get(str(original_type).upper(), str(original_type).upper())
        if original_type is not None and normalized not in {"FR", "NFR"}:
            raise ValueError(f"Unrecognized explicit upstream requirement type: {req_id}")
        if original_type is not None and normalized != entry["classification"]:
            raise ValueError(f"Design classification conflicts with explicit upstream type: {req_id}")
        if entry["classification"] == "NFR":
            excluded_ids.append(req_id)
            continue
        copied = deepcopy(item)
        copied["source_requirement_type"] = original_type
        copied["requirement_type"] = "FR"
        selected.append(copied)
        selected_scope.append(deepcopy(entry))
    if not selected:
        raise ValueError("Design requires at least one Functional Requirement")
    return selected, {
        "classification_authority": "Design-stage classification under user-authorized FR-only adaptation; not upstream Req or instructor per-item approval",
        "selected_fr_ids": [item["requirement_id"] for item in selected],
        "excluded_nfr_ids": excluded_ids,
        "classifications": selected_scope,
        "upstream_requirements_unchanged": True,
        "req_agent_contract": "Req Agent retains FR and NFR output responsibilities; Design consumes FR only",
    }


def build_design_inputs(root: str | Path, scope_manifest: str | Path | dict | None = None) -> dict:
    """Return the four approved Design input types with versioned provenance.

    Legacy review/guidance text is retained only by file hash. The compatibility
    guidance ID is a provenance reference and never a business-input category.
    """
    from traceability_crew.design.inputs import load_inputs

    base = Path(root).resolve()
    legacy = load_inputs(base)
    manifest, scope_provenance = _read_manifest(scope_manifest)
    requirements, selection = classify_requirements(
        legacy["requirements"], manifest, legacy["input_files"]["requirements"]["sha256"]
    )
    selected_ids = {item["requirement_id"] for item in requirements}
    use_cases = deepcopy(legacy["use_cases"])
    # References to excluded NFRs remain recorded as IDs in provenance, never as
    # a task requirement. An interaction goal cannot silently acquire a new FR.
    removed_references = []
    for use_case in use_cases:
        original_ids = use_case.get("requirement_ids", [])
        excluded = [req_id for req_id in original_ids if req_id not in selected_ids]
        if excluded:
            removed_references.append({"use_case_id": use_case["design_input_id"], "excluded_requirement_ids": excluded})
        use_case["requirement_ids"] = [req_id for req_id in original_ids if req_id in selected_ids]
    diagrams = []
    business_files = {key: deepcopy(legacy["input_files"][key]) for key in ("requirements", "use_cases", "classes", "tables")}
    for diagram_type, (relative, model_key, ids_key) in DIAGRAM_FILES.items():
        path = base / relative
        if not path.is_file():
            raise FileNotFoundError(f"Required Design {diagram_type} missing: {path}")
        digest = sha256(path.read_bytes()).hexdigest()
        business_files[diagram_type] = {"path": str(path), "sha256": digest}
        diagrams.append({
            "type": diagram_type, "path": str(path), "sha256": digest,
            "semantic_model": deepcopy(legacy["input_files"][model_key]),
            "normalized_element_ids": [item["design_input_id"] for item in legacy[ids_key]],
            "consumption": "Registered visual diagram; structured JSON counterpart consumed by text-only local Agent",
            "alignment_validation": "Source-bundle association and file hashes; no claim of pixel-to-model equivalence validation",
        })
    auxiliary = {key: deepcopy(legacy["input_files"][key]) for key in ("evaluation", "guidance")}
    business_hashes = {key: value["sha256"] for key, value in business_files.items()}
    contract_hash = _digest({"contract_version": INPUT_CONTRACT_VERSION, "business_inputs": business_hashes, "scope_manifest_sha256": scope_provenance["sha256"], "selected_fr_ids": selection["selected_fr_ids"]})
    return {
        "requirements": requirements,
        "use_cases": use_cases,
        "classes": deepcopy(legacy["classes"]),
        "class_relationships": deepcopy(legacy["class_relationships"]),
        "tables": deepcopy(legacy["tables"]),
        "actors": deepcopy(legacy["actors"]),
        "modelling_notes": deepcopy(legacy["modelling_notes"]),
        "evaluation": "",
        "guidance": {"id": legacy["guidance"]["id"], "provenance_only": True},
        "diagrams": diagrams,
        "input_scope": selection,
        "input_contract_version": INPUT_CONTRACT_VERSION,
        "scope_manifest": scope_provenance,
        "input_files": business_files,
        "auxiliary_provenance": auxiliary,
        "excluded_model_requirement_references": removed_references,
        "source_input_set_sha256": legacy["input_set_sha256"],
        "input_set_sha256": contract_hash,
        "review_status": "FR-only Design-stage selection; original requirement/model evidence approval status preserved",
    }
