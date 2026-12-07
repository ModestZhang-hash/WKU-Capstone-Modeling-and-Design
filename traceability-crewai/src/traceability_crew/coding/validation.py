"""Static checks and explicitly recorded, non-behavioral trace-comment repair.

No generated module is imported or executed here. ``compile`` only checks syntax.
These checks establish structural obligations, not proof of business correctness.
"""

from __future__ import annotations

import ast
import re
import tokenize
from io import StringIO
from pathlib import Path
from typing import Any

from .legacy_v3_contracts import FR_FUNCTIONS, TASKS, UC_FUNCTIONS


_NETWORK_ROOTS = {
    "requests", "urllib", "http", "httpx", "socket", "socketserver", "ssl",
    "aiohttp", "websockets", "ftplib", "smtplib", "telnetlib", "xmlrpc",
}
_BLOCKED_ROOTS = _NETWORK_ROOTS | {"sqlite3", "subprocess", "multiprocessing", "ctypes"}
_CORE_ROOTS = {
    "__future__", "abc", "calendar", "collections", "contextlib", "copy",
    "dataclasses", "datetime", "decimal", "enum", "functools", "itertools",
    "json", "math", "operator", "re", "string", "time", "types", "typing",
    "uuid", "zoneinfo",
}
_SERVICE_MODULES = {module for module, _ in UC_FUNCTIONS.values()}
# Accepted FR/UC trace projection; unlike a module-wide union, this avoids
# attaching an Evidence UC to artifact categorization just because helpers share
# a module. It is metadata, not a claim that one function implements every UC.
_FR_UCS = {
    "REQ-001": ("UC-categorize-artifact",),
    "REQ-002": ("UC-manage-traceability-links", "UC-validate-trace-links"),
    "REQ-003": ("UC-add-trace-evidence",),
    "REQ-004": ("UC-associate-stakeholders",),
    "REQ-005": ("UC-manage-traceability-links",),
    "REQ-006": ("UC-define-traceability-rules", "UC-validate-trace-links"),
    "REQ-007": ("UC-define-traceability-rules", "UC-validate-trace-links"),
    "REQ-008": ("UC-categorize-artifact", "UC-create-artifact"),
    "REQ-009": ("UC-manage-artifact-versions",),
    "REQ-010": ("UC-associate-stakeholders",),
    "REQ-011": ("UC-manage-traceability-links",),
    "REQ-012": ("UC-manage-traceability-links",),
    "REQ-013": ("UC-manage-traceability-links",),
    "REQ-014": ("UC-add-trace-evidence",),
    "REQ-015": ("UC-define-traceability-rules", "UC-validate-trace-links"),
    "REQ-016": ("UC-create-artifact",),
    "REQ-017": ("UC-create-artifact",),
    "REQ-018": ("UC-create-artifact",),
    "REQ-019": ("UC-create-artifact",),
    "REQ-020": ("UC-create-artifact",),
    "REQ-021": ("UC-create-artifact",),
    "REQ-023": ("UC-create-stakeholder", "UC-query-stakeholders", "UC-update-stakeholder"),
    "REQ-024": ("UC-add-trace-evidence", "UC-manage-artifact-versions", "UC-modify-trace-evidence"),
    "REQ-036": ("UC-add-trace-evidence",),
    "REQ-037": ("UC-add-trace-evidence", "UC-manage-traceability-links", "UC-modify-trace-evidence"),
    "REQ-038": ("UC-add-trace-evidence",),
    "REQ-039": ("UC-add-trace-evidence",),
    "REQ-040": ("UC-add-trace-evidence", "UC-modify-trace-evidence"),
    "REQ-041": ("UC-define-traceability-rules",),
    "REQ-042": ("UC-define-traceability-rules",),
    "REQ-043": ("UC-define-traceability-rules", "UC-validate-trace-links"),
    "REQ-044": ("UC-define-traceability-rules", "UC-validate-trace-links"),
    "REQ-045": ("UC-associate-stakeholders",),
}


def _functions(tree: ast.AST, module: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}

    def visit(body, classes=()):
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, classes + (node.name,))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualified = ".".join((*classes, node.name))
                found[qualified] = {
                    "module": module, "function": qualified, "name": node.name,
                    "class": ".".join(classes) or None,
                    "line": node.lineno, "end_line": node.end_lineno,
                    "signature": ast.unparse(node.args), "node": node,
                }
                # Local closures are implementation details, not primary FR APIs.

    visit(getattr(tree, "body", []))
    return found


def _module_filename(value: str) -> str:
    return value.replace("\\", "/").rsplit("/", 1)[-1]


def _comment_lines(source: str) -> dict[int, str]:
    try:
        return {
            token.start[0]: token.string
            for token in tokenize.generate_tokens(StringIO(source).readline)
            if token.type == tokenize.COMMENT
        }
    except tokenize.TokenError:
        return {}


def _expected_comments(module: str) -> dict[str, tuple[set[str], set[str]]]:
    expected: dict[str, tuple[set[str], set[str]]] = {}
    for requirement, (filename, function) in FR_FUNCTIONS.items():
        if filename != module:
            continue
        service_ucs = {uc for uc, (filename, name) in UC_FUNCTIONS.items() if filename == module and name == function}
        expected[function] = ({requirement}, service_ucs or set(_FR_UCS[requirement]))
    for use_case, (filename, function) in UC_FUNCTIONS.items():
        if filename == module:
            reqs, ucs = expected.setdefault(function, (set(), set()))
            ucs.add(use_case)
            reqs.update(requirement for requirement, mapped in _FR_UCS.items() if use_case in mapped)
    return expected


def normalize_trace_comments(source: str, module_filename: str) -> tuple[str, list[dict]]:
    """Insert missing trace comments, preserving every executable AST node.

    The caller must retain both model source and this normalization record. A
    missing function is left missing and reported by ``static_validate``.
    """
    module = _module_filename(module_filename)
    tree = ast.parse(source, filename=module)
    functions = _functions(tree, module)
    comments = _comment_lines(source)
    lines = source.splitlines(keepends=True)
    edits: list[tuple[int, str, dict]] = []
    for function, (reqs, ucs) in _expected_comments(module).items():
        entry = functions.get(function)
        if not entry:
            continue
        node = entry["node"]
        current = " ".join(
            text for line, text in comments.items() if node.lineno < line <= node.end_lineno
        )
        missing = sorted(identifier for identifier in reqs | ucs if identifier not in current)
        if not missing:
            continue
        first = node.body[0]
        # A semicolon-form one-line function cannot receive a safely indented
        # comment without changing line structure; leave an explicit diagnostic.
        if first.lineno == node.lineno:
            continue
        index = first.lineno - 1
        indent = " " * first.col_offset
        comment = indent + "# Traceability: " + ", ".join(missing) + "\n"
        edits.append((index, comment, {
            "kind": "trace_comment_only", "module": module, "function": function,
            "insert_before_original_line": first.lineno,
            "identifiers": missing,
            "authorship": "deterministic author correction; no behavioral change",
        }))
    for index, comment, _ in sorted(edits, key=lambda edit: edit[0], reverse=True):
        lines.insert(index, comment)
    normalized = "".join(lines)
    if ast.dump(ast.parse(normalized), include_attributes=False) != ast.dump(tree, include_attributes=False):
        raise ValueError("Trace-comment normalization changed executable AST")
    return normalized, [edit[2] for edit in sorted(edits, key=lambda edit: edit[0])]


def _stub_reasons(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    reasons = []
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        body = body[1:]
    if not body:
        reasons.append("function has no executable body")
    for child in ast.walk(node):
        if isinstance(child, ast.Pass):
            reasons.append("pass placeholder")
        elif isinstance(child, ast.Constant) and child.value is Ellipsis:
            reasons.append("ellipsis placeholder")
        elif isinstance(child, ast.Name) and child.id in {"NotImplemented", "NotImplementedError"}:
            reasons.append("NotImplemented placeholder")
        elif isinstance(child, ast.Constant) and isinstance(child.value, str) and re.search(r"\b(TODO|TBD|FIXME|placeholder|not implemented)\b", child.value, re.I):
            reasons.append("placeholder text in function")
    if len(body) == 1 and isinstance(body[0], ast.Return):
        returned = body[0].value
        if returned is None or isinstance(returned, ast.Constant):
            reasons.append("constant-only return cannot implement a complete FR")
    return sorted(set(reasons))


def _imports_and_effects(tree: ast.AST, module: str, known_modules: set[str]) -> list[str]:
    errors: list[str] = []
    aliases: dict[str, str] = {}
    storage = module == "storage.py"
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent

    def owner(node) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return parent
            parent = parents.get(parent)
        return None

    def dotted(node) -> str:
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            prefix = dotted(node.value)
            return prefix + "." + node.attr if prefix else node.attr
        return ""

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported = alias.name
                aliases[alias.asname or imported.split(".")[0]] = imported
                root = imported.split(".")[0]
                if root in _BLOCKED_ROOTS:
                    errors.append(f"{module}:{node.lineno}: prohibited import {imported}")
                elif root == "pyodbc":
                    function = owner(node)
                    if not storage or function is None or function.name != "create_sqlserver_connection":
                        errors.append(f"{module}:{node.lineno}: pyodbc must be lazy inside explicit connection factory")
                elif root in {"os", "pathlib"}:
                    if not storage:
                        errors.append(f"{module}:{node.lineno}: filesystem/environment import outside storage")
                elif root not in _CORE_ROOTS:
                    errors.append(f"{module}:{node.lineno}: import not allowlisted: {imported}")
        elif isinstance(node, ast.ImportFrom):
            imported = node.module or ""
            if node.level:
                sibling = imported.split(".")[0]
                if node.level != 1 or (sibling and sibling not in known_modules):
                    errors.append(f"{module}:{node.lineno}: unknown relative import {'.' * node.level}{imported}")
                for alias in node.names:
                    if alias.name == "*":
                        errors.append(f"{module}:{node.lineno}: wildcard import hides dependencies")
                    if not sibling and alias.name not in known_modules:
                        errors.append(f"{module}:{node.lineno}: unknown sibling import {alias.name}")
                    aliases[alias.asname or alias.name] = imported + "." + alias.name
            else:
                root = imported.split(".")[0]
                for alias in node.names:
                    aliases[alias.asname or alias.name] = imported + "." + alias.name
                if root in _BLOCKED_ROOTS:
                    errors.append(f"{module}:{node.lineno}: prohibited import {imported}")
                elif root in {"os", "pathlib"} and storage:
                    pass
                elif root == "pyodbc":
                    function = owner(node)
                    if not storage or function is None or function.name != "create_sqlserver_connection":
                        errors.append(f"{module}:{node.lineno}: pyodbc must be lazy inside explicit connection factory")
                elif root not in _CORE_ROOTS:
                    errors.append(f"{module}:{node.lineno}: import not allowlisted: {imported}")

    dangerous_names = {"eval", "exec", "__import__", "breakpoint", "input"}
    filesystem_writes = {"write_text", "write_bytes", "unlink", "rmdir", "mkdir", "rename", "touch"}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        called = dotted(node.func)
        root = called.split(".")[0]
        tail = called.rsplit(".", 1)[-1]
        function = owner(node)
        if root in _BLOCKED_ROOTS or called.startswith(("os.system", "os.popen", "os.spawn", "os.exec", "os.fork", "os.startfile", "os.replace", "os.remove")):
            errors.append(f"{module}:{node.lineno}: prohibited call {called}")
        if called in dangerous_names:
            errors.append(f"{module}:{node.lineno}: prohibited dynamic/interactive call {called}")
        if called in {"open", "io.open", "pathlib.Path.open"} and not storage:
            errors.append(f"{module}:{node.lineno}: file access outside storage schema loading")
        if tail in filesystem_writes and not called.startswith("repo."):
            errors.append(f"{module}:{node.lineno}: prohibited filesystem mutation {called}")
        if tail == "connect":
            if not storage or function is None or function.name != "create_sqlserver_connection":
                errors.append(f"{module}:{node.lineno}: connection call outside explicit storage factory")
        if storage and function is not None and function.name in {"__init__", "from_env", "connection_string"} and tail in {"connect", "cursor", "execute", "executemany", "commit", "rollback"}:
            errors.append(f"{module}:{node.lineno}: configuration/construction has database side effect {called}")
        if not storage and tail in {"execute", "executemany", "cursor", "commit", "rollback"}:
            errors.append(f"{module}:{node.lineno}: business module bypasses Repository boundary with {called}")
        # Ignore declaration decorators such as @dataclass(...), but reject
        # active call expressions in module/class assignments and defaults.
        if function is None:
            parent = parents.get(node)
            is_decorator = False
            while parent is not None and not isinstance(parent, ast.Module):
                if isinstance(parent, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node in parent.decorator_list:
                    is_decorator = True
                    break
                parent = parents.get(parent)
            safe_constructor = called in {
                "frozenset", "tuple", "set", "dict", "list", "object", "TypeVar",
                "typing.TypeVar", "dataclass", "dataclasses.dataclass", "field", "dataclasses.field",
            }
            if not is_decorator and not safe_constructor:
                errors.append(f"{module}:{node.lineno}: active call outside function: {called or ast.unparse(node.func)}")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in (*node.args.defaults, *node.args.kw_defaults):
                if default is not None and any(isinstance(child, ast.Call) for child in ast.walk(default)):
                    errors.append(f"{module}:{node.lineno}: call in a function default executes during import")
    return errors


def static_validate(application_package_path: str | Path) -> dict[str, Any]:
    """Compile and inspect source, without importing or invoking generated code."""
    package = Path(application_package_path)
    errors: list[str] = []
    files: dict[str, Any] = {}
    function_map: dict[str, dict] = {}
    functions: dict[str, dict] = {}
    known_modules = {path.stem for path in package.glob("*.py")}
    for path in sorted(package.glob("*.py")):
        module = path.name
        try:
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
            compile(source, str(path), "exec")
        except (OSError, SyntaxError, ValueError) as error:
            errors.append(f"{module}: syntax/read failure: {error}")
            files[module] = {"syntax": "FAIL"}
            continue
        entries = _functions(tree, module)
        functions[module] = entries
        files[module] = {"syntax": "PASS", "line_count": len(source.splitlines())}
        errors.extend(_imports_and_effects(tree, module, known_modules))
        comments = _comment_lines(source)
        task = next((item for item in TASKS if item.module == module), None)
        if task is not None:
            for function in task.functions:
                if function not in entries:
                    errors.append(f"{module}: required task function {function} missing")
        for function, (requirements, use_cases) in _expected_comments(module).items():
            entry = entries.get(function)
            if not entry:
                errors.append(f"{module}: required function {function} missing")
                continue
            node = entry["node"]
            inside = " ".join(comment for line, comment in comments.items() if node.lineno < line <= node.end_lineno)
            missing = sorted(identifier for identifier in requirements | use_cases if identifier not in inside)
            if missing:
                errors.append(f"{module}:{node.lineno}: {function} missing inside-function trace comments {missing}")
        for function, entry in entries.items():
            node = entry["node"]
            primary = any(filename == module and qualified == function for filename, qualified in FR_FUNCTIONS.values())
            if primary:
                for reason in _stub_reasons(node):
                    errors.append(f"{module}:{node.lineno}: {function}: {reason}")
                if any(re.search(r"\b(TODO|TBD|FIXME)\b", comment) for line, comment in comments.items() if node.lineno < line <= node.end_lineno):
                    errors.append(f"{module}:{node.lineno}: {function}: placeholder comment")
            if module in _SERVICE_MODULES and function in {name for filename, name in UC_FUNCTIONS.values() if filename == module}:
                names = [argument.arg for argument in node.args.posonlyargs + node.args.args]
                keywords = [argument.arg for argument in node.args.kwonlyargs]
                if names != ["repo", "request"] or keywords != ["clock", "id_factory"] or node.args.vararg or node.args.kwarg:
                    errors.append(f"{module}:{node.lineno}: service signature must be (repo, request, *, clock=None, id_factory=None)")
            if function == "ArtifactFactory.create":
                names = [argument.arg for argument in node.args.posonlyargs + node.args.args]
                if names != ["artifactId", "name", "versionId", "type"] or node.args.kwonlyargs or node.args.vararg or node.args.kwarg:
                    errors.append(f"{module}:{node.lineno}: ArtifactFactory.create must have exact four-argument source signature")
                if not any(isinstance(decorator, ast.Name) and decorator.id == "staticmethod" for decorator in node.decorator_list):
                    errors.append(f"{module}:{node.lineno}: ArtifactFactory.create must be a staticmethod")
            if function == "TraceabilityRule.isLinkValid":
                names = [argument.arg for argument in node.args.posonlyargs + node.args.args]
                if names != ["self", "source", "target"] or node.args.kwonlyargs or node.args.vararg or node.args.kwarg:
                    errors.append(f"{module}:{node.lineno}: isLinkValid must take self, source, target only")
            clean = {key: value for key, value in entry.items() if key != "node"}
            function_map[f"{module}:{function}"] = clean
        functions[module] = {name: {key: value for key, value in entry.items() if key != "node"} for name, entry in entries.items()}

    fr_map = {}
    for requirement, (module, function) in FR_FUNCTIONS.items():
        entry = function_map.get(f"{module}:{function}")
        if entry is None:
            errors.append(f"{requirement}: missing primary implementation {module}:{function}")
        else:
            fr_map[requirement] = dict(entry)
    uc_map = {}
    for use_case, (module, function) in UC_FUNCTIONS.items():
        entry = function_map.get(f"{module}:{function}")
        if entry is None:
            errors.append(f"{use_case}: missing operation {module}:{function}")
        else:
            uc_map[use_case] = dict(entry)
    if not files:
        errors.append("No Python source files found in application package")
    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": sorted(set(errors)), "function_map": function_map,
        "functions": functions, "fr_functions": fr_map, "use_cases": uc_map,
        "files": files,
        "limits": ["AST structure and source traceability only; behavior requires independent offline tests", "No generated code imported or executed; database verification NOT_RUN"],
    }
