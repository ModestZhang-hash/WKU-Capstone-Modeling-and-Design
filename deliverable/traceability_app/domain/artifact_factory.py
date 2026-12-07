from __future__ import annotations
from .artifact import Artifact
from .artifact_type import ArtifactType
from .requirement_artifact import RequirementArtifact
from .model_artifact import ModelArtifact
from .code_artifact import CodeArtifact
from .test_artifact import TestArtifact
from .hardware_artifact import HardwareArtifact
from .document_artifact import DocumentArtifact
from .generic_artifact import GenericArtifact
from .version import Version
from ..common import _require, _text

class ArtifactFactory:

    @staticmethod
    def create(artifactId: str, name: str, versionId: str, type: ArtifactType) -> Artifact:
        _require(isinstance(type, ArtifactType), 'INVALID_TYPE')
        _text(artifactId, 64, nonempty=True, code='INVALID_ARTIFACT_ID')
        _text(name, 120, nonempty=True, code='INVALID_NAME')
        _text(versionId, 64, nonempty=True, code='INVALID_VERSION_ID')
        classes = {ArtifactType.REQUIREMENT_SPEC: RequirementArtifact, ArtifactType.ARCHITECTURE_MODEL: ModelArtifact, ArtifactType.SOURCE_CODE: CodeArtifact, ArtifactType.TEST_CASE: TestArtifact, ArtifactType.HARDWARE_SPEC: HardwareArtifact, ArtifactType.DOCUMENT: DocumentArtifact}
        artifact = classes[type](artifactId, name) if type in classes else GenericArtifact(artifactId, name, type)
        artifact.addVersion(Version(versionId))
        return artifact
