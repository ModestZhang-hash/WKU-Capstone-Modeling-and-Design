"""Task 6 local final handoff: preserve accepted packets, rerun, review, freeze."""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import datetime,timezone
import importlib.metadata
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
from uuid import uuid4
import xml.etree.ElementTree as ET
from .coding.handoff_contract import ROOT,PINS
from .coding.v4_alignment import load_alignment_inputs,digest,validate_execution_evidence,CODE_MANIFEST_SHA
from .coding.alignment_delivery import verify_packet,verify_source_snapshot
from .coding.alignment_matrix import build_traceability
from .coding.alignment_graph import validate_traceability_graph

TASK5_SHA='342496b43c989ed5f30b5e55aeda661c7fd3c7e775ac4dcdbf2a01951cb553d7'
PREP_SHA='aafa9e55f6464fd9d552e6b30e2a724890748dc718058db970269f9c6ff71ecb'
LEDGER=ROOT/'artifacts/repair/20261027_design_v4_r001/task6'
AUTH=LEDGER/'authorization.json'
TASK5=ROOT/'artifacts/alignment/20261028_v4_task5_r001'
TARGETS=['tests/coding','tests/design/test_v3_contracts.py','tests/design/test_v4_contracts.py','tests/design/test_v4_runner.py','tests/delivery/test_final_handoff.py']


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')


def fs_path(path):
    """Use Win32 extended-length I/O without changing logical manifest paths."""
    path=Path(path).resolve();text=str(path)
    if os.name=='nt' and not text.startswith('\\\\?\\'):
        text='\\\\?\\UNC\\'+text[2:] if text.startswith('\\\\') else '\\\\?\\'+text
    return Path(text)


def copy_tree(source,target):
    shutil.copytree(fs_path(source),fs_path(target))


def copy_authority(target,source=AUTH):
    Path(target).write_bytes(Path(source).read_bytes())


def packet_inventory(folder):
    folder=fs_path(folder)
    return [{'path':p.relative_to(folder).as_posix(),'sha256':digest(p.read_bytes()),'bytes':p.stat().st_size} for p in sorted(folder.rglob('*')) if p.is_file()]


def verify_component(folder,manifest_name,pin):
    folder=fs_path(folder);issues=[];names=set()
    try:
        raw=(folder/manifest_name).read_bytes()
        if digest(raw)!=pin:raise ValueError('Independent manifest pin changed')
        for row in json.loads(raw)['files']:
            name=row['path'];path=(folder/name).resolve()
            if name==manifest_name or name in names or not path.is_relative_to(folder):raise ValueError('Unsafe/self/duplicate inventory entry: '+name)
            names.add(name)
            if not path.is_file() or digest(path.read_bytes())!=row['sha256']:raise ValueError('Changed/missing component file: '+name)
        actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
        if actual!=names|{manifest_name}:raise ValueError('Extra or missing component files')
    except (OSError,ValueError,KeyError,TypeError) as exc:issues.append(str(exc))
    return {'status':'FAIL' if issues else 'PASS','issues':issues,'files_checked':len(names),'manifest_sha256':pin}


def require_authority(auth):
    if auth.get('task')!=6 or auth.get('authorized') is not True or auth.get('accepted_task5_manifest_sha256')!=TASK5_SHA or auth.get('database_execution_authorized') is not False or auth.get('model_generation_authorized') is not False:raise ValueError('No matching Task 6 authority / unsupported execution scope')
    return True


def new_output(path,parent=None):
    path=Path(path).resolve();parent=Path(parent or ROOT/'artifacts/delivery').resolve()
    if path.parent!=parent or path.exists():raise ValueError('Use a new immediate-child local delivery directory; never overwrite')
    return path


def choose_samples(ids,seed):
    required=['UC-create-artifact','UC-create-stakeholder','UC-modify-trace-evidence']
    if not set(required)<=set(ids):raise ValueError('Required review sample missing')
    return {'required':required,'random':random.Random(seed).sample(sorted(set(ids)-set(required)),3),'seed':seed,'basis':'Three required chains plus reproducible sampling without replacement from the other nine UCs'}


def junit_matches(path,ids):
    try:
        cases=ET.parse(path).getroot().findall('.//testcase')
        actual=[c.attrib['classname'].replace('.','/')+'.py::'+c.attrib['name'] for c in cases]
        return len(actual)==len(set(actual)) and set(actual)==set(ids) and len(ids)==len(set(ids)) and not any(c.find(tag) is not None for c in cases for tag in ('failure','error','skipped'))
    except (OSError,KeyError,ET.ParseError):return False


def components():
    return {
        'design':('artifacts/design/20261027_class_alignment_v4_r001','delivery_manifest.json',PINS['delivery_manifest.json']),
        'code':('artifacts/code/20261028_class_alignment_v4_r002','file_manifest.json',CODE_MANIFEST_SHA),
        'task3':('artifacts/code_preparation/20261028_v4_task3_r002','delivery_manifest.json',PREP_SHA),
        'task5':('artifacts/alignment/20261028_v4_task5_r001','file_manifest.json',TASK5_SHA)}


def preflight():
    require_authority(read(AUTH));checks={}
    for key,(path,name,pin) in components().items():
        result=verify_component(ROOT/path,name,pin)
        if result['status']!='PASS':raise ValueError(key+': '+str(result['issues']))
        checks[key]=result
    prior=verify_packet(TASK5)
    if prior['status']!='PASS':raise ValueError('Accepted Task5 no longer verifies: '+str(prior['issues']))
    return load_alignment_inputs(),checks


def source_hashes():
    paths=[p for name in ('src','tests') for p in (ROOT/name).rglob('*.py')]+[ROOT/'pyproject.toml']
    return {p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in sorted(paths)}


def business_projection(matrix):
    result={key:deepcopy(matrix[key]) for key in ('counts','bindings','requirements','use_cases','classes','methods','tables','field_contracts')}
    # An invalid field stops setter validation early. Set iteration can change
    # which other setters ran before that error across Python hash seeds. Keep
    # exact contracts, required scenario IDs and fresh per-method proof gates;
    # compare incidental method-call membership as observations, not contracts.
    for method in result['methods']:
        method.pop('test_ids',None)
        if 'interface_implementation' in method:method['interface_implementation'].pop('test_ids',None)
    for uc in result['use_cases']:
        for collaborator in uc['collaborators']:collaborator.pop('test_ids',None)
    return result


def run_checks(output,inputs):
    run=ROOT/'artifacts/alignment'/('task6_'+output.name+'_'+uuid4().hex[:8]);run.mkdir(parents=True)
    before=source_hashes();env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTHONPATH=str(ROOT/'artifacts/code/20261019_offline_r001/application'))
    args=[sys.executable,'-m','pytest',*TARGETS,'-p','traceability_crew.coding.alignment_evidence','--alignment-evidence',str(run/'execution_evidence.json'),'--junitxml',str(run/'pytest_results.xml'),'-q','--basetemp',str(ROOT/'artifacts/t6run')]
    request={'task':6,'task6_authorized':True,'task6_authorization_sha256':digest(AUTH.read_bytes()),'bindings':inputs.bindings,'nonce':uuid4().hex,
        'source_sha256':before,'started_utc':datetime.now(timezone.utc).isoformat(),'cwd':str(ROOT),'command':args,
        'environment':{k:env[k] for k in ('PYTHONDONTWRITEBYTECODE','PYTHONUTF8','PYTHONPATH')},
        'runtime':{'python':sys.version,'pytest':importlib.metadata.version('pytest'),'crewai':importlib.metadata.version('crewai')},'database_activity':'NOT_RUN','model_calls':0}
    write(run/'request.json',request)
    with (run/'pytest.log').open('wb') as log:
        result=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    receipt={'task':6,'return_code':result.returncode,'task6_authorized':True,'finished_utc':datetime.now(timezone.utc).isoformat(),
        'hashes':{name:digest((run/name).read_bytes()) for name in ('request.json','pytest.log','execution_evidence.json','pytest_results.xml') if (run/name).exists()},
        'source_changes_during_run':sorted(k for k,v in before.items() if not (ROOT/k).is_file() or digest((ROOT/k).read_bytes())!=v)}
    write(run/'receipt.json',receipt)
    verification=verify_run(run,inputs)
    write(run/'verification.json',verification)
    if verification['status']!='PASS':raise ValueError('Fresh offline checks failed: '+str(verification['issues']))
    copy_tree(run,output/'verification')
    return verification


def verify_run(folder,inputs):
    folder=Path(folder);issues=[]
    try:
        request=read(folder/'request.json');receipt=read(folder/'receipt.json');evidence=read(folder/'execution_evidence.json')
        if request['task']!=6 or request['task6_authorized'] is not True or receipt['task6_authorized'] is not True or request['task6_authorization_sha256']!=digest(AUTH.read_bytes()) or request['bindings']!=inputs.bindings:issues.append('Fresh receipt authority/version mismatch')
        for name in ('request.json','pytest.log','execution_evidence.json','pytest_results.xml'):
            if receipt['hashes'].get(name)!=digest((folder/name).read_bytes()):issues.append('Fresh receipt file mismatch: '+name)
        if receipt['return_code']!=0 or receipt['source_changes_during_run']:issues.append('Fresh subprocess failed or source changed')
        if request['command'][1:3]!=['-m','pytest'] or request['command'][3:3+len(TARGETS)]!=TARGETS or request['cwd']!=str(ROOT) or request['environment']['PYTHONDONTWRITEBYTECODE']!='1':issues.append('Fresh execution scope/environment mismatch')
        issues+=verify_source_snapshot(ROOT,request['source_sha256'])['issues']
        execution=validate_execution_evidence(inputs,evidence);matrix=build_traceability(inputs,evidence);graph=validate_traceability_graph(inputs,matrix)
        issues+=execution['issues']+matrix['issues']+graph['issues']
        if not junit_matches(folder/'pytest_results.xml',evidence['collected_nodeids']):issues.append('Fresh JUnit inventory/pass mismatch')
        accepted=read(TASK5/'design_code_traceability.json')
        if business_projection(matrix)!=business_projection(accepted):issues.append('Fresh business contract projection differs from accepted Task5')
        return {'status':'FAIL' if issues else 'PASS','issues':issues,'tests_passed':len(execution['successful_test_ids']),'counts':matrix['counts'],
            'business_projection':'IDENTICAL_TO_ACCEPTED_TASK5','database_activity':'NOT_RUN','model_calls':0,'task6_authorized':True}
    except (OSError,ValueError,KeyError,TypeError) as exc:return {'status':'FAIL','issues':[str(exc)]}


def lineage(design):
    old=read(ROOT/'artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json')
    preserved={'requirements':{r['requirement_id'] for r in old['requirements']}=={r['requirement_id'] for r in design['requirements']},
        'use_cases':{u['id'] for u in old['use_cases']}=={u['id'] for u in design['use_cases']},
        'tables':{t['name'] for t in old['database']['tables']}=={t['name'] for t in design['database']['tables']}}
    if not all(preserved.values()):raise ValueError('Original FR/UC/table inventory changed')
    prior={c['id']:c for c in old['classes']};rows=[]
    for c in design['classes']:
        before=[m['name'] for m in prior.get(c['id'],{}).get('methods',[])]
        rows.append({'class_id':c['id'],'class':c['name'],'new_class':c['id'] not in prior,'old_method_names':before,'final_method_names':[m['name'] for m in c['methods']],
            'final_module':c['planned_module'],'note':'Old language-neutral constructor names are retained as provenance; Python __init__ is the accepted v4 normalization.'})
    return {'preserved_inventory':preserved,'original':{'requirements':len(old['requirements']),'use_cases':len(old['use_cases']),'tables':len(old['database']['tables']),'classes':len(old['classes']),'methods':sum(len(c['methods']) for c in old['classes'])},
        'final':{'classes':len(design['classes']),'methods':sum(len(c['methods']) for c in design['classes'])},'classes':rows}


def render(output,inputs,verification):
    refs={key:{'source':path,'bundle':'accepted/'+path,'manifest':name,'sha256':pin} for key,(path,name,pin) in components().items()}
    write(output/'component_index.json',refs);diff=lineage(inputs.design);write(output/'lineage_comparison.json',diff)
    samples=choose_samples([u['id'] for u in inputs.design['use_cases']],digest(AUTH.read_bytes()));write(output/'sample_selection.json',samples)
    write(output/'SUMMARY.md','\n'.join(['# Design→Code修复最终摘要（任务6）','',
        '候选状态：静态及离线检查通过，等待独立审阅和冻结；尚未宣布最终验收。','',
        '- 原始33条FR、12个用例、19张逻辑表的ID/名称集合保留。',
        '- Design由17类／57个语言中立方法条目发展为已接受v4的23个类型／99个显式Python契约方法；构造方法名称规范化不等于新增业务功能。',
        '- 新增类型：'+', '.join(r['class'] for r in diff['classes'] if r['new_class'])+'。应用服务的11个负责方法承接12个UC，领域协作按设计调用。',
        '- 每个设计类型有明确代码定义；99个方法含94个具体方法及5个接口声明。具体定义行、签名、行为与反向关系保留在接受的任务5矩阵。',
        '- 创建Artifact的MISSING_INPUT、INVALID_CREATOR按v4精确契约验证；用例字段、错误、NULL/省略及回滚有命名断言。',
        '- SQL由原Code r001脚本经Design v4明确审阅采用，Code r002字节不变；历史2026-10-20只读catalog为PASS，更早live收据的LIVE_FAIL保留。当前DB NOT_RUN。',
        f"- 本轮干净进程：{verification['tests_passed']}项指定测试通过；包含全部任务5选择范围及任务6发布工具测试。结果不可扩大为全仓库或全部运行场景通过。",
        '- UI／HTTP仍为DESIGNED/DEFERRED；完整Test Agent未实现；无真实数据库、初始化、业务DML或新模型生成。',
        '- Task4原始模型候选与作者修复来源分开保留，不宣称模型独立生成即通过。','',
        '原始instructor文件要求、后来由用户转述的类/方法对应要求、已批准v4派生设计、工程验收机制属于不同来源层次，不混称为instructor最初原话。','']))
    lines=['# 完整类与方法沿革','','以下逐类保留v3原名称和接受的v4名称；Python构造方法规范化已在v4批准。','']
    for row in diff['classes']:lines+=['## '+row['class']+('（新增类型）' if row['new_class'] else ''),'','- v3：'+', '.join('`'+name+'`' for name in row['old_method_names']) if row['old_method_names'] else '- v3：无方法条目或无此类','- v4：'+', '.join('`'+name+'`' for name in row['final_method_names']) if row['final_method_names'] else '- v4：枚举成员，无额外公开方法','- 模块：`'+row['final_module']+'`','']
    write(output/'class_method_changes.md','\n'.join(lines)+'\n')
    write(output/'README.md','\n'.join(['# Design→Code最终交接包','',
        '**候选状态：静态及离线检查通过，等待独立审阅和冻结；尚未宣布最终验收。**','',
        '[一页摘要](SUMMARY.md) · [类方法沿革](class_method_changes.md) · [独立抽查](independent_review.md) · [最终自检](task6_self_check.md) · [复现说明](REPRODUCE.md)','',
        f"Design handoff SHA-256：`{inputs.bindings['design_handoff_sha256']}`。",f"Code独立manifest SHA-256：`{inputs.bindings['code_manifest_sha256']}`。",f"接受的任务5 manifest SHA-256：`{TASK5_SHA}`。",'',
        '## 接受的独立交付版本','']+['- ['+key+'完整原样副本]('+value['bundle']+'/README.md)：独立清单`'+value['manifest']+'`，SHA-256 `'+value['sha256']+'`。' for key,value in refs.items()]+['',
        'Design/Code原清单独立保留；外层delivery_manifest.json覆盖本次完整交接包。原v3/r001及已接受v4/r002均未覆写。任务3和任务5在当时冻结的NOT_GRANTED状态保留，当前Task6有效授权见authority.json。','',
        '## 证据与运行边界','',
        'verification/保留本轮干净进程的请求、命令、环境、退出码、JUnit、执行记录及源代码哈希。reproduction_source/保留参与复核的项目源码、测试和项目配置字节；既有依赖与原始输入不随此目录完整打包。',
        '本包可独立检查文件哈希；完整语义复跑需要原项目工作区、冻结基线及已安装依赖，见复现说明。原交付物内部的绝对工作区链接保持原样；原目录结构也保留在accepted/artifacts/下。',
        'SQL字节未变，引用历史只读catalog结果；本轮未连接真实数据库。UI/HTTP为设计/延期，Test Agent未完成；本地发布不等于部署或真实数据库业务集成通过。','']))
    write(output/'REPRODUCE.md','\n'.join(['# 复核与复现','',
        '1. 项目根目录为D:/WKU_CIS/Capstone/traceability-crewai，使用现有.venv；Python、pytest、CrewAI实际版本见verification/request.json。依赖声明及源码快照见reproduction_source。',
        '2. 当前包只读全链路复核：','',
        '```powershell',"$env:PYTHONDONTWRITEBYTECODE='1'",f'.\\.venv\\Scripts\\python.exe -m traceability_crew.handoff_release --verify artifacts/delivery/{output.name}','```','',
        '3. 重新运行全部指定离线检查并创建新候选交接目录：','',
        '```powershell',"$env:PYTHONDONTWRITEBYTECODE='1'",'.\\.venv\\Scripts\\python.exe -m traceability_crew.handoff_release --prepare artifacts/delivery/YOUR_NEW_RUN','```','',
        'prepare拒绝覆盖已有目录，不执行数据库或模型。新候选仍需独立审阅和self check后才冻结；不能把新测试数直接当作用户接受。',
        '4. 单独执行最终测试命令和环境可直接沿用verification/request.json。包含tests/coding、指定3个Design测试文件及tests/delivery/test_final_handoff.py；不运行全仓库SQLite或其他未授权领域。',
        '5. 脱离原项目工作区时，独立Design/Code/Task3/Task5 manifest及外层manifest可验证副本完整性；完整语义验收不能只靠文件副本，需要恢复相同工作区和依赖。未宣称本包是独立部署包。','']))


def prepare(path):
    output=new_output(path);inputs,checks=preflight();output.mkdir(parents=True)
    copy_authority(output/'authority.json');write(output/'accepted_chain_verification.json',checks)
    print('RUN_TASK6_FRESH_OFFLINE '+output.name,flush=True);verification=run_checks(output,inputs)
    for key,(source,name,pin) in components().items():
        destination=output/'accepted'/source;copy_tree(ROOT/source,destination)
        if verify_component(destination,name,pin)['status']!='PASS':raise ValueError('Copied component failed: '+key)
    for name,value in read(output/'verification/request.json')['source_sha256'].items():
        data=(ROOT/name).read_bytes()
        if digest(data)!=value:raise ValueError('Reproduction source changed: '+name)
        path=output/'reproduction_source'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    render(output,inputs,verification)
    print(json.dumps({'status':'CANDIDATE_REVIEW_REQUIRED','output':str(output),'tests_passed':verification['tests_passed'],'samples':read(output/'sample_selection.json')},ensure_ascii=False),flush=True)


def verify_review(folder):
    review=read(Path(folder)/'independent_review.json');selection=read(Path(folder)/'sample_selection.json')
    expected=set(selection['required']+selection['random'])
    if review.get('reviewer_role')!='fresh_context_read_only' or review.get('status')!='PASS' or review.get('unresolved_important')!=0 or len(review['samples'])!=len(expected) or {r['use_case_id'] for r in review['samples']}!=expected or any(r['status']!='PASS' for r in review['samples']):raise ValueError('Independent required/random sample review not complete')
    return review


def verify_payload(folder):
    folder=Path(folder);inputs,checks=preflight();require_authority(read(folder/'authority.json'))
    if (folder/'authority.json').read_bytes()!=AUTH.read_bytes():raise ValueError('Published authority changed')
    refs=read(folder/'component_index.json')
    for key,(source,name,pin) in components().items():
        if refs[key]!={'source':source,'bundle':'accepted/'+source,'manifest':name,'sha256':pin}:raise ValueError('Published component pointer changed')
        if verify_component(folder/'accepted'/source,name,pin)['status']!='PASS':raise ValueError('Published component changed: '+key)
    result=verify_run(folder/'verification',inputs)
    if result['status']!='PASS':raise ValueError(str(result['issues']))
    if read(folder/'verification/verification.json')!=result:raise ValueError('Fresh verification report changed')
    expected=read(folder/'verification/request.json')['source_sha256']
    if verify_source_snapshot(folder/'reproduction_source',expected)['status']!='PASS':raise ValueError('Reproduction snapshot changed')
    if read(folder/'lineage_comparison.json')!=lineage(inputs.design):raise ValueError('Lineage mismatch')
    if read(folder/'sample_selection.json')!=choose_samples([u['id'] for u in inputs.design['use_cases']],digest(AUTH.read_bytes())):raise ValueError('Review selection changed')
    review=verify_review(folder)
    return {'task':6,'status':'PASS','technical_conclusion':'Design→Code correspondence verified within static and specified offline business scope',
        'owner_final_acceptance':'PENDING','task6_authorized':True,'tests_passed':result['tests_passed'],'counts':result['counts'],
        'independent_samples_verified':len(review['samples']),'accepted_components':checks,'database_activity':'NOT_RUN','ui_http':'DESIGNED/DEFERRED','test_agent':'NOT_IMPLEMENTED','model_calls':0}


def freeze(path):
    folder=Path(path).resolve()
    if folder.parent!=(ROOT/'artifacts/delivery').resolve() or (folder/'delivery_manifest.json').exists():raise ValueError('Only freeze a new local candidate')
    result=verify_payload(folder)
    for name in ('README.md','SUMMARY.md'):
        path=folder/name;text=path.read_text(encoding='utf-8')
        write(path,text.replace('候选状态：静态及离线检查通过，等待独立审阅和冻结；尚未宣布最终验收。','Design→Code对应已验收（静态结构及指定离线业务范围）；用户最终审阅确认待定。'))
    write(folder/'task6_self_check.json',result)
    write(folder/'task6_self_check.md','\n'.join(['# 任务6自检报告','', '**PASS：Design→Code对应已验收（静态及指定离线业务范围）；等待用户最终审阅确认。**','',
        f"- 本轮干净进程指定测试：{result['tests_passed']}项通过；JUnit、执行来源、矩阵重算一致。",'- 接受的Design／Code／Task3／Task5清单及所有文件复核通过，原样副本分别保留独立manifest。',
        '- 原33 FR／12 UC／19表保留；23类型／99方法（94具体＋5接口声明）及19表62列对应通过。','- 三条指定链路＋其余UC中固定种子抽样三条，独立只读审阅通过。',
        '- 差异摘要、完整类方法沿革、源码测试快照、复现命令、来源与SQL版本说明齐全。','- Task6授权为新收据；历史包的当时状态未改写。',
        '- 当前真实数据库NOT_RUN；UI/HTTP设计/延期；完整Test Agent未实现；模型请求0。','- 用户最终接受为PENDING，不自动代替用户确认。','',
        '文件清单冻结后用新进程只读重算；外部执行账本保存最终清单哈希及复核结果，避免自引用。完整细项见[JSON](task6_self_check.json)。','']))
    files=packet_inventory(folder)
    write(folder/'delivery_manifest.json',{'schema':'design_code_final.local.v1','task':6,'authority_sha256':digest(AUTH.read_bytes()),'files':files})
    return verify_final(folder)


def verify_final(path):
    folder=Path(path).resolve()
    try:
        manifest=folder/'delivery_manifest.json';pin=digest(manifest.read_bytes())
        completion=LEDGER/'completion.json'
        if completion.exists() and (ROOT/read(completion)['output']).resolve()==folder:pin=read(completion)['manifest_sha256']
        inventory=verify_component(folder,'delivery_manifest.json',pin)
        if inventory['status']!='PASS':raise ValueError(str(inventory['issues']))
        result=verify_payload(folder)
        if read(folder/'task6_self_check.json')!=result:raise ValueError('Self check recomputation differs')
        return dict(result,manifest_sha256=pin,files_checked=inventory['files_checked'])
    except (OSError,ValueError,KeyError,TypeError) as exc:return {'status':'FAIL','issues':[str(exc)]}


def main():
    parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--prepare',type=Path);group.add_argument('--freeze',type=Path);group.add_argument('--verify',type=Path);args=parser.parse_args()
    if args.prepare:prepare(args.prepare);return
    result=freeze(args.freeze) if args.freeze else verify_final(args.verify)
    print(json.dumps(result,ensure_ascii=False))
    if result['status']!='PASS':raise SystemExit(2)
if __name__=='__main__':main()
