from docx import Document
from docx.oxml import OxmlElement


def test_reports_present_and_absent_special_ooxml_features(tmp_path) -> None:
    from traceability_crew.docx_audit.ooxml_inventory import inventory_ooxml

    path = tmp_path / "special.docx"
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "header text"
    doc.sections[0].footer.paragraphs[0].text = "footer text"
    paragraph = doc.add_paragraph("ordinary")
    for tag in ("w:ins", "w:del", "w:sdt", "w:txbxContent", "w:altChunk", "w:object"):
        paragraph._p.append(OxmlElement(tag))
    paragraph._p.append(OxmlElement("m:oMath"))
    doc.save(path)

    inventory = inventory_ooxml(path)
    assert inventory.features["tracked_insertions"].present is True
    assert inventory.features["tracked_deletions"].count == 1
    assert inventory.features["content_controls"].count == 1
    assert inventory.features["text_boxes"].count == 1
    assert inventory.features["alt_chunks"].count == 1
    assert inventory.features["embedded_objects"].count == 1
    assert inventory.features["equations"].count == 1
    assert inventory.features["comments"].present is False
    assert inventory.features["footnotes"].present is False
    assert inventory.package_parts
    assert inventory.relationships
    assert {item["kind"] for item in inventory.header_footer_inventory} == {
        "header",
        "footer",
    }
    assert {item["raw_text"] for item in inventory.header_footer_inventory} == {
        "header text",
        "footer text",
    }
