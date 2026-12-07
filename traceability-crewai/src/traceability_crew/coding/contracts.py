"""Active v4 assignments derived from accepted class APIs; no product source generation.
Historical v3 function tasks live in legacy_v3_contracts.py.
"""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
from .handoff_contract import DESIGN_VERSION, DesignSnapshot, normalized_catalog, HandoffError
PACKAGE_NAME="traceability_app"
ASSEMBLY_RULE="One final explicit class definition per designed class. Header and owned-method candidates assemble into that same class; never deliver fragments as module-level functions."
IMPORTS_POLICY="Use declared sibling classes, postponed annotations and TYPE_CHECKING for cycles; no dict/tuple substitutes for domain objects."

def build_tasks(snapshot: DesignSnapshot) -> list[dict]:
    catalog=normalized_catalog(snapshot);d=snapshot.handoff
    modules={}
    for cid,c in catalog["classes"].items():modules.setdefault(c["planned_module"],[]).append(cid)
    tasks=[]
    for module,cids in modules.items():
        rows=[m for m in catalog["methods"].values() if m["class_id"] in cids]
        base_id=module.removeprefix("traceability_app/").removesuffix(".py").replace("/",".")
        groups=[("module",base_id,rows,cids)]
        if cids==["CL-traceabilityapplicationservice"]:
            groups=[("class_header" if m["method_name"]=="__init__" else "class_method",base_id+"."+m["method_name"],[m],cids if m["method_name"]=="__init__" else []) for m in rows]
        for kind,id_,assigned,declares in groups:
            uc_ids=sorted({u for m in assigned for u in m["use_case_ids"]})
            req_ids=sorted(rid for rid,row in d["traceability"].items() if set(row["use_case_ids"])&set(uc_ids))
            tasks.append({"id":id_,"module":module,"kind":kind,"class_ids":cids,"declares_class_ids":declares,
                "assigned_methods":[{k:deepcopy(m[k]) for k in ("class_id","class_name","method_name","python_signature","kind")} for m in assigned],
                "use_case_ids":uc_ids,"requirement_ids":req_ids,"output_stage":"TASK4_PENDING_AUTHORIZATION",
                "assembly":{"module":module,"class_owners":[catalog["classes"][cid]["class_name"] for cid in cids],
                    "rule":ASSEMBLY_RULE},"imports_policy":IMPORTS_POLICY})
    validate_tasks(snapshot,tasks)
    return tasks

def validate_tasks(snapshot: DesignSnapshot,tasks: list[dict]) -> None:
    c=normalized_catalog(snapshot);assigned=Counter();declared=Counter();ids=set();ucs=set();reqs=set()
    for t in tasks:
        if set(t)!={'id','module','kind','class_ids','declares_class_ids','assigned_methods','use_case_ids','requirement_ids','output_stage','assembly','imports_policy'}:
            raise HandoffError('Unknown/missing task contract fields')
        if t["id"] in ids:raise HandoffError("Duplicate generation task")
        ids.add(t["id"]);ucs.update(t["use_case_ids"]);reqs.update(t["requirement_ids"])
        if t["output_stage"]!="TASK4_PENDING_AUTHORIZATION":raise HandoffError("Task 3 cannot authorize generation")
        for cid in t["class_ids"]:
            if cid not in c["classes"] or c["classes"][cid]["planned_module"]!=t["module"]:raise HandoffError("Class/module task mismatch")
        for cid in t["declares_class_ids"]:
            if cid not in t["class_ids"]:raise HandoffError("Wrong declaration owner")
            declared[cid]+=1
        for m in t["assigned_methods"]:
            key=m["class_id"]+"."+m["method_name"];expected=c["methods"].get(key)
            if not expected or expected["planned_module"]!=t["module"] or any(m[k]!=expected[k] for k in ("class_id","class_name","method_name","python_signature","kind")):
                raise HandoffError("Method assignment differs from Design: "+key)
            assigned[key]+=1
        expected_ucs={u for m in t["assigned_methods"] for u in c["methods"][m["class_id"]+"."+m["method_name"]]["use_case_ids"]}
        if set(t["use_case_ids"])!=expected_ucs:raise HandoffError("Task UC mapping changed")
        expected_classes=[cid for cid,cl in c['classes'].items() if cl['planned_module']==t['module']]
        if t['class_ids']!=expected_classes:raise HandoffError('Task class catalog differs')
        base_id=t['module'].removeprefix('traceability_app/').removesuffix('.py').replace('/','.')
        if expected_classes==['CL-traceabilityapplicationservice']:
            if len(t['assigned_methods'])!=1:raise HandoffError('Application task owns one method')
            name=t['assigned_methods'][0]['method_name']
            expected_id=base_id+'.'+name;expected_kind='class_header' if name=='__init__' else 'class_method'
            expected_declarations=expected_classes if name=='__init__' else []
        else:
            expected_id=base_id;expected_kind='module';expected_declarations=expected_classes
            module_methods={key for key,m in c['methods'].items() if m['planned_module']==t['module']}
            if {m['class_id']+'.'+m['method_name'] for m in t['assigned_methods']}!=module_methods:raise HandoffError('Module methods incomplete')
        if t['id']!=expected_id or t['kind']!=expected_kind or t['declares_class_ids']!=expected_declarations:
            raise HandoffError('Task identity/kind/declaration plan differs')
        if t['assembly']!={'module':t['module'],'class_owners':[c['classes'][cid]['class_name'] for cid in expected_classes],'rule':ASSEMBLY_RULE} or t['imports_policy']!=IMPORTS_POLICY:
            raise HandoffError('Unapproved class assembly/import instruction')
        expected_reqs={rid for rid,row in snapshot.handoff['traceability'].items() if set(row['use_case_ids'])&expected_ucs}
        if set(t['requirement_ids'])!=expected_reqs:raise HandoffError('Per-task requirement mapping differs')
    if set(declared)!=set(c["classes"]) or any(n!=1 for n in declared.values()):raise HandoffError("Every class needs one declaration task")
    if set(assigned)!=set(c["methods"]) or any(n!=1 for n in assigned.values()):raise HandoffError("Every method must be assigned exactly once")
    if ucs!=set(c["uc_functions"]) or reqs!=set(c["fr_class_methods"]):raise HandoffError("FR/UC coverage incomplete")

def operation_maps(snapshot):
    c=normalized_catalog(snapshot)
    return {k:c[k] for k in ("uc_functions","service_map","fr_class_methods")}
