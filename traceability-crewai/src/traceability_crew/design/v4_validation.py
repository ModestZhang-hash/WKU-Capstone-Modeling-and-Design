"""Fail-closed, read-only Design v4 acceptance independent of Code generation."""
from __future__ import annotations

import ast
from hashlib import sha256
import re

from .v4_contracts import APP_ID, VERSION, UC_METHODS, SQL_SHA256, SUPPORT_NAMES


def validate_sql_projection(package: dict) -> dict:
    """Check pinned DDL bytes and all logical columns/keys without a connection."""
    from traceability_sql_agent.catalog import build_expected_catalog
    errors = []
    sql = package.get("database", {}).get("sql")
    if not isinstance(sql, str) or sha256(sql.encode()).hexdigest() != SQL_SHA256:
        return {"status":"FAIL","errors":["SQL: adopted script digest differs from the independently verified baseline"]}
    if package["database"].get("sql_artifact",{}).get("sha256")!=SQL_SHA256:
        errors.append("SQL: published SQL artifact hash differs from adopted bytes")
    expected = build_expected_catalog(sql)["tables"]
    logical = package["database"]["tables"]
    if {t["name"] for t in logical} != set(expected):
        errors.append("SQL: logical/physical table names differ")
    logical_count, physical_count, fks = 0, 0, 0
    for table in logical:
        physical = expected.get(table["name"], {})
        columns = physical.get("columns", {})
        actual = {n:v for n,v in columns.items() if not v["computed"]}
        logical_count += len(table["columns"])
        physical_count += len(columns)
        if set(actual) != {c["name"] for c in table["columns"]}:
            errors.append(f"SQL: {table['name']} logical columns differ")
        for col in table["columns"]:
            p = actual.get(col["name"], {})
            dtype, constraints = col["data_type"], col.get("constraints", "")
            nullable = "NOT NULL" not in constraints and "PRIMARY KEY" not in constraints
            if p.get("nullable") != nullable:
                errors.append(f"SQL: {table['name']}.{col['name']} NULL mismatch")
            if dtype.startswith("VARCHAR"):
                maximum = int(re.search(r"\d+",dtype).group())
                if p.get("type") != "nvarchar" or p.get("max_length") != maximum*4:
                    errors.append(f"SQL: {table['name']}.{col['name']} Unicode capacity mismatch")
            elif dtype == "TEXT":
                if p.get("type") != "nvarchar" or p.get("max_length") != -1:
                    errors.append(f"SQL: {table['name']}.{col['name']} unlimited text mismatch")
            elif p.get("type") != "int":
                errors.append(f"SQL: {table['name']}.{col['name']} integer type mismatch")
            if ("AUTO_INCREMENT" in constraints) != (p.get("identity") is not None):
                errors.append(f"SQL: {table['name']}.{col['name']} identity mismatch")
            fk = re.search(r"REFERENCES\s+(\w+)\((\w+)\)", constraints)
            if fk:
                fks += 1
                c_name = "__exact_"+col["name"] if col["data_type"].startswith("VARCHAR") else col["name"]
                target, target_col = fk.groups()
                if not any(f["columns"] == [c_name] and f["referenced_table"] == target and
                    f["referenced_columns"] == [("__exact_"+target_col) if c_name.startswith("__exact_") else target_col]
                    for f in physical.get("foreign_keys",{}).values()):
                    errors.append(f"SQL: {table['name']}.{col['name']} foreign key mismatch")
        if not physical.get("primary_key"):
            errors.append(f"SQL: {table['name']} missing primary key")
    return {"status":"FAIL" if errors else "PASS","errors":errors,"tables":len(logical),
        "logical_columns":logical_count,"physical_columns":physical_count,"foreign_keys":fks,
        "ddl_sha256":SQL_SHA256,"database_operations":"NOT_RUN"}


def validate_v4_package(package: dict, baseline: dict) -> dict:
    errors = []
    if not isinstance(package,dict):
        return {"status":"FAIL","errors":["package must be an object"]}
    if package.get("schema_version") != VERSION:
        errors.append("schema_version: not Design v4")
    for key in ("requirements","source_models","input_files","input_set_sha256","field_policy","data_dictionary","tests","tables"):
        if package.get(key) != baseline.get(key):
            errors.append(f"{key}: frozen source/behavior changed without approved migration")
    if package.get("database",{}).get("tables") != baseline["database"]["tables"]:
        errors.append("database: frozen logical schema changed")
    if package.get("scope",{}).get("code_generation_authorized") is not False:
        errors.append("authorization: Code stage must remain unstarted pending owner approval")
    classes = package.get("classes",[])
    ids, names = [c.get("id") for c in classes], [c.get("name") for c in classes]
    required_names = {c["name"] for c in baseline["source_models"]["classes"]} | SUPPORT_NAMES | {"GenericArtifact","TraceabilityApplicationService"}
    if len(classes)!=23 or len(set(ids))!=23 or set(names)!=required_names:
        errors.append("classes: original 17 plus six explicitly derived/supporting types required")
    by_id, by_name = {c.get("id"):c for c in classes}, {c.get("name"):c for c in classes}
    original = {c["design_input_id"]:c for c in baseline["source_models"]["classes"]}
    valid_external={'ValueError'}
    for c in classes:
        cid, name = c.get("id"), c.get("name", "")
        if not isinstance(name,str) or not name.isidentifier() or c.get("planned_code_class") != name:
            errors.append(f"class {cid}: planned code class must exactly match the class name")
        path = c.get("planned_module", "")
        if not path.startswith("traceability_app/") or not path.endswith(".py") or ".." in path:
            errors.append(f"class {cid}: invalid planned module")
        methods = c.get("methods",[])
        method_names = [m.get("name") for m in methods]
        if len(set(method_names)) != len(method_names):
            errors.append(f"class {cid}: duplicate method")
        attrs = c.get("attributes",[])
        if len({a.get("name") for a in attrs}) != len(attrs):
            errors.append(f"class {cid}: duplicate attribute")
        parent=c.get('extends')
        if parent and parent not in by_name and parent not in valid_external:
            errors.append(f'class {cid}: undefined superclass {parent}')
        chain=set();current=c
        while current and current.get('extends') in by_name:
            if current['id'] in chain:
                errors.append(f'class {cid}: inheritance cycle');break
            chain.add(current['id']);current=by_name[current['extends']]
        if cid in original:
            src = original[cid]
            if c.get("name")!=src["name"] or c.get("extends")!=src["extends"] or c.get("kind")!=src["kind"] or c.get("abstract")!=src["abstract"]:
                errors.append(f"class {cid}: original identity/kind/inheritance changed")
            if src["kind"]=="enum" and c.get("enum_literals")!=src["literals"]:
                errors.append(f"enum {cid}: exact literals changed")
            expected_attrs={a["name"] for a in src["attributes"]}
            if name=="HardwareArtifact": expected_attrs.discard("name")
            if not expected_attrs <= {a.get("name") for a in attrs}:
                errors.append(f"attribute {cid}: source field omitted")
            optional={"title","role","affiliation","contactId","description","changeComment","rationale","notes","priority","modelingTool","language","testType","partNumber","fileFormat","locationURI"}
            for a in src["attributes"]:
                if name=="HardwareArtifact" and a["name"]=="name": continue
                expected_type={"String":"str","Integer":"int","TraceLinkKind[]":"frozenset[TraceLinkKind]"}.get(a["data_type"],a["data_type"])
                if a["name"] in optional: expected_type+=" | None"
                actual_attr=next((r for r in attrs if r.get("name")==a["name"]),{})
                if actual_attr.get("type")!=expected_type:
                    errors.append(f"attribute {cid}.{a['name']}: type/NULL contract differs")
            old = next(x for x in baseline["classes"] if x["id"]==cid)
            retained = {m.get("source_method_name") for m in methods}
            if {m["name"] for m in old["methods"]} - retained:
                errors.append(f"method {cid}: v3 method silently omitted")
        for m in methods:
            if any(not isinstance(code,str) or re.fullmatch(r'[A-Z][A-Z0-9_]*',code) is None for code in m.get('errors',[])):
                errors.append(f'error {cid}.{m.get("name")}: class errors must be exact codes, conditions are separate')
            if {r.get('code') for r in m.get('error_conditions',[])}!=set(m.get('errors',[])):
                errors.append(f'error {cid}.{m.get("name")}: error condition projection differs')
            try:
                signature = m["python_signature"]
                node = ast.parse("def "+signature+":\n    pass\n").body[0]
                if node.name!=m["name"]:
                    raise ValueError("different method name")
                params = m["parameters"]
                receiver = [] if m["kind"]=="static" else ["cls" if m["kind"]=="class" else "self"]
                if [a.arg for a in node.args.args] != receiver+[p["name"] for p in params]:
                    raise ValueError("parameters differ")
                for actual,p in zip(node.args.args[len(receiver):],params):
                    if ast.unparse(actual.annotation)!=ast.unparse(ast.parse(p["type"],mode="eval").body):
                        raise ValueError("parameter type differs")
                if ast.unparse(node.returns)!=ast.unparse(ast.parse(m["returns"],mode="eval").body):
                    raise ValueError("return differs")
                expected_defaults=[ast.dump(ast.parse(p["default"],mode="eval").body) for p in params if "default" in p]
                if [ast.dump(v) for v in node.args.defaults]!=expected_defaults:
                    raise ValueError("defaults differ")
                if m["name"]=="__init__" and m["returns"]!="None":
                    raise ValueError("constructor must return None")
                if not m.get("logic") or not all(isinstance(x,str) and x.strip() for x in m["logic"]):
                    raise ValueError("missing behavior")
            except (KeyError,ValueError,SyntaxError,TypeError,AttributeError) as exc:
                errors.append(f"method {cid}.{m.get('name')}: signature/behavior mismatch ({exc})")
    def resolved(cid, name, seen=None):
        c=by_id.get(cid)
        if not c: return False
        if name in {m.get("name") for m in c.get("methods",[])}: return True
        seen=set() if seen is None else seen
        if cid in seen: return False
        seen.add(cid)
        parent=by_name.get(c.get("extends"))
        return bool(parent and resolved(parent["id"],name,seen))
    cases=package.get("use_cases",[])
    old_cases={u["id"]:u for u in baseline["use_cases"]}
    if len(cases)!=12 or {u.get("id") for u in cases}!=set(UC_METHODS):
        errors.append("use_cases: all twelve retained identities required")
    by_uc={u.get("id"):u for u in cases}
    for u in cases:
        uid=u.get("id")
        if u.get("owner_class_id")!=APP_ID or u.get("owner_method")!=UC_METHODS.get(uid) or not resolved(u.get("owner_class_id"),u.get("owner_method")):
            errors.append(f"owner {uid}: unresolved/noncanonical class.method")
        for key in ("inputs","outputs","main_flow","alternate_flows","preconditions","postconditions","state_changes","source_ids"):
            if u.get(key)!=old_cases.get(uid,{}).get(key):
                errors.append(f"{uid}.{key}: behavioral source lost during migration")
        if u.get("legacy_v3_service")!=old_cases.get(uid,{}).get("service") or u.get("legacy_v3_errors")!=old_cases.get(uid,{}).get("errors"):
            errors.append(f"{uid}: missing error/service migration provenance")
        if not u.get("collaborator_methods"):
            errors.append(f"{uid}: missing collaborator methods")
        for ref in u.get("collaborator_methods",[]):
            if not resolved(ref.get("class_id"),ref.get("method")):
                errors.append(f"{uid}: unresolved collaborator class.method {ref}")
        catalog=u.get("error_contract",[])
        codes=[e.get("code") for e in catalog]
        expected_codes={
            'UC-create-artifact':{'INVALID_INPUT','MISSING_INPUT','INVALID_TYPE','INVALID_CREATOR','ID_CONFLICT','TYPE_IMMUTABLE','PERSISTENCE_FAILURE'},
            'UC-categorize-artifact':{'INVALID_INPUT','MISSING_INPUT','INVALID_TYPE','INVALID_CREATOR','ID_CONFLICT','TYPE_IMMUTABLE','PERSISTENCE_FAILURE'},
            'UC-create-stakeholder':{'INVALID_INPUT','ID_CONFLICT','CONTACT_CONFLICT','PERSISTENCE_FAILURE'},
            'UC-query-stakeholders':{'INVALID_INPUT','PERSISTENCE_FAILURE'},
            'UC-update-stakeholder':{'INVALID_INPUT','NOT_FOUND','CONTACT_CONFLICT','PERSISTENCE_FAILURE'},
            'UC-modify-trace-evidence':{'INVALID_INPUT','NOT_FOUND','INVALID_REFERENCE','PERSISTENCE_FAILURE'},
        }.get(uid,{'INVALID_INPUT','INVALID_REFERENCE','PERSISTENCE_FAILURE'}|({'ID_CONFLICT'} if uid in {'UC-manage-traceability-links','UC-manage-artifact-versions','UC-define-traceability-rules'} else set()))
        if set(codes)!=expected_codes:errors.append(f'error {uid}: canonical UC error codes changed')
        if not catalog or len(set(codes))!=len(codes) or "PERSISTENCE_FAILURE" not in codes:
            errors.append(f"error {uid}: missing/duplicate persistence catalog")
        if any(not e.get("condition") or not e.get("transport") or e.get("http_status_if_adapter_added") not in (400,404,409,500) for e in catalog):
            errors.append(f"error {uid}: incomplete condition/code/response")
        if u.get("service",{}).get("errors")!=codes:
            errors.append(f"error {uid}: service catalog differs")
        owner=by_id.get(u.get('owner_class_id'),{})
        owner_method=next((m for m in owner.get('methods',[]) if m['name']==u.get('owner_method')), {})
        if owner_method.get('errors')!=codes:
            errors.append(f'error {uid}: owner method catalog differs')
        if uid in {"UC-create-artifact","UC-categorize-artifact"} and not {"MISSING_INPUT","INVALID_CREATOR"}<=set(codes):
            errors.append(f"error {uid}: required exact MISSING_INPUT/INVALID_CREATOR codes lost")
    a,b=by_uc.get("UC-create-artifact",{}),by_uc.get("UC-categorize-artifact",{})
    if a.get("error_contract")!=b.get("error_contract") or a.get("shared_operation_id")!=b.get("shared_operation_id"):
        errors.append("error shared creation: aliases must share owner and exact error catalog")
    edit=by_uc.get("UC-modify-trace-evidence",{})
    if {"class_id":"CL-traceevidence","method":"applyEdit"} not in edit.get("collaborator_methods",[]):
        errors.append("UC-modify-trace-evidence: missing class applyEdit collaboration")
    for rid,old in baseline["traceability"].items():
        trace=package.get("traceability",{}).get(rid,{})
        for key,val in old.items():
            if trace.get(key)!=val:
                errors.append(f"traceability {rid}: retained mapping differs")
        ids_=set(trace.get("class_ids",[]))
        mapped=[by_uc[x] for x in old["use_case_ids"] if x in by_uc]
        required_ids={APP_ID,*(x["class_id"] for u in mapped for x in u.get("collaborator_methods",[]))}
        required_methods={APP_ID+"."+u["owner_method"] for u in mapped}|{x["class_id"]+"."+x["method"] for u in mapped for x in u.get("collaborator_methods",[])}
        if ids_!=required_ids or set(trace.get("class_methods",[]))!=required_methods:
            errors.append(f"traceability {rid}: incomplete class mapping")
    for rel in package.get("class_relationships",[]):
        if rel.get("source") not in by_name or rel.get("target") not in set(by_name)|{"ValueError"}:
            errors.append("class relationship: unresolved endpoint")
    rels=package.get('class_relationships',[])
    if any(r not in rels for r in baseline['source_models']['class_relationships']):
        errors.append('class relationships: retained source associations missing')
    actual_inheritance={(r.get('source'),r.get('target')) for r in rels if r.get('relation_type')=='inheritance'}
    declared_inheritance={(c['name'],c['extends']) for c in classes if c.get('extends')}
    if actual_inheritance!=declared_inheritance:
        errors.append('class relationships: UML inheritance disagrees with class declarations')
    required_deps={('TraceabilityApplicationService',by_id[r['class_id']]['name']) for u in cases for r in u.get('collaborator_methods',[]) if r.get('class_id') in by_id}
    required_deps.add(('TraceabilityApplicationService','Repository'))
    actual_deps={(r.get('source'),r.get('target')) for r in rels if r.get('relation_type')=='dependency'}
    if not required_deps<=actual_deps:errors.append('class relationships: application collaboration dependency missing')
    mapping=package.get('domain_storage_mapping',{})
    table_fields={t['name']+'.'+col['name'] for t in package['database']['tables'] for col in t['columns']}
    if set(mapping)!=set(by_name): errors.append('database class mapping: every class needs an explicit storage/transient disposition')
    for c in classes:
        cm=mapping.get(c['name'],{})
        if {a['name'] for a in c['attributes']}-set(cm): errors.append('database attribute mapping missing: '+c['name'])
        for row in cm.values():
            if not isinstance(row,dict) or set(row.get('columns',[]))-table_fields:
                errors.append('database attribute mapping references nonexistent columns: '+c['name'])
            elif row.get('disposition') not in {'persisted','association','lookup','transient'} or ((row['disposition']=='transient') != (not row.get('columns'))):
                errors.append('database mapping: stored/transient disposition disagrees with columns: '+c['name'])
    # Literal independent expectations for persisted keys and association ownership.
    required_columns={
        'Artifact':{'artifactId':['artifact.artifact_id'],'name':['artifact.Name'],'locationURI':['artifact.location_uri'],'description':['artifact.description'],
            'artifactType':['artifact.artifact_type_id','artifact_type.type_name'],'versions':['artifact_version.artifact_id']},
        'Version':{'versionId':['artifact_version.version_id'],'changeComment':['artifact_version.change_comment'],'createdAt':['artifact_version.ts_created_at'],'createdBy':['artifact_version.created_by_stakeholder_id'],'$owner_artifact':['artifact_version.artifact_id']},
        'HardwareArtifact':{'$inherited_name':['artifact.Name','artifact_hardware.name']},
        'Stakeholder':dict(zip(('stakeholderId','name','title','role','affiliation','contactId'),[['stakeholder.'+n] for n in ('stakeholder_id','name','title','role','affiliation','contact_id')])),
        'StructuredTimestamp':{n:['structured_timestamp.'+n.capitalize()] for n in ('year','month','day','hour','minute')},
        'TraceabilityLink':{**dict(zip(('linkId','source','target'),[['traceability_link.'+n] for n in ('link_id','source_artifact_id','target_artifact_id')])),
            'kind':['traceability_link.link_kind_id','trace_link_kind.kind_name'],'status':['traceability_link.trace_status_id','trace_status.status_name']},
        'TraceEvidence':dict(zip(('evidenceId','rationale','notes','traceLink','recordedAt','createdBy','modifiedBy','modifiedAt'),[['trace_evidence.'+n] for n in ('evidence_id','rationale','notes','trace_link_id','ts_recorded_at','created_by_stakeholder_id','modified_by_stakeholder_id','ts_modified_at')])),
        'TraceabilityRule':{'ruleId':['traceability_rule.rule_id'],'ruleDescription':['traceability_rule.rule_description'],
            'permittedLinkKinds':['rule_allowed_link_kind_junction.rule_id','rule_allowed_link_kind_junction.link_kind_id','trace_link_kind.kind_name'],
            'applicableArtifactTypes':['trace_rule_artifacttype_junction.rule_id','trace_rule_artifacttype_junction.artifact_type_id','artifact_type.type_name']},
        'ArtifactType':{'$enum_literal':['artifact_type.type_name']},'TraceLinkKind':{'$enum_literal':['trace_link_kind.kind_name']},'TraceStatus':{'$enum_literal':['trace_status.status_name']},
    }
    subtype_columns={'RequirementArtifact':('priority','artifact_requirement.priority'),'ModelArtifact':('modelingTool','artifact_model.modeling_tool'),
        'CodeArtifact':('language','artifact_code.language'),'TestArtifact':('testType','artifact_test.test_type'),
        'HardwareArtifact':('partNumber','artifact_hardware.part_number'),'DocumentArtifact':('fileFormat','artifact_document.file_format')}
    for name,(attr,col) in subtype_columns.items():required_columns.setdefault(name,{})[attr]=[col]
    for name,attrs in required_columns.items():
        for attr,cols in attrs.items():
            row=mapping.get(name,{}).get(attr,{})
            if row.get('columns')!=cols or row.get('disposition')=='transient':errors.append(f'database mapping: {name}.{attr} persistence binding lost')
    screens=package.get("ui",{}).get("screens",[])
    if len(screens)!=11 or {r for s in screens for r in s.get("use_case_ids",[])}!=set(UC_METHODS):
        errors.append("UI: 11 screens must cover all 12 use cases")
    old_screens={s["id"]:s for s in baseline["ui"]["screens"]}
    for s in screens:
        for key in ("use_case_ids","fields","actions","success_feedback","navigation"):
            if s.get(key)!=old_screens.get(s.get("id"),{}).get(key):
                errors.append(f"UI {s.get('id')}: existing {key} lost")
        expected_codes=sorted({e['code'] for u in cases if u['id'] in s.get('use_case_ids',[]) for e in u['error_contract']})
        if s.get('error_feedback')!=expected_codes:errors.append(f'error UI {s.get("id")}: feedback catalog differs')
    union_codes=sorted({e['code'] for u in cases for e in u['error_contract']})
    interface=next((i for i in package.get('architecture',{}).get('interfaces',[]) if i.get('id')=='IF-OPERATIONS'),{})
    if interface.get('errors')!=union_codes:errors.append('error architecture: application interface catalog differs')
    try: sql=validate_sql_projection(package)
    except (ValueError,KeyError,TypeError) as exc: sql={"status":"FAIL","errors":["SQL: "+str(exc)]}
    errors+=sql["errors"]
    return {"status":"FAIL" if errors else "PASS","errors":errors,
        "counts":{"requirements":len(package.get("requirements",[])),"use_cases":len(cases),"classes":len(classes),
            "methods":sum(len(c.get("methods",[])) for c in classes),"unique_owner_methods":len({u.get("owner_method") for u in cases}),
            "tables":len(package.get("database",{}).get("tables",[])),"ui_screens":len(screens)},
        "sql_static_verification":sql,"scope":"Static Design acceptance only; no business code or DB execution; owner approval pending"}
