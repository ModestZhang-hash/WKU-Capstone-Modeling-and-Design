"""Read the instructor DOCX as the sole human-supplied modelling input."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph


@dataclass(frozen=True)
class SourceTable:
    source_id: str
    name: str
    rows: list[list[str]]

    def prompt_text(self) -> str:
        lines = [f"[{self.source_id}] TABLE {self.name}"]
        for index, row in enumerate(self.rows):
            lines.append(f"[{self.source_id}.R{index:02d}] " + " | ".join(row))
        return "\n".join(lines)


@dataclass(frozen=True)
class InstructorSource:
    path: Path
    paragraphs: list[tuple[str, str]]
    tables: list[SourceTable]
    inline_image_count: int

    @classmethod
    def read(cls, path: str | Path) -> "InstructorSource":
        resolved = Path(path).resolve()
        document = Document(resolved)
        paragraphs: list[tuple[str, str]] = []
        raw_tables: list[tuple[str, list[list[str]]]] = []
        for index, child in enumerate(document.element.body.iterchildren()):
            if child.tag == qn("w:p"):
                content = Paragraph(child, document).text.strip()
                if content:
                    paragraphs.append((f"P{index:03d}", content))
            elif child.tag == qn("w:tbl"):
                table = Table(child, document)
                rows = [
                    [" ".join(cell.text.split()) for cell in row.cells]
                    for row in table.rows
                ]
                raw_tables.append((f"T{index:03d}", rows))

        names: list[str] = []
        collecting = False
        for _, content in paragraphs:
            if content == "List of database tables:":
                collecting = True
                continue
            if collecting and content.lower().startswith("table 1:"):
                break
            if collecting:
                names.append(content)
        database_tables = [
            (source_id, rows)
            for source_id, rows in raw_tables
            if rows and rows[0] and rows[0][0].lower() == "column"
        ]
        if len(database_tables) != len(names):
            raise ValueError(
                f"DOCX table names/definitions differ: {len(names)} names, "
                f"{len(database_tables)} definitions"
            )
        tables = [
            SourceTable(source_id, name, rows)
            for name, (source_id, rows) in zip(names, database_tables)
        ]
        return cls(resolved, paragraphs, tables, len(document.inline_shapes))

    def class_context(self) -> str:
        """Return the first source UML definition and its adjacent attribute table."""

        lines: list[str] = []
        active = False
        for source_id, content in self.paragraphs:
            if content == "The Class Diagram":
                active = True
            if active:
                lines.append(f"[{source_id}] {content}")
            if active and content.startswith("I cannot directly generate"):
                lines.pop()
                break
        class_tables = [table for table in self.tables if table.name == "CLASS_ATTRIBUTES"]
        return "\n".join(lines + [table.prompt_text() for table in class_tables])

    def table_batches(self, size: int = 5) -> list[list[SourceTable]]:
        return [self.tables[index : index + size] for index in range(0, len(self.tables), size)]
