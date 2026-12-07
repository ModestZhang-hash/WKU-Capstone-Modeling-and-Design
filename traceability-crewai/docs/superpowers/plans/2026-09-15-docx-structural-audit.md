# DOCX Structural Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:test-driven-development to implement this plan task by task. Steps use checkbox syntax for tracking. Do not commit because the governing execution prompt forbids Git operations.

**Goal:** Seal the current local CrewAI baseline and add a deterministic provenance preserving audit and extraction foundation for the immutable Instructor DOCX.

**Architecture:** A new `traceability_crew.docx_audit` package separates strict source schemas, OOXML feature inspection, deterministic block extraction, environment capture, and artifact writing. A small CLI coordinates two read only audits and writes versioned JSON and JSONL artifacts without invoking an LLM.

**Tech Stack:** Python 3.13.14, python-docx 1.2.0, lxml through python-docx, Pydantic 2.12.5, pytest 9.1.1, standard library ZIP and hashing APIs.

**Spec:** `D:\WKU_CIS\Capstone\materials\Codex_Execution_Prompt_Phase0_Phase1_DOCX_Audit.md`

## Global Constraints

- Treat `D:\WKU_CIS\Capstone\framework\Traceability new model.docx` as immutable input and verify identical pre and post SHA-256 values.
- Do not generate requirements, classify semantic entities, or invoke DeepSeek for document interpretation.
- Do not update dependencies, regenerate `uv.lock`, contact cloud providers, initialize Git, create a branch, commit, push, or modify remotes.
- Preserve exact source text locally and store normalized text separately.
- Use schema version `traceability.docx_audit.v1` for every audit artifact.

---

### Task 1: Baseline sealing and environment evidence

**Files:**
- Create through the audit runner: `artifacts/docx_audit/<run_id>/environment_manifest.json`
- Create through verification: `artifacts/docx_audit/<run_id>/test_results.txt`

**Interfaces:**
- Consumes: project environment, local configuration, Ollama HTTP API, and immutable file hashes
- Produces: secret safe environment metadata and exact baseline test output

- [x] Record the source DOCX pre-run SHA-256 and hashes for `pyproject.toml`, `uv.lock`, `.env.example`, and source configuration files.
- [x] Run the complete existing suite through `uv run --no-sync pytest -v` and record pass, skip, warning, and failure totals.
- [x] Query local Ollama `/api/version`, `/api/tags`, and `/api/show` without pulling or modifying models.
- [x] Record telemetry variable names and non-secret boolean values plus cloud-fallback source scan results.

### Task 2: Strict source models and serialization

**Files:**
- Create: `src/traceability_crew/docx_audit/models.py`
- Create: `tests/docx_audit/test_models.py`

**Interfaces:**
- Produces: `SourceBlock`, `FeatureOccurrence`, `AuditInventory`, and manifest models with `to_json` and JSONL-safe serialization

- [x] Write model tests for required fields, invalid schema values, Unicode JSON round trips, and raw versus normalized text.
- [x] Run the focused model tests and confirm they fail because the package is absent.
- [x] Implement the minimum strict Pydantic models and deterministic JSON serialization.
- [x] Re-run the focused model tests and confirm they pass.

### Task 3: Ordered DOCX extraction and merge provenance

**Files:**
- Create: `src/traceability_crew/docx_audit/extractor.py`
- Create: `tests/docx_audit/test_extractor.py`

**Interfaces:**
- Consumes: a DOCX path and document SHA-256
- Produces: ordered paragraph, table, row, canonical-cell, run, and nested-table source records with stable locators and IDs

- [x] Create synthetic temporary DOCX fixtures for paragraph/table interleaving, nested tables, horizontal merges, vertical merges, empty cells, and whitespace normalization.
- [x] Write tests that require original order, canonical merge anchors, non-semantic repeated projections, deterministic IDs, and stable XML-equivalent locators.
- [x] Run the extractor tests and confirm expected failures before implementation.
- [x] Implement ordered body traversal, recursive table traversal, merge geometry, heading lineage, raw/normalized text, locators, and content-derived deterministic IDs.
- [x] Re-run extractor and model tests and confirm they pass.

### Task 4: OOXML feature and package inventory

**Files:**
- Create: `src/traceability_crew/docx_audit/ooxml_inventory.py`
- Create: `tests/docx_audit/test_ooxml_inventory.py`

**Interfaces:**
- Consumes: the DOCX ZIP package
- Produces: package parts, relationships, sections, styles, headers, footers, links, drawings, notes, revisions, controls, text boxes, altChunk, objects, equations, and unsupported-feature occurrences

- [x] Write controlled fixture tests for tracked insertions/deletions, content controls, equations, text boxes, and altChunk markers.
- [x] Run the inventory tests and confirm expected failures before implementation.
- [x] Implement namespace-aware ZIP/XML inventory with explicit `present: false` results and location/limitation data for present unsupported structures.
- [x] Re-run the inventory tests and confirm they pass.

### Task 5: Audit orchestration and required artifacts

**Files:**
- Create: `src/traceability_crew/docx_audit/runner.py`
- Create: `src/traceability_crew/docx_audit/__init__.py`
- Create: `tests/docx_audit/test_runner.py`
- Modify: `README.md`

**Interfaces:**
- Produces: `run_audit(source_path, output_dir)` and module CLI with all required JSON, JSONL, Markdown, and verification artifacts

- [x] Write runner tests for required filenames, schema validation, source immutability, and real-document read-only execution.
- [x] Run runner tests and confirm expected failures before implementation.
- [x] Implement artifact orchestration, secret-safe environment capture, deterministic manifest comparison, and concise audit summary generation.
- [x] Add exact reproduction commands to README without changing unrelated deployment documentation.
- [x] Re-run all focused tests and confirm they pass.

### Task 6: Final double audit and acceptance verification

**Files:**
- Generate: `artifacts/docx_audit/<run_id>/` required audit artifacts

**Interfaces:**
- Consumes: unchanged source document and completed audit package
- Produces: evidence for all twelve acceptance criteria

- [x] Run the real document audit twice into separate temporary comparison directories.
- [x] Compare deterministic source and structure manifests byte for byte after excluding documented run-specific metadata.
- [x] Run the complete project test suite and capture exact totals and warning categories.
- [x] Verify all JSON and JSONL artifacts parse and validate against the implemented models.
- [x] Recompute the source DOCX SHA-256 and require equality with the pre-run value.
- [x] Write `determinism_comparison.json`, `test_results.txt`, `audit_summary.md`, and `FINAL_VERIFICATION.json` with evidence for every acceptance criterion.
