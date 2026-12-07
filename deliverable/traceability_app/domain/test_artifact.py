from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _text

class TestArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, locationURI: str | None=None, description: str | None=None, testType: str | None=None) -> None:
        super().__init__(artifactId, name, ArtifactType.TEST_CASE, locationURI, description)
        self.testType = _text(testType, 50, nullable=True)

    def setTestType(self, testType: str | None) -> bool:
        self.testType = _text(testType, 50, nullable=True)
        return True

    def getTestType(self) -> str | None:
        return self.testType
