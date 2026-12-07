"""Read the already produced Req–Modeling deliverables without changing them."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re


INPUT_FILES = {
    "requirements": "requirements/reviewed_requirements.jsonl",
    "use_cases": "models/use_cases.json",
    "classes": "models/classes_revised.json",
    "tables": "models/tables.json",
    "evaluation": "EVALUATION.md",
    "guidance": "communication/instructor_supplement_provenance.json",
}


def stable_id(prefix: str, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"{prefix}-{slug}"


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected object: {path}")
    return value


def load_inputs(root: str | Path) -> dict:
    base = Path(root).resolve()
    paths = {key: base / relative for key, relative in INPUT_FILES.items()}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Design inputs missing: " + ", ".join(missing))
    hashes = {key: sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}
    requirements = [json.loads(line) for line in paths["requirements"].read_text(encoding="utf-8").splitlines() if line.strip()]
    use_case_doc = _json(paths["use_cases"])
    class_doc = _json(paths["classes"])
    table_doc = _json(paths["tables"])
    guidance = _json(paths["guidance"])
    if not requirements or not use_case_doc.get("use_cases") or not class_doc.get("classes") or not table_doc.get("tables"):
        raise ValueError("The upstream deliverable has an empty required section")
    req_ids = [item["requirement_id"] for item in requirements]
    if len(req_ids) != len(set(req_ids)):
        raise ValueError("Duplicate requirement IDs")
    for key, items, prefix in (
        ("use_cases", use_case_doc["use_cases"], "UC"),
        ("classes", class_doc["classes"], "CL"),
        ("tables", table_doc["tables"], "TB"),
    ):
        for item in items:
            item["design_input_id"] = stable_id(prefix, item["name"])
        ids = [item["design_input_id"] for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Duplicate normalized {key} IDs")
    for use_case in use_case_doc["use_cases"]:
        unknown = set(use_case.get("requirement_ids", [])) - set(req_ids)
        if unknown:
            raise ValueError(f"Use case {use_case['name']} references unknown requirements: {sorted(unknown)}")
    return {
        "requirements": requirements,
        "use_cases": use_case_doc["use_cases"],
        "classes": class_doc["classes"],
        "class_relationships": class_doc.get("relationships", []),
        "tables": table_doc["tables"],
        "actors": use_case_doc.get("actors", []),
        "modelling_notes": use_case_doc.get("modelling_notes", []),
        "evaluation": paths["evaluation"].read_text(encoding="utf-8"),
        "guidance": guidance,
        "input_files": {key: {"path": str(paths[key]), "sha256": hashes[key]} for key in paths},
        "input_set_sha256": sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
        "review_status": "33 active reviewed candidates; triage approved, individual requirements and inferred use cases not all approved",
    }


def load_design_inputs(root: str | Path, scope_manifest: str | Path | dict | None = None) -> dict:
    """Load v2 FR-only inputs; keep ``load_inputs`` unchanged for old run replay."""
    from traceability_crew.design.input_scope import build_design_inputs

    return build_design_inputs(root, scope_manifest)
