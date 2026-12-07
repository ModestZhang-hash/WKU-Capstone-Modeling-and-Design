from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _text

class RequirementArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, locationURI: str | None=None, description: str | None=None, priority: str | None=None) -> None:
        super().__init__(artifactId, name, ArtifactType.REQUIREMENT_SPEC, locationURI, description)
        self.priority = _text(priority, 20, nullable=True)

    def getPriority(self) -> str | None:
        return self.priority

    def setPriority(self, priority: str | None) -> None:
        self.priority = _text(priority, 20, nullable=True)
