from __future__ import annotations
from .artifact import Artifact
from .trace_link_kind import TraceLinkKind
from .trace_status import TraceStatus
from ..common import _require, _text

class TraceabilityLink:

    def __init__(self, linkId: str, kind: TraceLinkKind, status: TraceStatus, source: Artifact, target: Artifact) -> None:
        self.linkId = _text(linkId, 64, nonempty=True)
        _require(isinstance(kind, TraceLinkKind) and isinstance(status, TraceStatus))
        _require(isinstance(source, Artifact) and isinstance(target, Artifact), 'INVALID_REFERENCE')
        self.kind, self.status, self.source, self.target = (kind, status, source, target)

    def getLinkId(self) -> str:
        return self.linkId

    def setLinkId(self, newLinkId: str) -> None:
        self.linkId = _text(newLinkId, 64, nonempty=True)

    def getKind(self) -> TraceLinkKind:
        return self.kind

    def setKind(self, newKind: TraceLinkKind) -> None:
        _require(isinstance(newKind, TraceLinkKind))
        self.kind = newKind

    def getStatus(self) -> TraceStatus:
        return self.status

    def setStatus(self, newStatus: TraceStatus) -> None:
        _require(isinstance(newStatus, TraceStatus))
        self.status = newStatus
