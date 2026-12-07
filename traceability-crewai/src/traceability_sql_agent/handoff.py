"""Code-delivery adapter: produce the accepted Design request without imports.

This adapter consumes frozen Code Agent artifacts, not its generation modules.
It neither regenerates SQL nor imports the legacy CrewAI package.
"""

from uuid import uuid4

from .baseline import AcceptedBaseline, DDL_SHA256, DESIGN_SHA256, SCRIPT_REFERENCE
from .contracts import SQLExecutionRequest, TargetProfile


def prepare_request(baseline: AcceptedBaseline, request_id: str | None = None) -> SQLExecutionRequest:
    baseline.verify()
    profile = TargetProfile()
    return SQLExecutionRequest(
        request_id=request_id or ("sql-" + uuid4().hex),
        operation="PROVISION_EMPTY_SCHEMA",
        target_profile_reference=profile.reference,
        database_name=profile.database,
        script_reference=SCRIPT_REFERENCE,
        script_sha256=DDL_SHA256,
        design_sha256=DESIGN_SHA256,
    )
