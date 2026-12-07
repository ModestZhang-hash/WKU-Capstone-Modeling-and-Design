from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from .trace_link_kind import TraceLinkKind
from ..common import _require, _text

class TraceabilityRule:

    def __init__(self, ruleId: str, permittedLinkKinds: frozenset[TraceLinkKind], applicableArtifactTypes: frozenset[ArtifactType], candidateKind: TraceLinkKind | None=None, ruleDescription: str | None=None) -> None:
        self.ruleId = _text(ruleId, 64, nonempty=True)
        _require(isinstance(permittedLinkKinds, frozenset) and all((isinstance(k, TraceLinkKind) for k in permittedLinkKinds)))
        _require(isinstance(applicableArtifactTypes, frozenset) and all((isinstance(t, ArtifactType) for t in applicableArtifactTypes)))
        _require(candidateKind is None or isinstance(candidateKind, TraceLinkKind), 'INVALID_REFERENCE')
        self.permittedLinkKinds, self.applicableArtifactTypes = (permittedLinkKinds, applicableArtifactTypes)
        self.candidateKind = candidateKind
        self.ruleDescription = _text(ruleDescription, nullable=True)

    def isLinkValid(self, source: Artifact | None, target: Artifact | None) -> bool:
        return bool(self.candidateKind is not None and isinstance(source, Artifact) and isinstance(target, Artifact) and (self.candidateKind in self.permittedLinkKinds) and (source.getType() in self.applicableArtifactTypes) and (target.getType() in self.applicableArtifactTypes))

    def __setattr__(self, name, value):
        if name == 'candidateKind' and name in self.__dict__:
            raise AttributeError('The candidate kind is bound immutably per rule instance')
        super().__setattr__(name, value)
