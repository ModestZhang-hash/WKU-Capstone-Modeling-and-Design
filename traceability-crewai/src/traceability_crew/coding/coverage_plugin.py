"""Record actual generated-function execution during offline pytest cases."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import pytest


_calls = {}
_lines = {}
_outcomes = {}
_blocked_events = []
_allowed_internal_socketpairs = 0


def _is_stdlib_socketpair(event, args):
    """Windows asyncio creates its self-pipe with a local listening socket pair.

    Permit only the actual stdlib fallback's own loopback endpoint, never a
    general loopback/network/database connection.
    """
    if event != "socket.connect" or len(args) < 2 or args[1][0] not in {"127.0.0.1", "::1"}:
        return False
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_code.co_name == "_fallback_socketpair" and frame.f_globals.get("__name__") == "socket":
            return args[1][:2] == (frame.f_locals.get("addr"), frame.f_locals.get("port"))
        frame = frame.f_back
    return False


def pytest_sessionstart(session):
    # Process-local audit barrier: any accidental real network or SQLite call
    # fails before it can connect/execute. Recording doubles produce no events.
    def guard(event, args):
        global _allowed_internal_socketpairs
        if _is_stdlib_socketpair(event, args):
            _allowed_internal_socketpairs += 1
            return
        real_driver_import = event == "import" and args and args[0] in {"pyodbc", "pymssql", "sqlite3"}
        if real_driver_import or event in {"sqlite3.connect", "sqlite3.connect/handle", "socket.connect", "socket.getaddrinfo"}:
            _blocked_events.append({"event": event, "import": args[0] if real_driver_import else None})
            raise RuntimeError("Offline verification blocked an actual database/network operation: " + event)
    sys.addaudithook(guard)


def pytest_runtest_logreport(report):
    if report.when == "call" or report.failed:
        _outcomes[report.nodeid] = report.outcome


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    root = os.path.normcase(os.path.abspath(os.environ["CODE_AGENT_APPLICATION_ROOT"]))
    prefix = root + os.sep
    functions, lines = set(), set()
    previous = sys.gettrace()

    def trace(frame, event, arg):
        filename = os.path.normcase(frame.f_code.co_filename)
        if not filename.startswith(prefix):
            return None
        relative = filename[len(prefix):].replace(os.sep, "/")
        if event == "call":
            functions.add(relative + ":" + frame.f_code.co_qualname)
        elif event == "line":
            lines.add(relative + ":" + str(frame.f_lineno))
        return trace

    sys.settrace(trace)
    try:
        yield
    finally:
        sys.settrace(previous)
        _calls[item.nodeid] = sorted(functions)
        _lines[item.nodeid] = sorted(lines)


def pytest_sessionfinish(session, exitstatus):
    target = Path(os.environ["CODE_AGENT_TRACE_PATH"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"exit_status": int(exitstatus), "test_outcomes": _outcomes, "test_functions": _calls,
                                  "test_lines": _lines, "boundary": {"driver_import_and_sqlite_network_audit_barrier": "ENFORCED", "blocked_events": _blocked_events,
                                  "allowed_internal_stdlib_socketpair_events": _allowed_internal_socketpairs},
                                  "scope": "Offline generated-code function execution only"}, indent=2) + "\n",
                      encoding="utf-8", newline="\n")
