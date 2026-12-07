"""Author-prepared Design v4 contract migration; no application code or DB I/O."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import re

VERSION = "design.class_alignment.20261027.v4"
APP_ID = "CL-traceabilityapplicationservice"
SQL_SHA256 = "addaabc88e4efa715869b772a2b500561b2993f264c5c32d0f3930ff45fe3585"
UC_METHODS = {
    "UC-create-artifact": "create_artifact", "UC-categorize-artifact": "create_artifact",
    "UC-manage-traceability-links": "create_traceability_link",
    "UC-validate-trace-links": "validate_trace_link",
    "UC-associate-stakeholders": "associate_stakeholders",
    "UC-add-trace-evidence": "add_trace_evidence",
    "UC-manage-artifact-versions": "create_artifact_version",
    "UC-define-traceability-rules": "create_traceability_rule",
    "UC-create-stakeholder": "create_stakeholder", "UC-query-stakeholders": "query_stakeholders",
    "UC-update-stakeholder": "update_stakeholder", "UC-modify-trace-evidence": "modify_trace_evidence",
}
SUBTYPES = {
    "RequirementArtifact": ("priority", "REQUIREMENT_SPEC", 20),
    "ModelArtifact": ("modelingTool", "ARCHITECTURE_MODEL", 80),
    "CodeArtifact": ("language", "SOURCE_CODE", 50),
    "TestArtifact": ("testType", "TEST_CASE", 50),
    "HardwareArtifact": ("partNumber", "HARDWARE_SPEC", 80),
    "DocumentArtifact": ("fileFormat", "DOCUMENT", 30),
}
SUPPORT_NAMES = {"DomainError", "Repository", "SQLServerConfig", "SQLServerRepository"}


def parameter(name: str, type_: str, default: str | None = None) -> dict:
    result = {"name": name, "type": type_}
    if default is not None:
        result["default"] = default
    return result


def method(name: str, params: list[dict], returns: str, logic: list[str],
           errors: list[str] | None = None, kind: str = "instance", source_name: str | None = None) -> dict:
    prefix = [] if kind == "static" else ["cls" if kind == "class" else "self"]
    args = prefix + [p["name"] + ": " + p["type"] + (" = " + p["default"] if "default" in p else "") for p in params]
    return {"name": name, "parameters": params, "returns": returns, "kind": kind,
            "python_signature": f"{name}({', '.join(args)}) -> {returns}",
            "logic": logic, "errors": errors or [], "source_method_name": source_name or name,
            "implementation": "Explicit method definition in the declared class; no module-function substitution"}


def attribute(name: str, type_: str, **extra) -> dict:
    return {"name": name, "type": type_, "visibility": "private", **extra}


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _python_type(value: str, nullable: bool = False) -> str:
    value = {"String": "str", "Integer": "int", "Boolean": "bool", "boolean": "bool", "void": "None",
             "TraceLinkKind[]": "frozenset[TraceLinkKind]", "FieldPatch": "dict[str, str | None]"}.get(value, value)
    return value + " | None" if nullable and value != "None" else value


def _domain_classes(base: dict) -> list[dict]:
    source = {c["design_input_id"]: c for c in base["source_models"]["classes"]}
    result = []
    nullable = {"title", "role", "affiliation", "contactId", "description", "changeComment", "rationale", "notes",
                "priority", "modelingTool", "language", "testType", "partNumber", "fileFormat"}
    for old in base["classes"]:
        src = source[old["id"]]
        c = deepcopy(old)
        c.update(name=src["name"], kind=src["kind"], abstract=src["abstract"], extends=src["extends"],enum_literals=deepcopy(src['literals']),
                 planned_module="traceability_app/domain/" + _snake(src["name"]) + ".py",
                 planned_code_class=src["name"], layer="domain", origin="retained_v3_class_with_explicit_python_contract")
        c["attributes"] = [attribute(a["name"], _python_type(a["data_type"], a["name"] in nullable)) for a in src["attributes"]]
        c["methods"] = []
        for m in old["methods"]:
            if m["name"] in {src["name"], "new"}:
                continue  # Explicit Python constructors below replace language-neutral pseudo constructors.
            params = []
            for p in m["parameters"]:
                n, t = p.split(":", 1)
                attr = n.removeprefix("new")
                attr = attr[:1].lower() + attr[1:]
                params.append(parameter(n, _python_type(t, attr in nullable)))
            ret = _python_type(m["returns"], m["name"].startswith("get") and m["name"][3:4].lower() + m["name"][4:] in nullable)
            c["methods"].append(method(m["name"], params, ret, deepcopy(m["logic"]), deepcopy(m["errors"]),
                                        "static" if src["name"] == "ArtifactFactory" else "instance"))
        result.append(c)
    classes = {c["name"]: c for c in result}
    def ctor(name, params, logic, errors=None):
        classes[name]["methods"].insert(0, method("__init__", params, "None", logic, errors,
            source_name="new" if name == "StructuredTimestamp" else name))
    ctor("StructuredTimestamp", [parameter(n, "int") for n in ("year", "month", "day", "hour", "minute")],
         ["Validate integer components (bool is invalid), Gregorian year 1–9999 and calendar ranges; store all five values."],
         ["INVALID_YEAR", "INVALID_MONTH", "INVALID_DAY", "INVALID_HOUR", "INVALID_MINUTE"])
    classes["StructuredTimestamp"]["methods"].append(method("fromClock", [parameter("clock", "Callable[[], datetime] | None", "None")],
        "StructuredTimestamp", ["Use the injected clock or current UTC time; validate through the constructor. No timestamp row is inserted here."],
        ["INVALID_INPUT", "INVALID_YEAR", "INVALID_MONTH", "INVALID_DAY", "INVALID_HOUR", "INVALID_MINUTE"], "static"))
    ctor("Stakeholder", [parameter("stakeholderId", "str"), parameter("name", "str")] +
         [parameter(n, "str | None", "None") for n in ("title", "role", "affiliation", "contactId")],
         ["Validate nonempty ID max64, non-NULL name max100 (empty allowed), title100/role80/affiliation120/contactId100; nullable text preserves None and empty string."], ["INVALID_INPUT"])
    for m in classes["Stakeholder"]["methods"]:
        if m["name"].startswith("set"):
            m["errors"] = ["INVALID_INPUT"]
    classes["Artifact"]["attributes"] += [attribute("artifactType", "ArtifactType"), attribute("versions", "list[Version]")]
    next(a for a in classes["Artifact"]["attributes"] if a["name"]=="locationURI").update(type="str | None",phase_rule="NULL allowed only in unpublished factory draft; non-NULL before persistence")
    next(m for m in classes["Artifact"]["methods"] if m["name"]=="getLocationURI").update(method("getLocationURI",[],"str | None",["Return the URI; None is possible only in an unpublished factory draft."]))
    ctor("Artifact", [parameter("artifactId", "str"), parameter("name", "str"), parameter("artifactType", "ArtifactType"),
         parameter("locationURI", "str | None", "None"), parameter("description", "str | None", "None")],
         ["Abstract base initializer; nonempty ID max64, non-NULL name max120; locationURI may be None ONLY in a request-local factory draft.",
          "Initialize empty versions and exact artifactType. Before persistence require a non-NULL locationURI max255."], ["INVALID_INPUT"])
    for m in classes["Artifact"]["methods"]:
        if m["name"].startswith("set"):
            m["logic"] = ["Validate type/length and assign only this request-local attribute; name/locationURI cannot be NULL; description is nullable. Preserve empty strings. No persistence or new update endpoint."]
            m["errors"] = ["INVALID_INPUT"]
    classes["Artifact"]["methods"] += [
        method("getArtifactId", [], "str", ["Return the immutable artifact identity."]),
        method("getType", [], "ArtifactType", ["Return the immutable artifact category."]),
        method("getVersions", [], "list[Version]", ["Return a copy of the associated versions."]),
        method("addVersion", [parameter("version", "Version")], "None", ["Attach a request-local Version with a distinct versionId; persistence remains application-owned."], ["INVALID_INPUT", "ID_CONFLICT"]),
        method("validateForPersistence", [], "None", ["Reject incomplete draft: non-NULL URI, exact type, valid source field lengths and a complete initial version are required before any persistent write."], ["INVALID_INPUT"]),
    ]
    classes["Version"]["attributes"] += [attribute("createdAt", "StructuredTimestamp | None"), attribute("createdBy", "Stakeholder | None")]
    ctor("Version", [parameter("versionId", "str"), parameter("changeComment", "str | None", "None"),
         parameter("createdAt", "StructuredTimestamp | None", "None"), parameter("createdBy", "Stakeholder | None", "None")],
         ["Validate nonempty versionId max64 and nullable freeform comment. Attribution may be absent only in an unpublished factory draft."], ["INVALID_INPUT"])
    classes["Version"]["methods"].append(method("completeCreation", [parameter("createdAt", "StructuredTimestamp"), parameter("createdBy", "Stakeholder")],
        "None", ["Complete the unpublished version with validated server timestamp and explicit existing creator before storage."], ["INVALID_REFERENCE", "INVALID_INPUT"]))
    for c in (classes["Version"], classes["TraceabilityLink"]):
        c["invariants"].append("Identity setters are draft-only; no service may change a persisted identity or references. Domain methods never issue SQL.")
        for m in c["methods"]:
            if m["name"].startswith("set"):
                m["errors"]=["INVALID_INPUT"]
                m["logic"]=["Validate the declared type, non-NULL/identifier constraints and source length before assigning this request-local field. Nullable changeComment preserves None/empty text. No persistent identity mutation or database I/O."]
    classes["TraceabilityLink"]["attributes"] += [attribute("source", "Artifact"), attribute("target", "Artifact")]
    ctor("TraceabilityLink", [parameter("linkId", "str"), parameter("kind", "TraceLinkKind"), parameter("status", "TraceStatus"),
         parameter("source", "Artifact"), parameter("target", "Artifact")],
         ["Validate max64 nonempty ID, exact non-NULL kind/status and existing endpoints. Self-links and parallel links remain allowed."], ["INVALID_INPUT", "INVALID_REFERENCE"])
    classes["TraceEvidence"]["attributes"] += [attribute("traceLink", "TraceabilityLink"), attribute("recordedAt", "StructuredTimestamp"),
        attribute("createdBy", "Stakeholder"), attribute("modifiedBy", "Stakeholder | None"), attribute("modifiedAt", "StructuredTimestamp | None")]
    ctor("TraceEvidence", [parameter("evidenceId", "str"), parameter("traceLink", "TraceabilityLink"),
         parameter("recordedAt", "StructuredTimestamp"), parameter("createdBy", "Stakeholder"),
         parameter("rationale", "str | None", "None"), parameter("notes", "str | None", "None"),
         parameter("modifiedBy", "Stakeholder | None", "None"), parameter("modifiedAt", "StructuredTimestamp | None", "None")],
         ["Validate evidence identity and references; preserve nullable freeform rationale/notes and require both modification fields NULL or both non-NULL."], ["INVALID_INPUT", "INVALID_REFERENCE"])
    next(m for m in classes['TraceEvidence']['methods'] if m['name']=='applyEdit')['errors']=['INVALID_INPUT','INVALID_REFERENCE']
    classes["TraceabilityRule"]["attributes"] += [attribute("applicableArtifactTypes", "frozenset[ArtifactType]"),
        attribute("candidateKind", "TraceLinkKind | None"), attribute("ruleDescription", "str | None")]
    ctor("TraceabilityRule", [parameter("ruleId", "str"), parameter("permittedLinkKinds", "frozenset[TraceLinkKind]"),
         parameter("applicableArtifactTypes", "frozenset[ArtifactType]"), parameter("candidateKind", "TraceLinkKind | None", "None"),
         parameter("ruleDescription", "str | None", "None")], ["Validate nonempty ruleId max64, non-NULL exact enum sets (empty is allowed) and nullable unlimited freeform description.",
         "Create an unbound rule (candidateKind=None) for rule creation. Link validation reconstructs a separate request-scoped rule with the candidate kind resolved from the selected link. Never choose a kind from the permitted set; empty permitted sets remain valid."], ["INVALID_INPUT", "INVALID_REFERENCE"])
    classes['TraceabilityRule']['invariants']=[i for i in classes['TraceabilityRule']['invariants'] if 'bound candidateKind must be set' not in i]
    classes['TraceabilityRule']['invariants'].append('candidateKind is transient: None for rule creation, an exact bound kind for link validation; never persisted or inferred from set order.')
    rule = next(m for m in classes["TraceabilityRule"]["methods"] if m["name"] == "isLinkValid")
    rule.update(method("isLinkValid", [parameter("source", "Artifact | None"), parameter("target", "Artifact | None")], "bool",
        ["Return False for unbound candidateKind=None, NULL endpoint, forbidden candidate kind or either endpoint type absent from the rule-wide set; otherwise return True. No exception/False dual behavior and no persistence."], []))
    for name, (field, literal, maximum) in SUBTYPES.items():
        c = classes[name]
        ctor(name, [parameter("artifactId", "str"), parameter("name", "str"), parameter("locationURI", "str | None", "None"),
             parameter("description", "str | None", "None"), parameter(field, "str | None", "None")],
             [f"Initialize Artifact base with fixed type {literal}; validate optional {field} max{maximum}; preserve NULL/empty text."], ["INVALID_INPUT"])
        for m in c["methods"]:
            if m["name"].startswith("set"):
                m["errors"] = ["INVALID_INPUT"]
        if name == "HardwareArtifact":
            c["attributes"] = [a for a in c["attributes"] if a["name"] != "name"]
            c["invariants"].append("Hardware name is the inherited Artifact.name; both physical name columns receive the same value; no duplicate shadow attribute.")
            idx = next(i for i,m in enumerate(c["methods"]) if m["name"] == "setName")
            c["methods"][idx] = method("setName", [parameter("newName", "str")], "None",
                ["Use the base non-NULL/max120 name validation and preserve empty text; factory creation separately requires nonempty name. Maintain one inherited name value."], ["INVALID_INPUT"])
        # Every metadata type uses the same input/length error vocabulary.
        for m in c["methods"]:
            if m["name"].startswith("set") and m["name"] != "setName":
                m["logic"] = [f"Accept None or str max{maximum}; preserve empty text; assign {field}." + (" Return True on success." if m["returns"] == "bool" else "")]
    generic = {"id": "CL-genericartifact", "name": "GenericArtifact", "kind": "class", "abstract": False,
        "extends": "Artifact", "attributes": [], "enum_literals": [], "layer": "domain",
        "planned_module": "traceability_app/domain/generic_artifact.py", "planned_code_class": "GenericArtifact",
        "origin": "derived_v4_closure_of_existing_factory_and_type_mapping", "responsibility": "Artifact subtype for SIMULATION_OUTPUT and INTERFACE_DEFINITION without extra subtype table.",
        "source_ids": ["CL-artifactfactory", "CL-artifacttype"], "invariants": ["Only the two existing generic types are accepted; no new table or category."],
        "methods": [method("__init__", [parameter("artifactId", "str"), parameter("name", "str"), parameter("type", "ArtifactType"),
            parameter("locationURI", "str | None", "None"), parameter("description", "str | None", "None")], "None",
            ["Initialize Artifact for exactly SIMULATION_OUTPUT or INTERFACE_DEFINITION."], ["INVALID_TYPE", "INVALID_INPUT"])]}
    result.append(generic)
    for c in result:
        for m in c['methods']:
            m['error_conditions']=[{'code':code,'condition':'; '.join(m['logic'])} for code in m['errors']]
    return result


def _error(code, condition, status=400) -> dict:
    return {"code": code, "condition": condition, "http_status_if_adapter_added": status,
            "transport": "Raise DomainError(code,message); HTTP layer is design-only", "state": "No committed partial writes; rollback on failure"}


def error_catalog(uc: str) -> list[dict]:
    rows = [_error("INVALID_INPUT", "Malformed request, unknown field, invalid type/length/NULL or empty editable patch")]
    if uc in {"UC-create-artifact", "UC-categorize-artifact"}:
        rows += [_error("MISSING_INPUT", "A required request field is absent; distinguish absence from explicit NULL"),
                 _error("INVALID_TYPE", "type is NULL or not an exact ArtifactType value"),
                 _error("INVALID_CREATOR", "createdByStakeholderId does not reference an existing stakeholder"),
                 _error("ID_CONFLICT", "artifactId or initial versionId already exists", 409),
                 _error("TYPE_IMMUTABLE", "Existing artifactId has another category", 409)]
    elif uc == "UC-create-stakeholder":
        rows += [_error("ID_CONFLICT", "stakeholder_id already exists", 409), _error("CONTACT_CONFLICT", "Non-NULL contact_id belongs to another stakeholder", 409)]
    elif uc == "UC-update-stakeholder":
        rows += [_error("NOT_FOUND", "stakeholder_id does not exist", 404), _error("CONTACT_CONFLICT", "Non-NULL contact_id belongs to another stakeholder", 409)]
    elif uc == "UC-modify-trace-evidence":
        rows += [_error("NOT_FOUND", "evidence_id does not exist", 404), _error("INVALID_REFERENCE", "modifier stakeholder does not exist")]
    elif uc != "UC-query-stakeholders":
        rows += [_error("INVALID_REFERENCE", "Required existing artifact/link/rule/stakeholder or lookup ID is unknown")]
        if uc in {"UC-manage-traceability-links", "UC-manage-artifact-versions", "UC-define-traceability-rules"}:
            rows += [_error("ID_CONFLICT", "Server-generated primary key collides; parallel link endpoint/kind tuples remain allowed", 409)]
    rows += [_error("PERSISTENCE_FAILURE", "Any read/write/commit/server timestamp allocation failure; evidence ID collision also uses this code", 500)]
    return rows


COLLABORATORS = {
    "create_artifact": [("CL-artifactfactory", "create"), ("CL-artifact", "setLocationURI"), ("CL-artifact", "setDescription"), ("CL-artifact", "validateForPersistence"), ("CL-version", "completeCreation"), ("CL-structuredtimestamp", "fromClock")],
    "create_traceability_link": [("CL-traceabilitylink", "__init__")],
    "validate_trace_link": [("CL-traceabilityrule", "__init__"), ("CL-traceabilityrule", "isLinkValid"), ("CL-artifact", "getType"), ("CL-traceabilitylink", "setStatus")],
    "associate_stakeholders": [("CL-requirementartifact", "getArtifactId")],
    "add_trace_evidence": [("CL-traceevidence", "__init__"), ("CL-structuredtimestamp", "fromClock")],
    "create_artifact_version": [("CL-version", "__init__"), ("CL-artifact", "addVersion"), ("CL-structuredtimestamp", "fromClock")],
    "create_traceability_rule": [("CL-traceabilityrule", "__init__")],
    "create_stakeholder": [("CL-stakeholder", "__init__")],
    "query_stakeholders": [("CL-stakeholder", "__init__")],
    "update_stakeholder": [("CL-stakeholder", "setName"), ("CL-stakeholder", "setTitle"), ("CL-stakeholder", "setRole"), ("CL-stakeholder", "setAffiliation"), ("CL-stakeholder", "setContactId")],
    "modify_trace_evidence": [("CL-traceevidence", "applyEdit"), ("CL-structuredtimestamp", "fromClock")],
}


def _support_classes() -> list[dict]:
    def cls(id_, name, attrs, methods, module, kind="class", extends=None):
        return {"id": id_, "name": name, "kind": kind, "abstract": False, "extends": extends,
            "attributes": attrs, "methods": methods, "enum_literals": [], "layer": "infrastructure",
            "planned_module": "traceability_app/"+module, "planned_code_class": name,
            "responsibility": "Explicit support contract; not an additional business use case.",
            "origin": "v4_design_of_existing_code_r001_infrastructure", "source_ids": ["CMP-STORE"],
            "invariants": ["Construction/import performs no database connection; only explicit runtime calls may execute approved operations."]}
    repo_methods = [method("get", [parameter("table", "str"),parameter("keys", "dict[str, object]")], "dict[str, object] | None", ["Read one exact key; return copied full logical row or None."]),
        method("find", [parameter("table", "str"),parameter("filters", "dict[str, object] | None", "None")], "list[dict[str, object]]", ["Read matching copied logical rows; no writes."]),
        method("insert", [parameter("table", "str"),parameter("row", "dict[str, object]")], "dict[str, object]", ["Insert validated fields; return full stored row including generated ts_id."]),
        method("update", [parameter("table", "str"),parameter("keys", "dict[str, object]"),parameter("changes", "dict[str, object]")], "dict[str, object]", ["Update only supplied non-key fields and return the complete resulting row."]),
        method("transaction", [], "ContextManager[Repository]", ["Commit outer successful transaction; roll back any failure; nested caught failure remains rollback-only."])]
    config_attrs = [attribute("server", "str"),attribute("database", "str"),attribute("driver", "str"),attribute("authentication", "str"),
        attribute("username", "str | None"),attribute("password", "str | None", sensitive=True),attribute("encrypt", "bool"),
        attribute("trust_server_certificate", "bool"),attribute("timeout", "int")]
    config_params = [parameter("server", "str"),parameter("database", "str"),parameter("driver", "str", "'ODBC Driver 18 for SQL Server'"),
        parameter("authentication", "str", "'windows'"),parameter("username", "str | None", "None"),parameter("password", "str | None", "None"),
        parameter("encrypt", "bool", "True"),parameter("trust_server_certificate", "bool", "False"),parameter("timeout", "int", "10")]
    return [
        cls("CL-domainerror", "DomainError", [attribute("code","str"),attribute("message","str")],
            [method("__init__", [parameter("code","str"),parameter("message","str","''")], "None", ["Store exact code/message; never include credentials in persistence errors."])], "common.py", extends="ValueError"),
        cls("CL-repository", "Repository", [], repo_methods, "common.py", kind="protocol"),
        cls("CL-sqlserverconfig", "SQLServerConfig", config_attrs,
            [method("__init__",config_params,"None",["Validate nonempty settings, exact windows/sql authentication, positive integer timeout and Boolean flags; never connect."],["INVALID_CONFIGURATION"]),
             method("from_env",[parameter("prefix","str","'TRACEABILITY_SQL_'")],"SQLServerConfig",["Read only explicitly requested configuration; do not connect or expose credentials."],["INVALID_CONFIGURATION"],"class"),
             method("connection_string",[],"str",["Build correctly escaped ODBC configuration for explicit use; caller must not log the result."]),
             method("connect",[],"object",["Explicit future runtime capability: lazy pyodbc connection with autocommit=False; not invoked during Design/Code generation."],["CONNECTION_FAILED"])], "storage.py"),
        cls("CL-sqlserverrepository", "SQLServerRepository", [attribute("connection","object"),attribute("schema","dict[str, object]")],
            [method("__init__",[parameter("connection","object"),parameter("schema","dict[str, object] | None","None")],"None",["Require supplied connection with autocommit=False; load metadata without opening a connection or executing SQL."],["INVALID_CONFIGURATION"])] + deepcopy(repo_methods), "storage.py", extends="Repository"),
    ]


def storage_mapping(classes):
    """Explicit object/relational mapping; associations are not list columns."""
    maps={
        "StructuredTimestamp":{n:["structured_timestamp."+n.capitalize()] for n in ("year","month","day","hour","minute")},
        "Stakeholder":dict(zip(("stakeholderId","name","title","role","affiliation","contactId"),
            [["stakeholder."+n] for n in ("stakeholder_id","name","title","role","affiliation","contact_id")])),
        "Artifact":{"artifactId":["artifact.artifact_id"],"name":["artifact.Name"],"locationURI":["artifact.location_uri"],"description":["artifact.description"],
            "artifactType":["artifact.artifact_type_id","artifact_type.type_name"],"versions":["artifact_version.artifact_id"]},
        "Version":{"versionId":["artifact_version.version_id"],"changeComment":["artifact_version.change_comment"],"createdAt":["artifact_version.ts_created_at"],"createdBy":["artifact_version.created_by_stakeholder_id"]},
        "TraceabilityLink":{"linkId":["traceability_link.link_id"],"kind":["traceability_link.link_kind_id","trace_link_kind.kind_name"],
            "status":["traceability_link.trace_status_id","trace_status.status_name"],"source":["traceability_link.source_artifact_id"],"target":["traceability_link.target_artifact_id"]},
        "TraceEvidence":dict(zip(("evidenceId","rationale","notes","traceLink","recordedAt","createdBy","modifiedBy","modifiedAt"),
            [["trace_evidence."+n] for n in ("evidence_id","rationale","notes","trace_link_id","ts_recorded_at","created_by_stakeholder_id","modified_by_stakeholder_id","ts_modified_at")])),
        "TraceabilityRule":{"ruleId":["traceability_rule.rule_id"],"permittedLinkKinds":["rule_allowed_link_kind_junction.rule_id","rule_allowed_link_kind_junction.link_kind_id","trace_link_kind.kind_name"],
            "applicableArtifactTypes":["trace_rule_artifacttype_junction.rule_id","trace_rule_artifacttype_junction.artifact_type_id","artifact_type.type_name"],"ruleDescription":["traceability_rule.rule_description"]},
    }
    subtype_tables={"RequirementArtifact":"artifact_requirement.priority","ModelArtifact":"artifact_model.modeling_tool","CodeArtifact":"artifact_code.language",
        "TestArtifact":"artifact_test.test_type","HardwareArtifact":"artifact_hardware.part_number","DocumentArtifact":"artifact_document.file_format"}
    for name,(field,_,_) in SUBTYPES.items(): maps[name]={field:[subtype_tables[name]]}
    result={}
    for c in classes:
        result[c['name']]={a['name']:{"columns":maps.get(c['name'],{}).get(a['name'],[]),
            "disposition":"association" if a['name'] in {'artifactType','versions','createdAt','createdBy','traceLink','recordedAt','modifiedBy','modifiedAt','source','target','permittedLinkKinds','applicableArtifactTypes','kind','status'} and maps.get(c['name'],{}).get(a['name']) else 'persisted' if maps.get(c['name'],{}).get(a['name']) else 'transient',
            "semantics":"Association/lookup resolved by Repository and application; no extra business column" if maps.get(c['name'],{}).get(a['name']) else "Request-scoped/configuration value; not a database column"} for a in c['attributes']}
    result['HardwareArtifact']['$inherited_name']={"columns":["artifact.Name","artifact_hardware.name"],"disposition":"persisted","semantics":"One inherited name value written to both physical fields"}
    result['Version']['$owner_artifact']={"columns":["artifact_version.artifact_id"],"disposition":"association","semantics":"Application supplies owner artifact identity while persisting the Artifact.versions association; not a Version constructor argument"}
    for name,table,col in (("ArtifactType","artifact_type","type_name"),("TraceLinkKind","trace_link_kind","kind_name"),("TraceStatus","trace_status","status_name")):
        result[name]['$enum_literal']={"columns":[table+'.'+col],"disposition":"lookup","semantics":"Exact enum literal resolved against existing integer lookup key; never infer key from enum order"}
    return result


def build_v4_package(baseline: dict, sql: str) -> dict:
    package = deepcopy(baseline)
    package["schema_version"] = VERSION
    package["classes"] = _domain_classes(baseline)
    app = {"id": APP_ID, "name": "TraceabilityApplicationService", "kind": "class", "abstract": False, "extends": None,
        "layer": "application", "attributes": [attribute("repo","Repository"),attribute("clock","Callable[[], datetime] | None"),attribute("id_factory","Callable[[], str] | None")],
        "enum_literals": [], "planned_module": "traceability_app/application_service.py", "planned_code_class": "TraceabilityApplicationService",
        "origin": "v4_derived_design_extension_of_CMP-APP", "source_ids": ["CMP-APP", *UC_METHODS],
        "responsibility": "Own all eleven application operations, error translation and commit-before-success transactions.",
        "invariants": ["No database activity during construction/import; all writes use one Repository transaction; reads surface failures.",
            "Domain objects remain request-local until commit; no successful result before commit."],
        "methods": [method("__init__",[parameter("repo","Repository"),parameter("clock","Callable[[], datetime] | None","None"),parameter("id_factory","Callable[[], str] | None","None")],"None",["Store injected dependencies only."])]}
    for u in package["use_cases"]:
        name = UC_METHODS[u["id"]]
        u["legacy_v3_service"] = deepcopy(u["service"])
        u["legacy_v3_errors"] = deepcopy(u["errors"])
        u.update(owner_class_id=APP_ID, owner_method=name, shared_operation_id="OP-"+name,
            collaborator_methods=[{"class_id": c, "method": m} for c,m in COLLABORATORS[name]],
            error_contract=error_catalog(u["id"]), implementation_status="DESIGNED_NOT_CODED")
        u["errors"] = [{"condition":e["condition"],"response":f"{e['code']}: {e['transport']}; {e['state']}"} for e in u["error_contract"]]
        u["service"].update(owner_class_id=APP_ID,owner_method=name,operation_aliases=[u["service"]["operation"],name],
            errors=[e["code"] for e in u["error_contract"]],runtime_status="DESIGNED_ONLY_NO_HTTP_ROUTES")
        u["failure_contract"] = {"mechanism":"DomainError(code,message)","catalog":"error_contract",
            "translation":"Application maps lower-level factory/type/calendar errors to the declared UC code; missing-field checks precede value/reference checks."}
        if name not in {m["name"] for m in app["methods"]}:
            app["methods"].append(method(name,[parameter("request","dict[str, object]")],"dict[str, object]",
                ["Execute the complete main/alternate flow, field policy and postconditions of the linked UC(s).",
                 "Validate before writes; translate errors using exact error_contract; return only declared output fields after successful commit (query remains read-only)."],
                [e["code"] for e in u["error_contract"]]))
    package["classes"] += [app] + _support_classes()
    for m in app['methods']:
        if m['name']!='__init__':
            m['logic'].append('Repository rows are storage dictionaries only. Resolve lookup IDs to exact enum members and reconstruct declared domain class instances before invoking typed domain methods; serialize using domain_storage_mapping and the UC output fields. Never pass row dicts as Artifact/Stakeholder/Version substitutes.')
    next(m for m in app['methods'] if m['name']=='create_artifact')['logic'].append("Convert the exact public type literal into ArtifactType before ArtifactFactory.create; complete URI/metadata and initial Version creator/time, then validateForPersistence before any write.")
    for c in package['classes']:
        for m in c['methods']:
            m.setdefault('error_conditions',[{'code':code,'condition':'; '.join(m['logic'])} for code in m['errors']])
    package['domain_storage_mapping']=storage_mapping(package['classes'])
    package["class_relationships"] = deepcopy(baseline["source_models"]["class_relationships"])
    for c in package["classes"]:
        if c["extends"]:
            package["class_relationships"].append({"source":c["name"],"target":c["extends"],"relation_type":"inheritance","basis":"v4_explicit_code_contract"})
    for target in ("ArtifactFactory","Artifact","RequirementArtifact","Stakeholder","Version","TraceabilityLink","TraceEvidence","TraceabilityRule","StructuredTimestamp","Repository"):
        package["class_relationships"].append({"source":"TraceabilityApplicationService","target":target,"relation_type":"dependency","basis":"v4_UC_owner_and_collaborators"})
    package["class_relationships"] += [
        {"source":"TraceEvidence","target":"Stakeholder","relation_type":"association","label":"modifiedBy (0..1)","basis":"retained_v3_edit_extension"},
        {"source":"TraceEvidence","target":"StructuredTimestamp","relation_type":"association","label":"modifiedAt (0..1)","basis":"retained_v3_edit_extension"}]
    for rid, row in package["traceability"].items():
        cases = [u for u in package["use_cases"] if u["id"] in row["use_case_ids"]]
        row["class_ids"] = sorted({APP_ID,*(x["class_id"] for u in cases for x in u["collaborator_methods"])})
        row["class_methods"] = sorted({APP_ID+"."+u["owner_method"] for u in cases} | {x["class_id"]+"."+x["method"] for u in cases for x in u["collaborator_methods"]})
    package["architecture"]["operation_contracts"] = [{"owner_class_id":APP_ID,"owner_method":name,
        "use_case_ids":[u["id"] for u in package["use_cases"] if u["owner_method"]==name]} for name in dict.fromkeys(UC_METHODS.values())]
    package["architecture"]["interfaces"][0]["errors"] = sorted({e["code"] for u in package["use_cases"] for e in u["error_contract"]})
    for screen in package["ui"]["screens"]:
        screen["error_feedback"] = sorted({e["code"] for u in package["use_cases"] if u["id"] in screen["use_case_ids"] for e in u["error_contract"]})
        screen["implementation_status"] = "DESIGNED_ONLY"
    package["database"].update(sql=sql,dialect="Microsoft SQL Server",ddl_generation_status="ADOPTED_EXISTING_SQLSERVER_SCRIPT_STATIC_VERIFIED",
        sql_artifact={"path":"sql/schema.sql","sha256":sha256(sql.encode()).hexdigest(),
            "origin":"Byte-exact adoption of Code r001 deterministic DDL after independent static schema comparison; not newly model-authored SQL",
            "source":"artifacts/code/20261019_offline_r001/sql/schema.sql","execution_in_this_revision":"NOT_RUN"})
    package["scope"].update(authority="User authorization on 2026-10-27: execute repair Tasks 1–2; stop for owner review before Tasks 3–6",
        current_authorization=["baseline audit","Design v4 contract and diagram revision","static validation","adopt existing SQL as a versioned Design artifact"],
        not_authorized=["Code Agent input/prompt changes","application code generation","Code r002","database operations"],
        code_generation_authorized=False,database_environment="Existing read-only LocalDB catalog evidence is historical; no DB access in this revision")
    package["v4_decisions"] = [
        {"id":"V4-CLASS-OWNER","choice":"Add TraceabilityApplicationService plus GenericArtifact and four explicit infrastructure types; preserve the 17 source identities.","basis":"Derived design repair pending owner confirmation"},
        {"id":"V4-CONSTRUCTORS","choice":"Replace language-neutral new/ClassName pseudo constructors with explicit __init__ signatures and complete inherited constructor arguments.","basis":"Python realizability; original v3 method names retained in lineage"},
        {"id":"V4-DRAFT","choice":"Factory creates unpublished Artifact/Version drafts; URI/creator/time completion and validateForPersistence precede writes.","basis":"Resolve four-argument factory versus persistence required fields"},
        {"id":"V4-NULL-ERROR","choice":"Make nullable getter/setter types explicit; normalize class input errors; application translates into exact UC catalogs. Hardware.setName follows the base signature and source empty-text policy; Rule.isLinkValid returns False on NULL.","basis":"Resolve pre-existing contradictory method prose/signatures without adding business operations"},
        {"id":"V4-RULE-UNBOUND","choice":"Rule creation has no candidate link: candidateKind defaults None; validation constructs a separate rule instance bound to the actual link kind, and isLinkValid returns False for unbound rules.","basis":"Independent review found the mandatory candidate constructor could not satisfy rule-creation inputs"},
        {"id":"V4-OBJECT-ADAPTER","choice":"Application reconstructs real typed domain objects from Repository rows and resolves enum lookup IDs; explicit domain_storage_mapping handles column names, associations and transient state.","basis":"Prevent the previous dict/tuple representation from silently replacing designed class APIs"},
        {"id":"V4-SQL","choice":"Adopt the pinned existing SQL Server DDL with independent static comparison and explicit Code-origin provenance.","basis":"Instructor SQL deliverable requirement and existing approved target; no SQL execution"},
    ]
    package["v4_lineage"] = {"baseline_schema":baseline["schema_version"],"baseline_sha256":"5b6ff6c5dac96d8f4b9d0a1e7510d7a53906e8ed36b51eb9da1941d836601762",
        "assembly":"Author-prepared migration plus retained local Design Agent reviews; owner confirmation pending",
        "legacy_classes":deepcopy(baseline["classes"]),"legacy_scope":deepcopy(baseline["scope"])}
    package["review_status"] = "STATIC_CANDIDATE_AWAITING_OWNER_CONFIRMATION"
    package["python_type_contract"] = {"version":"3.10–3.13","imports":["datetime.datetime","typing.Callable","typing.ContextManager","typing.Protocol","enum.Enum","abc.ABC"],
        "external_types":["ValueError","object"],"domain_objects":"Real explicit classes; no dict/draft/tuple substitution for diagram types",
        "constructors":"__init__ returns None; getters/setters explicitly defined; inherited methods resolved through declared extends"}
    return package


def class_code_contract(package: dict) -> dict:
    classes, methods = [], []
    by_id={c['id']:c for c in package['classes']};by_name={c['name']:c for c in package['classes']}
    def declaring(cid,name):
        seen=set()
        while cid in by_id and cid not in seen:
            seen.add(cid);c=by_id[cid]
            if any(m['name']==name for m in c['methods']):return cid
            parent=by_name.get(c['extends']);cid=parent['id'] if parent else None
        return None
    references=[]
    for u in package['use_cases']:
        for ref in [{'class_id':u['owner_class_id'],'method':u['owner_method']}]+u['collaborator_methods']:
            references.append({'use_case_id':u['id'],'receiver_class_id':ref['class_id'],'declaring_class_id':declaring(ref['class_id'],ref['method']),'method':ref['method']})
    for c in package["classes"]:
        row = {"class_id":c["id"],"class_name":c["name"],"kind":c["kind"],"abstract":c["abstract"],
            "planned_module":c["planned_module"],"planned_code_class":c["planned_code_class"],"attributes":deepcopy(c["attributes"]),
            "extends":c['extends'],"enum_literals":deepcopy(c['enum_literals']),"invariants":deepcopy(c['invariants']),"responsibility":c['responsibility']}
        classes.append(row)
        for m in c["methods"]:
            methods.append({**{k:v for k,v in row.items() if k!="attributes"},"method_name":m["name"],
                "parameters":deepcopy(m["parameters"]),"return_type":m["returns"],"planned_code_method":m["name"],
                "python_signature":m["python_signature"],"kind":m["kind"],
                "logic":deepcopy(m['logic']),"errors":deepcopy(m['errors']),"error_conditions":deepcopy(m['error_conditions']),
                "use_case_ids":sorted({r['use_case_id'] for r in references if r['declaring_class_id']==c['id'] and r['method']==m['name']}),
                "use_case_receivers":[r for r in references if r['declaring_class_id']==c['id'] and r['method']==m['name']]})
    return {"schema_version":VERSION,"status":"PLANNED_NOT_CODED","classes":classes,"methods":methods}
