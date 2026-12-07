"""Crash-aware local JSON journal; never a database or SQLite audit store."""

import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from .contracts import AgentError, SQLExecutionRequest


class ReceiptStore:
    """Exclusive first claim and durable replacements prevent blind replay.

    IN_PROGRESS is intentionally recoverable only by later explicit review.
    A process dying after execute but before receipt leaves IN_PROGRESS and is
    treated as UNKNOWN; the journal never retries the script automatically.
    """

    def __init__(self, root: Path, *, allowed_root: Path | None = None):
        self.root = Path(root).resolve()
        allowed = Path(allowed_root).resolve() if allowed_root is not None else Path(__file__).resolve().parents[2] / "artifacts" / "database"
        if not self.root.is_relative_to(allowed.resolve()) or self.root == allowed.resolve():
            raise AgentError("INVALID_REQUEST", "Journal must be a child of the dedicated database-stage output directory.")
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, request_id: str) -> Path:
        # Reuse the request's complete identifier validator, including Windows
        # reserved device names and its length bound.
        SQLExecutionRequest(request_id, "PROVISION_EMPTY_SCHEMA", "profile", "database", "script", "0" * 64, "0" * 64)
        path = (self.root / (request_id + ".json")).resolve()
        if not path.is_relative_to(self.root):
            raise AgentError("INVALID_REQUEST", "Journal path leaves its root.")
        return path

    def claim(self, request: SQLExecutionRequest, request_fingerprint: str) -> dict[str, Any] | None:
        path = self._path(request.request_id)
        record = {"request_fingerprint": request_fingerprint, "journal_state": "IN_PROGRESS", "request": request.as_dict()}
        try:
            # O_EXCL provides one winning claimant across concurrent processes.
            with path.open("x", encoding="utf-8") as handle:
                json.dump(record, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            return None
        except FileExistsError:
            try:
                prior = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise AgentError("OUTCOME_UNKNOWN", "The existing request journal is incomplete; automatic replay is prohibited.") from None
            if not isinstance(prior, dict):
                raise AgentError("OUTCOME_UNKNOWN", "The existing request journal is malformed; automatic replay is prohibited.")
            if prior.get("request_fingerprint") != request_fingerprint:
                raise AgentError("REQUEST_CONFLICT", "request_id is already bound to different request or target content.")
            return prior

    def write(self, request_id: str, record: dict[str, Any]) -> None:
        path = self._path(request_id)
        temporary = self.root / ("receipt-" + uuid4().hex + ".tmp")
        try:
            with temporary.open("x", encoding="utf-8") as handle:
                json.dump(record, handle, indent=2, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
