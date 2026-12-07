from copy import deepcopy
import json
from pathlib import Path
import re
import sqlite3

import pytest

from traceability_crew.design.inputs import load_design_inputs
from traceability_crew.design.revision import APPROVED_DECISIONS, prepare_baseline, data_dictionary, success_return_position, UNSOURCED_ACCESS, canonical_format
from traceability_crew.design.v2_validation import validate_revision
from traceability_crew.design.render_v2 import render_schema_sql

ROOT = Path(__file__).resolve().parents[2]


def test_approved_revision_preserves_original_and_factory_signature():
    old = json.loads((ROOT / 'artifacts/design/20260929_r002/design_handoff.json').read_text())
    before = deepcopy(old)
    inputs = load_design_inputs(ROOT / 'submission/assignment3')
    revised, changes = prepare_baseline(old, inputs)
    assert old == before
    create = next(u for u in revised['use_cases'] if u['id'] == 'UC-create-artifact')
    assert len(create['inputs']) == 13
    assert sum(f['required'] for f in create['inputs']) == 6
    factory = next(c for c in revised['classes'] if c['id'] == 'CL-artifactfactory')
    assert len(factory['methods'][0]['parameters']) == 4
    assert changes


def test_dictionary_generated_not_null_is_not_required_user_input():
    inputs = load_design_inputs(ROOT / 'submission/assignment3')
    dictionary = data_dictionary(inputs, [], {'fields': []})
    fields = dictionary['fields']
    assert len(fields) == 60
    auto = next(f for f in fields if f['id'] == 'DATA-structured_timestamp.ts_id')
    assert auto['nullable'] is False
    assert auto['required'] is False
    assert 'insert' in auto['required_context']


def test_nullable_class_conflicts_and_enum_accessor_are_reconciled():
    inputs = load_design_inputs(ROOT / 'submission/assignment3')
    old = json.loads((ROOT / 'artifacts/design/20260929_r002/design_handoff.json').read_text())
    revised, _ = prepare_baseline(old, inputs)
    priority = next(c for c in revised['classes'] if c['id'] == 'CL-requirementartifact')
    assert not any('must not be null' in str(m['errors']) for m in priority['methods'])
    link = next(c for c in revised['classes'] if c['id'] == 'CL-traceabilitylink')
    assert next(m for m in link['methods'] if m['name'] == 'getKind')['returns'] == 'TraceLinkKind'


def _revised():
    inputs = load_design_inputs(ROOT / 'submission/assignment3')
    old = json.loads((ROOT / 'artifacts/design/20260929_r002/design_handoff.json').read_text())
    revised, changes = prepare_baseline(old, inputs)
    return revised, changes, inputs


def test_no_unsourced_authority_and_commit_precedes_success_return():
    revised, _, _ = _revised()
    for case in revised['use_cases']:
        assert not any(UNSOURCED_ACCESS.search(p) for p in case['preconditions'])
        if case['id'] in {'UC-add-trace-evidence', 'UC-manage-artifact-versions', 'UC-define-traceability-rules', 'UC-associate-stakeholders'}:
            flow = '\n'.join(case['main_flow'])
            assert flow.lower().index('commit') < success_return_position(flow), case['id']
            assert 'roll back' in flow.lower()


def test_rule_description_retains_empty_string_and_response_presence_is_explicit():
    revised, _, _ = _revised()
    case = next(c for c in revised['use_cases'] if c['id'] == 'UC-define-traceability-rules')
    assert any('including an empty string' in step for step in case['main_flow'])
    assert not any('not null or empty, else NULL' in step for step in case['main_flow'])
    assert all(f['required'] is True for case in revised['use_cases'] for f in case['outputs'])


def test_association_uses_application_transaction_and_correct_design_attribution():
    revised, changes, _ = _revised()
    case = next(c for c in revised['use_cases'] if c['id'] == 'UC-associate-stakeholders')
    assert case['source_ids'] == ['REQ-004', 'REQ-010', 'REQ-045']
    assert 'REQ-040' not in case['summary']
    assert 'never queries database tables directly' in case['main_flow'][0]
    assert any('insert each missing association once' in step for step in case['main_flow'])
    assert any('without modifying upstream models' in change['change'] for change in changes)


def test_integer_array_format_does_not_describe_string_element_lengths():
    revised, _, inputs = _revised()
    rule = next(c for c in revised['use_cases'] if c['id'] == 'UC-define-traceability-rules')
    for field in rule['inputs']:
        if field['type'] == 'array<int>':
            value = canonical_format(rule['id'], field, inputs)
            assert 'existing integer lookup ID' in value
            assert 'string element' not in value


def test_user_approved_parallel_link_candidate_keeps_identity_constraints():
    revised, changes, inputs = _revised()
    case = next(c for c in revised['use_cases'] if c['id'] == 'UC-manage-traceability-links')
    assert validate_revision('use_case', {'designs': [case]}, inputs, {'use_case': case}) == []
    assert {p['name'] for p in case['inputs']} == {'sourceArtifactId', 'targetArtifactId', 'linkKind', 'traceStatus'}
    assert case['outputs'][0]['name'] == 'linkId' and case['outputs'][0]['required'] is True
    assert any('same sourceArtifactId, targetArtifactId and linkKind' in step and 'Allow' in step for step in case['main_flow'])
    assert 'PROPOSED' in '\n'.join(case['main_flow'])
    assert any(d['basis'] == 'user-approved' and 'parallel links' in d['choice'] for d in case['decisions'])
    assert any(c['artifact'] == case['id'] and 'Permit parallel' in c['change'] for c in changes)
    assert 'parallel_links' in APPROVED_DECISIONS


def test_legacy_combination_duplicate_rejection_fails_contract():
    revised, _, inputs = _revised()
    candidate = next(c for c in revised['use_cases'] if c['id'] == 'UC-manage-traceability-links')
    response = deepcopy(candidate)
    response['errors'].append({'condition': 'duplicate traceability link attempt', 'response': 'Return HTTP 409 Conflict: Traceability link already exists.'})
    errors = validate_revision('use_case', {'designs': [response]}, inputs, {'use_case': candidate})
    assert any('must not reject an approved repeated link combination' in e for e in errors)
    response = deepcopy(candidate)
    response['main_flow'].insert(3, 'System checks if a traceability link already exists for the same sourceArtifactId, targetArtifactId and linkKind; reject the duplicate combination.')
    errors = validate_revision('use_case', {'designs': [response]}, inputs, {'use_case': candidate})
    assert any('must not reject or gate on combination uniqueness' in e for e in errors)


def test_retained_scope_discloses_partial_requirements_without_invented_api():
    revised, changes, _ = _revised()
    assert len(revised['use_cases']) == 8
    for ident in ('REQ-023', 'REQ-040'):
        obligation = next(t for t in revised['tests'] if t['requirement_id'] == ident)
        assert obligation['coverage'] == 'partial' and obligation['gap']
        assert ident in APPROVED_DECISIONS['partial_requirements']
    stakeholder = next(t for t in revised['tests'] if t['requirement_id'] == 'REQ-023')
    assert 'direct test fixture inserts' in stakeholder['setup']
    assert not stakeholder['action'].startswith('Add a stakeholder')
    assert any('disclose partial' in c['change'] for c in changes)


def test_source_sql_accepts_parallel_rows_and_rejects_duplicate_link_identity():
    _, _, inputs = _revised()
    sql = render_schema_sql(inputs['tables'], timestamp_checks=True)
    with sqlite3.connect(':memory:') as conn:
        conn.executescript(sql)
        conn.execute('INSERT INTO artifact_type(artifact_type_id,type_name) VALUES (1,?)', ('REQUIREMENT_SPEC',))
        conn.execute('INSERT INTO trace_link_kind(link_kind_id,kind_name) VALUES (1,?)', ('SATISFIES',))
        conn.execute('INSERT INTO trace_status(trace_status_id,status_name) VALUES (1,?)', ('PROPOSED',))
        conn.execute('INSERT INTO artifact(artifact_id,Name,location_uri,artifact_type_id) VALUES (?,?,?,1)', ('a', 'Artifact', 'fixture:a'))
        conn.execute('INSERT INTO artifact_requirement(artifact_id,priority) VALUES (?,NULL)', ('a',))
        statement = 'INSERT INTO traceability_link(link_id,source_artifact_id,target_artifact_id,link_kind_id,trace_status_id) VALUES (?,?,?,1,1)'
        conn.execute(statement, ('link-one', 'a', 'a'))
        conn.execute(statement, ('link-two', 'a', 'a'))
        assert conn.execute('SELECT count(*) FROM traceability_link').fetchone()[0] == 2
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(statement, ('link-one', 'a', 'a'))
        assert conn.execute('SELECT count(*) FROM traceability_link').fetchone()[0] == 2


@pytest.mark.parametrize('ident,column,length', [
    ('TB-artifact-requirement', 'priority', 20),
    ('TB-artifact-model', 'modeling_tool', 80),
    ('TB-artifact-code', 'language', 50),
    ('TB-artifact-test', 'test_type', 50),
    ('TB-artifact-hardware', 'part_number', 80),
    ('TB-artifact-document', 'file_format', 30),
])
def test_retained_subtype_table_narratives_match_optional_free_text(ident, column, length):
    revised, changes, inputs = _revised()
    table = next(t for t in revised['tables'] if t['id'] == ident)
    source = next(t for t in inputs['tables'] if t['design_input_id'] == ident)
    physical = next(c for c in source['columns'] if c['name'] == column)
    assert physical['data_type'] == f'VARCHAR({length})'
    assert physical['constraints'] == 'NULLABLE'
    invariant = '\n'.join(table['invariants'])
    transaction = '\n'.join(table['transactions'])
    assert f'{column} is nullable free-form VARCHAR({length})' in invariant
    assert 'PRIMARY KEY' in invariant and 'foreign key to artifact.artifact_id' in invariant
    assert 'NULL and a supplied empty string are distinct valid values' in invariant
    assert 'Omission or explicit NULL stores NULL' in transaction
    assert 'including an empty string' in transaction
    assert 'provided when relevant' not in str(table)
    assert 'High, Medium, Low' not in str(table)
    if ident == 'TB-artifact-hardware':
        assert 'name is non-NULL VARCHAR(120), copied' in invariant
        assert 'Copy the non-NULL base artifact Name' in transaction
    assert any(c['artifact'] == ident and 'Design-side correction' in c['change'] for c in changes)


def test_all_retained_table_operations_are_bounded_by_the_eight_use_cases():
    revised, changes, _ = _revised()
    assert len(revised['tables']) == 19
    for table in revised['tables']:
        adopted = '\n'.join(table['transactions'])
        assert not re.search(r'\b(?:delete\w*|unlink\w*|remove\w*|CRUD)\b', adopted, re.I), table['id']
        if table['id'] != 'TB-traceability-link':
            assert not re.search(r'\bupdate\w*\b', adopted, re.I), table['id']
        assert any(c['artifact'] == table['id'] and 'replace legacy generic maintenance narratives' in c['change'] for c in changes)
    link = next(t for t in revised['tables'] if t['id'] == 'TB-traceability-link')
    assert 'Validate Trace Links' in '\n'.join(link['transactions'])
    assert 'update that status on the same link' in '\n'.join(link['transactions'])
    stakeholder = next(t for t in revised['tables'] if t['id'] == 'TB-stakeholder')
    assert 'not an application workflow' in '\n'.join(stakeholder['transactions'])
    for ident in ('TB-artifact-type', 'TB-trace-link-kind', 'TB-trace-status'):
        lookup = next(t for t in revised['tables'] if t['id'] == ident)
        assert 'fixed source enumeration vocabulary' in '\n'.join(lookup['transactions'])
        assert 'Read these lookup rows' in '\n'.join(lookup['transactions'])


def test_retained_identity_narratives_match_actual_creation_contracts():
    revised, _, _ = _revised()
    version = next(t for t in revised['tables'] if t['id'] == 'TB-artifact-version')
    assert 'caller-supplied required versionId for the initial version' in version['transactions'][0]
    assert 'server-generated version_id for each subsequent version' in version['transactions'][0]
    assert 'SQL does not automatically generate this string key' in version['transactions'][0]
    assert not any(d['choice'] == 'Generate version_id automatically upon insertion' for d in version['decisions'])
    evidence = next(t for t in revised['tables'] if t['id'] == 'TB-trace-evidence')
    assert 'opaque server-generated evidence_id of at most 64 characters' in evidence['transactions'][0]
    assert not any(d['choice'] == 'evidence_id is generated as a UUID' for d in evidence['decisions'])
    timestamp = next(t for t in revised['tables'] if t['id'] == 'TB-structured-timestamp')
    assert 'SQL allocates ts_id automatically' in timestamp['transactions'][0]
