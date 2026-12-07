"""Independent behavioral acceptance of the actual generated application.

Run only after putting a selected generated run's ``application`` directory on
PYTHONPATH. These checks use a dictionary repository and callable clock/IDs;
they neither import a database driver nor execute SQL (including SQLite).
Passing proves the tested application behavior against business doubles, not
SQL Server execution, locking, DDL validity or full production readiness.
"""

from datetime import datetime
import importlib

import pytest

from .fakes import (
    ARTIFACT_TYPES, LINK_KINDS, STATUSES, MemoryRepository, SequenceClock,
    SequenceIds,
)


FR_TESTS = {
    "REQ-001": ["test_all_artifact_types_and_subtypes", "test_artifact_type_is_immutable"],
    "REQ-002": ["test_link_status_vocabulary", "test_validation_checks_kind_and_both_endpoints"],
    "REQ-003": ["test_evidence_creation_preserves_text_and_records_creator_timestamp"],
    "REQ-004": ["test_multiple_requirement_associations_are_idempotent"],
    "REQ-005": ["test_parallel_links_and_self_reference_preserve_distinct_columns"],
    "REQ-006": ["test_validation_checks_kind_and_both_endpoints"],
    "REQ-007": ["test_validation_checks_kind_and_both_endpoints", "test_validation_uses_request_scoped_rule_once"],
    "REQ-008": ["test_artifact_base_fields_and_input_limits", "test_artifact_creation_rollback", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-009": ["test_version_creation_uses_generated_identity_and_optional_comment", "test_generated_key_collisions_never_create_partial_records", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-010": ["test_multiple_requirement_associations_are_idempotent"],
    "REQ-011": ["test_parallel_links_and_self_reference_preserve_distinct_columns", "test_link_generated_collision_rejected"],
    "REQ-012": ["test_link_kind_vocabulary"],
    "REQ-013": ["test_link_status_vocabulary", "test_validation_checks_kind_and_both_endpoints"],
    "REQ-014": ["test_evidence_creation_preserves_text_and_records_creator_timestamp", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-015": ["test_validation_checks_kind_and_both_endpoints"],
    "REQ-016": ["test_subtype_metadata_is_optional_free_text_with_source_limits"],
    "REQ-017": ["test_subtype_metadata_is_optional_free_text_with_source_limits"],
    "REQ-018": ["test_subtype_metadata_is_optional_free_text_with_source_limits"],
    "REQ-019": ["test_subtype_metadata_is_optional_free_text_with_source_limits"],
    "REQ-020": ["test_all_artifact_types_and_subtypes", "test_subtype_metadata_is_optional_free_text_with_source_limits"],
    "REQ-021": ["test_subtype_metadata_is_optional_free_text_with_source_limits"],
    "REQ-023": ["test_stakeholder_create_query_update", "test_stakeholder_contact_uniqueness_and_null_semantics", "test_stakeholder_source_lengths", "test_stakeholder_update_preserves_all_existing_references"],
    "REQ-024": ["test_server_timestamp_gregorian_boundaries", "test_timestamp_rejects_invalid_gregorian_components", "test_evidence_creation_preserves_text_and_records_creator_timestamp"],
    "REQ-036": ["test_evidence_creation_preserves_text_and_records_creator_timestamp", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-037": ["test_evidence_creation_preserves_text_and_records_creator_timestamp", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-038": ["test_evidence_creation_preserves_text_and_records_creator_timestamp", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-039": ["test_evidence_creation_preserves_text_and_records_creator_timestamp"],
    "REQ-040": ["test_evidence_latest_modification_preserves_immutable_creation", "test_evidence_modify_failure_rolls_back_timestamp_and_attribution"],
    "REQ-041": ["test_rule_creation_uses_integer_lookup_ids_and_unique_identity", "test_generated_key_collisions_never_create_partial_records"],
    "REQ-042": ["test_rule_creation_uses_integer_lookup_ids_and_unique_identity", "test_free_form_fields_have_no_invented_short_limit"],
    "REQ-043": ["test_validation_checks_kind_and_both_endpoints"],
    "REQ-044": ["test_validation_checks_kind_and_both_endpoints"],
    "REQ-045": ["test_multiple_requirement_associations_are_idempotent", "test_association_batch_is_atomic"],
}

UC_TESTS = {
    "UC-create-artifact": ["test_all_artifact_types_and_subtypes", "test_artifact_creation_rollback"],
    "UC-categorize-artifact": ["test_all_artifact_types_and_subtypes", "test_artifact_type_is_immutable"],
    "UC-manage-traceability-links": ["test_parallel_links_and_self_reference_preserve_distinct_columns"],
    "UC-validate-trace-links": ["test_validation_checks_kind_and_both_endpoints"],
    "UC-associate-stakeholders": ["test_multiple_requirement_associations_are_idempotent", "test_association_batch_is_atomic"],
    "UC-add-trace-evidence": ["test_evidence_creation_preserves_text_and_records_creator_timestamp"],
    "UC-manage-artifact-versions": ["test_version_creation_uses_generated_identity_and_optional_comment"],
    "UC-define-traceability-rules": ["test_rule_creation_uses_integer_lookup_ids_and_unique_identity"],
    "UC-create-stakeholder": ["test_stakeholder_create_query_update"],
    "UC-query-stakeholders": ["test_stakeholder_create_query_update"],
    "UC-update-stakeholder": ["test_stakeholder_create_query_update"],
    "UC-modify-trace-evidence": ["test_evidence_latest_modification_preserves_immutable_creation"],
}


@pytest.fixture
def system():
    package = importlib.import_module("traceability_app")
    common = importlib.import_module("traceability_app.common")
    repo = MemoryRepository()
    repo.seed_lookups()
    repo.seed_stakeholder("owner")
    repo.seed_stakeholder("editor")
    clock = SequenceClock(datetime(2026, 10, 19, 13, 42),
                          datetime(2026, 10, 20, 14, 43),
                          datetime(2026, 10, 21, 15, 44),
                          datetime(2026, 10, 22, 16, 45))
    app = package.Application(repo, clock=clock, id_factory=SequenceIds())
    return app, repo, common.DomainError


def request(identity="A", kind="REQUIREMENT_SPEC", **extras):
    return {"artifactId": identity, "name": "An artifact", "versionId": f"v:{identity}",
            "type": kind, "locationUri": "free form / URI", "createdByStakeholderId": "owner", **extras}


def create(app, identity="A", kind="REQUIREMENT_SPEC", **extras):
    return app.create_artifact(request(identity, kind, **extras))


def link(app, source="A", target="B", **extras):
    return app.create_traceability_link({"sourceArtifactId": source, "targetArtifactId": target,
                                       "linkKind": "SATISFIES", **extras})["linkId"]


def endpoints(app):
    create(app, "A", "REQUIREMENT_SPEC")
    create(app, "B", "SOURCE_CODE")


def row(repo, table, **keys):
    found = repo.get(table, keys)
    assert found is not None, f"expected persisted {table}: {keys}"
    return found


def rejected_without_changes(system, invoke):
    _, repo, error = system
    before = repo.snapshot()
    with pytest.raises(error):
        invoke()
    assert repo.snapshot() == before


@pytest.mark.parametrize("kind", ARTIFACT_TYPES)
def test_all_artifact_types_and_subtypes(system, kind):
    app, repo, _ = system
    result = create(app, "artifact with spaces/字", kind)
    assert result == {"artifactId": "artifact with spaces/字", "versionId": "v:artifact with spaces/字"}
    base = row(repo, "artifact", artifact_id=result["artifactId"])
    assert base["artifact_type_id"] == 11 * (ARTIFACT_TYPES.index(kind) + 1)
    subtype = {"REQUIREMENT_SPEC": "artifact_requirement", "ARCHITECTURE_MODEL": "artifact_model",
               "SOURCE_CODE": "artifact_code", "TEST_CASE": "artifact_test",
               "HARDWARE_SPEC": "artifact_hardware", "DOCUMENT": "artifact_document"}.get(kind)
    for name in ("artifact_requirement", "artifact_model", "artifact_code", "artifact_test",
                 "artifact_hardware", "artifact_document"):
        assert len(repo.rows[name]) == (1 if name == subtype else 0)
    if kind == "HARDWARE_SPEC":
        assert repo.rows[subtype][0]["name"] == base["Name"] == "An artifact"
    initial = row(repo, "artifact_version", version_id=result["versionId"])
    assert initial["artifact_id"] == result["artifactId"]
    assert initial["created_by_stakeholder_id"] == "owner"
    assert initial["change_comment"] is None


def test_artifact_base_fields_and_input_limits(system):
    app, repo, _ = system
    exact = request("x" * 64, name="n" * 120, versionId="v" * 64,
                    locationUri="u" * 255, description="" )
    assert app.create_artifact(exact)["artifactId"] == "x" * 64
    base = row(repo, "artifact", artifact_id="x" * 64)
    assert (base["Name"], base["location_uri"], base["description"]) == ("n" * 120, "u" * 255, "")
    for field in ("artifactId", "name", "versionId", "type", "locationUri", "createdByStakeholderId"):
        for missing in (True, False):
            invalid = request("new")
            invalid.pop(field) if missing else invalid.update({field: None})
            rejected_without_changes(system, lambda invalid=invalid: app.create_artifact(invalid))
    for field, limit in (("artifactId", 64), ("name", 120), ("versionId", 64), ("locationUri", 255)):
        invalid = request("new", **{field: "z" * (limit + 1)})
        rejected_without_changes(system, lambda invalid=invalid: app.create_artifact(invalid))
    for extras in ({"type": "requirement_spec"}, {"createdByStakeholderId": "missing"},
                   {"name": 123}, {"unexpected": "no"}):
        rejected_without_changes(system, lambda extras=extras: app.create_artifact(request("new", **extras)))


def test_artifact_type_is_immutable(system):
    app, _, _ = system
    create(app, "A", "REQUIREMENT_SPEC")
    rejected_without_changes(system, lambda: create(app, "A", "SOURCE_CODE"))
    rejected_without_changes(system, lambda: create(app, "B", versionId="v:A"))


@pytest.mark.parametrize("kind,field,table,column,maximum", [
    ("REQUIREMENT_SPEC", "priority", "artifact_requirement", "priority", 20),
    ("ARCHITECTURE_MODEL", "modelingTool", "artifact_model", "modeling_tool", 80),
    ("SOURCE_CODE", "language", "artifact_code", "language", 50),
    ("TEST_CASE", "testType", "artifact_test", "test_type", 50),
    ("HARDWARE_SPEC", "partNumber", "artifact_hardware", "part_number", 80),
    ("DOCUMENT", "fileFormat", "artifact_document", "file_format", 30),
])
def test_subtype_metadata_is_optional_free_text_with_source_limits(system, kind, field, table, column, maximum):
    app, repo, _ = system
    for index, value in enumerate((None, "", "arbitrary/字", "z" * maximum)):
        identity = f"typed{index}"
        create(app, identity, kind, **{field: value})
        assert row(repo, table, artifact_id=identity)[column] == value
    create(app, "omitted", kind)
    assert row(repo, table, artifact_id="omitted")[column] is None
    rejected_without_changes(system, lambda: create(app, "too-long", kind, **{field: "z" * (maximum + 1)}))


@pytest.mark.parametrize("table", ["artifact_requirement", "structured_timestamp", "artifact_version"])
def test_artifact_creation_rollback(system, table):
    app, repo, _ = system
    repo.fail_on("insert", table)
    rejected_without_changes(system, lambda: create(app))
    assert any(event[0] == "rollback" for event in repo.events)


def test_version_creation_uses_generated_identity_and_optional_comment(system):
    app, repo, _ = system
    create(app)
    for payload, expected in (({}, None), ({"change_comment": None}, None), ({"change_comment": ""}, ""),
                              ({"change_comment": "changed / 字"}, "changed / 字")):
        result = app.create_artifact_version({"artifact_id": "A", "created_by_stakeholder_id": "editor", **payload})
        assert set(result) == {"version_id", "change_comment", "ts_created_at", "created_by_stakeholder_id"}
        assert result["version_id"] != "v:A"
        version = row(repo, "artifact_version", version_id=result["version_id"])
        assert version["change_comment"] == result["change_comment"] == expected
        assert version["created_by_stakeholder_id"] == "editor"
        row(repo, "structured_timestamp", ts_id=version["ts_created_at"])
    assert len({v["version_id"] for v in repo.rows["artifact_version"]}) == 5
    for payload in ({"artifact_id": "missing", "created_by_stakeholder_id": "owner"},
                    {"artifact_id": "A", "created_by_stakeholder_id": "missing"},
                    {"artifact_id": "A", "created_by_stakeholder_id": "owner", "version_id": "caller-id"}):
        rejected_without_changes(system, lambda payload=payload: app.create_artifact_version(payload))
    repo.fail_on("insert", "artifact_version")
    rejected_without_changes(system, lambda: app.create_artifact_version({"artifact_id": "A", "created_by_stakeholder_id": "owner"}))


def test_parallel_links_and_self_reference_preserve_distinct_columns(system):
    app, repo, _ = system
    endpoints(app)
    first, second, self_id = link(app), link(app), link(app, "A", "A")
    assert len({first, second, self_id}) == 3
    assert all(isinstance(i, str) and len(i) <= 64 for i in (first, second, self_id))
    for identity, target in ((first, "B"), (second, "B"), (self_id, "A")):
        saved = row(repo, "traceability_link", link_id=identity)
        assert (saved["source_artifact_id"], saved["target_artifact_id"]) == ("A", target)
        assert saved["link_kind_id"] == 13
        assert saved["trace_status_id"] == 17
    rejected_without_changes(system, lambda: link(app, target="missing"))
    rejected_without_changes(system, lambda: link(app, linkId="caller-key"))


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_link_kind_vocabulary(system, kind):
    app, repo, _ = system
    endpoints(app)
    identity = link(app, linkKind=kind)
    assert row(repo, "traceability_link", link_id=identity)["link_kind_id"] == 13 * (LINK_KINDS.index(kind) + 1)
    rejected_without_changes(system, lambda: link(app, linkKind=kind.lower()))


@pytest.mark.parametrize("status", STATUSES)
def test_link_status_vocabulary(system, status):
    app, repo, _ = system
    endpoints(app)
    identity = link(app, traceStatus=status)
    assert row(repo, "traceability_link", link_id=identity)["trace_status_id"] == 17 * (STATUSES.index(status) + 1)
    rejected_without_changes(system, lambda: link(app, traceStatus=None))
    rejected_without_changes(system, lambda: link(app, traceStatus="unknown"))


def test_link_generated_collision_rejected(system):
    app, repo, error = system
    endpoints(app)
    identity = link(app)
    alternate = type(app)(repo, id_factory=lambda: identity)
    before = repo.snapshot()
    with pytest.raises(error):
        link(alternate)
    assert repo.snapshot() == before


def test_rule_creation_uses_integer_lookup_ids_and_unique_identity(system):
    app, repo, _ = system
    payload = {"rule_description": "human readable / 字", "permitted_link_kinds": [13, 26],
               "applicable_artifact_types": [11, 33]}
    result = app.create_traceability_rule(payload)
    identity = result["rule_id"]
    assert row(repo, "traceability_rule", rule_id=identity)["rule_description"] == payload["rule_description"]
    assert {r["link_kind_id"] for r in repo.find("rule_allowed_link_kind_junction", {"rule_id": identity})} == {13, 26}
    assert {r["artifact_type_id"] for r in repo.find("trace_rule_artifacttype_junction", {"rule_id": identity})} == {11, 33}
    for value in (None, ""):
        other = app.create_traceability_rule({**payload, "rule_description": value})["rule_id"]
        assert other != identity
        assert row(repo, "traceability_rule", rule_id=other)["rule_description"] == value
    for changes in ({"permitted_link_kinds": ["SATISFIES"]}, {"applicable_artifact_types": ["REQUIREMENT_SPEC"]},
                    {"permitted_link_kinds": [True]}, {"permitted_link_kinds": [999]},
                    {"applicable_artifact_types": [999]}, {"permitted_link_kinds": None}):
        rejected_without_changes(system, lambda changes=changes: app.create_traceability_rule({**payload, **changes}))
    repo.fail_on("insert", "trace_rule_artifacttype_junction", occurrence=2)
    rejected_without_changes(system, lambda: app.create_traceability_rule(payload))


def test_empty_rule_and_association_arrays_do_not_invent_minimums(system):
    app, repo, _ = system
    create(app)
    identity = app.create_traceability_rule({"permitted_link_kinds": [], "applicable_artifact_types": []})["rule_id"]
    assert row(repo, "traceability_rule", rule_id=identity)["rule_description"] is None
    assert repo.find("rule_allowed_link_kind_junction", {"rule_id": identity}) == []
    assert repo.find("trace_rule_artifacttype_junction", {"rule_id": identity}) == []
    assert app.associate_stakeholders({"requirement_artifact_id": "A", "stakeholder_ids": []})["status"] == "success"
    assert repo.rows["req_stakeholder_junction"] == []


def test_validation_checks_kind_and_both_endpoints(system):
    app, repo, _ = system
    endpoints(app)
    identity = link(app)
    for kinds, types, expected in (([13], [11, 33], True), ([26], [11, 33], False),
                                    ([13], [11], False), ([13], [33], False),
                                    ([13], [11, 33], True)):
        rule_id = app.create_traceability_rule({"permitted_link_kinds": kinds,
                                                "applicable_artifact_types": types})["rule_id"]
        result = app.validate_trace_link({"link_id": identity, "rule_id": rule_id})
        assert result == {"is_valid": expected}
        assert type(result["is_valid"]) is bool
        assert row(repo, "traceability_link", link_id=identity)["trace_status_id"] == (34 if expected else 51)
        assert len(repo.rows["traceability_link"]) == 1
    rejected_without_changes(system, lambda: app.validate_trace_link({"link_id": "missing", "rule_id": rule_id}))
    rejected_without_changes(system, lambda: app.validate_trace_link({"link_id": identity, "rule_id": "missing"}))
    repo.fail_on("update", "traceability_link")
    rejected_without_changes(system, lambda: app.validate_trace_link({"link_id": identity, "rule_id": rule_id}))


def test_validation_uses_request_scoped_rule_once(system, monkeypatch):
    app, _, _ = system
    endpoints(app)
    identity = link(app)
    rule_id = app.create_traceability_rule({"permitted_link_kinds": [13],
                                           "applicable_artifact_types": [11, 33]})["rule_id"]
    policy = importlib.import_module("traceability_app.rule_policy")
    original = policy.TraceabilityRule.isLinkValid
    calls = []

    def observed(rule, source, target):
        calls.append((rule.candidateKind, source["artifact_type_id"], target["artifact_type_id"]))
        return original(rule, source, target)

    monkeypatch.setattr(policy.TraceabilityRule, "isLinkValid", observed)
    assert app.validate_trace_link({"link_id": identity, "rule_id": rule_id}) == {"is_valid": True}
    assert calls == [("SATISFIES", 11, 33)]


def test_multiple_requirement_associations_are_idempotent(system):
    app, repo, _ = system
    create(app)
    payload = {"requirement_artifact_id": "A", "stakeholder_ids": ["owner", "editor"]}
    first = app.associate_stakeholders(payload)
    assert first["status"] == "success"
    assert set(first["associated_stakeholders"]) == {"owner", "editor"}
    second = app.associate_stakeholders(payload)
    assert second["status"] == "partial_success"
    assert len(repo.rows["req_stakeholder_junction"]) == 2
    assert {r["stakeholder_id"] for r in repo.rows["req_stakeholder_junction"]} == {"owner", "editor"}
    repo.seed_stakeholder("third")
    mixed = app.associate_stakeholders({**payload, "stakeholder_ids": ["owner", "third", "third"]})
    assert mixed["status"] == "partial_success"
    assert len(repo.rows["req_stakeholder_junction"]) == 3
    create(app, "not-requirement", "SOURCE_CODE")
    rejected_without_changes(system, lambda: app.associate_stakeholders({**payload, "requirement_artifact_id": "not-requirement"}))
    rejected_without_changes(system, lambda: app.associate_stakeholders({**payload, "stakeholder_ids": ["owner", "missing"]}))


def test_association_batch_is_atomic(system):
    app, repo, _ = system
    create(app)
    repo.fail_on("insert", "req_stakeholder_junction", occurrence=2)
    rejected_without_changes(system, lambda: app.associate_stakeholders({"requirement_artifact_id": "A", "stakeholder_ids": ["owner", "editor"]}))
    assert repo.rows["req_stakeholder_junction"] == []


def test_evidence_creation_preserves_text_and_records_creator_timestamp(system):
    app, repo, _ = system
    endpoints(app)
    identity = link(app)
    for extras, rationale, notes in (({}, None, None), ({"rationale": "", "notes": "freeform / 字"}, "", "freeform / 字"),
                                     ({"rationale": None, "notes": None}, None, None)):
        result = app.add_trace_evidence({"trace_link_id": identity, "created_by_stakeholder_id": "owner", **extras})
        evidence = row(repo, "trace_evidence", evidence_id=result["evidence_id"])
        assert evidence["trace_link_id"] == identity
        assert (evidence["rationale"], evidence["notes"]) == (rationale, notes)
        assert evidence["created_by_stakeholder_id"] == "owner"
        assert evidence["modified_by_stakeholder_id"] is None
        assert evidence["ts_modified_at"] is None
        timestamp = row(repo, "structured_timestamp", ts_id=evidence["ts_recorded_at"])
        assert all(isinstance(timestamp[key], int) for key in ("Year", "Month", "Day", "Hour", "Minute"))
        datetime(*(timestamp[key] for key in ("Year", "Month", "Day", "Hour", "Minute")))
    for changes in ({"trace_link_id": "missing"}, {"created_by_stakeholder_id": "missing"},
                    {"created_by_stakeholder_id": None}, {"rationale": 123}):
        rejected_without_changes(system, lambda changes=changes: app.add_trace_evidence({"trace_link_id": identity, "created_by_stakeholder_id": "owner", **changes}))
    repo.fail_on("insert", "trace_evidence")
    rejected_without_changes(system, lambda: app.add_trace_evidence({"trace_link_id": identity, "created_by_stakeholder_id": "owner"}))


def evidence_fixture(system):
    app, repo, _ = system
    endpoints(app)
    identity = link(app)
    evidence_id = app.add_trace_evidence({"trace_link_id": identity, "created_by_stakeholder_id": "owner", "rationale": "original", "notes": "retained"})["evidence_id"]
    return evidence_id, row(repo, "trace_evidence", evidence_id=evidence_id)


def test_free_form_fields_have_no_invented_short_limit(system):
    app, repo, _ = system
    # The observed model draft invented a 21,845-character TEXT cap. Exercise
    # materially larger content so the accepted unlimited-text policy is tested.
    text = ("Long freeform / 字\n" * 6000)[:100000]
    assert len(text) == 100000
    create(app, "A", description=text)
    create(app, "B", "SOURCE_CODE")
    assert row(repo, "artifact", artifact_id="A")["description"] == text
    version = app.create_artifact_version({"artifact_id": "A", "created_by_stakeholder_id": "owner", "change_comment": text})
    assert version["change_comment"] == text
    evidence_id = app.add_trace_evidence({"trace_link_id": link(app), "created_by_stakeholder_id": "owner", "rationale": text, "notes": text})["evidence_id"]
    saved = row(repo, "trace_evidence", evidence_id=evidence_id)
    assert saved["rationale"] == saved["notes"] == text
    edited = app.modify_trace_evidence({"evidence_id": evidence_id, "modified_by_stakeholder_id": "editor", "notes": text + "edited"})
    assert edited["notes"] == text + "edited"
    rule_id = app.create_traceability_rule({"rule_description": text, "permitted_link_kinds": [13], "applicable_artifact_types": [11, 33]})["rule_id"]
    assert row(repo, "traceability_rule", rule_id=rule_id)["rule_description"] == text


def test_evidence_latest_modification_preserves_immutable_creation(system):
    app, repo, _ = system
    identity, original = evidence_fixture(system)
    first = app.modify_trace_evidence({"evidence_id": identity, "modified_by_stakeholder_id": "editor", "rationale": None})
    assert first["rationale"] is None
    assert first["notes"] == "retained"
    saved = row(repo, "trace_evidence", evidence_id=identity)
    assert saved["modified_by_stakeholder_id"] == first["modified_by_stakeholder_id"] == "editor"
    assert saved["ts_modified_at"] == first["ts_modified_at"]
    second = app.modify_trace_evidence({"evidence_id": identity, "modified_by_stakeholder_id": "owner", "notes": "retained"})
    assert second["ts_modified_at"] != first["ts_modified_at"]
    assert second["modified_by_stakeholder_id"] == "owner"
    latest = row(repo, "trace_evidence", evidence_id=identity)
    for key in ("evidence_id", "trace_link_id", "created_by_stakeholder_id", "ts_recorded_at"):
        assert latest[key] == original[key]
    for forbidden in ("trace_link_id", "created_by_stakeholder_id", "ts_recorded_at", "ts_modified_at"):
        rejected_without_changes(system, lambda forbidden=forbidden: app.modify_trace_evidence({"evidence_id": identity, "modified_by_stakeholder_id": "editor", "notes": "", forbidden: "invalid"}))
    for changes in ({}, {"notes": 1}, {"notes": "", "modified_by_stakeholder_id": None},
                    {"notes": "", "modified_by_stakeholder_id": "missing"}):
        rejected_without_changes(system, lambda changes=changes: app.modify_trace_evidence({"evidence_id": identity, "modified_by_stakeholder_id": "editor", **changes}))


def test_evidence_modify_failure_rolls_back_timestamp_and_attribution(system):
    app, repo, _ = system
    identity, _ = evidence_fixture(system)
    for operation, table in (("insert", "structured_timestamp"), ("update", "trace_evidence")):
        repo.fail_on(operation, table)
        rejected_without_changes(system, lambda: app.modify_trace_evidence({"evidence_id": identity, "modified_by_stakeholder_id": "editor", "notes": "failed edit"}))


@pytest.mark.parametrize("operation", ["version", "evidence", "rule"])
def test_generated_key_collisions_never_create_partial_records(system, operation):
    app, repo, error = system
    endpoints(app)
    identity = link(app)
    if operation == "version":
        payload = {"artifact_id": "A", "created_by_stakeholder_id": "owner"}
        function, key = "create_artifact_version", "version_id"
    elif operation == "evidence":
        payload = {"trace_link_id": identity, "created_by_stakeholder_id": "owner"}
        function, key = "add_trace_evidence", "evidence_id"
    else:
        payload = {"permitted_link_kinds": [13], "applicable_artifact_types": [11, 33]}
        function, key = "create_traceability_rule", "rule_id"
    first = getattr(app, function)(payload)[key]
    colliding = type(app)(repo, id_factory=lambda: first)
    before = repo.snapshot()
    with pytest.raises(error) as caught:
        getattr(colliding, function)(payload)
    assert caught.value.code == ("PERSISTENCE_FAILURE" if operation == "evidence" else "ID_CONFLICT")
    assert repo.snapshot() == before


def test_stakeholder_create_query_update(system):
    app, repo, _ = system
    created = app.create_stakeholder({"stakeholder_id": "a / 字", "name": "", "role": "custom role"})
    assert created == {"stakeholder_id": "a / 字", "name": "", "role": "custom role", "title": None,
                       "affiliation": None, "contact_id": None}
    queried = app.query_stakeholders({})["stakeholders"]
    assert [r["stakeholder_id"] for r in queried] == sorted(r["stakeholder_id"] for r in queried)
    before = repo.snapshot()
    assert app.query_stakeholders({"stakeholder_id": "a / 字"}) == {"stakeholders": [created]}
    assert app.query_stakeholders({"stakeholder_id": "not found"}) == {"stakeholders": []}
    assert repo.snapshot() == before
    changed = app.update_stakeholder({"stakeholder_id": "a / 字", "title": "", "role": None})
    assert changed["stakeholder_id"] == created["stakeholder_id"]
    assert (changed["name"], changed["title"], changed["role"]) == ("", "", None)
    for invoke in (lambda: app.create_stakeholder({"stakeholder_id": "a / 字", "name": "duplicate"}),
                   lambda: app.create_stakeholder({"stakeholder_id": "", "name": "invalid"}),
                   lambda: app.query_stakeholders({"stakeholder_id": None}),
                   lambda: app.update_stakeholder({"stakeholder_id": "a / 字"}),
                   lambda: app.update_stakeholder({"stakeholder_id": "a / 字", "name": None}),
                   lambda: app.update_stakeholder({"stakeholder_id": "missing", "name": "x"}),
                   lambda: app.update_stakeholder({"stakeholder_id": "a / 字", "new_stakeholder_id": "replacement"})):
        rejected_without_changes(system, invoke)
    assert not hasattr(app, "delete_stakeholder")


@pytest.mark.parametrize("field,maximum", [("stakeholder_id", 64), ("name", 100), ("title", 100),
                                          ("role", 80), ("affiliation", 120), ("contact_id", 100)])
def test_stakeholder_source_lengths(system, field, maximum):
    app, _, _ = system
    payload = {"stakeholder_id": "length", "name": "n", field: "x" * maximum}
    assert app.create_stakeholder(payload)[field] == "x" * maximum
    rejected_without_changes(system, lambda: app.create_stakeholder({**payload, "stakeholder_id": "new", field: "x" * (maximum + 1)}))


def test_stakeholder_contact_uniqueness_and_null_semantics(system):
    app, repo, _ = system
    app.create_stakeholder({"stakeholder_id": "one", "name": "one", "contact_id": "contact"})
    app.create_stakeholder({"stakeholder_id": "two", "name": "two", "contact_id": None})
    app.create_stakeholder({"stakeholder_id": "three", "name": "three"})
    rejected_without_changes(system, lambda: app.create_stakeholder({"stakeholder_id": "four", "name": "four", "contact_id": "contact"}))
    rejected_without_changes(system, lambda: app.update_stakeholder({"stakeholder_id": "two", "contact_id": "contact"}))
    assert app.update_stakeholder({"stakeholder_id": "one", "contact_id": "contact"})["contact_id"] == "contact"
    assert app.update_stakeholder({"stakeholder_id": "one", "contact_id": None})["contact_id"] is None
    assert app.update_stakeholder({"stakeholder_id": "two", "contact_id": "contact"})["contact_id"] == "contact"
    repo.fail_on("update", "stakeholder")
    rejected_without_changes(system, lambda: app.update_stakeholder({"stakeholder_id": "two", "name": "failed"}))


def test_stakeholder_update_preserves_all_existing_references(system):
    app, repo, _ = system
    evidence_id, original = evidence_fixture(system)
    app.associate_stakeholders({"requirement_artifact_id": "A", "stakeholder_ids": ["owner"]})
    app.modify_trace_evidence({"evidence_id": evidence_id, "modified_by_stakeholder_id": "owner", "notes": "owned edit"})
    before = repo.snapshot()
    app.update_stakeholder({"stakeholder_id": "owner", "name": "renamed", "role": "free-form / 字"})
    after = repo.snapshot()
    for table in after:
        if table != "stakeholder":
            assert after[table] == before[table]
    evidence = row(repo, "trace_evidence", evidence_id=evidence_id)
    assert evidence["created_by_stakeholder_id"] == evidence["modified_by_stakeholder_id"] == "owner"
    assert evidence["ts_recorded_at"] == original["ts_recorded_at"]


@pytest.mark.parametrize("instant", [datetime(1, 1, 1, 0, 0), datetime(2000, 2, 29, 23, 59), datetime(9999, 12, 31, 23, 59)])
def test_server_timestamp_gregorian_boundaries(system, instant):
    app, repo, _ = system
    boundary = type(app)(repo, clock=lambda: instant, id_factory=SequenceIds(1000))
    create(boundary)
    version = row(repo, "artifact_version", version_id="v:A")
    stamp = row(repo, "structured_timestamp", ts_id=version["ts_created_at"])
    assert tuple(stamp[key] for key in ("Year", "Month", "Day", "Hour", "Minute")) == (
        instant.year, instant.month, instant.day, instant.hour, instant.minute)


@pytest.mark.parametrize("parts,code", [
    ((0, 1, 1, 0, 0), "INVALID_YEAR"), ((10000, 1, 1, 0, 0), "INVALID_YEAR"),
    ((True, 1, 1, 0, 0), "INVALID_YEAR"), ((2026, 0, 1, 0, 0), "INVALID_MONTH"),
    ((2026, 13, 1, 0, 0), "INVALID_MONTH"), ((2026, True, 1, 0, 0), "INVALID_MONTH"),
    ((1900, 2, 29, 0, 0), "INVALID_DAY"), ((2026, 4, 31, 0, 0), "INVALID_DAY"),
    ((2026, 2, 0, 0, 0), "INVALID_DAY"), ((2026, 1, True, 0, 0), "INVALID_DAY"),
    ((2026, 1, 1, 24, 0), "INVALID_HOUR"), ((2026, 1, 1, -1, 0), "INVALID_HOUR"),
    ((2026, 1, 1, True, 0), "INVALID_HOUR"), ((2026, 1, 1, 0, 60), "INVALID_MINUTE"),
    ((2026, 1, 1, 0, -1), "INVALID_MINUTE"), ((2026, 1, 1, 0, True), "INVALID_MINUTE"),
])
def test_timestamp_rejects_invalid_gregorian_components(system, parts, code):
    _, repo, error = system
    values = importlib.import_module("traceability_app.values")
    before = repo.snapshot()
    with pytest.raises(error) as caught:
        values.validate_timestamp(*parts)
    assert caught.value.code == code
    assert repo.snapshot() == before
