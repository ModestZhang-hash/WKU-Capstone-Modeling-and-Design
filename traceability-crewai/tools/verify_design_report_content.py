"""Check that the delivered DOCX preserves the accepted Design package content.

This is a structural content check. Visual QA remains a separate mandatory gate.
Run with the bundled document Python runtime.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from docx import Document


def compact(value: object) -> str:
    return re.sub(r"\s+", " ", str(value)).strip()


def verify(run_dir: Path, report_path: Path) -> dict:
    package = json.loads((run_dir / "design_handoff.json").read_text(encoding="utf-8"))
    author = json.loads((run_dir / "author_review.json").read_text(encoding="utf-8"))
    doc = Document(report_path)
    paragraphs = [p.text for p in doc.paragraphs]
    text = compact("\n".join(paragraphs + [c.text for t in doc.tables for r in t.rows for c in r.cells]))
    rows = [tuple(compact(c.text) for c in r.cells) for t in doc.tables for r in t.rows]
    row_counts = Counter(rows)
    errors: list[str] = []

    def require(condition: bool, label: str) -> None:
        if not condition:
            errors.append(label)

    headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    mandatory = ["2 High level architecture", "3 Data description", "4 Detailed use cases",
                 "5 Database tables and constraints", "6 User interfaces",
                 "7 Evaluation of Design Agent outputs", "8 Requirement traceability and remaining gaps",
                 "Appendix B Complete executable SQLite schema"]
    for heading in mandatory:
        require(heading in headings, f"Missing section: {heading}")

    dictionary_rows: list[tuple[str, ...]] = []
    for f in package["data_dictionary"]["fields"]:
        yes = lambda v: "Yes" if v else "No"
        if f["context"] == "database":
            row = (compact(f["name"] + "\n" + f["type"]),
                   compact(f.get("format", "") + "\n" + f.get("constraints", "")),
                   yes(f["required"]), yes(f["nullable"]))
        else:
            mapping = f.get("storage_mapping", [])
            if isinstance(mapping, list):
                mapping = "; ".join(mapping)
            row = (compact(f["name"] + "\n" + f["context"]),
                   compact(f["type"] + "\n" + f.get("format", "")),
                   compact(f"Required: {yes(f['required'])}\nNULL: {yes(f['nullable'])}"),
                   compact(mapping or "Derived response or no direct stored field"))
        dictionary_rows.append(row)
    for row, expected in Counter(dictionary_rows).items():
        require(row_counts[row] >= expected, f"Missing or altered dictionary row: {row[0]}")

    typed_fields = 0
    for uc in package["use_cases"]:
        require(uc["name"] in headings, f"Missing use case: {uc['id']}")
        require(uc["id"] in text, f"Missing use case ID: {uc['id']}")
        for key in ("inputs", "outputs"):
            for f in uc[key]:
                row = (f["name"], f["type"], "Yes" if f.get("required", True) else "No",
                       "Yes" if f.get("nullable", False) else "No",
                       compact(f.get("format", f.get("data_dictionary_id", "See data dictionary"))))
                require(row_counts[row] > 0, f"Missing typed {key} field: {uc['id']}/{f['name']}")
                typed_fields += 1
        for step in uc.get("main_flow", []):
            step = re.sub(r"^\s*\d+\s*[.)]\s*", "", str(step))
            require(compact(step) in text, f"Missing processing step: {uc['id']}/{step[:60]}")

    sql_lines = [line for line in package["database"]["sql"].splitlines() if line.strip()]
    for line in sql_lines:
        require(compact(line) in text, f"Missing SQL line: {line[:80]}")
    for req in package["requirements"]:
        require(req["requirement_id"] in text and compact(req["requirement_text"]) in text,
                f"Missing requirement: {req['requirement_id']}")
    for req_id in ("REQ-023", "REQ-040"):
        require(package["traceability"][req_id]["coverage"].lower() == "partial", f"Gap no longer partial: {req_id}")
        require(compact(package["traceability"][req_id]["gap"]) in text, f"Missing disclosed gap: {req_id}")
    for assessment in author["output_assessments"]:
        require(compact(assessment["assessment"]) in text, f"Missing author evaluation: {assessment['output']}")
    for finding in author["findings"]:
        require(finding["id"] in text and compact(finding["action"]) in text, f"Missing author finding: {finding['id']}")
    require("retained without endorsement" in text, "Agent self-review endorsement disclaimer absent")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors,
            "docx": str(report_path.absolute()), "docx_sha256": sha256(report_path.read_bytes()).hexdigest(),
            "package_sha256": sha256((run_dir / "design_handoff.json").read_bytes()).hexdigest(),
            "checks": {"dictionary_entries": len(dictionary_rows), "typed_use_case_fields": typed_fields,
                       "use_cases": len(package["use_cases"]), "requirements": len(package["requirements"]),
                       "nonblank_sql_lines": len(sql_lines), "tables": len(doc.tables),
                       "inline_figures": len(doc.inline_shapes), "author_assessments": len(author["output_assessments"])},
            "visual_qa": "Separate full-page visual review required"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("output_json", type=Path)
    args = parser.parse_args()
    result = verify(args.run_dir, args.report)
    args.output_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
