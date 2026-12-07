"""Complete, auditable Requirement Agent to Modeling Agent communication."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _read_json(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return payload


def send_complete_handoff(
    requirements_dir: str | Path,
    schema_dir: str | Path,
    communication_dir: str | Path,
    supplemental_guidance: str | Path | None = None,
) -> Path:
    """Transmit the agent outputs, with separately attributed guidance if supplied."""

    requirement_root = Path(requirements_dir).resolve()
    schema_root = Path(schema_dir).resolve()
    output = Path(communication_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)

    requirement_manifest = _read_json(requirement_root / "generation_manifest.json")
    schema_manifest = _read_json(schema_root / "schema_generation_manifest.json")
    if requirement_manifest["status"] != "PASS_LOCAL_REQUIREMENTS_GENERATION":
        raise ValueError("Requirements generation has not completed successfully")
    if schema_manifest["status"] != "PASS_CLASS_TABLE_GENERATION":
        raise ValueError("Class/table generation has not completed successfully")
    source_hash = requirement_manifest["source_sha256_before"]
    if source_hash != requirement_manifest["source_sha256_after"]:
        raise ValueError("Instructor DOCX changed during requirements generation")
    if source_hash != schema_manifest["source_sha256"]:
        raise ValueError("Requirement Agent outputs came from different source documents")

    requirements = [
        json.loads(line)
        for line in (requirement_root / "requirements.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    classes = _read_json(schema_root / "classes.json")
    tables = _read_json(schema_root / "tables.json")
    if len(requirements) != requirement_manifest["requirement_count"]:
        raise ValueError("Requirements file and manifest counts disagree")
    if len(classes["classes"]) != schema_manifest["class_count"]:
        raise ValueError("Classes file and manifest counts disagree")
    if len(tables["tables"]) != schema_manifest["table_count"]:
        raise ValueError("Tables file and manifest counts disagree")

    message = {
        "schema_version": "assignment3.agent_handoff.v1",
        "sender": "Requirement AI Agent",
        "recipient": "Modeling AI Agent",
        "source_docx": requirement_manifest["source_docx"],
        "source_sha256": source_hash,
        "requirements": requirements,
        "classes": classes["classes"],
        "class_relationships": classes["relationships"],
        "tables": tables["tables"],
    }
    if supplemental_guidance is not None:
        guidance_path = Path(supplemental_guidance).resolve()
        guidance = _read_json(guidance_path)
        if not str(guidance.get("provenance", "")).startswith("User-reported instructor guidance") or not any(
            "create()" in statement for statement in guidance.get("statements", [])
        ):
            raise ValueError("Unknown supplemental guidance record")
        if not {"Artifact", "ArtifactType"} <= {item["name"] for item in message["classes"]}:
            raise ValueError("Artifact creation guidance requires Artifact and ArtifactType")
        if not any(item["name"] == "ArtifactFactory" for item in message["classes"]):
            message["classes"].append({
                "name": "ArtifactFactory", "kind": "class", "abstract": False,
                "extends": None, "attributes": [], "operations": [{
                    "name": "create",
                    "parameters": "artifactId:String, name:String, versionId:String, type:ArtifactType",
                    "return_type": "Artifact",
                    "guidance_reference": guidance["id"],
                    "design_note": "Creates a concrete Artifact subtype and its initial Version.",
                }],
                "literals": [], "source_references": [guidance["id"]],
                "provenance": "Supplemental design derived from user-reported instructor guidance; absent from source DOCX.",
            })
        message["supplemental_guidance"] = guidance
        message["supplemental_guidance_sha256"] = sha256(guidance_path.read_bytes()).hexdigest()
        message["schema_version"] = "assignment3.agent_handoff_with_guidance.v1"
    message_bytes = _canonical_bytes(message)
    digest = sha256(message_bytes).hexdigest()
    message_path = output / "requirement_to_modeling_message.json"
    message_path.write_bytes(message_bytes + b"\n")
    event = {
        "event": "message_sent",
        "at_utc": _utc_now(),
        "sender": message["sender"],
        "recipient": message["recipient"],
        "message_path": str(message_path),
        "message_sha256": digest,
        "bytes": len(message_bytes),
        "requirement_count": len(requirements),
        "class_count": len(message["classes"]),
        "table_count": len(tables["tables"]),
    }
    with (output / "communication.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    return message_path


def receive_complete_handoff(message_path: str | Path) -> dict:
    """Verify the entire message before exposing it to the Modeling Agent."""

    path = Path(message_path).resolve()
    message = _read_json(path)
    if message.get("recipient") != "Modeling AI Agent":
        raise ValueError("Message has the wrong recipient")
    required = ("requirements", "classes", "class_relationships", "tables")
    if any(not isinstance(message.get(key), list) or not message[key] for key in required):
        raise ValueError("Handoff is missing a complete required output section")
    event = {
        "event": "message_received",
        "at_utc": _utc_now(),
        "sender": message["sender"],
        "recipient": message["recipient"],
        "message_path": str(path),
        "message_sha256": sha256(_canonical_bytes(message)).hexdigest(),
        "requirement_count": len(message["requirements"]),
        "class_count": len(message["classes"]),
        "table_count": len(message["tables"]),
    }
    with (path.parent / "communication.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    return message
