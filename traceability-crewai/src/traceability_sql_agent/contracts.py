"""Versioned request, approved target and fail-closed stage contracts."""

from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any


class AgentError(ValueError):
    """A safe, public diagnostic; backend exception text is never returned."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class SQLExecutionRequest:
    """The seven fields of the accepted Design SQLExecutionRequest contract."""

    request_id: str
    operation: str
    target_profile_reference: str
    database_name: str
    script_reference: str
    script_sha256: str
    design_sha256: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in asdict(self).values()):
            raise AgentError("INVALID_REQUEST", "All seven request fields require nonempty strings.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", self.request_id):
            raise AgentError("INVALID_REQUEST", "request_id must be a safe opaque identifier.")
        if self.request_id.upper() in {"CON", "PRN", "AUX", "NUL", *("COM" + str(n) for n in range(1, 10)), *("LPT" + str(n) for n in range(1, 10))}:
            raise AgentError("INVALID_REQUEST", "request_id must not be a reserved Windows device name.")
        if any(not re.fullmatch(r"[a-f0-9]{64}", v) for v in (self.script_sha256, self.design_sha256)):
            raise AgentError("INVALID_REQUEST", "Script and Design digests must be lowercase SHA-256 values.")

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "SQLExecutionRequest":
        if not isinstance(value, dict) or set(value) != set(cls.__dataclass_fields__):
            raise AgentError("INVALID_REQUEST", "Request must contain exactly the seven Design fields.")
        return cls(**value)

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class TargetProfile:
    """Approved target template. Its existence grants no connection authority."""

    reference: str = "capstone-localdb-2019"
    server: str = r"(localdb)\CapstoneLocalDB"
    database: str = "CapstoneTraceability"
    windows_user: str = r"DELL\WIN"
    driver: str = "ODBC Driver 18 for SQL Server"
    authentication: str = "windows"
    encrypt: bool = True
    trust_server_certificate: bool = False
    engine_major: int = 15
    is_localdb: bool = True
    data_directory: str = "D:/WKU_CIS/Capstone/runtime/localdb/"

    def validate(self) -> None:
        actual, expected = asdict(self), asdict(TargetProfile())
        if any(type(actual[key]) is not type(value) or actual[key] != value for key, value in expected.items()):
            raise AgentError("TARGET_NOT_CONFIGURED", "Target differs from the approved LocalDB profile.")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StagePolicy:
    """C4-A permits offline development only; this release cannot enable live SQL."""

    offline_only: bool = True

    def __post_init__(self) -> None:
        if self.offline_only is not True:
            raise AgentError("STAGE_NOT_AUTHORIZED", "Live database activity is not authorized in C4-A.")

    def require_recording(self, backend_kind: str) -> None:
        if backend_kind != "recording":
            raise AgentError("STAGE_NOT_AUTHORIZED", "Only the recording backend is permitted in C4-A.")


def fingerprint(request: SQLExecutionRequest, profile: TargetProfile) -> str:
    """Bind idempotence to every request field and the complete approved target."""
    payload = {"request": request.as_dict(), "target_profile": profile.as_dict()}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
