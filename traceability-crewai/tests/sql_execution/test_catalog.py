"""Offline physical-schema assertions and adversarial snapshot comparisons."""

from copy import deepcopy
from pathlib import Path
import unittest

from traceability_sql_agent.catalog import (
    CatalogDefinitionError,
    build_expected_catalog,
    compare_catalog,
    normalize_expression,
)


ROOT = Path(__file__).resolve().parents[2]
DDL = ROOT / "artifacts/code/20261019_offline_r001/sql/schema.sql"


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ddl = DDL.read_text(encoding="utf-8")
        cls.expected = build_expected_catalog(cls.ddl)

    def test_table_inventory_matches_accepted_entities(self):
        self.assertEqual(set(self.expected["tables"]), {
            "artifact_type", "trace_link_kind", "trace_status", "stakeholder",
            "structured_timestamp", "artifact", "artifact_requirement", "artifact_model",
            "artifact_code", "artifact_test", "artifact_hardware", "artifact_document",
            "artifact_version", "traceability_link", "trace_evidence", "traceability_rule",
            "rule_allowed_link_kind_junction", "trace_rule_artifacttype_junction",
            "req_stakeholder_junction",
        })
        self.assertEqual(self.expected["schema"], "dbo")
        self.assertEqual(self.expected["other_objects"], [])

    def test_all_physical_category_counts(self):
        tables = list(self.expected["tables"].values())
        columns = [column for table in tables for column in table["columns"].values()]
        self.assertEqual(len(columns), 89)
        self.assertEqual(sum(c["computed"] is not None for c in columns), 27)
        self.assertEqual(sum(c["identity"] is not None for c in columns), 4)
        self.assertEqual(sum(len(t["foreign_keys"]) for t in tables), 25)
        self.assertEqual(sum(t["primary_key"] is not None for t in tables), 19)
        self.assertEqual(sum(len(t["checks"]) for t in tables), 42)
        self.assertEqual(sum(len(t["unique_constraints"]) for t in tables), 3)
        indexes = [index for t in tables for index in t["indexes"].values()]
        self.assertEqual(sum(index["unique"] for index in indexes), 1)
        self.assertEqual(sum(not index["unique"] for index in indexes), 13)

    def test_unicode_capacities_are_bytes_and_unbounded_text(self):
        artifact = self.expected["tables"]["artifact"]["columns"]
        self.assertEqual(artifact["artifact_id"]["max_length"], 256)
        self.assertEqual(artifact["location_uri"]["max_length"], 1020)
        self.assertEqual(artifact["description"]["max_length"], -1)
        self.assertEqual(artifact["Name"]["collation"], "Latin1_General_100_CI_AS_SC")
        self.assertEqual(artifact["artifact_type_id"]["type"], "int")
        self.assertEqual(artifact["artifact_type_id"]["max_length"], 4)
        self.assertTrue(artifact["description"]["nullable"])
        self.assertFalse(artifact["artifact_id"]["nullable"])

    def test_exact_helpers_include_sentinel_and_primary_nullability(self):
        stakeholder = self.expected["tables"]["stakeholder"]["columns"]
        key = stakeholder["__exact_stakeholder_id"]
        contact = stakeholder["__exact_contact_id"]
        self.assertEqual(key["type"], "varbinary")
        self.assertEqual(key["max_length"], 257)
        self.assertFalse(key["nullable"])
        self.assertEqual(key["ordinal"], 2)
        self.assertTrue(key["persisted"])
        self.assertEqual(key["computed"], "CONVERT ( VARBINARY ( 256 ) , [stakeholder_id] ) + 0X01")
        self.assertTrue(contact["nullable"])
        self.assertEqual(contact["max_length"], 401)

    def test_composite_keys_and_foreign_endpoints(self):
        tables = self.expected["tables"]
        key = tables["req_stakeholder_junction"]["primary_key"]
        self.assertEqual(key["columns"], ["__exact_req_artifact_id", "__exact_stakeholder_id"])
        self.assertEqual(key["directions"], ["ASC", "ASC"])
        fk = tables["trace_evidence"]["foreign_keys"]["FK_trace_evidence_modified_by_stakeholder_id"]
        self.assertEqual(fk, {
            "columns": ["__exact_modified_by_stakeholder_id"], "referenced_schema": "dbo",
            "referenced_table": "stakeholder", "referenced_columns": ["__exact_stakeholder_id"],
            "delete_action": "NO_ACTION", "update_action": "NO_ACTION", "enabled": True,
            "trusted": True,
        })
        for table in tables.values():
            for fk in table["foreign_keys"].values():
                self.assertEqual(fk["delete_action"], "NO_ACTION")
                self.assertEqual(fk["update_action"], "NO_ACTION")
                for name in fk["columns"]:
                    self.assertIn(name, table["columns"])
                for name in fk["referenced_columns"]:
                    self.assertIn(name, tables[fk["referenced_table"]]["columns"])

    def test_identity_indexes_defaults_and_business_checks(self):
        tables = self.expected["tables"]
        self.assertEqual(tables["structured_timestamp"]["columns"]["ts_id"]["identity"],
                         {"seed": 1, "increment": 1})
        index = tables["stakeholder"]["indexes"]["UX_stakeholder_contact_id_nonnull"]
        self.assertEqual(index["columns"], ["__exact_contact_id"])
        self.assertTrue(index["unique"])
        self.assertEqual(index["filter"], "[contact_id] IS NOT NULL")
        self.assertEqual(index["included_columns"], [])
        self.assertEqual(tables["structured_timestamp"]["indexes"]["IX_structured_timestamp_Year_Month_Day"]["columns"],
                         ["Year", "Month", "Day"])
        pair = tables["trace_evidence"]["checks"]["CK_trace_evidence_modifier_pair"]["definition"]
        self.assertIn("[modified_by_stakeholder_id] IS NULL AND [ts_modified_at] IS NULL", pair)
        gregorian = tables["structured_timestamp"]["checks"]["CK_structured_timestamp_gregorian"]["definition"]
        self.assertIn("[Year] % 400 = 0 OR ( [Year] % 4 = 0 AND [Year] % 100 <> 0 )", gregorian)
        self.assertTrue(all(c["default"] is None for t in tables.values() for c in t["columns"].values()))

    def test_changed_or_nontext_ddl_is_rejected(self):
        for changed in (self.ddl + "\n", self.ddl.replace("NVARCHAR(100)", "NVARCHAR(99)", 1),
                        self.ddl.replace("ON DELETE NO ACTION", "ON DELETE CASCADE", 1), "", None):
            with self.subTest(changed_type=type(changed).__name__):
                with self.assertRaises(CatalogDefinitionError):
                    build_expected_catalog(changed)

    def test_matching_snapshot_and_safe_lexical_spacing(self):
        actual = deepcopy(self.expected)
        actual["tables"]["stakeholder"]["indexes"]["UX_stakeholder_contact_id_nonnull"]["filter"] = (
            " [contact_id]   is\n not\t null "
        )
        self.assertEqual(compare_catalog(self.expected, actual), [])

    def test_sql_literal_case_whitespace_and_grouping_are_not_erased(self):
        self.assertNotEqual(normalize_expression("[x] = N'Ab'"), normalize_expression("[x] = N'ab'"))
        self.assertNotEqual(normalize_expression("[x] = N'a b'"), normalize_expression("[x] = N'ab'"))
        self.assertNotEqual(normalize_expression("([x] + [y]) * 2"), normalize_expression("[x] + [y] * 2"))
        self.assertNotEqual(normalize_expression("[Name] = 1"), normalize_expression("[name] = 1"))
        self.assertEqual(normalize_expression("[x]\n >=  1"), normalize_expression("[x]>=1"))

    def _changed(self, path, value, code="VALUE_MISMATCH"):
        actual = deepcopy(self.expected)
        target = actual
        for component in path[:-1]:
            target = target[component]
        target[path[-1]] = value
        differences = compare_catalog(self.expected, actual)
        self.assertTrue(differences)
        self.assertTrue(any(d["code"] == code for d in differences), differences)
        return differences

    def test_column_type_length_nullable_collation_and_ordinal_differences(self):
        base = ["tables", "artifact", "columns", "Name"]
        for field, value in (("type", "varchar"), ("max_length", 240), ("nullable", True),
                             ("collation", "Latin1_General_100_BIN2"), ("ordinal", 4)):
            with self.subTest(field=field):
                self._changed([*base, field], value)

    def test_identity_computed_and_persistence_differences(self):
        self._changed(["tables", "artifact_type", "columns", "artifact_type_id", "identity", "seed"], 2)
        self._changed(["tables", "artifact_type", "columns", "artifact_type_id", "identity", "increment"], 2)
        base = ["tables", "artifact", "columns", "__exact_artifact_id"]
        self._changed([*base, "persisted"], False)
        self._changed([*base, "computed"], "CONVERT(VARBINARY(256), [artifact_id]) + 0x02", "EXPRESSION_MISMATCH")

    def test_key_order_and_index_direction_differences(self):
        self._changed(["tables", "req_stakeholder_junction", "primary_key", "columns"],
                      ["__exact_stakeholder_id", "__exact_req_artifact_id"])
        self._changed(["tables", "structured_timestamp", "indexes", "IX_structured_timestamp_Year_Month_Day", "directions"],
                      ["ASC", "DESC", "ASC"])

    def test_fk_endpoints_actions_and_state_differences(self):
        base = ["tables", "trace_evidence", "foreign_keys", "FK_trace_evidence_trace_link_id"]
        for field, value in (("referenced_schema", "other"), ("referenced_table", "artifact"),
                             ("delete_action", "CASCADE"), ("update_action", "SET_NULL"),
                             ("enabled", False), ("trusted", False)):
            with self.subTest(field=field):
                self._changed([*base, field], value)
        self._changed([*base, "columns"], ["trace_link_id"])
        self._changed([*base, "referenced_columns"], ["link_id"])

    def test_check_disabled_untrusted_or_definition_change(self):
        base = ["tables", "trace_evidence", "checks", "CK_trace_evidence_modifier_pair"]
        self._changed([*base, "enabled"], False)
        self._changed([*base, "trusted"], False)
        self._changed([*base, "definition"], "1 = 1", "EXPRESSION_MISMATCH")

    def test_index_unique_filter_included_columns_and_state_differences(self):
        base = ["tables", "stakeholder", "indexes", "UX_stakeholder_contact_id_nonnull"]
        self._changed([*base, "unique"], False)
        self._changed([*base, "enabled"], False)
        self._changed([*base, "included_columns"], ["name"], "LENGTH_MISMATCH")
        self._changed([*base, "filter"], "[contact_id] IS NULL", "EXPRESSION_MISMATCH")
        self._changed([*base, "filter"], None, "TYPE_MISMATCH")

    def test_missing_extra_tables_columns_constraints_and_other_objects(self):
        paths = [
            ["tables", "stakeholder"],
            ["tables", "artifact", "columns", "Name"],
            ["tables", "artifact", "checks", "CK_artifact_Name_length"],
            ["tables", "artifact_type", "unique_constraints", "UQ_artifact_type_type_name"],
            ["tables", "artifact", "foreign_keys", "FK_artifact_artifact_type_id"],
        ]
        for path in paths:
            actual = deepcopy(self.expected)
            target = actual
            for part in path[:-1]:
                target = target[part]
            value = target.pop(path[-1])
            self.assertTrue(any(d["code"] == "MISSING" for d in compare_catalog(self.expected, actual)))
            target[path[-1]] = value
            target["unexpected_object"] = value
            self.assertTrue(any(d["code"] == "UNEXPECTED" for d in compare_catalog(self.expected, actual)))
        self._changed(["other_objects"], [{"schema": "dbo", "name": "extra_view", "type": "V"}], "LENGTH_MISMATCH")

    def test_unexpected_default_and_bool_integer_substitution_fail(self):
        self._changed(["tables", "artifact", "columns", "Name", "default"], "N'x'", "TYPE_MISMATCH")
        self._changed(["tables", "artifact", "columns", "Name", "ordinal"], True, "TYPE_MISMATCH")
        self._changed(["tables", "artifact", "columns", "Name", "nullable"], 0, "TYPE_MISMATCH")

    def test_invalid_expression_tokens_fail_closed(self):
        self._changed(["tables", "artifact", "checks", "CK_artifact_Name_length", "definition"],
                      "@unknown = 1", "EXPRESSION_MISMATCH")
        with self.assertRaises(CatalogDefinitionError):
            normalize_expression("[x] = N'unclosed")


if __name__ == "__main__":
    unittest.main()
