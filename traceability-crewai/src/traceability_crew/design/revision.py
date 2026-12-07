"""Explicit, source-traceable migration of the saved Design baseline.

These transformations implement the user's recorded decisions and resolve
documented representation conflicts. They are not new model responses.
"""
from __future__ import annotations

from copy import deepcopy
import re


APPROVED_DECISIONS = {
    "id": "DECISION-20261016",
    "authority": "Project owner confirmation in the current conversation",
    "creation": "Six required creation inputs plus optional description and applicable subtype metadata",
    "year_range": [1, 9999],
    "initial_link_status": "PROPOSED",
    "artifact_category": "Immutable after creation",
    "generic_types": ["SIMULATION_OUTPUT", "INTERFACE_DEFINITION"],
    "parallel_links": "Allow repeated source/target/link-kind combinations as separate traceability_link rows with distinct server-generated linkId values; link_id remains the sole link primary-key uniqueness rule",
    "use_case_scope": "Retain the eight supplied use cases; add no stakeholder CRUD or evidence modification workflow",
    "partial_requirements": {
        "REQ-023": "Stakeholder storage constraints are modeled; a stakeholder management workflow is not supplied.",
        "REQ-040": "Evidence creator attribution is designed; evidence modification attribution is not modeled.",
    },
    "scope": "Own-group Design only; no cross-group comparison or integration",
}

SUBTYPE_FIELDS = {
    "priority": ("REQUIREMENT_SPEC", "artifact_requirement", "priority", 20),
    "modelingTool": ("ARCHITECTURE_MODEL", "artifact_model", "modeling_tool", 80),
    "language": ("SOURCE_CODE", "artifact_code", "language", 50),
    "testType": ("TEST_CASE", "artifact_test", "test_type", 50),
    "partNumber": ("HARDWARE_SPEC", "artifact_hardware", "part_number", 80),
    "fileFormat": ("DOCUMENT", "artifact_document", "file_format", 30),
}

UNSOURCED_ACCESS = re.compile(r"\b(?:authenticat\w*|authoriz\w*|authority|permissions?|privileges?|credentials?|log(?:ged)?[ -]?in)\b", re.I)
MULTIROW_CASES = {
    "UC-create-artifact", "UC-categorize-artifact", "UC-add-trace-evidence",
    "UC-manage-artifact-versions", "UC-define-traceability-rules", "UC-associate-stakeholders",
}


def success_return_position(text: str) -> int | None:
    """Locate a success return, excluding declared error/failure returns."""
    match = re.search(r"\breturn(?:s)?\b(?![^.;\n]*\b(?:error|bad request|conflict|false|400|409|500|failure)\b)", text, re.I)
    return match.start() if match else None


def prepare_baseline(legacy: dict, inputs: dict) -> tuple[dict, list[dict]]:
    revised = deepcopy(legacy)
    changes: list[dict] = []
    names = {u["design_input_id"]: u["name"] for u in inputs["use_cases"]}
    for uc in revised["use_cases"]:
        uc["name"] = names[uc["id"]]
        prior_preconditions = uc.get("preconditions", [])
        uc["preconditions"] = [p for p in prior_preconditions if not UNSOURCED_ACCESS.search(p)]
        if uc["preconditions"] != prior_preconditions:
            changes.append({"artifact": uc["id"], "basis": "No supplied authentication/permission model", "change": "Remove unsupported access-authority preconditions; no new authorization workflow introduced"})
        for field in uc["inputs"]:
            field["nullable"] = not field.get("required", True)
        for field in uc["outputs"]:
            field["nullable"] = field["name"] in {"change_comment"}
        service = uc["service"]
        service["request_fields"] = [f["name"] for f in uc["inputs"]]
        service["response_fields"] = [f["name"] for f in uc["outputs"]]
        if uc["id"] == "UC-validate-trace-links":
            uc["main_flow"] = [
                "Load traceability_link using link_id and traceability_rule using rule_id; reject missing references.",
                "Load both endpoint Artifact objects, resolve link_kind_id through trace_link_kind to a TraceLinkKind literal, and load rule kind/type associations.",
                "Construct a request-scoped rule with that candidate kind bound immutably; call isLinkValid(sourceArtifact,targetArtifact) once. The method checks permitted kind and both endpoint ArtifactType memberships.",
                "Resolve VALID for true or BROKEN for false via trace_status.status_name to its integer trace_status_id. Begin a transaction and update that foreign key on the existing link.",
                "Commit the status update and return is_valid; on storage failure roll back and return a persistence error. A false rule result retains the link.",
            ]
            uc["alternate_flows"] = [{"condition": "Rule rejects the candidate", "steps": ["The same isLinkValid call returns false; resolve BROKEN to its lookup ID, retain the link and return false."]}]
        if uc["id"] in {"UC-create-artifact", "UC-categorize-artifact"}:
            uc["inputs"] += [{"name": name, "type": "String", "required": False, "nullable": True}
                             for name in ["description", *SUBTYPE_FIELDS]]
            service["request_fields"] = [f["name"] for f in uc["inputs"]]
            uc["main_flow"] = [
                "Receive the six required fields and optional description / metadata for the selected ArtifactType.",
                "Validate IDs, lengths, exact type literal and the existing creator stakeholder; the artifact and initial version IDs must be new.",
                "The application service calls ArtifactFactory.create(artifactId,name,versionId,type), then maps URI, creator, optional description and the applicable subtype metadata. The factory retains its four-argument signature.",
                "Begin one transaction. Insert the new base artifact, then its matching subtype row when one exists; copy base name into artifact_hardware.name.",
                "Store omitted or explicit NULL nullable fields as SQL NULL; preserve provided free-form text without invented enumerations.",
                "Create a server timestamp with a valid date and year 1-9999; insert the initial artifact_version with the explicit creator and NULL change_comment.",
                "Commit all related rows together; return artifactId and versionId. Roll back every insert on any failure.",
            ]
            uc["ui"]["fields"] = service["request_fields"]
            uc.setdefault("decisions", []).append({"choice": APPROVED_DECISIONS["creation"], "basis": "user-approved", "rationale": "Resolves REVIEW-001/012 and existing subtype test contracts without changing upstream schemas.", "alternative": "Retain the six-field API and expose a separately designed metadata operation."})
            # The old Categorize endpoint is an alias of the same creation contract.
            uc["outputs"] = [{"name": "artifactId", "type": "String", "nullable": False}, {"name": "versionId", "type": "String", "nullable": False}]
            service["response_fields"] = ["artifactId", "versionId"]
            uc["alternate_flows"] = [{"condition": "SIMULATION_OUTPUT or INTERFACE_DEFINITION", "steps": ["Use GenericArtifact; persist only the base artifact, timestamp and initial version. No subtype table is added."]}]
            uc["subtype_mapping"] = [{"type": value[0], "table": value[1], "metadata_field": key, "column": value[2], "maximum_length": value[3]} for key, value in SUBTYPE_FIELDS.items()] + [{"type": key, "table": None, "metadata_field": None, "target_class": "GenericArtifact"} for key in APPROVED_DECISIONS["generic_types"]]
            changes.append({"artifact": uc["id"], "basis": "DECISION-20261016", "change": "Approved optional metadata and explicit application/factory translation"})
        if uc["id"] == "UC-manage-traceability-links":
            uc["summary"] = "Create one traceability link between existing artifacts with a selected kind and status; repeated source/target/kind combinations are separate links when their generated link IDs differ."
            uc["outputs"] = [{"name": "linkId", "type": "String", "nullable": False}]
            uc["main_flow"] = [
                "Receive required sourceArtifactId, targetArtifactId and linkKind, with optional traceStatus. The application service validates request presence, non-NULL required values and source-defined types/lengths.",
                "Use the persistence adapter to verify that both sourceArtifactId and targetArtifactId reference existing artifact rows. They are separate fields and may contain the same artifact ID.",
                "Validate exact TraceLinkKind and TraceStatus literals. Omitted traceStatus selects PROPOSED; reject an explicitly NULL or invalid status. Resolve both literals through trace_link_kind.kind_name and trace_status.status_name to integer foreign-key IDs.",
                "Allow the same sourceArtifactId, targetArtifactId and linkKind combination to occur in multiple rows with distinct linkId values; preserve existing links and create a separate new link.",
                "Allocate a unique opaque server-generated linkId string of at most 64 characters and enforce traceability_link.link_id PRIMARY KEY. No caller-supplied linkId or new identifier regex is introduced.",
                "Begin a single-row transaction. Insert one traceability_link row with the generated linkId, the two artifact foreign keys and the resolved kind/status IDs.",
                "Commit the atomic insert. On generated-key collision or any storage failure roll back the operation and return the declared error; no partial new row is retained.",
                "After commit return only the generated linkId, matching the service response contract.",
            ]
            uc["alternate_flows"] = [{"condition": "The same sourceArtifactId, targetArtifactId and linkKind combination already exists", "steps": ["Create another row using a new distinct server-generated linkId through the same atomic insert; retain every existing row and return the new linkId after commit."]}, {"condition": "traceStatus is omitted", "steps": ["Resolve the approved PROPOSED literal to its lookup ID and complete the same creation flow."]}]
            uc["errors"] = [
                {"condition": "A required parameter is missing/NULL, an artifact reference is unknown, or a source type/length is invalid", "response": "Return HTTP 400 Bad Request without creating a link."},
                {"condition": "linkKind is invalid, or supplied traceStatus is NULL or outside the exact enumeration", "response": "Return HTTP 400 Bad Request without creating a link; only omission of traceStatus selects PROPOSED."},
                {"condition": "The generated linkId collides with an existing link_id primary key", "response": "Roll back and return HTTP 409 Conflict for the generated key collision; a repeated source/target/kind combination is allowed."},
                {"condition": "Any database operation fails", "response": "Roll back the single-row transaction and return HTTP 500 Internal Server Error; no successful linkId is returned."},
            ]
            service["errors"] = ["400 Bad Request: invalid parameter, enum or foreign-key reference", "409 Conflict: generated linkId primary-key collision only", "500 Internal Server Error: persistence failure with rollback"]
            uc["state_changes"] = ["One committed traceability_link row is added. Existing links remain intact, including links with the same source/target/kind combination."]
            uc["decisions"] = [
                {"choice": "Allow parallel links with the same source/target/kind combination and different linkId values", "rationale": "The project owner explicitly approved this behavior; the source schema defines link_id as the primary key and supplies no combination uniqueness constraint.", "alternative": "Reject repeated combinations using an additional business uniqueness policy, which is outside the approved baseline.", "basis": "user-approved"},
                {"choice": "Use PROPOSED only when traceStatus is omitted", "rationale": "This default was explicitly approved; supplied NULL or invalid enum values are rejected rather than silently replaced.", "alternative": "Require every caller to submit a status, which is not the approved input contract.", "basis": "user-approved"},
                {"choice": "Keep server-generated link identity and resolve enum names to existing lookup keys", "rationale": "REQ-011 and the source primary-key/foreign-key columns require a unique link identity and valid classification references.", "alternative": "Use caller-supplied link identity or store enum text directly in integer foreign-key columns, contradicting the existing contract/schema.", "basis": "derived"},
            ]
            changes.append({"artifact": uc["id"], "basis": "DECISION-20261016 / explicit project-owner confirmation", "change": "Permit parallel source/target/kind links with distinct server-generated identities; remove legacy combination-duplicate rejection while retaining primary-key, foreign-key, enum and atomic-insert validation"})
        if uc["id"] == "UC-associate-stakeholders":
            uc["summary"] = "Associate existing stakeholders with a requirement artifact, implementing REQ-004, REQ-010 and REQ-045 through requirement-stakeholder junction records."
            uc["source_ids"] = ["REQ-004", "REQ-010", "REQ-045"]
            uc["main_flow"] = [
                "The UI collects requirement_artifact_id and stakeholder_ids and sends the existing POST request to the application service; it never queries database tables directly.",
                "The application service validates the input types and uses the persistence adapter to verify the artifact_requirement and stakeholder references; reject missing references before writing.",
                "Begin one transaction. Read existing req_stakeholder_junction associations and distinguish already-associated IDs from missing associations; insert each missing association once and preserve existing rows.",
                "Commit all new junction rows together. On any storage failure roll back every new row and return the declared error without partial new associations.",
                "After commit, return status success when all requested associations were new, or the existing partial_success outcome when some associations already existed, with the existing message and associated_stakeholders response.",
            ]
            uc["alternate_flows"] = [{"condition": "Some requested stakeholder IDs are already associated", "steps": ["Within the same transaction preserve existing associations and insert only missing ones; after a successful commit return the existing partial_success response with all requested associated IDs."]}]
            for decision in uc.get("decisions", []):
                if "POST" in decision.get("choice", ""):
                    decision["rationale"] = "The existing POST operation adds requirement-stakeholder junction associations. It does not create traceability_link records."
                    decision["alternative"] = "Use another HTTP convention for the same association operation; no endpoint or business operation is added."
            changes.append({"artifact": uc["id"], "basis": "Existing association promises, source junction keys and REQ-004/010/045", "change": "Keep persistence behind the application service; atomically add missing associations, preserve existing rows, commit before response, and correct Design-side attribution without modifying upstream models"})
        if uc["id"] in {"UC-add-trace-evidence", "UC-manage-artifact-versions", "UC-define-traceability-rules"}:
            success_returns = [step for step in uc["main_flow"] if success_return_position(step) is not None]
            working_steps = [step for step in uc["main_flow"] if success_return_position(step) is None]
            uc["main_flow"] = ["Validate the request and referenced records before writing; begin one transaction."] + working_steps + ["Commit all related writes together. On failure roll back the entire operation, return an error and retain no partial inserts."] + success_returns
            changes.append({"artifact": uc["id"], "basis": "REVIEW-008/source foreign keys", "change": "Explicit failure atomicity and successful commit before returning the existing response"})
        if uc["id"] == "UC-add-trace-evidence":
            uc["main_flow"].insert(1, "The application service allocates a new opaque evidence_id string of at most 64 characters. Verify uniqueness and enforce trace_evidence.evidence_id PRIMARY KEY; on collision or insertion failure roll back the operation and return the declared persistence error. The VARCHAR key is not generated automatically by SQL.")
            uc["errors"].append({"condition": "Evidence ID collision or any timestamp/evidence persistence failure", "response": "Roll back the entire transaction and return HTTP 500 Internal Server Error with a persistence failure message; do not return a successful evidence_id."})
            uc["service"]["errors"].append("500 Internal Server Error if evidence ID allocation or database persistence fails; all writes are rolled back")
            changes.append({"artifact": uc["id"], "basis": "Source trace_evidence VARCHAR(64) primary key without automatic generation", "change": "Make server-side evidence ID allocation and collision rollback explicit; no new client input or identifier regex"})
        if uc["id"] == "UC-define-traceability-rules":
            uc["main_flow"] = ["Insert a new traceability_rule row with the generated rule_id. Preserve provided rule_description text, including an empty string; only omission or explicit NULL stores SQL NULL."
                               if "Insert a new row into the traceability_rule table" in step else step for step in uc["main_flow"]]
            uc["alternate_flows"] = [{"condition": "rule_description is supplied, including an empty string", "steps": ["Persist that exact text value; do not normalize an empty string to NULL."]}, {"condition": "rule_description is omitted or explicitly NULL", "steps": ["Persist SQL NULL and complete the same atomic operation."]}]
            changes.append({"artifact": uc["id"], "basis": "Source nullable TEXT; preserve supplied free-form values", "change": "Distinguish empty rule description from omitted/NULL description"})
        if uc["id"] == "UC-manage-artifact-versions":
            for error in uc.get("errors", []):
                if "generated or provided" in error.get("response", ""):
                    error["response"] = "Return HTTP 409 Conflict after rollback: the server-generated version_id collided; no client-supplied version_id is accepted by this operation."
        uc["service"]["request_fields"] = [f["name"] for f in uc["inputs"]]
        uc["service"]["response_fields"] = [f["name"] for f in uc["outputs"]]
        uc["ui"]["fields"] = [f["name"] for f in uc["inputs"]]
        original_flow = uc["main_flow"]
        uc["main_flow"] = list(dict.fromkeys(original_flow))
        if len(original_flow) != len(uc["main_flow"]):
            changes.append({"artifact": uc["id"], "basis": "Exact duplicate statement normalization", "change": "Remove repeated identical flow statements without adding behavior"})
        for field in uc["inputs"]:
            if field["name"] == "traceStatus":
                field["nullable"] = False
            field["format"] = canonical_format(uc["id"], field, inputs)
        for field in uc["outputs"]:
            field["required"] = True
            field["format"] = canonical_format(uc["id"], field, inputs)
        for decision in uc.get("decisions", []):
            if "createdByStakeholderId" in decision.get("rationale", "") and "TB-artifact" in decision["rationale"]:
                decision["rationale"] = "URI satisfies artifact.location_uri NOT NULL. The explicit creator satisfies artifact_version.created_by_stakeholder_id NOT NULL and its stakeholder foreign key; creator is not a column of artifact."
    for cls in revised["classes"]:
        nullable_fields = {"CL-requirementartifact": ("priority", 20), "CL-modelartifact": ("modelingTool", 80), "CL-codeartifact": ("language", 50), "CL-testartifact": ("testType", 50), "CL-hardwareartifact": ("partNumber", 80), "CL-documentartifact": ("fileFormat", 30)}
        if cls["id"] in nullable_fields:
            field, length = nullable_fields[cls["id"]]
            for method in cls["methods"]:
                params = [p.split(":", 1)[0].lower() for p in method.get("parameters", [])]
                if field.lower() in params:
                    method["logic"] = [f"Accept NULL or a string of at most {length} characters; preserve a supplied empty string. Set {field} to that value." + (" Return true on success." if method.get("returns") == "boolean" else "")]
                    method["errors"] = [f"LENGTH_EXCEEDED if a supplied string exceeds {length} characters; TYPE_ERROR for a non-string non-NULL value."]
            cls["invariants"] = [f"{field} is nullable free-form text of at most {length} characters. NULL and empty string are distinct valid values."]
            if cls["id"] == "CL-hardwareartifact":
                cls["invariants"].append("Hardware name is copied from the non-NULL base artifact name; maximum 120 characters.")
            changes.append({"artifact": cls["id"], "basis": "Source NULLABLE and length constraints", "change": "Align every nullable subtype setter/constructor with accepted NULL and free-form metadata"})
        if cls["id"] == "CL-structuredtimestamp":
            cls["methods"][0]["logic"][0] = "Validate year is an integer in 1-9999; otherwise return INVALID_YEAR."
            cls["methods"][0]["errors"][0] = "INVALID_YEAR when outside 1-9999."
            cls["invariants"] = ["Year 1-9999; month 1-12; valid calendar day including Gregorian leap years; hour 0-23; minute 0-59."]
        if cls["id"] == "CL-traceabilitylink":
            for method in cls["methods"]:
                if method["name"] in {"getKind", "getStatus"}:
                    method["returns"] = "TraceLinkKind" if method["name"] == "getKind" else "TraceStatus"
                elif method["name"] in {"setKind", "setStatus"}:
                    method["parameters"] = ["newKind:TraceLinkKind"] if method["name"] == "setKind" else ["newStatus:TraceStatus"]
            cls["invariants"].append("Link identity is unique linkId. Equal source/target/kind combinations are allowed across separate links with distinct link IDs; no combination uniqueness rule is imposed.")
        if cls["id"] == "CL-artifactfactory":
            cls["methods"][0]["logic"].append("The returned construction draft remains request-local and unpublished. The application service applies URI, description and applicable metadata and validates the completed object before any persistent write or response; the factory never owns a transaction.")
            cls["invariants"].append("Source-required metadata invariants apply before a draft is published or persisted; application completion is mandatory.")
        if cls["id"] == "CL-artifact":
            cls["invariants"] = ["artifactId is unique; name and locationURI are non-NULL on every completed/persisted Artifact; description is nullable.", "A factory construction draft is request-local; application completion supplies URI and metadata before publication or persistence."]
    _reconcile_table_narratives(revised["tables"], inputs, changes)
    for test in revised["tests"]:
        if test["requirement_id"] == "REQ-011":
            test["design_rule"] = "The server allocates a distinct linkId for each separate link creation; the approved source/target/kind combination may repeat. Only link_id primary-key identity must be unique."
            test["setup"] = "Use existing artifacts and the same valid sourceArtifactId, targetArtifactId and linkKind for two calls to Manage Traceability Links; omit caller-supplied linkId."
            test["action"] = "Invoke the existing creation operation twice with that same combination; capture both server-generated linkId results."
            test["expected"] = "Both separate links succeed with distinct linkId values and two rows sharing the same source/target/kind combination. A forced generated link_id primary-key collision instead fails atomically and retains no new row."
            test["basis"] = "user-approved"
            changes.append({"artifact": test["id"], "basis": "Explicit project-owner confirmation", "change": "Test parallel relationships rather than invent a combination-duplicate rejection"})
        if test["requirement_id"] == "REQ-023":
            test["design_rule"] = "Verify the modeled stakeholder storage constraints using isolated database fixtures; this is not a stakeholder-management application workflow."
            test["setup"] = "Create a fresh isolated SQL database from the provided schema; use direct test fixture inserts, not an Add Stakeholder endpoint."
            test["action"] = "Exercise stakeholder_id primary-key uniqueness, name NOT NULL and nullable role at the SQL boundary."
            test["expected"] = "The SQL constraints accept valid rows and NULL role and reject duplicate stakeholder_id or NULL name. This demonstrates storage only; stakeholder management application coverage remains partial and unimplemented."
            test["coverage"] = "partial"
            test["gap"] = APPROVED_DECISIONS["partial_requirements"]["REQ-023"]
            test["basis_explanation"] = "Source schema constraint obligation; explicit user decision retains the eight-use-case boundary and exposes the missing workflow. This is a design test obligation, not a claim that the application test was executed."
        if test["requirement_id"] == "REQ-040":
            test["coverage"] = "partial"
            test["gap"] = APPROVED_DECISIONS["partial_requirements"]["REQ-040"]
        if test["requirement_id"] == "REQ-043":
            test["setup"] = "Create a rule using Define Traceability Rules and capture the returned rule_id. Create permitted/forbidden existing links and capture their server-generated link IDs."
            test["action"] = "Validate both existing links with their captured link_id and the captured rule_id."
        if test["requirement_id"] == "REQ-024":
            test["expected"] = "Years 1 and 9999 and valid leap days pass; years 0 and 10000 and invalid dates fail without inserting a timestamp."
    changes += [{"artifact": "CL-structuredtimestamp/TB-structured-timestamp/TEST-REQ-024", "basis": "DECISION-20261016", "change": "Unify year 1-9999"}, {"artifact": "CL-traceabilitylink", "basis": "Source enumeration attribute types and approved link identity policy", "change": "Align accessor types with TraceLinkKind/TraceStatus and describe parallel links without combination uniqueness"}, {"artifact": "TB-stakeholder/TEST-REQ-023/TEST-REQ-040", "basis": "Explicit project-owner scope confirmation", "change": "Retain all eight supplied use cases; disclose partial storage/workflow and evidence modification coverage without inventing CRUD or modification services"}]
    return revised, changes


def _reconcile_table_narratives(tables: list[dict], inputs: dict, changes: list[dict]) -> None:
    """Keep retained table prose within the actual eight-use-case contracts.

    These are Design-side corrections to a copied legacy handoff, not changes
    to the supplied physical schema or previously saved model responses.
    """
    sources = {table["design_input_id"]: table for table in inputs["tables"]}
    transactions = {
        "TB-stakeholder": [
            "Read existing stakeholder rows to validate explicit creator and requirement-association references. Stakeholder management application coverage remains partial under REQ-023.",
            "Use direct inserts only in isolated SQL fixtures to verify the supplied storage constraints; such fixtures are not an application workflow.",
        ],
        "TB-structured-timestamp": [
            "The application service validates a real Gregorian date-time with Year 1-9999, then inserts the server timestamp within the same transaction as its artifact_version or trace_evidence row. SQL allocates ts_id automatically.",
            "Read the stored components by ts_id when reconstructing version or evidence data; commit all related inserts before a successful service response and roll back all of them on failure.",
        ],
        "TB-artifact": [
            "Create Artifact and Categorize Artifact insert a new caller-supplied artifact_id, non-NULL Name and location_uri, nullable description, and an existing artifact_type_id. No existing parent artifact is required.",
            "The application service inserts the base row before the applicable subtype, timestamp and initial artifact_version in one transaction. Omitted or explicit NULL description stores NULL; a supplied empty string is preserved. Commit before returning artifactId/versionId; roll back every related insert on failure.",
            "Read existing artifact rows for the supplied link, validation, version and requirement-association operations; the approved category remains immutable.",
        ],
        "TB-artifact-version": [
            "Create Artifact and Categorize Artifact use the caller-supplied required versionId for the initial version. Manage Artifact Versions allocates a server-generated version_id for each subsequent version. In both paths enforce the VARCHAR(64) primary key; SQL does not automatically generate this string key.",
            "Insert the version with valid artifact_id, explicit created_by_stakeholder_id and server timestamp ts_created_at foreign keys. The initial change_comment is NULL; subsequent nullable comments preserve supplied text, including an empty string. Insert the timestamp and version atomically, committing before the successful response and rolling back both on failure.",
            "Read existing versions and related artifact, creator and timestamp records as needed by these supplied operations.",
        ],
        "TB-traceability-link": [
            "Manage Traceability Links allocates a unique opaque server-generated link_id of at most 64 characters, validates artifact references and resolves exact kind/status literals to existing integer lookup IDs. Only omitted traceStatus selects PROPOSED.",
            "Atomically insert one row and commit before returning linkId; roll back on generated primary-key collision or storage failure. Existing source/target/kind combinations do not prevent insertion of a separate link with a different link_id.",
            "Read an existing link and its endpoint/kind/rule data for Validate Trace Links. Resolve VALID or BROKEN to its trace_status_id and update that status on the same link in one transaction; commit before returning is_valid and roll back on persistence failure. A false validation result retains the link.",
        ],
        "TB-trace-evidence": [
            "Add Trace Evidence allocates an opaque server-generated evidence_id of at most 64 characters and enforces its primary-key uniqueness; SQL does not generate this string key.",
            "Validate the existing trace_link_id and explicit created_by_stakeholder_id, insert a server timestamp, and insert trace_evidence with its ts_recorded_at foreign key in the same transaction. Nullable rationale/notes preserve supplied text, including empty strings; omission or explicit NULL stores NULL. Commit before returning evidence_id and roll back all related inserts on failure.",
            "Read referenced link, stakeholder and timestamp records for the supplied operation. Evidence modification attribution remains an explicit partial coverage gap under REQ-040.",
        ],
        "TB-traceability-rule": [
            "Define Traceability Rules allocates a server-generated rule_id, enforces its VARCHAR(64) primary key, and inserts the rule with nullable free-form rule_description. Preserve a supplied empty string; omission or explicit NULL stores NULL.",
            "Insert the rule and its permitted-kind/applicable-type junction rows in one transaction, validating all existing lookup IDs. Commit before returning rule_id; on any failure roll back the rule and all new junction rows together.",
            "Validate Trace Links reads the selected rule and its permitted-kind/applicable-type associations through the application service and persistence adapter.",
        ],
        "TB-rule-allowed-link-kind-junction": [
            "Define Traceability Rules inserts each distinct (rule_id, link_kind_id) association after validating the rule and fixed lookup reference, enforcing the composite primary key. These inserts share the rule-creation transaction and its commit/rollback outcome.",
            "Validate Trace Links reads the permitted link-kind IDs for the selected rule; these are lower-level persistence operations within the supplied use cases.",
        ],
        "TB-trace-rule-artifacttype-junction": [
            "Define Traceability Rules inserts each distinct (rule_id, artifact_type_id) association after validating the rule and fixed lookup reference, enforcing the composite primary key. These inserts share the rule-creation transaction and its commit/rollback outcome.",
            "Validate Trace Links reads the permitted endpoint ArtifactType IDs for the selected rule; these are lower-level persistence operations within the supplied use cases.",
        ],
        "TB-req-stakeholder-junction": [
            "Associate Stakeholders uses the application service and persistence adapter to validate the existing artifact_requirement and stakeholder references and read existing associations. Within one transaction insert only missing composite-key pairs and preserve already-associated rows.",
            "Commit all new associations before returning the existing success or partial_success response with status, message and associated_stakeholders; on persistence failure roll back all new rows. The UI never accesses this table directly.",
        ],
    }
    subtype_tables = {"TB-" + table.replace("_", "-"): (public, table, column)
                      for public, (_, table, column, _) in SUBTYPE_FIELDS.items()}
    lookup_tables = {"TB-artifact-type", "TB-trace-link-kind", "TB-trace-status"}
    for table in tables:
        ident = table["id"]
        if ident in lookup_tables:
            transactions[ident] = ["Initialize only the fixed source enumeration vocabulary and enforce its source key/name constraints. Read these lookup rows to resolve exact enum literals to existing integer IDs for the supplied use cases; runtime vocabulary extension is outside this baseline."]
        if ident in subtype_tables:
            public, physical, metadata = subtype_tables[ident]
            columns = {column["name"]: column for column in sources[ident]["columns"]}
            source_type = columns[metadata]["data_type"]
            length = int(re.fullmatch(r"VARCHAR\((\d+)\)", source_type).group(1))
            table["invariants"] = [
                f"artifact_id is the {physical} PRIMARY KEY and a foreign key to artifact.artifact_id; it is unique and non-NULL.",
                f"{metadata} is nullable free-form {source_type} text of at most {length} characters. NULL and a supplied empty string are distinct valid values; no metadata enumeration or conditional requiredness is imposed.",
            ]
            copied_name = ""
            if physical == "artifact_hardware":
                table["invariants"].append("name is non-NULL VARCHAR(120), copied from the completed base artifact Name; the nullable part_number does not replace this name.")
                copied_name = " Copy the non-NULL base artifact Name into artifact_hardware.name."
            transactions[ident] = [
                f"Create Artifact and Categorize Artifact insert the matching {physical} subtype row only after its new base artifact row, enforcing the artifact_id primary/foreign key in the same base/subtype/timestamp/initial-version transaction.{copied_name}",
                f"Map optional {public} to {metadata}. Omission or explicit NULL stores NULL; otherwise preserve free-form text, including an empty string, within the source {source_type} limit. Commit all related rows before success and roll back all related inserts on failure.",
                f"Read this matching subtype with the base artifact when reconstructing its existing representation; these are lower-level persistence steps within the supplied operations.",
            ]
            changes.append({"artifact": ident, "basis": f"Source {physical} keys and nullable {source_type}; approved optional subtype inputs", "change": "Design-side correction: align subtype table invariants with nullable free-form metadata, source length and retained primary/foreign keys; preserve the copied required hardware name"})
            if ident == "TB-artifact-requirement":
                for index in table.get("indexes", []):
                    if index.get("columns") == ["priority"]:
                        index["reason"] = "Optional inferred index proposal for queries on supplied free-form priority text; no predefined priority vocabulary is imposed and no new query workflow is adopted."
                changes.append({"artifact": ident, "basis": "Source nullable VARCHAR(20), without an enumeration", "change": "Design-side correction: remove the inferred High/Medium/Low vocabulary from the adjacent index rationale"})
        if ident == "TB-structured-timestamp":
            table["invariants"] = ["Year 1-9999; Month 1-12; valid Gregorian calendar Day; Hour 0-23; Minute 0-59."]
        if ident == "TB-artifact":
            table["invariants"][0] = "artifact_id is a unique non-NULL VARCHAR(64) primary key; no identifier regex beyond the supplied source type/length is imposed."
            changes.append({"artifact": ident, "basis": "Source VARCHAR(64) primary key without a regex constraint", "change": "Design-side correction: replace the unspecific inferred UML identifier format with the actual source type/length constraint"})
        if ident == "TB-traceability-link":
            table["invariants"].append("link_id PRIMARY KEY is the link identity uniqueness constraint; repeated source_artifact_id / target_artifact_id / link_kind_id combinations are permitted with different link_id values.")
        if ident == "TB-artifact-version":
            for decision in table.get("decisions", []):
                if decision["choice"] == "Generate version_id automatically upon insertion":
                    decision.update({"choice": "Use caller-supplied initial versionId and server-generated subsequent version_id", "rationale": "The approved six required creation inputs include versionId; the separate Manage Artifact Versions contract allocates subsequent IDs on the server. Both paths enforce the same source VARCHAR(64) primary key.", "alternative": "Require one ID-allocation path for every version, which conflicts with the supplied creation and subsequent-version contracts.", "basis": "derived"})
            changes.append({"artifact": ident, "basis": "Approved creation inputs and supplied Manage Artifact Versions contract", "change": "Design-side correction: distinguish caller-supplied initial version identity from server-generated subsequent identity in the adjacent decision"})
        if ident == "TB-trace-evidence":
            for decision in table.get("decisions", []):
                if decision["choice"] == "evidence_id is generated as a UUID":
                    decision.update({"choice": "Allocate an opaque server-generated evidence_id of at most 64 characters", "rationale": "The supplied Add Trace Evidence operation returns a server-allocated VARCHAR(64) primary key. A UUID may implement this allocation but is not a new caller format restriction.", "alternative": "Use another server-side allocation strategy within the same source length and uniqueness constraints.", "basis": "derived"})
            changes.append({"artifact": ident, "basis": "Actual supplied service identity contract and source VARCHAR(64) primary key", "change": "Design-side correction: describe opaque server allocation; retain UUID as an implementation possibility rather than a mandatory external format"})
        if ident in transactions:
            table["transactions"] = transactions[ident]
            changes.append({"artifact": ident, "basis": "Existing eight use-case contracts, source key/reference constraints and approved scope", "change": "Design-side correction: replace legacy generic maintenance narratives with only adopted lower-level initialization, insert/read and, for link validation, status-update operations; no new application operation or upstream schema change"})


def nullable_column(column: dict) -> bool:
    text = column.get("constraints", "").upper()
    return "NOT NULL" not in text and "PRIMARY KEY" not in text


def data_dictionary(inputs: dict, use_cases: list[dict], field_policy: dict) -> dict:
    fields = []
    for table in inputs["tables"]:
        for column in table["columns"]:
            generated = "AUTO_INCREMENT" in column.get("constraints", "")
            field_format = column.get("description") or "Source-defined key/reference"
            if table["name"] == "structured_timestamp":
                field_format = {"Year": "Integer 1-9999 (user-confirmed range; display may use leading zeroes)", "Month": "Integer 1-12", "Day": "Valid Gregorian calendar day for Year and Month", "Hour": "Integer 0-23", "Minute": "Integer 0-59"}.get(column["name"], field_format)
            fields.append({
                "id": "DATA-" + table["name"] + "." + column["name"],
                "context": "database", "name": column["name"], "table": table["name"],
                "type": column["data_type"], "format": field_format,
                "nullable": nullable_column(column), "required": not generated and not nullable_column(column),
                "required_context": "SQL insert value; automatic keys need not be supplied",
                "value_origin": "database generated" if generated else "mapped request / server / existing record",
                "omission_policy": "Generate key" if generated else "Store NULL" if nullable_column(column) else "Supply valid value",
                "constraints": column.get("constraints", ""), "source_ids": [table["design_input_id"], column["source_reference"]],
                "basis": "source_model_projection",
            })
    policy = {f["name"]: f for f in field_policy.get("fields", [])}
    for uc in use_cases:
        for direction in ("inputs", "outputs"):
            for field in uc[direction]:
                name = field["name"]
                p = policy.get(name, {})
                entry = {"id": f"DATA-{uc['id']}.{direction}.{name}", "context": direction,
                         "use_case_id": uc["id"], "name": name, "type": field["type"],
                         "format": p.get("format", field.get("format", "See typed service contract")),
                         "required": field.get("required", True), "nullable": field.get("nullable", False),
                         "required_context": "Request presence" if direction == "inputs" else "Response presence",
                         "omission_policy": p.get("omission_policy", "Reject missing required request" if field.get("required", True) else "Store NULL for absent nullable data"),
                         "validation_rules": p.get("validation_rules", []), "source_ids": [uc["id"]], "basis": "validated_agent_contract"}
                entry["storage_mapping"] = storage_mapping(uc["id"], name)
                fields.append(entry)
                field["data_dictionary_id"] = entry["id"]
    return {"fields": fields, "required_nullable_semantics": "Required describes presence within the named request/response/insert context. Nullable describes whether the value can be NULL. A server-generated NOT NULL value is not a required user input."}


def storage_mapping(use_case_id: str, name: str) -> list[str]:
    """Map public aliases to existing physical fields without renaming sources."""
    norm = re.sub(r"_", "", name).lower()
    if norm == "description" and use_case_id == "UC-define-traceability-rules":
        return ["traceability_rule.rule_description"]
    mappings = {
        "artifactid": ["artifact.artifact_id"], "name": ["artifact.Name"],
        "versionid": ["artifact_version.version_id"],
        "type": ["artifact_type.type_name", "artifact.artifact_type_id"],
        "locationuri": ["artifact.location_uri"], "description": ["artifact.description"],
        "sourceartifactid": ["traceability_link.source_artifact_id"],
        "targetartifactid": ["traceability_link.target_artifact_id"],
        "linkkind": ["trace_link_kind.kind_name", "traceability_link.link_kind_id"],
        "tracestatus": ["trace_status.status_name", "traceability_link.trace_status_id"],
        "linkid": ["traceability_link.link_id"], "tracelinkid": ["trace_evidence.trace_link_id"],
        "ruleid": ["traceability_rule.rule_id"], "ruledescription": ["traceability_rule.rule_description"],
        "rationale": ["trace_evidence.rationale"], "notes": ["trace_evidence.notes"],
        "evidenceid": ["trace_evidence.evidence_id"], "changecomment": ["artifact_version.change_comment"],
        "tscreatedat": ["artifact_version.ts_created_at"],
        "requirementartifactid": ["req_stakeholder_junction.req_artifact_id"],
        "stakeholderids": ["req_stakeholder_junction.stakeholder_id"],
        "associatedstakeholders": ["req_stakeholder_junction.stakeholder_id"],
        "permittedlinkkinds": ["rule_allowed_link_kind_junction.link_kind_id"],
        "applicableartifacttypes": ["trace_rule_artifacttype_junction.artifact_type_id"],
    }
    if norm == "createdbystakeholderid":
        table = "trace_evidence" if use_case_id == "UC-add-trace-evidence" else "artifact_version"
        return [table + ".created_by_stakeholder_id"]
    for public, (_, table, column, _) in SUBTYPE_FIELDS.items():
        if norm == public.lower():
            return [table + "." + column]
    return mappings.get(norm, [])


def canonical_format(use_case_id: str, field: dict, inputs: dict) -> str:
    name = field["name"]
    norm = name.replace("_", "").lower()
    enum_name = {"type": "ArtifactType", "linkkind": "TraceLinkKind", "tracestatus": "TraceStatus"}.get(norm)
    if enum_name:
        values = next(c["literals"] for c in inputs["classes"] if c["name"] == enum_name)
        return enum_name + " literal: " + ", ".join(values)
    mapping = storage_mapping(use_case_id, name)
    columns = {t["name"] + "." + c["name"]: c for t in inputs["tables"] for c in t["columns"]}
    if norm == "isvalid":
        return "Boolean true or false"
    if norm == "status":
        return "Existing association outcome: success or partial_success"
    if norm == "message":
        return "Human-readable operation feedback; no source maximum length"
    if mapping:
        col = columns[mapping[-1] if norm in {"type", "linkkind", "tracestatus"} else mapping[0]]
        dtype = col["data_type"]
        if "array" in str(field.get("type", "")).lower():
            suffix = "; source length applies to each string element" if dtype.startswith("VARCHAR(") else "; each element is an existing integer lookup ID" if dtype in {"INT", "INTEGER"} else ""
            return f"Array of {dtype} values referencing " + mapping[0] + suffix
        length = re.search(r"VARCHAR\((\d+)\)", dtype)
        if length:
            return f"String, maximum {length.group(1)} characters; no additional character-set restriction"
        if dtype == "TEXT":
            return "Free-form text; no source maximum length or character-set restriction"
        if dtype == "INT":
            return "Integer value referencing " + mapping[0]
    return str(field.get("type", "String")) + " value from the detailed use-case contract"
