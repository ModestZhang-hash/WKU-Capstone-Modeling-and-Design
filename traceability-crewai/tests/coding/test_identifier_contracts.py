"""Regression: existing integer IDs have no invented positive-only restriction.

The accepted v3 defines integer lookup/FK identities, not positive integers.
Fixture rows and identity counters below belong only to a Python dictionary
double; no SQL, driver, database connection or initialization is performed.
"""
from datetime import datetime
import importlib

import pytest

from .fakes import MemoryRepository, SequenceClock, SequenceIds


def _system():
    package = importlib.import_module("traceability_app")
    repo = MemoryRepository()
    repo.seed_lookups()
    repo.seed_stakeholder("owner")
    app = package.Application(repo, clock=SequenceClock(datetime(2026, 10, 20, 1, 2)),
                              id_factory=SequenceIds())
    return app, repo


def _reidentify(repo, table, name_column, literal, id_column, identity):
    row = next(row for row in repo.rows[table] if row[name_column] == literal)
    row[id_column] = identity


def _artifact(app, identity, kind):
    return app.create_artifact({"artifactId": identity, "name": identity,
                                "versionId": "v:" + identity, "type": kind,
                                "locationUri": "", "createdByStakeholderId": "owner"})


@pytest.mark.parametrize("lookup_id", [0, -7])
def test_existing_integer_lookup_ids_preserve_zero_and_negative_values(lookup_id):
    app, repo = _system()
    type_id = lookup_id - 1
    valid_status = lookup_id - 1
    broken_status = lookup_id - 2
    for table, name_column, literal, id_column, identity in (
        ("artifact_type", "type_name", "REQUIREMENT_SPEC", "artifact_type_id", lookup_id),
        ("artifact_type", "type_name", "SOURCE_CODE", "artifact_type_id", type_id),
        ("trace_link_kind", "kind_name", "SATISFIES", "link_kind_id", lookup_id),
        ("trace_status", "status_name", "PROPOSED", "trace_status_id", lookup_id),
        ("trace_status", "status_name", "VALID", "trace_status_id", valid_status),
        ("trace_status", "status_name", "BROKEN", "trace_status_id", broken_status),
    ):
        _reidentify(repo, table, name_column, literal, id_column, identity)

    _artifact(app, "A", "REQUIREMENT_SPEC")
    _artifact(app, "B", "SOURCE_CODE")
    assert repo.get("artifact", {"artifact_id": "A"})["artifact_type_id"] == lookup_id
    assert repo.get("artifact", {"artifact_id": "B"})["artifact_type_id"] == type_id
    created = app.create_traceability_link({"sourceArtifactId": "A", "targetArtifactId": "B",
                                            "linkKind": "SATISFIES"})
    stored = repo.get("traceability_link", {"link_id": created["linkId"]})
    assert (stored["link_kind_id"], stored["trace_status_id"]) == (lookup_id, lookup_id)
    rule = app.create_traceability_rule({"permitted_link_kinds": [lookup_id],
                                         "applicable_artifact_types": [lookup_id, type_id]})
    assert repo.find("rule_allowed_link_kind_junction", {"rule_id": rule["rule_id"]}) == [
        {"rule_id": rule["rule_id"], "link_kind_id": lookup_id}]
    assert app.validate_trace_link({"link_id": created["linkId"], "rule_id": rule["rule_id"]}) == {"is_valid": True}
    assert repo.get("traceability_link", {"link_id": created["linkId"]})["trace_status_id"] == valid_status

    forbidden = app.create_traceability_link({"sourceArtifactId": "A", "targetArtifactId": "B",
                                              "linkKind": "VERIFIES"})
    assert app.validate_trace_link({"link_id": forbidden["linkId"], "rule_id": rule["rule_id"]}) == {"is_valid": False}
    assert repo.get("traceability_link", {"link_id": forbidden["linkId"]})["trace_status_id"] == broken_status


@pytest.mark.parametrize("timestamp_id", [0, -9])
def test_application_accepts_actual_inserted_zero_and_negative_timestamp_identity(timestamp_id):
    app, repo = _system()
    repo.identities["structured_timestamp"] = timestamp_id - 1
    _artifact(app, "A", "REQUIREMENT_SPEC")
    timestamp = repo.get("structured_timestamp", {"ts_id": timestamp_id})
    assert timestamp == {"ts_id": timestamp_id, "Year": 2026, "Month": 10,
                         "Day": 20, "Hour": 1, "Minute": 2}
    assert repo.get("artifact_version", {"version_id": "v:A"})["ts_created_at"] == timestamp_id


@pytest.mark.parametrize("invalid", [False, True, "0", 0.0])
def test_rule_lookup_arrays_still_reject_bool_and_non_integer_values(invalid):
    app, repo = _system()
    _reidentify(repo, "trace_link_kind", "kind_name", "SATISFIES", "link_kind_id", 0)
    _reidentify(repo, "artifact_type", "type_name", "REQUIREMENT_SPEC", "artifact_type_id", 0)
    error = importlib.import_module("traceability_app.common").DomainError
    before = repo.snapshot()
    with pytest.raises(error) as caught:
        app.create_traceability_rule({"permitted_link_kinds": [invalid], "applicable_artifact_types": [0]})
    assert caught.value.code == "INVALID_INPUT"
    assert repo.snapshot() == before
