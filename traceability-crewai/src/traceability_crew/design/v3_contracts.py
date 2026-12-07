"""Pure Design-only contract migration from preserved r006 to the approved v3 scope.

No functions in this module connect to a database, generate executable SQL,
generate application code, or alter source evidence.  Candidate transformations
are author-prepared and are recorded separately from fresh local Agent output.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from traceability_crew.design.revision import data_dictionary, storage_mapping


CONTRACT_VERSION = "design.coding_readiness.20261019.v3"
DECISION_ID = "DECISION-20261019"
NEW_USE_CASE_IDS = (
    "UC-create-stakeholder", "UC-query-stakeholders", "UC-update-stakeholder",
    "UC-modify-trace-evidence",
)
APPROVED_DECISIONS = {
    "id": DECISION_ID,
    "authority": "Project owner selections 1A/2A/3A/4B/5B/6A/7A and subsequent authorization of Design steps 1-3 in this conversation",
    "approval_scope": "Design Agent and Design Outputs revision only; stop before Code Agent implementation, business-code generation, DDL generation or any database operation",
    "requirements": "All original 33 functional requirements receive complete design coverage; REQ-023 and REQ-040 are no longer deferred",
    "stakeholder": "Create, query and update stakeholders; stable stakeholder_id; no delete operation",
    "evidence": "Edit rationale and notes only; preserve identity, link, creator and recorded timestamp; track latest modifier and modification timestamp, without full modification history",
    "use_case_scope": "Retain the original eight use cases and add four explicitly approved Design-derived use cases",
    "partial_requirements": {},
    "code_agent": "Future stage: one identifiable function per FR, shared helpers allowed; function comments and full requirement/function/use-case/table traceability",
    "sql_agent": "Future stage: separate SQL execution collaboration Agent, not SQL Server Agent job scheduling",
    "sql_server": "Microsoft SQL Server is the future target; offline implementation precedes environment setup and live integration",
    "initialization": "Verify newly created tables are empty before a separate fixed-enumeration initialization; business test data is isolated",
    "ui": "Maintain and synchronize UI specifications only; no runnable web or desktop frontend in the current scope",
    "prior_policies_retained": ["Optional creation metadata", "Gregorian year 1-9999", "Initial omitted link status PROPOSED", "Immutable Artifact category", "Parallel links allowed with distinct server-generated link identities", "Own-group scope"],
    "technical_clarifications": [
        "On update, omitted editable fields preserve stored values; explicit NULL clears nullable editable fields; name cannot be NULL; at least one editable field must be present",
        "An evidence edit requires an explicit existing modifier stakeholder ID and server-generated structured timestamp; both modifier fields begin NULL and are assigned atomically on every accepted edit",
        "Stakeholder contact_id is unique among non-NULL values; multiple NULL values are allowed; no new email syntax or case-normalization rule",
        "Query optionally filters by exact stakeholder_id; an omitted filter returns all stakeholders ordered by stakeholder_id; no match returns an empty array",
    ],
    "supersedes": {"DECISION-20261016": ["eight-use-case-only scope", "partial coverage of REQ-023", "partial coverage of REQ-040", "SQLite as primary target"]},
}


def _field(name: str, kind: str, required: bool, nullable: bool, fmt: str) -> dict:
    return {"name": name, "type": kind, "required": required, "nullable": nullable, "format": fmt}


def _string(name: str, length: int, required: bool = True, nullable: bool = False) -> dict:
    return _field(name, "string", required, nullable, f"String, maximum {length} characters; no additional character-set restriction")


def _text(name: str, required: bool = False) -> dict:
    return _field(name, "string", required, True, "Free-form text; no source maximum length or character-set restriction")


STAKEHOLDER_FIELDS = (
    ("stakeholder_id", 64), ("name", 100), ("title", 100),
    ("role", 80), ("affiliation", 120), ("contact_id", 100),
)


def _stakeholder_outputs() -> list[dict]:
    return [_string(name, length, True, name not in {"stakeholder_id", "name"}) for name, length in STAKEHOLDER_FIELDS]


def _new_case(ident: str, name: str, inputs: list[dict], outputs: list[dict], method: str,
              path: str, operation: str, flow: list[str], changes: list[str], errors: list[dict], reqs: list[str]) -> dict:
    return {
        "id": ident, "name": name, "summary": " ".join(changes), "preconditions": [],
        "inputs": inputs, "outputs": outputs, "main_flow": flow, "alternate_flows": [],
        "errors": errors, "state_changes": changes,
        "service": {"operation": operation, "method": method, "path": path,
                    "request_fields": [f["name"] for f in inputs], "response_fields": [f["name"] for f in outputs],
                    "errors": [e["response"] for e in errors]},
        "ui": {"view": name + " View", "actions": [name], "fields": [f["name"] for f in inputs]},
        "source_ids": reqs,
        "decisions": [{"choice": "Add this bounded workflow to complete an existing functional requirement", "rationale": "Project owner approved the precise workflow scope; this does not alter the original requirement text or claim a new instructor mandate", "alternative": "Retain the historical partial coverage, superseded by the project owner's current decision", "basis": "user-approved"}],
        "design_extension": {"decision_id": DECISION_ID, "origin": "author-prepared candidate for local Design Agent refinement", "upstream_use_case": False},
    }


def new_use_cases() -> list[dict]:
    """Return exact candidates for the four approved additional workflows."""
    invalid = {"condition": "Missing required field, invalid type/length, unknown field, or explicit NULL for a non-nullable field", "response": "400 Bad Request / INVALID_INPUT; no committed change"}
    conflict = {"condition": "Duplicate stakeholder_id on creation or duplicate non-NULL contact_id on create/update", "response": "409 Conflict / ID_CONFLICT or CONTACT_CONFLICT; no committed change"}
    failure = {"condition": "Any persistence failure", "response": "500 Internal Server Error / PERSISTENCE_FAILURE; roll back the entire write"}
    create = _new_case(NEW_USE_CASE_IDS[0], "Create Stakeholder",
        [_string(n, size, n in {"stakeholder_id", "name"}, n not in {"stakeholder_id", "name"}) for n, size in STAKEHOLDER_FIELDS],
        _stakeholder_outputs(), "POST", "/api/stakeholders", "createStakeholder", [
            "Receive caller-supplied nonempty stakeholder_id and non-NULL name plus optional title, role, affiliation and contact_id; reject unknown fields and invalid presence/type/length; impose no new identifier regex or role vocabulary.",
            "Validate stakeholder_id primary-key uniqueness and contact_id uniqueness among non-NULL values. Preserve supplied text including an empty string; omitted or explicit NULL optional values become NULL. Multiple NULL contact IDs are allowed.",
            "Begin one transaction, insert one stakeholder row and commit. On any key/contact conflict or storage failure roll back; return no success response.",
            "After commit return all six persisted fields, including nullable fields. stakeholder_id becomes immutable and no deletion workflow is added.",
        ], ["One stakeholder row is added with the caller-supplied stable unique stakeholder_id."], [invalid, conflict, failure], ["REQ-023"])
    create["preconditions"] = ["The stakeholder persistence store is accessible; the selected stable stakeholder_id is not already in use."]
    create["inputs"][0]["format"] += "; stakeholder identity must be nonempty"
    create["outputs"][0]["format"] += "; stakeholder identity must be nonempty"
    query = _new_case(NEW_USE_CASE_IDS[1], "Query Stakeholders",
        [_string("stakeholder_id", 64, False, False)],
        [_field("stakeholders", "array<object>", True, False, "Array of stakeholder records with stakeholder_id:String(64), name:String(100), nullable title:String(100), role:String(80), affiliation:String(120), contact_id:String(100); every record includes all six fields")],
        "GET", "/api/stakeholders", "queryStakeholders", [
            "Validate the optional exact stakeholder_id filter; omission selects all rows, explicit NULL is invalid, and no substring/name search or extra pagination policy is introduced.",
            "The application service reads through its persistence adapter; select the matching stakeholder or all stakeholders and order returned records by stakeholder_id ascending.",
            "Return stakeholders as an array of complete six-field records, preserving nullable values. Return an empty array for no match or an empty table. Perform no writes.",
        ], ["No persistent state changes; stakeholder records are returned in stakeholder_id order."],
        [invalid, {"condition": "Any read failure", "response": "500 Internal Server Error / PERSISTENCE_FAILURE; return no successful result"}], ["REQ-023"])
    query["preconditions"] = ["The stakeholder persistence store is readable; an empty table is valid and yields an empty result."]
    update = _new_case(NEW_USE_CASE_IDS[2], "Update Stakeholder",
        [_string("stakeholder_id", 64)] + [_string(n, size, False, n != "name") for n, size in STAKEHOLDER_FIELDS if n != "stakeholder_id"],
        _stakeholder_outputs(), "PATCH", "/api/stakeholders/{stakeholder_id}", "updateStakeholder", [
            "Use stakeholder_id only as the immutable record locator. Require at least one present editable field among name, title, role, affiliation and contact_id; reject unknown fields and a mismatching body/path identity.",
            "Validate supplied types and source lengths. Omitted fields preserve their stored values; explicit NULL clears title, role, affiliation or contact_id, but NULL name is rejected; supplied empty strings are preserved.",
            "Load the existing stakeholder and reject a missing identity. Enforce contact_id uniqueness among non-NULL values excluding the same record; multiple NULL contact IDs are permitted.",
            "Begin one transaction, update only the supplied editable columns and commit; roll back on conflict or any failure. Never modify stakeholder_id or delete/reinsert the row; existing creator, modifier and requirement-association foreign keys remain intact.",
            "After commit return the complete six-field stored record with unchanged stakeholder_id.",
        ], ["The selected stakeholder's supplied editable values change; identity and all referencing rows remain unchanged."],
        [invalid, {"condition": "stakeholder_id does not exist", "response": "404 Not Found / NOT_FOUND; no committed change"}, conflict, failure], ["REQ-023"])
    update["alternate_flows"] = [{"condition": "A nullable editable field is explicitly NULL", "steps": ["Clear only that column; omitted editable columns remain unchanged."]}]
    update["preconditions"] = ["The identified stakeholder exists and the persistence adapter can atomically update its mutable attributes while preserving identity and references."]
    evidence = _new_case(NEW_USE_CASE_IDS[3], "Modify Trace Evidence",
        [_string("evidence_id", 64), _text("rationale"), _text("notes"), _string("modified_by_stakeholder_id", 64)],
        [_string("evidence_id", 64), _text("rationale", True), _text("notes", True), _string("modified_by_stakeholder_id", 64),
         _field("ts_modified_at", "integer", True, False, "Integer value referencing structured_timestamp.ts_id")],
        "PATCH", "/api/traceability/evidence/{evidence_id}", "modifyTraceEvidence", [
            "Use evidence_id as the immutable locator; require an explicit existing modified_by_stakeholder_id and at least one present editable field rationale or notes. Reject unknown fields, mismatching body/path identity, and any attempted change to evidence identity, trace_link_id, created_by_stakeholder_id or ts_recorded_at.",
            "Load the evidence and modifier through the persistence adapter. Reject missing evidence, unknown modifier, invalid types or NULL modifier before writing; no login or permission model is invented.",
            "For rationale and notes, omission preserves the stored value and explicit NULL clears it. Preserve supplied free-form text including an empty string. A valid supplied value equal to its old value is still an accepted edit and refreshes latest modification attribution.",
            "Begin one transaction and generate a server structured timestamp satisfying the existing Gregorian year 1-9999 contract. Insert its structured_timestamp row; update only the supplied rationale/notes and assign modified_by_stakeholder_id plus ts_modified_at together.",
            "Commit the timestamp and evidence update atomically; only then return evidence_id, resulting rationale/notes and both non-NULL latest modification fields. On any failure roll back both writes and preserve all previous values and attribution.",
        ], ["Only rationale, notes and the latest modifier/timestamp pair may change on the existing evidence row; creator, recorded timestamp, link and identity are immutable; no modification-history table is added."],
        [invalid, {"condition": "evidence_id does not exist", "response": "404 Not Found / NOT_FOUND; no committed change"},
         {"condition": "modified_by_stakeholder_id does not reference an existing stakeholder", "response": "400 Bad Request / INVALID_REFERENCE; no committed change"}, failure], ["REQ-040"])
    evidence["preconditions"] = ["The selected evidence and explicit modifier stakeholder exist; the persistence adapter can insert a timestamp and update evidence in one transaction."]
    evidence["alternate_flows"] = [{"condition": "rationale or notes is explicitly NULL", "steps": ["Clear that supplied editable field; retain any omitted field and assign the new modifier/timestamp pair within the same atomic edit."]}]
    return [create, query, update, evidence]


def _add_metadata(case: dict, original_inputs: dict) -> None:
    """Expose required metadata without inventing a security/identity model."""
    source = next((u for u in original_inputs.get("use_cases", []) if u.get("design_input_id") == case["id"]), None)
    case["actors"] = ["System User"]
    case["trigger"] = "A System User invokes " + case["service"]["operation"] + " with the inputs in this use case's service contract."
    case["postconditions"] = {
        "success": list(case["state_changes"]) + (["The read result is returned; no state is changed."] if case["id"] == "UC-query-stakeholders" else ["All writes for this operation are committed before its successful response is returned."]),
        "failure": ["Validation/reference failures make no persistent changes; persistence failures roll back every write owned by this operation and no successful response is returned."],
    }
    case["metadata_provenance"] = {
        "actors": "inferred: System User is the supplied upstream inferred actor; no new role or access policy is asserted",
        "trigger": "derived from the existing service operation and input contract",
        "postconditions": "derived from the detailed flow, state changes and transaction/rollback rules",
        "scope": "upstream use case retained" if source else "user-approved extension of existing functional requirements under " + DECISION_ID,
    }
    if case["id"] == "UC-query-stakeholders":
        case["postconditions"]["failure"] = ["Read failure returns an error; no data is changed."]


def _revise_tests(revised: dict, changes: list[dict]) -> None:
    for test in revised["tests"]:
        req = test["requirement_id"]
        if req == "REQ-001":
            test.update({"design_rule": "Create Artifact and its Categorize Artifact alias take an explicit exact ArtifactType literal when creating a new artifact; an existing artifact is not reclassified.",
                "setup": "Future isolated fixture with fixed ArtifactType lookups and an existing creator stakeholder; supply the six required creation inputs and only applicable optional metadata.",
                "action": "Create new artifacts with each source-defined ArtifactType through the shared creation operation. Reject an invalid literal and an attempted reclassification of an existing artifact.",
                "expected": "The selected exact type is persisted on the new artifact; matching subtype rows are created where applicable, while SIMULATION_OUTPUT/INTERFACE_DEFINITION use only the generic base representation. Invalid type/reclassification fails without changes."})
        elif req == "REQ-002":
            test.update({"design_rule": "TraceStatus uses exactly PROPOSED, VALID, BROKEN and OBSOLETE, resolved to trace_status IDs. Create accepts a selected valid status or defaults only omitted status to PROPOSED; explicit Validate Trace Links sets VALID/BROKEN.",
                "setup": "Future isolated fixture with endpoints, lookup rows and rules whose kind/type sets permit or reject those endpoints.",
                "action": "Create links with each valid selected status and with status omitted; reject NULL/invalid status. Validate the same existing link against permitting and rejecting rules, then a permitting rule again.",
                "expected": "Creation persists the selected enum lookup ID, omission selects PROPOSED, and explicit NULL/invalid values fail. Explicit validations commit VALID, BROKEN, then VALID and retain the link; no extra general-purpose status-update endpoint is assumed."})
        elif req == "REQ-003":
            test.update({"design_rule": "Evidence creation stores a server StructuredTimestamp with Year, Month, Day, Hour and Minute under the adopted Gregorian date contract.",
                "setup": "Future isolated fixture with an existing trace link and creator stakeholder; control the service clock to valid boundary and invalid-date scenarios.",
                "action": "Add evidence and inspect ts_recorded_at plus the referenced components; exercise year 1, year 9999, leap-day validity, year 0/10000, month 0/13, invalid day, hour 24 and minute 60.",
                "expected": "Success stores all five components with year 1-9999, month 1-12, a real Gregorian day, hour 0-23 and minute 0-59. Invalid clock/timestamp values reject and roll back evidence plus timestamp; no unconstrained date assertion supersedes the adopted contract."})
        elif req == "REQ-004":
            test.update({"design_rule": "Associate Stakeholders accepts requirement_artifact_id and stakeholder_ids and persists each association in req_stakeholder_junction(req_artifact_id, stakeholder_id); it does not create traceability_link rows.",
                "setup": "Future isolated fixture with one artifact_requirement record and three existing stakeholder records; no associations initially.",
                "action": "Call Associate Stakeholders with requirement_artifact_id and two stakeholder_ids; then submit one already-associated ID with a third existing ID. Inspect the resulting junction rows and link-row count through the test adapter.",
                "expected": "The first call atomically creates two req_artifact_id/stakeholder_id pairs; the second preserves existing pairs and adds only the third. No traceability_link row is created. Invalid requirement/stakeholder references fail without new associations; persistence failure rolls back every new pair.",
                "use_case_ids": ["UC-associate-stakeholders"]})
        elif req in {"REQ-006", "REQ-007", "REQ-015", "REQ-043"}:
            test.update({"design_rule": "The request-scoped TraceabilityRule.isLinkValid(source,target) returns true only when the bound candidate kind is permitted AND both endpoint ArtifactTypes belong to the selected rule's applicable type set. Explicit Validate Trace Links maps true/false to VALID/BROKEN on the existing link; no automatic validation during link creation is assumed.",
                "setup": "Future isolated fixture: create a rule through Define Traceability Rules using actual integer lookup IDs; include both endpoint ArtifactTypes. Create links with a permitted and a forbidden but globally valid kind, capture generated link IDs, and prepare endpoints with one type outside the rule set.",
                "action": "Bind the candidate kind on a fresh request-scoped rule and call isLinkValid(source,target) once per scenario. Through Validate Trace Links submit link_id and rule_id for permitted-kind/both-types, forbidden-kind/both-types, and permitted-kind/one-type-outside scenarios; inject a status-write failure.",
                "expected": "Only permitted-kind with both endpoint types allowed returns true and commits VALID. Either kind rejection or either endpoint type rejection returns false, commits BROKEN and retains the link. The applicable type set is scoped to rule_id, not to kind; the method does not infer kind from endpoints. Status-write failure rolls back and returns a persistence error, preserving the original status.",
                "use_case_ids": ["UC-define-traceability-rules", "UC-validate-trace-links"],
                "basis_explanation": "Source rule associations and the adopted explicit validation path; permitted-kind truth requires both existing endpoint-type conditions, not kind membership alone."})
        elif req == "REQ-009":
            test.update({"design_rule": "Manage Artifact Versions accepts artifact_id, created_by_stakeholder_id and optional nullable change_comment; the server allocates version_id and ts_created_at, and persists timestamp plus version atomically.",
                "setup": "Future isolated fixture with an existing artifact and stakeholder; use the detailed snake_case Manage Artifact Versions contract, not the separate initial Artifact creation aliases.",
                "action": "Invoke with artifact_id and created_by_stakeholder_id, supplying change_comment as ordinary text, omitted, NULL and empty in separate calls. Inject a generated version_id collision and persistence failure after timestamp insertion.",
                "expected": "Success returns version_id, change_comment, ts_created_at and created_by_stakeholder_id after commit. Omission/NULL comment stores NULL; empty text is preserved. Version IDs are server-generated and distinct. Collision/failure rolls back version and timestamp and returns no successful result; core version creation does not change links or evidence.",
                "id_generation_policy": "server-generated version_id for subsequent versions; initial versionId remains the separate Create Artifact contract", "use_case_ids": ["UC-manage-artifact-versions"]})
        elif req == "REQ-008":
            test.update({"setup": "Future isolated fixture with fixed type lookup and an existing creator stakeholder; prepare artifactId, name, versionId, type, locationUri and createdByStakeholderId plus optional description.",
                "action": "Call the shared Create Artifact operation and inspect persisted artifact fields, initial version and timestamp; attempt a duplicate artifactId and inject a later insert failure.",
                "expected": "Success preserves the supplied identity/name/location/description and creates the matching initial version atomically. Duplicate artifact ID fails; a later persistence failure rolls back all base/subtype/timestamp/version rows. No additional public store or retrieval endpoint is assumed."})
        elif req == "REQ-010":
            test.update({"design_rule": "Associate Stakeholders accepts one requirement_artifact_id and a stakeholder_ids array of existing IDs; junction pairs use req_artifact_id/stakeholder_id with no newly generated identity.",
                "setup": "Future isolated fixture with one existing requirement artifact and at least two existing stakeholders.",
                "action": "Submit both stakeholder IDs in one stakeholder_ids array, then resubmit one existing association together with a new existing stakeholder ID; exercise an unknown array member and injected persistence failure.",
                "expected": "All valid new pairs commit together; previously existing pairs are retained without duplicates. Response status is success when all are new or partial_success when some already existed, with message and associated_stakeholders as specified. Unknown IDs and storage failure commit no partial new set.",
                "use_case_ids": ["UC-associate-stakeholders"]})
        elif req == "REQ-023":
            test.update({"design_rule": "Create, query and update stakeholders through application services with stable identity, source lengths, name NOT NULL and non-NULL contact uniqueness; no delete workflow.",
                "scenario": "Stakeholder management and stable references across accepted and rejected edits.",
                "setup": "Future isolated application fixture: two stakeholder records, an existing requirement association and creator references; reset fixture before each scenario.",
                "action": "Create a stakeholder with required ID/name and optional role; query by exact ID and query all; update name/role/contact while omitting other fields; explicitly clear nullable fields; attempt NULL name, duplicate ID/contact, unknown ID, overlength input and an empty update; inject persistence failure.",
                "expected": "Valid create/query/update succeed and return complete records; identity and existing references remain stable. Omission preserves values, nullable explicit NULL clears, no match yields an empty query array, multiple NULL contacts succeed, duplicate non-NULL contacts and invalid requests fail without partial writes; injected failure rolls back.",
                "use_case_ids": list(NEW_USE_CASE_IDS[:3]), "coverage": "designed", "gap": None, "basis": "user-approved",
                "basis_explanation": "Original REQ-023 plus the project owner's create/query/update scope; this is an unexecuted application test design obligation."})
        elif req == "REQ-040":
            test.update({"design_rule": "Preserve evidence creator and recorded timestamp; record the latest explicit modifier stakeholder and server timestamp atomically on each accepted rationale/notes edit.",
                "scenario": "Creator attribution, latest modifier attribution, nullable edit semantics and atomic failure.",
                "setup": "Future isolated fixture with stakeholders A/B/C, an existing trace link and evidence created by A; capture evidence identity, link and recorded timestamp before edits.",
                "action": "Create evidence and verify both modification fields are NULL. Edit rationale as B while omitting notes; edit notes as C using explicit NULL; make an accepted unchanged-value edit; attempt unknown/NULL modifier, no editable field and forbidden creator/link/recorded-time changes; inject failure after timestamp insertion.",
                "expected": "Creation stores A and the initial recorded timestamp with NULL modification fields. Successful edits preserve identity, link, creator and recorded timestamp; omission preserves, explicit NULL clears nullable text, and latest modifier plus timestamp are assigned together, including unchanged-value edits. Invalid requests commit nothing; injected failure preserves all former text/attribution and leaves no orphan timestamp; no history table is created.",
                "use_case_ids": ["UC-add-trace-evidence", NEW_USE_CASE_IDS[3]], "coverage": "designed", "gap": None, "basis": "user-approved",
                "basis_explanation": "Original REQ-040 and project-owner latest-attribution scope; Design obligation only, not application execution evidence."})
        elif req == "REQ-041":
            test.update({"design_rule": "Define a rule using integer lookup ID arrays permitted_link_kinds and applicable_artifact_types; the application allocates an opaque rule_id of at most 64 characters and stores all associations atomically.",
                "setup": "Future isolated fixture: initialize fixed lookups and obtain actual integer IDs from them; example ID 1 is illustrative and must resolve in that fixture.",
                "action": "Invoke Define Traceability Rules with the existing integer IDs; omit rule_description, supply NULL, supply an empty string, and supply ordinary text in separate scenarios. Submit a missing lookup ID and an enum-string array as negative cases; inject a generated rule_id collision and a junction-write failure.",
                "expected": "Valid integer-ID requests return a distinct server-generated rule_id and commit rule plus both junction sets. Description omission/NULL stores NULL; an empty string is preserved. Unknown lookup IDs, enum-string arrays, key collision and injected persistence failure return errors and commit no new rule or junction rows.",
                "input_examples": {"permitted_link_kinds": [1], "applicable_artifact_types": [1]},
                "id_generation_policy": "opaque server-generated VARCHAR(64) identity; UUID is a possible implementation, not a caller format restriction", "basis": "derived"})
        elif req == "REQ-037":
            test.update({"design_rule": "Link creation has no rationale input. Add Trace Evidence creates a distinct new evidence row each time with a server-generated evidence_id and stores justification in rationale; only Modify Trace Evidence edits an existing evidence_id.",
                "setup": "Future isolated fixture with valid artifact endpoints, fixed link-kind lookup, an existing creator stakeholder and one server-created trace link; capture its returned linkId.",
                "action": "Create the link without rationale; call Add Trace Evidence using trace_link_id, created_by_stakeholder_id and rationale text. Call Add Trace Evidence again for the same link with rationale NULL. Capture both evidence_id values; use Modify Trace Evidence with the first evidence_id to edit its rationale separately.",
                "expected": "The two Add calls create separate evidence rows with distinct IDs; the first rationale remains unchanged by the second Add call, whose rationale is NULL. Only the explicit Modify call changes the selected existing evidence row and updates latest modifier/time while preserving creation attribution. No rationale column or extra input is added to link creation.",
                "use_case_ids": ["UC-manage-traceability-links", "UC-add-trace-evidence", "UC-modify-trace-evidence"]})
        elif req == "REQ-044":
            test.update({"design_rule": "Define Traceability Rules accepts applicable_artifact_types as integer lookup IDs and atomically inserts their trace_rule_artifacttype_junction associations alongside the newly generated rule.",
                "setup": "Future isolated fixture with fixed ArtifactType and TraceLinkKind lookup rows. Read actual integer IDs for the intended types/kinds; do not assume a standalone rule-type association API exists.",
                "action": "Call Define Traceability Rules with valid permitted_link_kinds and applicable_artifact_types integer arrays; capture rule_id and inspect junction associations. Validate a permitted-kind link with one endpoint type outside this rule's type set. Repeat rule creation with a nonexistent artifact_type_id and inject a junction insertion failure.",
                "expected": "Valid creation commits one rule and its supplied type/kind associations together. The endpoint-type mismatch returns false/BROKEN while retaining the link. Missing lookup IDs and injected creation failure reject and roll back the rule and all newly inserted junction rows. These checks use adopted Define Traceability Rules and Validate Trace Links operations, with no additional association endpoint.",
                "use_case_ids": ["UC-define-traceability-rules", "UC-validate-trace-links"], "input_examples": {"permitted_link_kinds": [1], "applicable_artifact_types": [1]}, "id_generation_policy": "rule_id generated by Define Traceability Rules; junction composite keys use that ID and existing type IDs"})
        elif req == "REQ-045":
            test.update({"design_rule": "Associate Stakeholders validates the requirement_artifact_id and every existing stakeholder_ids array member, then atomically inserts missing req_stakeholder_junction pairs and preserves previously existing ones.",
                "setup": "Future isolated fixture with an existing requirement artifact, stakeholders and one existing junction association; capture the original set.",
                "action": "Submit the same requirement_artifact_id with an array containing an already-associated stakeholder and a new one. Exercise nonexistent requirement, nonexistent stakeholder and a failure after the first attempted new association insert.",
                "expected": "Valid mixed input returns partial_success with the declared message and associated_stakeholders after commit; only missing pairs are inserted. Invalid references make no changes. Injected failure rolls back all new pairs and retains the original associations, with no generated association ID or traceability_link rows.",
                "use_case_ids": ["UC-associate-stakeholders"], "id_generation_policy": "No new association identity; the existing requirement/stakeholder pair is the composite key"})
        elif req == "REQ-018":
            test.update({"design_rule": "SOURCE_CODE creation accepts nullable free-form language up to the supplied VARCHAR(50) limit; no language vocabulary is invented.",
                "action": "Create SOURCE_CODE artifacts with language supplied, omitted, explicit NULL, empty, exactly 50 characters, and 51 characters.",
                "expected": "Supplied text including empty and 50-character values is preserved; omission/NULL stores NULL. A 51-character string or invalid type is rejected and all base/subtype/timestamp/version writes roll back."})
        elif req in {"REQ-016", "REQ-017", "REQ-019", "REQ-021"}:
            category, public, table, column, length = {
                "REQ-016": ("REQUIREMENT_SPEC", "priority", "artifact_requirement", "priority", 20),
                "REQ-017": ("ARCHITECTURE_MODEL", "modelingTool", "artifact_model", "modeling_tool", 80),
                "REQ-019": ("TEST_CASE", "testType", "artifact_test", "test_type", 50),
                "REQ-021": ("DOCUMENT", "fileFormat", "artifact_document", "file_format", 30),
            }[req]
            test.update({"design_rule": f"Create Artifact with type={category} accepts optional nullable free-form {public} mapped to {table}.{column} VARCHAR({length}); no metadata enumeration or extra character rule.",
                "setup": "Future isolated fixture with fixed type lookup and existing creator; each call supplies all six required creation fields and only metadata applicable to its selected type.",
                "action": f"Create separate {category} artifacts with {public} supplied, omitted, NULL, empty, exactly {length} characters and {length + 1} characters; attempt metadata for an unrelated type.",
                "expected": f"Valid values including empty and {length}-character strings are preserved; omission/NULL stores NULL. Invalid type, overlength or unrelated-type metadata fails and rolls back all related creation rows."})
        elif req in {"REQ-014", "REQ-036", "REQ-038", "REQ-039"}:
            # Keep the original requirement-specific design rule; normalize
            # only the shared invocation and create-vs-edit expectations.
            test.update({"setup": "Future isolated fixture with existing endpoint artifacts, a server-created trace link and an existing creator stakeholder; capture the returned linkId and use it as trace_link_id.",
                "action": "Call Add Trace Evidence with trace_link_id and created_by_stakeholder_id, supplying rationale/notes as text, omitted, explicit NULL and empty strings in separate calls. Inspect each created evidence row and its recorded timestamp through the test adapter.",
                "expected": "Each call creates a separate evidence_id with validated creator/link references and server-generated ts_recorded_at. Supplied text including empty is preserved; omitted/NULL rationale or notes stores NULL on creation. Both modification fields start NULL. All evidence/timestamp writes commit together or roll back together; no existing evidence is edited by Add Trace Evidence."})
        elif req == "REQ-042":
            test.update({"setup": "Future isolated fixture with existing integer kind/type lookup IDs; prepare valid permitted_link_kinds and applicable_artifact_types arrays for each new rule.",
                "action": "Use Define Traceability Rules to create separate rules with rule_description omitted, NULL, empty and ordinary text; inspect the stored descriptions through the test adapter.",
                "expected": "Omitted/NULL description stores NULL; empty and ordinary supplied text are preserved exactly. Each successful rule and its junction associations commit together; no separate description-edit or retrieval API is introduced."})
        if req in {"REQ-001", "REQ-002", "REQ-003", "REQ-004", "REQ-006", "REQ-007", "REQ-008", "REQ-009", "REQ-010", "REQ-014", "REQ-015", "REQ-016", "REQ-017", "REQ-018", "REQ-019", "REQ-021", "REQ-023", "REQ-036", "REQ-037", "REQ-038", "REQ-039", "REQ-040", "REQ-041", "REQ-042", "REQ-043", "REQ-044", "REQ-045"}:
            changes.append({"artifact": test["id"], "basis": DECISION_ID if req in {"REQ-023", "REQ-040"} else "Existing typed input/physical column source", "change": "Replace superseded or contradictory test obligation with the v3 behavior; retain test ID; do not claim execution"})


def prepare_baseline_v3(legacy: dict, inputs: dict) -> tuple[dict, dict, list[dict]]:
    """Copy r006 and upstream evidence, applying only the recorded Design scope."""
    revised, effective = deepcopy(legacy), deepcopy(inputs)
    changes: list[dict] = []
    revised["approved_decisions"] = deepcopy(APPROVED_DECISIONS)
    revised["schema_version"] = CONTRACT_VERSION
    additions = [
        {"name": "modified_by_stakeholder_id", "data_type": "VARCHAR(64)", "constraints": "FOREIGN KEY REFERENCES stakeholder(stakeholder_id), NULLABLE", "description": "Latest modifier stakeholder; NULL until the first accepted edit; assigned with ts_modified_at", "source_reference": DECISION_ID + ".EVIDENCE.MODIFIER", "basis": "user-approved design extension"},
        {"name": "ts_modified_at", "data_type": "INT", "constraints": "FOREIGN KEY REFERENCES structured_timestamp(ts_id), NULLABLE", "description": "Latest server-generated edit timestamp; NULL until the first accepted edit; assigned with modified_by_stakeholder_id", "source_reference": DECISION_ID + ".EVIDENCE.MODIFIED_TIME", "basis": "user-approved design extension"},
    ]
    physical = next(t for t in effective["tables"] if t["name"] == "trace_evidence")
    original_names = {c["name"] for c in physical["columns"]}
    if original_names.intersection(c["name"] for c in additions):
        raise ValueError("Expected immutable r006/upstream baseline without v3 extension columns")
    physical["columns"].extend(deepcopy(additions))
    physical["design_extensions"] = {"decision_id": DECISION_ID, "paired_nullable": ["modified_by_stakeholder_id", "ts_modified_at"], "source_model_modified": False}
    effective["use_cases"].extend({"design_input_id": u["id"], "name": u["name"], "requirement_ids": u["source_ids"], "source_references": [DECISION_ID], "basis": "user-approved design extension; not upstream evidence"} for u in new_use_cases())
    for case in revised["use_cases"]:
        if case["id"] in NEW_USE_CASE_IDS:
            raise ValueError("Baseline already contains a v3 extension use case")
        if case["id"] == "UC-add-trace-evidence":
            case["source_ids"] = list(dict.fromkeys(case["source_ids"] + ["REQ-040"]))
            case["main_flow"].insert(-1, "On initial evidence creation store modified_by_stakeholder_id and ts_modified_at as NULL together; creator and ts_recorded_at are immutable after creation.")
            case["state_changes"].append("The new evidence starts with NULL latest modifier and NULL modification timestamp; creation attribution is preserved by all later edits.")
        if case["id"] == "UC-define-traceability-rules":
            for field in case["inputs"]:
                if field["name"] in {"permitted_link_kinds", "applicable_artifact_types"}:
                    field["type"] = "array<integer>"
            case["main_flow"].insert(0, "Receive permitted_link_kinds and applicable_artifact_types as arrays of existing integer lookup IDs, not enumeration strings; validate each ID before any write and resolve domain enums internally where required.")
    revised["use_cases"].extend(new_use_cases())
    # Normalize all creation-alias errors to the same physical operation while
    # retaining exact historical wording as explicit source aliases.
    create_case = next(u for u in revised["use_cases"] if u["id"] == "UC-create-artifact")
    categorize = next(u for u in revised["use_cases"] if u["id"] == "UC-categorize-artifact")
    combined_errors = list(dict.fromkeys(create_case["service"]["errors"] + categorize["service"]["errors"]))
    for case in (create_case, categorize):
        case["service"]["source_error_aliases"] = deepcopy(case["service"]["errors"])
        case["service"]["errors"] = combined_errors + ["PERSISTENCE_FAILURE: all related writes roll back; no successful response"]
    for case in revised["use_cases"]:
        _add_metadata(case, inputs)
        for direction in ("inputs", "outputs"):
            for field in case[direction]:
                field.pop("data_dictionary_id", None)
    for cls in revised["classes"]:
        if cls["id"] == "CL-traceabilityrule":
            for method in cls["methods"]:
                if method["name"] == "isLinkValid":
                    method["logic"] = ["Reject NULL source/target with INVALID_ARGUMENT and return false.", "Read the immutably bound candidateKind from this request-scoped rule; return false unless it belongs to the selected rule's permittedLinkKinds.", "Use the selected rule_id to obtain its applicable ArtifactType set from trace_rule_artifacttype_junction. This type set is rule-wide, not specific to candidateKind.", "Return true only when BOTH source.ArtifactType and target.ArtifactType belong to that rule-wide set; otherwise return false."]
            changes.append({"artifact": cls["id"], "basis": "Source junction keys and existing explicit validation use case", "change": "Correct kind-specific type-set prose to rule_id-wide type membership; keep single candidate-bound isLinkValid path"})
        if cls["id"] == "CL-stakeholder":
            cls["invariants"] = ["stakeholderId is a stable unique nonempty VARCHAR(64) identity and cannot be modified after creation.", "name is non-NULL VARCHAR(100); title VARCHAR(100), role VARCHAR(80), affiliation VARCHAR(120) and contactId VARCHAR(100) are nullable free-form text.", "Non-NULL contactId values are unique; multiple NULL values are valid; nullable empty strings remain distinct from NULL.", "Application create/query/update operations validate source lengths and coordinate persistence; no delete operation is adopted."]
            cls["responsibility"] = "Represent stakeholder information with stable identity; support approved create/query/update application workflows and existing accountability references."
            for method in cls["methods"]:
                if method["name"].startswith("set"):
                    field = method["name"][3:]
                    method["logic"] = ["Validate the source type/length and nullable contract; preserve a supplied empty string. Assign only the selected mutable stakeholder attribute; identity is not mutable."]
                    method["errors"] = ["INVALID_INPUT for invalid type, overlength value, or NULL name; contact uniqueness is enforced by the application/persistence transaction."]
            cls["design_extension"] = {"decision_id": DECISION_ID, "source_operations_retained": True}
        if cls["id"] == "CL-traceevidence":
            cls["responsibility"] = "Represent evidence with immutable identity/link/creation attribution and nullable editable rationale/notes; latest edit attribution is applied only through the atomic application edit workflow."
            cls["methods"] = [m for m in cls["methods"] if m["name"] not in {"setEvidenceId", "setRationale", "setNotes"}]
            cls["methods"].append({"name": "applyEdit", "parameters": ["presentEditableFields:FieldPatch", "modifier:Stakeholder", "modifiedAt:StructuredTimestamp"], "returns": "void", "logic": ["Require at least one present rationale/notes field; omission preserves its value and explicit NULL clears it; reject unknown/immutable fields.", "Apply present nullable text plus the latest modifier/timestamp pair to a request-local candidate. The application service persists that candidate and timestamp in one transaction before publishing success."], "errors": ["INVALID_INPUT for an empty patch or immutable-field mutation; INVALID_REFERENCE for an invalid modifier; persistence failures belong to the owning application transaction."]})
            cls["invariants"] = ["evidenceId, parent TraceLink, creation stakeholder and recorded timestamp are immutable after creation.", "rationale and notes are nullable free-form text, preserving empty strings.", "Latest modifier and latest modified timestamp are both NULL before any accepted edit, and both non-NULL after an accepted edit; never a mixed pair.", "Only the latest modification attribution is stored; no complete edit history is introduced."]
            cls["design_extension"] = {"decision_id": DECISION_ID, "source_class_unchanged": True, "added_attributes": [{"name": "modifiedBy", "data_type": "Stakeholder", "nullable": True}, {"name": "modifiedAt", "data_type": "StructuredTimestamp", "nullable": True}], "superseded_methods": ["setEvidenceId", "setRationale", "setNotes"]}
            cls["design_extension"]["construction_contract"] = {
                "owner": "Add Trace Evidence application operation",
                "initial_values": "Allocate evidence identity and bind the existing parent link, explicit creator, server recorded timestamp and nullable rationale/notes before persistence; both latest modification attributes start NULL",
                "publication": "Publish the constructed evidence only after its evidence/timestamp transaction commits; freeze identity/link/creation attribution thereafter",
                "implementation_choice": "A constructor or equivalent bounded construction adapter may realize this contract in the future Code stage; no additional business operation is introduced",
            }
    for table in revised["tables"]:
        if table["id"] == "TB-stakeholder":
            table["transactions"] = ["Create Stakeholder validates and atomically inserts the caller-supplied stable identity and source fields.", "Query Stakeholders reads by optional exact identity or returns all ordered by identity, without writes.", "Update Stakeholder modifies only present editable fields in one transaction, preserving ID and references; omitted fields remain unchanged and nullable explicit NULL clears.", "Read stakeholders for creator, modifier and requirement-association references. No deletion is provided."]
            table["invariants"].append("Multiple NULL contact_id values are permitted; non-NULL values remain unique on SQL Server using the declared filtered uniqueness semantic.")
        if table["id"] == "TB-trace-evidence":
            table["invariants"] += ["modified_by_stakeholder_id and ts_modified_at are both NULL on creation, or both non-NULL valid foreign keys following an accepted edit.", "Only rationale, notes and the latest modifier/time pair may change; evidence identity, link, creator and recorded timestamp remain unchanged."]
            table["transactions"] = ["Add Trace Evidence atomically inserts a server timestamp and evidence with explicit creator and both modification fields NULL; commit before returning evidence_id.", "Modify Trace Evidence inserts a server edit timestamp and updates the supplied rationale/notes and both latest modification fields in one transaction; commit before returning, roll back all writes on failure.", "Omitted editable fields preserve stored values, explicit NULL clears nullable editable text, and no history table is created."]
        if table["id"] == "TB-structured-timestamp":
            table["transactions"] = [step.replace("artifact_version or trace_evidence row", "artifact_version, new trace_evidence, or trace_evidence edit") for step in table["transactions"]]
    _revise_tests(revised, changes)
    changes.extend([
        {"artifact": "approved_decisions/use_cases/traceability", "basis": DECISION_ID, "change": "Supersede historical eight-use-case/partial scope with complete 33-FR design and four approved workflows; retain r006 as immutable history"},
        {"artifact": "TB-trace-evidence/CL-traceevidence", "basis": DECISION_ID + " / REQ-040", "change": "Add latest modifier/timestamp nullable FK pair and atomic edit invariants; original source models remain unchanged"},
        {"artifact": "all use_cases", "basis": "Assignment 5 metadata requirements and existing flows", "change": "Expose inferred actor, derived trigger and success/failure postconditions with explicit provenance"},
        {"artifact": "UC-create-artifact/UC-categorize-artifact", "basis": "Existing shared operation and error aliases", "change": "Unify both creation-alias error catalogs while retaining original aliases as historical metadata"},
        {"artifact": "UC-define-traceability-rules", "basis": "Existing integer ID input contract", "change": "Make integer array types explicit and reject enumeration strings at this interface"},
    ])
    manifest = {"decision_id": DECISION_ID, "added_use_cases": list(NEW_USE_CASE_IDS), "added_columns": [{"table": "trace_evidence", **deepcopy(c)} for c in additions], "source_models_unchanged": True, "original_input_set_sha256": inputs["input_set_sha256"], "stage": "Design only"}
    effective["design_extension_manifest"] = manifest
    effective["model_extensions"] = [deepcopy(manifest)]
    effective["effective_design_sha256"] = sha256(json.dumps({"requirements": effective["requirements"], "use_cases": effective["use_cases"], "tables": effective["tables"], "decisions": APPROVED_DECISIONS}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    revised["model_extensions"] = [manifest]
    revised["database"] = {"target_dialect": "Microsoft SQL Server", "tables": deepcopy(effective["tables"]), "sql": None, "execution_status": "NOT_RUN"}
    return revised, effective, changes


def storage_mapping_v3(use_case_id: str, name: str) -> list[str]:
    computed = {"is_valid": "derived:Boolean result of the single request-scoped rule check", "status": "derived:association success or partial_success after commit", "message": "derived:human-readable outcome of the association operation"}
    if name in computed:
        return [computed[name]]
    if use_case_id in NEW_USE_CASE_IDS[:3]:
        if name == "stakeholders":
            return ["stakeholder." + n for n, _ in STAKEHOLDER_FIELDS]
        if name in {n for n, _ in STAKEHOLDER_FIELDS}:
            return ["stakeholder." + name]
    if use_case_id == NEW_USE_CASE_IDS[3] and name in {"evidence_id", "rationale", "notes", "modified_by_stakeholder_id", "ts_modified_at"}:
        return ["trace_evidence." + name]
    return storage_mapping(use_case_id, name)


def data_dictionary_v3(inputs: dict, use_cases: list[dict], field_policy: dict) -> dict:
    """Project physical and per-use-case contracts with contextual edit semantics."""
    result = data_dictionary(inputs, use_cases, {"fields": []})
    policies = {(f.get("use_case_id"), f.get("direction"), f["name"]): f for f in field_policy.get("fields", [])}
    cases = {case["id"]: case for case in use_cases}
    for field in result["fields"]:
        if field["context"] == "database":
            if field["table"] == "trace_evidence" and field["name"] in {"modified_by_stakeholder_id", "ts_modified_at"}:
                field["basis"] = "user-approved design extension"
                field["value_origin"] = "explicit existing modifier / server timestamp on accepted edit"
                field["omission_policy"] = "NULL on creation; pair assigned together on an accepted edit"
                field["validation_rules"] = ["Both modification columns must be NULL together or non-NULL together; enforce their valid foreign keys."]
            continue
        ucid, name = field["use_case_id"], field["name"]
        policy = policies.get((ucid, field["context"], name), {})
        original = next(f for f in cases[ucid][field["context"]] if f["name"] == name)
        field["format"] = original["format"]
        field["storage_mapping"] = storage_mapping_v3(ucid, name)
        if field["context"] == "outputs":
            field["omission_policy"] = "Successful response always includes this field, including a declared nullable value; errors use the separate error contract"
        elif ucid in {NEW_USE_CASE_IDS[2], NEW_USE_CASE_IDS[3]} and name not in {"stakeholder_id", "evidence_id", "modified_by_stakeholder_id"}:
            field["omission_policy"] = "Omission preserves stored value; explicit NULL clears a nullable field and is rejected for non-nullable name; at least one editable field is required"
        elif ucid == NEW_USE_CASE_IDS[1]:
            field["omission_policy"] = "Omission selects all stakeholders; explicit NULL rejected; supplied ID is an exact filter"
        elif original["required"]:
            field["omission_policy"] = "Reject missing required input and reject NULL unless this contract explicitly permits it"
        if policy.get("omission_policy"):
            field["omission_policy"] = policy["omission_policy"]
        field["validation_rules"] = [original["format"]]
    return result


def traceability_v3(inputs: dict, use_cases: list[dict]) -> dict:
    """Map all original FRs to detailed behavior and test obligations, not code."""
    extra = {"REQ-002": ["UC-manage-traceability-links", "UC-validate-trace-links"], "REQ-003": ["UC-add-trace-evidence"], "REQ-006": ["UC-define-traceability-rules", "UC-validate-trace-links"], "REQ-007": ["UC-define-traceability-rules", "UC-validate-trace-links"], "REQ-015": ["UC-define-traceability-rules", "UC-validate-trace-links"], "REQ-024": ["UC-add-trace-evidence", "UC-manage-artifact-versions", "UC-modify-trace-evidence"], "REQ-037": ["UC-manage-traceability-links", "UC-add-trace-evidence", "UC-modify-trace-evidence"], "REQ-043": ["UC-define-traceability-rules", "UC-validate-trace-links"], "REQ-044": ["UC-define-traceability-rules", "UC-validate-trace-links"], "REQ-045": ["UC-associate-stakeholders"], "REQ-040": ["UC-add-trace-evidence", "UC-modify-trace-evidence"]}
    participating_tables = {
        "UC-manage-traceability-links": {"artifact", "traceability_link", "trace_link_kind", "trace_status"},
        "UC-validate-trace-links": {"artifact", "artifact_type", "traceability_link", "traceability_rule", "trace_link_kind", "trace_status", "rule_allowed_link_kind_junction", "trace_rule_artifacttype_junction"},
        "UC-associate-stakeholders": {"artifact_requirement", "stakeholder", "req_stakeholder_junction"},
        "UC-add-trace-evidence": {"traceability_link", "trace_evidence", "stakeholder", "structured_timestamp"},
        "UC-modify-trace-evidence": {"trace_evidence", "stakeholder", "structured_timestamp"},
        "UC-manage-artifact-versions": {"artifact", "artifact_version", "stakeholder", "structured_timestamp"},
        "UC-define-traceability-rules": {"traceability_rule", "trace_link_kind", "artifact_type", "rule_allowed_link_kind_junction", "trace_rule_artifacttype_junction"},
    }
    result = {}
    for req in inputs["requirements"]:
        rid = req["requirement_id"]
        ucids = sorted(set([u["id"] for u in use_cases if rid in u.get("source_ids", [])] + extra.get(rid, [])))
        matched = [u for u in use_cases if u["id"] in ucids]
        physical_names = {m.split(".")[0] for u in matched for direction in ("inputs", "outputs") for field in u[direction] for m in storage_mapping_v3(u["id"], field["name"]) if not m.startswith("derived:")}
        for case in matched:
            physical_names.update(participating_tables.get(case["id"], set()))
        if any(u["id"] in {"UC-create-artifact", "UC-categorize-artifact"} for u in matched):
            physical_names.update({"artifact", "artifact_type", "artifact_version", "structured_timestamp", "stakeholder", "artifact_requirement", "artifact_model", "artifact_code", "artifact_test", "artifact_hardware", "artifact_document"})
        if any(u["id"] in {"UC-add-trace-evidence", "UC-modify-trace-evidence", "UC-manage-artifact-versions"} for u in matched):
            physical_names.update({"structured_timestamp", "stakeholder"})
        table_ids = sorted(t["design_input_id"] for t in inputs["tables"] if t["name"] in physical_names)
        mapping_basis = {u["id"]: {"basis": "direct_source" if rid in u.get("source_ids", []) else "derived", "rationale": "Original/source-corrected use-case requirement citation" if rid in u.get("source_ids", []) else "Design-side supporting behavior: this use case creates, reads, validates or atomically changes the same requirement's modeled data; no new requirement is introduced", "source_ids": [rid, u["id"]]} for u in matched}
        result[rid] = {"use_case_ids": ucids, "mapping_basis": mapping_basis, "test_ids": ["TEST-" + rid], "service_operations": sorted({u["service"]["operation"] for u in matched}), "table_ids": table_ids, "coverage": "designed", "gap": None, "basis": "Original FR plus source mappings and recorded v3 project-owner scope; design coverage only, no application implementation or execution claim"}
    return result
