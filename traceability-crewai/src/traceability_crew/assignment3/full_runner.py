"""Run DOCX audit, local agents, and native Papyrus/ERD exports unattended."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_docx", type=Path)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--guidance", type=Path, required=True)
    parser.add_argument("--papyrus", type=Path, required=True)
    parser.add_argument("--java", type=Path, required=True)
    parser.add_argument("--plantuml", type=Path, required=True)
    parser.add_argument("--resume", action="store_true", help="Continue a failed run from its last completed stage")
    parser.add_argument("--rerun-modeling", action="store_true", help="Archive prior modeling artifacts and regenerate diagrams from the saved handoff")
    args = parser.parse_args()
    source = args.source_docx.resolve()
    root = args.run_dir.resolve()
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise FileExistsError(f"Run directory must be empty: {root}")
    root.mkdir(parents=True, exist_ok=True)
    source_hash = sha256(source.read_bytes()).hexdigest()
    guidance_hash = sha256(args.guidance.resolve().read_bytes()).hexdigest()
    manifest = {
        "status": "RUNNING", "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_docx": str(source), "source_sha256": source_hash,
        "supplemental_guidance": str(args.guidance.resolve()),
        "supplemental_guidance_sha256": guidance_hash,
        "stages": [],
    }
    manifest_path = root / "full_run_manifest.json"
    if args.resume:
        if not manifest_path.is_file():
            raise FileNotFoundError(f"No run manifest to resume: {manifest_path}")
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if previous["source_sha256"] != source_hash or previous["supplemental_guidance_sha256"] != guidance_hash:
            raise ValueError("DOCX or guidance differs from the interrupted run")
        manifest = previous
        manifest["status"] = "RUNNING"
        manifest.pop("error", None)

    def save() -> None:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.rerun_modeling:
        if not args.resume:
            raise ValueError("--rerun-modeling requires --resume")
        current = root / "modeling"
        backup = root / "modeling_before_guidance_revision"
        if not current.resolve().is_relative_to(root) or not backup.resolve().is_relative_to(root):
            raise ValueError("Modeling paths escaped the run directory")
        if backup.exists():
            raise FileExistsError(f"Modeling backup already exists: {backup}")
        if current.exists():
            current.rename(backup)
            current.mkdir()
            raw = backup / "raw_use_case_agent.txt"
            if raw.is_file():
                shutil.copy2(raw, current / raw.name)
        tool_log = root / "modeling_tool_calls.jsonl"
        if tool_log.is_file():
            tool_log.rename(root / "modeling_tool_calls_before_guidance_revision.jsonl")
        for entry in manifest["stages"]:
            if entry["name"] == "modeling":
                entry["status"] = "RERUN_REQUESTED"
        save()

    def stage(name: str, module: str, arguments: list[str]) -> None:
        prior = next((entry for entry in manifest["stages"] if entry["name"] == name), None)
        if prior is not None and prior["status"] == "PASS":
            return
        if prior is not None:
            manifest["stages"].remove(prior)
        command = [sys.executable, "-B", "-m", module, *arguments]
        entry = {"name": name, "command": command, "status": "RUNNING"}
        manifest["stages"].append(entry)
        save()
        log_path = root / f"{name}.log"
        with log_path.open("w", encoding="utf-8") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
        entry["exit_code"] = result.returncode
        entry["status"] = "PASS" if result.returncode == 0 else "FAIL"
        entry["log"] = str(log_path)
        save()
        if result.returncode:
            raise RuntimeError(f"{name} failed with exit code {result.returncode}; see {log_path}")

    try:
        stage("docx_audit", "traceability_crew.docx_audit.runner", [str(source), str(root / "docx_audit"), "--run-tests"])
        stage("requirements", "traceability_crew.requirements.runner", [
            str(source), str(root / "docx_audit" / "source_block_manifest.jsonl"),
            str(root / "requirements"), "--character-budget", "4000",
        ])
        stage("schema", "traceability_crew.assignment3.schema_runner", [str(source), str(root / "schema")])
        stage("modeling", "traceability_crew.assignment3.modeling_runner", [
            str(root), "--java", str(args.java.resolve()), "--plantuml", str(args.plantuml.resolve()),
            "--papyrus", str(args.papyrus.resolve()), "--guidance", str(args.guidance.resolve()),
        ])
        if sha256(source.read_bytes()).hexdigest() != source_hash:
            raise RuntimeError("Instructor DOCX changed during the run")
        manifest["status"] = "PASS_DOCX_TO_THREE_DIAGRAMS"
    except Exception as error:
        manifest["status"] = "FAIL"
        manifest["error"] = str(error)
        save()
        raise
    save()
    print(manifest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
