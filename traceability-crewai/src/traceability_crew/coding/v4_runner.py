"""Authorized v4 candidate generation. No application or database execution."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from traceability_crew.config import LocalLLMSettings
from .handoff_contract import load_accepted_design,HandoffError
from .runner import verify_prepared_inputs
from .v4_execution import ROOT,PREP,verify_task4_authority,check_module

RUN=ROOT/'artifacts/code/20261028_class_alignment_v4_r002'


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')


def generate(names=None):
    auth=verify_task4_authority();snapshot=load_accepted_design(ROOT/'artifacts/design/20261027_class_alignment_v4_r001')
    coverage=verify_prepared_inputs(snapshot,PREP/'core')
    if not RUN.exists():
        RUN.mkdir();shutil.copytree(PREP/'core',RUN/'inputs/accepted_task3_core')
        write(RUN/'inputs/task4_authorization.json',auth);write(RUN/'inputs/input_verification.json',coverage)
    else:
        if json.loads((RUN/'inputs/task4_authorization.json').read_text(encoding='utf-8'))!=auth:raise HandoffError('Cannot resume a different Task 4 input')
        verify_prepared_inputs(snapshot,RUN/'inputs/accepted_task3_core')
    tasks=json.loads((PREP/'core/inputs/task_contracts.json').read_text(encoding='utf-8'))
    if names and not set(names)<={t['id'] for t in tasks}:raise HandoffError('Unknown preparation task')
    from .v4_agent import create_v4_agent
    from .agent import run_code_task
    agent,llm=create_v4_agent(LocalLLMSettings.from_env(),RUN/'inference')
    records_path=RUN/'generation/records.json'
    records=json.loads(records_path.read_text(encoding='utf-8')) if records_path.exists() else {}
    for task in tasks:
        id_=task['id']
        if names and id_ not in names:continue
        if id_ in records:
            print('RETAINED '+id_,flush=True);continue
        original=(PREP/'core/prompts'/f'{id_}.prompt.txt').read_text(encoding='utf-8')
        execution='Task 4 is now explicitly authorized by the user. Execute the following unchanged prepared task. The historical pending authorization text does not revoke this separately recorded grant. Return only assigned Python source.\n\n'+original
        stem=RUN/'generation'/id_
        write(Path(str(stem)+'.execution.prompt.txt'),execution)
        llm.task_label=id_;started=datetime.now(timezone.utc).isoformat();source='';errors=[]
        print('GENERATE '+id_,flush=True)
        try:
            raw=run_code_task(agent,execution);write(Path(str(stem)+'.raw.txt'),raw)
            match=re.search(r'```(?:python|py)?\s*\n([\s\S]*?)\n```',raw)
            source=match.group(1) if match else raw.strip()
            write(Path(str(stem)+'.candidate.py'),source+'\n')
            if task['kind']=='module':
                classes=[c for c in snapshot.handoff['classes'] if c['id'] in task['class_ids']]
                errors=check_module(source,classes)
            else:
                import ast
                ast.parse(source)
        except Exception as exc:errors=[type(exc).__name__+': '+str(exc)]
        record={'task_id':id_,'started_utc':started,'origin':'Real local CrewAI Code Agent / Ollama DeepSeek','accepted_task3_manifest_sha256':auth['accepted_task3_delivery_manifest_sha256'],
            'prepared_prompt_sha256':sha256((PREP/'core/prompts'/f'{id_}.prompt.txt').read_bytes()).hexdigest(),'execution_prompt_sha256':sha256(Path(str(stem)+'.execution.prompt.txt').read_bytes()).hexdigest(),
            'candidate_sha256':sha256(Path(str(stem)+'.candidate.py').read_bytes()).hexdigest() if source else None,'module':task['module'],'kind':task['kind'],
            'direct_structure_errors':errors,'status':'DRAFT_REQUIRES_AUTHOR_REPAIR' if errors else 'MODEL_CANDIDATE_PENDING_BEHAVIOR_VERIFICATION','behavior_status':'NOT_YET_VERIFIED'}
        records[id_]=record;write(Path(str(stem)+'.record.json'),record);write(records_path,records)
        print('RECORDED '+id_+' '+record['status'],flush=True)
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--tasks',nargs='*');args=parser.parse_args()
    generate(args.tasks)
