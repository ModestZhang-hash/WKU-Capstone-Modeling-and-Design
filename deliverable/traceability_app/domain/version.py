from __future__ import annotations
from ..common import _text, _require
from .structured_timestamp import StructuredTimestamp
from .stakeholder import Stakeholder

class Version:

    def __init__(self, versionId: str, changeComment: str | None=None, createdAt: StructuredTimestamp | None=None, createdBy: Stakeholder | None=None) -> None:
        self.versionId = _text(versionId, 64, nonempty=True)
        self.changeComment = _text(changeComment, nullable=True)
        _require(createdAt is None or isinstance(createdAt, StructuredTimestamp))
        _require(createdBy is None or isinstance(createdBy, Stakeholder))
        self.createdAt, self.createdBy = (createdAt, createdBy)

    def getVersionId(self) -> str:
        return self.versionId

    def setVersionId(self, newVersionId: str) -> None:
        self.versionId = _text(newVersionId, 64, nonempty=True)

    def getChangeComment(self) -> str | None:
        return self.changeComment

    def setChangeComment(self, newChangeComment: str | None) -> None:
        self.changeComment = _text(newChangeComment, nullable=True)

    def completeCreation(self, createdAt: StructuredTimestamp, createdBy: Stakeholder) -> None:
        _require(isinstance(createdAt, StructuredTimestamp))
        _require(isinstance(createdBy, Stakeholder), 'INVALID_REFERENCE')
        self.createdAt, self.createdBy = (createdAt, createdBy)
