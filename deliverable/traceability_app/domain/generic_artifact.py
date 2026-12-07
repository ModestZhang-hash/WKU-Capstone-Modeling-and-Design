from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from ..common import _require

class GenericArtifact(Artifact):

    def __init__(self, artifactId: str, name: str, type: ArtifactType, locationURI: str | None=None, description: str | None=None) -> None:
        _require(isinstance(type, ArtifactType) and type in {ArtifactType.SIMULATION_OUTPUT, ArtifactType.INTERFACE_DEFINITION}, 'INVALID_TYPE')
        super().__init__(artifactId, name, type, locationURI, description)
