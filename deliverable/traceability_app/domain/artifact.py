from __future__ import annotations
from abc import ABC, abstractmethod
from ..common import _text, _require
from .artifact_type import ArtifactType
from .version import Version
from .structured_timestamp import StructuredTimestamp
from .stakeholder import Stakeholder

class Artifact(ABC):

    @abstractmethod
    def __init__(self, artifactId: str, name: str, artifactType: ArtifactType, locationURI: str | None=None, description: str | None=None) -> None:
        self.artifactId = _text(artifactId, 64, nonempty=True)
        self.name = _text(name, 120)
        _require(isinstance(artifactType, ArtifactType))
        self.artifactType = artifactType
        self.locationURI = _text(locationURI, 255, nullable=True)
        self.description = _text(description, nullable=True)
        self.versions = []

    def getName(self) -> str:
        return self.name

    def setName(self, newName: str) -> None:
        self.name = _text(newName, 120)

    def getLocationURI(self) -> str | None:
        return self.locationURI

    def setLocationURI(self, newLocationURI: str) -> None:
        self.locationURI = _text(newLocationURI, 255)

    def getDescription(self) -> str | None:
        return self.description

    def setDescription(self, newDescription: str | None) -> None:
        self.description = _text(newDescription, nullable=True)

    def getArtifactId(self) -> str:
        return self.artifactId

    def getType(self) -> ArtifactType:
        return self.artifactType

    def getVersions(self) -> list[Version]:
        return list(self.versions)

    def addVersion(self, version: Version) -> None:
        _require(isinstance(version, Version))
        _require(all((v.versionId != version.versionId for v in self.versions)), 'ID_CONFLICT')
        self.versions.append(version)

    def validateForPersistence(self) -> None:
        _text(self.artifactId, 64, nonempty=True)
        _text(self.name, 120)
        _text(self.locationURI, 255)
        _text(self.description, nullable=True)
        _require(isinstance(self.artifactType, ArtifactType) and bool(self.versions))
        for v in self.versions:
            _require(isinstance(v, Version) and isinstance(v.createdAt, StructuredTimestamp) and isinstance(v.createdBy, Stakeholder))
            _text(v.versionId, 64, nonempty=True)
