import json
from pathlib import Path
import subprocess
import sys

from docx import Document


REQUIRED = {
    "environment_manifest.json",
    "source_document_manifest.json",
    "document_structure_inventory.json",
    "source_block_manifest.jsonl",
    "table_structure_inventory.json",
    "unsupported_or_ambiguous_elements.json",
    "determinism_comparison.json",
    "test_results.txt",
    "audit_summary.md",
    "FINAL_VERIFICATION.json",
}


def test_runner_writes_valid_required_artifacts_without_mutating_source(tmp_path) -> None:
    from traceability_crew.docx_audit.runner import run_audit

    source = tmp_path / "source.docx"
    doc = Document()
    doc.add_heading("Source", level=1)
    doc.add_paragraph("内容")
    doc.save(source)
    before = source.read_bytes()

    output = tmp_path / "artifacts"
    result = run_audit(source, output, test_results_text="2 passed, 0 warnings")

    assert source.read_bytes() == before
    assert REQUIRED == {p.name for p in output.iterdir() if p.is_file()}
    assert result.source_hash_before == result.source_hash_after
    for path in output.glob("*.json"):
        assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == (
            "traceability.docx_audit.v1"
        )
    lines = (output / "source_block_manifest.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines
    assert all(json.loads(line)["schema_version"] == "traceability.docx_audit.v1" for line in lines)


def test_real_instructor_document_is_readable_and_unchanged(tmp_path) -> None:
    from traceability_crew.docx_audit.runner import run_audit

    source = Path(r"D:\WKU_CIS\Capstone\framework\Traceability new model.docx")
    before = source.read_bytes()
    result = run_audit(source, tmp_path / "real", test_results_text="not run in fixture")

    assert result.source_hash_before == "61d5744b0b6e422a55c156ee72e79c2e67b9154093a54e3234aac906a6285e86"
    assert result.source_hash_after == result.source_hash_before
    assert source.read_bytes() == before
    assert result.top_level_tables > 0


def test_module_cli_starts_without_runpy_runtime_warning() -> None:
    completed = subprocess.run(
        [sys.executable, "-B", "-m", "traceability_crew.docx_audit.runner", "--help"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )

    assert completed.returncode == 0
    assert "RuntimeWarning" not in completed.stderr


def test_test_summary_treats_pytest_errors_as_failure() -> None:
    from traceability_crew.docx_audit.runner import _parse_test_summary

    summary = _parse_test_summary("11 passed, 27 warnings, 9 errors in 20.87s")

    assert summary["passed"] == 11
    assert summary["errors"] == 9
    assert summary["successful"] is False
