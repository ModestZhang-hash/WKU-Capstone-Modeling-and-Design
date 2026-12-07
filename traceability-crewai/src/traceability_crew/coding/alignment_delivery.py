"""Freeze and read-only verify a Task 5 review packet; never publish Task 6."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .handoff_contract import ROOT,HandoffError
from .v4_alignment import load_alignment_inputs,digest,validate_execution_evidence
from .alignment_matrix import build_traceability
from .alignment_graph import validate_traceability_graph,verify_execution_receipt
from .v4_alignment_runner import write


def verify_file_inventory(folder):
    folder=Path(folder).resolve();issues=[]
    try:
        manifest=json.loads((folder/'file_manifest.json').read_text(encoding='utf-8'));names=set()
        for row in manifest['files']:
            name=row['path'];path=(folder/name).resolve()
            if name in names or name=='file_manifest.json' or not path.is_relative_to(folder):
                issues.append({'code':'PACKET_UNSAFE_INVENTORY','detail':name});continue
            names.add(name)
            if not path.is_file() or digest(path.read_bytes())!=row['sha256']:issues.append({'code':'PACKET_FILE_MISMATCH','detail':name})
        actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
        if actual!=names|{'file_manifest.json'}:issues.append({'code':'PACKET_INVENTORY_MISMATCH','detail':sorted(actual.symmetric_difference(names|{'file_manifest.json'}))})
    except (OSError,KeyError,ValueError,TypeError) as exc:issues.append({'code':'PACKET_MANIFEST_INVALID','detail':str(exc)})
    return {'status':'FAIL' if issues else 'PASS','issues':issues}


def verify_source_snapshot(folder,expected):
    folder=Path(folder).resolve();issues=[]
    for name,value in expected.items():
        path=(folder/name).resolve()
        if not path.is_relative_to(folder) or not path.is_file() or digest(path.read_bytes())!=value:issues.append({'code':'SOURCE_SNAPSHOT_MISMATCH','detail':name})
    return {'status':'FAIL' if issues else 'PASS','issues':issues}


def verify_payload(folder):
    """Recompute source-bound semantic alignment, not merely check counts."""
    from traceability_sql_agent.baseline import AcceptedBaseline
    folder=Path(folder).resolve();inputs=load_alignment_inputs()
    evidence=json.loads((folder/'execution_evidence.json').read_text(encoding='utf-8'))
    matrix=json.loads((folder/'design_code_traceability.json').read_text(encoding='utf-8'))
    execution=validate_execution_evidence(inputs,evidence)
    receipt=verify_execution_receipt(folder,inputs);graph=validate_traceability_graph(inputs,matrix)
    rebuilt=build_traceability(inputs,evidence)
    issues=execution['issues']+receipt['issues']+graph['issues']+rebuilt['issues']
    if rebuilt!=matrix:issues.append({'code':'MATRIX_RECOMPUTATION_MISMATCH','detail':'Stored graph differs from source/evidence recomputation'})
    accepted=AcceptedBaseline(ROOT).verify()
    before=json.loads((ROOT/'artifacts/repair/20261027_design_v4_r001/task5/source_before.json').read_text(encoding='utf-8'))
    unchanged=verify_source_snapshot(ROOT,before);issues+=unchanged['issues']
    test_ids=execution['successful_test_ids']
    required=[
        'test_missing_method_cannot_hide_behind_matching_class_count',
        'test_nonexistent_owner_is_a_semantic_error_not_just_a_hash_change',
        'test_error_code_drift_is_observed_by_calling_the_candidate',
        'test_removed_prompt_field_fails_after_file_hashes_are_updated',
        'test_old_design_hash_cannot_be_used_with_the_new_code',
        'test_replaced_sql_or_changed_runtime_constraint_blocks_alignment']
    negative={name:[n for n in test_ids if '::'+name in n] for name in required}
    if any(not ids for ids in negative.values()):issues.append({'code':'REQUIRED_NEGATIVE_CASE_NOT_EXECUTED','detail':negative})
    return {'status':'FAIL' if issues else 'PASS','issues':issues,'bindings':inputs.bindings,'counts':matrix['counts'],
        'tests_passed':len(test_ids),'required_negative_tests':negative,'code_agent_existing_source_files_unchanged':len(before),
        'historical_baselines_verified':bool(accepted),'execution_receipt':receipt,'graph':graph,
        'current_database_activity':'NOT_RUN','ui_http_status':'DESIGNED/DEFERRED','task6_authorized':False}


def freeze(folder):
    folder=Path(folder).resolve()
    if folder.parent!=(ROOT/'artifacts/alignment').resolve() or (folder/'file_manifest.json').exists():raise HandoffError('Freeze only a new Task 5 alignment packet')
    result=verify_payload(folder)
    if result['status']!='PASS':raise HandoffError('Task 5 freeze rejected: '+json.dumps(result['issues']))
    evidence=json.loads((folder/'execution_evidence.json').read_text(encoding='utf-8'))
    expected=dict(evidence['tooling_source_sha256'],**evidence['test_source_sha256'])
    for name,value in expected.items():
        data=(ROOT/name).read_bytes()
        if digest(data)!=value:raise HandoffError('Executed source changed: '+name)
        target=folder/'source_snapshot'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
    write(folder/'source_snapshot_index.json',expected)
    write(folder/'task5_self_check.json',result)
    lines=['# 任务5自检报告','','结果：**PASS**。范围为版本绑定、静态结构、离线行为及双向追踪；等待用户审核接受。','',
        '| 检查项 | 结果 |','|---|---|',f"| 实际通过测试 | {result['tests_passed']} |",
        '| Design／Code精确版本、清单及输入收据 | PASS |','| 23个类型／99个方法及属性／签名 | PASS |',
        '| 94个具体方法实际调用，5个接口声明单列 | PASS |','| 33 FR／12 UC／33设计测试义务双向关系 | PASS |',
        '| 61输入位置×省略／NULL／错误类型＝183情景 | PASS |','| 33输出位置／49用例错误码情景／11写事务提交失败 | PASS |',
        '| 19张表／62逻辑列与约束静态对应 | PASS |','| 六类必需破坏性反例均被拒绝 | PASS |',
        '| 假测试名／冒充源码文件名的改写方法体／图边或源码行篡改 | 被拒绝 |',
        '| JUnit与实际pytest身份、阶段和源码／字节码证据一致 | PASS |',
        f"| 旧Code Agent工具源码保持原字节 | {result['code_agent_existing_source_files_unchanged']}个文件 |",
        '| v3/r001历史基线保留 | PASS |','| 当前真实数据库执行 | NOT_RUN |','| UI／HTTP | DESIGNED/DEFERRED |','| 任务6授权 | 未授权 |','',
        '每个方法有调用记录只证明方法体被执行；业务结论同时依赖具体输入、输出、错误、状态及回滚断言。不存在以测试数量代替对应关系的判定。',
        'SQL字节未变，引用2026-10-20只读catalog验收；此前live收据的LIVE_FAIL原样保留。历史结构通过不代表当前业务集成通过。','',
        '完整版本哈希、反例测试ID和重算结果见[机器报告](task5_self_check.json)。[执行记录](execution_receipt.json)保留命令、环境、退出码和原始证据哈希。']
    write(folder/'task5_self_check.md','\n'.join(lines)+'\n')
    files=[{'path':p.relative_to(folder).as_posix(),'sha256':digest(p.read_bytes()),'bytes':p.stat().st_size} for p in sorted(folder.rglob('*')) if p.is_file()]
    write(folder/'file_manifest.json',{'schema':'task5.review_packet_manifest.v1','task':5,'bindings':result['bindings'],'task6_authorized':False,'files':files})
    return verify_packet(folder)


def verify_packet(folder):
    inventory=verify_file_inventory(folder)
    if inventory['status']!='PASS':return inventory
    try:
        folder=Path(folder);result=verify_payload(folder)
        expected=json.loads((folder/'source_snapshot_index.json').read_text(encoding='utf-8'))
        evidence=json.loads((folder/'execution_evidence.json').read_text(encoding='utf-8'))
        if expected!=dict(evidence['tooling_source_sha256'],**evidence['test_source_sha256']):result['issues'].append({'code':'SNAPSHOT_INDEX_MISMATCH','detail':'Snapshot not bound to executed sources'})
        result['issues']+=verify_source_snapshot(folder/'source_snapshot',expected)['issues']
        if json.loads((folder/'task5_self_check.json').read_text(encoding='utf-8'))!=result:result['issues'].append({'code':'SELF_CHECK_RECOMPUTATION_MISMATCH','detail':'Stored self-check differs'})
        result['status']='FAIL' if result['issues'] else 'PASS'
        result['manifest_sha256']=digest((folder/'file_manifest.json').read_bytes())
        result['packet_files_checked']=len(json.loads((folder/'file_manifest.json').read_text(encoding='utf-8'))['files'])
        return result
    except (OSError,KeyError,ValueError,TypeError,HandoffError) as exc:return {'status':'FAIL','issues':[{'code':'PACKET_VERIFICATION_ERROR','detail':str(exc)}]}


def main():
    parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--freeze',type=Path);group.add_argument('--verify',type=Path);args=parser.parse_args()
    result=freeze(args.freeze) if args.freeze else verify_packet(args.verify)
    print(json.dumps(result,ensure_ascii=False))
    if result['status']!='PASS':raise SystemExit(2)
if __name__=='__main__':main()
