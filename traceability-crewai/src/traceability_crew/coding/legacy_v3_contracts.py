"""Author-written implementation contracts for the audited local Code Agent.

This module describes work; it does not supply generated business implementations.
The accepted Design package remains the source of business requirements.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


DESIGN_VERSION = "20261019_coding_readiness_v3_r001"
PACKAGE_NAME = "traceability_app"


@dataclass(frozen=True)
class GenerationTask:
    """A bounded Python module task, with externally checkable obligations."""

    name: str
    module: str
    requirements: tuple[str, ...]
    use_cases: tuple[str, ...]
    functions: tuple[str, ...]
    signatures: tuple[str, ...]
    dependencies: tuple[str, ...]
    instructions: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


COMMON_API = """
Imports from .common only:
DomainError(code: str, message: str = "") with .code and .message.
Repository protocol: get(table: str, keys: dict) -> dict | None;
find(table: str, filters: dict | None = None) -> list[dict];
insert(table: str, row: dict) -> dict, returning the FULL stored row including any generated ts_id;
update(table: str, keys: dict, changes: dict) -> dict, returning the FULL resulting row;
transaction() -> context manager, commits on normal exit, rolls back on any exception.
fail(code: str, message: str = ""); ensure(condition, code="INVALID_INPUT", message="");
require_fields(request: dict, names) -> None (checks presence only);
reject_unknown(request: dict, allowed) -> None;
validate_text(value, name: str, max_length=None, nullable=False) -> str | None
  (allows empty strings; enforce nonempty only for source-required identifiers/factory fields).
now(clock=None) -> datetime (UTC default, injected clock must return datetime).
new_id(id_factory=None) -> str (UUID4 by default, nonempty at most 64 characters).
There is NO text, reference, opaque_id, MISSING sentinel, validate_input or other helper.
Check reference rows explicitly with repo.get/find and ensure(row is not None,"INVALID_REFERENCE",...).
All repo reads return copies. They do not imply writes or database access at import.
Only application services own transactions. Policy functions never commit or begin them.
""".strip()


TASKS: tuple[GenerationTask, ...] = (
    GenerationTask(
        "values", "values.py", ("REQ-001", "REQ-003", "REQ-024"),
        ("UC-categorize-artifact", "UC-add-trace-evidence"),
        ("categorize_artifact", "capture_structured_timestamp", "validate_timestamp"),
        (
            "categorize_artifact(value) -> str",
            "validate_timestamp(year, month, day, hour, minute) -> dict",
            "capture_structured_timestamp(clock=None) -> dict",
        ), (),
        "Define ARTIFACT_TYPES (all eight exact strings), LINK_KINDS (seven exact strings), "
        "TRACE_STATUSES (PROPOSED, VALID, BROKEN, OBSOLETE) as immutable tuples. "
        "categorize_artifact rejects missing/NULL/invalid/non-string type with INVALID_TYPE and returns exact literal. "
        "validate_timestamp rejects bool/non-int components, checks Gregorian year 1..9999, month 1..12, valid day including leap years, "
        "hour 0..23, minute 0..59; errors INVALID_YEAR/MONTH/DAY/HOUR/MINUTE respectively. "
        "Return only physical column names {'Year':year,'Month':month,'Day':day,'Hour':hour,'Minute':minute}. "
        "capture_structured_timestamp calls injected zero-argument clock or datetime.now, then validates the components; "
        "it never inserts a timestamp and never silently substitutes an invalid supplied clock.",
    ),
    GenerationTask(
        "artifact_policy", "artifact_policy.py",
        ("REQ-008", "REQ-016", "REQ-017", "REQ-018", "REQ-019", "REQ-020", "REQ-021"),
        ("UC-create-artifact", "UC-categorize-artifact"),
        ("artifact_record", "requirement_metadata", "model_metadata", "code_metadata", "test_metadata", "hardware_metadata", "document_metadata", "ArtifactFactory.create"),
        (
            "artifact_record(request: dict, artifact_type_id: int) -> dict",
            "requirement_metadata(artifact_id: str, value=None) -> dict",
            "model_metadata(artifact_id: str, value=None) -> dict",
            "code_metadata(artifact_id: str, value=None) -> dict",
            "test_metadata(artifact_id: str, value=None) -> dict",
            "hardware_metadata(artifact_id: str, name: str, value=None) -> dict",
            "document_metadata(artifact_id: str, value=None) -> dict",
            "ArtifactFactory.create(artifactId, name, versionId, type) -> ArtifactDraft",
        ), ("values.py",),
        "Implement VersionDraft(versionId) and an ArtifactDraft dataclass carrying artifactId,name,versionId,type, "
        "initial_version:VersionDraft and optional locationURI/description. "
        "Provide RequirementArtifact, ModelArtifact, CodeArtifact, TestArtifact, HardwareArtifact, DocumentArtifact and GenericArtifact "
        "draft subclasses (dataclasses are acceptable). ArtifactFactory.create is @staticmethod with EXACT four args; "
        "validate type and nonempty artifactId/name/versionId, construct initial_version with the same explicit versionId, "
        "dispatch six concrete classes and GenericArtifact for the two remaining types. "
        "No factory persistence, URI parameter or timestamp parameter. artifact_record validates and maps artifactId->artifact_id, "
        "name->Name(max120), locationUri->location_uri(max255), optional nullable freeform description, supplied integer type ID resolved from an existing lookup; do not impose a sign restriction. "
        "Each subtype function validates/preserves nullable freeform text and returns its physical row with artifact_id. "
        "Lengths: priority20,modeling_tool80,language50,test_type50,part_number80,file_format30. "
        "Hardware must also include non-NULL name(max120) copied from base name. Preserve empty strings and NULL distinctly; "
        "never introduce metadata enums or conditional requiredness. Import categorize_artifact from .values.",
    ),
    GenerationTask(
        "rule_policy", "rule_policy.py", ("REQ-006", "REQ-007", "REQ-042", "REQ-043", "REQ-044"),
        ("UC-define-traceability-rules", "UC-validate-trace-links"),
        ("load_traceability_rule", "TraceabilityRule.isLinkValid", "rule_description", "permitted_kind_ids", "applicable_type_ids"),
        (
            "load_traceability_rule(repo, rule_id: str, candidate_kind: str) -> TraceabilityRule",
            "TraceabilityRule.isLinkValid(self, source: dict, target: dict) -> bool",
            "rule_description(value=None) -> str | None",
            "permitted_kind_ids(repo, values) -> list[int]",
            "applicable_type_ids(repo, values) -> list[int]",
        ), ("values.py",),
        "Use a frozen dataclass TraceabilityRule(rule_id:str,candidateKind:str,permittedLinkKinds:frozenset[str],applicableArtifactTypes:frozenset[int]). "
        "isLinkValid takes EXACTLY source,target (no kind/link argument). Source/target are reconstructed Artifact record dicts with "
        "artifact_type_id; return false for NULL endpoints, forbidden candidate or either endpoint type absent from rule-wide type set; "
        "return actual bool true only if all hold. load_traceability_rule reads existing rule, kind junction and type junction, "
        "resolves kind IDs to exact literals and binds request-scoped candidateKind; do not infer kind from endpoints or mutate global rule state. "
        "rule_description preserves nullable unlimited freeform text including empty string. permitted_kind_ids/applicable_type_ids require "
        "list arrays of existing integer IDs (reject bool and enum strings; no sign restriction), validate every reference before writes and deduplicate "
        "in input order; do not invent nonempty-array requirement. No rule creation transaction here.",
    ),
    GenerationTask(
        "link_policy", "link_policy.py", ("REQ-002", "REQ-005", "REQ-012", "REQ-013"),
        ("UC-manage-traceability-links", "UC-validate-trace-links"),
        ("assign_trace_status", "trace_link_endpoints", "resolve_link_kind", "resolve_trace_status"),
        (
            "assign_trace_status(repo, is_valid: bool) -> int",
            "trace_link_endpoints(repo, source_id, target_id) -> tuple[dict, dict]",
            "resolve_link_kind(repo, value) -> int",
            "resolve_trace_status(repo, value) -> int",
        ), ("values.py",),
        "trace_link_endpoints validates nonempty max64 string IDs and loads both existing artifact rows as distinct source/target positions; "
        "same ID is allowed (no invented anti-self-link policy). resolve_link_kind checks exact LINK_KINDS and resolves kind_name "
        "through trace_link_kind to link_kind_id, no arithmetic or fixed ID assumption. resolve_trace_status checks exact TRACE_STATUSES "
        "and resolves status_name through trace_status to trace_status_id. Invalid enum/NULL must fail, no case conversion or NULL default. "
        "assign_trace_status requires actual bool, chooses VALID/BROKEN and resolves existing ID; this policy function never updates storage. "
        "Use DomainError INVALID_INPUT/INVALID_REFERENCE consistently. Parallel endpoint/kind combinations remain valid independent links.",
    ),
    GenerationTask(
        "stakeholder_policy", "stakeholder_policy.py", ("REQ-004", "REQ-010"),
        ("UC-associate-stakeholders",),
        ("validate_requirement_stakeholders", "unique_stakeholder_associations"),
        (
            "validate_requirement_stakeholders(repo, requirement_id, stakeholder_ids) -> list[str]",
            "unique_stakeholder_associations(repo, requirement_id: str, stakeholder_ids: list[str]) -> tuple[list[str], list[str]]",
        ), (),
        "validate_requirement_stakeholders validates max64 string requirement ID and list of max64 nonempty stakeholder IDs, "
        "loads artifact_requirement (not only artifact), verifies every stakeholder exists, deduplicates request IDs in input order. "
        "No invented nonempty list requirement. unique_stakeholder_associations reads req_stakeholder_junction for req_artifact_id "
        "and returns (missing_ids, already_associated_ids) preserving request order. Multiple stakeholders are supported; "
        "stakeholders are records, not artifacts. No writes or transactions in these policy functions.",
    ),
    GenerationTask(
        "evidence_policy", "evidence_policy.py", ("REQ-036", "REQ-037", "REQ-038", "REQ-039"),
        ("UC-add-trace-evidence",),
        ("evidence_rationale", "evidence_justification", "evidence_notes", "recorded_at_timestamp"),
        (
            "evidence_rationale(value=None) -> str | None",
            "evidence_justification(repo, trace_link_id, rationale=None) -> dict",
            "evidence_notes(value=None) -> str | None",
            "recorded_at_timestamp(repo, clock=None) -> int",
        ), ("values.py",),
        "evidence_rationale/evidence_notes validate optional nullable unlimited freeform text; preserve empty string without stripping. "
        "evidence_justification validates max64 nonempty trace_link_id, verifies existing traceability_link, validates rationale "
        "and returns physical {'trace_link_id':..., 'rationale':...} evidence context. Link creation itself does not store justification. "
        "recorded_at_timestamp calls capture_structured_timestamp(clock), repo.insert('structured_timestamp',row) and returns "
        "generated ts_id; reject missing/non-int/bool generated ID as PERSISTENCE_FAILURE. Called inside owning application's transaction, "
        "never opens its own transaction. Reuse it for version/edit server timestamps without changing the dedicated recording responsibility.",
    ),
    GenerationTask(
        "artifacts", "artifacts.py", ("REQ-009",),
        ("UC-create-artifact", "UC-categorize-artifact", "UC-manage-artifact-versions"),
        ("createArtifact", "create_artifact_version"),
        (
            "createArtifact(repo, request: dict, *, clock=None, id_factory=None) -> dict",
            "create_artifact_version(repo, request: dict, *, clock=None, id_factory=None) -> dict",
        ), ("values.py", "artifact_policy.py", "evidence_policy.py"),
        "createArtifact accepts exact UC request fields, rejects unknown fields, calls four-argument ArtifactFactory.create; "
        "validate creator, no existing artifact (existing different type -> TYPE_IMMUTABLE; otherwise ID_CONFLICT), initial version uniqueness. "
        "Resolve exact type literal using artifact_type.type_name; no hardcoded numeric ID. In ONE transaction insert artifact base, "
        "matching subtype (none for SIMULATION_OUTPUT/INTERFACE_DEFINITION), server timestamp and initial artifact_version with "
        "explicit request versionId, creator and NULL change_comment. Apply URI/description to request-local draft before writing. "
        "Return exactly artifactId,versionId after commit. create_artifact_version validates existing artifact+creator, nullable freeform "
        "change_comment, generates UUID4 opaque version_id, checks collision; transaction inserts timestamp then version; return exactly "
        "version_id,change_comment,ts_created_at,created_by_stakeholder_id. No caller version_id/timestamp fields in that UC. "
        "Call subtype functions from .artifact_policy, recorded_at_timestamp from .evidence_policy. "
        "Unexpected storage exceptions translate to DomainError('PERSISTENCE_FAILURE') after rollback, never before context exit.",
    ),
    GenerationTask(
        "links", "links.py", ("REQ-011", "REQ-015"),
        ("UC-manage-traceability-links", "UC-validate-trace-links"),
        ("CreateTraceabilityLink", "validateTraceLink"),
        (
            "CreateTraceabilityLink(repo, request: dict, *, clock=None, id_factory=None) -> dict",
            "validateTraceLink(repo, request: dict, *, clock=None, id_factory=None) -> dict",
        ), ("values.py", "link_policy.py", "rule_policy.py"),
        "CreateTraceabilityLink accepts sourceArtifactId,targetArtifactId,linkKind and optional traceStatus only. "
        "Only omitted traceStatus defaults PROPOSED; explicit NULL invalid. Load endpoints, resolve kind/status via .link_policy, "
        "generate max64 opaque linkId, check ID collision but never reject repeated endpoint/kind tuple or self-links. "
        "Transaction inserts physical traceability_link; return exactly {'linkId':...} after commit. "
        "validateTraceLink accepts link_id,rule_id only, loads link/endpoints and resolves kind literal, loads request-scoped rule "
        "via load_traceability_rule; call rule.isLinkValid(source,target) once. assign_trace_status returns VALID/BROKEN ID; "
        "transaction updates same existing link trace_status_id, retaining link even when false. Return exactly {'is_valid':bool}. "
        "Both services rollback errors before returning; wrap unexpected storage errors PERSISTENCE_FAILURE.",
    ),
    GenerationTask(
        "stakeholders", "stakeholders.py", ("REQ-023", "REQ-045"),
        ("UC-create-stakeholder", "UC-query-stakeholders", "UC-update-stakeholder", "UC-associate-stakeholders"),
        ("createStakeholder", "queryStakeholders", "updateStakeholder", "associate_stakeholders"),
        (
            "createStakeholder(repo, request: dict, *, clock=None, id_factory=None) -> dict",
            "queryStakeholders(repo, request: dict, *, clock=None, id_factory=None) -> dict",
            "updateStakeholder(repo, request: dict, *, clock=None, id_factory=None) -> dict",
            "associate_stakeholders(repo, request: dict, *, clock=None, id_factory=None) -> dict",
        ), ("stakeholder_policy.py",),
        "createStakeholder accepts six exact fields, requires nonempty stakeholder_id(max64), name(non-NULL max100; empty allowed), "
        "optional nullable title100,role80,affiliation120,contact_id100. Preserve text. Check ID uniqueness and non-NULL contact "
        "uniqueness; multiple NULL contacts allowed. Transaction insert then complete six-field response. "
        "queryStakeholders accepts only optional stakeholder_id; explicit NULL invalid; omission means all; returns "
        "{'stakeholders':[complete six-field records sorted by stakeholder_id]}; unmatched filter -> empty list, no writes. "
        "updateStakeholder uses immutable stakeholder_id locator and at least one supplied editable field; no empty patch/unknown fields. "
        "Omitted fields unchanged; explicit NULL clears nullable fields but name NULL rejected; empty strings preserved. "
        "Check contact uniqueness excluding same ID. Transaction updates only supplied columns, never deletes/reinserts; return six fields. "
        "Errors NOT_FOUND,ID_CONFLICT,CONTACT_CONFLICT,INVALID_INPUT,INVALID_REFERENCE,PERSISTENCE_FAILURE. "
        "associate_stakeholders calls both .stakeholder_policy functions, validates all before writes, transaction inserts only missing "
        "junction rows, preserving existing; return exactly status ('partial_success' if any already existed else 'success'), "
        "message(string explaining result), associated_stakeholders (the requested unique IDs now associated). "
        "Unexpected failures wrap PERSISTENCE_FAILURE after rollback; no GUI/login/role enum/deletion.",
    ),
    GenerationTask(
        "evidence", "evidence.py", ("REQ-014", "REQ-040"),
        ("UC-add-trace-evidence", "UC-modify-trace-evidence"),
        ("addTraceEvidence", "modifyTraceEvidence"),
        (
            "addTraceEvidence(repo, request: dict, *, clock=None, id_factory=None) -> dict",
            "modifyTraceEvidence(repo, request: dict, *, clock=None, id_factory=None) -> dict",
        ), ("evidence_policy.py",),
        "addTraceEvidence accepts trace_link_id,created_by_stakeholder_id plus optional nullable rationale/notes only. "
        "Call evidence_justification and evidence_notes; verify explicit creator. Generate opaque max64 evidence_id and check collision. "
        "An evidence ID collision is PERSISTENCE_FAILURE (the accepted evidence UC persistence error), not ID_CONFLICT. "
        "ONE transaction inserts server timestamp and trace_evidence with both modification fields NULL; return only evidence_id. "
        "modifyTraceEvidence accepts evidence_id,modified_by_stakeholder_id plus at least one PRESENT rationale/notes. "
        "Reject unknown fields, empty editable patch, identity/link/creator/recorded-time changes, NULL modifier and missing refs. "
        "Omission preserves stored text, NULL clears, empty string preserved. An equal-value edit still refreshes latest attribution. "
        "ONE transaction inserts server timestamp and updates only supplied rationale/notes plus modifier+ts_modified_at TOGETHER. "
        "Return exactly evidence_id,resulting rationale,resulting notes,modified_by_stakeholder_id,ts_modified_at after commit. "
        "Creator/link/recorded time preserved; no history table. Rollback keeps old text+attribution and removes new timestamp. "
        "Use recorded_at_timestamp for timestamp insertion, NOT new timestamp columns. Missing evidence NOT_FOUND, "
        "missing modifier INVALID_REFERENCE, unexpected storage failures PERSISTENCE_FAILURE.",
    ),
    GenerationTask(
        "rules", "rules.py", ("REQ-041",),
        ("UC-define-traceability-rules",), ("createTraceabilityRule",),
        ("createTraceabilityRule(repo, request: dict, *, clock=None, id_factory=None) -> dict",),
        ("rule_policy.py",),
        "Accept only required permitted_link_kinds and applicable_artifact_types plus optional nullable rule_description. "
        "Use .rule_policy for description and existing integer lookup IDs; never accept enum strings or bools, no nonempty-array rule. "
        "Generate UUID4 opaque rule_id (no UML prefix) and check unique. ONE transaction inserts traceability_rule then "
        "distinct rule_allowed_link_kind_junction(rule_id,link_kind_id) and trace_rule_artifacttype_junction(rule_id,artifact_type_id) rows. "
        "Return exactly {'rule_id':...} after commit. NULL/omitted description ->NULL, empty string preserved. "
        "On collision ID_CONFLICT, invalid lookup INVALID_REFERENCE; all related inserts rollback on failure; "
        "unexpected failures ->PERSISTENCE_FAILURE after rollback. No SQL execution agent or Test Agent implementation.",
    ),
)


FR_FUNCTIONS = {
    "REQ-001": ("values.py", "categorize_artifact"),
    "REQ-002": ("link_policy.py", "assign_trace_status"),
    "REQ-003": ("values.py", "capture_structured_timestamp"),
    "REQ-004": ("stakeholder_policy.py", "validate_requirement_stakeholders"),
    "REQ-005": ("link_policy.py", "trace_link_endpoints"),
    "REQ-006": ("rule_policy.py", "load_traceability_rule"),
    "REQ-007": ("rule_policy.py", "TraceabilityRule.isLinkValid"),
    "REQ-008": ("artifact_policy.py", "artifact_record"),
    "REQ-009": ("artifacts.py", "create_artifact_version"),
    "REQ-010": ("stakeholder_policy.py", "unique_stakeholder_associations"),
    "REQ-011": ("links.py", "CreateTraceabilityLink"),
    "REQ-012": ("link_policy.py", "resolve_link_kind"),
    "REQ-013": ("link_policy.py", "resolve_trace_status"),
    "REQ-014": ("evidence.py", "addTraceEvidence"),
    "REQ-015": ("links.py", "validateTraceLink"),
    "REQ-016": ("artifact_policy.py", "requirement_metadata"),
    "REQ-017": ("artifact_policy.py", "model_metadata"),
    "REQ-018": ("artifact_policy.py", "code_metadata"),
    "REQ-019": ("artifact_policy.py", "test_metadata"),
    "REQ-020": ("artifact_policy.py", "hardware_metadata"),
    "REQ-021": ("artifact_policy.py", "document_metadata"),
    "REQ-023": ("stakeholders.py", "createStakeholder"),
    "REQ-024": ("values.py", "validate_timestamp"),
    "REQ-036": ("evidence_policy.py", "evidence_rationale"),
    "REQ-037": ("evidence_policy.py", "evidence_justification"),
    "REQ-038": ("evidence_policy.py", "evidence_notes"),
    "REQ-039": ("evidence_policy.py", "recorded_at_timestamp"),
    "REQ-040": ("evidence.py", "modifyTraceEvidence"),
    "REQ-041": ("rules.py", "createTraceabilityRule"),
    "REQ-042": ("rule_policy.py", "rule_description"),
    "REQ-043": ("rule_policy.py", "permitted_kind_ids"),
    "REQ-044": ("rule_policy.py", "applicable_type_ids"),
    "REQ-045": ("stakeholders.py", "associate_stakeholders"),
}


UC_FUNCTIONS = {
    "UC-create-artifact": ("artifacts.py", "createArtifact"),
    "UC-categorize-artifact": ("artifacts.py", "createArtifact"),
    "UC-manage-traceability-links": ("links.py", "CreateTraceabilityLink"),
    "UC-validate-trace-links": ("links.py", "validateTraceLink"),
    "UC-associate-stakeholders": ("stakeholders.py", "associate_stakeholders"),
    "UC-add-trace-evidence": ("evidence.py", "addTraceEvidence"),
    "UC-manage-artifact-versions": ("artifacts.py", "create_artifact_version"),
    "UC-define-traceability-rules": ("rules.py", "createTraceabilityRule"),
    "UC-create-stakeholder": ("stakeholders.py", "createStakeholder"),
    "UC-query-stakeholders": ("stakeholders.py", "queryStakeholders"),
    "UC-update-stakeholder": ("stakeholders.py", "updateStakeholder"),
    "UC-modify-trace-evidence": ("evidence.py", "modifyTraceEvidence"),
}


SERVICE_MAP = {
    "create_artifact": ("artifacts", "createArtifact"),
    "create_traceability_link": ("links", "CreateTraceabilityLink"),
    "validate_trace_link": ("links", "validateTraceLink"),
    "associate_stakeholders": ("stakeholders", "associate_stakeholders"),
    "add_trace_evidence": ("evidence", "addTraceEvidence"),
    "create_artifact_version": ("artifacts", "create_artifact_version"),
    "create_traceability_rule": ("rules", "createTraceabilityRule"),
    "create_stakeholder": ("stakeholders", "createStakeholder"),
    "query_stakeholders": ("stakeholders", "queryStakeholders"),
    "update_stakeholder": ("stakeholders", "updateStakeholder"),
    "modify_trace_evidence": ("evidence", "modifyTraceEvidence"),
}


def task_by_name(name: str) -> GenerationTask:
    return next(task for task in TASKS if task.name == name)


def validate_task_coverage(handoff: dict) -> None:
    """Fail before model invocation if this implementation plan omits Design IDs."""
    requirements = {row["requirement_id"] for row in handoff["requirements"]}
    use_cases = {row["id"] for row in handoff["use_cases"]}
    if set(FR_FUNCTIONS) != requirements or len(set(FR_FUNCTIONS.values())) != len(requirements):
        raise ValueError("The dedicated FR function map must cover every Design FR exactly once")
    if set(UC_FUNCTIONS) != use_cases:
        raise ValueError("The operation map must cover every Design use case")
    modules = {task.module for task in TASKS}
    for task in TASKS:
        if not set(task.requirements) <= requirements or not set(task.use_cases) <= use_cases:
            raise ValueError(f"Unknown Design ID in task {task.name}")
        if not set(task.dependencies) <= modules:
            raise ValueError(f"Unknown dependency in task {task.name}")


def build_tasks(handoff: dict) -> list[dict[str, Any]]:
    """Return serializable bounded tasks; no model call or generated code here."""
    validate_task_coverage(handoff)
    result = []
    for task in TASKS:
        item = task.to_dict()
        item["id"] = task.name
        item["expected_functions"] = list(task.functions)
        item["path"] = f"{PACKAGE_NAME}/{task.module}"
        result.append(item)
    return result
