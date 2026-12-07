"""Run Task 5 offline acceptance in a fresh subprocess; preserve all evidence."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from .handoff_contract import ROOT,HandoffError
from .v4_alignment import load_alignment_inputs,digest
from .alignment_matrix import build_traceability
from .alignment_graph import validate_traceability_graph,verify_execution_receipt
from .alignment_readable import render_readable


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')


def run_alignment(output):
    output=Path(output).resolve();allowed=(ROOT/'artifacts/alignment').resolve()
    if output.parent!=allowed or output.exists():raise HandoffError('Use a new immediate-child alignment run; do not overwrite accepted Code/Design or old evidence')
    inputs=load_alignment_inputs();output.mkdir(parents=True)
    request={'task':5,'run_nonce':uuid4().hex,'bindings':inputs.bindings,'started_utc':datetime.now(timezone.utc).isoformat(),
        'scope':'Offline assertions + actual product call profiling; no model or database operations','task6_authorized':False}
    write(output/'execution_request.json',request)
    args=[sys.executable,'-m','pytest','tests/coding','tests/design/test_v3_contracts.py','tests/design/test_v4_contracts.py','tests/design/test_v4_runner.py',
        '-p','traceability_crew.coding.alignment_evidence','--alignment-evidence',str(output/'execution_evidence.json'),
        '--junitxml',str(output/'pytest_results.xml'),'-q','--basetemp',str(ROOT/'artifacts/t5run')]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTHONPATH=str(ROOT/'artifacts/code/20261019_offline_r001/application'))
    print('RUN_OFFLINE_TESTS '+output.name,flush=True)
    with (output/'pytest.log').open('wb') as log:
        result=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    receipt={'task':5,'return_code':result.returncode,'command':args,'environment':{k:env[k] for k in ['PYTHONDONTWRITEBYTECODE','PYTHONUTF8','PYTHONPATH']},
        'request_sha256':digest((output/'execution_request.json').read_bytes()),'finished_utc':datetime.now(timezone.utc).isoformat(),
        'log_sha256':digest((output/'pytest.log').read_bytes()),'evidence_sha256':digest((output/'execution_evidence.json').read_bytes()) if (output/'execution_evidence.json').exists() else None,
        'junit_sha256':digest((output/'pytest_results.xml').read_bytes()) if (output/'pytest_results.xml').exists() else None,'task6_authorized':False}
    write(output/'execution_receipt.json',receipt)
    # Re-read the immutable boundaries after execution; no concurrent source or
    # package edit can be silently legitimized by a successful test count.
    after=load_alignment_inputs()
    if after.bindings!=inputs.bindings:raise HandoffError('Input version changed during the test run')
    if result.returncode!=0:
        write(output/'acceptance.json',{'status':'FAIL','issues':[{'code':'PYTEST_FAILED','detail':result.returncode}],'task6_authorized':False})
        return {'status':'FAIL','output':str(output),'return_code':result.returncode}
    evidence=json.loads((output/'execution_evidence.json').read_text(encoding='utf-8'))
    matrix=build_traceability(inputs,evidence)
    receipt_check=verify_execution_receipt(output,inputs);graph=validate_traceability_graph(inputs,matrix)
    matrix['issues'].extend(receipt_check['issues']+graph['issues'])
    matrix['unresolved_required_findings']=len(matrix['issues']);matrix['status']='FAIL' if matrix['issues'] else 'PASS'
    write(output/'execution_receipt_verification.json',receipt_check);write(output/'graph_verification.json',graph)
    write(output/'design_code_traceability.json',matrix)
    render_readable(output,matrix)
    write(output/'input_bindings.json',inputs.bindings)
    write(output/'acceptance.json',{'status':matrix['status'],'counts':matrix['counts'],'issues':matrix['issues'],'task6_authorized':False,
        'execution_receipt_sha256':digest((output/'execution_receipt.json').read_bytes()),'matrix_sha256':digest((output/'design_code_traceability.json').read_bytes())})
    print(json.dumps({'status':matrix['status'],'counts':matrix['counts'],'issues':matrix['issues'],'output':str(output)},ensure_ascii=False),flush=True)
    return {'status':matrix['status'],'output':str(output)}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True,type=Path);args=parser.parse_args()
    result=run_alignment(args.output)
    if result['status']!='PASS':raise SystemExit(2)
if __name__=='__main__':main()
