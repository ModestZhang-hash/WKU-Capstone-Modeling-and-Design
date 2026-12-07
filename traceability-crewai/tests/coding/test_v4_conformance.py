"""Direct actual-source checks against the frozen accepted UML class catalog."""
import ast
from copy import deepcopy
import json
from pathlib import Path
import pytest
from traceability_crew.coding.v4_execution import check_module

ROOT=Path(__file__).resolve().parents[2]
DESIGN=json.loads((ROOT/'artifacts/design/20261027_class_alignment_v4_r001/design_handoff.json').read_text(encoding='utf-8'))
APPLICATION=ROOT/'artifacts/code/20261028_class_alignment_v4_r002/application'
MODULES=sorted({c['planned_module'] for c in DESIGN['classes']})


@pytest.mark.parametrize('module',MODULES)
def test_each_final_module_contains_explicit_same_named_classes_and_all_exact_methods(module):
    classes=[c for c in DESIGN['classes'] if c['planned_module']==module]
    source=(APPLICATION/module).read_text(encoding='utf-8')
    assert check_module(source,classes)==[]
    tree=ast.parse(source)
    for c in classes:
        node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==c['name'])
        assigned={n.attr for n in ast.walk(node) if isinstance(n,ast.Attribute) and isinstance(n.ctx,ast.Store) and isinstance(n.value,ast.Name) and n.value.id=='self'}
        # Protocol and enums have no instance attributes. All declared concrete
        # attributes must be visibly assigned in this class's source.
        assert {a['name'] for a in c['attributes']}<=assigned,(c['name'],assigned)


def test_actual_application_has_no_public_free_function_business_entrypoints():
    tree=ast.parse((APPLICATION/'traceability_app/application_service.py').read_text(encoding='utf-8'))
    assert not [n.name for n in tree.body if isinstance(n,ast.FunctionDef) and not n.name.startswith('_')]
    node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TraceabilityApplicationService')
    assert len([n for n in node.body if isinstance(n,ast.FunctionDef) and not n.name.startswith('_')])==11


def test_signature_or_enum_member_mutation_fails_direct_conformance():
    cls=next(c for c in DESIGN['classes'] if c['name']=='Stakeholder')
    source=(APPLICATION/cls['planned_module']).read_text(encoding='utf-8')
    assert check_module(source.replace('newName: str','newName: int'),[cls])
    enum=next(c for c in DESIGN['classes'] if c['name']=='ArtifactType')
    original=(APPLICATION/enum['planned_module']).read_text(encoding='utf-8')
    assert check_module(original.replace("'REQUIREMENT_SPEC'","'OTHER'"),[enum])
