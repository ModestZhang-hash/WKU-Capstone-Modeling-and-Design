"""Strict, versioned models for deterministic DOCX source provenance."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


SCHEMA_VERSION = "traceability.docx_audit.v1"
SchemaVersion = Literal["traceability.docx_audit.v1"]


class AuditModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: SchemaVersion = SCHEMA_VERSION


class SourceBlock(AuditModel):
    document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    document_part: str
    source_id: str
    parent_source_id: str | None = None
    block_type: str
    document_order: int = Field(ge=0)
    heading_path: list[str] = Field(default_factory=list)
    paragraph_index: int | None = None
    run_index: int | None = None
    table_id: str | None = None
    table_path: str | None = None
    nesting_depth: int | None = None
    row_index: int | None = None
    cell_index: int | None = None
    grid_column_start: int | None = None
    grid_column_end: int | None = None
    merge_anchor: str | None = None
    horizontal_span: int | None = None
    vertical_merge_state: Literal["none", "restart", "continue"] | None = None
    is_canonical_merge_anchor: bool = True
    raw_text: str
    normalized_text: str
    xml_path_or_equivalent_locator: str
    source_text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    extraction_method: str = "python-docx-and-direct-ooxml"
    extraction_notes: list[str] = Field(default_factory=list)


class FeatureOccurrence(AuditModel):
    present: bool
    count: int = Field(ge=0)
    locations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class PackagePart(AuditModel):
    name: str
    size: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class RelationshipInfo(AuditModel):
    source_part: str
    relationship_id: str
    relationship_type: str
    target: str
    target_mode: str | None = None


class OOXMLInventory(AuditModel):
    package_parts: list[PackagePart]
    relationships: list[RelationshipInfo]
    features: dict[str, FeatureOccurrence]
    drawing_metadata: list[dict[str, str]] = Field(default_factory=list)
    header_footer_inventory: list[dict[str, Any]] = Field(default_factory=list)


class ExtractionResult(AuditModel):
    document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_blocks: list[SourceBlock]
    structure: dict[str, Any]
    tables: list[dict[str, Any]]


class AuditRunResult(AuditModel):
    output_dir: str
    source_hash_before: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_hash_after: str = Field(pattern=r"^[0-9a-f]{64}$")
    top_level_tables: int = Field(ge=0)
    deterministic: bool
    final_status: str
