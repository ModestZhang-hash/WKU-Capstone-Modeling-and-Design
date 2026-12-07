"""Resumable local requirements generation and lightweight consolidation."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Callable

from traceability_crew.docx_audit.extractor import file_sha256
from traceability_crew.requirements.input_builder import InputBatch, build_batches, load_semantic_records
from traceability_crew.requirements.models import GeneratedRequirement, GenerationResult, RequirementDraft
from traceability_crew.requirements.parser import parse_agent_output


BatchGenerator = Callable[[InputBatch], str]
PARSER_VERSION = "2"


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _load_checkpoint(path: Path) -> list[RequirementDraft]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [RequirementDraft.model_validate(item) for item in payload.get("requirements", [])]


def _consolidate(
    drafts: list[RequirementDraft],
    valid_source_ids: set[str],
) -> tuple[list[GeneratedRequirement], list[dict[str, object]]]:
    unique: list[RequirementDraft] = []
    by_text: dict[str, RequirementDraft] = {}
    for draft in drafts:
        key = " ".join(draft.requirement_text.lower().split()).rstrip(".")
        if key in by_text:
            existing = by_text[key]
            existing.source_references = list(
                dict.fromkeys(existing.source_references + draft.source_references)
            )
            continue
        by_text[key] = draft
        unique.append(draft)

    requirements: list[GeneratedRequirement] = []
    review_queue: list[dict[str, object]] = []
    for index, draft in enumerate(unique, 1):
        flags: list[str] = []
        if not draft.source_references:
            flags.append("missing_source_reference")
        invalid = [source for source in draft.source_references if source not in valid_source_ids]
        if invalid:
            flags.append("unverified_source_reference")
        requirement = GeneratedRequirement(
            requirement_id=f"REQ-{index:03d}",
            review_flags=flags,
            **draft.model_dump(),
        )
        requirements.append(requirement)
        if flags:
            review_queue.append(
                {
                    "requirement_id": requirement.requirement_id,
                    "requirement_text": requirement.requirement_text,
                    "review_flags": flags,
                    "unverified_source_references": invalid,
                }
            )
    return requirements, review_queue


def run_generation(
    *,
    source_docx: str | Path,
    source_manifest: str | Path,
    output_dir: str | Path,
    generate_batch: BatchGenerator,
    character_budget: int = 4000,
    max_batches: int | None = None,
    max_attempts: int = 2,
) -> GenerationResult:
    source_docx = Path(source_docx).resolve()
    source_manifest = Path(source_manifest).resolve()
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    raw_dir = output / "raw_agent_outputs"
    checkpoint_dir = output / "batch_results"
    raw_dir.mkdir(exist_ok=True)
    checkpoint_dir.mkdir(exist_ok=True)

    source_hash_before = file_sha256(source_docx)
    records = load_semantic_records(source_manifest)
    batches = build_batches(records, character_budget=character_budget)
    target_batches = batches if max_batches is None else batches[:max_batches]
    all_drafts: list[RequirementDraft] = []
    failures: list[dict[str, object]] = []
    completed_ids: list[str] = []

    for batch in target_batches:
        checkpoint = checkpoint_dir / f"{batch.batch_id}.json"
        raw_path = raw_dir / f"{batch.batch_id}.txt"
        if checkpoint.is_file():
            checkpoint_payload = json.loads(checkpoint.read_text(encoding="utf-8"))
            if checkpoint_payload.get("parser_version") == PARSER_VERSION:
                drafts = _load_checkpoint(checkpoint)
            elif raw_path.is_file():
                drafts = parse_agent_output(raw_path.read_text(encoding="utf-8"))
                if drafts:
                    _write_json(
                        checkpoint,
                        {
                            "parser_version": PARSER_VERSION,
                            "batch_id": batch.batch_id,
                            "source_ids": [item.source_id for item in batch.records],
                            "requirements": [item.model_dump(mode="json") for item in drafts],
                        },
                    )
            else:
                drafts = []
            if drafts:
                all_drafts.extend(drafts)
                completed_ids.append(batch.batch_id)
                continue
        last_error: Exception | None = None
        drafts: list[RequirementDraft] = []
        for attempt in range(1, max_attempts + 1):
            try:
                raw = generate_batch(batch)
                raw_path.write_text(raw, encoding="utf-8")
                drafts = parse_agent_output(raw)
                if not drafts:
                    raise ValueError("Agent response contained no parseable requirements")
                _write_json(
                    checkpoint,
                    {
                        "parser_version": PARSER_VERSION,
                        "batch_id": batch.batch_id,
                        "source_ids": [item.source_id for item in batch.records],
                        "requirements": [item.model_dump(mode="json") for item in drafts],
                    },
                )
                break
            except Exception as exc:  # keep a resumable diagnostic rather than losing the run
                last_error = exc
                (raw_dir / f"{batch.batch_id}_attempt_{attempt}_error.txt").write_text(
                    f"{type(exc).__name__}: {exc}\n", encoding="utf-8"
                )
        if drafts:
            all_drafts.extend(drafts)
            completed_ids.append(batch.batch_id)
        else:
            failures.append(
                {
                    "batch_id": batch.batch_id,
                    "error": f"{type(last_error).__name__}: {last_error}" if last_error else "unknown",
                }
            )

    valid_source_ids = {record.source_id for record in records}
    requirements, review_queue = _consolidate(all_drafts, valid_source_ids)
    with (output / "requirements.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for requirement in requirements:
            stream.write(json.dumps(requirement.model_dump(mode="json"), ensure_ascii=False, sort_keys=True) + "\n")

    markdown = ["# AI Generated Candidate Requirements", ""]
    for requirement in requirements:
        markdown.extend(
            [
                f"## {requirement.requirement_id}",
                "",
                requirement.requirement_text,
                "",
                f"Source references: {', '.join(requirement.source_references) if requirement.source_references else 'Not supplied by the Agent'}",
                "",
            ]
        )
    (output / "requirements.md").write_text("\n".join(markdown), encoding="utf-8")
    _write_json(output / "requirements_review_queue.json", {"items": review_queue})

    source_hash_after = file_sha256(source_docx)
    limited = max_batches is not None and len(target_batches) < len(batches)
    if failures:
        status = "PARTIAL_REQUIREMENTS_GENERATION"
    elif limited:
        status = "PARTIAL_BATCH_LIMIT_REACHED"
    elif requirements and len(completed_ids) == len(batches):
        status = "PASS_LOCAL_REQUIREMENTS_GENERATION"
    else:
        status = "FAILED_NO_REQUIREMENTS_GENERATED"
    manifest = {
        "schema_version": "traceability.requirements_generation.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_docx": str(source_docx),
        "source_manifest": str(source_manifest),
        "source_sha256_before": source_hash_before,
        "source_sha256_after": source_hash_after,
        "model": "ollama/deepseek-r1:8b",
        "language": "English",
        "semantic_record_count": len(records),
        "character_count": sum(len(record.normalized_text) for record in records),
        "character_budget_per_batch": character_budget,
        "batch_count": len(batches),
        "attempted_batch_count": len(target_batches),
        "completed_batch_ids": completed_ids,
        "failures": failures,
        "requirement_count": len(requirements),
        "review_count": len(review_queue),
        "status": status,
    }
    _write_json(output / "generation_manifest.json", manifest)
    _write_json(
        output / "FINAL_VERIFICATION.json",
        {
            "schema_version": "traceability.requirements_generation.v1",
            "status": status,
            "source_immutable": source_hash_before == source_hash_after,
            "local_model": "ollama/deepseek-r1:8b",
            "external_llm_or_cloud_api_used": False,
            "batch_count": len(batches),
            "completed_batch_count": len(completed_ids),
            "failed_batch_count": len(failures),
            "requirement_count": len(requirements),
            "review_count": len(review_queue),
        },
    )
    return GenerationResult(
        output_dir=str(output),
        requirement_count=len(requirements),
        review_count=len(review_queue),
        batch_count=len(batches),
        completed_batch_count=len(completed_ids),
        failed_batch_count=len(failures),
        source_hash_before=source_hash_before,
        source_hash_after=source_hash_after,
        status=status,
    )
