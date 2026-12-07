from docx import Document


def test_extracts_top_level_paragraphs_and_tables_in_original_order(tmp_path) -> None:
    from traceability_crew.docx_audit.extractor import extract_document

    path = tmp_path / "ordered.docx"
    doc = Document()
    doc.add_paragraph("before")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "middle"
    doc.add_paragraph("after")
    doc.save(path)

    result = extract_document(path)
    top = [r for r in result.source_blocks if r.parent_source_id is None]
    assert [(r.block_type, r.raw_text) for r in top] == [
        ("paragraph", "before"),
        ("table", "middle"),
        ("paragraph", "after"),
    ]


def test_discovers_nested_tables_and_records_table_path(tmp_path) -> None:
    from traceability_crew.docx_audit.extractor import extract_document

    path = tmp_path / "nested.docx"
    doc = Document()
    outer = doc.add_table(rows=1, cols=1)
    outer.cell(0, 0).add_table(rows=1, cols=1).cell(0, 0).text = "nested"
    doc.save(path)

    result = extract_document(path)
    tables = [r for r in result.source_blocks if r.block_type == "table"]
    assert len(tables) == 2
    assert tables[0].nesting_depth == 0
    assert tables[1].nesting_depth == 1
    assert tables[1].parent_source_id is not None
    assert tables[1].table_path.startswith(tables[0].table_path + "/")


def test_horizontal_merge_has_one_canonical_cell_with_display_coverage(tmp_path) -> None:
    from traceability_crew.docx_audit.extractor import extract_document

    path = tmp_path / "horizontal.docx"
    doc = Document()
    table = doc.add_table(rows=1, cols=3)
    table.cell(0, 0).text = "merged"
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 2).text = "tail"
    doc.save(path)

    result = extract_document(path)
    cells = [r for r in result.source_blocks if r.block_type == "cell"]
    assert len(cells) == 2
    assert (cells[0].grid_column_start, cells[0].grid_column_end) == (0, 1)
    assert cells[0].horizontal_span == 2
    assert cells[0].merge_anchor == cells[0].source_id


def test_vertical_merge_continue_points_to_anchor_without_repeating_fact(tmp_path) -> None:
    from traceability_crew.docx_audit.extractor import extract_document

    path = tmp_path / "vertical.docx"
    doc = Document()
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "vertical"
    table.cell(0, 0).merge(table.cell(1, 0))
    doc.save(path)

    result = extract_document(path)
    cells = [r for r in result.source_blocks if r.block_type == "cell"]
    assert [r.vertical_merge_state for r in cells] == ["restart", "continue"]
    assert cells[1].merge_anchor == cells[0].source_id
    assert cells[1].raw_text == ""
    assert cells[1].extraction_notes == ["vertical_merge_projection_not_independent_fact"]


def test_source_ids_locators_and_text_are_deterministic_and_lossless(tmp_path) -> None:
    from traceability_crew.docx_audit.extractor import extract_document

    path = tmp_path / "stable.docx"
    doc = Document()
    doc.add_heading("Scope", level=1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("  alpha\t")
    paragraph.add_run("beta  ")
    doc.save(path)

    first = extract_document(path)
    second = extract_document(path)
    assert [r.source_id for r in first.source_blocks] == [
        r.source_id for r in second.source_blocks
    ]
    assert [r.xml_path_or_equivalent_locator for r in first.source_blocks] == [
        r.xml_path_or_equivalent_locator for r in second.source_blocks
    ]
    paragraph_record = next(r for r in first.source_blocks if "alpha" in r.raw_text)
    assert paragraph_record.raw_text == "  alpha\tbeta  "
    assert paragraph_record.normalized_text == "alpha beta"
    assert paragraph_record.heading_path == ["Scope"]
    assert first.structure["style_usage"]["Heading 1"] == 1
    assert first.structure["heading_usage"]["Heading 1"] == 1


def test_records_caption_style_usage(tmp_path) -> None:
    from traceability_crew.docx_audit.extractor import extract_document

    path = tmp_path / "caption.docx"
    doc = Document()
    doc.add_paragraph("Figure 1 Sample", style="Caption")
    doc.save(path)

    result = extract_document(path)
    assert result.structure["caption_paragraphs"] == 1
    assert result.structure["style_usage"]["Caption"] == 1
