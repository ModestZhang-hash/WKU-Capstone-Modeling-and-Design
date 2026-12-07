"""Verify the complete handoff and generated modeling files without changing them."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET


XMI_ID = "{http://www.omg.org/XMI}id"


def verify(root: Path) -> dict:
    root = root.resolve()
    source_path = Path(json.loads((root / "requirements" / "generation_manifest.json").read_text(encoding="utf-8"))["source_docx"])
    source_hash = sha256(source_path.read_bytes()).hexdigest()
    message_bytes = (root / "communication" / "requirement_to_modeling_message.json").read_bytes()
    message = json.loads(message_bytes)
    if message["source_sha256"] != source_hash:
        raise ValueError("Instructor source changed after handoff")
    digest = sha256(json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    events = [json.loads(line) for line in (root / "communication" / "communication.jsonl").read_text(encoding="utf-8").splitlines()]
    if not events or len(events) % 2 or [event["event"] for event in events] != ["message_sent", "message_received"] * (len(events) // 2):
        raise ValueError("Agent communication events must form send/receive pairs")
    if any(event["message_sha256"] != digest for event in events):
        raise ValueError("Agent handoff digest differs between sender and receiver")

    model_dir = root / "modeling"
    papyrus_dir = model_dir / "papyrus_project"
    notation_text = (papyrus_dir / "Traceability.notation").read_text(encoding="utf-8")
    if 'xmlns:uml="http://www.eclipse.org/uml2/5.0.0/UML"' not in notation_text:
        raise ValueError("Papyrus notation is missing the UML namespace used in xmi:type values")
    uml, notation, di = [ET.parse(papyrus_dir / f"Traceability.{ext}").getroot() for ext in ("uml", "notation", "di")]
    all_ids = [element.attrib[XMI_ID] for root_element in (uml, notation, di) for element in root_element.iter() if XMI_ID in element.attrib]
    duplicates = [key for key, count in Counter(all_ids).items() if count > 1]
    if duplicates:
        raise ValueError(f"Duplicate XMI IDs: {duplicates[:5]}")
    semantic_ids = {element.attrib[XMI_ID] for element in uml.iter() if XMI_ID in element.attrib}
    notation_ids = {element.attrib[XMI_ID] for element in notation.iter() if XMI_ID in element.attrib}
    for element in notation.iter():
        href = element.attrib.get("href", "")
        if href.startswith("Traceability.uml#") and href.split("#", 1)[1] not in semantic_ids:
            raise ValueError(f"Unresolved UML reference: {href}")
        if element.tag == "edges":
            if element.get("source") not in notation_ids or element.get("target") not in notation_ids:
                raise ValueError("Diagram edge has missing shape")
    for element in di.iter():
        href = element.attrib.get("href", "")
        if href.startswith("Traceability.notation#") and href.split("#", 1)[1] not in notation_ids:
            raise ValueError(f"Unresolved Papyrus page reference: {href}")
    diagrams = [element for element in notation if element.tag.endswith("Diagram")]
    diagram_types = {element.attrib.get("type") for element in diagrams}
    if diagram_types != {"PapyrusUMLClassDiagram", "UseCase"}:
        raise ValueError(f"Wrong Papyrus diagram types: {diagram_types}")
    if not di.tag.endswith("SashWindowsMngr"):
        raise ValueError("Papyrus page manager is not a SashWindowsMngr")

    images = {
        "class": model_dir / "uml_previews" / "traceability_class.svg",
        "use_case": model_dir / "uml_previews" / "traceability_use_case.svg",
        "erd": model_dir / "erd" / "traceability_erd.svg",
    }
    for name, path in images.items():
        svg = ET.parse(path).getroot()
        if not svg.tag.endswith("svg") or path.stat().st_size < 1000:
            raise ValueError(f"Missing or invalid {name} SVG")
    papyrus_exports = {
        "class": model_dir / "papyrus_exports" / "class_diagram_papyrus.png",
        "use_case": model_dir / "papyrus_exports" / "use_case_diagram_papyrus.png",
    }
    papyrus_image_sizes = {}
    for name, path in papyrus_exports.items():
        with path.open("rb") as stream:
            header = stream.read(24)
        if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise ValueError(f"Missing or invalid Papyrus {name} PNG")
        width, height = struct.unpack(">II", header[16:24])
        if width < 300 or height < 300 or path.stat().st_size < 5000:
            raise ValueError(f"Papyrus {name} PNG is unexpectedly small")
        papyrus_image_sizes[name] = [width, height]
    return {
        "status": "PASS_STRUCTURAL_AND_THREE_DIAGRAM_OUTPUT_VERIFICATION",
        "message_sha256": digest,
        "requirement_count": len(message["requirements"]),
        "class_count": len(message["classes"]),
        "table_count": len(message["tables"]),
        "use_case_count": len(json.loads((model_dir / "use_cases.json").read_text(encoding="utf-8"))["use_cases"]),
        "papyrus_diagram_types": sorted(diagram_types),
        "svg_files": {name: str(path) for name, path in images.items()},
        "papyrus_png_files": {name: str(path) for name, path in papyrus_exports.items()},
        "papyrus_image_sizes": papyrus_image_sizes,
        "caveat": "Papyrus GUI import and export were observed during this run; this structural verifier checks the exported PNG headers and dimensions, not their visual semantics or human approval.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.run_dir), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
