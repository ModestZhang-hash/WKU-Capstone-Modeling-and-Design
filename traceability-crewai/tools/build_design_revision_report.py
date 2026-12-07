"""Build the own-group Design revision report from recorded run evidence.

Run with the bundled document Python after the artifact-operation marker. This
builder does not invoke an Agent, rerun SQL, modify source evidence, or perform
cross-group comparison. Rendering and page-by-page QA are a separate final gate.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


BODY_FONT = "Arial"
DARK_BLUE = "17365D"
PALE_BLUE = "F1F5FA"
BORDER = "D9D9D9"
COMMON_OMISSION_POLICY = "Request presence follows each use case; omitted nullable text stores NULL; generated response values are supplied by the service"


def _text(value: Any) -> str:
    if value is None:
        return "Not specified"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return "; ".join(_text(item) for item in value) if value else "None recorded"
    if isinstance(value, dict):
        return "; ".join(f"{key.replace('_', ' ')}: {_text(item)}" for key, item in value.items())
    return str(value)


def _json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return data


def _resolve(path: str | Path, run_dir: Path) -> Path:
    """Locate read-only evidence without a sandbox-sensitive realpath lookup."""
    target = Path(path)
    if target.is_absolute():
        return target
    candidates = [run_dir / target, Path.cwd() / target]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.absolute()
    return candidates[0]


def _label(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()


def _black(style) -> None:
    style.font.color.rgb = RGBColor(0, 0, 0)
    if style.element.rPr is not None:
        for color in style.element.rPr.findall(qn("w:color")):
            for attribute in ("themeColor", "themeTint", "themeShade"):
                color.attrib.pop(qn("w:" + attribute), None)


class Report:
    def __init__(self, run_dir: Path):
        self.run_dir = run_dir
        self.doc = Document()
        self.figures = 0
        self.tables = 0
        normal = self.doc.styles["Normal"]
        normal.font.name = BODY_FONT
        normal.font.size = Pt(10.5)
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.08
        for name, size in (("Title", 25), ("Subtitle", 13), ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11.5)):
            style = self.doc.styles[name]
            style.font.name = BODY_FONT
            style.font.size = Pt(size)
            _black(style)
            style.paragraph_format.space_before = Pt(13 if name.startswith("Heading") else 0)
            style.paragraph_format.space_after = Pt(7)
            style.paragraph_format.keep_with_next = True
            for border in style.element.xpath(".//w:pBdr"):
                border.getparent().remove(border)
        caption = self.doc.styles["Caption"]
        caption.font.name = BODY_FONT
        caption.font.size = Pt(9.5)
        _black(caption)
        caption.paragraph_format.keep_with_next = True
        self._section(self.doc.sections[0], landscape=False)
        self._page_footer()

    def _section(self, section, *, landscape: bool) -> None:
        section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
        section.page_width = Inches(11.69 if landscape else 8.27)
        section.page_height = Inches(8.27 if landscape else 11.69)
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.65)
        section.right_margin = Inches(0.65)
        section.header_distance = Inches(0.2)
        section.footer_distance = Inches(0.3)

    def landscape(self, enabled: bool) -> None:
        self._section(self.doc.add_section(WD_SECTION_START.NEW_PAGE), landscape=enabled)

    def _page_footer(self) -> None:
        paragraph = self.doc.sections[0].footer.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run()
        run.font.size = Pt(9)
        begin, instruction, separate, end = (OxmlElement(name) for name in ("w:fldChar", "w:instrText", "w:fldChar", "w:fldChar"))
        begin.set(qn("w:fldCharType"), "begin")
        instruction.text = " PAGE "
        separate.set(qn("w:fldCharType"), "separate")
        end.set(qn("w:fldCharType"), "end")
        for item in (begin, instruction, separate, end):
            run._r.append(item)

    def heading(self, text: str, level: int = 1, *, compact: bool = False) -> None:
        text = re.sub(r"[^A-Za-z0-9 ]+", " ", text)
        paragraph = self.doc.add_heading(re.sub(r"\s+", " ", text).strip(), level)
        if compact:
            paragraph.paragraph_format.space_before = Pt(3)
            paragraph.paragraph_format.space_after = Pt(2)

    def paragraph(self, text: Any, *, bold_lead: str | None = None, bullet: bool = False, keep_next: bool = False, compact: bool = False) -> None:
        paragraph = self.doc.add_paragraph(style="List Bullet" if bullet else "Normal")
        paragraph.paragraph_format.keep_with_next = keep_next
        if compact:
            paragraph.paragraph_format.space_after = Pt(2)
        if bold_lead:
            paragraph.add_run(bold_lead + " ").bold = True
        paragraph.add_run(_text(text))

    def label(self, text: str) -> None:
        self.paragraph("", bold_lead=text, keep_next=True, compact=True)

    def details(self, value: Any, *, exclude: set[str] | None = None) -> None:
        """Readable lossless rendering of descriptive structures, without JSON dumps."""
        if isinstance(value, dict):
            for key, content in value.items():
                if key in (exclude or set()):
                    continue
                if isinstance(content, list) and any(isinstance(item, dict) for item in content):
                    self.label(_label(key))
                    for item in content:
                        self.paragraph(item, bullet=True)
                else:
                    self.paragraph(content, bold_lead=_label(key) + ":")
        elif isinstance(value, list):
            if not value:
                self.paragraph("None recorded.")
            for item in value:
                self.paragraph(item, bullet=True)
        else:
            self.paragraph(value)

    def table(self, headers: list[str], rows: list[list[Any]], *, widths: list[float] | None = None, caption: str | None = None, center: set[int] | None = None) -> None:
        if not rows:
            self.paragraph("No records supplied for this section.")
            return
        self.tables += 1
        if caption:
            self.doc.add_paragraph(f"Table {self.tables}  {caption}", style="Caption")
        table = self.doc.add_table(rows=1, cols=len(headers))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        if widths is None:
            section = self.doc.sections[-1]
            available = (section.page_width - section.left_margin - section.right_margin) / 914400
            widths = [available / len(headers)] * len(headers)
        for column, width in zip(table.columns, widths):
            column.width = Inches(width)
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            element = OxmlElement("w:" + edge)
            for key, value in (("val", "single"), ("sz", "5"), ("color", BORDER)):
                element.set(qn("w:" + key), value)
            borders.append(element)
        table._tbl.tblPr.append(borders)
        repeat = OxmlElement("w:tblHeader")
        repeat.set(qn("w:val"), "true")
        table.rows[0]._tr.get_or_add_trPr().append(repeat)
        for i, label in enumerate(headers):
            table.rows[0].cells[i].text = label
        for row in rows:
            cells = table.add_row().cells
            for i, value in enumerate(row):
                cells[i].text = _text(value)
        for row_index, row in enumerate(table.rows):
            no_split = OxmlElement("w:cantSplit")
            row._tr.get_or_add_trPr().append(no_split)
            for cell_index, cell in enumerate(row.cells):
                cell.width = Inches(widths[cell_index])
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                properties = cell._tc.get_or_add_tcPr()
                shading = OxmlElement("w:shd")
                shading.set(qn("w:fill"), DARK_BLUE if row_index == 0 else PALE_BLUE if row_index % 2 == 0 else "FFFFFF")
                properties.append(shading)
                margins = OxmlElement("w:tcMar")
                for edge, value in (("top", "85"), ("bottom", "85"), ("left", "95"), ("right", "95")):
                    element = OxmlElement("w:" + edge)
                    element.set(qn("w:w"), value)
                    element.set(qn("w:type"), "dxa")
                    margins.append(element)
                properties.append(margins)
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.space_after = Pt(1)
                    paragraph.paragraph_format.line_spacing = 1.05
                    paragraph.paragraph_format.keep_with_next = row_index == 0
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if cell_index in (center or set()) else WD_ALIGN_PARAGRAPH.LEFT
                    for run in paragraph.runs:
                        run.font.name = BODY_FONT
                        run.font.size = Pt(9.5)
                        run.font.bold = row_index == 0
                        run.font.color.rgb = RGBColor.from_string("FFFFFF" if row_index == 0 else "000000")
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def image(self, path: str | Path, caption: str, *, width: float | None = None, tile: bool = False, reserved_height: float = 0.0) -> None:
        from PIL import Image

        path = _resolve(path, self.run_dir)
        if not path.is_file():
            raise FileNotFoundError(f"Report image missing: {path}")
        section = self.doc.sections[-1]
        available_width = (section.page_width - section.left_margin - section.right_margin) / 914400
        full_height = (section.page_height - section.top_margin - section.bottom_margin) / 914400 - 0.45
        available_height = full_height - reserved_height
        width = min(width or available_width, available_width)
        with Image.open(path) as original:
            pixel_width, pixel_height = original.size
            fitted_width = min(width, available_height * pixel_width / pixel_height)
            # Generated UI annotations use 21 px text. Keep complete small
            # screens whenever their fitted text remains at least 9 pt.
            if tile and 21 * fitted_width * 72 / pixel_width < 9:
                from report_image_panels import plan_panels

                assets = self.run_dir / "report_assets"
                assets.mkdir(exist_ok=True)
                maximum_height = int(pixel_width * full_height / width)
                panels = plan_panels(path, maximum_height, assets)
                for index, part in enumerate(panels, 1):
                    self.image(part, f"{caption} panel {index} of {len(panels)}", width=width, reserved_height=reserved_height if index == 1 else 0.0)
                return
            width = fitted_width
        self.figures += 1
        self.doc.add_paragraph(f"Figure {self.figures}  {caption}", style="Caption")
        paragraph = self.doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        shape = paragraph.add_run().add_picture(str(path), width=Inches(width))
        shape._inline.docPr.set("descr", caption)
        paragraph.paragraph_format.space_after = Pt(8)

    def code(self, code: str) -> None:
        for line in code.splitlines():
            paragraph = self.doc.add_paragraph()
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.0
            run = paragraph.add_run(line or " ")
            run.font.name = "Consolas"
            run.font.size = Pt(8.5)


def _interfaces(architecture: dict) -> list[dict]:
    catalog = {item.get("id", item.get("interface_id")): item for item in architecture.get("interfaces", [])}
    result = []
    used = set()
    for index, connection in enumerate(architecture.get("connections", []), 1):
        references = connection.get("interface_ids")
        if references:
            for reference in references:
                result.append({**connection, **catalog[reference], "id": reference})
                used.add(reference)
            continue
        interface = connection.get("interface", {})
        if isinstance(interface, str):
            interface = catalog.get(interface, {"id": interface})
        reference = connection.get("interface_id")
        if reference:
            interface = {**catalog.get(reference, {"id": reference}), **interface}
            used.add(reference)
        result.append({**connection, **interface, "id": interface.get("id", reference or f"CONNECTION-{index}")})
    result.extend(item for identifier, item in catalog.items() if identifier not in used and not any(row.get("id") == identifier for row in result))
    return result


def _model_tables(package: dict) -> list[dict]:
    database = package.get("database", {})
    if isinstance(database.get("tables"), list):
        return database["tables"]
    models = package.get("source_models", {})
    if isinstance(models, dict) and isinstance(models.get("tables"), list):
        return models["tables"]
    raise ValueError("Full source database tables are required for report generation")


def _fields_table(report: Report, fields: list[dict], *, output: bool = False, caption: str) -> None:
    if output:
        report.paragraph("Required describes field presence in a successful response. Required fields are always returned on success; error responses are specified separately below.")
    rows = [[f["name"], f.get("type"), f.get("required", True), f.get("nullable", False), f.get("format", f.get("data_dictionary_id", "See data dictionary"))] for f in fields]
    report.table(["Parameter", "Type", "Required", "Allows NULL", "Format or data dictionary"], rows, widths=[1.8, 1.2, 0.8, 0.85, 2.32], caption=caption, center={2, 3})


def _scope(report: Report, package: dict, validation: dict) -> None:
    report.heading("1 Scope and input evidence")
    report.paragraph("This report specifies our group's Design stage for the Traceability Management System. The Design Agent combines functional requirements with class, use case and ER models to produce a component architecture and detailed data, behavior, database and user interface designs. The report presents the five deliverables requested by the instructor and evaluates the recorded outputs.")
    report.paragraph("The Requirements Agent retains responsibility for both functional and nonfunctional requirements. Only functional requirements are selected for this Design run. Cross-group comparison and integration are later project activities and are outside this report's scope.")
    report.table(["Logical input", "Use in Design"], [["Functional requirements", "Define capabilities, data rules and observable behavior"], ["Class diagrams", "Define domain classes, attributes, operations and relationships"], ["Use case diagrams", "Define interaction goals and requirement associations"], ["ER diagrams", "Define entities, columns, keys and relationships"]], widths=[1.8, 5.17], caption="The four Design input categories")
    report.paragraph("The supplied requirement records originally have unassigned type fields. A separate Design-stage manifest classifies the current behavior and data statements as functional requirements, with a rationale and source hash for each ID. This selection does not rewrite or grant new instructor approval to the upstream requirements.")
    diagrams = package.get("diagrams", [])
    if diagrams:
        report.paragraph("The PNG diagrams are registered visual inputs. Their structured JSON counterparts provide the semantics consumed by the text-only local Agent. File hashes establish the selected source versions; registration alone does not prove pixel-to-model equivalence.")
    report.details(package.get("input_scope", {}), exclude={"classifications"})
    report.heading("Output coverage", 2)
    report.table(["Required output", "Report location"], [["Data description with types formats presence and nullability", "Section 3"], ["Detailed use cases with parameters output and logic", "Section 4"], ["Component diagram and component interfaces and messages", "Section 2"], ["Database tables relationships constraints and SQL", "Section 5 and Appendix B"], ["User interfaces", "Section 6"], ["Author comments on Agent outputs", "Section 7"]], widths=[4.9, 2.07], caption="Instructor deliverable map")
    report.heading("Generation and revision evidence", 2)
    report.paragraph("The saved Design baseline, recorded revisions and refreshed local Agent tasks have different authorship. Diagrams, data dictionaries and SQL generated by projection code are attributed to that code rather than presented as new model responses. The evidence below identifies the actual run and its boundaries.")
    lineage = package.get("lineage", {})
    if isinstance(lineage, dict):
        categories = [("Current local Agent output", lineage.get("fresh_agent_sections", [])), ("Earlier Agent output retained with recorded corrections", lineage.get("retained_with_recorded_corrections", [])), ("Deterministic projections", lineage.get("deterministic_projections", []))]
        rows = [[category, sections] for category, sections in categories if sections]
        if rows:
            report.table(["Production category", "Recorded sections"], rows, widths=[2.55, 4.42], caption="Authorship and lineage of the design artifacts")
    for key in ("agent_revision", "approved_decisions", "lineage"):
        if package.get(key):
            report.details(package[key], exclude={"fresh_agent_sections", "retained_with_recorded_corrections", "deterministic_projections"} if key == "lineage" else None)
    if package.get("changes"):
        report.table(["Artifact", "Basis", "Revision"], [[item.get("artifact", item.get("id", "")), item.get("basis", ""), item.get("change", _text(item))] for item in package["changes"]], widths=[1.65, 1.6, 3.72], caption="Recorded revisions to the saved baseline")
    report.paragraph(validation.get("status", "See recorded verification details"), bold_lead="Recorded package validation status:")


def _architecture(report: Report, package: dict, renders: dict) -> None:
    architecture = package["architecture"]
    diagram = renders.get("component_diagram", {})
    overview = diagram.get("overview", diagram)
    if overview.get("png"):
        report.landscape(True)
        report.heading("2 High level architecture")
        report.image(overview["png"], "Design component diagram", width=9.75)
        report.landscape(False)
    else:
        raise ValueError("A rendered component diagram is required")
    report.paragraph("The component view identifies the system boundaries and responsibilities. The interface specifications state how connected components exchange requests, results and errors. These contracts connect the high level design to the detailed use cases.")
    report.table(["Component", "Layer", "Responsibility", "Source IDs"], [[f"{c['id']}\n{c['name']}", c.get("layer"), c.get("responsibility"), c.get("source_ids", [])] for c in architecture["components"]], widths=[1.8, 0.9, 2.67, 1.6], caption="Component responsibilities")
    report.heading("Component interfaces and messages", 2)
    interfaces = _interfaces(architecture)
    for interface in interfaces:
        report.heading(interface.get("name", interface.get("id", "Interface")), 3)
        report.paragraph(interface.get("id"), bold_lead="Interface ID:")
        report.paragraph(f"{interface.get('from', 'See provider')} -> {interface.get('to', 'See consumer')}", bold_lead="Connection:")
        report.details(interface, exclude={"id", "name", "from", "to", "interface", "interface_ids"})
    operations = architecture.get("operation_contracts", [])
    if operations:
        report.heading("Operation messages through the application interface", 2)
        report.paragraph("IF-OPERATIONS is the logical catalog of existing application services. Each row below identifies the concrete method and endpoint used for that operation, together with its request and response messages. The operation label identifies a contract; requests contain the listed request fields. This catalog introduces no dispatch endpoint or additional operation parameter. The typed parameters and processing logic appear in Section 4.")
        report.table(["Service and endpoint", "Request message fields", "Response message and errors"], [[f"{operation['operation']}\n{operation.get('method', '')} {operation.get('path', '')}\nUse cases: {_text(operation.get('use_case_ids', []))}", operation.get("request_fields", []), f"Response: {_text(operation.get('response_fields', []))}\nErrors: {_text(operation.get('errors', []))}"] for operation in operations], widths=[2.1, 2.35, 2.52], caption="Per operation messages for IF OPERATIONS")
        report.paragraph("Create Artifact and Categorize Artifact share the same inputs, normal outputs and creation flow. Their error vocabularies retain their individual use case sources. We recommend one explicit error schema mapping during implementation; that mapping has not been implemented or tested.")
        error_aliases = []
        for operation in operations:
            by_use_case = operation.get("error_contracts_by_use_case", {})
            if isinstance(by_use_case, dict):
                error_aliases.extend([f"{operation.get('method', '')} {operation.get('path', '')}", identifier, errors] for identifier, errors in by_use_case.items())
            elif isinstance(by_use_case, list):
                error_aliases.extend([f"{operation.get('method', '')} {operation.get('path', '')}", item.get("use_case_id", item.get("id", "")), item.get("errors", [])] for item in by_use_case)
        if error_aliases:
            report.table(["Shared endpoint", "Source use case", "Recorded error vocabulary"], error_aliases, widths=[1.65, 1.65, 3.67], caption="Error aliases retained by source use case")
    if architecture.get("decisions"):
        report.heading("Architecture decisions", 2)
        report.details(architecture["decisions"])
    if architecture.get("creation_metadata_policy"):
        report.heading("Creation metadata policy", 2)
        report.details(architecture["creation_metadata_policy"])


def _dictionary(report: Report, package: dict) -> None:
    report.heading("3 Data description")
    dictionary = package["data_dictionary"]
    report.paragraph(dictionary.get("required_nullable_semantics", "Required indicates whether a value must be present in the named request response or insert context. Nullable indicates whether the supplied or stored value can be NULL."))
    report.paragraph("A database-generated identity can be NOT NULL without being a required user input. An optional nullable input may be omitted and stored as NULL. Empty strings remain distinct from NULL unless a recorded field rule says otherwise.")
    report.heading("Database data dictionary", 2)
    report.paragraph("Database-generated keys are created by the database and do not require an insert value. Other stored values are mapped from the request, server or an existing record. For a nullable column, omission stores SQL NULL; a required insert value must be supplied. AUTO_INCREMENT in the source constraint identifies a generated key. These shared origin and omission rules apply to every physical field below.")
    groups = defaultdict(list)
    for field in dictionary["fields"]:
        if field.get("context") == "database":
            groups[field["table"]].append(field)
    for table, fields in groups.items():
        report.heading(table, 3)
        report.table(["Field and type", "Format and constraints", "Insert required", "Allows NULL"], [[f"{f['name']}\n{f['type']}", f"{f.get('format', '')}\n{f.get('constraints', '')}", f.get("required"), f.get("nullable")] for f in fields], widths=[1.8, 3.05, 1.0, 1.12], caption=f"Data description for {table}", center={2, 3})
        for field in fields:
            expected_origin = "database generated" if "AUTO_INCREMENT" in field.get("constraints", "") else "mapped request / server / existing record"
            expected_omission = "Generate key" if expected_origin == "database generated" else "Store NULL" if field.get("nullable") else "Supply valid value"
            if field.get("value_origin", expected_origin) != expected_origin or field.get("omission_policy", expected_omission) != expected_omission:
                report.paragraph(f"{field.get('value_origin', '')}; {field.get('omission_policy', '')}", bold_lead=field["name"] + ":")
    report.heading("Request and response data dictionary", 2)
    report.paragraph(COMMON_OMISSION_POLICY + ". Required and NULL remain separate attributes in the table. A successful response includes every field marked Required, including a NULL value where NULL is allowed. Exceptions and additional validation appear immediately after the relevant table.")
    request_groups = defaultdict(list)
    for field in dictionary["fields"]:
        if field.get("context") != "database":
            request_groups[field.get("use_case_id", "Shared")].append(field)
    for uc_id, fields in request_groups.items():
        name = next((u.get("name", u["id"]) for u in package["use_cases"] if u["id"] == uc_id), uc_id)
        report.heading(name, 3)
        report.table(["Field and context", "Type and format", "Required and NULL", "Storage mapping"], [[f"{f['name']}\n{f.get('context', '')}", f"{f.get('type', '')}\n{f.get('format', '')}", f"Required: {_text(f.get('required'))}\nNULL: {_text(f.get('nullable'))}", f.get("storage_mapping", []) or "Derived response or no direct stored field"] for f in fields], widths=[1.8, 2.0, 1.1, 2.07], caption=f"Request and response fields for {uc_id}", center={2})
        for field in fields:
            extra = []
            if field.get("omission_policy") and field["omission_policy"] != COMMON_OMISSION_POLICY:
                extra.append(field["omission_policy"])
            extra.extend(rule for rule in field.get("validation_rules", []) if rule != field.get("format"))
            if extra:
                report.paragraph(extra, bold_lead=field["name"] + ":")
    subtype_mapping = package.get("artifact_type_mapping") or next((uc["subtype_mapping"] for uc in package["use_cases"] if uc.get("subtype_mapping")), [])
    if subtype_mapping:
        report.heading("Artifact subtype and conditional field mapping", 2)
        report.paragraph("This shared matrix projects the source subtype structure and the approved creation policy. It applies to both Create Artifact and Categorize Artifact. The selected type determines which optional metadata field is shown and accepted. Optional description applies to every type. Hardware subtype name is copied from the base artifact name. GenericArtifact represents the two source types without a subtype table. The matrix adds no new table or required metadata field.")
        report.table(["Artifact type", "Subtype table", "Optional metadata", "Physical column", "Maximum length"], [[item["type"], item.get("table") or "No subtype table", item.get("metadata_field") or "None", f"{item['table']}.{item['column']}" if item.get("table") and item.get("column") else "No subtype column", item.get("maximum_length") if item.get("maximum_length") is not None else "Not applicable"] for item in subtype_mapping], widths=[2.0, 1.35, 1.0, 1.65, 0.97], caption="Shared subtype storage and conditional UI fields")
    if package.get("field_policy"):
        report.heading("Shared field rules", 2)
        report.paragraph("The data dictionary above includes every shared format, presence and NULL flag, storage mapping and use case specific omission exception. The field_policy section of design_handoff.json retains the full shared policies, their basis and source IDs. Only additional rules that have not already appeared in those entries are repeated below.")
        report.details(package["field_policy"], exclude={"fields"})
        for field in package["field_policy"].get("fields", []):
            entries = [item for item in dictionary["fields"] if item.get("context") != "database" and item.get("name") == field.get("name")]
            shown = {item.get("format", "") for item in entries} | {rule for item in entries for rule in item.get("validation_rules", [])} | {item.get("omission_policy", "") for item in entries}
            extra = [rule for rule in field.get("validation_rules", []) if rule not in shown]
            if field.get("omission_policy") and field["omission_policy"] not in shown:
                extra.append(field["omission_policy"])
            if field.get("format") and field["format"] not in shown:
                extra.append(field["format"])
            if extra:
                report.paragraph({"additional_rules": extra, "basis": field.get("basis"), "source_ids": field.get("source_ids", [])}, bold_lead=field["name"] + ":")


def _use_cases(report: Report, package: dict) -> None:
    report.heading("4 Detailed use cases")
    report.paragraph("Each use case gives its input parameters, output, normal logic, alternative paths and failure behavior. The service request and response field lists use the same names as the typed parameters. A test obligation is a design specification until an application implementation executes it.")
    for uc in package["use_cases"]:
        report.heading(uc.get("name", uc["id"]), 2)
        report.paragraph(uc["id"], bold_lead="Use case ID:")
        report.paragraph(uc.get("summary", ""))
        report.paragraph(uc.get("source_ids", []), bold_lead="Sources:")
        report.paragraph(uc.get("preconditions", []), bold_lead="Preconditions:")
        _fields_table(report, uc.get("inputs", []), caption=f"Input parameters for {uc['id']}")
        _fields_table(report, uc.get("outputs", []), output=True, caption=f"Outputs for {uc['id']}")
        report.label("Normal processing logic")
        for index, step in enumerate(uc.get("main_flow", []), 1):
            clean_step = re.sub(r"^\s*\d+\s*[.)]\s*", "", _text(step))
            report.paragraph(f"{index}. {clean_step}")
        report.label("Alternative processing")
        report.details(uc.get("alternate_flows", []))
        report.label("Errors and failure responses")
        errors = uc.get("errors", [])
        if errors and all(isinstance(error, dict) for error in errors):
            report.table(["Condition", "Response"], [[e.get("condition", ""), e.get("response", _text(e))] for e in errors], widths=[3.3, 3.67], caption=f"Failure behavior for {uc['id']}")
        else:
            report.details(errors)
        report.paragraph(uc.get("state_changes", []), bold_lead="State changes:")
        report.details(uc.get("service", {}))
        if uc.get("subtype_mapping"):
            report.paragraph("Use the shared artifact subtype and conditional field matrix in Section 3.", bold_lead="Subtype mapping:")
        for key in ("hardware_name_source", "category_options", "decisions"):
            if uc.get(key):
                report.paragraph(uc[key], bold_lead=_label(key) + ":")
    classes = package.get("classes", [])
    if classes:
        report.heading("Detailed class responsibilities", 2)
        report.paragraph("The class designs are retained from the earlier Design Agent baseline with the recorded corrections. They refine the supplied domain model and were not regenerated by the current local Agent run. The run package retains complete method logic and decisions; the following contract summary identifies responsibilities, invariants and method signatures without reproducing an implementation listing.")
        for cls in classes:
            report.heading(cls.get("name", cls["id"]), 3)
            report.paragraph(cls.get("purpose", cls.get("responsibility", "")), bold_lead=cls["id"] + ":")
            report.paragraph(cls.get("invariants", []), bold_lead="Invariants:")
            methods = cls.get("methods", [])
            if methods:
                report.paragraph([f"{method.get('name')}({'; '.join(_text(parameter) for parameter in method.get('parameters', []))}) -> {_text(method.get('returns'))}" for method in methods], bold_lead="Method contracts:")
            for key in ("enum_literals", "type_dispatch", "supporting_classes", "validation_context"):
                if cls.get(key):
                    report.paragraph(cls[key], bold_lead=_label(key) + ":")


def _database(report: Report, package: dict, renders: dict, sql_verification: dict) -> None:
    report.heading("5 Database tables and constraints")
    source_tables = _model_tables(package)
    report.paragraph("The database design preserves the supplied ER tables and relationships. Complete executable DDL appears in Appendix B. Source constraints, dialect adaptations and additional design rules are identified separately so their provenance remains clear.")
    report.paragraph("The table design narratives are retained from the earlier Design Agent baseline with recorded corrections. The schema columns and relationships come from the source model. The SQL listing is a deterministic projection of that model and the declared adaptations, rather than newly model-authored SQL.")
    report.details(package.get("database", {}), exclude={"sql", "tables"})
    foreign_rows = []
    fk = re.compile(r"FOREIGN KEY REFERENCES ([A-Za-z_][A-Za-z_0-9]*)\(([A-Za-z_][A-Za-z_0-9]*)\)", re.I)
    designs = {item["id"]: item for item in package.get("tables", [])}
    for table in source_tables:
        report.heading(table["name"], 2)
        table_id = table.get("design_input_id", "TB-" + re.sub(r"[^a-z0-9]+", "-", table["name"].lower()).strip("-"))
        design = designs.get(table_id, {})
        report.paragraph(design.get("purpose", ""))
        report.table(["Column", "Type", "Constraints", "Description"], [[col["name"], col["data_type"], col.get("constraints", ""), col.get("description", "")] for col in table["columns"]], widths=[1.8, 1.2, 2.15, 1.82], caption=f"Schema for {table['name']}")
        for col in table["columns"]:
            match = fk.search(col.get("constraints", ""))
            if match:
                foreign_rows.append([f"{table['name']}.{col['name']}", f"{match.group(1)}.{match.group(2)}"])
        report.details(design, exclude={"id", "purpose", "source_ids"})
    report.heading("Table relationships", 2)
    report.table(["Foreign key", "Referenced parent key"], foreign_rows, widths=[3.5, 3.47], caption="All source foreign key relationships")
    report.heading("SQL verification evidence", 2)
    report.paragraph("The following results are recorded from execution against the declared SQL engine. DDL execution and schema checks establish database behavior within that test scope; they do not establish that the application services or a deployment on a different engine have passed.")
    report.details(sql_verification, exclude={"tables", "checks", "cases"})
    if sql_verification.get("tables"):
        report.table(["Table", "Columns", "Foreign keys"], [[item.get("table"), item.get("columns"), item.get("foreign_keys")] for item in sql_verification["tables"]], widths=[4.1, 1.3, 1.57], caption="Executed schema introspection", center={1, 2})
    for key in ("checks", "cases"):
        if sql_verification.get(key):
            report.details(sql_verification[key])
    if renders.get("sql_adaptations"):
        report.heading("Declared SQL adaptations", 2)
        report.details(renders["sql_adaptations"])


def _ui(report: Report, package: dict, renders: dict) -> None:
    report.heading("6 User interfaces")
    report.paragraph("The medium fidelity wireframes show the designed inputs and interaction feedback. Detailed field specifications remain authoritative for validation and optionality. Create Artifact and Categorize Artifact share one creation screen; the other use cases have their own screens.")
    report.paragraph("The Create Artifact view is a catalog of all field states. The runtime form would show common fields together with only the metadata for the selected artifact type. The mapping in Section 3 and the rules below specify that conditional visibility. Formats and conditional annotations below are deterministic projections of the accepted typed use case inputs and the approved artifact type mapping. They add no native UI or API input fields and do not demonstrate an implemented frontend.")
    report.paragraph("Views that span several panels repeat a strip of context at their boundaries so labels and controls remain readable. This overlap is a presentation aid rather than an additional field or repeated interaction.")
    ui = package.get("ui", package.get("ui_specs", package.get("user_interfaces", {})))
    screens = ui.get("screens", ui.get("designs", [])) if isinstance(ui, dict) else ui
    pictures = {item["id"]: item for item in renders.get("ui_wireframes", [])}
    use_cases = {item["id"]: item for item in package["use_cases"]}
    conditional_fields = {item["metadata_field"]: item["type"] for item in package.get("artifact_type_mapping", []) if item.get("metadata_field")}
    report.landscape(True)
    for screen in screens:
        report.heading(screen.get("name", screen.get("title", screen["id"])), 2, compact=True)
        report.paragraph(screen.get("use_case_ids", []), bold_lead="Use cases:", keep_next=True, compact=True)
        picture = pictures.get(screen["id"])
        if picture is None:
            raise ValueError(f"Missing wireframe for {screen['id']}")
        report.image(picture["png"], f"{screen['id']} medium fidelity wireframe", tile=True, reserved_height=0.5)
        fields = screen.get("fields", [])
        if fields:
            rows = []
            linked_fields = {field["name"]: field for uc_id in screen.get("use_case_ids", []) for field in use_cases[uc_id].get("inputs", [])}
            is_creation = bool(set(screen.get("use_case_ids", [])) & {"UC-create-artifact", "UC-categorize-artifact"})
            for field in fields:
                behavior = {key: value for key, value in field.items() if key not in {"name", "type", "control", "widget", "required", "nullable"}}
                typed_input = linked_fields.get(field["name"], {})
                if typed_input.get("format"):
                    behavior["typed_service_format"] = typed_input["format"]
                if is_creation and field["name"] in conditional_fields:
                    behavior["conditional_visibility"] = "Show only when Type=" + conditional_fields[field["name"]]
                if field["name"] == "traceStatus":
                    behavior["approved_omission_rule"] = "Omission selects PROPOSED; explicitly supplied NULL or an invalid literal is rejected"
                rows.append([field["name"], f"{field.get('type', '')}\n{field.get('control', field.get('widget', ''))}", f"Required: {_text(field.get('required'))}\nNullable: {_text(field.get('nullable'))}", _text(behavior)])
            report.table(["Field", "Type or control", "Presence and NULL", "Validation and behavior"], rows, widths=[1.85, 1.6, 1.45, 5.49], caption=f"Field specification for {screen['id']}")
        report.details(screen, exclude={"id", "name", "title", "fields", "use_case_ids"})
    report.landscape(False)


def _review(report: Report, author_review: dict, validation: dict, package: dict) -> None:
    report.heading("7 Evaluation of Design Agent outputs")
    report.paragraph("This section contains the author evaluation prepared with Codex assistance for review by the Design group. Its recorded authorship and review status identify any completed student review. It is separate from Agent self-review. A generated design, an automated consistency check and a human acceptance decision are different forms of evidence; no unrecorded human sign-off is implied.")
    for key, value in author_review.items():
        if isinstance(value, (dict, list)):
            report.heading(_label(key), 2)
            report.details(value)
        else:
            report.paragraph(value, bold_lead=_label(key) + ":")
    if package.get("agent_review"):
        report.heading("Agent self review", 2)
        report.paragraph("The author evaluation above corrects or rejects the specific observations identified there. The following is the original local Design Agent self-review, retained without endorsement. It does not constitute the authors' acceptance decision.")
        report.details(package["agent_review"])
    report.heading("Recorded automated validation", 2)
    report.details(validation)


def _traceability(report: Report, package: dict) -> None:
    report.heading("8 Requirement traceability and remaining gaps")
    report.paragraph("The matrix links each functional requirement to its use cases and test obligations. A missing use case mapping is shown as a gap or a shared data rule requiring explicit treatment. A test ID records an obligation; it does not prove that the application has implemented or passed that behavior.")
    report.paragraph("The test obligations are retained from the earlier Design Agent baseline with recorded corrections. They remain specifications for later application testing, distinct from the toolchain tests and SQL checks executed during this revision.")
    uc_map = defaultdict(list)
    for uc in package["use_cases"]:
        for source in uc.get("source_ids", []):
            if source.startswith("REQ-"):
                uc_map[source].append(uc["id"])
    tests = defaultdict(list)
    for test in package.get("tests", []):
        tests[test["requirement_id"]].append(test["id"])
    traceability = package.get("traceability", {})
    rows = []
    for item in package["requirements"]:
        identifier = item["requirement_id"]
        recorded = traceability.get(identifier, {}) if isinstance(traceability, dict) else {}
        rows.append([identifier, item["requirement_text"], recorded.get("use_case_ids", uc_map[identifier]) or "No direct mapping recorded", recorded.get("test_ids", tests[identifier]) or "None recorded", recorded.get("coverage", "See mappings")])
    report.table(["Req ID", "Functional statement", "Use cases", "Test obligations", "Design coverage"], rows, widths=[0.8, 2.75, 1.45, 1.1, 0.87], caption="Functional requirement coverage")
    if traceability:
        report.heading("Traceability findings", 2)
        if isinstance(traceability, dict):
            for identifier, record in traceability.items():
                if isinstance(record, dict) and record.get("gap"):
                    report.paragraph(record["gap"], bold_lead=identifier + ":")
            bases = sorted({record["basis"] for record in traceability.values() if isinstance(record, dict) and record.get("basis")})
            for basis in bases:
                report.paragraph(basis, bold_lead="Mapping basis:")
        else:
            report.details(traceability)


def _appendices(report: Report, package: dict, sql: str) -> None:
    report.heading("Appendix A Source modeling diagrams")
    report.paragraph("These are the registered Modeling Agent inputs. They remain distinct from the new Design component diagram and user interface wireframes. Overlapping detail regions enlarge the unchanged class and ER diagrams for reading. Each overview preserves the complete relationship layout; region captions identify the detail locations.")
    for diagram in package.get("diagrams", []):
        report.heading(diagram.get("type", "Source diagram"), 2)
        report.image(diagram["path"], f"Source {diagram.get('type', 'modeling diagram').replace('_', ' ')}")
        report.paragraph(diagram.get("sha256"), bold_lead="Source SHA-256:")
        if diagram.get("semantic_model"):
            report.paragraph(diagram["semantic_model"], bold_lead="Structured counterpart:")
        if diagram.get("type") in {"class_diagram", "er_diagram"}:
            from report_image_panels import source_diagram_detail_panels

            details = source_diagram_detail_panels(_resolve(diagram["path"], report.run_dir), report.run_dir / "report_assets" / diagram["type"], tile_width=900, tile_height=550, overlap=60)
            report.landscape(True)
            for part in details:
                report.image(part["path"], f"Source {diagram['type'].replace('_', ' ')} detail row {part['row']} column {part['column']}")
            report.landscape(False)
    report.heading("Appendix B Complete executable SQLite schema")
    report.paragraph("The listing below is complete. It is generated from the source schema using the declared adaptations and is the SQL covered by the recorded SQLite verification. Foreign key enforcement must be enabled on each SQLite connection.")
    report.code(sql)
    report.heading("Appendix C Evidence references")
    report.paragraph("The run directory contains the machine-readable design package, raw Agent responses, validation evidence, generated visual assets and SQL. Historical reports and outputs are retained separately.")
    files = package.get("input_files", {})
    report.table(["Input", "Source file", "SHA 256"], [[key, Path(value["path"]).name, value.get("sha256", "")] for key, value in files.items()], widths=[1.25, 2.1, 3.62], caption="Input source identities")
    for filename in ("design_handoff.json", "render_manifest.json", "validation_report.json", "author_review.json"):
        path = report.run_dir / filename
        if path.is_file():
            report.paragraph(f"{filename}  SHA-256 {sha256(path.read_bytes()).hexdigest()}")


def build(run_dir: str | Path, output: str | Path, *, replace: bool = False) -> dict:
    # No deletion or directory traversal is performed. absolute() avoids a
    # Windows sandbox realpath failure while retaining explicitly named paths.
    run_dir, output = Path(run_dir).absolute(), Path(output).absolute()
    if output.exists() and not replace:
        raise FileExistsError(f"Refusing to replace an existing report without --replace: {output}")
    package = _json(run_dir / "design_handoff.json")
    renders = _json(run_dir / "render_manifest.json")
    validation = _json(run_dir / "validation_report.json")
    author_review = _json(run_dir / "author_review.json")
    sql_path = renders.get("sqlite_sql", renders.get("sql", {}).get("sqlite"))
    sql = _resolve(sql_path, run_dir).read_text(encoding="utf-8") if sql_path else package.get("database", {}).get("sql")
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("Complete SQLite SQL is required")
    recorded_sql = package.get("database", {}).get("sql")
    if recorded_sql and recorded_sql != sql:
        raise ValueError("Package SQL differs from the rendered verified SQL")
    verification_path = renders.get("sql_verification_file")
    sql_verification = _json(_resolve(verification_path, run_dir)) if verification_path else renders.get("sql_verification")
    if not isinstance(sql_verification, dict):
        raise ValueError("Recorded SQL verification evidence is required")
    report = Report(run_dir)
    report.doc.core_properties.title = "Design AI Agent Report"
    report.doc.core_properties.subject = "Traceability Management System own-group Design revision"
    report.doc.core_properties.author = "Design group with Codex assistance"
    report.doc.add_paragraph("Design AI Agent Report", style="Title")
    report.doc.add_paragraph("Traceability Management System", style="Subtitle")
    report.paragraph("Design group deliverable 16 October 2026")
    report.paragraph("The revised design connects the supplied functional requirements and software models to five concrete deliverables: data descriptions, detailed use cases, a component diagram with interface contracts, database tables with SQL and constraints, and user interface designs. Recorded execution and author evaluation establish what has been generated and checked, with remaining limitations identified explicitly.")
    _scope(report, package, validation)
    _architecture(report, package, renders)
    _dictionary(report, package)
    _use_cases(report, package)
    _database(report, package, renders, sql_verification)
    _ui(report, package, renders)
    _review(report, author_review, validation, package)
    _traceability(report, package)
    _appendices(report, package, sql)
    output.parent.mkdir(parents=True, exist_ok=True)
    report.doc.save(output)
    return {"output": str(output), "figures": report.figures, "tables": report.tables,
            "requires_render_and_all_page_visual_review": True,
            "source_package_sha256": sha256((run_dir / "design_handoff.json").read_bytes()).hexdigest()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("output_docx", type=Path)
    parser.add_argument("--replace", action="store_true", help="Replace only this explicitly named revision report during QA")
    args = parser.parse_args()
    print(json.dumps(build(args.run_dir, args.output_docx, replace=args.replace), indent=2))


if __name__ == "__main__":
    main()
