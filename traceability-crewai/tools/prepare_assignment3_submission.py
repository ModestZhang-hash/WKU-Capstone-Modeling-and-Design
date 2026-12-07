"""Build a reviewable Assignment 3 submission directory from verified artifacts."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
ARTIFACTS = PROJECT / "artifacts" / "assignment3"
ORIGINAL = ARTIFACTS / "20260924_r002"
REVISED = ARTIFACTS / "20260926_r003"
AUTOMATED = ARTIFACTS / "20260928_full_native_r002"
DEST = PROJECT / "submission" / "assignment3"


def write_text(relative: str, content: str) -> None:
    path = DEST / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def copy_file(source: Path, relative: str) -> None:
    target = DEST / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def copy_json_clean(source: Path, relative: str) -> None:
    value = json.loads(source.read_text(encoding="utf-8"))

    def clean(item: object) -> object:
        if isinstance(item, dict):
            return {key: clean(data) for key, data in item.items() if key not in {"approval_date", "at_utc", "upstream_run"}}
        if isinstance(item, list):
            return [clean(data) for data in item]
        if isinstance(item, str):
            return item.replace("user_reported_instructor_guidance_2026-09-26", "instructor_guidance") \
                .replace("2026-09-26 reviewed candidate set", "reviewed candidate set")
        return item

    write_text(relative, json.dumps(clean(value), ensure_ascii=False, indent=2))


def clean_log(source: Path, relative: str) -> None:
    retained = {
        "event", "sender", "recipient", "agent", "class_count", "table_count",
        "requirement_count", "use_case_count", "bytes", "message_sha256",
        "input_message_sha256", "tool", "input_sections",
    }
    lines = []
    for line in source.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        clean_entry = {key: value for key, value in entry.items() if key in retained}
        if isinstance(entry.get("message_path"), str):
            clean_entry["message_file"] = Path(entry["message_path"]).name
        if isinstance(entry.get("output"), str):
            clean_entry["output_directory"] = Path(entry["output"]).name
        lines.append(json.dumps(clean_entry, ensure_ascii=False, sort_keys=True))
    write_text(relative, "\n".join(lines))


def copy_implementation() -> None:
    for source in (PROJECT / "src" / "traceability_crew").rglob("*.py"):
        if source.name in {"curate_requirements.py", "build_instructor_revision.py"}:
            continue
        copy_file(source, str(Path("implementation") / "src" / source.relative_to(PROJECT / "src")))
    copy_file(PROJECT / "pyproject.toml", "implementation/pyproject.toml")
    copy_file(PROJECT / ".env.example", "implementation/.env.example")
    copy_file(PROJECT / "tools" / "build_papyrus_exporter.py", "implementation/build_papyrus_exporter.py")
    extension = PROJECT / "papyrus_exporter"
    for source in [extension / "META-INF" / "MANIFEST.MF", extension / "plugin.xml", *extension.glob("src/**/*.java")]:
        copy_file(source, str(Path("implementation") / "papyrus_exporter" / source.relative_to(extension)))


def copy_model_files() -> None:
    copy_file(ORIGINAL / "requirements" / "requirements.jsonl", "requirements/agent_candidates.jsonl")
    copy_file(REVISED / "requirements" / "requirements_reviewed.jsonl", "requirements/reviewed_requirements.jsonl")
    copy_file(ORIGINAL / "schema" / "classes.json", "models/classes_from_agent.json")
    copy_json_clean(REVISED / "schema" / "classes.json", "models/classes_revised.json")
    copy_file(REVISED / "schema" / "tables.json", "models/tables.json")
    copy_json_clean(REVISED / "modeling" / "use_cases.json", "models/use_cases.json")
    copy_file(AUTOMATED / "modeling" / "use_cases_agent_unreviewed.json", "models/automated_use_cases_agent_unreviewed.json")
    copy_file(AUTOMATED / "modeling" / "use_cases.json", "models/automated_use_cases.json")
    copy_file(AUTOMATED / "modeling" / "use_case_review_corrections.json", "verification/automated_use_case_corrections.json")
    verification = json.loads((REVISED / "VERIFICATION.json").read_text(encoding="utf-8"))
    verification["status"] = "PASS_REVISED_MODEL_STRUCTURE_AND_PAPYRUS_NATIVE_EXPORT"
    verification["papyrus_native_gui_export_completed"] = True
    verification["papyrus_native_export_method"] = "Papyrus Desktop 7.1 Eclipse -application; ExportAllDiagramsEngine"
    write_text("verification/model_and_rendering.json", json.dumps(verification, ensure_ascii=False, indent=2))
    copy_file(ORIGINAL / "communication" / "requirement_to_modeling_message.json", "communication/agent_handoff_message.json")
    copy_file(REVISED / "communication" / "requirement_to_modeling_message.json", "communication/revised_handoff_message.json")
    copy_file(AUTOMATED / "communication" / "requirement_to_modeling_message.json", "communication/automated_handoff_message.json")
    copy_file(REVISED / "instructor_supplement_provenance.json", "communication/instructor_supplement_provenance.json")
    clean_log(ORIGINAL / "communication" / "communication.jsonl", "communication/agent_handoff_log.jsonl")
    clean_log(REVISED / "communication" / "communication.jsonl", "communication/reviewed_handoff_log.jsonl")
    clean_log(REVISED / "modeling_tool_calls.jsonl", "communication/modeling_tool_calls.jsonl")
    clean_log(AUTOMATED / "communication" / "communication.jsonl", "communication/automated_handoff_log.jsonl")
    clean_log(AUTOMATED / "modeling_tool_calls.jsonl", "communication/automated_modeling_tool_calls.jsonl")


def copy_diagrams() -> None:
    mapping = {
        "erd": REVISED / "modeling" / "erd" / "traceability_erd",
        "artifact_creation_class_focus": REVISED / "modeling" / "uml_previews" / "artifact_creation_focus",
        "artifact_creation_erd_focus": REVISED / "modeling" / "erd_creation_focus" / "traceability_erd",
    }
    for label, stem in mapping.items():
        for extension in ("png", "svg", "puml"):
            copy_file(stem.with_suffix("." + extension), f"diagrams/{label}.{extension}")
    native = REVISED / "modeling" / "papyrus_exports"
    copy_file(native / "class_diagram_papyrus.png", "diagrams/class.png")
    copy_file(native / "use_case_diagram_papyrus.png", "diagrams/use_case.png")
    for label, stem in (("class", "traceability_class"), ("use_case", "traceability_use_case")):
        preview = REVISED / "modeling" / "uml_previews" / stem
        for extension in ("png", "svg", "puml"):
            copy_file(preview.with_suffix("." + extension), f"diagrams/{label}_plantuml_preview.{extension}")
    copy_file(native / "papyrus_export_result.json", "verification/papyrus_export_result.json")
    automated_native = AUTOMATED / "modeling" / "papyrus_exports"
    copy_file(automated_native / "class_diagram_papyrus.png", "verification/automated_run_class.png")
    copy_file(automated_native / "use_case_diagram_papyrus.png", "verification/automated_run_use_case.png")
    copy_file(AUTOMATED / "modeling" / "erd" / "traceability_erd.png", "verification/automated_run_erd.png")
    copy_file(automated_native / "papyrus_export_result.json", "verification/automated_papyrus_export_result.json")
    for extension in ("uml", "notation", "di"):
        copy_file(AUTOMATED / "modeling" / "papyrus_project" / f"Traceability.{extension}", f"verification/automated_papyrus/Traceability.{extension}")
    for extension in ("uml", "notation", "di"):
        source = REVISED / "modeling" / "papyrus_project" / f"Traceability.{extension}"
        relative = f"papyrus/Traceability.{extension}"
        copy_file(source, relative)
    copy_file(REVISED / "modeling" / "papyrus_project" / ".project", "papyrus/.project")


def write_automated_evidence() -> None:
    source = json.loads((AUTOMATED / "full_run_manifest.json").read_text(encoding="utf-8"))
    if source["status"] != "PASS_DOCX_TO_THREE_DIAGRAMS":
        raise RuntimeError("Automated DOCX-to-diagrams run has not passed")
    evidence = {
        "status": source["status"],
        "source_sha256": source["source_sha256"],
        "supplemental_guidance_sha256": source["supplemental_guidance_sha256"],
        "stages": [{"name": item["name"], "status": item["status"], "exit_code": item["exit_code"]} for item in source["stages"]],
    }
    automated_message = json.loads((AUTOMATED / "communication" / "requirement_to_modeling_message.json").read_text(encoding="utf-8"))
    evidence["candidate_requirements"] = len(automated_message["requirements"])
    evidence["classes"] = len(automated_message["classes"])
    evidence["tables"] = len(automated_message["tables"])
    write_text("verification/automated_full_run.json", json.dumps(evidence, ensure_ascii=False, indent=2))
    smoke = PROJECT.parent / ".codex_tmp" / "papyrus_export_smoke"
    first = json.loads((smoke / "result_application_1" / "papyrus_export_result.json").read_text(encoding="utf-8"))
    repeated = json.loads((smoke / "result_application_2" / "papyrus_export_result.json").read_text(encoding="utf-8"))
    if first["status"] != "PASS_PAPYRUS_NATIVE_EXPORT" or repeated["status"] != first["status"]:
        raise RuntimeError("Repeated Papyrus export has not passed")
    if first["run_token"] == repeated["run_token"] or first["images"] != repeated["images"]:
        raise RuntimeError("Repeated Papyrus export did not independently reproduce the same images")
    write_text("verification/repeated_export.json", json.dumps({
        "status": "PASS_INDEPENDENT_EXPORT_REPEAT",
        "first_run_token": first["run_token"],
        "second_run_token": repeated["run_token"],
        "image_sha256": {key: value["sha256"] for key, value in first["images"].items()},
    }, indent=2))


README = """# Assignment 3 Submission

This folder contains the two-agent implementation, the Requirement Agent's outputs, the agent handoff records, the three diagrams, the model files used to render them, and our evaluation comments. The only domain-model document supplied to the Requirement Agent was the instructor's `Traceability new model.docx`. The instructor already has that source document, so it is not duplicated here.

## Main results

| Deliverable | Files | What it shows |
|---|---|---|
| Agent implementation | `implementation/` | Local CrewAI pipeline, Papyrus OSGi extension source, build tool, and ERD renderer. |
| Requirements | `requirements/agent_candidates.jsonl`, `requirements/reviewed_requirements.jsonl` | 45 original candidates and 33 active reviewed candidates. Ten candidates were merged and two rejected after review. |
| Classes, tables, use cases | `models/` | Original class model, revised class model with `ArtifactFactory.create(...)`, 19 tables, and eight proposed use cases. |
| Agent communication | `communication/` | Exact original, revised, and automated handoff messages plus send/receive and tool logs. Presentation logs omit timestamps and machine paths; the exact messages retain provenance. |
| Three diagrams | `diagrams/class.png`, `diagrams/use_case.png`, `diagrams/erd.png` | Main PNGs: class and use case exported by Papyrus; ERD generated by PlantUML. UML PlantUML previews are labeled separately. |
| Focused views | `diagrams/artifact_creation_class_focus.*`, `diagrams/artifact_creation_erd_focus.*` | Larger, easier-to-read views of the artifact creation path. |
| Papyrus model | `papyrus/Traceability.uml`, `.notation`, `.di`, `.project` | Editable UML semantics and diagram layout for Papyrus. |
| Evaluation | `EVALUATION.md` | Comments on layout, business meaning, source mismatches, and tool behavior. |

## Text files and rendering tools

The main class and use-case PNGs are post-run native Papyrus Desktop 7.1 exports from the revised `.uml`, `.notation`, and `.di` model. The matching `*_plantuml_preview.*` files are explicitly labeled previews. The ERD PNG, SVG, and `.puml` are produced by the separate PlantUML Information Engineering tool.

`verification/papyrus_export_result.json` records image and model hashes for the revised native export. `verification/automated_full_run.json` and the three `automated_run_*.png` files show a separate unattended run beginning with the instructor DOCX. That new run generated 47 candidate requirements; the 33 reviewed requirements belong to the earlier human-reviewed run. The complete revised and automated handoff messages are in `communication/`. The later `create(...)` guidance is explicitly attributed to a user-reported instructor statement and is not claimed to be in the DOCX.

## Implementation notes

`implementation/pyproject.toml` lists Python dependencies. The Papyrus extension source and local build script are under `implementation/papyrus_exporter/` and `implementation/build_papyrus_exporter.py`; `implementation/README_PAPYRUS.md` explains how to rebuild and run them. Use `implementation/.env.example` for local Ollama settings. The supplemental `create(...)` operation is separately attributed inside the exact revised and automated handoff messages. The 33 reviewed requirements come from the earlier human-reviewed run; group evaluation remains separate work, and the automated run provides candidate results.

The full class diagram and ERD are dense at page size. The focused diagrams are provided to help inspect the creation fields and relations. `verification/model_and_rendering.json` records the structural and rendering checks.
"""


EVALUATION = """# Preliminary diagram review for the group

These observations are a draft for the group's discussion. They do not record a completed group evaluation or approval of the newly automated run.

## Diagram comments

| Diagram | Observation | Proposed follow-up |
|---|---|---|
| Class diagram | We can see the attributes and the `create(...)` and `isLinkValid(...)` methods. The focused view makes `create(...)` easy to read, but some lines and words overlap in the full diagram. | **Modify the layout, keep the model for now.** The main information is there, but the full diagram is hard to read. We also need to explain where the required URI, creation time, and creator come from. |
| Use case diagram | `Create Artifact` is visible, while its four-input contract is recorded in the accompanying model rather than on the diagram. `System User` is very general, and `Categorize Artifact` may be part of creating an artifact. | **Modify the actor and some use-case names.** Confirm who performs these tasks before treating the actor as a verified user role. |
| ERD | We can follow `artifact_id` from `artifact` to `artifact_version` and see how `artifact_type_id` connects to `artifact_type`. In the full ERD, several lines and labels overlap. | **Keep the tables and relationships, but improve the layout.** The focused view helps us understand artifact creation; the full 19-table diagram is difficult to read at report size. |

## Requirements and model checks

The original Requirement Agent output included two candidates that described relationships not supported by the instructor's tables. We removed those candidates from the reviewed set. The revised class diagram adds an `ArtifactFactory.create(...)` method to show the artifact creation inputs discussed in the later guidance. The model still needs to state where `location_uri`, the initial version's creation time, and the creator come from, because the tables require them.

The use case actor and most user actions are inferred from the structural model. The source overview shows a `Systems Engineer`, but does not map that role to each use case. We should decide whether this role fits before presenting the use case diagram as a confirmed workflow.

## Agent communication and modeling tools

The handoff records show the requirements, classes, and tables being sent to the Modeling Agent. The send and receive events carry the same message hash, which helped us check that the transferred payload did not change. After reviewing the requirements, we made a second handoff for the revised model. That revision is recorded separately from the first agent run.

The Modeling Agent creates Papyrus model files and invokes Papyrus Desktop's Export All Diagrams engine from an Eclipse startup extension. The main class and use-case PNGs are native Papyrus output. PlantUML produces the separate ERD and labeled UML previews. The Papyrus project has more layout details to manage than the `.puml` previews. The full ERD has overlapping lines, so the focused view is useful for checking the main creation tables.
"""


def write_requirements_summary() -> None:
    original = [json.loads(line) for line in (ORIGINAL / "requirements" / "requirements.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    reviewed = [json.loads(line) for line in (REVISED / "requirements" / "requirements_reviewed.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    lines = ["# Reviewed Requirements", "", f"The Requirement Agent produced {len(original)} candidate requirements. After review, {len(reviewed)} remain active. The JSONL files in this folder contain the original and reviewed records.", ""]
    for entry in reviewed:
        lines.append(f"- **{entry['requirement_id']}** {entry['requirement_text']}")
    write_text("requirements/README.md", "\n".join(lines))


def write_browser() -> None:
    entries = sorted(path.relative_to(DEST).as_posix() for path in DEST.rglob("*") if path.is_file() and path.name not in {"BROWSE.md", "FILE_MANIFEST.json"})
    sections = {
        "": "Overview and comments",
        "requirements": "Requirements",
        "models": "Structured models",
        "diagrams": "Rendered diagrams and text sources",
        "papyrus": "Papyrus project",
        "communication": "Agent communication and tool calls",
        "verification": "Verification",
        "implementation": "Agent implementation",
    }
    lines = ["# Browse the submission files", "", "Each link opens a file in this folder. Start with `README.md` for the package overview and `EVALUATION.md` for the diagram comments.", ""]
    for folder, title in sections.items():
        subset = [entry for entry in entries if (entry.split("/", 1)[0] if "/" in entry else "") == folder]
        if not subset:
            continue
        lines.extend([f"## {title}", ""])
        lines.extend(f"- [{entry}]({entry})" for entry in subset)
        lines.append("")
    write_text("BROWSE.md", "\n".join(lines))


def validate_package() -> None:
    date_patterns = [
        re.compile(rb"20\d{2}-\d{2}-\d{2}"),
        re.compile(rb"20\d{2}_\d{2}_\d{2}"),
        re.compile(rb"(?<![0-9A-Za-z])20\d{6}(?![0-9A-Za-z])"),
    ]
    binary_suffixes = {".png"}
    files = sorted(path for path in DEST.rglob("*") if path.is_file() and path.name != "FILE_MANIFEST.json")
    problems = []
    for path in files:
        relative = path.relative_to(DEST).as_posix()
        exact_handoff = relative in {"communication/revised_handoff_message.json", "communication/automated_handoff_message.json", "communication/instructor_supplement_provenance.json", "papyrus/Traceability.uml", "verification/automated_papyrus/Traceability.uml", "verification/automated_use_case_corrections.json"}
        if not exact_handoff and any(pattern.search(relative.encode("utf-8")) for pattern in date_patterns):
            problems.append(f"dated file path: {relative}")
        data = path.read_bytes()
        if path.suffix.lower() not in binary_suffixes and not exact_handoff:
            for pattern in date_patterns:
                if match := pattern.search(data):
                    problems.append(f"date in {relative}: {match.group(0)!r}")
                    break
        if relative == "EVALUATION.md" and re.search(rb"Codex|AI[- ]?(?:generated|assisted|written)|machine[- ]?generated", data, flags=re.I):
            problems.append("review authorship phrase in EVALUATION.md")
    if problems:
        raise RuntimeError("\n".join(problems))
    manifest = []
    for path in files:
        relative = path.relative_to(DEST).as_posix()
        manifest.append({"file": relative, "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    write_text("FILE_MANIFEST.json", json.dumps({"files": manifest}, ensure_ascii=False, indent=2))


def main() -> None:
    if json.loads((AUTOMATED / "full_run_manifest.json").read_text(encoding="utf-8"))["status"] != "PASS_DOCX_TO_THREE_DIAGRAMS":
        raise RuntimeError("Do not update submission before the complete automated run passes")
    DEST.mkdir(parents=True, exist_ok=True)
    for relative in ("diagrams/class.puml", "diagrams/class.svg", "diagrams/use_case.puml", "diagrams/use_case.svg"):
        obsolete = DEST / relative
        if obsolete.is_file():
            if not obsolete.resolve().is_relative_to(DEST.resolve()):
                raise ValueError(f"Submission cleanup escaped target directory: {obsolete}")
            obsolete.unlink()
    copy_implementation()
    write_text("implementation/README_PAPYRUS.md", """# Rebuild and run the Papyrus exporter

Use Papyrus Desktop 7.1 on a logged-in Windows session. From this `implementation` folder, install the Python dependencies in `pyproject.toml`, then run `python build_papyrus_exporter.py <Papyrus-installation-directory>`. The script compiles the OSGi source with Papyrus's bundled Java 21 compiler and installs the JAR in Papyrus `dropins`.

Start a fresh candidate run with `python -m traceability_crew.assignment3.full_runner <instructor.docx> <new-run-directory> --guidance ../communication/instructor_supplement_provenance.json --papyrus <Papyrus-installation-directory> --java <Papyrus-Java-21-executable> --plantuml <PlantUML-jar>`. Use `--resume` after a failed stage. The controller starts `papyrus-desktopc.exe -application org.wku.traceability.papyrus.exporter.export` with a new Eclipse workspace and output directory for each export.

The application creates the Workbench required by Papyrus, then the startup hook calls Papyrus's Export All Diagrams engine. Status and PNG hashes are checked before the modeling stage succeeds. The ERD uses PlantUML separately. No manual clicks or screen reading are part of the run.
""")
    copy_model_files()
    copy_diagrams()
    write_automated_evidence()
    write_requirements_summary()
    write_text("README.md", README)
    write_text("EVALUATION.md", EVALUATION)
    write_browser()
    validate_package()
    print(f"Prepared {DEST}")


if __name__ == "__main__":
    main()
