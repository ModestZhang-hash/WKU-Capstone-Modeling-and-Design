"""Exact Design v4 error and storage interface; author implementation."""
from __future__ import annotations
from typing import ContextManager, Protocol

class DomainError(ValueError):

    def __init__(self, code: str, message: str='') -> None:
        self.code = code
        self.message = message
        super().__init__(message)

class Repository(Protocol):

    def get(self, table: str, keys: dict[str, object]) -> dict[str, object] | None:
        ...

    def find(self, table: str, filters: dict[str, object] | None=None) -> list[dict[str, object]]:
        ...

    def insert(self, table: str, row: dict[str, object]) -> dict[str, object]:
        ...

    def update(self, table: str, keys: dict[str, object], changes: dict[str, object]) -> dict[str, object]:
        ...

    def transaction(self) -> ContextManager[Repository]:
        ...

def _text(value, maximum=None, nullable=False, nonempty=False, code='INVALID_INPUT'):
    if value is None and nullable:
        return value
    if not isinstance(value, str) or (maximum is not None and len(value) > maximum) or (nonempty and (not value)):
        raise DomainError(code, 'Invalid text value')
    return value

def _require(condition, code='INVALID_INPUT', message='Invalid input'):
    if not condition:
        raise DomainError(code, message)
