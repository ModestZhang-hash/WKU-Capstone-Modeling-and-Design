"""Read-only, hash-pinned Design v4 input boundary for Code preparation."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

DESIGN_VERSION='20261027_class_alignment_v4_r001'
SCHEMA_VERSION='design.class_alignment.20261027.v4'
PINS={
    'design_handoff.json':'f437d4a64b784465076e3fb91f619c3be241d6edfdff8922e53ebe6547074ff6',
    'delivery_manifest.json':'47fd76324ce2cd0afe3f74655b80ef98ebf0885bb45ed97ac6d49d4e4e27f8e2',
    'class_code_contract.json':'a1c2f652391c82a7493ad06580a2fb95907b69671ff4f98dc7a3bfbef3665d0a',
}
ROOT=Path(__file__).resolve().parents[3]
ACCEPTANCE_RECEIPT=ROOT/'artifacts/repair/20261027_design_v4_r001/owner_decisions/20261027_design_v4_acceptance_and_task_gates.json'


class HandoffError(ValueError):
    """Input preparation rejected before any model call or product-source write."""


def canonical(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
def value_hash(value): return sha256(canonical(value)).hexdigest()


@dataclass(frozen=True)
class DesignSnapshot:
    root: Path
    files: Mapping[str,bytes]
    proof_bytes: bytes

    @property
    def handoff(self): return json.loads(self.files['design_handoff.json'])
    @property
    def code_contract(self): return json.loads(self.files['class_code_contract.json'])
    @property
    def verification(self): return json.loads(self.proof_bytes)
    def document(self,name): return json.loads(self.files[name])


def load_accepted_design(design_dir: Path,acceptance_receipt: Path=ACCEPTANCE_RECEIPT) -> DesignSnapshot:
    root=Path(design_dir).resolve()
    if root.name!=DESIGN_VERSION:raise HandoffError('Only the accepted Design v4 may supply active Code inputs')
    buffers={}
    for name,expected in PINS.items():
        try: content=(root/name).read_bytes()
        except OSError as exc: raise HandoffError('Accepted Design hash-bound input is missing: '+name) from exc
        if sha256(content).hexdigest()!=expected:raise HandoffError('Accepted Design hash mismatch: '+name)
        buffers[name]=content
    try:
        receipt_bytes=Path(acceptance_receipt).read_bytes();receipt=json.loads(receipt_bytes)
    except (OSError,ValueError) as exc:raise HandoffError('Missing/invalid owner acceptance receipt') from exc
    if receipt.get('design_acceptance')!='ACCEPTED' or receipt.get('design_version')!=DESIGN_VERSION or receipt.get('accepted_artifact_hashes')!=PINS:
        raise HandoffError('No matching project-owner acceptance receipt')
    manifest=json.loads(buffers['delivery_manifest.json'])
    listed=set()
    for row in manifest['files']:
        name=row['path'];p=(root/name).resolve()
        if not p.is_relative_to(root) or name in listed:raise HandoffError('Unsafe/duplicate Design manifest path')
        listed.add(name)
        try: content=buffers.get(name) if name in buffers else p.read_bytes()
        except OSError as exc:raise HandoffError('Missing Design manifest input: '+name) from exc
        if sha256(content).hexdigest()!=row['sha256']:raise HandoffError('Design manifest hash mismatch: '+name)
        buffers[name]=content
    actual={str(p.relative_to(root)).replace('\\','/') for p in root.rglob('*') if p.is_file() and p!=root/'delivery_manifest.json'}
    if actual!=listed:raise HandoffError('Design package contains unlisted or missing files')
    proof={'status':'ACCEPTED_V4_VERIFIED_READ_ONLY','version':DESIGN_VERSION,'schema_version':SCHEMA_VERSION,
        'hashes':PINS,'manifest_files_checked':len(listed),'owner_acceptance_receipt':str(acceptance_receipt),
        'owner_acceptance_sha256':sha256(receipt_bytes).hexdigest(),
        'generation_status':'NOT_STARTED','database_activity':'NOT_RUN'}
    snap=DesignSnapshot(root,MappingProxyType(buffers),canonical(proof))
    normalized_catalog(snap)
    return snap


def normalized_catalog(snapshot: DesignSnapshot) -> dict:
    d=snapshot.handoff;c=snapshot.code_contract
    if d.get('schema_version')!=SCHEMA_VERSION or c.get('schema_version')!=SCHEMA_VERSION:
        raise HandoffError('Wrong Design contract version')
    classes={x['class_id']:x for x in c['classes']};methods={}
    original={x['id']:x for x in d['classes']}
    if len(classes)!=23 or set(classes)!=set(original):raise HandoffError('Incomplete class catalog')
    for cid,cl in classes.items():
        o=original[cid]
        if cl['class_name']!=o['name'] or cl['planned_code_class']!=o['name'] or cl['kind']!=o['kind'] or cl['attributes']!=o['attributes'] or cl['extends']!=o['extends'] or cl['enum_literals']!=o['enum_literals']:
            raise HandoffError('Design class/code-target correspondence differs: '+cid)
    for m in c['methods']:
        key=m['class_id']+'.'+m['method_name']
        if key in methods:raise HandoffError('Duplicate planned class method: '+key)
        o=next((x for x in original[m['class_id']]['methods'] if x['name']==m['method_name']),None)
        if not o or m['planned_code_method']!=o['name'] or m['python_signature']!=o['python_signature'] or m['logic']!=o['logic'] or m['errors']!=o['errors']:
            raise HandoffError('Design method/code-target correspondence differs: '+key)
        methods[key]=m
    if len(methods)!=99:raise HandoffError('Incomplete method target catalog')
    ucs={};services={}
    for u in d['use_cases']:
        cid,name=u['owner_class_id'],u['owner_method'];key=cid+'.'+name
        if key not in methods:raise HandoffError('Use case has no declared owner method: '+u['id'])
        ref={'module':classes[cid]['planned_module'],'class':classes[cid]['class_name'],'method':name}
        ucs[u['id']]=ref
        if name in services and services[name]!=ref:raise HandoffError('Ambiguous service alias')
        services[name]=ref
    if len(ucs)!=12 or len(services)!=11:raise HandoffError('Incomplete UC/operation mapping')
    return {'classes':classes,'methods':methods,'uc_functions':ucs,'service_map':services,
        'fr_class_methods':{rid:list(row['class_methods']) for rid,row in d['traceability'].items()},
        'binding':snapshot.verification}


def pointer(parts): return ''.join('/'+str(p).replace('~','~0').replace('/','~1') for p in parts)


def at_pointer(value,path):
    if path=='':return value
    for part in path.split('/')[1:]:
        p=part.replace('~1','/').replace('~0','~')
        value=value[int(p)] if isinstance(value,list) else value[p]
    return value


def leaves(value,parts=()):
    if isinstance(value,dict) and value:
        for k,v in value.items():yield from leaves(v,parts+(k,))
    elif isinstance(value,list) and value:
        for i,v in enumerate(value):yield from leaves(v,parts+(i,))
    else:yield parts,value
