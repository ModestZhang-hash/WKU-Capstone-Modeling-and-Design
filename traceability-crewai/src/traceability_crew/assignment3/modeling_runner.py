"""Run the complete Assignment 3 modeling stage from the agent handoff."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from traceability_crew.assignment3.handoff import (
    receive_complete_handoff,
    send_complete_handoff,
)
from traceability_crew.assignment3.use_case_agent import run_use_case_generation
from traceability_crew.assignment3.papyrus_project import create_papyrus_project
from traceability_crew.assignment3.papyrus_export import export_papyrus_images
from traceability_crew.assignment3.erd import render_erd
from traceability_crew.assignment3.uml_previews import render_uml_previews


def _event(path: Path, event: str, **fields: object) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": event, "at_utc": datetime.now(timezone.utc).isoformat(), **fields}, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--java", type=Path, required=True)
    parser.add_argument("--plantuml", type=Path, required=True)
    parser.add_argument("--papyrus", type=Path, required=True)
    parser.add_argument("--guidance", type=Path)
    args = parser.parse_args()
    root = args.run_dir.resolve()
    communication = root / "communication"
    message_path = send_complete_handoff(root / "requirements", root / "schema", communication, args.guidance)
    message = receive_complete_handoff(message_path)
    message_hash = sha256(json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    log = root / "modeling_tool_calls.jsonl"
    model_dir = root / "modeling"
    use_cases = run_use_case_generation(message, model_dir)
    _event(log, "agent_output", agent="Modeling AI Agent", artifact=str(model_dir / "use_cases.json"), use_case_count=len(use_cases.use_cases))
    papyrus_dir = model_dir / "papyrus_project"
    _event(log, "tool_invocation", agent="Modeling AI Agent", tool="Papyrus project writer", input_sections=["classes", "class_relationships", "use_cases"], output_dir=str(papyrus_dir))
    create_papyrus_project(message["classes"], message["class_relationships"], use_cases.model_dump(), papyrus_dir)
    _event(log, "tool_result", tool="Papyrus project writer", files=[str(papyrus_dir / f"Traceability.{ext}") for ext in ("uml", "notation", "di")])
    native_dir = model_dir / "papyrus_exports"
    _event(log, "tool_invocation", agent="Modeling AI Agent", tool="Papyrus Desktop 7.1 native export", input_message_sha256=message_hash, project_dir=str(papyrus_dir), output_dir=str(native_dir))
    try:
        native_result = export_papyrus_images(papyrus_dir, native_dir, args.papyrus, handoff_sha256=message_hash)
    except Exception as error:
        _event(log, "tool_failure", tool="Papyrus Desktop 7.1 native export", error=str(error))
        raise
    _event(log, "tool_result", tool="Papyrus Desktop 7.1 native export", result=native_result)
    preview_dir = model_dir / "uml_previews"
    _event(log, "tool_invocation", agent="Modeling AI Agent", tool="PlantUML SVG preview", input_sections=["classes", "class_relationships", "use_cases"], output_dir=str(preview_dir))
    class_image, use_case_image = render_uml_previews(message["classes"], message["class_relationships"], use_cases.model_dump(), preview_dir, java_path=args.java, plantuml_jar=args.plantuml)
    _event(log, "tool_result", tool="PlantUML SVG preview", images=[str(class_image), str(use_case_image)])
    erd_dir = model_dir / "erd"
    _event(log, "tool_invocation", agent="Modeling AI Agent", tool="PlantUML Information Engineering ERD", input_sections=["tables"], output_dir=str(erd_dir))
    erd_source, erd_image = render_erd(message["tables"], erd_dir, java_path=args.java, plantuml_jar=args.plantuml)
    erd_png = erd_source.with_suffix(".png")
    render = subprocess.run([str(args.java), "-jar", str(args.plantuml), "-tpng", str(erd_source)], capture_output=True, text=True, timeout=180)
    if render.returncode or not erd_png.is_file() or erd_png.stat().st_size == 0:
        raise RuntimeError(f"ERD PNG render failed: {render.stderr}")
    _event(log, "tool_result", tool="PlantUML Information Engineering ERD", source=str(erd_source), images=[str(erd_image), str(erd_png)])
    print(f"use_cases={len(use_cases.use_cases)} papyrus={native_dir} erd={erd_png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
