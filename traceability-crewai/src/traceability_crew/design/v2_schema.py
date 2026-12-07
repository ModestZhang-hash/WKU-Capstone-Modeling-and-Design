"""Native JSON grammar shapes for local model responses, plus semantic gates."""

S = {"type": "string"}
B = {"type": "boolean"}


def array(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum}


def obj(properties, required=None):
    return {"type": "object", "properties": properties, "required": list(properties) if required is None else required}


def response_schema(kind: str) -> dict:
    strings = array(S)
    provenance = {"type": "string", "enum": ["derived", "inferred", "user-approved", "approved", "source", "explicit"]}
    decision = obj({"choice": S, "rationale": S, "alternative": S, "basis": provenance})
    field = obj({"name": S, "type": S, "required": B, "nullable": B, "format": S})
    service = obj({"operation": S, "method": S, "path": S, "request_fields": strings, "response_fields": strings, "errors": array(S, 1)})
    if kind in {"use_case", "use_cases"}:
        case = obj({"id": S, "name": S, "summary": S, "preconditions": strings,
                    "inputs": array(field, 1), "outputs": array(field, 1),
                    "main_flow": array(S, 1), "alternate_flows": array(obj({"condition": S, "steps": array(S, 1)})),
                    "errors": array(obj({"condition": S, "response": S}), 1), "state_changes": array(S, 1),
                    "service": service, "ui": obj({"view": S, "actions": strings, "fields": strings}),
                    "source_ids": array(S, 1), "decisions": array(decision)})
        return obj({"designs": array(case, 1)})
    if kind == "architecture":
        component = obj({"id": S, "name": S, "layer": {"type": "string", "enum": ["presentation", "application", "domain", "persistence"]}, "responsibility": S, "source_ids": array(S, 1)})
        interface = obj({"id": S, "name": S, "provider": S, "consumer": S, "operation": S, "request_fields": array(S, 1), "response_fields": array(S, 1), "errors": array(S, 1), "source_ids": array(S, 1)})
        connection = obj({"from": S, "to": S, "interface_ids": array(S, 1), "message": S})
        return obj({"components": array(component, 5), "interfaces": array(interface, 4), "connections": array(connection, 4), "decisions": array(decision)})
    if kind == "field_policy":
        return obj({"fields": array(obj({"name": S, "type": S, "format": S, "nullable": B, "omission_policy": S, "validation_rules": array(S, 1), "basis": provenance, "source_ids": array(S, 1)}), 1), "decisions": array(decision)})
    if kind == "ui":
        ui_field = obj({"name": S, "label": S, "type": S, "required": B, "nullable": B, "control": S, "source_field": S})
        screen = obj({"id": S, "name": S, "use_case_ids": array(S, 1), "fields": array(ui_field, 1), "actions": array(S, 1), "success_feedback": array(S, 1), "error_feedback": array(S, 1), "navigation": array(S, 1)})
        return obj({"screens": {**array(screen, 7), "maxItems": 7}})
    if kind == "consistency_review":
        return obj({"findings": array(obj({"id": S, "severity": {"type": "string", "enum": ["high", "medium", "low"]}, "artifact_ids": array(S, 1), "observation": S, "recommendation": S})), "strengths": array(S, 1), "limitations": array(S, 1)})
    raise ValueError(kind)
