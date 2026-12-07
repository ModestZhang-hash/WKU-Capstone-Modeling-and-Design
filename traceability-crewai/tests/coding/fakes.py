"""Pure Python business doubles, with no database engine or SQL execution.

The repository emulates only row access, selected key/reference checks and
transaction rollback so service behavior can be observed independently. It is
not a SQL Server substitute and makes no claims about server DDL, collation,
locking, driver behavior or transaction isolation.
"""

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import json
import re
from uuid import UUID


ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json"
ARTIFACT_TYPES = (
    "REQUIREMENT_SPEC", "ARCHITECTURE_MODEL", "SOURCE_CODE", "TEST_CASE",
    "HARDWARE_SPEC", "SIMULATION_OUTPUT", "DOCUMENT", "INTERFACE_DEFINITION",
)
LINK_KINDS = (
    "SATISFIES", "IMPLEMENTS", "VERIFIES", "DERIVES_FROM", "REFINES",
    "CONFLICTS_WITH", "DEPENDS_ON",
)
STATUSES = ("PROPOSED", "VALID", "BROKEN", "OBSOLETE")


class InjectedPersistenceError(RuntimeError):
    """A deterministic failure in the business repository double."""


class MemoryRepository:
    def __init__(self):
        design = json.loads(BASELINE.read_text(encoding="utf-8"))
        self.schema = {t["name"]: t for t in design["database"]["tables"]}
        self.rows = {name: [] for name in self.schema}
        self.events = []
        self.depth = 0
        self.failure = None
        self.identities = {}

    def snapshot(self):
        return deepcopy(self.rows)

    def clear_events(self):
        self.events.clear()

    def fail_on(self, operation, table, occurrence=1):
        self.failure = [operation, table, occurrence]

    def _event(self, operation, table, value):
        self.events.append((operation, table, deepcopy(value)))
        if self.failure and self.failure[:2] == [operation, table]:
            self.failure[2] -= 1
            if self.failure[2] == 0:
                self.failure = None
                raise InjectedPersistenceError(f"injected {operation} failure: {table}")

    def _keys(self, table):
        return [c["name"] for c in self.schema[table]["columns"]
                if "PRIMARY KEY" in c["constraints"]]

    @staticmethod
    def _matches(row, filters):
        return all(row.get(k) == v for k, v in (filters or {}).items())

    def get(self, table, keys):
        self._event("get", table, keys)
        return next((deepcopy(row) for row in self.rows[table]
                     if self._matches(row, keys)), None)

    def find(self, table, filters=None):
        self._event("find", table, filters)
        return [deepcopy(row) for row in self.rows[table] if self._matches(row, filters)]

    def _constraints(self, table, row, previous=None):
        keys = self._keys(table)
        if any(row.get(key) is None for key in keys):
            raise InjectedPersistenceError(f"missing primary key: {table}")
        for other in self.rows[table]:
            if other is previous:
                continue
            if all(other.get(key) == row.get(key) for key in keys):
                raise InjectedPersistenceError(f"duplicate primary key: {table}")
            if (table == "stakeholder" and row.get("contact_id") is not None
                    and row["contact_id"] == other.get("contact_id")):
                raise InjectedPersistenceError("duplicate non-NULL stakeholder contact")
        for column in self.schema[table]["columns"]:
            match = re.search(r"REFERENCES (\w+)\((\w+)\)", column["constraints"])
            if match and row.get(column["name"]) is not None:
                parent, key = match.groups()
                if not any(p.get(key) == row[column["name"]] for p in self.rows[parent]):
                    raise InjectedPersistenceError(f"missing reference: {table}.{column['name']}")

    def insert(self, table, row):
        self._event("insert", table, row)
        value = deepcopy(row)
        for column in self.schema[table]["columns"]:
            name = column["name"]
            if "AUTO_INCREMENT" in column["constraints"] and name not in value:
                self.identities[table] = self.identities.get(table, 0) + 1
                value[name] = self.identities[table]
        self._constraints(table, value)
        self.rows[table].append(value)
        return deepcopy(value)

    def update(self, table, keys, changes):
        self._event("update", table, {"keys": keys, "changes": changes})
        for row in self.rows[table]:
            if self._matches(row, keys):
                value = {**row, **deepcopy(changes)}
                self._constraints(table, value, previous=row)
                row.clear()
                row.update(value)
                return deepcopy(row)
        raise InjectedPersistenceError(f"update target missing: {table}")

    @contextmanager
    def transaction(self):
        before = self.snapshot()
        self.depth += 1
        self.events.append(("begin", None, None))
        try:
            yield self
        except BaseException:
            self.rows = before
            self.events.append(("rollback", None, None))
            raise
        else:
            self.events.append(("commit", None, None))
        finally:
            self.depth -= 1

    def seed_lookups(self):
        # Deliberately non-contiguous IDs reveal hardcoded enum ordinal mistakes.
        for index, name in enumerate(ARTIFACT_TYPES, 1):
            self.insert("artifact_type", {"artifact_type_id": index * 11, "type_name": name})
        for index, name in enumerate(LINK_KINDS, 1):
            self.insert("trace_link_kind", {"link_kind_id": index * 13, "kind_name": name})
        for index, name in enumerate(STATUSES, 1):
            self.insert("trace_status", {"trace_status_id": index * 17, "status_name": name})
        self.clear_events()

    def seed_stakeholder(self, identity="owner", **fields):
        row = {"stakeholder_id": identity, "name": identity,
               "title": None, "role": None, "affiliation": None, "contact_id": None}
        row.update(fields)
        self.insert("stakeholder", row)
        self.clear_events()
        return row


class SequenceClock:
    def __init__(self, *times):
        self.times = iter(times or (datetime(2026, 10, 19, 13, 42),))
        self.last = None

    def __call__(self):
        self.last = next(self.times, self.last)
        return self.last


class SequenceIds:
    def __init__(self, start=1):
        self.value = start

    def __call__(self):
        value = UUID(int=self.value, version=4)
        self.value += 1
        return str(value)
