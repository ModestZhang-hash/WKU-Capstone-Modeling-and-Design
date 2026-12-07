from __future__ import annotations
from ..common import _text

class Stakeholder:

    def __init__(self, stakeholderId: str, name: str, title: str | None=None, role: str | None=None, affiliation: str | None=None, contactId: str | None=None) -> None:
        self.stakeholderId = _text(stakeholderId, 64, nonempty=True)
        self.name = _text(name, 100)
        self.title = _text(title, 100, nullable=True)
        self.role = _text(role, 80, nullable=True)
        self.affiliation = _text(affiliation, 120, nullable=True)
        self.contactId = _text(contactId, 100, nullable=True)

    def getName(self) -> str:
        return self.name

    def setName(self, newName: str) -> None:
        self.name = _text(newName, 100)

    def getTitle(self) -> str | None:
        return self.title

    def setTitle(self, newTitle: str | None) -> None:
        self.title = _text(newTitle, 100, nullable=True)

    def getRole(self) -> str | None:
        return self.role

    def setRole(self, newRole: str | None) -> None:
        self.role = _text(newRole, 80, nullable=True)

    def getAffiliation(self) -> str | None:
        return self.affiliation

    def setAffiliation(self, newAffiliation: str | None) -> None:
        self.affiliation = _text(newAffiliation, 120, nullable=True)

    def getContactId(self) -> str | None:
        return self.contactId

    def setContactId(self, newContactId: str | None) -> None:
        self.contactId = _text(newContactId, 100, nullable=True)
