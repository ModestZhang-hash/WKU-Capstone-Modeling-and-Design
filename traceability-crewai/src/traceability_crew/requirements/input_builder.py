"""Build small ordered model-input batches from the provenance manifest."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class SemanticRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_id: str
    block_type: str
    parent_source_id: str | None = None
    document_order: int
    normalized_text: str
    table_path: str | None = None
    row_index: int | None = None
    grid_column_start: int | None = None
    vertical_merge_state: str | None = None

    def prompt_record(self) -> dict[str, object]:
        location: dict[str, object] = {"document_order": self.document_order}
        if self.table_path is not None:
            location.update(
                {
                    "table_path": self.table_path,
                    "row_index": self.row_index,
                    "grid_column_start": self.grid_column_start,
                }
            )
        return {
            "source_id": self.source_id,
            "source_kind": self.block_type,
            "location": location,
            "text": self.normalized_text,
        }


class InputBatch(BaseModel):
    batch_id: str
    records: list[SemanticRecord]
    character_count: int

    def prompt_json(self) -> str:
        return json.dumps(
            [record.prompt_record() for record in self.records],
            ensure_ascii=False,
            indent=2,
        )

    def prompt_compact(self) -> str:
        """Preserve every source ID and text without repeating location metadata."""

        return "\n".join(
            f"[{record.source_id}] {record.normalized_text}"
            for record in self.records
        )


def load_semantic_records(path: str | Path) -> list[SemanticRecord]:
    """Keep source-bearing leaf records and omit structural text duplication."""

    selected: list[SemanticRecord] = []
    seen_ids: set[str] = set()
    with Path(path).open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            raw = json.loads(line)
            text = str(raw.get("normalized_text") or "").strip()
            block_type = raw.get("block_type")
            is_top_paragraph = block_type == "paragraph" and raw.get("parent_source_id") is None
            is_canonical_cell = block_type == "cell" and raw.get("vertical_merge_state") != "continue"
            source_id = str(raw.get("source_id") or "")
            if not text or not source_id or source_id in seen_ids or not (is_top_paragraph or is_canonical_cell):
                continue
            selected.append(SemanticRecord.model_validate({**raw, "normalized_text": text}))
            seen_ids.add(source_id)
    return sorted(selected, key=lambda item: (item.document_order, item.source_id))


def build_batches(
    records: list[SemanticRecord],
    *,
    character_budget: int = 4000,
) -> list[InputBatch]:
    if character_budget < 1:
        raise ValueError("character_budget must be positive")
    grouped: list[list[SemanticRecord]] = []
    current: list[SemanticRecord] = []
    current_size = 0
    for record in records:
        size = len(record.normalized_text)
        if current and current_size + size > character_budget:
            grouped.append(current)
            current = []
            current_size = 0
        current.append(record)
        current_size += size
    if current:
        grouped.append(current)
    return [
        InputBatch(
            batch_id=f"batch_{index:03d}",
            records=batch,
            character_count=sum(len(item.normalized_text) for item in batch),
        )
        for index, batch in enumerate(grouped, 1)
    ]
