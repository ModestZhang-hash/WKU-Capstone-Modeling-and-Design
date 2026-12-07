"""Permissive models for local-Agent requirement drafts and saved results."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


EVIDENCE_CLASSES = {
    "DIRECTLY_SUPPORTED",
    "STRUCTURALLY_INFERRED",
    "MATERIALLY_UNSUPPORTED_INFERENCE",
    "UNJUSTIFIED_OR_OUT_OF_SCOPE",
    "UNCLASSIFIED",
}


class RequirementDraft(BaseModel):
    """A model-generated draft. Only the requirement statement is mandatory."""

    model_config = ConfigDict(extra="allow")

    requirement_text: str = Field(min_length=1)
    requirement_type: str | None = None
    source_references: list[str] = Field(default_factory=list)
    rationale: str | None = None
    evidence_classification: str = "UNCLASSIFIED"
    assumptions: list[str] = Field(default_factory=list)
    confidence: float | str | None = None
    review_note: str | None = None

    @field_validator("requirement_text")
    @classmethod
    def clean_requirement_text(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("source_references", "assumptions", mode="before")
    @classmethod
    def list_from_flexible_value(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, (list, tuple, set)):
            return [str(item) for item in value if str(item).strip()]
        return [str(value)]

    @field_validator("evidence_classification", mode="before")
    @classmethod
    def normalize_evidence_class(cls, value: Any) -> str:
        if value is None:
            return "UNCLASSIFIED"
        normalized = str(value).strip().upper().replace(" ", "_").replace("-", "_")
        return normalized if normalized in EVIDENCE_CLASSES else "UNCLASSIFIED"


class GeneratedRequirement(RequirementDraft):
    requirement_id: str
    review_flags: list[str] = Field(default_factory=list)


class GenerationResult(BaseModel):
    output_dir: str
    requirement_count: int
    review_count: int
    batch_count: int
    completed_batch_count: int
    failed_batch_count: int
    source_hash_before: str
    source_hash_after: str
    status: str
