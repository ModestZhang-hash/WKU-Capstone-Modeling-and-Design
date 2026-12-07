"""Deterministic ordered extraction from DOCX without semantic inference."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from traceability_crew.docx_audit.models import ExtractionResult, SourceBlock


W_P = qn("w:p")
W_R = qn("w:r")
W_T = qn("w:t")
W_TAB = qn("w:tab")
W_BR = qn("w:br")
W_CR = qn("w:cr")
W_TBL = qn("w:tbl")
W_TR = qn("w:tr")
W_TC = qn("w:tc")


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _xml_text(element) -> str:
    pieces: list[str] = []
    for node in element.iter():
        if node.tag in {W_T, qn("w:delText")}:
            pieces.append(node.text or "")
        elif node.tag == W_TAB:
            pieces.append("\t")
        elif node.tag in {W_BR, W_CR}:
            pieces.append("\n")
    return "".join(pieces)


class _Extractor:
    def __init__(self, path: Path):
        self.path = path
        self.document_hash = file_sha256(path)
        self.document = Document(path)
        self.blocks: list[SourceBlock] = []
        self.tables: list[dict] = []
        self.order = 0
        self.table_counter = 0
        self.body_paragraph_counter = 0
        self.heading_path: list[str] = []
        self.style_usage: dict[str, int] = {}
        self.heading_usage: dict[str, int] = {}
        self.counts = {
            "body_paragraphs": 0,
            "body_runs": 0,
            "headings": 0,
            "caption_paragraphs": 0,
            "top_level_tables": 0,
            "nested_tables": 0,
            "rows": 0,
            "canonical_cells": 0,
            "empty_canonical_cells": 0,
            "horizontal_merges": 0,
            "vertical_merge_restarts": 0,
            "vertical_merge_continuations": 0,
            "omitted_grid_positions": 0,
            "sections": len(self.document.sections),
        }

    def _id(self, block_type: str, locator: str) -> str:
        material = (
            f"traceability.docx_audit.v1|{self.document_hash}|"
            f"word/document.xml|{block_type}|{locator}"
        )
        return "src_" + sha256(material.encode("utf-8")).hexdigest()[:32]

    def _record(self, *, block_type: str, locator: str, raw_text: str, **values) -> SourceBlock:
        record = SourceBlock(
            document_sha256=self.document_hash,
            document_part="word/document.xml",
            source_id=self._id(block_type, locator),
            block_type=block_type,
            document_order=self.order,
            heading_path=list(self.heading_path),
            raw_text=raw_text,
            normalized_text=normalize_text(raw_text),
            xml_path_or_equivalent_locator=locator,
            source_text_sha256=sha256(raw_text.encode("utf-8")).hexdigest(),
            **values,
        )
        self.order += 1
        self.blocks.append(record)
        return record

    def _heading_level(self, paragraph: Paragraph) -> int | None:
        name = paragraph.style.name if paragraph.style is not None else ""
        match = re.match(r"Heading\s+(\d+)$", name, re.IGNORECASE)
        return int(match.group(1)) if match else None

    def _paragraph(self, element, locator: str, parent_id: str | None, paragraph_index: int) -> None:
        paragraph = Paragraph(element, self.document._body)
        raw = _xml_text(element)
        if parent_id is None:
            self.counts["body_paragraphs"] += 1
            style_name = paragraph.style.name if paragraph.style is not None else "(none)"
            self.style_usage[style_name] = self.style_usage.get(style_name, 0) + 1
            if style_name.lower() == "caption":
                self.counts["caption_paragraphs"] += 1
            level = self._heading_level(paragraph)
            if level is not None:
                self.counts["headings"] += 1
                self.heading_usage[style_name] = self.heading_usage.get(style_name, 0) + 1
                self.heading_path = self.heading_path[: level - 1]
                while len(self.heading_path) < level - 1:
                    self.heading_path.append("")
                self.heading_path.append(raw)
        record = self._record(
            block_type="paragraph",
            locator=locator,
            raw_text=raw,
            parent_source_id=parent_id,
            paragraph_index=paragraph_index,
        )
        direct_runs = [child for child in element if child.tag == W_R]
        if parent_id is None:
            self.counts["body_runs"] += len(direct_runs)
        for run_index, run in enumerate(direct_runs):
            self._record(
                block_type="run",
                locator=f"{locator}/r[{run_index + 1}]",
                raw_text=_xml_text(run),
                parent_source_id=record.source_id,
                paragraph_index=paragraph_index,
                run_index=run_index,
            )

    @staticmethod
    def _int_val(element, child_name: str, default: int = 0) -> int:
        child = element.find(qn(child_name))
        if child is None:
            return default
        value = child.get(qn("w:val"))
        return int(value) if value and value.isdigit() else default

    def _table(self, element, locator: str, parent_id: str | None, table_path: str, depth: int) -> None:
        self.table_counter += 1
        table_id = f"tbl_{self.table_counter}"
        raw = _xml_text(element)
        table_record = self._record(
            block_type="table",
            locator=locator,
            raw_text=raw,
            parent_source_id=parent_id,
            table_id=table_id,
            table_path=table_path,
            nesting_depth=depth,
        )
        if depth == 0:
            self.counts["top_level_tables"] += 1
        else:
            self.counts["nested_tables"] += 1

        grid = element.find(qn("w:tblGrid"))
        grid_columns = 0 if grid is None else sum(1 for c in grid if c.tag == qn("w:gridCol"))
        table_info = {
            "schema_version": "traceability.docx_audit.v1",
            "table_id": table_id,
            "table_path": table_path,
            "nesting_depth": depth,
            "source_id": table_record.source_id,
            "grid_columns": grid_columns,
            "rows": 0,
            "canonical_cells": 0,
            "horizontal_merges": 0,
            "vertical_merge_restarts": 0,
            "vertical_merge_continuations": 0,
            "omitted_grid_positions": 0,
        }
        active_vertical: dict[int, str] = {}
        rows = [child for child in element if child.tag == W_TR]
        for row_index, row in enumerate(rows):
            self.counts["rows"] += 1
            table_info["rows"] += 1
            row_locator = f"{locator}/tr[{row_index + 1}]"
            row_record = self._record(
                block_type="row",
                locator=row_locator,
                raw_text=_xml_text(row),
                parent_source_id=table_record.source_id,
                table_id=table_id,
                table_path=table_path,
                nesting_depth=depth,
                row_index=row_index,
            )
            tr_pr = row.find(qn("w:trPr"))
            grid_before = self._int_val(tr_pr, "w:gridBefore") if tr_pr is not None else 0
            grid_after = self._int_val(tr_pr, "w:gridAfter") if tr_pr is not None else 0
            self.counts["omitted_grid_positions"] += grid_before + grid_after
            table_info["omitted_grid_positions"] += grid_before + grid_after
            grid_column = grid_before
            cells = [child for child in row if child.tag == W_TC]
            for cell_index, cell in enumerate(cells):
                tc_pr = cell.find(qn("w:tcPr"))
                span = self._int_val(tc_pr, "w:gridSpan", 1) if tc_pr is not None else 1
                span = max(span, 1)
                start = grid_column
                end = start + span - 1
                v_merge = tc_pr.find(qn("w:vMerge")) if tc_pr is not None else None
                if v_merge is None:
                    v_state = "none"
                else:
                    v_state = "restart" if v_merge.get(qn("w:val")) == "restart" else "continue"
                cell_locator = f"{row_locator}/tc[{cell_index + 1}]"
                cell_source_id = self._id("cell", cell_locator)
                notes: list[str] = []
                if v_state == "continue":
                    anchor = active_vertical.get(start)
                    notes.append("vertical_merge_projection_not_independent_fact")
                else:
                    anchor = cell_source_id
                cell_record = self._record(
                    block_type="cell",
                    locator=cell_locator,
                    raw_text=_xml_text(cell) if v_state != "continue" else "",
                    parent_source_id=row_record.source_id,
                    table_id=table_id,
                    table_path=table_path,
                    nesting_depth=depth,
                    row_index=row_index,
                    cell_index=cell_index,
                    grid_column_start=start,
                    grid_column_end=end,
                    merge_anchor=anchor,
                    horizontal_span=span,
                    vertical_merge_state=v_state,
                    is_canonical_merge_anchor=v_state != "continue",
                    extraction_notes=notes,
                )
                self.counts["canonical_cells"] += 1
                table_info["canonical_cells"] += 1
                if not cell_record.raw_text:
                    self.counts["empty_canonical_cells"] += 1
                if span > 1:
                    self.counts["horizontal_merges"] += 1
                    table_info["horizontal_merges"] += 1
                if v_state == "restart":
                    self.counts["vertical_merge_restarts"] += 1
                    table_info["vertical_merge_restarts"] += 1
                    for col in range(start, end + 1):
                        active_vertical[col] = cell_record.source_id
                elif v_state == "continue":
                    self.counts["vertical_merge_continuations"] += 1
                    table_info["vertical_merge_continuations"] += 1
                else:
                    for col in range(start, end + 1):
                        active_vertical.pop(col, None)

                paragraph_index = 0
                nested_index = 0
                for child in cell:
                    if child.tag == W_P:
                        self._paragraph(
                            child,
                            f"{cell_locator}/p[{paragraph_index + 1}]",
                            cell_record.source_id,
                            paragraph_index,
                        )
                        paragraph_index += 1
                    elif child.tag == W_TBL:
                        nested_index += 1
                        self._table(
                            child,
                            f"{cell_locator}/tbl[{nested_index}]",
                            cell_record.source_id,
                            f"{table_path}/r{row_index + 1}.c{start + 1}.t{nested_index}",
                            depth + 1,
                        )
                grid_column = end + 1
        self.tables.append(table_info)

    def run(self) -> ExtractionResult:
        paragraph_index = 0
        table_index = 0
        body = self.document.element.body
        for child in body:
            if child.tag == W_P:
                paragraph_index += 1
                self._paragraph(
                    child,
                    f"/word/document.xml/body/p[{paragraph_index}]",
                    None,
                    paragraph_index - 1,
                )
            elif child.tag == W_TBL:
                table_index += 1
                self._table(
                    child,
                    f"/word/document.xml/body/tbl[{table_index}]",
                    None,
                    f"t{table_index}",
                    0,
                )
        self.counts["source_records"] = len(self.blocks)
        self.counts["style_usage"] = dict(sorted(self.style_usage.items()))
        self.counts["heading_usage"] = dict(sorted(self.heading_usage.items()))
        return ExtractionResult(
            document_sha256=self.document_hash,
            source_blocks=self.blocks,
            structure=self.counts,
            tables=self.tables,
        )


def extract_document(path: str | Path) -> ExtractionResult:
    """Extract deterministic provenance records from an unchanged DOCX."""

    return _Extractor(Path(path)).run()
