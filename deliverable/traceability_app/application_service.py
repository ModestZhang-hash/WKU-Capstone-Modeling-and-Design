"""Class-owned Design v4 use cases; author repair of retained local candidates.

Rows stay at the storage boundary. Domain calls receive actual typed objects.
Every successful write response follows its transaction's successful exit.
"""
from __future__ import annotations
from datetime import datetime
from functools import wraps
from typing import Callable
from uuid import uuid4
from .common import DomainError, Repository, _require, _text
from .domain.artifact import Artifact
from .domain.artifact_type import ArtifactType
from .domain.artifact_factory import ArtifactFactory
from .domain.requirement_artifact import RequirementArtifact
from .domain.model_artifact import ModelArtifact
from .domain.code_artifact import CodeArtifact
from .domain.test_artifact import TestArtifact
from .domain.hardware_artifact import HardwareArtifact
from .domain.document_artifact import DocumentArtifact
from .domain.generic_artifact import GenericArtifact
from .domain.stakeholder import Stakeholder
from .domain.version import Version
from .domain.structured_timestamp import StructuredTimestamp
from .domain.trace_link_kind import TraceLinkKind
from .domain.trace_status import TraceStatus
from .domain.traceability_link import TraceabilityLink
from .domain.traceability_rule import TraceabilityRule
from .domain.trace_evidence import TraceEvidence
_SUBTYPES = {ArtifactType.REQUIREMENT_SPEC: ('artifact_requirement', 'priority', 'priority', 'setPriority', 20, RequirementArtifact), ArtifactType.ARCHITECTURE_MODEL: ('artifact_model', 'modelingTool', 'modeling_tool', 'setModelingTool', 80, ModelArtifact), ArtifactType.SOURCE_CODE: ('artifact_code', 'language', 'language', 'setLanguage', 50, CodeArtifact), ArtifactType.TEST_CASE: ('artifact_test', 'testType', 'test_type', 'setTestType', 50, TestArtifact), ArtifactType.HARDWARE_SPEC: ('artifact_hardware', 'partNumber', 'part_number', 'setPartNumber', 80, HardwareArtifact), ArtifactType.DOCUMENT: ('artifact_document', 'fileFormat', 'file_format', 'setFileFormat', 30, DocumentArtifact)}
_STAKE_FIELDS = {'name': 'setName', 'title': 'setTitle', 'role': 'setRole', 'affiliation': 'setAffiliation', 'contact_id': 'setContactId'}

def _operation(*allowed):

    def decorate(method):

        @wraps(method)
        def invoke(self, request):
            try:
                if method.__name__ != 'query_stakeholders':
                    depth = getattr(self.repo, '_depth', getattr(self.repo, 'depth', 0))
                    _require(depth == 0, 'PERSISTENCE_FAILURE', 'Application writes require a top-level transaction')
                return method(self, request)
            except DomainError as error:
                if error.code in allowed:
                    raise
                raise DomainError('PERSISTENCE_FAILURE', 'Operation could not be completed') from None
            except Exception:
                raise DomainError('PERSISTENCE_FAILURE', 'Operation could not be completed') from None
        return invoke
    return decorate

class TraceabilityApplicationService:

    def __init__(self, repo: Repository, clock: Callable[[], datetime] | None=None, id_factory: Callable[[], str] | None=None) -> None:
        self.repo, self.clock, self.id_factory = (repo, clock, id_factory)

    @_operation('INVALID_INPUT', 'MISSING_INPUT', 'INVALID_TYPE', 'INVALID_CREATOR', 'ID_CONFLICT', 'TYPE_IMMUTABLE', 'PERSISTENCE_FAILURE')
    def create_artifact(self, request: dict[str, object]) -> dict[str, object]:
        required = {'artifactId', 'name', 'versionId', 'type', 'locationUri', 'createdByStakeholderId'}
        optional = {'description', 'priority', 'modelingTool', 'language', 'testType', 'partNumber', 'fileFormat'}
        self._request(request, required | optional, required, 'MISSING_INPUT')
        category = self._enum(request['type'], ArtifactType, 'INVALID_TYPE')
        for field, limit in [('artifactId', 64), ('name', 120), ('versionId', 64), ('createdByStakeholderId', 64)]:
            _text(request[field], limit, nonempty=True)
        _text(request['locationUri'], 255)
        _text(request.get('description'), nullable=True)
        for _, field, _, _, limit, _ in _SUBTYPES.values():
            if field in request:
                _text(request[field], limit, nullable=True)
        creator = self._stakeholder(request['createdByStakeholderId'], 'INVALID_CREATOR')
        type_row = self._lookup('artifact_type', 'type_name', category.value, 'INVALID_TYPE')
        existing = self.repo.get('artifact', {'artifact_id': request['artifactId']})
        if existing is not None:
            _require(existing['artifact_type_id'] == type_row['artifact_type_id'], 'TYPE_IMMUTABLE')
            raise DomainError('ID_CONFLICT', 'Artifact identity already exists')
        _require(self.repo.get('artifact_version', {'version_id': request['versionId']}) is None, 'ID_CONFLICT')
        artifact = ArtifactFactory.create(request['artifactId'], request['name'], request['versionId'], category)
        artifact.setLocationURI(request['locationUri'])
        artifact.setDescription(request.get('description'))
        subtype = _SUBTYPES.get(category)
        if subtype:
            getattr(artifact, subtype[3])(request.get(subtype[1]))
        timestamp = self._server_time()
        initial = artifact.getVersions()[0]
        initial.completeCreation(timestamp, creator)
        artifact.validateForPersistence()
        with self.repo.transaction():
            self.repo.insert('artifact', {'artifact_id': artifact.getArtifactId(), 'Name': artifact.getName(), 'location_uri': artifact.getLocationURI(), 'description': artifact.getDescription(), 'artifact_type_id': type_row['artifact_type_id']})
            if subtype:
                row = {'artifact_id': artifact.getArtifactId(), subtype[2]: getattr(artifact, subtype[1])}
                if category is ArtifactType.HARDWARE_SPEC:
                    row['name'] = artifact.getName()
                self.repo.insert(subtype[0], row)
            ts_id = self._store_timestamp(timestamp)
            self.repo.insert('artifact_version', {'version_id': initial.getVersionId(), 'artifact_id': artifact.getArtifactId(), 'change_comment': initial.getChangeComment(), 'ts_created_at': ts_id, 'created_by_stakeholder_id': creator.stakeholderId})
        return {'artifactId': artifact.getArtifactId(), 'versionId': initial.getVersionId()}

    @_operation('INVALID_INPUT', 'INVALID_REFERENCE', 'ID_CONFLICT', 'PERSISTENCE_FAILURE')
    def create_traceability_link(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'sourceArtifactId', 'targetArtifactId', 'linkKind', 'traceStatus'}, {'sourceArtifactId', 'targetArtifactId', 'linkKind'})
        source = self._artifact(self._identity(request['sourceArtifactId']))
        target = self._artifact(self._identity(request['targetArtifactId']))
        kind = self._enum(request['linkKind'], TraceLinkKind)
        status = self._enum(request.get('traceStatus', 'PROPOSED'), TraceStatus)
        kindrow = self._lookup('trace_link_kind', 'kind_name', kind.value)
        statusrow = self._lookup('trace_status', 'status_name', status.value)
        identity = self._new_id()
        _require(self.repo.get('traceability_link', {'link_id': identity}) is None, 'ID_CONFLICT')
        link = TraceabilityLink(identity, kind, status, source, target)
        with self.repo.transaction():
            self.repo.insert('traceability_link', {'link_id': link.getLinkId(), 'source_artifact_id': source.getArtifactId(), 'target_artifact_id': target.getArtifactId(), 'link_kind_id': kindrow['link_kind_id'], 'trace_status_id': statusrow['trace_status_id']})
        return {'linkId': link.getLinkId()}

    @_operation('INVALID_INPUT', 'INVALID_REFERENCE', 'PERSISTENCE_FAILURE')
    def validate_trace_link(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'link_id', 'rule_id'}, {'link_id', 'rule_id'})
        link = self._link(self._identity(request['link_id']))
        rule_id = self._identity(request['rule_id'])
        row = self.repo.get('traceability_rule', {'rule_id': rule_id})
        _require(row is not None, 'INVALID_REFERENCE')
        kinds = frozenset((self._lookup_enum_id('trace_link_kind', 'link_kind_id', v['link_kind_id'], 'kind_name', TraceLinkKind) for v in self.repo.find('rule_allowed_link_kind_junction', {'rule_id': rule_id})))
        types = frozenset((self._lookup_enum_id('artifact_type', 'artifact_type_id', v['artifact_type_id'], 'type_name', ArtifactType) for v in self.repo.find('trace_rule_artifacttype_junction', {'rule_id': rule_id})))
        rule = TraceabilityRule(rule_id, kinds, types, link.getKind(), row.get('rule_description'))
        valid = rule.isLinkValid(link.source, link.target)
        link.setStatus(TraceStatus.VALID if valid else TraceStatus.BROKEN)
        target_status = self._lookup('trace_status', 'status_name', link.getStatus().value)
        with self.repo.transaction():
            self.repo.update('traceability_link', {'link_id': link.getLinkId()}, {'trace_status_id': target_status['trace_status_id']})
        return {'is_valid': valid}

    @_operation('INVALID_INPUT', 'INVALID_REFERENCE', 'PERSISTENCE_FAILURE')
    def associate_stakeholders(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'requirement_artifact_id', 'stakeholder_ids'}, {'requirement_artifact_id', 'stakeholder_ids'})
        identity = self._identity(request['requirement_artifact_id'])
        _require(isinstance(request['stakeholder_ids'], list))
        requested = list(dict.fromkeys((self._identity(v) for v in request['stakeholder_ids'])))
        _require(self.repo.get('artifact_requirement', {'artifact_id': identity}) is not None, 'INVALID_REFERENCE')
        self._artifact(identity)
        for sid in requested:
            self._stakeholder(sid)
        with self.repo.transaction():
            existing = {r['stakeholder_id'] for r in self.repo.find('req_stakeholder_junction', {'req_artifact_id': identity})}
            already = any((sid in existing for sid in requested))
            for sid in requested:
                if sid not in existing:
                    self.repo.insert('req_stakeholder_junction', {'req_artifact_id': identity, 'stakeholder_id': sid})
        return {'status': 'partial_success' if already else 'success', 'message': 'Existing associations retained; requested associations are present' if already else 'Stakeholder associations created', 'associated_stakeholders': requested}

    @_operation('INVALID_INPUT', 'INVALID_REFERENCE', 'PERSISTENCE_FAILURE')
    def add_trace_evidence(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'trace_link_id', 'created_by_stakeholder_id', 'rationale', 'notes'}, {'trace_link_id', 'created_by_stakeholder_id'})
        link = self._link(self._identity(request['trace_link_id']))
        creator = self._stakeholder(self._identity(request['created_by_stakeholder_id']))
        identity = self._new_id()
        _require(self.repo.get('trace_evidence', {'evidence_id': identity}) is None, 'PERSISTENCE_FAILURE')
        timestamp = self._server_time()
        evidence = TraceEvidence(identity, link, timestamp, creator, request.get('rationale'), request.get('notes'))
        with self.repo.transaction():
            ts_id = self._store_timestamp(timestamp)
            self.repo.insert('trace_evidence', {'evidence_id': evidence.getEvidenceId(), 'trace_link_id': link.getLinkId(), 'rationale': evidence.getRationale(), 'notes': evidence.getNotes(), 'ts_recorded_at': ts_id, 'created_by_stakeholder_id': creator.stakeholderId, 'modified_by_stakeholder_id': None, 'ts_modified_at': None})
        return {'evidence_id': evidence.getEvidenceId()}

    @_operation('INVALID_INPUT', 'INVALID_REFERENCE', 'ID_CONFLICT', 'PERSISTENCE_FAILURE')
    def create_artifact_version(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'artifact_id', 'created_by_stakeholder_id', 'change_comment'}, {'artifact_id', 'created_by_stakeholder_id'})
        artifact = self._artifact(self._identity(request['artifact_id']))
        creator = self._stakeholder(self._identity(request['created_by_stakeholder_id']))
        identity = self._new_id()
        _require(self.repo.get('artifact_version', {'version_id': identity}) is None, 'ID_CONFLICT')
        version = Version(identity, request.get('change_comment'))
        timestamp = self._server_time()
        version.completeCreation(timestamp, creator)
        artifact.addVersion(version)
        with self.repo.transaction():
            ts_id = self._store_timestamp(timestamp)
            self.repo.insert('artifact_version', {'version_id': version.getVersionId(), 'artifact_id': artifact.getArtifactId(), 'change_comment': version.getChangeComment(), 'ts_created_at': ts_id, 'created_by_stakeholder_id': creator.stakeholderId})
        return {'version_id': version.getVersionId(), 'change_comment': version.getChangeComment(), 'ts_created_at': ts_id, 'created_by_stakeholder_id': creator.stakeholderId}

    @_operation('INVALID_INPUT', 'INVALID_REFERENCE', 'ID_CONFLICT', 'PERSISTENCE_FAILURE')
    def create_traceability_rule(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'rule_description', 'permitted_link_kinds', 'applicable_artifact_types'}, {'permitted_link_kinds', 'applicable_artifact_types'})
        kinds = self._id_array(request['permitted_link_kinds'], 'trace_link_kind', 'link_kind_id', 'kind_name', TraceLinkKind)
        types = self._id_array(request['applicable_artifact_types'], 'artifact_type', 'artifact_type_id', 'type_name', ArtifactType)
        identity = self._new_id()
        _require(self.repo.get('traceability_rule', {'rule_id': identity}) is None, 'ID_CONFLICT')
        rule = TraceabilityRule(identity, frozenset(kinds.values()), frozenset(types.values()), None, request.get('rule_description'))
        with self.repo.transaction():
            self.repo.insert('traceability_rule', {'rule_id': rule.ruleId, 'rule_description': rule.ruleDescription})
            for kid in kinds:
                self.repo.insert('rule_allowed_link_kind_junction', {'rule_id': rule.ruleId, 'link_kind_id': kid})
            for tid in types:
                self.repo.insert('trace_rule_artifacttype_junction', {'rule_id': rule.ruleId, 'artifact_type_id': tid})
        return {'rule_id': rule.ruleId}

    @_operation('INVALID_INPUT', 'ID_CONFLICT', 'CONTACT_CONFLICT', 'PERSISTENCE_FAILURE')
    def create_stakeholder(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'stakeholder_id', *_STAKE_FIELDS}, {'stakeholder_id', 'name'})
        stakeholder = Stakeholder(request['stakeholder_id'], request['name'], request.get('title'), request.get('role'), request.get('affiliation'), request.get('contact_id'))
        _require(self.repo.get('stakeholder', {'stakeholder_id': stakeholder.stakeholderId}) is None, 'ID_CONFLICT')
        self._contact_unique(stakeholder.getContactId())
        with self.repo.transaction():
            row = self.repo.insert('stakeholder', self._stakeholder_row(stakeholder))
            result = self._stakeholder_row(self._stakeholder_object(row))
        return result

    @_operation('INVALID_INPUT', 'PERSISTENCE_FAILURE')
    def query_stakeholders(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'stakeholder_id'}, set())
        filters = {}
        if 'stakeholder_id' in request:
            filters['stakeholder_id'] = _text(request['stakeholder_id'], 64)
        records = [self._stakeholder_row(self._stakeholder_object(row)) for row in self.repo.find('stakeholder', filters)]
        records.sort(key=lambda row: row['stakeholder_id'])
        return {'stakeholders': records}

    @_operation('INVALID_INPUT', 'NOT_FOUND', 'CONTACT_CONFLICT', 'PERSISTENCE_FAILURE')
    def update_stakeholder(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'stakeholder_id', *_STAKE_FIELDS}, {'stakeholder_id'})
        identity = self._identity(request['stakeholder_id'])
        fields = set(request) & set(_STAKE_FIELDS)
        _require(bool(fields))
        stakeholder = self._stakeholder(identity, 'NOT_FOUND')
        for field in fields:
            getattr(stakeholder, _STAKE_FIELDS[field])(request[field])
        if 'contact_id' in fields:
            self._contact_unique(stakeholder.getContactId(), identity)
        values = self._stakeholder_row(stakeholder)
        with self.repo.transaction():
            row = self.repo.update('stakeholder', {'stakeholder_id': identity}, {f: values[f] for f in fields})
            _require(row['stakeholder_id'] == identity, 'PERSISTENCE_FAILURE')
            result = self._stakeholder_row(self._stakeholder_object(row))
        return result

    @_operation('INVALID_INPUT', 'NOT_FOUND', 'INVALID_REFERENCE', 'PERSISTENCE_FAILURE')
    def modify_trace_evidence(self, request: dict[str, object]) -> dict[str, object]:
        self._request(request, {'evidence_id', 'modified_by_stakeholder_id', 'rationale', 'notes'}, {'evidence_id', 'modified_by_stakeholder_id'})
        identity = self._identity(request['evidence_id'])
        fields = set(request) & {'rationale', 'notes'}
        _require(bool(fields))
        row = self.repo.get('trace_evidence', {'evidence_id': identity})
        _require(row is not None, 'NOT_FOUND')
        modifier = self._stakeholder(self._identity(request['modified_by_stakeholder_id']))
        evidence = self._evidence(row)
        timestamp = self._server_time()
        evidence.applyEdit({key: request[key] for key in fields}, modifier, timestamp)
        with self.repo.transaction():
            ts_id = self._store_timestamp(timestamp)
            values = {'rationale': evidence.getRationale(), 'notes': evidence.getNotes()}
            changes = {key: values[key] for key in fields}
            changes.update(modified_by_stakeholder_id=modifier.stakeholderId, ts_modified_at=ts_id)
            persisted = self.repo.update('trace_evidence', {'evidence_id': identity}, changes)
            _require(all((persisted[k] == row[k] for k in ['evidence_id', 'trace_link_id', 'created_by_stakeholder_id', 'ts_recorded_at'])), 'PERSISTENCE_FAILURE')
            result = {k: persisted[k] for k in ['evidence_id', 'rationale', 'notes', 'modified_by_stakeholder_id', 'ts_modified_at']}
        return result

    def _request(self, request, allowed, required, missing='INVALID_INPUT'):
        _require(isinstance(request, dict) and (not set(request) - allowed))
        _require(required <= set(request), missing)

    def _identity(self, value):
        return _text(value, 64, nonempty=True)

    def _enum(self, value, kind, code='INVALID_INPUT'):
        _require(isinstance(value, str) and value in {v.value for v in kind}, code)
        return kind(value)

    def _lookup(self, table, column, literal, code='INVALID_REFERENCE'):
        rows = self.repo.find(table, {column: literal})
        _require(len(rows) == 1, code)
        return rows[0]

    def _lookup_enum_id(self, table, key, identity, column, kind):
        _require(type(identity) is int and -2147483648 <= identity <= 2147483647)
        row = self.repo.get(table, {key: identity})
        _require(row is not None, 'INVALID_REFERENCE')
        return self._enum(row[column], kind, 'INVALID_REFERENCE')

    def _id_array(self, values, table, key, column, kind):
        _require(isinstance(values, list))
        result = {}
        for identity in values:
            result[identity] = self._lookup_enum_id(table, key, identity, column, kind)
        return result

    def _new_id(self):
        value = self.id_factory() if self.id_factory is not None else str(uuid4())
        return _text(value, 64, nonempty=True, code='PERSISTENCE_FAILURE')

    def _store_timestamp(self, ts):
        row = self.repo.insert('structured_timestamp', {'Year': ts.getYear(), 'Month': ts.getMonth(), 'Day': ts.getDay(), 'Hour': ts.getHour(), 'Minute': ts.getMinute()})
        identity = row['ts_id']
        _require(type(identity) is int, 'PERSISTENCE_FAILURE')
        return identity

    def _timestamp(self, identity):
        row = self.repo.get('structured_timestamp', {'ts_id': identity})
        _require(row is not None, 'INVALID_REFERENCE')
        return StructuredTimestamp(row['Year'], row['Month'], row['Day'], row['Hour'], row['Minute'])

    def _stakeholder_object(self, row):
        return Stakeholder(row['stakeholder_id'], row['name'], row.get('title'), row.get('role'), row.get('affiliation'), row.get('contact_id'))

    def _stakeholder(self, identity, code='INVALID_REFERENCE'):
        row = self.repo.get('stakeholder', {'stakeholder_id': identity})
        _require(row is not None, code)
        return self._stakeholder_object(row)

    def _stakeholder_row(self, s):
        return {'stakeholder_id': s.stakeholderId, 'name': s.getName(), 'title': s.getTitle(), 'role': s.getRole(), 'affiliation': s.getAffiliation(), 'contact_id': s.getContactId()}

    def _contact_unique(self, value, current=None):
        if value is not None:
            _require(not any((r['stakeholder_id'] != current for r in self.repo.find('stakeholder', {'contact_id': value}))), 'CONTACT_CONFLICT')

    def _artifact(self, identity):
        row = self.repo.get('artifact', {'artifact_id': identity})
        _require(row is not None, 'INVALID_REFERENCE')
        category = self._lookup_enum_id('artifact_type', 'artifact_type_id', row['artifact_type_id'], 'type_name', ArtifactType)
        subtype = _SUBTYPES.get(category)
        if subtype:
            metadata = self.repo.get(subtype[0], {'artifact_id': identity})
            _require(metadata is not None, 'INVALID_REFERENCE')
            artifact = subtype[5](identity, row['Name'], row['location_uri'], row.get('description'), metadata.get(subtype[2]))
        else:
            artifact = GenericArtifact(identity, row['Name'], category, row['location_uri'], row.get('description'))
        for version in self.repo.find('artifact_version', {'artifact_id': identity}):
            artifact.addVersion(Version(version['version_id'], version.get('change_comment'), self._timestamp(version['ts_created_at']), self._stakeholder(version['created_by_stakeholder_id'])))
        return artifact

    def _link(self, identity):
        row = self.repo.get('traceability_link', {'link_id': identity})
        _require(row is not None, 'INVALID_REFERENCE')
        kind = self._lookup_enum_id('trace_link_kind', 'link_kind_id', row['link_kind_id'], 'kind_name', TraceLinkKind)
        status = self._lookup_enum_id('trace_status', 'trace_status_id', row['trace_status_id'], 'status_name', TraceStatus)
        return TraceabilityLink(identity, kind, status, self._artifact(row['source_artifact_id']), self._artifact(row['target_artifact_id']))

    def _evidence(self, row):
        return TraceEvidence(row['evidence_id'], self._link(row['trace_link_id']), self._timestamp(row['ts_recorded_at']), self._stakeholder(row['created_by_stakeholder_id']), row.get('rationale'), row.get('notes'), self._stakeholder(row['modified_by_stakeholder_id']) if row.get('modified_by_stakeholder_id') is not None else None, self._timestamp(row['ts_modified_at']) if row.get('ts_modified_at') is not None else None)

    def _server_time(self):
        try:
            return StructuredTimestamp.fromClock(self.clock)
        except Exception:
            raise DomainError('PERSISTENCE_FAILURE', 'Server timestamp could not be allocated') from None
