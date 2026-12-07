import json


def _record(**overrides):
    record = {
        "source_id": "src_1",
        "block_type": "paragraph",
        "parent_source_id": None,
        "document_order": 1,
        "normalized_text": "alpha",
        "table_path": None,
        "row_index": None,
        "grid_column_start": None,
        "vertical_merge_state": None,
    }
    record.update(overrides)
    return record


def test_selects_top_level_paragraphs_and_cells_without_container_duplicates(tmp_path) -> None:
    from traceability_crew.requirements.input_builder import load_semantic_records

    path = tmp_path / "source.jsonl"
    rows = [
        _record(source_id="src_p", normalized_text="paragraph", document_order=1),
        _record(source_id="src_run", block_type="run", parent_source_id="src_p", normalized_text="paragraph", document_order=2),
        _record(source_id="src_tbl", block_type="table", normalized_text="cell value", document_order=3),
        _record(source_id="src_cell", block_type="cell", parent_source_id="src_row", normalized_text="cell value", document_order=4, table_path="t1"),
        _record(source_id="src_projection", block_type="cell", parent_source_id="src_row2", normalized_text="cell value", document_order=5, table_path="t1", vertical_merge_state="continue"),
        _record(source_id="src_empty", normalized_text="", document_order=6),
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")

    selected = load_semantic_records(path)

    assert [item.source_id for item in selected] == ["src_p", "src_cell"]


def test_builds_ordered_batches_under_character_budget(tmp_path) -> None:
    from traceability_crew.requirements.input_builder import build_batches, load_semantic_records

    path = tmp_path / "source.jsonl"
    rows = [
        _record(source_id=f"src_{index}", normalized_text="x" * 20, document_order=index)
        for index in range(5)
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")

    batches = build_batches(load_semantic_records(path), character_budget=50)

    assert [item.source_id for batch in batches for item in batch.records] == [
        "src_0", "src_1", "src_2", "src_3", "src_4"
    ]
    assert len(batches) == 3
