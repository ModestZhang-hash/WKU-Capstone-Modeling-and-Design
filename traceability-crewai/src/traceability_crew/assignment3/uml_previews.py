"""Render readable SVG views of the same UML model stored for Papyrus."""

from __future__ import annotations

from pathlib import Path
import subprocess


def _label(value: object) -> str:
    return str(value).replace('"', "'").replace("\n", " ")


def make_class_source(classes: list[dict], relationships: list[dict]) -> str:
    lines = [
        "@startuml", "title Traceability Management System — Class Diagram",
        "skinparam shadowing false", "skinparam linetype ortho",
        "skinparam classAttributeIconSize 0", "left to right direction", "",
    ]
    for item in classes:
        name = item["name"]
        keyword = "enum" if item.get("kind") == "enum" else ("abstract class" if item.get("abstract") else "class")
        lines.append(f'{keyword} "{_label(name)}" as {name} {{')
        if item.get("kind") == "enum":
            lines.extend(f'  {_label(literal)}' for literal in item.get("literals", []))
        else:
            for attr in item.get("attributes", []):
                visibility = {"public": "+", "private": "-", "protected": "#"}.get(attr.get("visibility"), "")
                lines.append(f'  {visibility}{_label(attr["name"])} : {_label(attr.get("data_type") or "String")}')
            for operation in item.get("operations", []):
                lines.append(
                    f'  +{_label(operation["name"])}('
                    f'{_label(operation.get("parameters") or "")}) : '
                    f'{_label(operation.get("return_type") or "void")}'
                )
        lines.append("}")
    lines.append("")
    for item in classes:
        if item.get("extends"):
            lines.append(f'{item["extends"]} <|-- {item["name"]}')
    for relation in relationships:
        source = relation["source"]
        target = relation["target"]
        source_mult = _label(relation.get("source_multiplicity") or "")
        target_mult = _label(relation.get("target_multiplicity") or "")
        caption = _label(relation.get("label") or "relates")
        lines.append(f'{source} "{source_mult}" -- "{target_mult}" {target} : {caption}')
    lines.append("@enduml")
    return "\n".join(lines) + "\n"


def make_use_case_source(model: dict) -> str:
    lines = [
        "@startuml", "title Traceability Management System — Use Case Diagram",
        "left to right direction", "skinparam shadowing false", "skinparam linetype ortho", "",
    ]
    actor_aliases = {}
    for index, actor in enumerate(model["actors"], 1):
        actor_aliases[actor["name"]] = f"A{index}"
        lines.append(f'actor "{_label(actor["name"])}" as A{index}')
    lines.append(f'rectangle "{_label(model["system_name"])}" {{')
    for index, use_case in enumerate(model["use_cases"], 1):
        lines.append(f'  usecase "{_label(use_case["name"])}" as UC{index}')
    lines.append("}")
    for index, use_case in enumerate(model["use_cases"], 1):
        for actor in use_case.get("actors", []):
            lines.append(f'{actor_aliases[actor]} --> UC{index}')
        if use_case.get("input_contract"):
            inputs = ", ".join(item["name"] for item in use_case["input_contract"])
            lines.extend([f"note right of UC{index}", f"  Inputs: {_label(inputs)}", "end note"])
    lines.append("@enduml")
    return "\n".join(lines) + "\n"


def render_uml_previews(
    classes: list[dict], relationships: list[dict], use_case_model: dict,
    output_dir: str | Path, *, java_path: str | Path, plantuml_jar: str | Path,
) -> tuple[Path, Path]:
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    class_source = output / "traceability_class.puml"
    use_case_source = output / "traceability_use_case.puml"
    class_source.write_text(make_class_source(classes, relationships), encoding="utf-8")
    use_case_source.write_text(make_use_case_source(use_case_model), encoding="utf-8")
    result = subprocess.run(
        [str(java_path), "-jar", str(plantuml_jar), "-tsvg", str(class_source), str(use_case_source)],
        text=True, capture_output=True, timeout=180,
    )
    (output / "plantuml_stdout.txt").write_text(result.stdout, encoding="utf-8")
    (output / "plantuml_stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"PlantUML UML preview render failed: {result.stderr}")
    images = class_source.with_suffix(".svg"), use_case_source.with_suffix(".svg")
    if any(not image.is_file() or image.stat().st_size == 0 for image in images):
        raise RuntimeError("PlantUML did not produce both UML SVG previews")
    return images
