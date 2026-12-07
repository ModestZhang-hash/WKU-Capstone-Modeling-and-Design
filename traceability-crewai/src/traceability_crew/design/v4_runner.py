"""Execute authorized repair Tasks 1–2 only; stop at owner review before Code."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from traceability_sql_agent.baseline import AcceptedBaseline, DESIGN_RELATIVE
from traceability_crew.assignment3.schema_agent import _parse_json
from .v4_agent import create_design_reviewer, run_design_review
from .v4_contracts import build_v4_package, VERSION
from .v4_prompts import projections, review_prompt, REVIEW_SCHEMA
from .v4_validation import validate_v4_package
from .v4_delivery import render_package, write_json


def digest(path): return sha256(Path(path).read_bytes()).hexdigest()


def validate_output_path(root,output):
    root=Path(root).resolve();output=Path(output).resolve()
    if output.parent!=root/'artifacts/design' or re.fullmatch(r'\d{8}_class_alignment_v4_r\d{3}',output.name) is None:
        raise ValueError('Use a dedicated immediate-child YYYYMMDD_class_alignment_v4_rNNN run')
    if output.exists():
        marker=output/'v4_run_marker.json'
        if not marker.is_file():raise ValueError('Existing unmarked directories cannot be used or overwritten')
        record=json.loads(marker.read_text(encoding='utf-8'))
        if record.get('contract')!=VERSION or record.get('run_name')!=output.name or record.get('baseline_sha256')!='5b6ff6c5dac96d8f4b9d0a1e7510d7a53906e8ed36b51eb9da1941d836601762':
            raise ValueError('Existing directory is not this Design v4 run')
    if (output/'completion.json').exists():raise ValueError('Published Design v4 is immutable; create a new run')
    return output


def _valid_review(value):
    if not isinstance(value,dict) or not all(isinstance(value.get(k),list) for k in ("findings","strengths","limitations")): return False
    return all(isinstance(f,dict) and f.get("severity") in {"high","medium","low"} and
        isinstance(f.get("artifact_ids"),list) and bool(f.get("observation")) and bool(f.get("recommendation")) for f in value["findings"])


def run(root: Path, output: Path, publish=False):
    root=root.resolve();output=validate_output_path(root,output)
    frozen=AcceptedBaseline(root).verify()
    base=json.loads((root/DESIGN_RELATIVE/'design_handoff.json').read_text(encoding='utf-8'))
    package=build_v4_package(base,frozen.ddl_bytes.decode())
    package['v4_lineage']['baseline_generated_at_utc']=package['generated_at_utc']
    package['generated_at_utc']=datetime.now(timezone.utc).isoformat()
    for old in ('agent_review','agent_review_passes','author_assessment','verification','current_design_diagrams','diagrams'):
        if old in package: package['v4_lineage']['legacy_'+old]=package.pop(old)
    report=validate_v4_package(package,base)
    if report['status']!='PASS': raise RuntimeError('Design v4 static acceptance failed: '+str(report['errors']))
    output.mkdir(parents=True,exist_ok=True)
    write_json(output/'v4_run_marker.json',{'contract':VERSION,'run_name':output.name,'baseline_sha256':frozen.evidence['design_sha256']})
    write_json(output/'candidate_handoff.json',package)
    write_json(output/'baseline_verification.json',frozen.evidence)
    reviews={};agent=llm=None
    for label,evidence in projections(package).items():
        prompt=review_prompt(label,evidence)
        key=sha256(prompt.encode()).hexdigest()
        folder=output/'tasks';folder.mkdir(exist_ok=True)
        accepted=folder/(label+'.json'); record_path=folder/(label+'.record.json')
        if accepted.exists() and record_path.exists():
            rec=json.loads(record_path.read_text(encoding='utf-8'))
            value=json.loads(accepted.read_text(encoding='utf-8'))
            if rec.get('prompt_sha256')==key and digest(folder/rec['raw_file'])==rec.get('raw_sha256') and digest(accepted)==rec.get('data_sha256') and _valid_review(value):
                reviews[label]=value;print('REUSE',label,flush=True);continue
        if agent is None: agent,llm=create_design_reviewer(output/'inference')
        llm.output_schema=REVIEW_SCHEMA
        prior=list(folder.glob(label+'.attempt*.raw.txt'))
        start=max([int(p.name.split('.attempt')[1].split('.')[0]) for p in prior],default=0)+1
        for attempt in range(start,start+2):
            stem=f'{label}.attempt{attempt}'
            llm.task_label=stem
            (folder/(stem+'.prompt.txt')).write_text(prompt,encoding='utf-8')
            print('DESIGN REVIEW',stem,flush=True)
            raw=run_design_review(agent,prompt)
            raw_path=folder/(stem+'.raw.txt');raw_path.write_text(raw,encoding='utf-8')
            try: value=_parse_json(raw)
            except (ValueError,json.JSONDecodeError): value=None
            if not _valid_review(value):
                write_json(folder/(stem+'.error.json'),{'error':'Invalid structured review response'})
                continue
            write_json(accepted,value)
            write_json(record_path,{'producer':'Real local CrewAI Design AI Agent / Ollama DeepSeek','status':'REVIEW_RECORDED_NOT_OWNER_ACCEPTANCE',
                'prompt_sha256':key,'raw_file':raw_path.name,'raw_sha256':digest(raw_path),'data_sha256':digest(accepted),'attempt':attempt,'contract':VERSION})
            reviews[label]=value;print('RECORDED',label,len(value['findings']),'findings',flush=True);break
        else: raise RuntimeError('Local Design review failed after two attempts: '+label)
    package['agent_review']={'scope':'Local Design Agent self-review, separate from author/static/project-owner acceptance','passes':reviews}
    write_json(output/'local_design_reviews.json',reviews)
    write_json(output/'candidate_handoff.json',package)
    if not publish:
        print(json.dumps({'status':'LOCAL_REVIEWS_RECORDED_AUTHOR_DISPOSITION_REQUIRED','output':str(output),'findings':sum(len(x['findings']) for x in reviews.values())}),flush=True)
        return
    resolution_path=output/'review_resolution.json'
    resolution=json.loads(resolution_path.read_text(encoding='utf-8')) if resolution_path.exists() else {}
    for label,r in reviews.items():
        rec=json.loads((output/'tasks'/(label+'.record.json')).read_text(encoding='utf-8'))
        for i,f in enumerate(r['findings'],1):
            key=f'{label}:{i}'
            ruling=resolution.get(key,{})
            if ruling.get('disposition') not in {'RESOLVED','REJECTED_WITH_EVIDENCE'} or not ruling.get('reason') or ruling.get('review_raw_sha256')!=rec['raw_sha256']:
                raise RuntimeError('Unresolved Design review finding: '+key)
    package['author_assessment']={'status':'STATIC_VALIDATED_AWAITING_OWNER_CONFIRMATION','review_resolution':resolution,
        'code_agent_stage':'NOT_STARTED_AWAITING_SEPARATE_AUTHORIZATION','database_activity':'NOT_RUN'}
    package['current_design_diagrams']={'class_overview':'diagrams/class_diagram.svg','complete_class_uml':'diagrams/class_diagram.puml',
        'class_panels':[f"diagrams/{c['id']}.svg" for c in package['classes']],'components':'diagrams/components.svg','use_cases':'diagrams/use_cases.svg','er':'diagrams/er.svg'}
    report=validate_v4_package(package,base)
    if report['status']!='PASS': raise RuntimeError(str(report))
    render=render_package(package,output)
    write_json(output/'validation_report.json',report)
    write_json(output/'sql_static_verification.json',report['sql_static_verification'])
    write_json(output/'authorization_gate.json',{'tasks_1_2':'DESIGN_READY_FOR_OWNER_REVIEW','owner_confirmation':'PENDING',
        'tasks_3_6_authorization':'NOT_GRANTED','code_agent_inputs_modified':False,'code_generation':'NOT_STARTED'})
    write_json(output/'completion.json',{'status':'TASKS_1_2_STATIC_COMPLETE_AWAITING_OWNER_CONFIRMATION','contract':VERSION,
        'counts':report['counts'],'rendered':render,'business_code_generation':'NOT_STARTED','database_activity':'NOT_RUN'})
    tooling={str(p.relative_to(root)).replace('\\','/'):digest(p) for p in Path(__file__).parent.glob('v4_*.py')}
    write_json(output/'design_tooling_manifest.json',tooling)
    AcceptedBaseline(root).verify()
    files=[{'path':str(p.relative_to(output)).replace('\\','/'),'sha256':digest(p)} for p in sorted(output.rglob('*')) if p.is_file() and p.name!='delivery_manifest.json']
    write_json(output/'delivery_manifest.json',{'schema_version':VERSION,'files':files})
    print(json.dumps({'status':'TASKS_1_2_READY_FOR_OWNER_REVIEW','counts':report['counts'],'files':len(files),'output':str(output)}),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--publish',action='store_true')
    args=p.parse_args()
    run(Path(__file__).resolve().parents[3],args.output,args.publish)


if __name__=='__main__': main()
