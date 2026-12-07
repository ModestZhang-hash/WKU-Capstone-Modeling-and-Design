"""Bounded prompts for one local Design AI Agent; output schemas are contractual."""

from __future__ import annotations

from traceability_crew.design.agent import compact


COMMON = (
    "Return only valid JSON. No markdown or TBD. Use only the supplied IDs. "
    "These requirements are active reviewed candidates, not all individually approved. "
    "Use 'derived' for consequences of supplied evidence and 'inferred' for your engineering choices. "
    "For every inferred choice, explain the rationale and an alternative. "
    "Do not invent new business goals, roles, classes, or tables. "
    "Produce concrete behavior that a coder and tester can use."
)


def architecture(inputs: dict) -> str:
    evidence = {
        "requirements": [{"id": r["requirement_id"], "text": r["requirement_text"]} for r in inputs["requirements"]],
        "use_cases": [{"id": u["design_input_id"], "name": u["name"]} for u in inputs["use_cases"]],
        "classes": [c["name"] for c in inputs["classes"]],
        "tables": [t["name"] for t in inputs["tables"]],
        "supplemental_guidance": inputs["guidance"],
        "review_cautions": inputs["evaluation"][:3500],
    }
    return (
        COMMON + " Design the high-level layered component architecture. Include presentation, application, domain, and persistence layers, with clear boundaries and dependencies. "
        "Use exact source IDs only, never compressed ranges such as REQ-036-040. Cite the supplemental guidance ID for ArtifactFactory. "
        "Shape: {\"components\":[{\"id\":\"CMP-...\",\"name\":\"...\",\"layer\":\"presentation|application|domain|persistence\",\"responsibility\":\"...\",\"source_ids\":[\"REQ-...|UC-...\"]}],"
        "\"connections\":[{\"from\":\"CMP-...\",\"to\":\"CMP-...\",\"purpose\":\"...\"}],"
        "\"decisions\":[{\"id\":\"DEC-...\",\"choice\":\"...\",\"rationale\":\"...\",\"alternative\":\"...\",\"basis\":\"derived|inferred\",\"source_ids\":[\"REQ-...\"]}],"
        "\"creation_metadata_policy\":{\"location_uri\":\"explicit request input\",\"creator_id\":\"explicit request input\",\"version_timestamp\":\"server generated at commit\"}} "
        "The creation metadata policy must explain how artifact.location_uri, artifact_version.created_by_stakeholder_id and artifact_version.ts_created_at are supplied. Evidence: " + compact(evidence)
    )


def use_case(inputs: dict, item: dict) -> str:
    if item["name"] == "Categorize Artifact":
        literals = next(c["literals"] for c in inputs["classes"] if c["name"] == "ArtifactType")
        fields = ["artifactId", "name", "versionId", "type", "locationUri", "createdByStakeholderId"]
        contract = {"designs": [{
            "id": "UC-categorize-artifact", "summary": "Category selection during initial artifact creation",
            "preconditions": ["The six required creation inputs are supplied; the artifact does not already exist."],
            "inputs": [{"name": name, "type": "ArtifactType" if name == "type" else "String", "required": True} for name in fields],
            "outputs": [{"name": "artifactId", "type": "String"}, {"name": "versionId", "type": "String"}],
            "main_flow": [
                "The user selects one ArtifactType literal and supplies artifactId, name, versionId, type, locationUri, and createdByStakeholderId.",
                "Validate all six required inputs and the selected ArtifactType literal.",
                "Call createArtifact(artifactId,name,versionId,type,locationUri,createdByStakeholderId) with that literal.",
                "The delegated atomic createArtifact operation inserts the base artifact, its matching subtype row when defined, a structured_timestamp, and the initial version.",
                "Return artifactId and versionId from createArtifact."],
            "alternate_flows": [{"condition": "SIMULATION_OUTPUT or INTERFACE_DEFINITION selected", "steps": ["The delegated creation inserts no subtype row; it still inserts the base artifact, timestamp, and initial version."]}],
            "errors": [
                {"condition": "Invalid ArtifactType literal", "response": "Reject with INVALID_TYPE."},
                {"condition": "Required input missing", "response": "Reject with MISSING_INPUT."},
                {"condition": "Duplicate artifactId or versionId", "response": "Reject with ID_CONFLICT."},
                {"condition": "Unknown createdByStakeholderId", "response": "Reject with INVALID_CREATOR."},
                {"condition": "Attempted reclassification of existing artifact", "response": "Reject with TYPE_IMMUTABLE; existing artifact type is not changed."}],
            "state_changes": ["The delegated atomic Create Artifact operation persists the selected type, subtype if present, and initial version for a new artifact only."],
            "service": {"operation": "createArtifact", "method": "POST", "path": "/artifacts/create", "request_fields": fields, "response_fields": ["artifactId", "versionId"], "errors": ["INVALID_TYPE", "MISSING_INPUT", "ID_CONFLICT", "INVALID_CREATOR", "TYPE_IMMUTABLE"]},
            "ui": {"view": "Create Artifact category selection", "actions": ["Select type and submit creation"], "fields": fields},
            "category_options": literals, "source_ids": ["REQ-001", "REQ-008"], "subtype_mapping": [], "hardware_name_source": "base artifact name",
            "decisions": [{"choice": "Category is selected during creation and immutable thereafter", "rationale": "Changing type later would conflict with subtype rows and version records that do not snapshot type", "alternative": "Implement a separate transactional reclassification with migration and versioned type history", "basis": "inferred"}]
        }]}
        return (
            COMMON + " Produce your detailed UC-categorize-artifact design using the following concrete contract as a baseline. "
            "Preserve its JSON field types, exact six-input service contract, all eight enum options, and source IDs. "
            "You may improve validation, error, and UI details, but do not add an endpoint, input, database uniqueness rule, authentication policy, or type mutation. "
            "The normal flow must delegate to createArtifact; the service creates the subtype and initial version atomically. "
            "Return JSON only. Baseline contract: " + compact(contract)
        )
    req_ids = set(item["requirement_ids"])
    table_names = {
        "Create Artifact": ["artifact", "artifact_type", "artifact_version", "structured_timestamp", "stakeholder", "artifact_requirement", "artifact_model", "artifact_code", "artifact_test", "artifact_hardware", "artifact_document"],
        "Categorize Artifact": ["artifact", "artifact_type"],
        "Manage Traceability Links": ["traceability_link", "trace_link_kind", "trace_status", "artifact"],
        "Validate Trace Links": ["traceability_link", "traceability_rule", "rule_allowed_link_kind_junction", "trace_rule_artifacttype_junction"],
        "Associate Stakeholders": ["req_stakeholder_junction", "artifact_requirement", "stakeholder"],
        "Add Trace Evidence": ["trace_evidence", "structured_timestamp", "stakeholder", "traceability_link"],
        "Manage Artifact Versions": ["artifact_version", "artifact", "structured_timestamp", "stakeholder"],
        "Define Traceability Rules": ["traceability_rule", "rule_allowed_link_kind_junction", "trace_rule_artifacttype_junction", "artifact_type", "trace_link_kind"],
    }.get(item["name"], [])
    evidence = {
        "use_case": item,
        "requirements": [r for r in inputs["requirements"] if r["requirement_id"] in req_ids],
        "class_names": [c["name"] for c in inputs["classes"]],
        "relevant_tables": [t for t in inputs["tables"] if t["name"] in table_names],
        "guidance": inputs["guidance"] if item["name"] == "Create Artifact" else None,
        "review_cautions": inputs["evaluation"][:2500],
    }
    creation_rule = (
        " For Create Artifact, choose an explicit implementable policy: request includes locationUri and createdByStakeholderId "
        "in addition to artifactId, name, versionId, type; server generates the initial version timestamp; "
        "validate creator references an existing stakeholder; create artifact and initial version atomically. "
        "Use ONLY exact ArtifactType literals: REQUIREMENT_SPEC, ARCHITECTURE_MODEL, SOURCE_CODE, TEST_CASE, HARDWARE_SPEC, SIMULATION_OUTPUT, DOCUMENT, INTERFACE_DEFINITION. "
        "The exact subtype map is REQUIREMENT_SPEC->artifact_requirement, ARCHITECTURE_MODEL->artifact_model, "
        "SOURCE_CODE->artifact_code, TEST_CASE->artifact_test, HARDWARE_SPEC->artifact_hardware, DOCUMENT->artifact_document. "
        "SIMULATION_OUTPUT and INTERFACE_DEFINITION have NO subtype table. "
        "Return this map explicitly as subtype_mapping [{type,table}], with JSON null for those two table values. "
        "Nullable subtype fields are stored as NULL when omitted; artifact_hardware.name is copied from base artifact name and MUST NOT be NULL. "
        "The transaction order MUST be: begin transaction; validate IDs/type/creator; insert base artifact; "
        "insert subtype row (if one exists) with exact table columns; insert structured_timestamp; insert artifact_version; commit. "
        "The globally unique versionId must be checked before insertion. Do not insert a subtype before its artifact parent. "
        "Never write 'default or NULL': choose NULL for absent nullable subtype columns. "
        "Set artifact_version.change_comment to NULL because this request contract has no changeComment input. "
        "Missing or invalid creator goes in errors with one clear rejection response, not in alternate_flows. "
        "Return hardware_name_source as 'base artifact name' and state it in the hardware branch; artifact_hardware.name is NOT NULL. "
        "The instructor guidance only lists POSSIBLE artifactId/name/version/type inputs. Do not attribute locationUri or createdByStakeholderId "
        "to that guidance: these extra request inputs are inferred design decisions required to satisfy NOT NULL database fields. "
        "The decision that chooses explicit URI/creator request fields MUST have basis='inferred', even though its rationale cites source constraints. "
        "Do not invent artifact status or say a user may be prompted for extra fields. Executable flows must choose one behavior, not alternatives. "
        "Do not create traceability links automatically. Record these as inferred decisions, since instructor guidance only listed possible inputs. "
        "Do not assert an authentication requirement or verified user role absent evidence."
        if item["name"] == "Create Artifact" else ""
    )
    other_rules = {
        "Categorize Artifact": "This is the category-selection view of the SAME Create Artifact operation, not another creation endpoint. Reuse exactly service operation=createArtifact, method=POST, path=/artifacts/create; inputs and service.request_fields are EXACTLY [artifactId,name,versionId,type,locationUri,createdByStakeholderId], all required. Outputs and service.response_fields contain artifactId and versionId. No extra description or artifactType input. The actor explicitly selects the type ENUM LITERAL from ALL EIGHT values: REQUIREMENT_SPEC, ARCHITECTURE_MODEL, SOURCE_CODE, TEST_CASE, HARDWARE_SPEC, SIMULATION_OUTPUT, DOCUMENT, INTERFACE_DEFINITION. Return these eight as category_options. Pass the literal type, NOT a mapped artifact_type_id, to createArtifact. Main flow MUST call createArtifact with all six explicit inputs; it delegates persistence to that atomic operation, which creates the base artifact, matching subtype row when one exists, timestamp, and initial version. Do not independently insert a base artifact, generate artifactId/versionId when omitted, or invent uniqueness for name/locationUri; only artifactId/versionId are unique. The artifact row has a NOT NULL type, six type-specific subtype tables, and versions do not snapshot type. Therefore reject reclassification of an existing artifact as an inferred consistency policy; do not UPDATE artifact_type_id on an existing row. Include attempted reclassification in errors. No unspecified defaults or optional-input branches. If an error message lists allowed enum literals, it must include all eight, else say simply 'invalid ArtifactType'.",
        "Manage Traceability Links": "If traceStatus is omitted, choose exactly PROPOSED as an inferred default; if an invalid value is supplied, reject it. Never say 'reject or default'. Use TraceStatus literals exactly. Because inputs and the main flow accept optional traceStatus, include traceStatus in service.request_fields as an optional request field; the service contract must not silently drop it.",
        "Validate Trace Links": "Use explicit ruleId input to select exactly one rule; reject missing/unknown ruleId. Do not discuss multiple-rule selection because ruleId already selects the rule. "
                                "The declared class method is isLinkValid(source:Artifact, target:Artifact):Boolean; call it with retrieved source and target ARTIFACT OBJECTS, never with ruleId/linkKindId. "
                                "Because that signature lacks linkKind, construct a request-scoped TraceabilityRule instance with the candidate kind from the retrieved traceability_link bound immutably before calling isLinkValid(source,target). Never infer link kind from the two Artifact objects. "
                                "The rule method checks its bound candidate kind against permittedLinkKinds and both artifact types against its rule-artifact-type associations. Record the request-scoped binding as inferred. "
                                "Also check linkKind against rule_allowed_link_kind_junction. Choose and state that all checks true maps to VALID and any false maps to BROKEN TraceStatus as an inferred decision.",
        "Associate Stakeholders": "Only requirement artifacts may be associated via req_stakeholder_junction. Insert junction rows only. "
                                  "The subtype table is named artifact_requirement, not requirement_artifact. "
                                  "Inputs are only requirement_artifact_id and stakeholder_ids; do not add performing_stakeholder_id because no storage or behavior uses it. "
                                  "Do not create or alter traceability_link or trace_evidence records; those require a trace link. "
                                  "Junction rows are requirement-stakeholder ASSOCIATIONS, never traceability links; refer to existing junction associations, not existing links. Do not add a disassociation operation: this use case only covers association. Return a fixed response, not 'if requested'.",
        "Add Trace Evidence": "Require createdByStakeholderId as explicit input and validate the stakeholder exists. Generate and INSERT a structured_timestamp row on the server. "
                              "Missing creator is an error; do not infer it from session/context even as an alternate flow. Never substitute a default creator or timestamp. rationale and notes are nullable and their inputs must be required=false. When either is omitted, persist SQL NULL for that column and complete the operation. Do not put empty/null/missing rationale or notes in errors as rejection conditions.",
        "Manage Artifact Versions": "Choose exactly one versionId policy: generate a UUID v4 identifier, check uniqueness against artifact_version.version_id, and return a conflict on collision. Record this as inferred. "
                                    "Require createdByStakeholderId as explicit request input and validate it. "
                                    "Generate and INSERT a structured_timestamp row on the server; do not rely on an unspecified current timestamp record. "
                                    "If optional changeComment is absent, store NULL. Do not add authentication or permission checks: upstream supplies no identity/credential model.",
        "Define Traceability Rules": "Persist allowed link kinds and artifact-type associations via rule_allowed_link_kind_junction and trace_rule_artifacttype_junction. traceability_rule.rule_id is a unique opaque VARCHAR(64), while rule_description is NULLABLE. Make description input required=false. In the main flow, explicitly insert NULL into rule_description when description is omitted; omission is a successful path, never an error condition or INVALID_DESCRIPTION response. Generate rule_id as a server-side UUIDv4 string, check uniqueness before insertion, and reject an unlikely collision without inserting partial junction rows. Never derive rule_id by hashing description or other non-unique inputs. Record UUIDv4 as an inferred choice. Do not invent a UML prefix. Do not add authentication or permission checks: upstream supplies no identity/credential model.",
    }
    return (
        COMMON + " Design this one use case, including detailed normal, alternate, and error behavior plus service and UI contracts. "
        + creation_rule + other_rules.get(item["name"], "") + " Executable flows must choose one behavior and never leave a default or error policy to later configuration. "
        "Do not add authentication, authorization, permission, or 401/403 responses without an upstream identity model; none is supplied here. " +
        "Do not assert that the inferred System User is a verified real-world role. "
        "Shape: {\"designs\":[{\"id\":\"EXACT_USE_CASE_ID\",\"summary\":\"...\",\"preconditions\":[\"...\"],"
        "\"inputs\":[{\"name\":\"...\",\"type\":\"...\",\"required\":true}],"
        "\"outputs\":[{\"name\":\"...\",\"type\":\"...\"}],\"main_flow\":[\"ordered step...\"],"
        "\"alternate_flows\":[{\"condition\":\"...\",\"steps\":[\"...\"]}],"
        "\"errors\":[{\"condition\":\"...\",\"response\":\"...\"}],\"state_changes\":[\"...\"],"
        "\"service\":{\"operation\":\"...\",\"method\":\"POST|GET|PUT|PATCH|DELETE\",\"path\":\"/...\","
        "\"request_fields\":[\"...\"],\"response_fields\":[\"...\"],\"errors\":[\"...\"]},"
        "\"ui\":{\"view\":\"...\",\"actions\":[\"...\"],\"fields\":[\"...\"]},"
        "\"subtype_mapping\":[{\"type\":\"EXACT_ENUM_LITERAL\",\"table\":\"artifact_* or null\"}],"
        "\"category_options\":[\"EXACT_ENUM_LITERAL\"],"
        "\"hardware_name_source\":\"base artifact name\","
        "\"source_ids\":[\"REQ-...\"],\"decisions\":[{\"choice\":\"...\",\"rationale\":\"...\","
        "\"alternative\":\"...\",\"basis\":\"inferred|derived\"}]}]} "
        "Use EXACT_USE_CASE_ID = " + item["design_input_id"] + ". Evidence: " + compact(evidence)
    )


def classes(inputs: dict, batch: list[dict]) -> str:
    class_tables = {
        "ArtifactType": "artifact_type", "TraceLinkKind": "trace_link_kind", "TraceStatus": "trace_status",
        "StructuredTimestamp": "structured_timestamp", "Stakeholder": "stakeholder", "Artifact": "artifact",
        "Version": "artifact_version", "TraceabilityLink": "traceability_link", "TraceEvidence": "trace_evidence",
        "TraceabilityRule": "traceability_rule", "RequirementArtifact": "artifact_requirement",
        "ModelArtifact": "artifact_model", "CodeArtifact": "artifact_code", "TestArtifact": "artifact_test",
        "HardwareArtifact": "artifact_hardware", "DocumentArtifact": "artifact_document",
    }
    relevant_names = {class_tables[c["name"]] for c in batch if c["name"] in class_tables}
    evidence = {"classes": batch,
                "relationships": [r for r in inputs["class_relationships"] if r.get("source") in {c["name"] for c in batch} or r.get("target") in {c["name"] for c in batch}],
                "corresponding_tables": [t for t in inputs["tables"] if t["name"] in relevant_names]}
    factory_rule = (
        " ArtifactFactory special case: Artifact is abstract; its six concrete modeled subclasses cover REQUIREMENT_SPEC->RequirementArtifact, "
        "ARCHITECTURE_MODEL->ModelArtifact, SOURCE_CODE->CodeArtifact, TEST_CASE->TestArtifact, HARDWARE_SPEC->HardwareArtifact, DOCUMENT->DocumentArtifact. "
        "SIMULATION_OUTPUT and INTERFACE_DEFINITION have no modeled concrete subclass. To make all eight values creatable without changing upstream files, "
        "define one inferred design-only GenericArtifact extends Artifact, represented in supporting_classes and used for those two values with only base artifact persistence. "
        "Return type_dispatch with all eight exact enum values and target_class names. "
        "Keep the declared create(artifactId,name,versionId,type):Artifact signature. This factory constructs the in-memory domain object and initial Version identifier; "
        "the service layer supplies locationUri and creatorId from request and timestamp from server for persistence. "
        "Do not call imaginary ArtifactType methods such as getDocument(). Record GenericArtifact as an inferred design decision with an alternative."
        if any(c["name"] == "ArtifactFactory" for c in batch) else ""
    )
    trace_rule = (
        " TraceabilityRule special case: the declared isLinkValid(source:Artifact,target:Artifact):Boolean signature has no link-kind argument. "
        "Define an inferred immutable, request-scoped candidateKind binding on the rule instance, set from the traceability_link being validated before this method is called. "
        "In isLinkValid, reject null artifacts; compare the bound candidateKind with permittedLinkKinds; load the allowed ArtifactType set for ruleId from trace_rule_artifacttype_junction and require BOTH source.ArtifactType and target.ArtifactType to be members; return false if either is absent. This is an inferred symmetric policy because the junction has no source/target direction column. "
        "Never claim the link kind can be determined from only source and target Artifacts, and never use shared mutable rule state. "
        "Return a validation_context object with candidate_kind_binding and lifecycle strings, and record rationale/alternative for this inferred bridge."
        if any(c["name"] == "TraceabilityRule" for c in batch) else ""
    )
    return (
        COMMON + " Design each supplied class, including every existing operation and any minimal methods needed for its responsibility. "
        "Preserve enum values, inheritance, and declared signatures. For an enum, methods may be empty but enum_literals MUST contain every source literal exactly, with no omissions or additions; list them explicitly in an invariant too. "
        "Keep logic and error names language-neutral: use domain error codes rather than Java/Python exception class names. "
        "Specify complete validation, not simplified placeholder validation. "
        "A column marked NULLABLE remains optional; do not claim it is always required or reject null solely for that column. "
        + factory_rule + trace_rule +
        "Shape: {\"designs\":[{\"id\":\"CL-...\",\"responsibility\":\"...\","
        "\"enum_literals\":[\"EXACT_SOURCE_LITERAL\"],\"methods\":[{\"name\":\"...\",\"parameters\":[\"name:type\"],\"returns\":\"type\","
        "\"logic\":[\"ordered step...\"],\"errors\":[\"...\"]}],\"invariants\":[\"...\"],"
        "\"source_ids\":[\"CL-...\"],\"decisions\":[{\"choice\":\"...\",\"rationale\":\"...\",\"alternative\":\"...\",\"basis\":\"inferred|derived\"}],"
        "\"type_dispatch\":[{\"type\":\"ArtifactType literal\",\"target_class\":\"ClassName\"}],"
        "\"supporting_classes\":[{\"id\":\"CLD-genericartifact\",\"name\":\"GenericArtifact\",\"extends\":\"Artifact\",\"handled_types\":[\"...\"],\"purpose\":\"...\",\"basis\":\"inferred\",\"source_ids\":[\"CL-artifact\",\"CL-artifacttype\"]}]}]} "
        "For CL-traceabilityrule include validation_context:{candidate_kind_binding:'...',lifecycle:'...'}. "
        "Return exactly these IDs: " + compact([c["design_input_id"] for c in batch]) + ". Evidence: " + compact(evidence)
    )


def tables(batch: list[dict]) -> str:
    return (
        COMMON + " Design data integrity and access for each table. Preserve supplied columns and constraints; do not add columns. "
        "Only propose indexes when justified by a concrete access pattern. Do not repeat an existing PRIMARY KEY or UNIQUE single-column index. "
        "The trace_status lookup table defines vocabulary only; it does not by itself enforce status transitions, so do not invent transition rules. "
        "For artifact_version and trace_evidence, created_by_stakeholder_id comes from an explicit service input and is validated against stakeholder; never infer it from an authenticated user, login, or session. "
        "For artifact_version, the service generates and inserts structured_timestamp and passes its ts_id as ts_created_at; the caller does not supply a timestamp row ID. An omitted change_comment remains NULL. "
        "For traceability_rule, rule_id is source VARCHAR(64) and rule_description is NULLABLE; omission stores NULL. Do not propose an integer rule_id or make description required. "
        "Do not update traceability_rule.rule_id after creation: junction rows refer to it and no cascading key migration is supplied. "
        "Shape: {\"designs\":[{\"id\":\"TB-...\",\"purpose\":\"...\",\"keys\":[\"...\"],"
        "\"indexes\":[{\"columns\":[\"exact_column_name\"],\"reason\":\"...\"}],"
        "\"invariants\":[\"...\"],\"transactions\":[\"...\"],\"source_ids\":[\"TB-...\"],"
        "\"decisions\":[{\"choice\":\"...\",\"rationale\":\"...\",\"alternative\":\"...\",\"basis\":\"inferred|derived\"}]}]} "
        "Return exactly these IDs: " + compact([t["design_input_id"] for t in batch]) + ". Evidence: " + compact(batch)
    )


def tests(inputs: dict, batch: list[dict]) -> str:
    evidence = {"requirements": batch,
                "enums": {c["name"]: c["literals"] for c in inputs["classes"] if c["kind"] == "enum"},
                "related_use_cases": [{"id": u["design_input_id"], "name": u["name"], "requirement_ids": u["requirement_ids"]} for u in inputs["use_cases"] if set(u["requirement_ids"]) & {r["requirement_id"] for r in batch}]}
    return (
        COMMON + " Define at least one executable test obligation for EACH requirement. Include observable expected results and a negative or boundary case where relevant. "
        "Use only exact enum literals from evidence; never invent values such as Draft/Approved/Rejected or Requirement/Design. "
        "For REQ-003, test the stored year/month/day/hour/minute components, not an invented display string format. "
        "For REQ-001, the user selects an exact ArtifactType literal; do not infer a type from file extension, content type, or unspecified artifact attributes. "
        "For REQ-005, test separate source and target reference FIELDS; the two fields may hold the same artifact ID. Do not invent a rule that the two artifact IDs must differ. "
        "For REQ-011, Manage Traceability Links generates linkId on the server: create two links without caller-supplied linkId and assert distinct returned IDs. Set id_generation_policy='server-generated' for this design. Do not require a UUID format or ask the caller to supply a duplicate linkId. "
        "For REQ-013, test explicit TraceStatus assignment/update on traceability_link.trace_status_id referencing trace_status; never place link status in trace_evidence. Do not invent event-driven transitions or unspecified transition rules. "
        "For REQ-014, rationale and notes are NULLABLE in trace_evidence: omission stores NULL and must not be rejected solely for omission. "
        "For REQ-015, supply ruleId as a separate validation request input: traceability_link has NO rule_id column. Assert permitted kind produces BOTH status VALID and Boolean true, and forbidden kind produces BOTH status BROKEN and Boolean false. Invalid enum input is rejected before a link is stored. No 'or' alternative and no manual validation fallback. "
        "For REQ-016/017/018/019/021, priority/modelingTool/language/testType/fileFormat subtype columns are NULLABLE free-form strings with only the source column lengths (20/80/50/50/30); test that omission stores NULL and do not reject solely for omission. The separate artifact type input may use ArtifactType, but these subtype strings are not enumerations. Never invent a value list, unspecified invalid-value rejection, or a rule converting an empty string to NULL. "
        "For REQ-020, artifact_hardware.name is NOT NULL and may copy base artifact name; part_number is NULLABLE. "
        "For REQ-023, stakeholder.role is NULLABLE even though the candidate requirement mentions the role attribute; test NULL without rejecting it. "
        "For REQ-024, invalid structured timestamp components are rejected by StructuredTimestamp validation; never store default values as a fallback. "
        "For REQ-037, Manage Traceability Links creates the link and Add Trace Evidence separately stores its justification as trace_evidence.rationale. Test these two steps; do not claim link creation directly stores justification. "
        "For REQ-038, trace_evidence.notes is NULLABLE freeform TEXT; omitted notes store NULL. "
        "For REQ-039, server inserts structured_timestamp(year,month,day,hour,minute) and trace_evidence.ts_recorded_at references ts_id. Do not invent capture_time or an ISO string column. "
        "For REQ-040, created_by_stakeholder_id is explicit Add Trace Evidence input and a validated stakeholder FK. Do not infer login/session or an evidence modification operation. "
        "For REQ-041, Define Traceability Rules generates an opaque unique UUIDv4 rule_id in traceability_rule (VARCHAR(64)); no 'uml:' prefix or caller-supplied rule ID. Test two service creations return distinct IDs; a deterministic unit test may inject a duplicate UUID to check collision rejection without exposing rule_id as a request field. "
        "For REQ-041/042, traceability_rule.rule_description is NULLABLE; distinguish optional description from the required rule_id. "
        "For REQ-004/010/045, requirement-artifact and stakeholder associations are rows in req_stakeholder_junction(req_artifact_id, stakeholder_id), not traceability_link rows or direct stakeholder Artifact fields. Stakeholders are records in stakeholder, NEVER 'stakeholder artifacts'. Verify multiple associated stakeholder IDs and retrieval from that junction. "
        "For REQ-006/007, use only actual TraceLinkKind literals. For REQ-007, first bind the candidate kind to a request-scoped TraceabilityRule instance, then call isLinkValid(sourceArtifact, targetArtifact) with EXACTLY those two Artifact arguments; never pass kind or a link object as a method argument. Verify true for an allowed kind and false for a forbidden kind. Do not invent kinds such as inherit or traceTo. "
        "For REQ-009, test Manage Artifact Versions with server-generated versionId and server-inserted StructuredTimestamp; caller supplies artifactId, explicit creator ID, and optionally changeComment. artifact_version.change_comment is NULLABLE; omission stores NULL and must not block version creation. Do not ask caller to provide versionId or timestamp. "
        "For REQ-023, stakeholder.role is a nullable free-form string; test create and retrieval without inventing a role enum or unrelated CRUD behavior. "
        "For REQ-043, use Define Traceability Rules to create the rule, then create an ordinary link without ruleId via Manage Traceability Links, then call Validate Trace Links with linkId and a SEPARATE explicit ruleId. Read allowed link kinds from rule_allowed_link_kind_junction; a forbidden TraceLinkKind yields Boolean false and sets traceability_link.trace_status_id to BROKEN, while an allowed kind yields true and sets status to VALID. Retain the existing link. VALID/BROKEN are TraceStatus values, never link kinds. traceability_link has no rule_id or status column. Do not leave positive cases optional or use 'if available'. "
        "For REQ-044, rule-to-ArtifactType associations use the existing trace_rule_artifacttype_junction(rule_id,artifact_type_id), not a newly invented field or table. "
        "For REQ-045, use Associate Stakeholders to insert req_stakeholder_junction(req_artifact_id,stakeholder_id) and verify retrieval. stakeholder.role is unrelated to this association and must not be tested or validated here. "
        "Shape: {\"designs\":[{\"id\":\"TEST-REQ-001\",\"requirement_id\":\"REQ-001\","
        "\"design_rule\":\"precise behavior a coder must implement\",\"scenario\":\"...\",\"setup\":\"...\",\"action\":\"...\",\"expected\":\"...\",\"id_generation_policy\":\"server-generated for REQ-011\","
        "\"basis\":\"derived|inferred\"}]} "
        "Return one design per requirement with ID TEST-<requirement_id>. Evidence: " + compact(evidence)
    )
