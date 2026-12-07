"""Inspect retained drafts and explicit author revisions without importing code."""
from __future__ import annotations

import ast
from collections import Counter
import difflib
from hashlib import sha256
import json
from pathlib import Path

from .legacy_v3_contracts import FR_FUNCTIONS
from .runner import write


def _nodes(source: str) -> dict:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    result = {}
    def visit(body, prefix=""):
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, prefix + node.name + ".")
            elif isinstance(node, ast.FunctionDef):
                result[prefix + node.name] = ast.dump(node, include_attributes=False)
    visit(tree.body)
    return result


def document_origins(run: Path) -> dict:
    records = json.loads((run / "generation/records.json").read_text(encoding="utf-8"))
    rows = []
    for req, (module, function) in FR_FUNCTIONS.items():
        name = module.removesuffix(".py")
        selected = records[name]["selected_attempt"]
        candidate = run / "generation" / f"{name}.attempt{selected:02d}.candidate.py"
        before = _nodes(candidate.read_text(encoding="utf-8"))
        final = _nodes((run / "application/traceability_app" / module).read_text(encoding="utf-8"))
        if function not in before:
            status = "AUTHOR_IMPLEMENTED_AFTER_INCOMPLETE_MODEL_DRAFT"
        elif before[function] != final.get(function):
            status = "MODEL_FUNCTION_REVISED_BY_AUTHOR"
        else:
            status = "MODEL_FUNCTION_BODY_RETAINED_WITH_REVIEWED_MODULE_CONTEXT"
        rows.append({"requirement": req, "module": module, "function": function,
                     "origin": status, "selected_model_attempt": selected,
                     "retained_model_candidate": candidate.relative_to(run).as_posix(),
                     "final_function_ast_sha256": sha256(final.get(function, "").encode()).hexdigest()})
    patches = []
    for record_path in sorted((run / "generation/author_repairs").glob("*.json")):
        record = json.loads(record_path.read_text(encoding="utf-8"))
        before = (run / record["before_source_path"]).read_text(encoding="utf-8")
        after = (run / record["after_source_path"]).read_text(encoding="utf-8")
        patch = "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                           fromfile=record["before_source_path"], tofile=record["after_source_path"]))
        patch_path = run / "generation/author_diffs" / (record_path.stem + ".patch")
        write(patch_path, patch)
        patches.append({"record": record_path.relative_to(run).as_posix(), "patch": patch_path.relative_to(run).as_posix(),
                        "patch_sha256": sha256(patch_path.read_bytes()).hexdigest(), "reason": record["reason"]})
    attempts = [entry for record in records.values() for entry in record["attempts"]]
    report = {"model_only_correctness_claim": False,
              "meaning": "Real local model drafts were reviewed and corrected by the author. Final offline acceptance evaluates the delivered code, not the raw model alone.",
              "model_attempt_records": len(attempts), "model_attempt_syntax_status": dict(Counter(entry["syntax_status"] for entry in attempts)),
              "fr_function_origin_counts": dict(Counter(row["origin"] for row in rows)),
              "fr_functions": rows, "author_correction_records": len(patches), "patches": patches,
              "limits": "AST origin comparison is source attribution, not independent correctness proof. A retained function can depend on author-corrected imports/helpers."}
    write(run / "generation/function_origins.json", report)
    lines = ["# Model and author provenance", "", report["meaning"], "",
             "The model alone is not claimed to satisfy all 33 FRs. Common infrastructure, the public facade, DDL projection and verification/reporting tooling are author-written.", "",
             "| FR | Module / function | Final source attribution |", "| --- | --- | --- |"]
    lines.extend(f"| {row['requirement']} | {row['module']}:{row['function']} | {row['origin']} |" for row in rows)
    lines += ["", "See function_origins.json, original model candidates, author_repairs before/after snapshots, and author_diffs patches for the exact evidence.", ""]
    write(run / "generation/source_origins.md", "\n".join(lines))
    return report
