"""Task 3 preparation-only entry point. Product generation requires separate Task 4 authorization."""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
from pathlib import Path
from .handoff_contract import load_accepted_design, normalized_catalog, HandoffError, ROOT, canonical, DESIGN_VERSION, PINS
from .contracts import build_tasks, validate_tasks, operation_maps
from .prompts import build_prompt, validate_prompt_set, CONTEXT_POLICY
SNAPSHOT_DIR='inputs/design_v4/'+DESIGN_VERSION
SOURCE_ROLES={"active":"Accepted v4 declarations, assigned method semantics, complete selected UC/field/table/interface/UI contracts",
    "historical":"legacy_v3_* UC fields, source_models and v4_lineage remain in the immutable full input snapshot; never override current contracts",
    "immutable_passthrough":"SQL script copied byte-for-byte, not rewritten by model; diagram source/figures retain exact hashes, with their class/relationship semantics projected into prompts"}
BOUNDED_RULE='Full class declaration API in every prompt; full behavior for assigned methods, globally covering every class and method exactly once. Application methods assemble into one final class in Task 4.'
SCOPE={"task":3,"status":"AUTHORIZED_INPUT_PREPARATION_ONLY","task4_authorization":"NOT_GRANTED","model_calls":0,"product_code_generated":False,"database_activity":"NOT_RUN","ui_http_runtime":"OUT_OF_SCOPE"}
TASK3_AUTHORIZATION=ROOT/'artifacts/repair/20261027_design_v4_r001/task3/authorization.json'

def task3_authorization():
    content=TASK3_AUTHORIZATION.read_bytes();a=json.loads(content)
    if a.get('task')!=3 or a.get('authorized') is not True or a.get('task4_authorized') is not False or a.get('design_version')!=DESIGN_VERSION or a.get('design_handoff_sha256')!=PINS['design_handoff.json']:
        raise HandoffError('No matching Task 3-only authorization record')
    return content

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    content=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)+"\n"
    path.write_text(content,encoding="utf-8",newline="\n")

def digest(path):return sha256(Path(path).read_bytes()).hexdigest()

def verify_design(design_dir):
    s=load_accepted_design(design_dir)
    return s.handoff,s.verification

def generate(*args,**kwargs):
    raise HandoffError("Task 4 generation is not authorized or implemented by this Task 3 entry point")

def _verify_prepared_content(snapshot,output):
    output=Path(output)
    tasks=json.loads((output/"inputs/task_contracts.json").read_text(encoding="utf-8"))
    validate_tasks(snapshot,tasks)
    packets={}
    for t in tasks:
        id_=t["id"]
        packets[id_]={"text":(output/"prompts"/(id_+".prompt.txt")).read_text(encoding="utf-8"),
            "payload":json.loads((output/"inputs/task_payloads"/(id_+".json")).read_text(encoding="utf-8")),
            "receipts":json.loads((output/"inputs/receipts"/(id_+".json")).read_text(encoding="utf-8")),
            "context_policy":json.loads((output/"inputs/context_policy.json").read_text(encoding="utf-8"))}
    if any((output/name).exists() for name in ('application','inference','generation')) or list(output.rglob("*.py")):
        raise HandoffError("Task 3 output contains product source or inference artifacts")
    proof=json.loads((output/"inputs/design_verification.json").read_text(encoding="utf-8"))
    if proof!=snapshot.verification:raise HandoffError("Prepared Design binding differs")
    for name,content in snapshot.files.items():
        if (output/SNAPSHOT_DIR/name).read_bytes()!=content:raise HandoffError("Prepared Design snapshot changed: "+name)
    actual_mirror={str(p.relative_to(output/SNAPSHOT_DIR)).replace('\\','/') for p in (output/SNAPSHOT_DIR).rglob('*') if p.is_file()}
    if actual_mirror!=set(snapshot.files):raise HandoffError('Unexpected file in accepted Design snapshot')
    if digest(output/'inputs/owner_acceptance_receipt.json')!=snapshot.verification['owner_acceptance_sha256']:raise HandoffError('Copied owner acceptance differs')
    if (output/'inputs/task3_authorization.json').read_bytes()!=task3_authorization():raise HandoffError('Task 3 authorization binding differs')
    for folder,suffix in (('prompts','.prompt.txt'),('inputs/task_payloads','.json'),('inputs/receipts','.json')):
        if {p.name for p in (output/folder).iterdir()}!={t['id']+suffix for t in tasks}:raise HandoffError('Unlisted/missing prompt input file')
    report=validate_prompt_set(snapshot,tasks,packets)
    def read(name):return json.loads((output/name).read_text(encoding='utf-8'))
    if read('inputs/operation_maps.json')!=operation_maps(snapshot):raise HandoffError('Prepared operation mapping differs')
    c=normalized_catalog(snapshot)
    expected_coverage={"classes":c["classes"],"methods":c["methods"],"assignments":[{"task_id":t["id"],"declares":t["declares_class_ids"],"methods":t["assigned_methods"]} for t in tasks]}
    if read('inputs/class_method_coverage.json')!=expected_coverage:raise HandoffError('Prepared class/method coverage report differs')
    if read('inputs/authorized_scope.json')!=SCOPE:raise HandoffError('Task 3 authorization boundary changed')
    manifest=read('inputs/prompt_input_manifest.json')
    if manifest.get('coverage')!=report or manifest.get('binding')!=snapshot.verification or manifest.get('source_roles')!=SOURCE_ROLES or manifest.get('bounded_task_rule')!=BOUNDED_RULE:
        raise HandoffError('Prepared prompt manifest contradicts current inputs')
    if len(manifest['tasks'])!=len(tasks):raise HandoffError('Prompt manifest missing tasks')
    for t,row in zip(tasks,manifest['tasks']):
        id_=t['id'];expected_files={"prompt":"prompts/"+id_+".prompt.txt","payload":"inputs/task_payloads/"+id_+".json","receipts":"inputs/receipts/"+id_+".json"}
        if row['task_id']!=id_ or row['module']!=t['module'] or row['kind']!=t['kind'] or row['files']!=expected_files or row['hashes']!={k:digest(output/v) for k,v in expected_files.items()}:
            raise HandoffError('Prompt manifest file binding differs')
    return report

def verify_prepared_inputs(snapshot,output):
    """Strict finalized verification; missing/partial inventories never pass."""
    output=Path(output).resolve()
    try:
        manifest=json.loads((output/'preparation_manifest.json').read_text(encoding='utf-8'))
        if set(manifest)!={'files','status'} or manifest['status']!='INPUTS_ONLY_NO_GENERATION':
            raise HandoffError('Invalid finalized preparation manifest status/schema')
        paths=[row['path'] for row in manifest['files']]
        if len(paths)!=len(set(paths)):raise HandoffError('Duplicate finalized manifest path')
        actual=set()
        for p in output.rglob('*'):
            if p.is_file():
                if not p.resolve().is_relative_to(output):raise HandoffError('Prepared file leaves its package')
                actual.add(p.relative_to(output).as_posix())
        tasks=json.loads((output/'inputs/task_contracts.json').read_text(encoding='utf-8'))
        validate_tasks(snapshot,tasks)
        expected={'input_verification.json'}|{SNAPSHOT_DIR+'/'+name for name in snapshot.files}
        expected|={'inputs/'+name+'.json' for name in ('design_verification','task_contracts','operation_maps','context_policy','authorized_scope','owner_acceptance_receipt','task3_authorization','prompt_input_manifest','class_method_coverage')}
        for t in tasks:
            expected|={'prompts/'+t['id']+'.prompt.txt','inputs/task_payloads/'+t['id']+'.json','inputs/receipts/'+t['id']+'.json'}
        if set(paths)!=expected or actual!=expected|{'preparation_manifest.json'}:
            raise HandoffError('Finalized inventory contains missing, unlisted or stale input files')
        for row in manifest['files']:
            if set(row)!={'path','sha256'} or digest(output/row['path'])!=row['sha256']:
                raise HandoffError('Finalized preparation manifest hash mismatch')
        report=_verify_prepared_content(snapshot,output)
        saved=json.loads((output/'input_verification.json').read_text(encoding='utf-8'))
        if saved!=report:raise HandoffError('Saved verification report differs from current input evidence')
        return report
    except HandoffError:raise
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise HandoffError('Missing or malformed finalized input package') from exc

def prepare_inputs(design_dir,output):
    output=Path(output).resolve()
    for protected in (ROOT/"artifacts/design",ROOT/"artifacts/code"):
        if output.is_relative_to(protected.resolve()):raise HandoffError("Input preparation cannot write inside published Design/Code runs")
    if output.exists() and any(output.iterdir()):raise HandoffError("Use a new empty Task 3 directory; no v3 caches/candidates/resume inputs")
    authorization=task3_authorization()
    s=load_accepted_design(design_dir);tasks=build_tasks(s)
    packets={t["id"]:build_prompt(s,t) for t in tasks}
    coverage=validate_prompt_set(s,tasks,packets)
    output.mkdir(parents=True,exist_ok=True)
    for name,content in s.files.items():
        path=output/SNAPSHOT_DIR/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
    write(output/"inputs/design_verification.json",s.verification)
    write(output/"inputs/task_contracts.json",tasks)
    write(output/"inputs/operation_maps.json",operation_maps(s))
    write(output/"inputs/context_policy.json",CONTEXT_POLICY)
    write(output/"inputs/authorized_scope.json",SCOPE)
    owner_path=output/'inputs/owner_acceptance_receipt.json'
    owner_path.write_bytes(Path(s.verification['owner_acceptance_receipt']).read_bytes())
    if digest(owner_path)!=s.verification['owner_acceptance_sha256']:raise HandoffError('Owner receipt changed during preparation')
    (output/'inputs/task3_authorization.json').write_bytes(authorization)
    index=[]
    for t in tasks:
        id_=t["id"];p=packets[id_]
        files={"prompt":"prompts/"+id_+".prompt.txt","payload":"inputs/task_payloads/"+id_+".json","receipts":"inputs/receipts/"+id_+".json"}
        write(output/files["prompt"],p["text"]);write(output/files["payload"],p["payload"]);write(output/files["receipts"],p["receipts"])
        index.append({"task_id":id_,"module":t["module"],"kind":t["kind"],"files":files,"hashes":{k:digest(output/v) for k,v in files.items()},
            "prompt_utf8_bytes":len(p["text"].encode()),"source_leaf_receipts":len(p["receipts"])})
    write(output/"inputs/prompt_input_manifest.json",{"schema":"v4.prompt_input_manifest.task3","binding":s.verification,"tasks":index,"coverage":coverage,
        "source_roles":SOURCE_ROLES,"bounded_task_rule":BOUNDED_RULE})
    c=normalized_catalog(s)
    write(output/"inputs/class_method_coverage.json",{"classes":c["classes"],"methods":c["methods"],"assignments":[{"task_id":t["id"],"declares":t["declares_class_ids"],"methods":t["assigned_methods"]} for t in tasks]})
    recheck=_verify_prepared_content(s,output)
    write(output/"input_verification.json",recheck)
    manifest=[{"path":str(p.relative_to(output)).replace("\\","/"),"sha256":digest(p)} for p in sorted(output.rglob("*")) if p.is_file()]
    write(output/"preparation_manifest.json",{"files":manifest,"status":"INPUTS_ONLY_NO_GENERATION"})
    final=verify_prepared_inputs(s,output)
    return {"status":"TASK3_INPUTS_PREPARED_NOT_GENERATED","coverage":final,"output":str(output)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--design",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--prepare-inputs-only",action="store_true")
    a=p.parse_args()
    if not a.prepare_inputs_only:raise HandoffError("Task 3 requires --prepare-inputs-only; Task 4 has not been authorized")
    print(json.dumps(prepare_inputs(a.design,a.output)),flush=True)
if __name__=="__main__":main()
