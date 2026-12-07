from __future__ import annotations
from .traceability_link import TraceabilityLink
from .structured_timestamp import StructuredTimestamp
from .stakeholder import Stakeholder
from ..common import _require, _text

class TraceEvidence:

    def __init__(self, evidenceId: str, traceLink: TraceabilityLink, recordedAt: StructuredTimestamp, createdBy: Stakeholder, rationale: str | None=None, notes: str | None=None, modifiedBy: Stakeholder | None=None, modifiedAt: StructuredTimestamp | None=None) -> None:
        self.evidenceId = _text(evidenceId, 64, nonempty=True)
        _require(isinstance(traceLink, TraceabilityLink) and isinstance(recordedAt, StructuredTimestamp) and isinstance(createdBy, Stakeholder), 'INVALID_REFERENCE')
        _require((modifiedBy is None) == (modifiedAt is None))
        _require(modifiedBy is None or isinstance(modifiedBy, Stakeholder), 'INVALID_REFERENCE')
        _require(modifiedAt is None or isinstance(modifiedAt, StructuredTimestamp), 'INVALID_REFERENCE')
        self.rationale = _text(rationale, nullable=True)
        self.notes = _text(notes, nullable=True)
        self.traceLink, self.recordedAt, self.createdBy = (traceLink, recordedAt, createdBy)
        self.modifiedBy, self.modifiedAt = (modifiedBy, modifiedAt)

    def getEvidenceId(self) -> str:
        return self.evidenceId

    def getRationale(self) -> str | None:
        return self.rationale

    def getNotes(self) -> str | None:
        return self.notes

    def applyEdit(self, presentEditableFields: dict[str, str | None], modifier: Stakeholder, modifiedAt: StructuredTimestamp) -> None:
        _require(isinstance(presentEditableFields, dict) and bool(presentEditableFields) and (set(presentEditableFields) <= {'rationale', 'notes'}))
        _require(isinstance(modifier, Stakeholder) and isinstance(modifiedAt, StructuredTimestamp), 'INVALID_REFERENCE')
        values = {key: _text(value, nullable=True) for key, value in presentEditableFields.items()}
        for key, value in values.items():
            setattr(self, key, value)
        self.modifiedBy, self.modifiedAt = (modifier, modifiedAt)
