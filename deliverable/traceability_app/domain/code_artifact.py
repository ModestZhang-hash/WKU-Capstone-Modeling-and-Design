from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _text

class CodeArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, locationURI: str | None=None, description: str | None=None, language: str | None=None) -> None:
        super().__init__(artifactId, name, ArtifactType.SOURCE_CODE, locationURI, description)
        self.language = _text(language, 50, nullable=True)

    def setLanguage(self, language: str | None) -> bool:
        self.language = _text(language, 50, nullable=True)
        return True

    def getLanguage(self) -> str | None:
        return self.language
