"""Pytest evidence capture: real frozen-source calls and offline storage arguments.

No SQL engine, model call or product mutation. Captured storage events contain
column names only, never values or credentials. This is not a security sandbox.
"""
from __future__ import annotations
from hashlib import sha256
import inspect
import json
from pathlib import Path
import re
import sys
import types
from datetime import datetime,timezone
from .handoff_contract import ROOT,HandoffError
from .v4_alignment import CODE_ROOT,load_alignment_inputs,digest


def _code_identity(code):
    def constant(value):
        if isinstance(value,types.CodeType):return {'code':_code_identity(value)}
        if isinstance(value,tuple):return {'tuple':[constant(v) for v in value]}
        if isinstance(value,frozenset):return {'frozenset':sorted(repr(v) for v in value)}
        if isinstance(value,bytes):return {'bytes':value.hex()}
        return {'type':type(value).__name__,'value':repr(value)}
    value={'bytecode':code.co_code.hex(),'constants':[constant(v) for v in code.co_consts],'names':code.co_names,'varnames':code.co_varnames,
        'freevars':code.co_freevars,'cellvars':code.co_cellvars,'flags':code.co_flags,'argcount':code.co_argcount,'posonly':code.co_posonlyargcount,
        'kwonly':code.co_kwonlyargcount,'qualname':code.co_qualname,'first_line':code.co_firstlineno,'exception_table':getattr(code,'co_exceptiontable',b'').hex()}
    return digest(json.dumps(value,sort_keys=True).encode())


class CallRecorder:
    def __init__(self,inputs):
        self.inputs=inputs;self.node=None;self.phase=None;self.previous=None;self.running=False
        self.expected={c['name']+'.'+m['name']:(c['planned_module'],digest(inputs.sources[c['planned_module']].encode())) for c in inputs.design['classes'] for m in c['methods']}
        self.paths={(CODE_ROOT/'application'/name).as_posix().lower():name for name in inputs.sources}
        self.calls={};self.accesses={};self.identity_mismatches={};self.fingerprint_cache={};self.expected_fingerprints={}
        def collect(code):
            if code.co_qualname in self.expected:self.expected_fingerprints[code.co_qualname]=_code_identity(code)
            for value in code.co_consts:
                if isinstance(value,types.CodeType):collect(value)
        for name,source in inputs.sources.items():collect(compile(source,str(CODE_ROOT/'application'/name),'exec',dont_inherit=True))
        self.columns={t['name']:{c['name'] for c in t['columns']} for t in inputs.design['database']['tables']}

    def start(self,node,phase):
        self.node=node;self.phase=phase
        if not self.running:self.previous=sys.getprofile();sys.setprofile(self._profile);self.running=True

    def stop(self):
        if self.running:sys.setprofile(self.previous);self.running=False

    def _product_owner(self,frame):
        while frame is not None:
            filename=frame.f_code.co_filename.replace('\\','/').lower()
            key=frame.f_code.co_qualname
            if filename in self.paths and key in self.expected:return key
            frame=frame.f_back
        return None

    def _profile(self,frame,event,arg):
        if event!='call' or self.node is None:return
        filename=frame.f_code.co_filename.replace('\\','/').lower();key=frame.f_code.co_qualname
        if filename in self.paths and key in self.expected:
            module,source_hash=self.expected[key]
            fingerprint=self.fingerprint_cache.get(frame.f_code)
            if fingerprint is None:fingerprint=_code_identity(frame.f_code);self.fingerprint_cache[frame.f_code]=fingerprint
            if fingerprint!=self.expected_fingerprints[key]:
                self.identity_mismatches[(key,self.node)]=fingerprint;return
            row=self.calls.setdefault(key,{'source_file':module,'source_sha256':source_hash,'test_ids':set(),'phases':set(),'first_lines':set(),'code_fingerprints':set()})
            row['test_ids'].add(self.node);row['phases'].add(self.phase);row['first_lines'].add(frame.f_code.co_firstlineno)
            row['code_fingerprints'].add(fingerprint)
        elif key=='MemoryRepository._event' and filename.endswith('/tests/coding/fakes.py'):
            owner=self._product_owner(frame.f_back)
            if owner is None:return
            table=frame.f_locals.get('table');operation=frame.f_locals.get('operation');value=frame.f_locals.get('value')
            if table not in self.columns:return
            columns=set()
            if isinstance(value,dict):
                for name,item in value.items():
                    if name in {'keys','changes'} and isinstance(item,dict):columns.update(item)
                    else:columns.add(name)
            columns&=self.columns[table]
            self.accesses.setdefault((self.node,owner,table,operation,'PYTHON_REPOSITORY_ARGUMENTS'),set()).update(columns)
        elif key=='RecordingCursor.execute' and filename.endswith('/tests/coding/test_generated_storage.py'):
            owner=self._product_owner(frame.f_back)
            if owner is None:return
            sql=frame.f_locals.get('sql','');match=re.search(r'\[dbo\]\.\[([^\]]+)\]',sql)
            if not match or match.group(1) not in self.columns:return
            table=match.group(1);columns={c for c in self.columns[table] if '['+c+']' in sql}
            operation=sql.split(None,1)[0].lower()
            self.accesses.setdefault((self.node,owner,table,operation,'RECORDED_SQL_TEXT_NOT_EXECUTED'),set()).update(columns)

    def snapshot(self):
        calls={key:{k:sorted(v) if isinstance(v,set) else v for k,v in row.items()} for key,row in self.calls.items()}
        accesses=[{'test_id':key[0],'code_method':key[1],'table':key[2],'operation':key[3],'observation_kind':key[4],'columns':sorted(columns),'scope':'Offline arguments or recorded SQL only; not committed DB activity'} for key,columns in sorted(self.accesses.items())]
        return {'method_calls':calls,'storage_accesses':accesses,'code_identity_mismatches':[{'method':key[0],'test_id':key[1],'observed_code_fingerprint':value} for key,value in sorted(self.identity_mismatches.items())]}


def pytest_addoption(parser):parser.addoption('--alignment-evidence',action='store',default=None)


_state=None


def capture_test_sources(root=ROOT):
    root=Path(root)
    return {p.relative_to(root).as_posix():digest(p.read_bytes()) for p in (root/'tests').rglob('*.py')}


def bound_test_source_result(initial,loaded_names,root=ROOT):
    root=Path(root);names=sorted(set(loaded_names))
    hashes={name:initial[name] for name in names if name in initial}
    changed=[name for name in names if name not in initial or not (root/name).is_file() or digest((root/name).read_bytes())!=initial[name]]
    return {'test_source_sha256':hashes,'test_sources_changed_during_execution':changed,'test_source_capture_phase':'BEFORE_COLLECTION'}


def pytest_configure(config):
    global _state
    output=config.getoption('--alignment-evidence')
    if not output:return
    path=Path(output).resolve()
    if not path.is_relative_to((ROOT/'artifacts/alignment').resolve()):raise HandoffError('Task 5 execution evidence must stay in a separate alignment run')
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():raise HandoffError('Do not overwrite an earlier execution evidence file')
    inputs=load_alignment_inputs()
    tooling={p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in (ROOT/'src/traceability_crew/coding').glob('*.py')}
    _state={'path':path,'inputs':inputs,'recorder':CallRecorder(inputs),'tests':{},'definitions':{},'collected':[],'collection_failures':[],'tooling_at_start':tooling,
        'test_sources_before_collection':capture_test_sources(),'started_utc':datetime.now(timezone.utc).isoformat()}


def pytest_collection_modifyitems(session,config,items):
    if _state is None:return
    for item in items:
        _state['collected'].append(item.nodeid)
        function=inspect.unwrap(item.obj);code=getattr(function,'__code__',None)
        file=Path(code.co_filename).resolve() if code else None
        _state['definitions'][item.nodeid]={'definition_file':file.relative_to(ROOT).as_posix() if file and file.is_relative_to(ROOT) else None,
            'function_name':getattr(function,'__name__',None),'first_line':code.co_firstlineno if code else None,
            'collector_file':Path(str(item.path)).resolve().relative_to(ROOT).as_posix()}


def _activate(item,phase):
    if _state is None:return
    # Profile product tests; input-projection tests do not execute the product.
    node=item.nodeid
    enabled=node.startswith('tests/coding/test_v4_') or node.startswith('tests/coding/test_alignment_contract_behavior.py') or node.startswith('tests/coding/test_design_code_alignment.py')
    if enabled:_state['recorder'].start(node,phase)
    else:_state['recorder'].stop()


def pytest_runtest_setup(item):_activate(item,'setup')
def pytest_runtest_call(item):_activate(item,'call')
def pytest_runtest_teardown(item):_activate(item,'teardown')


def pytest_runtest_logreport(report):
    if _state is None:return
    row=_state['tests'].setdefault(report.nodeid,{})
    row[report.when]=report.outcome
    if report.when=='teardown':_state['recorder'].stop()


def pytest_collectreport(report):
    if _state is not None and report.failed:_state['collection_failures'].append(report.nodeid)


def pytest_sessionfinish(session,exitstatus):
    if _state is None:return
    _state['recorder'].stop();inputs=_state['inputs'];result=_state['recorder'].snapshot()
    loaded_sources=set()
    for module in list(sys.modules.values()):
        filename=getattr(module,'__file__',None)
        if not isinstance(filename,str) or not filename.endswith('.py'):continue
        path=Path(filename).resolve()
        if path.is_relative_to(ROOT/'tests'):loaded_sources.add(path.relative_to(ROOT).as_posix())
    for definition in _state['definitions'].values():
        loaded_sources.update(name for name in (definition['definition_file'],definition['collector_file']) if name)
    test_sources=bound_test_source_result(_state['test_sources_before_collection'],loaded_sources)
    result.update({'schema':'task5.executed_evidence.v1','bindings':inputs.bindings,'started_utc':_state['started_utc'],'finished_utc':datetime.now(timezone.utc).isoformat(),
        'run_exit_code':int(exitstatus),'collected_nodeids':_state['collected'],'test_definitions':_state['definitions'],'executed_tests':_state['tests'],
        'collection_failures':_state['collection_failures'],**test_sources,
        'tooling_source_sha256':_state['tooling_at_start'],
        'tooling_changed_during_execution':[name for name,value in _state['tooling_at_start'].items() if digest((ROOT/name).read_bytes())!=value],
        'product_source_sha256':{name:digest(value.encode()) for name,value in inputs.sources.items()},
        'scope':'Main-thread Python calls to accepted product filenames; fixture-only writes excluded. Method invocation is observation, not by itself proof of all semantics. Assertions and source-bound passing test definitions provide the behavioral evidence.'})
    _state['path'].write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
