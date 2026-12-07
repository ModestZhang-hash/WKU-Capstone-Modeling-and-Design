"""Emit UML/XMI and GMF notation that Papyrus Desktop can open and render."""

from __future__ import annotations

from pathlib import Path
import re
import xml.etree.ElementTree as ET
from uuid import NAMESPACE_URL, uuid5


XMI = "http://www.omg.org/XMI"
UML = "http://www.eclipse.org/uml2/5.0.0/UML"
NOTATION = "http://www.eclipse.org/gmf/runtime/1.0.3/notation"
STYLE = "http://www.eclipse.org/papyrus/infra/gmfdiag/style"
DI = "http://www.eclipse.org/papyrus/0.7.0/sashdi"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
for prefix, uri in (
    ("xmi", XMI), ("uml", UML), ("notation", NOTATION),
    ("style", STYLE), ("di", DI), ("xsi", XSI),
):
    ET.register_namespace(prefix, uri)


def q(uri: str, local: str) -> str:
    return f"{{{uri}}}{local}"


def uid(name: str) -> str:
    return "_" + uuid5(NAMESPACE_URL, f"assignment3:{name}").hex


def _owned_comment(parent: ET.Element, refs: list[str]) -> None:
    if refs:
        owner_id = parent.attrib[q(XMI, "id")]
        comment = ET.SubElement(parent, "ownedComment", {q(XMI, "id"): uid("comment:" + owner_id)})
        ET.SubElement(comment, "body").text = "Source references: " + ", ".join(refs)


def _element_ref(parent: ET.Element, kind: str, identifier: str, filename: str) -> None:
    ET.SubElement(parent, "element", {q(XMI, "type"): f"uml:{kind}", "href": f"{filename}#{identifier}"})


def _bounds(parent: ET.Element, name: str, x: int, y: int, width: int, height: int) -> None:
    ET.SubElement(
        parent, "layoutConstraint",
        {q(XMI, "type"): "notation:Bounds", q(XMI, "id"): uid(name + ":bounds"),
         "x": str(x), "y": str(y), "width": str(width), "height": str(height)},
    )


def _child_node(parent: ET.Element, node_type: str, key: str) -> ET.Element:
    return ET.SubElement(
        parent, "children",
        {q(XMI, "type"): "notation:DecorationNode", q(XMI, "id"): uid(key), "type": node_type},
    )


def _class_shape(
    diagram: ET.Element, item: dict, identifier: str, x: int, y: int, filename: str,
    attribute_ids: list[str], operation_ids: list[str],
) -> str:
    name = item["name"]
    is_enum = item.get("kind") == "enum"
    visual_type = "Enumeration_Shape" if is_enum else "Class_Shape"
    prefix = "Enumeration" if is_enum else "Class"
    shape_id = uid("class_shape:" + name)
    shape = ET.SubElement(
        diagram, "children",
        {q(XMI, "type"): "notation:Shape", q(XMI, "id"): shape_id, "type": visual_type},
    )
    _child_node(shape, f"{prefix}_NameLabel", f"{name}:name_label")
    if not is_enum:
        _child_node(shape, "Class_FloatingNameLabel", f"{name}:floating_label")
    compartment_specs = (
        [("Enumeration_LiteralCompartment", "uml:EnumerationLiteral", "EnumerationLiteral_LiteralLabel", item.get("literals", []), [])]
        if is_enum else
        [
            ("Class_AttributeCompartment", "uml:Property", "Property_ClassAttributeLabel", item.get("attributes", []), attribute_ids),
            ("Class_OperationCompartment", "uml:Operation", "Operation_ClassOperationLabel", item.get("operations", []), operation_ids),
        ]
    )
    for compartment_type, element_type, label_type, values, ids in compartment_specs:
        compartment = ET.SubElement(
            shape, "children",
            {q(XMI, "type"): "notation:BasicCompartment",
             q(XMI, "id"): uid(f"{name}:{compartment_type}"), "type": compartment_type},
        )
        if is_enum:
            ids = [uid(f"literal:{name}:{value}") for value in values]
        for index, value_id in enumerate(ids):
            label = ET.SubElement(
                compartment, "children",
                {q(XMI, "type"): "notation:Shape",
                 q(XMI, "id"): uid(f"{name}:{compartment_type}:{index}"), "type": label_type},
            )
            _element_ref(label, element_type.removeprefix("uml:"), value_id, filename)
            ET.SubElement(
                label, "layoutConstraint",
                {q(XMI, "type"): "notation:Location", q(XMI, "id"): uid(f"{name}:{compartment_type}:{index}:loc")},
            )
        for style_type in ("TitleStyle", "SortingStyle", "FilteringStyle"):
            ET.SubElement(
                compartment, "styles",
                {q(XMI, "type"): f"notation:{style_type}", q(XMI, "id"): uid(f"{name}:{compartment_type}:{style_type}")},
            )
        _bounds(compartment, f"{name}:{compartment_type}", 0, 0, 0, 0)
    if not is_enum:
        compartment = ET.SubElement(
            shape, "children",
            {q(XMI, "type"): "notation:BasicCompartment",
             q(XMI, "id"): uid(f"{name}:nested"), "type": "Class_NestedClassifierCompartment"},
        )
        _bounds(compartment, f"{name}:nested", 0, 0, 0, 0)
    _element_ref(shape, "Enumeration" if is_enum else "Class", identifier, filename)
    count = len(item.get("literals", [])) if is_enum else len(attribute_ids) + len(operation_ids)
    height = min(270, max(75, 48 + count * 21))
    operation_labels = [
        f"+{operation['name']}({operation.get('parameters') or ''}): {operation.get('return_type') or 'void'}"
        for operation in item.get("operations", [])
    ]
    width = max([260] + [50 + 8 * len(label) for label in operation_labels])
    _bounds(shape, f"class_shape:{name}", x, y, width, height)
    return shape_id


def _edge(
    diagram: ET.Element, key: str, visual_type: str, semantic_kind: str,
    semantic_id: str, source_shape: str, target_shape: str, filename: str,
) -> None:
    edge = ET.SubElement(
        diagram, "edges",
        {q(XMI, "type"): "notation:Connector", q(XMI, "id"): uid("edge:" + key),
         "type": visual_type, "source": source_shape, "target": target_shape},
    )
    _element_ref(edge, semantic_kind, semantic_id, filename)
    ET.SubElement(
        edge, "bendpoints",
        {q(XMI, "type"): "notation:RelativeBendpoints", q(XMI, "id"): uid("bend:" + key),
         "points": "[0, 0, 0, 0]$[0, 0, 0, 0]"},
    )


def _multiplicity(end: ET.Element, key: str, value: str | None) -> None:
    value = (value or "1").replace("n", "*").strip()
    if value == "*":
        lower, upper = 0, -1
    elif ".." in value:
        lo, hi = value.split("..", 1)
        lower, upper = int(lo), (-1 if hi == "*" else int(hi))
    else:
        lower = upper = int(value) if value.isdigit() else 1
    ET.SubElement(end, "lowerValue", {q(XMI, "type"): "uml:LiteralInteger", q(XMI, "id"): uid(key + ":lower"), "value": str(lower)})
    ET.SubElement(end, "upperValue", {q(XMI, "type"): "uml:LiteralUnlimitedNatural", q(XMI, "id"): uid(key + ":upper"), "value": str(upper)})


def _association(
    package: ET.Element, key: str, source_id: str, target_id: str,
    source_mult: str | None, target_mult: str | None, name: str,
) -> str:
    identifier = uid("association:" + key)
    end1, end2 = uid(key + ":end1"), uid(key + ":end2")
    association = ET.SubElement(
        package, "packagedElement",
        {q(XMI, "type"): "uml:Association", q(XMI, "id"): identifier,
         "name": name, "memberEnd": f"{end1} {end2}"},
    )
    source_end = ET.SubElement(
        association, "ownedEnd",
        {q(XMI, "type"): "uml:Property", q(XMI, "id"): end1,
         "name": "source", "type": source_id, "association": identifier},
    )
    target_end = ET.SubElement(
        association, "ownedEnd",
        {q(XMI, "type"): "uml:Property", q(XMI, "id"): end2,
         "name": "target", "type": target_id, "association": identifier},
    )
    _multiplicity(source_end, key + ":source", source_mult)
    _multiplicity(target_end, key + ":target", target_mult)
    return identifier


def _diagram(root: ET.Element, key: str, visual_type: str, name: str, package_id: str, filename: str) -> ET.Element:
    diagram = ET.SubElement(
        root, q(NOTATION, "Diagram"),
        {q(XMI, "id"): uid("diagram:" + key), "type": visual_type,
         "name": name, "measurementUnit": "Pixel"},
    )
    ET.SubElement(
        diagram, "styles",
        {q(XMI, "type"): "notation:DiagramStyle", q(XMI, "id"): uid("diagram_style:" + key)},
    )
    _element_ref(diagram, "Package", package_id, filename)
    return diagram


def create_papyrus_project(
    classes: list[dict], relationships: list[dict], use_case_model: dict,
    output_dir: str | Path, *, project_name: str = "Assignment3Traceability",
) -> Path:
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    filename = "Traceability.uml"
    model = ET.Element(q(UML, "Model"), {q(XMI, "version"): "2.0", q(XMI, "id"): uid("model"), "name": "TraceabilityManagementSystem"})
    class_package = ET.SubElement(model, "packagedElement", {q(XMI, "type"): "uml:Package", q(XMI, "id"): uid("package:classes"), "name": "DomainModel"})
    use_case_package = ET.SubElement(model, "packagedElement", {q(XMI, "type"): "uml:Package", q(XMI, "id"): uid("package:usecases"), "name": "UseCases"})

    class_ids = {item["name"]: uid("class:" + item["name"]) for item in classes}
    primitive_names = {"String", "Integer", "Boolean", "Real"}
    for item in classes:
        for attribute in item.get("attributes", []):
            name = str(attribute.get("data_type", "String")).replace("[]", "")
            if name not in class_ids:
                primitive_names.add(name)
        for operation in item.get("operations", []):
            return_type = str(operation.get("return_type") or "")
            if return_type and return_type not in class_ids:
                primitive_names.add(return_type)
            for parameter in str(operation.get("parameters") or "").split(","):
                if parameter.strip():
                    if ":" not in parameter:
                        raise ValueError(f"Operation parameter lacks a type: {parameter!r}")
                    parameter_type = parameter.split(":", 1)[1].strip()
                    if parameter_type not in class_ids:
                        primitive_names.add(parameter_type)
    type_ids: dict[str, str] = {}
    for name in sorted(primitive_names):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            continue
        identifier = uid("primitive:" + name)
        type_ids[name] = identifier
        ET.SubElement(
            class_package, "packagedElement",
            {q(XMI, "type"): "uml:PrimitiveType", q(XMI, "id"): identifier, "name": name},
        )

    resolved_type_ids = {**type_ids, **class_ids}
    attribute_ids: dict[str, list[str]] = {}
    operation_ids: dict[str, list[str]] = {}
    for item in classes:
        name = item["name"]
        kind = "Enumeration" if item.get("kind") == "enum" else "Class"
        attrs = {q(XMI, "type"): f"uml:{kind}", q(XMI, "id"): class_ids[name], "name": name}
        if kind == "Class" and item.get("abstract"):
            attrs["isAbstract"] = "true"
        node = ET.SubElement(class_package, "packagedElement", attrs)
        _owned_comment(node, item.get("source_references", []))
        for literal in item.get("literals", []):
            ET.SubElement(node, "ownedLiteral", {q(XMI, "id"): uid(f"literal:{name}:{literal}"), "name": literal})
        attribute_ids[name] = []
        for index, attribute in enumerate(item.get("attributes", [])):
            aid = uid(f"attribute:{name}:{index}:{attribute['name']}")
            attribute_ids[name].append(aid)
            at = {q(XMI, "id"): aid, "name": attribute["name"]}
            data_type = str(attribute.get("data_type", "String")).replace("[]", "")
            if data_type in resolved_type_ids:
                at["type"] = resolved_type_ids[data_type]
            if attribute.get("visibility") in ("private", "public", "protected", "package"):
                at["visibility"] = attribute["visibility"]
            ET.SubElement(node, "ownedAttribute", at)
        operation_ids[name] = []
        for index, operation in enumerate(item.get("operations", [])):
            oid = uid(f"operation:{name}:{index}:{operation['name']}")
            operation_ids[name].append(oid)
            op = ET.SubElement(node, "ownedOperation", {q(XMI, "id"): oid, "name": operation["name"]})
            for parameter_index, parameter in enumerate(str(operation.get("parameters") or "").split(",")):
                if not parameter.strip():
                    continue
                parameter_name, parameter_type = (part.strip() for part in parameter.split(":", 1))
                if not parameter_name or parameter_type not in resolved_type_ids:
                    raise ValueError(f"Invalid operation parameter: {name}.{operation['name']}({parameter})")
                ET.SubElement(op, "ownedParameter", {
                    q(XMI, "id"): uid(f"parameter:{oid}:{parameter_index}:{parameter_name}"),
                    "name": parameter_name, "direction": "in", "type": resolved_type_ids[parameter_type],
                })
            return_type = str(operation.get("return_type") or "")
            if return_type in resolved_type_ids:
                ET.SubElement(op, "ownedParameter", {q(XMI, "id"): uid(f"return:{oid}"), "direction": "return", "type": resolved_type_ids[return_type]})
        parent = item.get("extends")
        if parent and parent in class_ids:
            ET.SubElement(node, "generalization", {q(XMI, "id"): uid(f"generalization:{name}:{parent}"), "general": class_ids[parent]})

    notation = ET.Element(
        q(XMI, "XMI"),
        {q(XMI, "version"): "2.0", "xmlns:uml": UML},
    )
    class_diagram = _diagram(notation, "class", "PapyrusUMLClassDiagram", "Traceability Class Diagram", uid("package:classes"), filename)
    class_shapes: dict[str, str] = {}
    for index, item in enumerate(classes):
        x, y = 60 + (index % 4) * 600, 60 + (index // 4) * 320
        class_shapes[item["name"]] = _class_shape(
            class_diagram, item, class_ids[item["name"]], x, y, filename,
            attribute_ids[item["name"]], operation_ids[item["name"]],
        )
    for item in classes:
        name, parent = item["name"], item.get("extends")
        if parent in class_shapes:
            _edge(class_diagram, f"generalization:{name}:{parent}", "Generalization_Edge", "Generalization", uid(f"generalization:{name}:{parent}"), class_shapes[name], class_shapes[parent], filename)
    seen_associations: set[tuple[str, str, str]] = set()
    for index, relation in enumerate(relationships):
        source_name, target_name = relation["source"], relation["target"]
        if source_name not in class_shapes or target_name not in class_shapes:
            continue
        label = str(relation.get("label") or "relates")
        signature = (source_name, target_name, label)
        if signature in seen_associations:
            continue
        seen_associations.add(signature)
        key = f"class:{index}:{source_name}:{target_name}:{label}"
        assoc_id = _association(class_package, key, class_ids[source_name], class_ids[target_name], relation.get("source_multiplicity"), relation.get("target_multiplicity"), label)
        _edge(class_diagram, key, "Association_Edge", "Association", assoc_id, class_shapes[source_name], class_shapes[target_name], filename)

    actor_ids: dict[str, str] = {}
    use_case_ids: dict[str, str] = {}
    for actor in use_case_model["actors"]:
        name = actor["name"]
        actor_ids[name] = uid("actor:" + name)
        ET.SubElement(use_case_package, "packagedElement", {q(XMI, "type"): "uml:Actor", q(XMI, "id"): actor_ids[name], "name": name})
    for use_case in use_case_model["use_cases"]:
        name = use_case["name"]
        use_case_ids[name] = uid("usecase:" + name)
        node = ET.SubElement(use_case_package, "packagedElement", {q(XMI, "type"): "uml:UseCase", q(XMI, "id"): use_case_ids[name], "name": name})
        _owned_comment(node, use_case.get("requirement_ids", []))
        if use_case.get("input_contract"):
            comment = ET.SubElement(node, "ownedComment", {q(XMI, "id"): uid(f"usecase-inputs:{name}")})
            ET.SubElement(comment, "body").text = "Inputs: " + ", ".join(
                f"{item['name']}: {item['type']}" for item in use_case["input_contract"]
            )
    use_case_diagram = _diagram(notation, "usecase", "UseCase", "Traceability Use Case Diagram", uid("package:usecases"), filename)
    use_case_shapes: dict[str, str] = {}
    for index, actor in enumerate(use_case_model["actors"]):
        name = actor["name"]
        shape_id = uid("actor_shape:" + name)
        shape = ET.SubElement(use_case_diagram, "children", {q(XMI, "type"): "notation:Shape", q(XMI, "id"): shape_id, "type": "Actor_Shape"})
        for label_type, label_x, label_y in (
            ("Actor_NameLabel", 0, 15),
            ("Actor_StereotypeLabel", 20, 100),
            ("Actor_QualifiedNameLabel", 20, 80),
            ("Actor_FloatingNameLabel", 0, 15),
        ):
            label = _child_node(shape, label_type, f"actor:{name}:{label_type}")
            ET.SubElement(
                label, "layoutConstraint",
                {q(XMI, "type"): "notation:Location", q(XMI, "id"): uid(f"actor:{name}:{label_type}:location"),
                 "x": str(label_x), "y": str(label_y)},
            )
        _element_ref(shape, "Actor", actor_ids[name], filename)
        _bounds(shape, f"actor_shape:{name}", 40, 80 + index * 220, 110, 150)
        use_case_shapes[name] = shape_id
    for index, use_case in enumerate(use_case_model["use_cases"]):
        name = use_case["name"]
        shape_id = uid("use_case_shape:" + name)
        shape = ET.SubElement(use_case_diagram, "children", {q(XMI, "type"): "notation:Shape", q(XMI, "id"): shape_id, "type": "UseCase_Shape"})
        _child_node(shape, "UseCase_NameLabel", f"usecase:{name}:label")
        _element_ref(shape, "UseCase", use_case_ids[name], filename)
        _bounds(shape, f"use_case_shape:{name}", 280 + (index % 2) * 340, 60 + (index // 2) * 160, 240, 100)
        use_case_shapes[name] = shape_id
        for actor_name in use_case.get("actors", []):
            if actor_name not in actor_ids:
                continue
            key = f"usecase:{actor_name}:{name}"
            assoc_id = _association(use_case_package, key, actor_ids[actor_name], use_case_ids[name], "1", "*", "participates")
            _edge(use_case_diagram, key, "Association_Edge", "Association", assoc_id, use_case_shapes[actor_name], shape_id, filename)

    ET.ElementTree(model).write(output / filename, encoding="utf-8", xml_declaration=True)
    ET.ElementTree(notation).write(output / "Traceability.notation", encoding="utf-8", xml_declaration=True)
    di = ET.Element(q(DI, "SashWindowsMngr"), {q(XMI, "version"): "2.0"})
    page_list = ET.SubElement(di, "pageList")
    for diagram_name in ("class", "usecase"):
        available = ET.SubElement(page_list, "availablePage")
        ET.SubElement(available, "emfPageIdentifier", {"href": f"Traceability.notation#{uid('diagram:' + diagram_name)}"})
    sash = ET.SubElement(di, "sashModel", {"currentSelection": "//@sashModel/@windows.0/@children.0"})
    window = ET.SubElement(sash, "windows")
    tab_folder = ET.SubElement(window, "children", {q(XSI, "type"): "di:TabFolder"})
    for diagram_name in ("class", "usecase"):
        child = ET.SubElement(tab_folder, "children")
        ET.SubElement(child, "emfPageIdentifier", {"href": f"Traceability.notation#{uid('diagram:' + diagram_name)}"})
    ET.ElementTree(di).write(output / "Traceability.di", encoding="utf-8", xml_declaration=True)
    project = ET.Element("projectDescription")
    ET.SubElement(project, "name").text = project_name
    ET.SubElement(project, "comment")
    ET.SubElement(project, "projects")
    ET.SubElement(project, "buildSpec")
    ET.SubElement(project, "natures")
    ET.ElementTree(project).write(output / ".project", encoding="utf-8", xml_declaration=True)
    return output
