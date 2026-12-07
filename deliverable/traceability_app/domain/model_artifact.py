from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _text

class ModelArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, locationURI: str | None=None, description: str | None=None, modelingTool: str | None=None) -> None:
        super().__init__(artifactId, name, ArtifactType.ARCHITECTURE_MODEL, locationURI, description)
        self.modelingTool = _text(modelingTool, 80, nullable=True)

    def getModelingTool(self) -> str | None:
        return self.modelingTool

    def setModelingTool(self, modelingTool: str | None) -> None:
        self.modelingTool = _text(modelingTool, 80, nullable=True)
