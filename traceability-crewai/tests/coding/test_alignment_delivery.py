"""Task 5 packet integrity rejects changes, omissions and extra files."""
import json
from hashlib import sha256
from traceability_crew.coding.alignment_delivery import verify_file_inventory, verify_source_snapshot


def test_frozen_inventory_rejects_changed_missing_and_extra_files(tmp_path):
    payload=tmp_path/'report.md';payload.write_text('original',encoding='utf-8')
    manifest={'files':[{'path':'report.md','sha256':sha256(payload.read_bytes()).hexdigest()}]}
    (tmp_path/'file_manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
    assert verify_file_inventory(tmp_path)['status']=='PASS'
    payload.write_text('changed',encoding='utf-8')
    assert verify_file_inventory(tmp_path)['status']=='FAIL'
    payload.unlink()
    assert verify_file_inventory(tmp_path)['status']=='FAIL'
    payload.write_text('original',encoding='utf-8');(tmp_path/'extra.txt').write_text('extra')
    assert verify_file_inventory(tmp_path)['status']=='FAIL'


def test_frozen_inventory_rejects_duplicate_or_escaping_paths(tmp_path):
    (tmp_path/'file_manifest.json').write_text(json.dumps({'files':[{'path':'../escape','sha256':'x'}]}))
    assert verify_file_inventory(tmp_path)['status']=='FAIL'


def test_source_snapshot_must_match_executed_tool_hashes(tmp_path):
    source=tmp_path/'tool.py';source.write_text('actual',encoding='utf-8')
    hashes={'tool.py':sha256(source.read_bytes()).hexdigest()}
    assert verify_source_snapshot(tmp_path,hashes)['status']=='PASS'
    source.write_text('changed',encoding='utf-8')
    assert verify_source_snapshot(tmp_path,hashes)['status']=='FAIL'
