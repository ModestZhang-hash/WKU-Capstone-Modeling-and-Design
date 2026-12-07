"""Static, design-only publication for the owner-authorized v3 revision.

This module projects validated design data to Markdown and SVG. It neither
generates business Python/T-SQL nor opens a database or calls an AI model.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import textwrap
from pathlib import Path
from typing import Any


def _value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _cell(value: Any) -> str:
    return html.escape(_value(value), quote=False).replace("|", "\\|").replace("\n", "<br>")


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    return [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *("| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows),
        "",
    ]


def _items(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _bullets(value: Any) -> list[str]:
    return ["- " + _value(item) for item in _items(value)] + [""]


def _write(path: Path, lines: list[str] | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = lines if isinstance(lines, str) else "\n".join(lines)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def build_ui_screens(package: dict[str, Any]) -> list[dict[str, Any]]:
    """Preserve shared screens and add view contracts for new use cases.

    These are design wireframes. No executable UI or endpoint is emitted.
    The caller may store the result in the machine handoff before publishing.
    """
    screens = json.loads(json.dumps(package.get("ui", {}).get("screens", [])))
    covered = {uc for screen in screens for uc in screen.get("use_case_ids", [])}
    for uc in package.get("use_cases", []):
        if uc["id"] in covered:
            continue
        fields = []
        for field in uc.get("inputs", []):
            field_type = field.get("type", "string")
            fields.append({
                "name": field["name"],
                "label": field["name"].replace("_", " ").title(),
                "type": field_type,
                "required": field.get("required", False),
                "nullable": field.get("nullable", False),
                "control": "textarea" if field["name"] in {"rationale", "notes"} else
                           "multiselect" if "array" in field_type.lower() else "text",
                "source_field": field["name"],
                "data_dictionary_id": field.get("data_dictionary_id"),
                "format": field.get("format"),
            })
        screens.append({
            "id": "UI-" + uc["id"].removeprefix("UC-"),
            "name": uc["name"],
            "use_case_ids": [uc["id"]],
            "fields": fields,
            "actions": ["Submit " + uc["name"].lower(), "Cancel without applying changes"],
            "success_feedback": ["Display the returned " + ", ".join(
                field["name"] for field in uc.get("outputs", []))],
            "error_feedback": uc.get("errors", []),
            "navigation": ["Select another design operation"],
            "basis": "Projection of the owner-authorized detailed use-case contract",
            "implementation_status": "DESIGN_ONLY",
        })
    for screen in screens:
        screen["navigation"] = [
            str(item).replace("seven design operations", "available design operations")
            for item in screen.get("navigation", [])
        ]
        screen["implementation_status"] = "DESIGN_ONLY"
    return screens


def _svg_start(width: int, height: int, title: str, description: str) -> list[str]:
    esc = html.escape
    return [
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'role="img" aria-labelledby="title desc">',
        f'<title id="title">{esc(title)}</title><desc id="desc">{esc(description)}</desc>',
        '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" '
        'refY="4" orient="auto"><path d="M0 0L8 4L0 8Z" fill="#55718a"/></marker></defs>',
        '<style>text{font-family:Arial,sans-serif;fill:#173047} '
        '.title{font-size:25px;font-weight:bold}.small{font-size:12px} '
        '.body{font-size:14px}.heading{font-size:16px;font-weight:bold} '
        '.edge{fill:none;stroke:#55718a;stroke-width:1.6}</style>',
        f'<rect width="{width}" height="{height}" fill="#f7fafc"/>',
        f'<text x="28" y="38" class="title">{esc(title)}</text>',
    ]


def _svg_text(x: int | float, y: int | float, text: Any, css: str = "body",
              wrap: int = 70, line_height: int = 19) -> list[str]:
    lines = textwrap.wrap(_value(text), width=wrap, break_long_words=True) or [""]
    return [f'<text x="{x}" y="{y + i * line_height}" class="{css}">{html.escape(line)}</text>'
            for i, line in enumerate(lines)]


def _component_svg(package: dict[str, Any]) -> str:
    components = package.get("architecture", {}).get("components", [])
    connections = package.get("architecture", {}).get("connections", [])
    width, box_width, box_height, gap = 1240, 520, 150, 55
    height = 125 + len(components) * (box_height + gap)
    svg = _svg_start(width, height, "Traceability component design",
                     "Business components and their declared interfaces. Future Agents are separate tooling.")
    svg += _svg_text(28, 66, "Design specification only • Future Code/SQL Agents belong to the delivery toolchain.")
    positions = {}
    for i, component in enumerate(components):
        y = 100 + i * (box_height + gap)
        positions[component["id"]] = (60, y)
        svg.append(f'<rect x="60" y="{y}" width="{box_width}" height="{box_height}" '
                   'rx="10" fill="white" stroke="#87a5bc"/>')
        svg += _svg_text(78, y + 27, component.get("name", component["id"]), "heading", 52)
        svg += _svg_text(78, y + 51, component.get("id", "") + " | " + component.get("layer", ""), "small")
        svg += _svg_text(78, y + 78, component.get("responsibility", ""), wrap=62)
    for i, connection in enumerate(connections):
        source, target = positions.get(connection.get("from")), positions.get(connection.get("to"))
        if not source or not target:
            continue
        sy, ty = source[1] + box_height / 2, target[1] + box_height / 2
        route_x = 630 + i * 65
        svg.append(f'<path class="edge" d="M580 {sy}H{route_x}V{ty}H585" marker-end="url(#arrow)"/>')
        svg += _svg_text(route_x + 8, (sy + ty) / 2, ", ".join(connection.get("interface_ids", [])), "small", 31)
    svg.append("</svg>")
    return "\n".join(svg)


def _usecase_svg(package: dict[str, Any]) -> str:
    cases = package.get("use_cases", [])
    height = 135 + len(cases) * 106
    svg = _svg_start(1180, height, "Use-case coverage design",
                     "The eight retained and four owner-authorized use cases; actor attribution preserves inference.")
    svg += _svg_text(28, 66, "System User: inherited inferred actor; no authentication or role hierarchy is introduced.")
    svg.append(f'<rect x="330" y="85" width="810" height="{height-110}" rx="12" fill="white" stroke="#b4c6d3"/>')
    svg.append('<circle cx="140" cy="145" r="22" fill="white" stroke="#55718a"/>')
    svg.append('<path d="M140 167V225M110 190H170M140 225L110 260M140 225L170 260" class="edge"/>')
    svg += _svg_text(95, 290, "System User", "heading", 16)
    for i, uc in enumerate(cases):
        y = 110 + i * 106
        svg.append(f'<path d="M175 195L385 {y+38}" class="edge" opacity="0.35"/>')
        svg.append(f'<ellipse cx="740" cy="{y+38}" rx="350" ry="37" fill="#edf5fb" stroke="#87a5bc"/>')
        svg += _svg_text(440, y + 32, uc.get("name", uc["id"]), "heading", 64)
        svg += _svg_text(440, y + 53, uc["id"], "small", 80)
    svg.append("</svg>")
    return "\n".join(svg)


def _foreign_keys(tables: list[dict[str, Any]]) -> list[dict[str, str]]:
    result = []
    pattern = re.compile(r"REFERENCES\s+[\[\"`]?([\w]+)[\]\"`]?\s*\(\s*[\[\"`]?([\w]+)", re.I)
    for table in tables:
        for column in table.get("columns", []):
            match = pattern.search(str(column.get("constraints", "")))
            if match:
                result.append({"table": table["name"], "column": column["name"],
                               "target_table": match[1], "target_column": match[2]})
    return result


def _er_svg(tables: list[dict[str, Any]]) -> str:
    """Render numbered relationships below a grid, avoiding crossing edge clutter."""
    fks = _foreign_keys(tables)
    columns, cell_width, row_height = 3, 560, 310
    rows = (len(tables) + columns - 1) // columns
    height = 125 + rows * row_height + 80 + len(fks) * 23
    svg = _svg_start(1740, height, "Relational design and foreign-key catalog",
                     "Physical field design, keys, and numbered foreign-key relationships. No SQL is generated.")
    svg += _svg_text(28, 66, "PK = primary key; FK = foreign key; ? = nullable; identity = database-generated key. See database_design.md for full constraints.")
    for i, table in enumerate(tables):
        x, y = 28 + (i % columns) * cell_width, 100 + (i // columns) * row_height
        fields = table.get("columns", [])
        svg.append(f'<rect x="{x}" y="{y}" width="535" height="285" rx="8" fill="white" stroke="#87a5bc"/>')
        svg.append(f'<path d="M{x} {y+42}H{x+535}" stroke="#b4c6d3"/>')
        svg += _svg_text(x + 15, y + 27, table["name"], "heading", 57)
        for j, field in enumerate(fields):
            constraints = str(field.get("constraints", ""))
            flags = []
            if "PRIMARY KEY" in constraints:
                flags.append("PK")
            if "REFERENCES" in constraints:
                flags.append("FK")
            if "NULLABLE" in constraints:
                flags.append("?")
            if "AUTO_INCREMENT" in constraints or "IDENTITY" in constraints:
                flags.append("identity")
            label = field["name"] + " : " + str(field.get("data_type", field.get("type", "")))
            if flags:
                label += " [" + ", ".join(flags) + "]"
            svg += _svg_text(x + 15, y + 67 + j * 22, label, "small", 71, 16)
    y = 125 + rows * row_height
    svg += _svg_text(28, y, f"Foreign-key relationships ({len(fks)})", "heading")
    for index, fk in enumerate(fks, 1):
        label = f"{index:02d}. {fk['table']}.{fk['column']} → {fk['target_table']}.{fk['target_column']}"
        svg += _svg_text(28, y + 18 + index * 23, label, "body", 180)
    svg.append("</svg>")
    return "\n".join(svg)


def _wireframe_svg(screen: dict[str, Any]) -> str:
    fields = screen.get("fields", [])
    use_case_ids = set(screen.get("use_case_ids", []))
    hints = []
    if use_case_ids.intersection({"UC-update-stakeholder", "UC-modify-trace-evidence"}):
        hints.append("Omit = preserve; explicit NULL = clear nullable field; text = set; submit at least one editable field.")
    if "UC-create-artifact" in use_case_ids:
        hints += [
            "Artifact input catalog: common fields plus metadata for the selected ArtifactType only.",
            "All subtype metadata controls are shown as a design catalog; they are conditionally applicable.",
        ]
    hint_height = 24 * len(hints)
    height = 270 + max(len(fields), 1) * 90 + hint_height
    svg = _svg_start(1080, height, screen.get("name", screen["id"]) + " — design wireframe",
                     "Static UI specification only. No operational interface, data entry or endpoint is provided.")
    svg += _svg_text(28, 68, "DESIGN ONLY • " + ", ".join(screen.get("use_case_ids", [])), "small", 130)
    for index, hint in enumerate(hints):
        svg += _svg_text(28, 94 + index * 24, hint, "small", 150)
    svg.append(f'<rect x="24" y="{90+hint_height}" width="1032" height="{height-115-hint_height}" rx="10" fill="white" stroke="#b4c6d3"/>')
    for i, field in enumerate(fields):
        y = 125 + i * 90 + hint_height
        suffix = " *" if field.get("required") else " (optional)"
        svg += _svg_text(50, y, field.get("label", field["name"]) + suffix, "body", 45)
        svg.append(f'<rect x="410" y="{y-20}" width="610" height="40" rx="4" fill="#f7fafc" stroke="#b4c6d3"/>')
        svg += _svg_text(425, y + 4, field.get("control", "text") + " | " + field.get("type", ""), "small", 77)
        nullable = "NULL allowed" if field.get("nullable") else "NULL rejected"
        svg += _svg_text(410, y + 41, field["name"] + " • " + nullable, "small", 80)
    y = 135 + max(len(fields), 1) * 90 + hint_height
    svg.append(f'<rect x="50" y="{y}" width="230" height="42" rx="5" fill="#dcecf7" stroke="#87a5bc"/>')
    svg += _svg_text(65, y + 27, "Submit / View result", "body", 25)
    svg += _svg_text(320, y + 26, "Show declared result or error; cancel performs no write.", "small", 90)
    svg.append("</svg>")
    return "\n".join(svg)


def _database_document(package: dict[str, Any], tables: list[dict[str, Any]]) -> list[str]:
    db = package.get("database", {})
    lines = ["# Database design", "", "Target: Microsoft SQL Server. This is a design specification, not executable DDL.", "",
             f"Effective model: {len(tables)} tables, {sum(len(t.get('columns', [])) for t in tables)} columns, "
             f"{len(_foreign_keys(tables))} foreign keys.", "", "## Semantic policies", ""]
    for name, policy in db.get("semantic_policies", {}).items():
        lines += [f"### {name}", "", _value(policy), ""]
    for table in tables:
        lines += [f"## {table['name']}", "", "Model ID: " + str(table.get("design_input_id", "—")), ""]
        lines += _table(["Column", "Logical/source type", "Constraints", "Meaning", "Provenance"], [
            [c["name"], c.get("data_type", c.get("type")), c.get("constraints"), c.get("description"),
             c.get("source_reference", c.get("source_ids", c.get("basis")))] for c in table.get("columns", [])])
    lines += ["## Foreign-key catalog", ""]
    lines += _table(["Source table", "Source column", "Target table", "Target column"], [
        [fk["table"], fk["column"], fk["target_table"], fk["target_column"]] for fk in _foreign_keys(tables)])
    lines += ["## Deferred execution", "", "T-SQL generation, SQL Server connectivity, empty-table creation, separate lookup initialization, and live application checks belong to later authorized stages. No SQL Server execution result is claimed here.", ""]
    return lines


def _dictionary_document(package: dict[str, Any]) -> list[str]:
    fields = package.get("data_dictionary", {}).get("fields", [])
    lines = ["# Data dictionary", "", "Presence and NULL policies are independent. Inputs, outputs, and physical storage retain distinct contexts.", "",
             "Field rows describe presence, types, lengths and NULL behavior; applicable domain/factory rules in the detailed use-case and class contracts apply in addition. ArtifactFactory.create rejects empty artifactId, name and versionId. This does not impose that additional factory rule on Stakeholder name, whose own contract requires non-NULL text and preserves supplied empty text.", ""]
    for context in sorted({f.get("context", "unspecified") for f in fields}):
        lines += [f"## {context}", ""]
        lines += _table(["ID", "Name", "Type / format", "Required", "Nullable", "Omission / origin", "Storage / constraints", "Source"], [
            [f.get("id"), f.get("name"), str(f.get("type", "")) + "; " + str(f.get("format", "")),
             f.get("required"), f.get("nullable"), str(f.get("omission_policy", "")) + "; " + str(f.get("value_origin", "")),
             f.get("storage_mapping", f.get("constraints", f.get("table", "—"))), f.get("source_ids", [])]
            for f in fields if f.get("context", "unspecified") == context])
    return lines


def _ui_document(screens: list[dict[str, Any]]) -> list[str]:
    lines = ["# UI design specifications", "", "Static design views only. A working GUI is outside the confirmed current implementation scope.", "",
             "The original artifact creation and categorization use cases share one screen. All twelve use cases are represented by eleven screen specifications.", ""]
    for screen in screens:
        lines += [f"## {screen['name']} ({screen['id']})", "", "Use cases: " + ", ".join(screen.get("use_case_ids", [])), "",
                  f"![{screen['name']}](diagrams/{screen['id']}.svg)", ""]
        lines += _table(["Field", "Control / type", "Required", "Nullable", "Source"], [
            [field["name"], str(field.get("control", "")) + " / " + str(field.get("type", "")),
             field.get("required"), field.get("nullable"), field.get("source_field", field.get("data_dictionary_id"))]
            for field in screen.get("fields", [])])
        for key, title in [("actions", "Actions"), ("success_feedback", "Success feedback"),
                           ("error_feedback", "Error feedback"), ("navigation", "Navigation")]:
            lines += [f"### {title}", ""] + _bullets(screen.get(key))
    return lines


def _design_document(package: dict[str, Any], tables: list[dict[str, Any]], screens: list[dict[str, Any]]) -> list[str]:
    cases = package.get("use_cases", [])
    lines = ["# Coding-readiness Design handoff v3", "", "## Scope and status", "",
             "This revision implements the project owner's confirmed scope in Design outputs. It preserves r006 as history, covers all 33 existing functional requirements, and extends the eight original use cases with stakeholder creation/query/update and evidence modification.", "",
             "This is a Design-only delivery. Business Python code, executable DDL, Code Agent implementation, SQL execution Agent implementation, application testing, and database operations are not performed by this delivery.", "",
             f"Counts: {len(package.get('requirements', []))} requirements; {len(cases)} use cases; "
             f"{len(tables)} tables; {sum(len(t.get('columns', [])) for t in tables)} columns; "
             f"{len(_foreign_keys(tables))} foreign keys; {len(screens)} UI design screens.", "",
             "Supporting documents: [acceptance](design_acceptance.md), [database](database_design.md), [dictionary](data_dictionary.md), [UI specifications](ui_design.md).", "",
             "## Owner-confirmed scope", ""]
    for name, value in package.get("scope", {}).items():
        lines += ["- **" + name + ":** " + _value(value)]
    lines += ["", "## Component design", "", "![Components](diagrams/components.svg)", ""]
    architecture = package.get("architecture", {})
    lines += _table(["ID", "Component", "Layer", "Responsibility"], [
        [c.get("id"), c.get("name"), c.get("layer"), c.get("responsibility")]
        for c in architecture.get("components", [])])
    lines += ["### Interface contracts", ""]
    for interface in architecture.get("interfaces", []):
        lines += [f"#### {interface.get('id')} — {interface.get('name')}", "",
                  "Provider / consumer: " + str(interface.get("provider")) + " / " + str(interface.get("consumer")), "",
                  _value(interface.get("operation")), "",
                  "Request: " + _value(interface.get("request_fields")), "",
                  "Response: " + _value(interface.get("response_fields")), "",
                  "Errors: " + _value(interface.get("errors")), ""]
    lines += ["### Application operation catalog", ""]
    lines += _table(["Operation", "Use cases", "Logical method / path", "Request", "Response", "Errors"], [
        [o.get("operation"), o.get("use_case_ids"), str(o.get("method", "")) + " " + str(o.get("path", "")),
         o.get("request_fields"), o.get("response_fields"), o.get("errors")]
        for o in architecture.get("operation_contracts", [])])
    lines += ["## Use-case design", "", "![Use cases](diagrams/use_cases.svg)", ""]
    for uc in cases:
        lines += [f"### {uc['id']} — {uc['name']}", "", _value(uc.get("summary")), "",
                  "Actors: " + _value(uc.get("actors")), "", "Trigger: " + _value(uc.get("trigger")), ""]
        for key in ["preconditions", "main_flow", "alternate_flows", "errors", "state_changes", "transaction", "transactions"]:
            if key in uc:
                lines += ["#### " + key.replace("_", " ").title(), ""] + _bullets(uc[key])
        for direction in ["inputs", "outputs"]:
            lines += ["#### " + direction.title(), ""]
            lines += _table(["Name", "Type", "Required", "Nullable", "Format", "Dictionary ID"], [
                [f.get("name"), f.get("type"), f.get("required"), f.get("nullable"), f.get("format"), f.get("data_dictionary_id")]
                for f in uc.get(direction, [])])
        lines += ["#### Postconditions", "", _value(uc.get("postconditions")), ""]
        if uc.get("source_ids") or uc.get("basis"):
            lines += ["Provenance: " + _value({"source_ids": uc.get("source_ids"), "basis": uc.get("basis")}), ""]
    lines += ["## Relational view", "", "![ER design](diagrams/er.svg)", "",
              "Full column definitions, constraint semantics and relationship catalog appear in [database_design.md](database_design.md). No executable SQL is included.", "",
              "## Class and domain design", ""]
    for class_design in package.get("classes", []):
        lines += ["### " + str(class_design.get("id", "Class")), "",
                  _value(class_design.get("responsibility")), ""]
        if class_design.get("enum_literals"):
            lines += ["Enum literals: " + _value(class_design["enum_literals"]), ""]
        if class_design.get("methods"):
            lines += ["Method contracts:", "", "```json",
                      json.dumps(class_design["methods"], ensure_ascii=False, indent=2), "```", ""]
        lines += ["Invariants:", ""] + _bullets(class_design.get("invariants"))
        if class_design.get("decisions"):
            lines += ["Decisions:", ""] + _bullets(class_design["decisions"])
        if class_design.get("design_extension"):
            lines += ["Design extension and superseded method metadata:", "", "```json",
                      json.dumps(class_design["design_extension"], ensure_ascii=False, indent=2), "```", ""]
        lines += ["Source IDs: " + _value(class_design.get("source_ids")), ""]
    lines += ["## Table integrity and access design", ""]
    for table_design in package.get("tables", []):
        lines += ["### " + str(table_design.get("id", "Table")), "",
                  _value(table_design.get("purpose")), "",
                  "Keys: " + _value(table_design.get("keys")), "",
                  "Indexes: " + _value(table_design.get("indexes")), ""]
        lines += ["Invariants:", ""] + _bullets(table_design.get("invariants"))
        lines += ["Transactions:", ""] + _bullets(table_design.get("transactions"))
    lines += ["## Requirement coverage and acceptance obligations", ""]
    trace = package.get("traceability", {})
    lines += _table(["FR", "Requirement", "Coverage", "Use cases", "Tests", "Gap"], [
        [r["requirement_id"], r.get("requirement_text"), trace.get(r["requirement_id"], {}).get("coverage"),
         trace.get(r["requirement_id"], {}).get("use_case_ids"), trace.get(r["requirement_id"], {}).get("test_ids"),
         trace.get(r["requirement_id"], {}).get("gap")]
        for r in package.get("requirements", [])])
    lines += ["### Requirement test designs", "", "These are acceptance obligations, not executed application tests.", ""]
    for test in package.get("tests", []):
        lines += ["#### " + str(test.get("id", test.get("requirement_id", "Test obligation"))), "",
                  "```json", json.dumps(test, ensure_ascii=False, indent=2), "```", ""]
    lines += ["## Future Agent collaboration contract", "",
              "The following describes future tooling; no Agent implementation or operational database interface is supplied in this Design stage.", "",
              "```json", json.dumps(package.get("tooling_contract", {}), ensure_ascii=False, indent=2), "```", "",
              "## Verification boundaries", "",
              "Static Design acceptance establishes consistency and coverage of the design. Application behavior, generated-code quality, SQL Server dialect execution, actual empty tables, initialization and live transaction behavior require later evidence.", "",
              "```json", json.dumps(package.get("verification", {}), ensure_ascii=False, indent=2), "```", ""]
    lines += ["## Provenance and approved decisions", "",
              "Original source snapshots remain historical inputs; owner-authorized extensions are recorded separately in the handoff.", "",
              "```json", json.dumps({key: package.get(key) for key in
              ["approved_decisions", "model_extensions", "lineage", "review_status"]}, ensure_ascii=False, indent=2),
              "```", ""]
    lines += _review_sections(package)
    return lines


def _review_sections(package: dict[str, Any]) -> list[str]:
    present = [key for key in ("agent_review", "author_assessment", "author_review", "review_dispositions")
               if key in package and package[key] is not None]
    if not present:
        return []
    lines = ["## Agent review and author dispositions", "",
             "Agent self-review is recorded evidence, not automatic endorsement. Author assessment/dispositions record whether each finding is accepted, corrected, rejected or deferred; the static validation report remains the Design acceptance evidence. No review statement is an application or SQL Server execution result.", ""]
    for key in present:
        lines += ["### " + key.replace("_", " ").title(), "", "```json",
                  json.dumps(package[key], ensure_ascii=False, indent=2), "```", ""]
    return lines


def _acceptance_document(package: dict[str, Any], validation: dict[str, Any]) -> list[str]:
    trace = package.get("traceability", {})
    designed = sum(entry.get("coverage") == "designed" for entry in trace.values())
    lines = ["# Design acceptance report", "",
             "This report concerns the owner-authorized Design revision only. A static PASS does not certify business implementation or SQL Server execution.", "",
             "## Scope boundary", "",
             "- Authorized: Design Agent contracts, prompts/validation, use-case and data designs, consistent handoff publication and static Design checks.",
             "- Deferred: Code Agent implementation, business code generation, executable SQL generation, database connections/operations, initialization and application tests.", "",
             f"Designed coverage recorded in the handoff: {designed}/{len(package.get('requirements', []))} FRs.", "",
             "## Static validation evidence", "", "```json", json.dumps(validation, ensure_ascii=False, indent=2), "```", "",
             "## Runtime verification status", ""]
    lines += _table(["Check", "Status", "Meaning"], [
        ["Static Design gate", validation.get("status", validation.get("passed", "SEE_VALIDATION_REPORT")), "Use authoritative validation_report.json for exact checks."],
        ["Application test execution", "NOT_RUN", "Business implementation is outside this authorization."],
        ["SQL Server execution", "NOT_RUN", "No server connection, DDL execution or database inspection occurred."],
        ["Empty-table acceptance", "NOT_RUN", "Requires later real SQL Server execution before initialization."],
        ["Lookup initialization", "NOT_RUN", "Separate future stage after empty-table acceptance."],
        ["Live business integration", "NOT_RUN", "Requires initialization and authorized integration work."],
    ])
    lines += ["## Remaining future work", "",
              "1. Obtain explicit authorization to begin the Code Agent stage.",
              "2. Implement and verify FR-specific Python functions, traceability, SQL Server DDL/connection and both Agents' collaboration.",
              "3. Prepare a target SQL Server environment and obtain explicit execution authorization.",
              "4. Verify empty tables first, initialize lookups separately, then test live business behavior.", ""]
    lines += _review_sections(package)
    return lines


def render_v3_package(package: dict[str, Any], outdir: Path | str) -> dict[str, Any]:
    """Publish a static design package inside an already selected new run directory."""
    output = Path(outdir)
    output.mkdir(parents=True, exist_ok=True)
    tables = package.get("database", {}).get("tables", [])
    screens = package.get("ui", {}).get("screens") or build_ui_screens(package)
    validation = package.get("design_acceptance", package.get("validation_report", {}))
    validation_path = output / "validation_report.json"
    if validation_path.exists():
        validation = json.loads(validation_path.read_text(encoding="utf-8"))
    _write(output / "DESIGN.md", _design_document(package, tables, screens))
    _write(output / "design_acceptance.md", _acceptance_document(package, validation))
    _write(output / "database_design.md", _database_document(package, tables))
    _write(output / "data_dictionary.md", _dictionary_document(package))
    _write(output / "ui_design.md", _ui_document(screens))
    _write(output / "diagrams" / "components.svg", _component_svg(package))
    _write(output / "diagrams" / "use_cases.svg", _usecase_svg(package))
    _write(output / "diagrams" / "er.svg", _er_svg(tables))
    for screen in screens:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", screen["id"]):
            raise ValueError("Unsafe screen ID: " + screen["id"])
        _write(output / "diagrams" / (screen["id"] + ".svg"), _wireframe_svg(screen))
    artifact_paths = [
        output / "DESIGN.md", output / "design_acceptance.md", output / "database_design.md",
        output / "data_dictionary.md", output / "ui_design.md",
        *sorted((output / "diagrams").glob("*.svg")),
    ]
    manifest = {
        "kind": "static_design_publication", "implementation_generated": False,
        "sql_generated": False, "database_operations_performed": False,
        "files": [{"path": path.relative_to(output).as_posix(),
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                   "bytes": path.stat().st_size} for path in artifact_paths],
        "counts": {"requirements": len(package.get("requirements", [])), "use_cases": len(package.get("use_cases", [])),
                   "tables": len(tables), "columns": sum(len(t.get("columns", [])) for t in tables),
                   "foreign_keys": len(_foreign_keys(tables)), "ui_screens": len(screens)},
    }
    _write(output / "delivery_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest
