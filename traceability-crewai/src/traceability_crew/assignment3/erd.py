"""Generate a complete Information Engineering ERD source from agent tables."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess


_FK = re.compile(r"FOREIGN\s+KEY\s+REFERENCES\s+([A-Za-z_][\w]*)\s*\(\s*([A-Za-z_][\w]*)\s*\)", re.I)


def _safe_text(value: object) -> str:
    return str(value).replace('"', "'").replace("\n", " ").replace("\r", " ")


def make_erd_source(tables: list[dict]) -> str:
    names = {table["name"] for table in tables}
    lines = [
        "@startuml",
        "title Traceability Management System — Relational ERD",
        "hide circle",
        "skinparam linetype ortho",
        "skinparam shadowing false",
        "skinparam nodesep 70",
        "skinparam ranksep 90",
        "left to right direction",
        "",
    ]
    for table in tables:
        name = table["name"]
        lines.append(f'entity "{_safe_text(name)}" as {name} {{')
        for column in table["columns"]:
            constraints = column.get("constraints", "").upper()
            marker = "*" if ("NOT NULL" in constraints or "PRIMARY KEY" in constraints) else " "
            tags = []
            if "PRIMARY KEY" in constraints:
                tags.append("PK")
            if "FOREIGN KEY" in constraints:
                tags.append("FK")
            tag = f' <<{",".join(tags)}>>' if tags else ""
            lines.append(
                f'  {marker} {_safe_text(column["name"])} : {_safe_text(column["data_type"])}{tag}'
            )
        lines.append("}")
        lines.append("")
    for table in tables:
        child_name = table["name"]
        primary_key_columns = [
            item["name"] for item in table["columns"]
            if "PRIMARY KEY" in item.get("constraints", "").upper()
        ]
        for column in table["columns"]:
            match = _FK.search(column.get("constraints", ""))
            if not match:
                continue
            parent_name = match.group(1)
            if parent_name not in names:
                raise ValueError(f"Foreign key references missing table: {child_name}.{column['name']} -> {parent_name}")
            constraints = column.get("constraints", "").upper()
            end = "o|" if column["name"] in primary_key_columns and len(primary_key_columns) == 1 else "o{"
            lines.append(f'{parent_name} ||--{end} {child_name} : {_safe_text(column["name"])}')
    lines.append("@enduml")
    return "\n".join(lines) + "\n"


def render_erd(
    tables: list[dict],
    output_dir: str | Path,
    *,
    java_path: str | Path,
    plantuml_jar: str | Path,
) -> tuple[Path, Path]:
    """Invoke a separate ERD modelling tool, preserving its source and output."""

    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    source_path = output / "traceability_erd.puml"
    source_path.write_text(make_erd_source(tables), encoding="utf-8")
    command = [str(java_path), "-jar", str(plantuml_jar), "-tsvg", str(source_path)]
    result = subprocess.run(command, text=True, capture_output=True, timeout=180)
    (output / "plantuml_stdout.txt").write_text(result.stdout, encoding="utf-8")
    (output / "plantuml_stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"PlantUML failed with exit code {result.returncode}: {result.stderr}")
    image_path = source_path.with_suffix(".svg")
    if not image_path.is_file() or image_path.stat().st_size == 0:
        raise RuntimeError("PlantUML returned success without an ERD image")
    return source_path, image_path
