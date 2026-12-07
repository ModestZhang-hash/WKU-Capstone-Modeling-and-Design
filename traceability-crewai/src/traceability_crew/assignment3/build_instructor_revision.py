"""Build a traceable post-run revision for the instructor's artifact-creation guidance.

This reuses reviewed agent outputs. It does not claim a fresh CrewAI/DeepSeek run.
"""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

from traceability_crew.assignment3.erd import render_erd
from traceability_crew.assignment3.handoff import receive_complete_handoff
from traceability_crew.assignment3.papyrus_project import create_papyrus_project
from traceability_crew.assignment3.uml_previews import render_uml_previews


PROJECT = Path(__file__).resolve().parents[3]
SOURCE_RUN = PROJECT / "artifacts" / "assignment3" / "20260924_r002"
REVISION = PROJECT / "artifacts" / "assignment3" / "20260926_r003"
SOURCE_DOCX = PROJECT.parent / "framework" / "Traceability new model.docx"
GUIDANCE_ID = "user_reported_instructor_guidance_2026-09-26"
JAVA = PROJECT.parent / ".codex_tmp" / "papyrus_desktop" / "Papyrus" / "plugins" / "org.eclipse.justj.openjdk.hotspot.jre.full.win32.x86_64_21.0.9.v20251105-0741" / "jre" / "bin" / "java.exe"
PLANTUML = PROJECT.parent / ".codex_tmp" / "plantuml-1.2026.8.jar"
XMI = "http://www.omg.org/XMI"


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def event(log: Path, name: str, **fields: object) -> None:
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": name, "at_utc": datetime.now(timezone.utc).isoformat(), **fields}, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> None:
    assert SOURCE_DOCX.is_file() and JAVA.is_file() and PLANTUML.is_file()
    REVISION.mkdir(parents=True, exist_ok=True)
    req_dir = REVISION / "requirements"
    schema_dir = REVISION / "schema"
    model_dir = REVISION / "modeling"
    communication = REVISION / "communication"
    for directory in (req_dir, schema_dir, model_dir, communication):
        directory.mkdir(parents=True, exist_ok=True)

    reviewed_reqs = SOURCE_RUN / "requirements" / "requirements_reviewed_20260926.jsonl"
    shutil.copy2(reviewed_reqs, req_dir / "requirements_reviewed.jsonl")
    shutil.copy2(SOURCE_RUN / "requirements" / "review_decisions_20260926.json", req_dir / "review_decisions.json")
    requirements = [json.loads(line) for line in reviewed_reqs.read_text(encoding="utf-8").splitlines() if line.strip()]
    original_classes = json.loads((SOURCE_RUN / "schema" / "classes.json").read_text(encoding="utf-8"))
    classes = json.loads(json.dumps(original_classes))
    classes["classes"].append({
        "name": "ArtifactFactory", "kind": "class", "abstract": False, "extends": None,
        "attributes": [],
        "operations": [{
            "name": "create",
            "parameters": "artifactId:String, name:String, versionId:String, type:ArtifactType",
            "return_type": "Artifact",
            "guidance_reference": GUIDANCE_ID,
            "design_note": "Returns a concrete Artifact subtype selected by type and establishes its initial Version.",
        }],
        "literals": [], "source_references": [GUIDANCE_ID],
        "provenance": "Supplemental design derived from user-reported instructor guidance; absent from source DOCX.",
    })
    write_json(schema_dir / "classes.json", classes)
    tables = json.loads((SOURCE_RUN / "schema" / "tables.json").read_text(encoding="utf-8"))
    write_json(schema_dir / "tables.json", tables)

    required_columns = {
        "artifact": {"artifact_id", "Name", "artifact_type_id"},
        "artifact_version": {"version_id", "artifact_id"},
        "artifact_type": {"artifact_type_id", "type_name"},
    }
    table_columns = {table["name"]: {col["name"] for col in table["columns"]} for table in tables["tables"]}
    for table_name, columns in required_columns.items():
        if not columns <= table_columns.get(table_name, set()):
            raise ValueError(f"Missing input-mapping columns in {table_name}: {columns - table_columns.get(table_name, set())}")

    use_cases = json.loads((SOURCE_RUN / "modeling" / "use_cases_reviewed_evidence_20260926.json").read_text(encoding="utf-8"))
    create_cases = [case for case in use_cases["use_cases"] if case["name"] == "Create Artifact"]
    if len(create_cases) != 1:
        raise ValueError("Expected exactly one Create Artifact use case")
    create_cases[0]["input_contract"] = [
        {"name": "artifactId", "type": "String", "maps_to": "artifact.artifact_id"},
        {"name": "name", "type": "String", "maps_to": "artifact.Name"},
        {"name": "versionId", "type": "String", "maps_to": "artifact_version.version_id"},
        {"name": "type", "type": "ArtifactType", "maps_to": "artifact_type.type_name via artifact.artifact_type_id"},
    ]
    create_cases[0]["input_contract_provenance"] = GUIDANCE_ID
    create_cases[0]["input_contract_note"] = "Interpretation of 'version' as an initial version identifier; input requiredness was not specified."
    write_json(model_dir / "use_cases.json", use_cases)

    source_hash = sha256(SOURCE_DOCX.read_bytes()).hexdigest()
    if source_hash != "61d5744b0b6e422a55c156ee72e79c2e67b9154093a54e3234aac906a6285e86":
        raise ValueError("Instructor domain-model DOCX differs from the original run")
    supplement = {
        "id": GUIDANCE_ID,
        "provenance": "User-reported instructor guidance in this conversation, not text extracted from the DOCX",
        "statements": [
            "Classes have data and functions/methods.",
            "A create() function creates artifacts.",
            "Possible creation inputs are artifact id, name, version, and type.",
            "The class diagram should show attributes and methods.",
        ],
        "interpretation": "version is represented as versionId:String; whether inputs are required is unspecified",
    }
    write_json(REVISION / "instructor_supplement_provenance.json", supplement)
    message = {
        "schema_version": "assignment3.reviewed_revision_handoff.v1",
        "sender": "Reviewed Requirement Agent outputs with instructor-guidance augmentation",
        "recipient": "Modeling AI Agent",
        "source_docx": str(SOURCE_DOCX),
        "source_sha256": source_hash,
        "upstream_run": str(SOURCE_RUN),
        "supplemental_guidance": supplement,
        "requirements": requirements,
        "classes": classes["classes"],
        "class_relationships": classes["relationships"],
        "tables": tables["tables"],
    }
    canonical = json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    message_path = communication / "requirement_to_modeling_message.json"
    message_path.write_bytes(canonical + b"\n")
    digest = sha256(canonical).hexdigest()
    comm_log = communication / "communication.jsonl"
    comm_log.write_text("", encoding="utf-8")
    event(comm_log, "message_sent", sender=message["sender"], recipient=message["recipient"], message_sha256=digest, requirement_count=len(requirements), class_count=len(classes["classes"]), table_count=len(tables["tables"]))
    received = receive_complete_handoff(message_path)
    assert received == message

    tool_log = REVISION / "modeling_tool_calls.jsonl"
    tool_log.write_text("", encoding="utf-8")
    papyrus_dir = model_dir / "papyrus_project"
    event(tool_log, "tool_invocation", tool="Papyrus project writer", input_message_sha256=digest)
    create_papyrus_project(classes["classes"], classes["relationships"], use_cases, papyrus_dir, project_name="Assignment3TraceabilityRevision")
    event(tool_log, "tool_result", tool="Papyrus project writer", output=str(papyrus_dir))

    preview_dir = model_dir / "uml_previews"
    event(tool_log, "tool_invocation", tool="PlantUML UML renderer", input_message_sha256=digest)
    render_uml_previews(classes["classes"], classes["relationships"], use_cases, preview_dir, java_path=JAVA, plantuml_jar=PLANTUML)
    render_png = subprocess.run([str(JAVA), "-jar", str(PLANTUML), "-tpng", str(preview_dir / "traceability_class.puml"), str(preview_dir / "traceability_use_case.puml")], capture_output=True, text=True, timeout=180)
    if render_png.returncode:
        raise RuntimeError(render_png.stderr)
    event(tool_log, "tool_result", tool="PlantUML UML renderer", output=str(preview_dir))

    erd_dir = model_dir / "erd"
    event(tool_log, "tool_invocation", tool="PlantUML Information Engineering ERD", input_message_sha256=digest)
    render_erd(tables["tables"], erd_dir, java_path=JAVA, plantuml_jar=PLANTUML)
    erd_png = subprocess.run([str(JAVA), "-jar", str(PLANTUML), "-tpng", str(erd_dir / "traceability_erd.puml")], capture_output=True, text=True, timeout=180)
    if erd_png.returncode:
        raise RuntimeError(erd_png.stderr)
    creation_tables = [
        {**table, "columns": [column for column in table["columns"] if column["name"] in required_columns[table["name"]]]}
        for table in tables["tables"] if table["name"] in required_columns
    ]
    focused_erd_dir = model_dir / "erd_creation_focus"
    render_erd(creation_tables, focused_erd_dir, java_path=JAVA, plantuml_jar=PLANTUML)
    focused_erd_png = subprocess.run([str(JAVA), "-jar", str(PLANTUML), "-tpng", str(focused_erd_dir / "traceability_erd.puml")], capture_output=True, text=True, timeout=180)
    if focused_erd_png.returncode:
        raise RuntimeError(focused_erd_png.stderr)
    event(tool_log, "tool_result", tool="PlantUML Information Engineering ERD", output=str(erd_dir))

    focused_source = """@startuml
title Artifact Creation — Focused Class View
skinparam classAttributeIconSize 0
left to right direction
class ArtifactFactory {
  +create(artifactId:String, name:String, versionId:String, type:ArtifactType) : Artifact
}
abstract class Artifact {
  -artifactId : String
  -name : String
  -locationURI : String
  -description : String
}
class Version {
  -versionId : String
  -changeComment : String
}
enum ArtifactType {
  REQUIREMENT_SPEC
  ARCHITECTURE_MODEL
  SOURCE_CODE
  TEST_CASE
  HARDWARE_SPEC
  SIMULATION_OUTPUT
  DOCUMENT
  INTERFACE_DEFINITION
}
ArtifactFactory ..> Artifact : creates
Artifact "1" -- "*" Version : has
Artifact "*" -- "1" ArtifactType : isOfType
@enduml
"""
    focused_path = preview_dir / "artifact_creation_focus.puml"
    focused_path.write_text(focused_source, encoding="utf-8")
    for format_flag in ("-tsvg", "-tpng"):
        focus_render = subprocess.run([str(JAVA), "-jar", str(PLANTUML), format_flag, str(focused_path)], capture_output=True, text=True, timeout=180)
        if focus_render.returncode:
            raise RuntimeError(focus_render.stderr)

    uml = ET.parse(papyrus_dir / "Traceability.uml").getroot()
    creation = [node for node in uml.iter() if node.tag.endswith("ownedOperation") and node.get("name") == "create"]
    if len(creation) != 1:
        raise ValueError("Papyrus UML does not contain exactly one create operation")
    parameters = [(node.get("name"), node.get("direction"), node.get("type")) for node in creation[0] if node.tag.endswith("ownedParameter")]
    if [p[0] for p in parameters if p[1] == "in"] != ["artifactId", "name", "versionId", "type"]:
        raise ValueError(f"Papyrus creation parameters differ from the agreed contract: {parameters}")
    if not any(p[1] == "return" for p in parameters):
        raise ValueError("Papyrus create operation lacks an Artifact return type")
    class_source = (preview_dir / "traceability_class.puml").read_text(encoding="utf-8")
    if "+create(artifactId:String, name:String, versionId:String, type:ArtifactType) : Artifact" not in class_source:
        raise ValueError("Rendered class source lacks the full create signature")
    if "+isLinkValid(source:Artifact, target:Artifact) : Boolean" not in class_source:
        raise ValueError("Existing isLinkValid parameters were not preserved")
    required_images = [
        preview_dir / "traceability_class.svg", preview_dir / "traceability_class.png",
        preview_dir / "traceability_use_case.svg", preview_dir / "traceability_use_case.png",
        preview_dir / "artifact_creation_focus.svg", preview_dir / "artifact_creation_focus.png",
        erd_dir / "traceability_erd.svg", erd_dir / "traceability_erd.png",
        focused_erd_dir / "traceability_erd.svg", focused_erd_dir / "traceability_erd.png",
    ]
    if any(not path.is_file() or path.stat().st_size == 0 for path in required_images):
        raise ValueError("One or more diagram renders are missing")

    (REVISION / "README_REVISION.md").write_text("""# Instructor guidance revision — 2026-09-26

This revision uses the 33 user-reviewed candidate requirements, the original 19 tables, and the original class model augmented with `ArtifactFactory.create(artifactId, name, versionId, type): Artifact`. It is a documented post-run revision of the CrewAI/DeepSeek outputs, **not a fresh AI inference run**. The only domain-model source remains `Traceability new model.docx`; the creation-operation design follows later instructor guidance reported by the user, recorded in `instructor_supplement_provenance.json`.

## Input interpretation and model mapping

| Create input | UML | Relational model |
|---|---|---|
| `artifactId` | `Artifact.artifactId: String` | `artifact.artifact_id` primary key |
| `name` | `Artifact.name: String` | `artifact.Name` |
| `versionId` | `Version.versionId: String` | `artifact_version.version_id`; `artifact_version.artifact_id` links the new version to its artifact |
| `type` | `ArtifactType` enum and Artifact association | `artifact_type.type_name` maps through `artifact.artifact_type_id` |

The instructor's word `version` is interpreted here as the initial `versionId`. The guidance does not state whether any input is optional, so no requiredness is claimed beyond the existing table constraints. `ArtifactFactory` is a supplemental design class, not a class extracted from the DOCX. It represents creation of a concrete `Artifact` subtype selected by `type` and its initial `Version`.

## Deliverables

- `modeling/papyrus_project/Traceability.uml`, `.notation`, `.di`: revised editable Papyrus project containing the four typed `create` parameters and the original `isLinkValid` parameters.
- `modeling/uml_previews/traceability_class.svg` / `.png`: full class view with attributes and methods.
- `modeling/uml_previews/artifact_creation_focus.svg` / `.png`: focused view of the creation contract.
- `modeling/uml_previews/traceability_use_case.svg` / `.png`: Create Artifact use case with an input note. The actor and all eight use cases remain inferred and need human review.
- `modeling/erd/traceability_erd.svg` / `.png`: unchanged 19-table schema, rendered anew with explicit input mapping above.
- `modeling/erd_creation_focus/traceability_erd.svg` / `.png`: readable three-table view of artifact creation fields and keys.
- `communication/`: reviewed-output-to-modeling handoff message and send/receive log; `modeling_tool_calls.jsonl` records tool invocations.

Papyrus native GUI export is not recorded as complete in this revision. The PNGs in `uml_previews` are PlantUML renders, not Papyrus exports. The 2026-09-24 Papyrus-native PNGs show the prior model and should not be presented as revised diagrams. Group-authored human comments on the revised diagrams remain outstanding.
""", encoding="utf-8")
    write_json(REVISION / "VERIFICATION.json", {
        "status": "PASS_REVISED_MODEL_STRUCTURE_AND_RENDERING",
        "source_sha256": source_hash,
        "handoff_sha256": digest,
        "active_requirements": len(requirements),
        "classes": len(classes["classes"]),
        "tables": len(tables["tables"]),
        "create_operation_input_names": [p[0] for p in parameters if p[1] == "in"],
        "papyrus_project_generated": True,
        "papyrus_native_gui_export_completed": False,
        "rendered_svg_and_png": True,
    })
    print(f"Revised run: {REVISION}; handoff={digest}; create inputs={[p[0] for p in parameters if p[1] == 'in']}")


if __name__ == "__main__":
    main()
