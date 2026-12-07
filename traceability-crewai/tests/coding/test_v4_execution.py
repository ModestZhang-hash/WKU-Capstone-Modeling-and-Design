"""Task 4 rejects stale authority, ambiguous class ownership and API drift."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from traceability_crew.coding.handoff_contract import HandoffError
from traceability_crew.coding.v4_execution import verify_task4_authority, check_module, assemble_service

ROOT=Path(__file__).resolve().parents[2]
PREP=ROOT/'artifacts/code_preparation/20261028_v4_task3_r002'


def test_authority_binds_accepted_inputs_and_does_not_grant_task5(tmp_path):
    r=verify_task4_authority(PREP)
    assert r['authorized'] is True and r['task5_authorized'] is False
    bad=deepcopy(r);bad['accepted_task3_delivery_manifest_sha256']='0'*64
    p=tmp_path/'bad.json';p.write_text(json.dumps(bad))
    with pytest.raises(HandoffError):verify_task4_authority(PREP,p)


def _class():
    return {'name':'Example','kind':'class','abstract':False,'extends':None,'enum_literals':[],
        'methods':[{'name':'change','kind':'instance','python_signature':'change(self, value: str | None = None) -> None'}]}


@pytest.mark.parametrize('source',[
    'def change(self, value: str | None = None) -> None:\n    self.value=value\n',
    'class Example:\n    def change(self, value: str) -> None:\n        self.value=value\n',
    'class Example:\n    def change(self, value: str | None = None) -> None:\n        pass\n',
    'class Example:\n    def change(self, value: str | None = None) -> None:\n        self.value=value\n    def invented(self):\n        return 1\n',
])
def test_bad_class_ownership_signature_or_empty_implementation_is_rejected(source):
    assert check_module(source,[_class()])


def test_real_class_method_and_exact_default_are_accepted():
    source='class Example:\n    def change(self, value: str | None = None) -> None:\n        self.value=value\n'
    assert check_module(source,[_class()])==[]


def test_enum_requires_real_enum_and_exact_members():
    c={'name':'Choice','kind':'enum','abstract':False,'extends':None,'enum_literals':['A','B'],'methods':[]}
    assert check_module("from enum import Enum\nclass Choice(Enum):\n A='A'\n B='B'\n",[c])==[]
    assert check_module("class Choice:\n A='A'\n B='B'\n",[c])
    assert check_module("from enum import Enum\nclass Choice(Enum):\n A='B'\n B='A'\n",[c])


def test_fragment_assembly_produces_one_class_and_owned_methods():
    cls={'name':'TraceabilityApplicationService','kind':'class','abstract':False,'extends':None,'methods':[
        {'name':'__init__','kind':'instance','python_signature':'__init__(self) -> None'},
        {'name':'change','kind':'instance','python_signature':'change(self, value: str | None = None) -> None'}]}
    fragments={'__init__':'class TraceabilityApplicationService:\n    def __init__(self) -> None:\n        self.value=None\n',
        'change':'def change(self, value: str | None = None) -> None:\n    self.value=value\n'}
    source=assemble_service(fragments,cls)
    assert check_module(source,[cls])==[]
    namespace={};exec(source,namespace)
    obj=namespace['TraceabilityApplicationService']();obj.change('ready')
    assert obj.value=='ready'
    with pytest.raises(HandoffError):assemble_service({'__init__':fragments['__init__']},cls)
