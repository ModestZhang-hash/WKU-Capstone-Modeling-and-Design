"""Offline-only command line: inspect, prepare or simulate. No live subcommand."""

import argparse
import json
from pathlib import Path
from typing import Any

from .agent import SQLServerAgent
from .backend import RecordingBackend
from .baseline import AcceptedBaseline
from .contracts import AgentError, TargetProfile
from .handoff import prepare_request
from .store import ReceiptStore


def _new_output(project_root: Path, requested: str) -> Path:
    allowed = (project_root / "artifacts" / "database").resolve()
    output = Path(requested).resolve()
    if output == allowed or not output.is_relative_to(allowed):
        raise AgentError("INVALID_REQUEST", "Output must be a new child of artifacts/database.")
    try:
        output.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise AgentError("INVALID_REQUEST", "Output already exists; historical outputs cannot be overwritten.") from None
    return output


def _save(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C4-A SQL Server Agent: offline artifacts and simulation only")
    parser.add_argument("--project-root", default=str(Path(__file__).resolve().parents[2]))
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("inspect", help="Read and verify frozen Design/Code artifacts; never connect")
    for name in ("prepare", "simulate"):
        child = subparsers.add_parser(name)
        child.add_argument("--output", required=True, help="A new directory beneath artifacts/database")
        child.add_argument("--request-id", default=None)
    args = parser.parse_args(argv)
    try:
        project_root = Path(args.project_root).resolve()
        baseline = AcceptedBaseline(project_root)
        snapshot = baseline.verify()
        if args.command == "inspect":
            print(json.dumps(snapshot.evidence, indent=2))
            return 0
        request = prepare_request(baseline, args.request_id)
        output = _new_output(project_root, args.output)
        _save(output / "baseline_inspection.json", snapshot.evidence)
        profile = TargetProfile()
        _save(output / "target_profile.template.json", {**profile.as_dict(), "connection_authorized": False})
        _save(output / "request.json", request.as_dict())
        if args.command == "prepare":
            print(json.dumps({"status": "PREPARED_OFFLINE", "output": str(output), "database_activity": "NOT_RUN"}))
            return 0
        backend = RecordingBackend(snapshot.expected_catalog)
        store = ReceiptStore(output / "journal", allowed_root=project_root / "artifacts" / "database")
        receipt = SQLServerAgent(baseline, profile, backend, store).execute(request)
        _save(output / "simulation_receipt.json", receipt)
        print(json.dumps({"status": receipt["status"], "output": str(output), "database_activity": "NOT_RUN"}))
        return 0 if receipt["status"] == "SIMULATED_PASS" else 1
    except AgentError as exc:
        print(json.dumps({"status": "REJECTED", "error": {"code": exc.code, "message": exc.message}, "database_activity": "NOT_RUN"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
