"""Read-only OOXML package and special-feature inventory."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import posixpath
import xml.etree.ElementTree as ET

from traceability_crew.docx_audit.models import (
    FeatureOccurrence,
    OOXMLInventory,
    PackagePart,
    RelationshipInfo,
)


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}

FEATURES = {
    "sections": [".//w:sectPr"],
    "hyperlinks": [".//w:hyperlink"],
    "drawings": [".//w:drawing", ".//w:pict"],
    "content_controls": [".//w:sdt"],
    "tracked_insertions": [".//w:ins"],
    "tracked_deletions": [".//w:del"],
    "text_boxes": [".//w:txbxContent"],
    "alt_chunks": [".//w:altChunk"],
    "embedded_objects": [".//w:object"],
    "equations": [".//m:oMath"],
}

LIMITATIONS = {
    "content_controls": "Inventoried structurally; content-control semantics are not interpreted.",
    "tracked_insertions": "Revision markup is inventoried and is not accepted or rejected.",
    "tracked_deletions": "Revision markup is inventoried and is not accepted or rejected.",
    "text_boxes": "Text-box presence and XML location are recorded; layout is renderer-dependent.",
    "alt_chunks": "External or alternative-format content is not expanded.",
    "embedded_objects": "Embedded object payloads are not executed or interpreted.",
    "equations": "Equation XML is inventoried; mathematical meaning is not interpreted.",
    "comments": "Comments are inventoried from the package; anchoring semantics are not resolved.",
    "footnotes": "Footnotes are inventoried; note-to-body semantic linkage is not inferred.",
    "endnotes": "Endnotes are inventoried; note-to-body semantic linkage is not inferred.",
}


def _source_part_for_rels(name: str) -> str:
    if name == "_rels/.rels":
        return "/"
    directory, filename = posixpath.split(name)
    parent = posixpath.dirname(directory)
    return posixpath.join(parent, filename.removesuffix(".rels"))


def inventory_ooxml(path: str | Path) -> OOXMLInventory:
    package_parts: list[PackagePart] = []
    relationships: list[RelationshipInfo] = []
    locations: dict[str, list[str]] = {name: [] for name in FEATURES}
    drawing_metadata: list[dict[str, str]] = []
    comments: list[str] = []
    footnotes: list[str] = []
    endnotes: list[str] = []
    header_footer_inventory: list[dict[str, object]] = []

    with ZipFile(Path(path), "r") as archive:
        names = sorted(archive.namelist())
        for name in names:
            data = archive.read(name)
            package_parts.append(
                PackagePart(name=name, size=len(data), sha256=sha256(data).hexdigest())
            )
            if name.endswith(".rels"):
                try:
                    root = ET.fromstring(data)
                except ET.ParseError:
                    continue
                for rel in root.findall("pr:Relationship", NS):
                    relationships.append(
                        RelationshipInfo(
                            source_part=_source_part_for_rels(name),
                            relationship_id=rel.get("Id", ""),
                            relationship_type=rel.get("Type", ""),
                            target=rel.get("Target", ""),
                            target_mode=rel.get("TargetMode"),
                        )
                    )
                continue
            if not name.endswith(".xml"):
                continue
            try:
                root = ET.fromstring(data)
            except ET.ParseError:
                continue
            if (name.startswith("word/header") or name.startswith("word/footer")) and name.endswith(".xml"):
                raw_text = "".join((item.text or "") for item in root.findall(".//w:t", NS))
                header_footer_inventory.append(
                    {
                        "part": name,
                        "kind": "header" if name.startswith("word/header") else "footer",
                        "paragraphs": len(root.findall(".//w:p", NS)),
                        "tables": len(root.findall(".//w:tbl", NS)),
                        "raw_text": raw_text,
                    }
                )
            for feature, expressions in FEATURES.items():
                ordinal = 0
                for expression in expressions:
                    for _ in root.findall(expression, NS):
                        ordinal += 1
                        locations[feature].append(f"{name}::{feature}[{ordinal}]")
            for tag in (".//wp:docPr", ".//pic:cNvPr"):
                for item in root.findall(tag, NS):
                    metadata = {
                        key: item.get(key, "")
                        for key in ("name", "title", "descr")
                        if item.get(key)
                    }
                    if metadata:
                        metadata["part"] = name
                        drawing_metadata.append(metadata)
            if name == "word/comments.xml":
                comments = [f"{name}::comment[{i}]" for i, _ in enumerate(root.findall(".//w:comment", NS), 1)]
            elif name == "word/footnotes.xml":
                footnotes = [f"{name}::footnote[{i}]" for i, _ in enumerate(root.findall(".//w:footnote", NS), 1)]
            elif name == "word/endnotes.xml":
                endnotes = [f"{name}::endnote[{i}]" for i, _ in enumerate(root.findall(".//w:endnote", NS), 1)]

    locations["comments"] = comments
    locations["footnotes"] = footnotes
    locations["endnotes"] = endnotes
    locations["headers"] = [part.name for part in package_parts if part.name.startswith("word/header") and part.name.endswith(".xml")]
    locations["footers"] = [part.name for part in package_parts if part.name.startswith("word/footer") and part.name.endswith(".xml")]
    locations["images"] = [part.name for part in package_parts if part.name.startswith("word/media/")]

    features: dict[str, FeatureOccurrence] = {}
    for name, found in sorted(locations.items()):
        limitations = [LIMITATIONS[name]] if found and name in LIMITATIONS else []
        features[name] = FeatureOccurrence(
            present=bool(found), count=len(found), locations=found, limitations=limitations
        )
    return OOXMLInventory(
        package_parts=package_parts,
        relationships=relationships,
        features=features,
        drawing_metadata=drawing_metadata,
        header_footer_inventory=header_footer_inventory,
    )
