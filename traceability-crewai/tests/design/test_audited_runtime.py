import json
from pathlib import Path

import pytest

from traceability_crew.config import LocalLLMSettings
from traceability_crew.design.v2_runner import AuditedLocalLLM


class Response:
    def __init__(self, data):
        self.data = json.dumps(data).encode()
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def read(self):
        return self.data


def test_runtime_records_final_json_and_preserves_call_numbers(tmp_path, monkeypatch):
    captured = []
    def endpoint(request, timeout):
        captured.append(json.loads(request.data))
        return Response({'response': '{"ready":true}', 'done': True, 'done_reason': 'stop'})
    monkeypatch.setattr('traceability_crew.design.v2_runner.urlopen', endpoint)
    first = AuditedLocalLLM(LocalLLMSettings(), tmp_path)
    first.task_label = 'task.attempt1'
    assert json.loads(first.call('Return JSON')) == {'ready': True}
    second = AuditedLocalLLM(LocalLLMSettings(), tmp_path)
    second.task_label = 'task.attempt1'
    second.call('Return JSON')
    assert len(list(tmp_path.glob('*.response.json'))) == 2
    assert captured[0]['raw'] is True
    assert captured[0]['prompt'].endswith('<think>\n</think>\n')
    assert captured[0]['model'] == 'deepseek-r1:8b'


def test_runtime_never_substitutes_thinking_for_a_final_answer(tmp_path, monkeypatch):
    monkeypatch.setattr('traceability_crew.design.v2_runner.urlopen', lambda *a, **k: Response({'response': '', 'thinking': '{"looks":"valid"}', 'done_reason': 'length'}))
    runtime = AuditedLocalLLM(LocalLLMSettings(), tmp_path)
    with pytest.raises(RuntimeError, match='no final answer'):
        runtime.call('Return JSON')
    saved = json.loads(next(tmp_path.glob('*.response.json')).read_text(encoding='utf-8'))
    assert saved['done_reason'] == 'length'


def test_larger_review_context_is_sent_to_native_backend(tmp_path, monkeypatch):
    captured = []
    def endpoint(request, timeout):
        captured.append(json.loads(request.data))
        return Response({'response': '{"findings":[]}', 'done': True})
    monkeypatch.setattr('traceability_crew.design.v2_runner.urlopen', endpoint)
    runtime = AuditedLocalLLM(LocalLLMSettings(), tmp_path)
    runtime.context_window = 32768
    runtime.call('Review the supplied complete contracts')
    assert captured[0]['options']['num_ctx'] == 32768


def test_review_projection_keeps_contracts_and_complete_sql():
    from traceability_crew.design.v2_runner import review_projection
    sql = 'CREATE TABLE example(id INTEGER PRIMARY KEY);\n-- last line'
    package = {
        'use_cases': [{'id': 'UC-example', 'name': 'Example', 'inputs': [{'name': 'id', 'type': 'Integer', 'required': True, 'nullable': False, 'format': 'Long source description'}], 'outputs': [], 'main_flow': ['Write data', 'Commit', 'Return result']}],
        'architecture': {'components': [{'id': 'CMP-A'}], 'interfaces': [{'id': 'IF-A'}], 'connections': [{'from': 'CMP-A', 'to': 'CMP-B'}], 'operation_contracts': ['duplicate catalog']},
        'database': {'dialect': 'SQLite', 'sql': sql},
        'data_dictionary': {'fields': [{'context': 'database', 'table': 'example', 'name': 'id', 'type': 'INT', 'required': False, 'nullable': False}, {'context': 'inputs', 'use_case_id': 'UC-example', 'name': 'id', 'storage_mapping': ['example.id']}]},
        'ui': {'screens': [{'id': 'UI-example', 'use_case_ids': ['UC-example'], 'fields': [{'name': 'id', 'required': True, 'nullable': False, 'source_field': 'id'}], 'error_feedback': ['Invalid ID']}]},
        'traceability': {'REQ-001': {'gap': 'Explicit partial gap'}},
    }
    review = review_projection(package)['package']
    assert review['database']['sql'] == sql
    assert review['use_cases'][0]['main_flow'] == package['use_cases'][0]['main_flow']
    assert review['use_cases'][0]['inputs'][0]['nullable'] is False
    assert review['data_dictionary']['physical_fields'][0]['required'] is False
    assert review['data_dictionary']['api_storage_mappings']['UC-example']['id'] == ['example.id']
    assert review['ui']['screens'][0]['error_feedback'] == ['Invalid ID']
    assert review['known_gaps'] == ['Explicit partial gap']


def test_repaired_response_revalidates_against_its_accepted_prompt(tmp_path, monkeypatch):
    """An obsolete first attempt must not force inference for a current repair."""
    from types import SimpleNamespace
    from traceability_crew.design import v2_runner
    task_dir = tmp_path / 'tasks'
    task_dir.mkdir()
    (task_dir / 'example.json').write_text('{"retained":true}', encoding='utf-8')
    (task_dir / 'example.record.json').write_text(json.dumps({'fingerprint': 'old-code', 'attempt': 3}), encoding='utf-8')
    (task_dir / 'example.attempt1.prompt.txt').write_text('Obsolete contract', encoding='utf-8')
    (task_dir / 'example.attempt3.prompt.txt').write_text('Current contract\nCorrect these validation failures: ["old failure"]\nPrevious JSON:\n{}', encoding='utf-8')
    monkeypatch.setattr(v2_runner, 'build_revision_prompt', lambda *args: 'Current contract')
    monkeypatch.setattr(v2_runner, 'validate_revision', lambda *args: [])
    def unexpected_inference(*args):
        raise AssertionError('Same accepted logical prompt should retain the recorded inference')
    monkeypatch.setattr(v2_runner, 'run_design_task', unexpected_inference)
    result = v2_runner._task('example', 'architecture', {}, {}, {}, None, SimpleNamespace(), tmp_path, {'implementation': 'new-code'})
    record = json.loads((task_dir / 'example.record.json').read_text(encoding='utf-8'))
    assert result == {'retained': True}
    assert record['generation_fingerprint'] == 'old-code'
    assert record['revalidated_fingerprint']
    assert record['attempt'] == 3
