import json
from pathlib import Path

from docx import Document


def _source_record(source_id: str, text: str, order: int) -> dict:
    return {
        "source_id": source_id,
        "block_type": "paragraph",
        "parent_source_id": None,
        "document_order": order,
        "normalized_text": text,
        "table_path": None,
        "row_index": None,
        "grid_column_start": None,
        "vertical_merge_state": None,
    }


def test_pipeline_generates_outputs_and_keeps_unverified_drafts(tmp_path) -> None:
    from traceability_crew.requirements.pipeline import run_generation

    source_docx = tmp_path / "source.docx"
    Document().save(source_docx)
    source_manifest = tmp_path / "source.jsonl"
    source_manifest.write_text(
        "\n".join(
            json.dumps(item)
            for item in [
                _source_record("src_a", "class Artifact", 1),
                _source_record("src_b", "class TraceabilityLink", 2),
            ]
        ),
        encoding="utf-8",
    )
    calls = []

    def generator(batch):
        calls.append(batch.batch_id)
        return json.dumps(
            {
                "requirements": [
                    {"requirement_text": "The system shall store artifacts.", "source_references": ["src_a"]},
                    {"requirement_text": "The system shall store artifacts.", "source_references": ["src_a"]},
                    {"requirement_text": "The system shall validate links.", "source_references": ["missing"]},
                    {"requirement_text": "The system shall expose a dashboard."},
                ]
            }
        )

    result = run_generation(
        source_docx=source_docx,
        source_manifest=source_manifest,
        output_dir=tmp_path / "out",
        generate_batch=generator,
        character_budget=1000,
    )

    assert calls == ["batch_001"]
    assert result.requirement_count == 3
    assert result.review_count == 2
    assert result.source_hash_before == result.source_hash_after
    assert (tmp_path / "out" / "requirements.jsonl").is_file()
    assert (tmp_path / "out" / "requirements.md").is_file()
    assert (tmp_path / "out" / "requirements_review_queue.json").is_file()
    assert (tmp_path / "out" / "generation_manifest.json").is_file()
    assert (tmp_path / "out" / "FINAL_VERIFICATION.json").is_file()
    assert (tmp_path / "out" / "raw_agent_outputs" / "batch_001.txt").is_file()


def test_pipeline_resumes_completed_batches_without_regeneration(tmp_path) -> None:
    from traceability_crew.requirements.pipeline import run_generation

    source_docx = tmp_path / "source.docx"
    Document().save(source_docx)
    source_manifest = tmp_path / "source.jsonl"
    source_manifest.write_text(
        json.dumps(_source_record("src_a", "class Artifact", 1)), encoding="utf-8"
    )
    output = tmp_path / "out"

    run_generation(
        source_docx=source_docx,
        source_manifest=source_manifest,
        output_dir=output,
        generate_batch=lambda batch: '["The system shall store artifacts."]',
    )

    def should_not_run(batch):
        raise AssertionError("completed batch was regenerated")

    resumed = run_generation(
        source_docx=source_docx,
        source_manifest=source_manifest,
        output_dir=output,
        generate_batch=should_not_run,
    )

    assert resumed.requirement_count == 1


def test_pipeline_reparses_legacy_checkpoint_from_saved_raw_output(tmp_path) -> None:
    from traceability_crew.requirements.pipeline import run_generation

    source_docx = tmp_path / "source.docx"
    Document().save(source_docx)
    source_manifest = tmp_path / "source.jsonl"
    source_manifest.write_text(
        json.dumps(_source_record("src_a", "class Artifact", 1)), encoding="utf-8"
    )
    output = tmp_path / "out"
    run_generation(
        source_docx=source_docx,
        source_manifest=source_manifest,
        output_dir=output,
        generate_batch=lambda batch: '["The system shall store artifacts."]',
    )
    checkpoint_path = output / "batch_results" / "batch_001.json"
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    checkpoint.pop("parser_version", None)
    checkpoint["requirements"][0]["requirement_text"] = '"requirement_text": "broken prefix"'
    checkpoint_path.write_text(json.dumps(checkpoint), encoding="utf-8")

    resumed = run_generation(
        source_docx=source_docx,
        source_manifest=source_manifest,
        output_dir=output,
        generate_batch=lambda batch: (_ for _ in ()).throw(AssertionError("must use raw")),
    )

    requirement = json.loads((output / "requirements.jsonl").read_text(encoding="utf-8"))
    assert resumed.requirement_count == 1
    assert requirement["requirement_text"] == "The system shall store artifacts."
