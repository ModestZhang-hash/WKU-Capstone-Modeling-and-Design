"""Read-only verification of Design publication, inference and preserved history.

No database driver, application implementation or SQL executor is imported.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(output: Path, preservation: Path) -> dict:
    errors = []
    package = read(output / "design_handoff.json")
    report = read(output / "validation_report.json")
    completion = read(output / "completion.json")
    if report.get("status") != "PASS" or completion.get("status") != "PASS":
        errors.append("Design validation/completion is not PASS")
    prior = read(preservation)["files"]
    unchanged = 0
    for filename, expected in prior.items():
        path = Path(filename)
        if not path.is_file() or digest(path) != expected:
            errors.append("Preserved evidence changed or missing: " + filename)
        else:
            unchanged += 1
    repo = output.resolve().parents[2]
    protected_roots = [repo / "artifacts/design/20261016_instructor_v2_r006", repo / "submission/assignment3"]
    current = {str(p.resolve()) for root in protected_roots for p in root.rglob("*") if p.is_file()}
    current.update(str(p.resolve()) for p in (repo.parent / "deliverable").glob("*.docx"))
    if current != set(prior):
        errors.append("Preserved evidence inventory changed")
    for name, reference in package["input_files"].items():
        if digest(Path(reference["path"])) != reference["sha256"]:
            errors.append("Input manifest hash differs: " + name)
    fingerprints = read(output / "run_fingerprints.json")
    for filename, expected in fingerprints["implementation"].items():
        if digest(repo / "src/traceability_crew/design" / filename) != expected:
            errors.append("Published implementation fingerprint changed: " + filename)
    accepted = 0
    expected_labels = {case["id"] for case in package["use_cases"]} | {"architecture"} | {"review_" + focus for focus in package["agent_review_passes"]}
    for label in sorted(expected_labels):
        record = read(output / "tasks" / (label + ".record.json"))
        task = read(output / "tasks" / (label + ".json"))
        prefix = f"{label}.attempt{record['attempt']}"
        raw_path = output / "tasks" / (prefix + ".raw.txt")
        # Runner records logical UTF-8 text; Windows write_text may translate
        # its newlines to CRLF. File-byte hashes belong to the artifact manifest.
        if sha256(raw_path.read_text(encoding="utf-8").encode()).hexdigest() != record["raw_sha256"]:
            errors.append(label + ": accepted raw digest mismatch")
        matches = list((output / "inference").glob(prefix + ".call*.response.json"))
        native_match = None
        for path in matches:
            native = read(path)
            text = str(native.get("response", "")).strip()
            if sha256(text.encode()).hexdigest() == record["raw_sha256"]:
                native_match = path
                break
        if native_match is None:
            errors.append(label + ": no matching native local response")
            continue
        request = read(Path(str(native_match).replace(".response.json", ".request.json")))
        prompt_path = output / "tasks" / (prefix + ".prompt.txt")
        if prompt_path.read_text(encoding="utf-8") not in request["prompt"]:
            errors.append(label + ": native request does not contain the recorded task prompt")
        raw_value = json.loads(raw_path.read_text(encoding="utf-8"))
        normalized = deepcopy(raw_value)
        for edit in record.get("deterministic_normalizations", []):
            if edit["path"] in {"strengths", "limitations"}:
                if normalized[edit["path"]] != edit["from"]:
                    errors.append(label + ": report deduplication source differs")
                normalized[edit["path"]] = edit["to"]
                continue
            index = int(edit["path"].split("[", 1)[1].split("]", 1)[0])
            finding = normalized["findings"][index]
            if finding["id"] != edit["from"]:
                errors.append(label + ": review normalization source differs")
            finding["source_model_id"] = edit["from"]
            finding["id"] = edit["to"]
        if normalized != task:
            errors.append(label + ": accepted task differs from native response beyond recorded identifier normalization")
        if record["kind"] == "use_case":
            actual = deepcopy(next(case for case in package["use_cases"] if case["id"] == label))
            for direction in ("inputs", "outputs"):
                for field in actual[direction]:
                    field.pop("data_dictionary_id", None)
            if actual != task["designs"][0]:
                errors.append(label + ": published use case differs from accepted local design")
        elif label == "architecture":
            actual = deepcopy(package["architecture"])
            actual.pop("operation_contracts", None)
            if actual != task:
                errors.append("Published architecture differs from accepted local design")
        elif package["agent_review_passes"][label.removeprefix("review_")] != task:
            errors.append(label + ": published review differs from accepted local review")
        accepted += 1
    if accepted != len(expected_labels):
        errors.append("Not all required native local tasks could be verified")
    manifest = read(output / "delivery_manifest.json")
    for item in manifest["files"]:
        if digest(output / item["path"]) != item["sha256"]:
            errors.append("Rendered artifact digest mismatch: " + item["path"])
    svgs = list((output / "diagrams").glob("*.svg"))
    for svg in svgs:
        ET.parse(svg)
    if len(svgs) != 14:
        errors.append("Expected component/use-case/ER and eleven UI SVGs")
    forbidden = [str(p.relative_to(output)) for p in output.rglob("*") if p.is_file() and p.suffix.lower() in {".py", ".sql", ".db", ".sqlite", ".sqlite3"}]
    if forbidden:
        errors.append("Unauthorized runtime/code artifacts in Design output: " + str(forbidden))
    if package["database"].get("sql") is not None or any(v != "NOT_RUN" for v in package["verification"].values()):
        errors.append("Execution boundary no longer honestly states NOT_RUN")
    findings = {f["id"] for f in package["agent_review"]["findings"]}
    assessment = package.get("author_assessment", {})
    dispositions = assessment.get("agent_review_dispositions", assessment.get("finding_dispositions", []))
    if {d.get("finding_id") for d in dispositions} != findings:
        errors.append("Every final local self-review finding requires an explicit author disposition")
    if any(d.get("status") == "unresolved" or not d.get("rationale") or not d.get("evidence") for d in dispositions):
        errors.append("Author review contains an unresolved or unsupported disposition")
    reviewed = deepcopy(package)
    reviewed.pop("author_assessment", None)
    reviewed_candidate = output / "candidate_handoff.json"
    if read(reviewed_candidate) != reviewed or assessment.get("reviewed_artifact_sha256") != digest(reviewed_candidate):
        errors.append("Author assessment does not bind the published design content before its metadata attachment")
    for disposition in dispositions:
        for evidence in disposition.get("evidence", []):
            if not isinstance(evidence, dict) or not evidence.get("json_path"):
                continue
            pointer = evidence["json_path"]
            tokens = re.findall(r'\["([^"\]]+)"\]|\[(\d+)\]', pointer)
            value = package
            try:
                for key, index in tokens:
                    value = value[key] if key else value[int(index)]
            except (KeyError, TypeError, IndexError):
                errors.append("Author evidence path does not resolve: " + pointer)
    return {
        "status": "FAIL" if errors else "PASS", "errors": errors,
        "scope": "Independent static Design publication and preservation checks only",
        "design_sha256": digest(output / "design_handoff.json"),
        "counts": report["counts"],
        "preservation": {"expected_files": len(prior), "unchanged_files": unchanged},
        "native_inference": {"accepted_tasks_verified": accepted, "all_native_responses": len(list((output / "inference").glob("*.response.json")))},
        "rendered_svgs": len(svgs), "implementation_generated": False,
        "database_operations": "NOT_RUN", "application_tests": "NOT_RUN",
        "verifier_sha256": digest(Path(__file__)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("preservation", type=Path)
    args = parser.parse_args()
    result = verify(args.output, args.preservation)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
