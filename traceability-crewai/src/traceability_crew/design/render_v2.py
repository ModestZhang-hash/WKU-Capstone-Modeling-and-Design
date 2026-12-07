"""Deterministic projections of validated Design Agent data.

No model is invoked here. SQL preserves source tables; wireframes and component
views display supplied specifications. Only the explicit output directory is
written. SQLite is a declared execution adaptation of the source SQL vocabulary,
not evidence that a MySQL deployment has been tested.
"""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
import re
import sqlite3
import textwrap
from typing import Any


_TYPE = re.compile(r"^(INT|INTEGER|TEXT|VARCHAR\(([1-9]\d*)\))$", re.I)
_FK = re.compile(r"FOREIGN KEY REFERENCES ([A-Za-z_][A-Za-z_0-9]*)\(([A-Za-z_][A-Za-z_0-9]*)\)", re.I)


def _quote(name: str, dialect: str = "sqlite") -> str:
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    mark = "`" if dialect == "mysql" else '"'
    return mark + name + mark


def _column_flags(column: dict) -> dict:
    data_type = column["data_type"].upper()
    if not _TYPE.fullmatch(data_type):
        raise ValueError(f"Unsupported source SQL type: {data_type}")
    raw = column.get("constraints", "")
    flags = [part.strip().upper() for part in _FK.sub("", raw).split(",") if part.strip()]
    known = {"PRIMARY KEY", "COMPOSITE PRIMARY KEY", "AUTO_INCREMENT", "NOT NULL", "NULLABLE", "UNIQUE"}
    if set(flags) - known:
        raise ValueError(f"Unsupported source constraints for {column['name']}: {raw}")
    if "NULLABLE" in flags and ("NOT NULL" in flags or any("PRIMARY KEY" in flag for flag in flags)):
        raise ValueError(f"Conflicting nullability for {column['name']}")
    primary = "PRIMARY KEY" in flags or "COMPOSITE PRIMARY KEY" in flags
    automatic = "AUTO_INCREMENT" in flags
    if automatic and ("PRIMARY KEY" not in flags or data_type not in {"INT", "INTEGER"}):
        raise ValueError("AUTO_INCREMENT adaptation requires an integer single-column primary key")
    matches = list(_FK.finditer(raw))
    if len(matches) > 1:
        raise ValueError("Multiple foreign-key targets on one source column")
    return {
        "type": data_type, "primary": primary, "composite": "COMPOSITE PRIMARY KEY" in flags,
        "automatic": automatic, "not_null": "NOT NULL" in flags or primary,
        "unique": "UNIQUE" in flags, "fk": matches[0].groups() if matches else None,
    }


def schema_adaptations(source_tables: list[dict], dialect: str = "sqlite", *, timestamp_checks: bool = False) -> list[dict]:
    """Return every dialect rule; do not present these as Agent business decisions."""
    if dialect not in {"sqlite", "mysql"}:
        raise ValueError("Supported SQL dialects: sqlite, mysql")
    if dialect == "mysql":
        rules = [{"rule": "source_sql", "detail": "Source INT/VARCHAR/TEXT and AUTO_INCREMENT spelling retained; no MySQL execution claimed."}]
    else:
        rules = [
        {"rule": "identity", "detail": "INT PRIMARY KEY AUTO_INCREMENT becomes INTEGER PRIMARY KEY AUTOINCREMENT; generated identifiers remain integer keys.",
         "columns": [f"{t['name']}.{c['name']}" for t in source_tables for c in t["columns"] if _column_flags(c)["automatic"]]},
        {"rule": "primary_key_nullability", "detail": "Explicit NOT NULL enforces SQL primary-key semantics, including text and composite keys; SQLite rowid aliases use native identity semantics."},
        {"rule": "varchar_length", "detail": "VARCHAR(n) retained and CHECK(length(column) <= n) added because SQLite does not enforce the declared length."},
        {"rule": "integer_values", "detail": "INT/INTEGER columns use CHECK(column IS NULL OR typeof(column) = 'integer') to reject non-integer stored values after SQLite affinity conversion."},
        {"rule": "foreign_keys", "detail": "PRAGMA foreign_keys=ON is required on every SQLite connection; no cascade, default value, seed vocabulary or business CHECK is invented."},
        {"rule": "remaining_validation", "detail": "URI syntax, enum membership and transaction policy remain documented service obligations; they are not silently added to source DDL."},
        ]
    if timestamp_checks:
        rules.append({"rule": "approved_timestamp_checks", "detail": "Explicitly enabled design enhancement: year 1-9999, month 1-12, valid Gregorian day including leap years, hour 0-23, minute 0-59. Source column names retained."})
    else:
        rules.append({"rule": "calendar_validation", "detail": "Calendar component ranges and leap-day validity are not added to source DDL; the service must validate them."})
    return rules


def render_schema_sql(source_tables: list[dict], table_designs: list[dict] | None = None,
                      dialect: str = "sqlite", *, timestamp_checks: bool = False) -> str:
    """Generate all source columns, keys and FK links; reject unsupported syntax.

    ``table_designs`` is accepted for caller compatibility. Agent index proposals
    are intentionally separate from source DDL, never silently applied here.
    """
    adaptations = schema_adaptations(source_tables, dialect, timestamp_checks=timestamp_checks)
    names = [table["name"] for table in source_tables]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate source table name")
    known_columns = {table["name"]: {col["name"] for col in table["columns"]} for table in source_tables}
    lines = [f"-- Declared SQL dialect: {dialect}", "-- Deterministic source-schema projection, not model-authored SQL."]
    lines.extend("-- " + item["detail"] for item in adaptations)
    lines.append("-- Agent-proposed indexes are not applied by this source-preserving projection.")
    if dialect == "sqlite":
        lines.append("PRAGMA foreign_keys = ON;")
    for table in source_tables:
        name = table["name"]
        columns = table["columns"]
        if len(columns) != len(known_columns[name]) or not columns:
            raise ValueError(f"Duplicate or empty columns: {name}")
        composite = [col["name"] for col in columns if _column_flags(col)["composite"]]
        singles = [col["name"] for col in columns if _column_flags(col)["primary"] and not _column_flags(col)["composite"]]
        if len(singles) > 1 or (singles and composite):
            raise ValueError(f"Ambiguous primary key: {name}")
        definitions = []
        references = []
        for col in columns:
            flags = _column_flags(col)
            column_name = _quote(col["name"], dialect)
            data_type = "INTEGER" if dialect == "sqlite" and flags["automatic"] else flags["type"]
            clauses = [column_name, data_type]
            if flags["primary"] and not flags["composite"]:
                clauses.append("PRIMARY KEY")
            if flags["automatic"]:
                clauses.append("AUTOINCREMENT" if dialect == "sqlite" else "AUTO_INCREMENT")
            if flags["not_null"] and not (dialect == "sqlite" and flags["automatic"]):
                clauses.append("NOT NULL")
            if flags["unique"]:
                clauses.append("UNIQUE")
            if dialect == "sqlite":
                if flags["type"].startswith("VARCHAR("):
                    length = int(re.search(r"\d+", flags["type"]).group())
                    clauses.append(f"CHECK ({column_name} IS NULL OR length({column_name}) <= {length})")
                elif flags["type"] in {"INT", "INTEGER"}:
                    clauses.append(f"CHECK ({column_name} IS NULL OR typeof({column_name}) = 'integer')")
            definitions.append("  " + " ".join(clauses))
            if flags["fk"]:
                target, target_column = flags["fk"]
                if target not in known_columns or target_column not in known_columns[target]:
                    raise ValueError(f"Unknown source FK target: {name}.{col['name']} -> {target}.{target_column}")
                references.append(f"  FOREIGN KEY ({column_name}) REFERENCES {_quote(target, dialect)} ({_quote(target_column, dialect)})")
        if composite:
            definitions.append("  PRIMARY KEY (" + ", ".join(_quote(col, dialect) for col in composite) + ")")
        if timestamp_checks and name == "structured_timestamp":
            date_columns = {col["name"].lower(): col["name"] for col in columns}
            if not {"year", "month", "day", "hour", "minute"} <= date_columns.keys():
                raise ValueError("Timestamp checks require the five declared source calendar fields")
            year, month, day, hour, minute = [_quote(date_columns[key], dialect) for key in ("year", "month", "day", "hour", "minute")]
            definitions.extend([
                f"  CHECK ({year} BETWEEN 1 AND 9999)",
                f"  CHECK ({month} BETWEEN 1 AND 12)",
                f"  CHECK ({hour} BETWEEN 0 AND 23)",
                f"  CHECK ({minute} BETWEEN 0 AND 59)",
                f"  CHECK ({day} BETWEEN 1 AND CASE WHEN {month} IN (4,6,9,11) THEN 30 WHEN {month}=2 THEN CASE WHEN ({year}%400=0 OR ({year}%4=0 AND {year}%100<>0)) THEN 29 ELSE 28 END ELSE 31 END)",
            ])
        definitions.extend(references)
        lines.extend(["", f"CREATE TABLE {_quote(name, dialect)} (", ",\n".join(definitions), ");"])
    return "\n".join(lines) + "\n"


def verify_sqlite_schema(sql: str, source_tables: list[dict]) -> dict:
    """Execute DDL and introspect exact column, key, FK and unique preservation."""
    errors: list[str] = []
    checks = []
    with sqlite3.connect(":memory:") as conn:
        conn.executescript(sql)
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            errors.append("foreign_keys must be enabled")
        actual_tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if actual_tables != {t["name"] for t in source_tables}:
            errors.append("Table set differs from source")
        foreign_count = 0
        for table in source_tables:
            name = table["name"]
            columns = list(conn.execute(f"PRAGMA table_info({_quote(name)})"))
            if [row[1] for row in columns] != [col["name"] for col in table["columns"]]:
                errors.append(f"Column order/set differs for {name}")
            by_name = {row[1]: row for row in columns}
            expected_fks = set()
            expected_pk = []
            for col in table["columns"]:
                flags = _column_flags(col)
                actual = by_name.get(col["name"])
                if not actual:
                    continue
                expected_type = "INTEGER" if flags["automatic"] else flags["type"]
                if actual[2].upper() != expected_type:
                    errors.append(f"Type mismatch: {name}.{col['name']}")
                if flags["not_null"] != bool(actual[3] or (flags["automatic"] and actual[5])):
                    errors.append(f"Nullability mismatch: {name}.{col['name']}")
                if flags["primary"]:
                    expected_pk.append(col["name"])
                if flags["fk"]:
                    expected_fks.add((col["name"], *flags["fk"]))
                if flags["unique"]:
                    unique_columns = []
                    for index in conn.execute(f"PRAGMA index_list({_quote(name)})"):
                        if index[2]:
                            unique_columns.append([row[2] for row in conn.execute(f"PRAGMA index_info({_quote(index[1])})")])
                    if [col["name"]] not in unique_columns:
                        errors.append(f"Missing UNIQUE: {name}.{col['name']}")
            actual_pk = [row[1] for row in sorted(columns, key=lambda row: row[5]) if row[5]]
            if actual_pk != expected_pk:
                errors.append(f"Primary key mismatch: {name}")
            actual_fks = {(row[3], row[2], row[4]) for row in conn.execute(f"PRAGMA foreign_key_list({_quote(name)})")}
            foreign_count += len(actual_fks)
            if actual_fks != expected_fks:
                errors.append(f"Foreign keys differ: {name}")
            checks.append({"table": name, "columns": len(columns), "foreign_keys": len(actual_fks)})
        if list(conn.execute("PRAGMA foreign_key_check")):
            errors.append("foreign_key_check failed")
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            errors.append("integrity_check: " + integrity)
    return {"dialect": "sqlite", "execution": "fresh in-memory database", "status": "PASS" if not errors else "FAIL",
            "scope": "DDL execution and schema introspection; no application or MySQL execution implied",
            "table_count": len(source_tables), "column_count": sum(len(t["columns"]) for t in source_tables),
            "foreign_key_count": foreign_count, "tables": checks, "errors": errors}


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _wrap(value: Any, width: int) -> list[str]:
    return [line for paragraph in _text(value).splitlines() for line in (textwrap.wrap(paragraph, width, break_long_words=True, break_on_hyphens=False) or [""])] or [""]


def _slug(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9_-]+", "-", value).strip("-")
    if not result:
        raise ValueError("Empty image identifier")
    return result


class _Canvas:
    """Shared SVG/PNG primitives keep both visual forms in agreement."""

    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.items: list[tuple] = []

    def box(self, x: int, y: int, width: int, height: int, fill: str = "#ffffff", stroke: str = "#bcc8d7"):
        self.items.append(("box", x, y, width, height, fill, stroke))

    def line(self, points: list[tuple[int, int]], color: str = "#62748c", arrow: bool = False):
        self.items.append(("line", points, color, arrow))

    def text(self, x: int, y: int, value: Any, size: int = 22, color: str = "#152c49", bold: bool = False):
        self.items.append(("text", x, y, _text(value), size, color, bold))

    def paragraph(self, x: int, y: int, value: Any, width: int = 70, size: int = 22,
                  color: str = "#152c49", bold: bool = False) -> int:
        for line in _wrap(value, width):
            self.text(x, y, line, size, color, bold)
            y += size + 8
        return y

    def save(self, base: Path) -> dict:
        from PIL import Image, ImageDraw, ImageFont

        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" viewBox="0 0 {self.width} {self.height}">',
               '<rect width="100%" height="100%" fill="#f4f7fb"/>']
        bitmap = Image.new("RGB", (self.width, self.height), "#f4f7fb")
        draw = ImageDraw.Draw(bitmap)
        fonts = {}
        for item in self.items:
            if item[0] == "box":
                _, x, y, width, height, fill, stroke = item
                svg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
                draw.rounded_rectangle((x, y, x + width, y + height), radius=8, fill=fill, outline=stroke, width=2)
            elif item[0] == "text":
                _, x, y, value, size, color, bold = item
                svg.append(f'<text x="{x}" y="{y + size}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{"bold" if bold else "normal"}" fill="{color}">{escape(value)}</text>')
                key = (size, bold)
                if key not in fonts:
                    font_path = Path("C:/Windows/Fonts") / ("arialbd.ttf" if bold else "arial.ttf")
                    if not font_path.is_file():
                        font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
                    fonts[key] = ImageFont.truetype(str(font_path), size) if font_path.is_file() else ImageFont.load_default(size=size)
                draw.text((x, y), value, fill=color, font=fonts[key])
            else:
                _, points, color, arrow = item
                svg.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{color}" stroke-width="3"/>')
                draw.line(points, fill=color, width=3)
                if arrow:
                    x, y = points[-1]
                    px, py = points[-2]
                    if abs(x - px) >= abs(y - py):
                        sign = 1 if x >= px else -1
                        tip = [(x, y), (x - 13 * sign, y - 7), (x - 13 * sign, y + 7)]
                    else:
                        sign = 1 if y >= py else -1
                        tip = [(x, y), (x - 7, y - 13 * sign), (x + 7, y - 13 * sign)]
                    svg.append(f'<polygon points="{" ".join(f"{a},{b}" for a, b in tip)}" fill="{color}"/>')
                    draw.polygon(tip, fill=color)
        svg.append("</svg>")
        base.parent.mkdir(parents=True, exist_ok=True)
        svg_path, png_path = base.with_suffix(".svg"), base.with_suffix(".png")
        svg_path.write_text("\n".join(svg), encoding="utf-8")
        bitmap.save(png_path, dpi=(200, 200))
        return {"svg": str(svg_path.resolve()), "png": str(png_path.resolve()), "width": self.width, "height": self.height}


def _interfaces(architecture: dict) -> list[dict]:
    interfaces = architecture.get("interfaces", [])
    by_id = {item.get("id", item.get("interface_id")): item for item in interfaces}
    result = []
    for index, connection in enumerate(architecture.get("connections", []), 1):
        if "interface_ids" in connection:
            for reference in connection["interface_ids"]:
                if reference not in by_id:
                    raise ValueError(f"Unknown interface: {reference}")
                result.append({**connection, **by_id[reference], "id": reference,
                               "from": connection["from"], "to": connection["to"]})
            continue
        interface = connection.get("interface", {})
        if isinstance(interface, str):
            interface = by_id.get(interface, {"id": interface})
        reference = connection.get("interface_id")
        if reference:
            interface = {**by_id.get(reference, {"id": reference}), **interface}
        result.append({**connection, **interface,
                       "id": interface.get("id", reference or f"CONNECTION-{index}"),
                       "from": connection["from"], "to": connection["to"]})
    return result


def render_component_diagram(architecture: dict, output_dir: str | Path) -> dict:
    """Render all components/connections plus a complete connection-message ledger."""
    output = Path(output_dir)
    components = architecture["components"]
    if not components:
        raise ValueError("Cannot render an empty component architecture")
    if len({c["id"] for c in components}) != len(components):
        raise ValueError("Duplicate component ID")
    interfaces = _interfaces(architecture)
    component_ids = {c["id"] for c in components}
    for interface in interfaces:
        if interface["from"] not in component_ids or interface["to"] not in component_ids:
            raise ValueError(f"Unknown component in connection {interface['id']}")
    # Put the application service above its collaborators. Separate routing gaps
    # keep the long application -> persistence dependency outside domain boxes.
    # The layer remains explicit on every node; proximity never implies a call.
    level_by_layer = {"presentation": 0, "application": 1, "domain": 2, "persistence": 2}
    levels = {c["id"]: level_by_layer.get(c["layer"], 2) for c in components}
    rows = {level: [c for c in components if levels[c["id"]] == level] for level in sorted(set(levels.values()))}
    node_width, gap = 520, 110
    width = max(1700, max(len(nodes) for nodes in rows.values()) * (node_width + gap) - gap + 80)
    positions = {}
    heights = {c["id"]: 116 + len(_wrap(c["responsibility"], 41)) * 31 + len(_wrap(c["name"], 33)) * 35 for c in components}
    row_bottoms = {}
    y = 120
    for level, nodes in rows.items():
        total_width = len(nodes) * (node_width + gap) - gap
        start = (width - total_width) // 2
        for col, component in enumerate(nodes):
            positions[component["id"]] = (start + col * (node_width + gap), y, node_width, heights[component["id"]])
        row_bottoms[level] = y + max(heights[c["id"]] for c in nodes)
        y = row_bottoms[level] + 110
    height = max(row_bottoms.values()) + 80 + 40 * sum(levels.get(i["from"]) >= levels.get(i["to"]) for i in interfaces)
    canvas = _Canvas(width, height)
    canvas.text(40, 26, "Component architecture", 34, bold=True)
    canvas.text(40, 78, "Each arrow runs from consumer to provider. The interface ledger gives messages and contracts.", 22)
    palette = ["#3963a6", "#248278", "#9a5b35", "#7d5aa3", "#a24866"]
    edge_labels = []
    for index, interface in enumerate(interfaces):
        if interface["from"] not in positions or interface["to"] not in positions:
            raise ValueError(f"Unknown component in connection {interface['id']}")
        fx, fy, fw, fh = positions[interface["from"]]
        tx, ty, tw, th = positions[interface["to"]]
        from_level, to_level = levels[interface["from"]], levels[interface["to"]]
        if to_level == from_level + 1:
            outgoing = sorted([item for item in interfaces if item["from"] == interface["from"]], key=lambda item: positions[item["to"]][0])
            incoming = sorted([item for item in interfaces if item["to"] == interface["to"]], key=lambda item: positions[item["from"]][0])
            sx = fx + fw // 2 + int((outgoing.index(interface) - (len(outgoing) - 1) / 2) * 115)
            ex = tx + tw // 2 + int((incoming.index(interface) - (len(incoming) - 1) / 2) * 115)
            sy, ey = fy + fh, ty
            lane = row_bottoms[from_level] + 45
            points = [(sx, sy), (sx, lane), (ex, lane), (ex, ey)]
            label_width = 24 + len(interface["id"]) * 13
            lx = int((sx + ex) / 2 - label_width / 2) if abs(sx - ex) >= label_width + 30 else max(sx, ex) + 30
            ly = lane - 34 if abs(sx - ex) >= label_width + 30 else lane + 15
        else:
            # Same-row/backward or skipped-layer calls use a perimeter route;
            # never draw a straight line through unrelated component boxes.
            sx, sy, ex, ey = fx + fw // 2, fy + fh, tx + tw // 2, ty + th
            lane = max(row_bottoms.values()) + 65 + 35 * index
            points = [(sx, sy), (sx, lane), (ex, lane), (ex, ey)]
            label_width = 24 + len(interface["id"]) * 13
            lx, ly = int((sx + ex) / 2 - label_width / 2), lane + 8
        canvas.line(points, palette[index % len(palette)], True)
        edge_labels.append((lx, ly, label_width, interface["id"], palette[index % len(palette)]))
    for lx, ly, label_width, interface_id, color in edge_labels:
        canvas.box(lx - 8, ly - 3, label_width + 16, 35, "#f4f7fb", "#f4f7fb")
        canvas.text(lx, ly, interface_id, 22, color, True)
    for component in components:
        x, y, w, h = positions[component["id"]]
        canvas.box(x, y, w, h, "#ffffff")
        canvas.text(x + 18, y + 14, component["id"] + "  |  " + component["layer"].upper(), 20, "#406a9a", True)
        inner_y = canvas.paragraph(x + 18, y + 48, component["name"], 33, 27, bold=True)
        canvas.paragraph(x + 18, inner_y + 9, component["responsibility"], 41, 23)
    overview = canvas.save(output / "component_diagram")
    rows = []
    for interface in interfaces:
        detail = [{"label": key.replace("_", " "), "value": value} for key, value in interface.items() if key not in {"from", "to", "id", "interface", "interface_id"}]
        lines = [f"{interface['id']}  |  {interface['from']} -> {interface['to']}"]
        lines += [line for entry in detail for line in _wrap(entry["label"] + ": " + _text(entry["value"]), 103)]
        rows.append(lines)
    ledger = _Canvas(1600, max(250, 130 + sum(45 + len(row) * 29 for row in rows)))
    ledger.text(40, 30, "Component interfaces and messages", 32, bold=True)
    y = 100
    for row in rows:
        h = 25 + len(row) * 29
        ledger.box(30, y, 1540, h)
        for index, line in enumerate(row):
            ledger.text(50, y + 12 + 29 * index, line, 22, bold=index == 0)
        y += h + 20
    return {"overview": overview, "interfaces": ledger.save(output / "component_interfaces"),
            "component_count": len(components), "connection_count": len(interfaces)}


def render_ui_wireframes(ui_specs: list[dict] | dict, output_dir: str | Path, *,
                         artifact_type_mapping: list[dict] | None = None,
                         field_policy: dict | list[dict] | None = None) -> list[dict]:
    """Render provided UI fields and feedback without synthesizing input contracts."""
    if isinstance(ui_specs, dict):
        ui_specs = ui_specs.get("screens", ui_specs.get("designs", []))
    metadata_visibility = {item["metadata_field"]: item["type"] for item in artifact_type_mapping or [] if item.get("metadata_field")}
    policies = field_policy.get("fields", []) if isinstance(field_policy, dict) else field_policy or []
    policy_by_name = {item["name"]: item for item in policies}
    result = []
    slugs = set()
    for spec in ui_specs:
        screen_id = spec["id"]
        slug = _slug(screen_id)
        if slug.lower() in slugs:
            raise ValueError("Duplicate UI output name")
        slugs.add(slug.lower())
        title = spec.get("name", spec.get("title", spec.get("view", screen_id)))
        fields = spec.get("fields", [])
        creation_catalog = bool(metadata_visibility) and "UC-create-artifact" in spec.get("use_case_ids", [])
        catalog_notice = ["Field catalog / conditional states", "Only metadata for the selected Type is shown during use."] if creation_catalog else []
        rows = []
        field_notes = []
        for field in fields:
            if isinstance(field, str):
                raise ValueError("Wireframes require field specifications, not only field names")
            label = field.get("label", field["name"])
            notes = [line for key, value in field.items() if key not in {"label", "name"} for line in _wrap(key.replace("_", " ") + ": " + _text(value), 33)]
            field_notes.extend([field["name"], *notes, ""])
            helper = [line for key in ("options", "validation", "helper_text") if key in field for line in _wrap(key.replace("_", " ") + ": " + _text(field[key]), 67)]
            if creation_catalog and field["name"] in metadata_visibility:
                helper += _wrap("Show only when Type = " + metadata_visibility[field["name"]] + ".", 67)
            if field["name"] == "traceStatus" and field["name"] in policy_by_name:
                omission = policy_by_name[field["name"]].get("omission_policy")
                if omission:
                    omission_note = omission if omission.lower().startswith("omission") else "Omission: " + omission
                    helper += _wrap(omission_note, 67)
                    field_notes += _wrap(omission_note, 33) + [""]
            rows.append((label, field, helper, 125 + 27 * len(helper)))
        auxiliary = {key: value for key, value in spec.items() if key not in {"id", "name", "title", "view", "fields", "actions"}}
        side_lines = [line for key, value in auxiliary.items() for line in _wrap(key.replace("_", " ") + ": " + _text(value), 33)] + ["", *field_notes]
        actions = spec.get("actions", [])
        action_labels = [_text(action.get("label", action.get("name", action))) if isinstance(action, dict) else _text(action) for action in actions]
        action_rows = [_wrap(label, 58) for label in action_labels]
        feedback = []
        for kind, key in (("Success", "success_feedback"), ("Error", "error_feedback")):
            values = spec.get(key, [])
            if isinstance(values, str):
                values = [values]
            feedback.extend((kind, _wrap(value, 66)) for value in values)
        feedback_height = sum(40 + 27 * len(lines) for _, lines in feedback)
        notice_height = len(catalog_notice) * 30
        height = max(650, 245 + notice_height + sum(row[3] + 14 for row in rows) + 65 + sum(40 + len(lines) * 27 for lines in action_rows) + feedback_height,
                     250 + len(side_lines) * 28)
        canvas = _Canvas(1440, height)
        canvas.box(0, 0, 1440, 110, "#152c49", "#152c49")
        canvas.text(38, 22, title, 34, "#ffffff", True)
        canvas.text(40, 70, f"{screen_id}  |  Medium-fidelity design specification", 20, "#e1e9f4")
        canvas.box(30, 140, 900, height - 175)
        canvas.box(955, 140, 455, height - 175, "#eaf0f7")
        canvas.text(55, 158, "User interface", 26, bold=True)
        canvas.text(980, 158, "Design annotations", 24, bold=True)
        y = 210
        for notice in catalog_notice:
            canvas.text(55, y, notice, 21, bold=notice.startswith("Field catalog"))
            y += 30
        for label, field, helper, row_height in rows:
            label = label + (" *" if field.get("required") else " (optional)")
            canvas.text(55, y + 6, label, 25, bold=True)
            canvas.box(55, y + 48, 850, 53, "#ffffff", "#7c90aa")
            canvas.text(73, y + 61, field.get("control", field.get("widget", "")), 21, "#657b96")
            if "select" in field.get("control", field.get("widget", "")).lower():
                canvas.line([(869, y + 68), (878, y + 79), (887, y + 68)], "#657b96")
            for index, line in enumerate(helper):
                canvas.text(70, y + 112 + index * 27, line, 21)
            y += row_height + 14
        canvas.text(55, y + 5, "Actions", 25, bold=True)
        y += 45
        for lines in action_rows:
            button_height = 24 + 27 * len(lines)
            canvas.box(55, y, 850, button_height, "#e8eef7", "#6583ad")
            for index, line in enumerate(lines):
                canvas.text(73, y + 10 + 27 * index, line, 22, bold=True)
            y += button_height + 16
        for kind, lines in feedback:
            box_height = 24 + 27 * len(lines)
            fill = "#e9f4ef" if kind == "Success" else "#faedef"
            canvas.box(55, y, 850, box_height, fill)
            for index, line in enumerate(lines):
                canvas.text(73, y + 10 + 27 * index, (kind + ": " if index == 0 else "") + line, 21)
            y += box_height + 16
        y = 210
        for line in side_lines:
            canvas.text(980, y, line, 21)
            y += 28
        files = canvas.save(Path(output_dir) / slug)
        result.append({"id": screen_id, "name": title, "use_case_ids": spec.get("use_case_ids", []), **files})
    return result


def render_package(package: dict, source_tables: list[dict], output_dir: str | Path, *, timestamp_checks: bool = False) -> dict:
    """Convenience projection. Original package and source tables are never edited."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    sql = render_schema_sql(source_tables, timestamp_checks=timestamp_checks)
    sql_path = output / "schema.sqlite.sql"
    sql_path.write_text(sql, encoding="utf-8")
    mysql_path = output / "schema.mysql.sql"
    mysql_path.write_text(render_schema_sql(source_tables, dialect="mysql", timestamp_checks=timestamp_checks), encoding="utf-8")
    verification = verify_sqlite_schema(sql, source_tables)
    verification_path = output / "sql_verification.json"
    verification_path.write_text(json.dumps(verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if verification["status"] != "PASS":
        raise ValueError("Generated SQL failed introspection: " + "; ".join(verification["errors"]))
    return {"sqlite_sql": str(sql_path.resolve()), "mysql_sql": str(mysql_path.resolve()),
            "sql_verification": verification, "sql_verification_file": str(verification_path.resolve()),
            "sql_adaptations": schema_adaptations(source_tables, timestamp_checks=timestamp_checks),
            "component_diagram": render_component_diagram(package["architecture"], output),
            "ui_wireframes": render_ui_wireframes(package.get("ui", package.get("ui_specs", package.get("user_interfaces", []))), output,
                                                   artifact_type_mapping=package.get("artifact_type_mapping"), field_policy=package.get("field_policy"))}
