"""Execution receipts must observe real product calls, not fixture-only activity."""
from .test_v4_domain import v4
from .fakes import MemoryRepository
from traceability_crew.coding.v4_alignment import load_alignment_inputs
from traceability_crew.coding.alignment_evidence import CallRecorder


def test_recorder_binds_real_method_calls_and_excludes_fixture_writes(v4):
    inputs=load_alignment_inputs();recorder=CallRecorder(inputs)
    repo=MemoryRepository()
    recorder.start('test-recorded-consumer','call')
    try:
        repo.seed_stakeholder('seed-only')
        item=v4.Stakeholder('s','old');item.setName('updated')
        assert item.getName()=='updated'
    finally:recorder.stop()
    result=recorder.snapshot()
    assert result['method_calls']['Stakeholder.setName']['test_ids']==['test-recorded-consumer']
    assert result['method_calls']['Stakeholder.setName']['source_file']=='traceability_app/domain/stakeholder.py'
    assert result['storage_accesses']==[]


def test_same_filename_different_bytecode_is_not_accepted_product_execution(v4):
    import ast
    from traceability_crew.coding.v4_alignment import CODE_ROOT
    inputs=load_alignment_inputs();module='traceability_app/domain/stakeholder.py';tree=ast.parse(inputs.sources[module])
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Stakeholder')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='setName')
    method.body=ast.parse("self.name='forged'").body;ast.fix_missing_locations(tree)
    namespace={'__name__':'v4_product.domain.stakeholder','__package__':'v4_product.domain'}
    exec(compile(tree,str(CODE_ROOT/'application'/module),'exec',dont_inherit=True),namespace)
    item=namespace['Stakeholder']('s','old');recorder=CallRecorder(inputs)
    recorder.start('controlled-bytecode-mutation','call')
    try:item.setName('expected')
    finally:recorder.stop()
    assert item.name=='forged'
    result=recorder.snapshot()
    assert 'Stakeholder.setName' not in result['method_calls']
    assert result['code_identity_mismatches']


def test_edit_after_collection_cannot_be_stamped_as_executed_source(tmp_path):
    from traceability_crew.coding.alignment_evidence import capture_test_sources, bound_test_source_result
    from hashlib import sha256
    path=tmp_path/'tests/test_edit.py';path.parent.mkdir()
    path.write_text('def test_same_definition():\n    pass\n',encoding='utf-8')
    initial=capture_test_sources(tmp_path)
    namespace={};exec(compile(path.read_text(),str(path),'exec'),namespace)
    path.write_text('def test_same_definition():\n    assert False\n',encoding='utf-8')
    namespace['test_same_definition']()  # Loaded passing function, edited file fails.
    result=bound_test_source_result(initial,['tests/test_edit.py'],tmp_path)
    assert result['test_source_sha256']['tests/test_edit.py']==initial['tests/test_edit.py']
    assert result['test_source_sha256']['tests/test_edit.py']!=sha256(path.read_bytes()).hexdigest()
    assert result['test_sources_changed_during_execution']==['tests/test_edit.py']
