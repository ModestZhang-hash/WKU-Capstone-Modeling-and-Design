"""CLI for the class/table part of the local Requirement AI Agent."""

from __future__ import annotations

import argparse
from pathlib import Path

from traceability_crew.assignment3.schema_agent import run_schema_generation


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_docx", type=Path)
    parser.add_argument("output_dir", type=Path)
    arguments = parser.parse_args()
    classes, tables = run_schema_generation(arguments.source_docx, arguments.output_dir)
    print(f"classes={len(classes.classes)} relationships={len(classes.relationships)} tables={len(tables.tables)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
