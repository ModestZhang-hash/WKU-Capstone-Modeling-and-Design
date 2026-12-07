"""Explicit author corrections, preserving original model and candidate hashes."""
from __future__ import annotations

import ast
from hashlib import sha256
from pathlib import Path

from .runner import write
from .validation import normalize_trace_comments


def apply_author_correction(run_dir: Path, module: str, source: str, reason: str, actor: str = "Codex author review") -> dict:
    if Path(module).name != module or not module.endswith(".py") or not reason.strip():
        raise ValueError("A single Python module and explicit correction reason are required")
    target = run_dir / "application/traceability_app" / module
    before = target.read_bytes()
    source, annotations = normalize_trace_comments(source, module)
    ast.parse(source, filename=module)
    after = source.encode("utf-8")
    if before == after:
        return {"status": "UNCHANGED", "module": module}
    history = run_dir / "generation/author_repairs"
    number = len(list(history.glob(module.removesuffix(".py") + ".*.json"))) + 1
    stem = history / (module.removesuffix(".py") + f".{number:02d}")
    before_path, after_path = Path(str(stem) + ".before.py"), Path(str(stem) + ".after.py")
    before_path.parent.mkdir(parents=True, exist_ok=True)
    before_path.write_bytes(before)
    after_path.write_bytes(after)
    record = {"module": module, "origin": "Author code correction", "actor": actor, "reason": reason,
              "before_sha256": sha256(before).hexdigest(), "after_sha256": sha256(after).hexdigest(),
              "before_source_path": before_path.relative_to(run_dir).as_posix(),
              "after_source_path": after_path.relative_to(run_dir).as_posix(), "trace_annotation_changes": annotations}
    write(Path(str(stem) + ".json"), record)
    target.write_bytes(after)
    return record
