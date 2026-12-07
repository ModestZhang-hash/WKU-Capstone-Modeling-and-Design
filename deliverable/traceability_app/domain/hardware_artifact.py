from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _text

class HardwareArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, locationURI: str | None=None, description: str | None=None, partNumber: str | None=None) -> None:
        super().__init__(artifactId, name, ArtifactType.HARDWARE_SPEC, locationURI, description)
        self.partNumber = _text(partNumber, 80, nullable=True)

    def setPartNumber(self, partNumber: str | None) -> bool:
        self.partNumber = _text(partNumber, 80, nullable=True)
        return True

    def setName(self, newName: str) -> None:
        super().setName(newName)

    def getName(self) -> str:
        return super().getName()
