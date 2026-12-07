"""Bounded, complete Design review slices; these are not Code Agent prompts."""
import json


REVIEW_SCHEMA={"type":"object","properties":{
    "findings":{"type":"array","maxItems":6,"items":{"type":"object","properties":{
        "severity":{"type":"string","enum":["high","medium","low"]},"artifact_ids":{"type":"array","items":{"type":"string"}},
        "observation":{"type":"string"},"recommendation":{"type":"string"}},"required":["severity","artifact_ids","observation","recommendation"],"additionalProperties":False}},
    "strengths":{"type":"array","items":{"type":"string"}},"limitations":{"type":"array","items":{"type":"string"}}},
    "required":["findings","strengths","limitations"],"additionalProperties":False}


def projections(package):
    return {
        "class_realizability":{"classes":package["classes"],"relationships":package["class_relationships"],"decisions":package["v4_decisions"],"python_type_contract":package["python_type_contract"]},
        "use_case_ownership_errors":{"use_cases":[{k:u[k] for k in ("id","owner_class_id","owner_method","collaborator_methods","inputs","outputs","error_contract","main_flow","alternate_flows","postconditions","failure_contract")} for u in package["use_cases"]],
            "classes":[{"id":c["id"],"name":c["name"],"extends":c["extends"],"methods":[m["python_signature"] for m in c["methods"]]} for c in package["classes"]]},
        "data_sql_interfaces":{"database":{"tables":package["database"]["tables"],"semantic_policies":package["database"].get("semantic_policies"),"sql_artifact":package["database"]["sql_artifact"]},
            "class_attributes":[{"id":c["id"],"name":c["name"],"attributes":c["attributes"],"invariants":c["invariants"]} for c in package["classes"]],
            "domain_storage_mapping":package["domain_storage_mapping"],"architecture":package["architecture"],"ui_screen_ids":[{"id":s["id"],"use_case_ids":s["use_case_ids"],"status":s["implementation_status"]} for s in package["ui"]["screens"]],"decisions":package["v4_decisions"]},
    }


def review_prompt(label,evidence):
    return ("Return only the required JSON. You are the local Design Agent reviewing an author-prepared Design v4 candidate, not generating business Python. "
        "Review only the supplied complete slice: "+label+". Report zero to six concrete, evidenced contradictions; no quota. "
        "Do not repeat resolved legacy issues. Python constructors are now __init__, not legacy pseudo-method names. "
        "Enums are real Enum classes. Inherited methods need not be redeclared in every subtype. Explicit getters/setters remain required where listed. "
        "Application services own UC entry methods and transactions; domain classes own their declared internal methods. "
        "Factory drafts may temporarily lack URI/creator/time but must be completed and validated before persistence. "
        "Only SIMULATION_OUTPUT/INTERFACE_DEFINITION use GenericArtifact; no subtype table is needed. "
        "Existing source models remain preserved separately; derived extensions and corrections await project-owner confirmation. "
        "The SQL file is explicitly adopted from historical Code r001 after separate static comparison, not claimed model-authored. "
        "No Code r002, UI/HTTP runtime, tests of application behavior or database execution is authorized in this phase. "
        "Findings must name exact class/UC IDs and conflicting fields; do not invent missing fields not visible in this review slice. "
        "Return findings(severity,artifact_ids,observation,recommendation), strengths and limitations. Evidence: "+json.dumps(evidence,ensure_ascii=False,separators=(",",":")))
