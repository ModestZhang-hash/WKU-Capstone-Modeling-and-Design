"""Read-only validation of the accepted Design and frozen Code Agent delivery."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

from .contracts import AgentError


DESIGN_RELATIVE = "artifacts/design/20261019_coding_readiness_v3_r001"
CODE_RELATIVE = "artifacts/code/20261019_offline_r001"
DESIGN_SHA256 = "5b6ff6c5dac96d8f4b9d0a1e7510d7a53906e8ed36b51eb9da1941d836601762"
DDL_SHA256 = "addaabc88e4efa715869b772a2b500561b2993f264c5c32d0f3930ff45fe3585"
SCRIPT_REFERENCE = CODE_RELATIVE + "/sql/schema.sql"
PINNED = {
    DESIGN_RELATIVE + "/design_handoff.json": DESIGN_SHA256,
    DESIGN_RELATIVE + "/delivery_manifest.json": "0218d15b3b5e39bc95d2a9e97be0e968ae0b080d51b3bd59d1d9fafe8dac80a9",
    DESIGN_RELATIVE + "/completion.json": "d4142fec21dcd2158c2644b5474d22c3896287cfaaf905e88c159f939585c5da",
    DESIGN_RELATIVE + "/delivery_verification.json": "e47ec9c42d7bf31189713ebce6c20afe89ecf20ce20dd0a7994800bf339e7b0e",
    CODE_RELATIVE + "/sql/schema.sql": DDL_SHA256,
    CODE_RELATIVE + "/sql/sqlserver_manifest.json": "1daf247318a642e7ce1789c2a6ff203565110a6b1fdffa41a3db4919686b0952",
    CODE_RELATIVE + "/application/traceability_app/schema_contract.json": "29e6c84c3d39b6f2f564b076d1c429c2c06aad5beee42351db49f30d0cf0865f",
    CODE_RELATIVE + "/inputs/task_contracts.json": "7915f9f0e8cafe2ec233807930a9f8e3eab2ac436f29924f67aff4117166c97c",
    CODE_RELATIVE + "/fr_implementation.json": "a5ee58110e4975166507fe9d49525642eeb510610a8f182b76a88fca794c94d7",
    CODE_RELATIVE + "/uc_coverage.json": "1df4dde41ccd0b8cd93c7165faaa0ba0190e92b0d024da8e4aa630fdf6d776f6",
    CODE_RELATIVE + "/file_manifest.json": "b50624c806b0c5191cc4e5e69e25433e443545b73b3dfd4aec088bb0facac123",
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_bound(root: Path, relative: str) -> bytes:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise AgentError("INVALID_REQUEST", "Manifest path leaves its accepted package.")
    try:
        return path.read_bytes()
    except OSError:
        raise AgentError("DIGEST_MISMATCH", "An accepted baseline file cannot be read.") from None


@dataclass(frozen=True)
class BaselineSnapshot:
    """Verified immutable bytes; DDL is executed from these bytes, never reread."""

    ddl_bytes: bytes
    expected_catalog: dict[str, Any]
    evidence: dict[str, Any]


class AcceptedBaseline:
    """Only the explicitly pinned accepted release can supply an execution request."""

    def __init__(self, project_root: Path):
        self.project_root = Path(project_root).resolve()

    def verify(self) -> BaselineSnapshot:
        # Read each file once into a local immutable byte snapshot. Subsequent
        # validation, catalog compilation and execution all use that snapshot.
        buffers: dict[str, bytes] = {}
        for relative, expected in PINNED.items():
            content = _read_bound(self.project_root, relative)
            if digest(content) != expected:
                raise AgentError("DIGEST_MISMATCH", "An accepted baseline digest does not match.")
            buffers[relative] = content
        manifest_counts = {}
        for package, manifest_name in ((DESIGN_RELATIVE, "delivery_manifest.json"), (CODE_RELATIVE, "file_manifest.json")):
            manifest = json.loads(buffers[package + "/" + manifest_name])
            for entry in manifest["files"]:
                relative = package + "/" + entry["path"].replace("\\", "/")
                content = buffers.get(relative)
                if content is None:
                    content = _read_bound(self.project_root / package, entry["path"])
                    buffers[relative] = content
                if digest(content) != entry["sha256"]:
                    raise AgentError("DIGEST_MISMATCH", "An accepted package manifest entry changed.")
            manifest_counts[package] = len(manifest["files"])
        design = json.loads(buffers[DESIGN_RELATIVE + "/design_handoff.json"])
        completion = json.loads(buffers[DESIGN_RELATIVE + "/completion.json"])
        acceptance = json.loads(buffers[DESIGN_RELATIVE + "/delivery_verification.json"])
        if completion.get("status") != "PASS" or acceptance.get("status") != "PASS":
            raise AgentError("INVALID_REQUEST", "Design acceptance is not PASS.")
        if acceptance.get("design_sha256") != DESIGN_SHA256:
            raise AgentError("DIGEST_MISMATCH", "Design acceptance refers to another Design.")
        fr = json.loads(buffers[CODE_RELATIVE + "/fr_implementation.json"])["requirements"]
        uc = json.loads(buffers[CODE_RELATIVE + "/uc_coverage.json"])["use_cases"]
        design_fr = {r["requirement_id"] for r in design["requirements"]}
        design_uc = {u["id"] for u in design["use_cases"]}
        if len(fr) != 33 or len(uc) != 12 or len(design_fr) != 33 or len(design_uc) != 12:
            raise AgentError("INVALID_REQUEST", "The accepted 33 FR / 12 UC scope is incomplete.")
        if {r["requirement_id"] for r in fr} != design_fr or {u["use_case_id"] for u in uc} != design_uc:
            raise AgentError("INVALID_REQUEST", "Code traceability differs from the accepted Design scope.")
        from .catalog import build_expected_catalog

        ddl = buffers[SCRIPT_REFERENCE]
        expected = build_expected_catalog(ddl.decode("utf-8-sig"))
        sql_manifest = json.loads(buffers[CODE_RELATIVE + "/sql/sqlserver_manifest.json"])
        if len(expected["tables"]) != sql_manifest["table_count"] or len(expected["tables"]) != 19:
            raise AgentError("INVALID_REQUEST", "SQL projection table count is inconsistent.")
        return BaselineSnapshot(ddl, expected, {
            "status": "VERIFIED_READ_ONLY",
            "design_version": design["schema_version"],
            "design_sha256": DESIGN_SHA256,
            "ddl_sha256": DDL_SHA256,
            "pinned_files": dict(PINNED),
            "manifest_file_counts": manifest_counts,
            "requirements": sorted(design_fr),
            "use_cases": sorted(design_uc),
            "database_activity": "NOT_RUN",
        })
