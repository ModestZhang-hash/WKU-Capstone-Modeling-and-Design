"""Prove limited catalog-expression equivalence without executing SQL.

The accepted DDL remains authoritative. SQL Server adds parentheses, quotes type
names, serializes CAST as CONVERT with style 0, and expands BETWEEN. A small
parser converts only this expression grammar to immutable syntax trees. It does
not evaluate values, strip parentheses globally, reorder operands, fold
constants, or accept arbitrary SQL. All other catalog differences remain errors.
"""

from __future__ import annotations

import re

from .catalog import CatalogDefinitionError, compare_catalog


_TOKEN = re.compile(
    r"--|/\*|\s+|[Nn]?'(?:''|[^'])*'|\[(?:\]\]|[^\]])*\]|0[xX][0-9a-fA-F]+|"
    r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|<=|>=|<>|!=|[()+*/%,=<>-]"
)
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_RESERVED = {
    "AND", "OR", "IS", "NOT", "NULL", "BETWEEN", "CASE", "WHEN", "THEN",
    "ELSE", "END", "AS", "CAST", "CONVERT", "LEN", "MAX", "SELECT", "FROM",
    "WHERE", "COLLATE", "IN", "LIKE", "EXISTS", "TRUE", "FALSE",
}
_COMPARISONS = {"=", "<>", "!=", "<", ">", "<=", ">="}


def _lex(expression: str) -> list[str]:
    if not isinstance(expression, str) or not expression.strip():
        raise CatalogDefinitionError("Catalog expression must be nonempty text")
    if len(expression) > 131072:
        raise CatalogDefinitionError("Catalog expression exceeds parser limit")
    tokens: list[str] = []
    end = 0
    for match in _TOKEN.finditer(expression):
        if match.start() != end:
            raise CatalogDefinitionError("Unsupported catalog-expression token")
        token = match.group()
        if token in {"--", "/*"}:
            raise CatalogDefinitionError("SQL comments are outside the expression grammar")
        if not token.isspace():
            tokens.append(token)
        end = match.end()
    if end != len(expression) or len(tokens) > 20000:
        raise CatalogDefinitionError("Unsupported catalog-expression suffix or size")
    return tokens


def _boolean(operator: str, *operands: tuple) -> tuple:
    """Preserve operand order while removing associative boolean grouping.

    AND and OR are individually associative under SQL's three-valued logic.
    Mixed operators are never flattened; arithmetic grouping is never changed.
    The supported grammar contains no nondeterministic or side-effecting calls.
    """
    flat: list[tuple] = []
    for operand in operands:
        if operand[0] == operator:
            flat.extend(operand[1:])
        else:
            flat.append(operand)
    return (operator, *flat)


class _Parser:
    def __init__(self, tokens: list[str]):
        self.tokens = tokens
        self.position = 0

    def peek(self, text: str | None = None) -> str | bool | None:
        token = self.tokens[self.position] if self.position < len(self.tokens) else None
        if text is None:
            return token
        return token is not None and token.upper() == text

    def take(self, text: str | None = None) -> str:
        token = self.peek()
        if token is None or (text is not None and token.upper() != text):
            raise CatalogDefinitionError("Incomplete or unsupported catalog expression")
        self.position += 1
        return token

    def parse(self) -> tuple:
        tree = self.disjunction()
        if self.peek() is not None:
            raise CatalogDefinitionError("Unconsumed catalog-expression tokens")
        return tree

    def disjunction(self) -> tuple:
        left = self.conjunction()
        while self.peek("OR"):
            self.take("OR")
            left = _boolean("or", left, self.conjunction())
        return left

    def conjunction(self) -> tuple:
        left = self.comparison()
        while self.peek("AND"):
            self.take("AND")
            left = _boolean("and", left, self.comparison())
        return left

    def comparison(self) -> tuple:
        left = self.additive()
        if self.peek("IS"):
            self.take("IS")
            negated = bool(self.peek("NOT"))
            if negated:
                self.take("NOT")
            self.take("NULL")
            return ("is_not_null" if negated else "is_null", left)
        if self.peek("BETWEEN"):
            self.take("BETWEEN")
            lower = self.additive()
            self.take("AND")
            upper = self.additive()
            # Immutable subtrees may safely be shared; expression evaluation is
            # not performed. BETWEEN is exactly the inclusive pair in SQL 3VL.
            return _boolean("and", (">=", left, lower), ("<=", left, upper))
        if self.peek() in _COMPARISONS:
            operator = self.take()
            return ("<>" if operator == "!=" else operator, left, self.additive())
        return left

    def additive(self) -> tuple:
        left = self.multiplicative()
        while self.peek() in {"+", "-"}:
            operator = self.take()
            left = (operator, left, self.multiplicative())
        return left

    def multiplicative(self) -> tuple:
        left = self.unary()
        while self.peek() in {"*", "/", "%"}:
            operator = self.take()
            left = (operator, left, self.unary())
        return left

    def unary(self) -> tuple:
        if self.peek() in {"+", "-"}:
            operator = self.take()
            return ("unary" + operator, self.unary())
        return self.primary()

    def primary(self) -> tuple:
        token = self.peek()
        if token is None:
            raise CatalogDefinitionError("Missing catalog-expression operand")
        if token == "(":
            self.take("(")
            result = self.disjunction()
            self.take(")")
            return result
        if self.peek("CASE"):
            return self.case()
        if self.peek("CAST"):
            self.take("CAST")
            self.take("(")
            operand = self.disjunction()
            self.take("AS")
            sql_type = self.sql_type()
            self.take(")")
            return ("convert", sql_type, operand, 0)
        if self.peek("CONVERT"):
            self.take("CONVERT")
            self.take("(")
            sql_type = self.sql_type()
            self.take(",")
            operand = self.disjunction()
            if self.peek() == ",":
                self.take(",")
                if self.disjunction() != ("integer", 0):
                    raise CatalogDefinitionError("Only conversion style 0 is supported")
            self.take(")")
            return ("convert", sql_type, operand, 0)
        if self.peek("LEN"):
            self.take("LEN")
            self.take("(")
            operand = self.disjunction()
            self.take(")")
            return ("len", operand)
        self.take()
        if re.fullmatch(r"0[xX][0-9a-fA-F]+", token):
            digits = token[2:]
            if len(digits) % 2:
                raise CatalogDefinitionError("Only whole-byte binary literals are supported")
            return ("binary", digits.upper())
        if token.isascii() and token.isdigit():
            return ("integer", int(token))
        if token.startswith(("'", "N'", "n'")):
            prefix = "N" if token[0] in "Nn" else ""
            quoted = token[1:] if prefix else token
            return ("string", prefix, quoted[1:-1].replace("''", "'"))
        if token.startswith("["):
            identifier = token[1:-1].replace("]]", "]")
            if not _IDENTIFIER.fullmatch(identifier):
                raise CatalogDefinitionError("Unsupported quoted identifier")
            return ("identifier", identifier)
        if _IDENTIFIER.fullmatch(token) and token.upper() not in _RESERVED:
            return ("identifier", token)
        raise CatalogDefinitionError("Unsupported catalog-expression operand")

    def sql_type(self) -> tuple:
        name = self.take()
        if name.startswith("["):
            name = name[1:-1]
        name = name.upper()
        if name not in {"VARBINARY", "NVARCHAR"}:
            raise CatalogDefinitionError("Unsupported conversion type")
        self.take("(")
        capacity = self.take()
        if capacity.upper() == "MAX" and name == "NVARCHAR":
            size: str | int = "MAX"
        elif capacity.isascii() and capacity.isdigit() and 0 < int(capacity) <= 8000:
            size = int(capacity)
        else:
            raise CatalogDefinitionError("Unsupported conversion capacity")
        self.take(")")
        return (name, size)

    def case(self) -> tuple:
        self.take("CASE")
        operand = None if self.peek("WHEN") else self.disjunction()
        branches: list[tuple] = []
        while self.peek("WHEN"):
            self.take("WHEN")
            condition = self.disjunction()
            self.take("THEN")
            result = self.disjunction()
            branches.append((condition, result))
        if not branches:
            raise CatalogDefinitionError("CASE requires at least one branch")
        self.take("ELSE")
        otherwise = self.disjunction()
        self.take("END")
        # The pinned Gregorian CASE uses the INT column Month and integer WHEN
        # constants. SQL Server can serialize it as ordered searched equality
        # branches. Both forms skip a NULL Month because equality is UNKNOWN;
        # neither form introduces an IS NULL branch. Keep all other simple CASE
        # forms distinct rather than claiming general type/coercion equivalence.
        if operand == ("identifier", "Month") and all(
            condition[0] == "integer" for condition, _ in branches
        ):
            branches = [(("=", operand, condition), result) for condition, result in branches]
            operand = None
        return ("case", operand, tuple(branches), otherwise)


def canonical_expression(expression: str) -> tuple:
    """Return a strict immutable AST, or reject syntax outside the known grammar.

    Equality proves only the explicitly supported serialization differences.
    Identifier case, string contents and Unicode prefixes remain significant.
    Conversion capacity, operator order and non-associative grouping remain
    significant. The pinned INT Month simple CASE can match ordered searched
    equality branches with integer WHEN constants. Other simple CASE forms are
    kept distinct. Nonzero styles, comments, arbitrary functions and SQL statements
    are rejected; no input expression is evaluated or sent to a database.
    """
    try:
        return _Parser(_lex(expression)).parse()
    except RecursionError as error:
        raise CatalogDefinitionError("Catalog expression nesting exceeds parser limit") from error


def compare_live_catalog(expected: dict, actual: dict) -> list[dict]:
    """Retain strict differences unless expression AST equality is proven.

    All missing, unexpected, type, ordering and value differences from the
    original catalog comparator survive untouched. Unsupported expressions also
    remain failures. The function mutates neither input catalog.
    """
    differences: list[dict] = []
    for difference in compare_catalog(expected, actual):
        equivalent = False
        if difference["code"] == "EXPRESSION_MISMATCH":
            try:
                equivalent = canonical_expression(difference["expected"]) == canonical_expression(
                    difference["actual"]
                )
            except (CatalogDefinitionError, TypeError, ValueError):
                equivalent = False
        if not equivalent:
            differences.append(difference)
    return differences
