"""Check the reviewed submission package without modifying it."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image


ROOT = Path(__file__).resolve().parents[1] / "submission" / "assignment3"


def read_jsonl(relative: str) -> list[dict]:
    return [json.loads(line) for line in (ROOT / relative).read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    manifest = json.loads((ROOT / "FILE_MANIFEST.json").read_text(encoding="utf-8"))["files"]
    listed = {entry["file"] for entry in manifest}
    actual = {path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*") if path.is_file()} - {"FILE_MANIFEST.json"}
    assert listed == actual, (sorted(listed - actual), sorted(actual - listed))
    for entry in manifest:
        path = ROOT / entry["file"]
        data = path.read_bytes()
        assert len(data) == entry["bytes"], path
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], path

    assert len(read_jsonl("requirements/agent_candidates.jsonl")) == 45
    assert len(read_jsonl("requirements/reviewed_requirements.jsonl")) == 33
    assert len(json.loads((ROOT / "models/classes_from_agent.json").read_text(encoding="utf-8"))["classes"]) == 16
    assert len(json.loads((ROOT / "models/classes_revised.json").read_text(encoding="utf-8"))["classes"]) == 17
    assert len(json.loads((ROOT / "models/tables.json").read_text(encoding="utf-8"))["tables"]) == 19
    assert len(json.loads((ROOT / "models/use_cases.json").read_text(encoding="utf-8"))["use_cases"]) == 8

    message = json.loads((ROOT / "communication/agent_handoff_message.json").read_text(encoding="utf-8"))
    handoff = read_jsonl("communication/agent_handoff_log.jsonl")
    message_hash = hashlib.sha256(json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    assert {event["message_sha256"] for event in handoff if "message_sha256" in event} == {message_hash}
    assert {event["event"] for event in handoff} >= {"message_sent", "message_received"}
    reviewed_handoff = read_jsonl("communication/reviewed_handoff_log.jsonl")
    assert {event["event"] for event in reviewed_handoff} == {"message_sent", "message_received"}
    assert len({event["message_sha256"] for event in reviewed_handoff}) == 1
    for message_file, log_file in (
        ("communication/revised_handoff_message.json", "communication/reviewed_handoff_log.jsonl"),
        ("communication/automated_handoff_message.json", "communication/automated_handoff_log.jsonl"),
    ):
        payload = json.loads((ROOT / message_file).read_text(encoding="utf-8"))
        digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        assert {event["message_sha256"] for event in read_jsonl(log_file) if "message_sha256" in event} == {digest}
        assert payload["supplemental_guidance"]["provenance"].startswith("User-reported instructor guidance")
    guidance_bytes = (ROOT / "communication/instructor_supplement_provenance.json").read_bytes()
    automated_message = json.loads((ROOT / "communication/automated_handoff_message.json").read_text(encoding="utf-8"))
    assert automated_message["supplemental_guidance_sha256"] == hashlib.sha256(guidance_bytes).hexdigest()
    native = json.loads((ROOT / "verification/papyrus_export_result.json").read_text(encoding="utf-8"))
    assert native["status"] == "PASS_PAPYRUS_NATIVE_EXPORT"
    revised_message = json.loads((ROOT / "communication/revised_handoff_message.json").read_text(encoding="utf-8"))
    revised_digest = hashlib.sha256(json.dumps(revised_message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    assert native["handoff_sha256"] == revised_digest
    for diagram, image in (("class", "diagrams/class.png"), ("use_case", "diagrams/use_case.png")):
        assert native["images"][diagram]["sha256"] == hashlib.sha256((ROOT / image).read_bytes()).hexdigest()
    for extension, digest in native["model_sha256"].items():
        assert digest == hashlib.sha256((ROOT / "papyrus" / f"Traceability.{extension}").read_bytes()).hexdigest()
    repeated = json.loads((ROOT / "verification/repeated_export.json").read_text(encoding="utf-8"))
    assert repeated["status"] == "PASS_INDEPENDENT_EXPORT_REPEAT"
    assert repeated["first_run_token"] != repeated["second_run_token"]
    assert repeated["image_sha256"] == {name: info["sha256"] for name, info in native["images"].items()}
    automated = json.loads((ROOT / "verification/automated_full_run.json").read_text(encoding="utf-8"))
    assert automated["status"] == "PASS_DOCX_TO_THREE_DIAGRAMS"
    assert [stage["status"] for stage in automated["stages"]] == ["PASS"] * 4
    automated_uses = json.loads((ROOT / "models/automated_use_cases.json").read_text(encoding="utf-8"))
    assert any(item["name"] == "Create Artifact" for item in automated_uses["use_cases"])
    automated_native = json.loads((ROOT / "verification/automated_papyrus_export_result.json").read_text(encoding="utf-8"))
    assert automated_native["status"] == "PASS_PAPYRUS_NATIVE_EXPORT"
    automated_digest = hashlib.sha256(json.dumps(automated_message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    assert automated_native["handoff_sha256"] == automated_digest
    for name, image in (("class", "verification/automated_run_class.png"), ("use_case", "verification/automated_run_use_case.png")):
        assert automated_native["images"][name]["sha256"] == hashlib.sha256((ROOT / image).read_bytes()).hexdigest()
    for extension, digest in automated_native["model_sha256"].items():
        assert digest == hashlib.sha256((ROOT / "verification/automated_papyrus" / f"Traceability.{extension}").read_bytes()).hexdigest()

    for path in ROOT.rglob("*.png"):
        with Image.open(path) as image:
            image.verify()
    for extension in ("*.svg", "*.uml", "*.notation", "*.di"):
        for path in ROOT.rglob(extension):
            ET.parse(path)
    for path in ROOT.rglob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))
    for path in ROOT.rglob("*.jsonl"):
        read_jsonl(path.relative_to(ROOT).as_posix())

    uml = ET.parse(ROOT / "papyrus/Traceability.uml").getroot()
    operations = [node for node in uml.iter() if node.tag.endswith("ownedOperation") and node.attrib.get("name") == "create"]
    assert len(operations) == 1
    parameters = [node.attrib.get("name") for node in operations[0] if node.tag.endswith("ownedParameter") and node.attrib.get("direction") != "return"]
    assert parameters == ["artifactId", "name", "versionId", "type"], parameters

    date_patterns = [re.compile(rb"20\d{2}-\d{2}-\d{2}"), re.compile(rb"20\d{2}_\d{2}_\d{2}"), re.compile(rb"(?<![0-9A-Za-z])20\d{6}(?![0-9A-Za-z])")]
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix().encode("utf-8")
        exact_handoff = path.relative_to(ROOT).as_posix() in {"communication/revised_handoff_message.json", "communication/automated_handoff_message.json", "communication/instructor_supplement_provenance.json", "papyrus/Traceability.uml", "verification/automated_papyrus/Traceability.uml", "verification/automated_use_case_corrections.json"}
        if not exact_handoff:
            assert not any(pattern.search(rel) for pattern in date_patterns), path
        if path.suffix != ".png" and not exact_handoff:
            data = path.read_bytes()
            assert not any(pattern.search(data) for pattern in date_patterns), path
    evaluation = (ROOT / "EVALUATION.md").read_text(encoding="utf-8")
    assert not re.search(r"Codex|AI[- ]?(?:generated|assisted|written)|machine[- ]?generated", evaluation, flags=re.I)
    assert "names to add" not in evaluation.lower()
    print(f"PASS: {len(actual) + 1} files; reviewed requirements 45/33; classes 16/17; tables 19; use cases 8; native PNG/model/handoff hashes verified")


if __name__ == "__main__":
    main()
