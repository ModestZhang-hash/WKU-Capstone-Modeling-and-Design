"""Task 4 authority and direct source conformance; no model/database operations."""
from __future__ import annotations
import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from .handoff_contract import HandoffError

ROOT=Path(__file__).resolve().parents[3]
PREP=ROOT/'artifacts/code_preparation/20261028_v4_task3_r002'
AUTH=ROOT/'artifacts/repair/20261027_design_v4_r001/task4/authorization.json'
ACCEPTED_PREPARATION_SHA='aafa9e55f6464fd9d552e6b30e2a724890748dc718058db970269f9c6ff71ecb'


def verify_task4_authority(preparation=PREP, receipt=AUTH):
    preparation=Path(preparation).resolve()
    try:
        auth=json.loads(Path(receipt).read_text(encoding='utf-8'))
        if preparation!=PREP.resolve() or auth['task']!=4 or auth['authorized'] is not True or auth['task5_authorized'] is not False:
            raise HandoffError('Task 4 requires its explicit scope-limited user authorization')
        content=(preparation/'delivery_manifest.json').read_bytes()
        if sha256(content).hexdigest()!=ACCEPTED_PREPARATION_SHA or auth['accepted_task3_delivery_manifest_sha256']!=ACCEPTED_PREPARATION_SHA:
            raise HandoffError('Task 4 received a different Task 3 delivery')
        manifest=json.loads(content);paths=set()
        for row in manifest['files']:
            name=row['path'];p=(preparation/name).resolve()
            if name in paths or not p.is_relative_to(preparation) or sha256(p.read_bytes()).hexdigest()!=row['sha256']:
                raise HandoffError('Accepted Task 3 inventory differs')
            paths.add(name)
        actual={p.relative_to(preparation).as_posix() for p in preparation.rglob('*') if p.is_file()}
        if actual!=paths|{'delivery_manifest.json'}:raise HandoffError('Unlisted/missing Task 3 files')
        if auth['accepted_task3_core_manifest_sha256']!=sha256((preparation/'core/preparation_manifest.json').read_bytes()).hexdigest():
            raise HandoffError('Accepted core inputs changed')
        return auth
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise HandoffError('Missing or malformed Task 4 authority') from exc


def _signature(method):
    # AST normalization ignores whitespace/quote style, preserves annotation/default semantics.
    return ast.dump(method.args,include_attributes=False),ast.dump(method.returns,include_attributes=False) if method.returns else None


def check_module(source, classes):
    try:tree=ast.parse(source)
    except SyntaxError as exc:return ['SyntaxError: '+str(exc)]
    errors=[];expected={c['name']:c for c in classes}
    defs=[n for n in tree.body if isinstance(n,ast.ClassDef)]
    named={n.name:n for n in defs}
    if any(sum(n.name==name for n in defs)!=1 for name in expected):errors.append('Missing/duplicate explicit designed class')
    if {n.name for n in defs if not n.name.startswith('_')}-set(expected):errors.append('Undesigned public class')
    if any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and not n.name.startswith('_') for n in tree.body):errors.append('Public module function cannot replace a class method')
    for name,c in expected.items():
        node=named.get(name)
        if node is None:continue
        bases={ast.unparse(b).split('.')[-1] for b in node.bases}
        if c.get('extends') and c['extends'] not in bases:errors.append(name+': missing designed parent')
        required={'enum':'Enum','protocol':'Protocol'}.get(c['kind'])
        if required and required not in bases:errors.append(name+': wrong type kind '+c['kind'])
        if c.get('abstract') and 'ABC' not in bases:errors.append(name+': missing ABC')
        methods=[n for n in node.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
        method_names=[n.name for n in methods];wanted={m['name'] for m in c['methods']}
        if set(n for n in method_names if not n.startswith('_'))-wanted:errors.append(name+': undesigned public method')
        for m in c['methods']:
            if method_names.count(m['name'])!=1:
                errors.append(name+'.'+m['name']+': missing/duplicate class method');continue
            actual=next(n for n in methods if n.name==m['name'])
            target=ast.parse('def '+m['python_signature']+':\n pass').body[0]
            if isinstance(actual,ast.AsyncFunctionDef) or _signature(actual)!=_signature(target):errors.append(name+'.'+m['name']+': signature mismatch')
            decorators={ast.unparse(x).split('.')[-1] for x in actual.decorator_list}
            kind=m['kind'];required_decorator={'static':'staticmethod','class':'classmethod'}.get(kind)
            if (required_decorator and required_decorator not in decorators) or (kind=='instance' and decorators&{'staticmethod','classmethod'}):errors.append(name+'.'+m['name']+': descriptor kind mismatch')
            body=[x for x in actual.body if not (isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and isinstance(x.value.value,str))]
            if c['kind']!='protocol' and (not body or all(isinstance(x,ast.Pass) or (isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and x.value.value is Ellipsis) for x in body)):
                errors.append(name+'.'+m['name']+': empty implementation')
        if c['kind']=='enum':
            values={}
            for n in node.body:
                if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
                    try:values[n.targets[0].id]=ast.literal_eval(n.value)
                    except (ValueError,TypeError):errors.append(name+': nonliteral enum value')
            if values!={v:v for v in c['enum_literals']}:errors.append(name+': enum members differ')
    return errors


def assemble_service(fragments, cls):
    wanted=[m['name'] for m in cls['methods']]
    if set(fragments)!=set(wanted):raise HandoffError('Missing/extra owned method fragments')
    imports=[];seen=set();methods=[]
    for name in wanted:
        tree=ast.parse(fragments[name]);found=[]
        for n in tree.body:
            if isinstance(n,(ast.Import,ast.ImportFrom)):
                key=ast.dump(n)
                if key not in seen:seen.add(key);imports.append(n)
            if isinstance(n,ast.ClassDef):
                if n.name!=cls['name']:raise HandoffError('Fragment has a different class owner')
                found.extend(x for x in n.body if isinstance(x,ast.FunctionDef) and x.name==name)
            elif isinstance(n,ast.FunctionDef) and n.name==name:found.append(n)
        if len(found)!=1:raise HandoffError('Fragment lacks its unique assigned method: '+name)
        methods.append(deepcopy(found[0]))
    future=ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0)
    imports=[n for n in imports if not (isinstance(n,ast.ImportFrom) and n.module=='__future__')]
    node=ast.ClassDef(name=cls['name'],bases=[],keywords=[],body=methods,decorator_list=[])
    tree=ast.fix_missing_locations(ast.Module(body=[future]+imports+[node],type_ignores=[]))
    source=ast.unparse(tree)+'\n'
    errors=check_module(source,[cls])
    if errors:raise HandoffError('; '.join(errors))
    return source
