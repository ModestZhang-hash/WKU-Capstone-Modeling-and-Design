"""Portable JSON Schema for the added code-facing Design contract."""
from .v4_contracts import VERSION


def handoff_schema():
    string={"type":"string","minLength":1}
    parameter={"type":"object","properties":{"name":string,"type":string,"default":{"type":"string"}},"required":["name","type"],"additionalProperties":False}
    method={"type":"object","properties":{"name":string,"parameters":{"type":"array","items":{"$ref":"#/$defs/parameter"}},
        "returns":string,"kind":{"enum":["instance","static","class"]},"python_signature":string,
        "logic":{"type":"array","minItems":1,"items":string},"errors":{"type":"array","items":string},
        "source_method_name":string,"implementation":string},
        "required":["name","parameters","returns","kind","python_signature","logic","errors","source_method_name","implementation"]}
    class_={"type":"object","properties":{"id":string,"name":string,"kind":{"enum":["class","enum","protocol"]},"abstract":{"type":"boolean"},
        "extends":{"type":["string","null"]},"attributes":{"type":"array","items":{"type":"object","properties":{"name":string,"type":string,"visibility":string},"required":["name","type","visibility"]}},
        "methods":{"type":"array","items":{"$ref":"#/$defs/method"}},"planned_module":string,"planned_code_class":string},
        "required":["id","name","kind","abstract","extends","attributes","methods","planned_module","planned_code_class"]}
    case={"type":"object","properties":{"id":string,"owner_class_id":string,"owner_method":string,"shared_operation_id":string,
        "collaborator_methods":{"type":"array","minItems":1,"items":{"type":"object","properties":{"class_id":string,"method":string},"required":["class_id","method"]}},
        "inputs":{"type":"array"},"outputs":{"type":"array"},"error_contract":{"type":"array","minItems":1,"items":{"type":"object", "properties":{"code":string,"condition":string,"transport":string,"http_status_if_adapter_added":{"enum":[400,404,409,500]}},"required":["code","condition","transport","http_status_if_adapter_added"]}}},
        "required":["id","owner_class_id","owner_method","shared_operation_id","collaborator_methods","inputs","outputs","error_contract"]}
    return {"$schema":"https://json-schema.org/draft/2020-12/schema","title":"Design v4 code-facing handoff","type":"object",
        "properties":{"schema_version":{"const":VERSION},"classes":{"type":"array","minItems":23,"maxItems":23,"items":{"$ref":"#/$defs/class"}},
            "use_cases":{"type":"array","minItems":12,"maxItems":12,"items":{"$ref":"#/$defs/use_case"}},
            "class_relationships":{"type":"array","minItems":1},"domain_storage_mapping":{"type":"object"},"requirements":{"type":"array","minItems":33,"maxItems":33},
            "database":{"type":"object","required":["tables","sql","sql_artifact"]},"scope":{"type":"object","properties":{"code_generation_authorized":{"const":False}},"required":["code_generation_authorized"]}},
        "required":["schema_version","classes","use_cases","class_relationships","domain_storage_mapping","requirements","database","scope","field_policy","data_dictionary","ui","traceability","tests","v4_lineage"],
        "$defs":{"parameter":parameter,"method":method,"class":class_,"use_case":case},
        "$comment":"Structural schema only. v4_validation additionally checks frozen sources, reference closure, signatures, error catalogs and SQL bytes."}
