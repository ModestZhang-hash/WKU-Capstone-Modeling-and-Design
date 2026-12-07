"""Explicit byte-hash correction for retained Windows generation evidence."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from .handoff_contract import HandoffError


def _digest(path):return sha256(path.read_bytes()).hexdigest()


def _save(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')


def repair_saved_byte_hashes(run):
    """Never rewrite source/prompt/raw responses or silently explain other edits.

    Call only after candidate collection has ended. Existing records are archived
    byte-for-byte before correcting their hash fields, with a separate ledger.
    """
    generation=Path(run)/'generation';report_path=generation/'byte_hash_corrections.json'
    if report_path.exists():
        report=json.loads(report_path.read_text(encoding='utf-8'))
        for name,expected in report['evidence_sha256'].items():
            if _digest(generation/name)!=expected:raise HandoffError('Previously corrected evidence changed')
        if _digest(generation/'records.json')!=report['corrected_records_sha256']:raise HandoffError('Corrected generation records changed')
        for name,expected in report['archived_records_sha256'].items():
            if _digest(generation/'original_records_before_byte_hash_correction'/name)!=expected:raise HandoffError('Original record archive changed')
        return report
    original=(generation/'records.json').read_bytes();records=json.loads(original)
    updated=deepcopy(records);corrections=[];evidence={};individuals={}
    for task,row in records.items():
        record=generation/(task+'.record.json')
        if record.exists():
            if json.loads(record.read_text(encoding='utf-8'))!=row:raise HandoffError('Individual and aggregate original records disagree')
            individuals[record.name]=record.read_bytes()
        changed=[]
        for field,suffix in [('candidate_sha256','.candidate.py'),('execution_prompt_sha256','.execution.prompt.txt')]:
            if row.get(field) is None:continue
            path=generation/(task+suffix);content=path.read_bytes();actual=sha256(content).hexdigest();evidence[path.name]=actual
            if row[field]==actual:continue
            normalized=sha256(content.replace(b'\r\n',b'\n')).hexdigest()
            if row[field]!=normalized:raise HandoffError('Hash discrepancy is not an LF/CRLF conversion: '+path.name)
            corrections.append({'task_id':task,'field':field,'file':path.name,'original_normalized_lf_sha256':row[field],'actual_saved_byte_sha256':actual,'reason':'Windows write_text converted LF line endings to CRLF; source bytes remain unchanged'})
            updated[task][field]=actual;changed.append(field)
        if changed:updated[task]['metadata_correction']={'ledger':'generation/byte_hash_corrections.json','fields':changed,'origin':'Explicit author metadata correction; no model/source change'}
    archive=generation/'original_records_before_byte_hash_correction'
    if archive.exists():raise HandoffError('Partial archive already exists; do not overwrite original evidence')
    archive.mkdir();(archive/'records.json').write_bytes(original)
    for name,content in individuals.items():(archive/name).write_bytes(content)
    for task,row in updated.items():_save(generation/(task+'.record.json'),row)
    _save(generation/'records.json',updated)
    for name,expected in evidence.items():
        if _digest(generation/name)!=expected:raise HandoffError('Source evidence changed during metadata correction')
    report={'status':'CORRECTED_METADATA_ONLY','corrections':corrections,'evidence_sha256':evidence,
        'archived_records_sha256':{p.name:_digest(p) for p in archive.iterdir()},'corrected_records_sha256':_digest(generation/'records.json'),
        'scope':'Original source/prompt bytes and original records retained; only saved-byte hash fields and explicit correction labels updated'}
    _save(report_path,report)
    return report
