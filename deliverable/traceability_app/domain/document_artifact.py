from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _text

class DocumentArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, locationURI: str | None=None, description: str | None=None, fileFormat: str | None=None) -> None:
        super().__init__(artifactId, name, ArtifactType.DOCUMENT, locationURI, description)
        self.fileFormat = _text(fileFormat, 30, nullable=True)

    def setFileFormat(self, fileFormat: str | None) -> bool:
        self.fileFormat = _text(fileFormat, 30, nullable=True)
        return True

    def getFileFormat(self) -> str | None:
        return self.fileFormat
