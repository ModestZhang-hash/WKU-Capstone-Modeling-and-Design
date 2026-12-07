"""Task 5: immutable inputs and cross-deliverable acceptance, never SQL execution."""
from __future__ import annotations
import ast
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import importlib.abc
import importlib.util
import json
from pathlib import Path
from types import MappingProxyType
import sys
from uuid import uuid4
from .handoff_contract import ROOT, HandoffError, load_accepted_design
from .runner import verify_prepared_inputs
from .v4_execution import check_module
from .sqlserver import schema_contract

CODE_VERSION='20261028_class_alignment_v4_r002'
CODE_ROOT=ROOT/'artifacts/code'/CODE_VERSION
CODE_MANIFEST_SHA='2a38b6c37d0d6a6ae437b8e4a3ba7bf1ac061a2962fc95d760bd2e7249a3e60d'
SQL_SHA='addaabc88e4efa715869b772a2b500561b2993f264c5c32d0f3930ff45fe3585'
TASK5_AUTH=ROOT/'artifacts/repair/20261027_design_v4_r001/task5/authorization.json'


def digest(content):return sha256(content).hexdigest()


@dataclass(frozen=True)
class AlignmentInputs:
    design_snapshot: object
    code_files: object
    proof_bytes: bytes

    @property
    def design(self):return self.design_snapshot.handoff
    @property
    def sources(self):return {k.removeprefix('application/'):v.decode('utf-8') for k,v in self.code_files.items() if k.startswith('application/') and k.endswith('.py')}
    @property
    def schema(self):return json.loads(self.code_files['application/traceability_app/schema_contract.json'])
    @property
    def sql(self):return self.code_files['sql/schema.sql']
    @property
    def bindings(self):return json.loads(self.proof_bytes)


def load_alignment_inputs(code_root=CODE_ROOT,design_root=None):
    design_root=Path(design_root or ROOT/'artifacts/design/20261027_class_alignment_v4_r001')
    design=load_accepted_design(design_root);code_root=Path(code_root).resolve()
    auth=json.loads(TASK5_AUTH.read_text(encoding='utf-8'))
    if auth.get('task')!=5 or auth.get('authorized') is not True or auth.get('task6_authorized') is not False or auth.get('accepted_task4_manifest_sha256')!=CODE_MANIFEST_SHA:
        raise HandoffError('No matching Task 5 authorization and Task 4 owner acceptance')
    if code_root!=CODE_ROOT.resolve():raise HandoffError('Only accepted Code r002 supplies Task 5 evidence')
    manifest_bytes=(code_root/'file_manifest.json').read_bytes()
    if digest(manifest_bytes)!=CODE_MANIFEST_SHA:raise HandoffError('Accepted Code manifest changed')
    manifest=json.loads(manifest_bytes);buffers={'file_manifest.json':manifest_bytes};names=set()
    for row in manifest['files']:
        name=row['path'];path=(code_root/name).resolve()
        if name in names or not path.is_relative_to(code_root):raise HandoffError('Unsafe or duplicate Code inventory')
        names.add(name);content=path.read_bytes()
        if digest(content)!=row['sha256']:raise HandoffError('Accepted Code file changed: '+name)
        buffers[name]=content
    if {p.relative_to(code_root).as_posix() for p in code_root.rglob('*') if p.is_file()}!=names|{'file_manifest.json'}:raise HandoffError('Missing or unlisted Code checkpoint file')
    prep=code_root/'inputs/accepted_task3_core';coverage=verify_prepared_inputs(design,prep)
    if auth.get('design_handoff_sha256')!=design.verification['hashes']['design_handoff.json']:raise HandoffError('Authority names another Design')
    proof={'design_version':design.verification['version'],'design_handoff_sha256':design.verification['hashes']['design_handoff.json'],
        'design_manifest_sha256':design.verification['hashes']['delivery_manifest.json'],'code_version':CODE_VERSION,'code_manifest_sha256':CODE_MANIFEST_SHA,
        'preparation_manifest_sha256':digest(buffers['inputs/accepted_task3_core/preparation_manifest.json']),'code_files_checked':len(names),'design_files_checked':design.verification['manifest_files_checked'],
        'required_input_leaves':coverage['required_source_leaves'],'task5_authorization_sha256':digest(TASK5_AUTH.read_bytes()),'database_activity':'NOT_RUN'}
    return AlignmentInputs(design,MappingProxyType(buffers),json.dumps(proof,sort_keys=True).encode())


@contextmanager
def memory_product(sources):
    """Isolated import of controlled source bytes for a no-I/O error probe.

    Release inputs are hash-pinned. Synthetic mutations in tests get synthetic
    filenames and cannot count as observed calls to the accepted product.
    """
    prefix='_alignment_candidate_'+uuid4().hex
    class Loader(importlib.abc.Loader):
        def __init__(self,path):self.path=path
        def create_module(self,spec):return None
        def exec_module(self,module):
            module.__file__='<alignment-candidate>/'+self.path
            exec(compile(sources[self.path],module.__file__,'exec'),module.__dict__)
    class Finder(importlib.abc.MetaPathFinder):
        def find_spec(self,fullname,path=None,target=None):
            if fullname!=prefix and not fullname.startswith(prefix+'.'):return None
            remainder=fullname[len(prefix):].lstrip('.').replace('.','/')
            stem='traceability_app'+('/'+remainder if remainder else '')
            filename=stem+'/__init__.py' if stem+'/__init__.py' in sources else stem+'.py'
            if filename not in sources:return None
            return importlib.util.spec_from_loader(fullname,Loader(filename),is_package=filename.endswith('/__init__.py'))
    finder=Finder();sys.meta_path.insert(0,finder)
    try:
        module=__import__(prefix);yield module
    finally:
        sys.meta_path.remove(finder)
        for name in list(sys.modules):
            if name==prefix or name.startswith(prefix+'.'):sys.modules.pop(name,None)


def structural_audit(design,sources,schema,sql):
    issues=[]
    def add(code,detail):issues.append({'code':code,'detail':detail})
    classes={c['id']:c for c in design['classes']};modules={c['planned_module'] for c in classes.values()}
    for module in sorted(modules):
        if module not in sources:add('CODE_API_MISMATCH','Missing module '+module);continue
        expected=[c for c in classes.values() if c['planned_module']==module]
        errors=check_module(sources[module],expected)
        for error in errors:add('CODE_API_MISMATCH',module+': '+error)
        if errors:continue
        tree=ast.parse(sources[module])
        for cls in expected:
            node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls['name'])
            fields={n.attr for n in ast.walk(node) if isinstance(n,ast.Attribute) and isinstance(n.ctx,ast.Store) and isinstance(n.value,ast.Name) and n.value.id=='self'}
            if not {a['name'] for a in cls['attributes']}<=fields:add('CODE_ATTRIBUTE_MISMATCH',cls['name'])
    extra_modules=set(sources)-modules-{'traceability_app/__init__.py','traceability_app/domain/__init__.py'}
    if extra_modules:add('UNDESIGNED_PUBLIC_SOURCE',str(sorted(extra_modules)))
    for uc in design['use_cases']:
        owner=classes.get(uc['owner_class_id'])
        if owner is None or not any(m['name']==uc['owner_method'] for m in owner['methods']):
            add('UC_OWNER_MISMATCH',uc['id']);continue
        declared=set(next(m for m in owner['methods'] if m['name']==uc['owner_method'])['errors'])
        if declared!={e['code'] for e in uc['error_contract']}:add('DESIGN_ERROR_CATALOG_MISMATCH',uc['id'])
    try:
        if schema!=schema_contract(design):add('SCHEMA_CONTRACT_MISMATCH','Logical columns, types, nullable/default/identity/key/FK or physical adaptation differs')
    except (KeyError,TypeError,ValueError) as exc:add('SCHEMA_CONTRACT_MISMATCH',str(exc))
    if digest(sql)!=SQL_SHA:add('SQL_BINDING_MISMATCH','Code SQL is not the unchanged accepted Design v4 script')
    if not any(i['code']=='CODE_API_MISMATCH' for i in issues):
        try:
            with memory_product(sources) as product:
                try:product.TraceabilityApplicationService(object()).create_artifact({})
                except product.DomainError as exc:observed=exc.code
                else:observed='NO_ERROR'
                if observed!='MISSING_INPUT':add('ERROR_CONTRACT_MISMATCH','Missing Artifact input observed '+str(observed)+'; expected MISSING_INPUT')
        except Exception as exc:add('CANDIDATE_IMPORT_OR_PROBE_FAILURE',type(exc).__name__+': '+str(exc))
    counts={'classes':len(classes),'methods':sum(len(c['methods']) for c in classes.values()),'tables':len(design['database']['tables']),
        'logical_columns':sum(len(t['columns']) for t in design['database']['tables']),'use_cases':len(design['use_cases']),'requirements':len(design['requirements'])}
    if counts!={'classes':23,'methods':99,'tables':19,'logical_columns':62,'use_cases':12,'requirements':33}:add('SCOPE_COUNT_MISMATCH',str(counts))
    return {'status':'FAIL' if issues else 'PASS','issues':issues,'counts':counts}


def audit_prepared_inputs(inputs,prepared_root=None):
    try:
        proof=verify_prepared_inputs(inputs.design_snapshot,Path(prepared_root or CODE_ROOT/'inputs/accepted_task3_core'))
        return {'status':'PASS','issues':[],'proof':proof}
    except (HandoffError,KeyError,ValueError,OSError) as exc:
        return {'status':'FAIL','issues':[{'code':'PROMPT_INPUT_MISMATCH','detail':str(exc)}]}


def validate_execution_evidence(inputs,evidence):
    issues=[]
    def add(code,detail):issues.append({'code':code,'detail':detail})
    if evidence.get('bindings')!=inputs.bindings:add('STALE_EXECUTION_BINDING','Executed tests are not bound to the accepted Design/Code/input snapshot')
    expected={name:digest(value.encode()) for name,value in inputs.sources.items()}
    if evidence.get('product_source_sha256')!=expected:add('EXECUTED_SOURCE_MISMATCH','Missing or changed executed product source hashes')
    tests=evidence.get('executed_tests',{})
    if evidence.get('run_exit_code')!=0 or not tests:add('TEST_RUN_NOT_PASS','No complete successful executed test run')
    successful={node for node,row in tests.items() if row.get('call')=='passed' and row.get('setup')=='passed' and row.get('teardown')=='passed'}
    if any(row.get(phase)=='failed' for row in tests.values() for phase in ('setup','call','teardown')):add('FAILED_TEST_EVIDENCE','A test phase failed')
    source_hashes=evidence.get('test_source_sha256',{})
    if not source_hashes:add('TEST_SOURCE_UNBOUND','No executed test-source hashes')
    if evidence.get('test_source_capture_phase')!='BEFORE_COLLECTION':add('TEST_SOURCE_UNBOUND','Test/helper sources were not captured before collection')
    if evidence.get('test_sources_changed_during_execution') is None or evidence.get('test_sources_changed_during_execution'):
        add('TEST_SOURCE_CHANGED_DURING_EXECUTION','Missing before/after test-source proof or edited test/helper inputs')
    for name,expected_hash in source_hashes.items():
        path=ROOT/name
        if not path.is_file() or digest(path.read_bytes())!=expected_hash:add('TEST_SOURCE_MISMATCH',name)
    collected=evidence.get('collected_nodeids',[])
    if len(collected)!=len(set(collected)) or set(collected)!=set(tests) or evidence.get('collection_failures'):
        add('EXECUTED_TEST_IDENTITY_MISMATCH','Collected/executed node inventory is missing, duplicated or incomplete')
    definitions=evidence.get('test_definitions',{})
    for node in tests:
        row=definitions.get(node,{})
        name=row.get('definition_file');collector=row.get('collector_file');function=row.get('function_name')
        try:
            if name not in source_hashes or collector not in source_hashes or not node.startswith(collector+'::'):raise ValueError('Unbound collector/definition')
            tree=ast.parse((ROOT/name).read_text(encoding='utf-8-sig'))
            matches=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==function]
            if not any(row.get('first_line')==min([n.lineno]+[d.lineno for d in n.decorator_list]) for n in matches):raise ValueError('Definition or first line not present')
        except (OSError,ValueError,TypeError):add('EXECUTED_TEST_IDENTITY_MISMATCH',node)
    tools=evidence.get('tooling_source_sha256',{})
    if not tools or evidence.get('tooling_changed_during_execution'):add('EXECUTED_TOOLING_MISMATCH','Missing or changed execution tooling')
    for name,value in tools.items():
        if not (ROOT/name).is_file() or digest((ROOT/name).read_bytes())!=value:add('EXECUTED_TOOLING_MISMATCH',name)
    if evidence.get('code_identity_mismatches'):add('EXECUTED_BYTECODE_MISMATCH','Observed code did not match compiled frozen source')
    from .alignment_evidence import CallRecorder
    code_identities=CallRecorder(inputs).expected_fingerprints
    calls=evidence.get('method_calls',{});observed=[];interfaces=[]
    for cls in inputs.design['classes']:
        for method in cls['methods']:
            key=cls['name']+'.'+method['name']
            if cls['kind']=='protocol':interfaces.append(key);continue
            row=calls.get(key,{})
            good=set(row.get('test_ids',[]))&successful
            if row.get('source_file')!=cls['planned_module'] or row.get('source_sha256')!=expected.get(cls['planned_module']) or not good:
                add('METHOD_EXECUTION_MISSING',key)
            elif row.get('code_fingerprints')!=[code_identities[key]]:add('METHOD_CALLSITE_MISMATCH',key)
            else:observed.append(key)
    return {'status':'FAIL' if issues else 'PASS','issues':issues,'observed_concrete_methods':observed,'interface_declarations':interfaces,'successful_test_ids':sorted(successful)}
