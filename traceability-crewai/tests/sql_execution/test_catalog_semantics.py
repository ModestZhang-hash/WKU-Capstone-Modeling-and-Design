"""Pure AST equivalence checks; no driver import, SQL execution or database."""

from copy import deepcopy
from pathlib import Path

import pytest

from traceability_sql_agent.catalog import (
    CatalogDefinitionError,
    build_expected_catalog,
    compare_catalog,
)
from traceability_sql_agent.catalog_semantics import (
    canonical_expression,
    compare_live_catalog,
)


ROOT = Path(__file__).resolve().parents[2]
EXPECTED = build_expected_catalog(
    (ROOT / "artifacts/code/20261019_offline_r001/sql/schema.sql").read_text(encoding="utf-8")
)
PINNED_EXPRESSIONS = [
    value
    for table in EXPECTED["tables"].values()
    for collection, field in (("columns", "computed"), ("checks", "definition"), ("indexes", "filter"))
    for item in table[collection].values()
    if (value := item.get(field)) is not None
]


@pytest.mark.parametrize("expression", PINNED_EXPRESSIONS)
def test_every_pinned_expression_has_a_complete_ast(expression):
    assert isinstance(canonical_expression(expression), tuple)
    assert canonical_expression(expression) == canonical_expression(f"(({expression}))")


@pytest.mark.parametrize(("approved", "serialized"), [
    (
        "CONVERT(VARBINARY(200), [type_name]) + 0x01",
        "(CONVERT([varbinary](200),[type_name],(0))+(0x01))",
    ),
    (
        "[type_name] IS NULL OR LEN(CAST([type_name] AS NVARCHAR(MAX)) + N'#') - 1 <= 50",
        "([type_name] IS NULL OR (len(CONVERT([nvarchar](max),[type_name],0)+N'#')-(1))<=(50))",
    ),
    (
        "[x] BETWEEN 1 AND 9999 AND [y] BETWEEN 1 AND 12 AND [z] >= 1",
        "([x]>=(1) AND [x]<=(9999)) AND ([y]>=(1) AND [y]<=(12) AND [z]>=(1))",
    ),
    (
        "([a] IS NULL AND [b] IS NULL) OR ([a] IS NOT NULL AND [b] IS NOT NULL)",
        "(([a] IS NULL AND [b] IS NULL) OR ([a] IS NOT NULL AND [b] IS NOT NULL))",
    ),
    ("[contact_id] IS NOT NULL", "([contact_id] IS NOT NULL)"),
    ("[Year] % 100 <> 0", "([Year]%(100)!=(0))"),
    ("CAST([x] AS NVARCHAR(MAX))", "CONVERT([nvarchar](max),[x],0)"),
    ("[Year]", "Year"),
])
def test_sql_server_serialization_equivalences(approved, serialized):
    assert canonical_expression(approved) == canonical_expression(serialized)


def test_gregorian_check_survives_parentheses_and_between_expansion():
    approved = EXPECTED["tables"]["structured_timestamp"]["checks"][
        "CK_structured_timestamp_gregorian"
    ]["definition"]
    serialized = """(
        [Year]>=(1) AND [Year]<=(9999) AND [Month]>=(1) AND [Month]<=(12)
        AND [Day]>=(1) AND [Day]<=case [Month]
        when (2) then case when [Year]%(400)=(0)
          OR ([Year]%(4)=(0) AND [Year]%(100)<>(0)) then (29) else (28) end
        when (4) then (30) when (6) then (30) when (9) then (30)
        when (11) then (30) else (31) end
        AND [Hour]>=(0) AND [Hour]<=(23) AND [Minute]>=(0) AND [Minute]<=(59)
    )"""
    assert canonical_expression(approved) == canonical_expression(serialized)


def test_gregorian_check_survives_searched_case_serialization():
    approved = EXPECTED["tables"]["structured_timestamp"]["checks"][
        "CK_structured_timestamp_gregorian"
    ]["definition"]
    serialized = """(
        [Year]>=(1) AND [Year]<=(9999) AND [Month]>=(1) AND [Month]<=(12)
        AND [Day]>=(1) AND [Day]<=CASE
        WHEN [Month]=(2) THEN CASE WHEN [Year]%(400)=(0)
          OR ([Year]%(4)=(0) AND [Year]%(100)<>(0)) THEN (29) ELSE (28) END
        WHEN [Month]=(4) THEN (30) WHEN [Month]=(6) THEN (30)
        WHEN [Month]=(9) THEN (30) WHEN [Month]=(11) THEN (30) ELSE (31) END
        AND [Hour]>=(0) AND [Hour]<=(23) AND [Minute]>=(0) AND [Minute]<=(59)
    )"""
    assert canonical_expression(approved) == canonical_expression(serialized)


@pytest.mark.parametrize("changed", [
    "CASE WHEN [Month]=2 THEN 29 ELSE 31 END",  # Missing WHEN 4 branch.
    "CASE WHEN [Month]=4 THEN 30 WHEN [Month]=2 THEN 29 ELSE 31 END",  # Reordered.
    "CASE WHEN [Month]=2 THEN 29 WHEN [Month]=4 THEN 30 ELSE 28 END",  # ELSE changed.
    "CASE WHEN [Month] IS NULL THEN 29 WHEN [Month]=4 THEN 30 ELSE 31 END",
    "CASE WHEN [Month]=2 OR [Month] IS NULL THEN 29 WHEN [Month]=4 THEN 30 ELSE 31 END",
])
def test_searched_case_changes_remain_significant(changed):
    approved = "CASE [Month] WHEN 2 THEN 29 WHEN 4 THEN 30 ELSE 31 END"
    assert canonical_expression(approved) != canonical_expression(changed)


def test_simple_case_equality_rewrite_is_limited_to_the_pinned_integer_month():
    assert canonical_expression("CASE [x] WHEN 2 THEN 29 ELSE 31 END") != canonical_expression(
        "CASE WHEN [x]=2 THEN 29 ELSE 31 END"
    )
    assert canonical_expression("CASE [Month] WHEN N'2' THEN 29 ELSE 31 END") != canonical_expression(
        "CASE WHEN [Month]=N'2' THEN 29 ELSE 31 END"
    )
    with pytest.raises(CatalogDefinitionError):
        canonical_expression("CASE [Month] WHEN NULL THEN 29 ELSE 31 END")


@pytest.mark.parametrize(("approved", "changed"), [
    ("[a] + ([b] - [c])", "([a] + [b]) - [c]"),
    ("[a] - ([b] - [c])", "([a] - [b]) - [c]"),
    ("[a] % ([b] + [c])", "[a] % [b] + [c]"),
    ("[a] + [b] * [c]", "([a] + [b]) * [c]"),
    ("[a] = 1 OR [b] = 2 AND [c] = 3", "([a] = 1 OR [b] = 2) AND [c] = 3"),
    ("[a] IS NULL AND [b] IS NULL", "[a] IS NULL OR [b] IS NULL"),
    ("[a] BETWEEN 1 AND 12", "[a] >= 1 AND [a] < 12"),
    ("[a] BETWEEN 1 AND 12", "[a] >= 12 AND [a] <= 1"),
    ("[Year] % 100 <> 0", "[Year] % 100 = 0"),
    ("[Year] % 100 <> 0", "[Year] % 400 <> 0"),
    ("[Year] % 100 <> 0", "[year] % 100 <> 0"),
    ("LEN([x] + N'#')", "LEN([x] + N'!')"),
    ("LEN([x] + N'A')", "LEN([x] + N'a')"),
    ("LEN([x] + N'#')", "LEN([x] + '#')"),
    ("LEN([x] + N' x ')", "LEN([x] + N'x')"),
    ("CONVERT(VARBINARY(200), [x]) + 0x01", "CONVERT(VARBINARY(201), [x]) + 0x01"),
    ("CONVERT(VARBINARY(200), [x]) + 0x01", "CONVERT(VARBINARY(200), [x]) + 0x0001"),
    ("CAST([x] AS NVARCHAR(MAX))", "CAST([x] AS NVARCHAR(100))"),
    ("CASE [Month] WHEN 2 THEN 29 ELSE 31 END", "CASE [Month] WHEN 2 THEN 28 ELSE 31 END"),
    ("CASE [Month] WHEN 2 THEN 29 ELSE 31 END", "CASE [Month] WHEN 3 THEN 29 ELSE 31 END"),
    ("CASE WHEN [x] = 1 THEN 2 ELSE 3 END", "CASE WHEN [x] = 1 THEN 3 ELSE 2 END"),
])
def test_meaningful_changes_never_compare_equal(approved, changed):
    assert canonical_expression(approved) != canonical_expression(changed)


@pytest.mark.parametrize("expression", [
    "", " ", None, 10,
    "CONVERT(NVARCHAR(MAX), [x], 1)",
    "CONVERT(VARBINARY(20), [x], 2)",
    "CONVERT(NVARCHAR(MAX), [x], NULL)",
    "CONVERT(NVARCHAR(MAX), [x], 0 + 0)",
    "CAST([x] AS INT)", "CAST([x] AS VARBINARY(MAX))",
    "CAST([x] AS NVARCHAR(0))", "CAST([x] AS NVARCHAR(8001))",
    "[x] COLLATE Latin1_General_100_CI_AS_SC",
    "[x] IN (1,2)", "NOT [x] IS NULL", "[x] NOT BETWEEN 1 AND 2",
    "COALESCE([x], 0)", "RAND()", "SELECT 1", "[dbo].[x]",
    "[x]; DROP TABLE [t]", "[x] -- comment", "[x] /* comment */",
    "[x] +", "([x]", "[x])", "[x] = 1 = 2",
    "CASE WHEN [x] = 1 THEN 1 END", "CASE ELSE 1 END",
    "0x1", "[unknown space]", "[escaped]]name]", "[x] ^ 2",
])
def test_unknown_or_incomplete_grammar_is_rejected(expression):
    with pytest.raises(CatalogDefinitionError):
        canonical_expression(expression)


def test_string_escaping_preserves_actual_contents():
    assert canonical_expression("N'a''b'") == ("string", "N", "a'b")
    assert canonical_expression("n'a''b'") == canonical_expression("N'a''b'")
    assert canonical_expression("N'-- () AND OR'") == ("string", "N", "-- () AND OR")


def test_resource_limits_fail_closed():
    with pytest.raises(CatalogDefinitionError):
        canonical_expression("(" * 4000 + "[x]" + ")" * 4000)
    with pytest.raises(CatalogDefinitionError):
        canonical_expression(" " * 131073 + "[x]")


def test_comparator_suppresses_only_proven_expression_serialization():
    actual = deepcopy(EXPECTED)
    actual["tables"]["artifact_type"]["columns"]["__exact_type_name"]["computed"] = (
        "(CONVERT([varbinary](200),[type_name],0)+(0x01))"
    )
    actual["tables"]["artifact_type"]["checks"]["CK_artifact_type_type_name_length"]["definition"] = (
        "([type_name] IS NULL OR len(CONVERT([nvarchar](max),[type_name],0)+N'#')-(1)<=(50))"
    )
    actual["tables"]["stakeholder"]["indexes"]["UX_stakeholder_contact_id_nonnull"]["filter"] = (
        "([contact_id] IS NOT NULL)"
    )
    before = deepcopy(actual)
    assert len(compare_catalog(EXPECTED, actual)) == 3
    assert compare_live_catalog(EXPECTED, actual) == []
    assert actual == before


@pytest.mark.parametrize(("category", "field", "replacement"), [
    ("columns", "computed", "CONVERT(VARBINARY(201),[type_name])+0x01"),
    ("columns", "computed", "CONVERT(VARBINARY(200),[type_name],1)+0x01"),
    ("checks", "definition", "[type_name] IS NULL OR LEN(CAST([type_name] AS NVARCHAR(MAX))+N'#')-1<50"),
    ("checks", "definition", "[type_name] IS NULL OR LEN(CAST([type_name] AS NVARCHAR(MAX))+N'!')-1<=50"),
])
def test_changed_or_unrecognized_expressions_remain_failures(category, field, replacement):
    actual = deepcopy(EXPECTED)
    key = "__exact_type_name" if category == "columns" else "CK_artifact_type_type_name_length"
    actual["tables"]["artifact_type"][category][key][field] = replacement
    assert compare_live_catalog(EXPECTED, actual) == compare_catalog(EXPECTED, actual)
    assert compare_live_catalog(EXPECTED, actual)[0]["code"] == "EXPRESSION_MISMATCH"


def test_every_nonexpression_difference_is_preserved_exactly():
    actual = deepcopy(EXPECTED)
    actual["tables"]["artifact_type"]["columns"]["__exact_type_name"]["computed"] = (
        "(CONVERT([varbinary](200),[type_name],0)+(0x01))"
    )
    actual["tables"]["artifact_type"]["columns"]["type_name"]["max_length"] = 199
    actual["tables"]["artifact_type"]["columns"]["type_name"]["nullable"] = True
    actual["tables"]["artifact_type"]["primary_key"]["directions"] = ["DESC"]
    actual["tables"]["artifact_type"]["checks"]["CK_artifact_type_type_name_length"]["trusted"] = False
    actual["tables"]["artifact_type"]["unexpected"] = 1
    del actual["tables"]["trace_status"]
    actual["other_objects"] = [{"name": "unexpected_trigger", "type": "TR"}]
    strict = compare_catalog(EXPECTED, actual)
    assert compare_live_catalog(EXPECTED, actual) == [
        difference for difference in strict if difference["code"] != "EXPRESSION_MISMATCH"
    ]
    assert {d["code"] for d in compare_live_catalog(EXPECTED, actual)} == {
        "VALUE_MISMATCH", "UNEXPECTED", "MISSING", "LENGTH_MISMATCH"
    }
