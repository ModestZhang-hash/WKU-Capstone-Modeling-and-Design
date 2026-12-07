"""Tolerant parsing for autonomous local-Agent requirement responses."""

from __future__ import annotations

import json
import re
from typing import Any

from traceability_crew.requirements.models import RequirementDraft


TEXT_KEYS = ("requirement_text", "requirement", "statement", "text", "description")
SOURCE_KEYS = ("source_references", "source_ids", "sources", "source_refs")
REQUIREMENT_FIELD_PATTERN = re.compile(
    r'"(?:requirement_text|requirement|statement|text|description)"\s*:\s*"((?:\\.|[^"\\])*)"',
    flags=re.IGNORECASE,
)


def _json_candidates(raw: str) -> list[str]:
    fenced = re.findall(r"```(?:json)?\s*(.*?)```", raw, flags=re.IGNORECASE | re.DOTALL)
    candidates = fenced + [raw.strip()]
    for opening, closing in (("{", "}"), ("[", "]")):
        start = raw.find(opening)
        end = raw.rfind(closing)
        if start >= 0 and end > start:
            candidates.append(raw[start : end + 1])
    return candidates


def _entry_to_draft(entry: Any) -> RequirementDraft | None:
    if isinstance(entry, str):
        text = entry.strip()
        return RequirementDraft(requirement_text=text) if text else None
    if not isinstance(entry, dict):
        return None
    text = next((entry.get(key) for key in TEXT_KEYS if entry.get(key)), None)
    if not text:
        return None
    sources = next((entry.get(key) for key in SOURCE_KEYS if entry.get(key) is not None), [])
    payload = dict(entry)
    payload["requirement_text"] = str(text)
    payload["source_references"] = sources
    return RequirementDraft.model_validate(payload)


def _entries(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("requirements", "candidate_requirements", "drafts", "results"):
            if isinstance(payload.get(key), list):
                return payload[key]
        return [payload]
    return []


def parse_agent_output(raw: str) -> list[RequirementDraft]:
    for candidate in _json_candidates(raw):
        try:
            payload = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        drafts = [draft for entry in _entries(payload) if (draft := _entry_to_draft(entry))]
        if drafts:
            return drafts

    field_drafts: list[RequirementDraft] = []
    for match in REQUIREMENT_FIELD_PATTERN.finditer(raw):
        try:
            text = json.loads(f'"{match.group(1)}"')
        except json.JSONDecodeError:
            text = match.group(1)
        if str(text).strip():
            field_drafts.append(RequirementDraft(requirement_text=str(text)))
    if field_drafts:
        return field_drafts

    drafts: list[RequirementDraft] = []
    for line in raw.splitlines():
        cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)]|REQ[-_ ]?\d+[:.)-]?)\s*", "", line).strip()
        # A truncated JSON string can contain "shall" while being incomplete.
        # Preserve complete lines only, and remove JSON string delimiters.
        if cleaned.startswith('"'):
            if cleaned.endswith('",'):
                cleaned = cleaned[1:-2].strip()
            elif cleaned.endswith('"'):
                cleaned = cleaned[1:-1].strip()
            else:
                continue
        if cleaned and re.search(r"\b(shall|must|should)\b", cleaned, re.IGNORECASE):
            drafts.append(RequirementDraft(requirement_text=cleaned))
    return drafts
