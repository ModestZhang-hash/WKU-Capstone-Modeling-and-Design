"""Explicitly author-prepared infrastructure; never described as model output."""

COMMON_SOURCE = '''"""Shared infrastructure projected by the Code Agent toolchain, not model-authored."""
from __future__ import annotations
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import uuid4


class DomainError(ValueError):
    def __init__(self, code: str, message: str = ""):
        self.code = code
        self.message = message or code
        super().__init__(self.message)


def fail(code: str, message: str = ""):
    raise DomainError(code, message)


def ensure(condition, code: str = "INVALID_INPUT", message: str = ""):
    if not condition:
        fail(code, message)


def validate_text(value, name, max_length=None, nullable=False):
    if value is None:
        ensure(nullable, "INVALID_INPUT", name + " cannot be NULL")
        return None
    ensure(isinstance(value, str), "INVALID_INPUT", name + " must be text")
    if max_length is not None:
        ensure(len(value) <= max_length, "INVALID_INPUT", name + " exceeds source length")
    return value


def require_fields(request, names):
    ensure(isinstance(request, dict), "INVALID_INPUT", "request must be an object")
    for name in names:
        ensure(name in request, "INVALID_INPUT", "Missing required field: " + name)


def reject_unknown(request, allowed):
    ensure(isinstance(request, dict), "INVALID_INPUT", "request must be an object")
    ensure(not (set(request) - set(allowed)), "INVALID_INPUT", "Unknown or immutable request field")


def now(clock=None):
    value = clock() if clock is not None else datetime.now(timezone.utc)
    ensure(isinstance(value, datetime), "INVALID_INPUT", "clock must return datetime")
    return value


def new_id(id_factory=None):
    value = id_factory() if id_factory is not None else str(uuid4())
    validate_text(value, "server-generated identity", 64)
    ensure(bool(value), "INVALID_INPUT", "generated identity cannot be empty")
    return value


class Repository(Protocol):
    def get(self, table: str, keys: dict) -> dict | None: ...
    def find(self, table: str, filters: dict | None = None) -> list[dict]: ...
    def insert(self, table: str, row: dict) -> dict: ...
    def update(self, table: str, keys: dict, changes: dict) -> dict: ...
    def transaction(self) -> AbstractContextManager: ...
'''


def facade_source(service_map: dict[str, tuple[str, str]]) -> str:
    """Generate only adapters; FR implementations reside in model modules."""
    lines = ['"""Public adapter over locally generated business operations."""',
             'from __future__ import annotations']
    modules = sorted({module for module, _ in service_map.values()})
    lines.extend(f"from . import {module}" for module in modules)
    lines += ["", "", "class Application:",
              "    def __init__(self, repo, clock=None, id_factory=None):",
              "        self.repo = repo", "        self.clock = clock",
              "        self.id_factory = id_factory", ""]
    for public, (module, operation) in service_map.items():
        lines += [f"    def {public}(self, request):",
                  f"        return {module}.{operation}(self.repo, request, clock=self.clock, id_factory=self.id_factory)", ""]
    return "\n".join(lines) + "\n"
