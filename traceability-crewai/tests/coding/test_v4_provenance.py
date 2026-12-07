"""Byte-hash correction must retain evidence and reject unrelated tampering."""
from hashlib import sha256
import json
import pytest
from traceability_crew.coding.handoff_contract import HandoffError
from traceability_crew.coding.v4_provenance import repair_saved_byte_hashes


def _fixture(tmp_path):
    run=tmp_path/'run';g=run/'generation';g.mkdir(parents=True)
    candidate=b'class Example:\r\n    value=1\r\n';prompt=b'authorized\r\ninput\r\n'
    (g/'example.candidate.py').write_bytes(candidate);(g/'example.execution.prompt.txt').write_bytes(prompt)
    row={'candidate_sha256':sha256(candidate.replace(b'\r\n',b'\n')).hexdigest(),
         'execution_prompt_sha256':sha256(prompt.replace(b'\r\n',b'\n')).hexdigest()}
    body=json.dumps({'example':row}).encode();(g/'records.json').write_bytes(body)
    (g/'example.record.json').write_text(json.dumps(row))
    return run,body,candidate,prompt


def test_newline_hash_correction_preserves_raw_files_and_original_records(tmp_path):
    run,body,candidate,prompt=_fixture(tmp_path)
    result=repair_saved_byte_hashes(run)
    assert result['status']=='CORRECTED_METADATA_ONLY' and len(result['corrections'])==2
    g=run/'generation';records=json.loads((g/'records.json').read_text())
    assert records['example']['candidate_sha256']==sha256(candidate).hexdigest()
    assert records['example']['execution_prompt_sha256']==sha256(prompt).hexdigest()
    assert (g/'original_records_before_byte_hash_correction/records.json').read_bytes()==body
    assert (g/'example.candidate.py').read_bytes()==candidate
    assert (g/'example.execution.prompt.txt').read_bytes()==prompt
    assert repair_saved_byte_hashes(run)==result


def test_non_newline_tampering_cannot_be_explained_as_a_hash_correction(tmp_path):
    run,_,_,_=_fixture(tmp_path)
    (run/'generation/example.candidate.py').write_bytes(b'changed behavior\n')
    with pytest.raises(HandoffError):repair_saved_byte_hashes(run)
    assert not (run/'generation/original_records_before_byte_hash_correction').exists()
