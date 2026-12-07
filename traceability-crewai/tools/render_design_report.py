"""Run the packaged DOCX renderer, with an explicit native Word PDF adapter.

The desktop Windows dependency bundle has Poppler but no LibreOffice. The first
canonical-renderer attempt records that limitation; only its PDF conversion hook
is then adapted. The packaged renderer still performs OOXML normalization, DPI
selection and PDF-to-page-PNG rasterization. Installed LibreOffice is never used.

Run with the Python path returned by load_workspace_dependencies. A new output
directory is required so QA runs and historical report renders remain separate.
"""

from __future__ import annotations

import argparse
import contextlib
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback


DEPENDENCIES = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies"
CANONICAL = Path.home() / ".codex/plugins/cache/openai-primary-runtime/documents/26.1011.11113/skills/documents/render_docx.py"


class BundledLibreOfficeUnavailable(FileNotFoundError):
    pass


# Paths travel through the environment, not executable PowerShell source.
# New-Object creates a new COM Application; a unique new process plus an empty
# document collection rejects attachment to a pre-existing Word instance.
WORD_EXPORT = r"""
$ErrorActionPreference = 'Stop'
$priorWordIds = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$reportWord = $null
$reportDocuments = $null
$reportDocument = $null
$ownsWordInstance = $false
try {
    $reportWord = New-Object -ComObject Word.Application
    $newWordProcesses = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | Where-Object { $priorWordIds -notcontains $_.Id })
    if ($newWordProcesses.Count -ne 1) {
        throw 'Word COM did not create exactly one distinct process; refusing to operate on an existing Word instance.'
    }
    $reportWordId = $newWordProcesses[0].Id
    $reportDocuments = $reportWord.Documents
    if ($reportDocuments.Count -ne 0) {
        throw 'New Word instance already has documents; refusing to operate.'
    }
    $ownsWordInstance = $true
    $reportWord.Visible = $false
    $reportWord.DisplayAlerts = 0
    $reportWord.AutomationSecurity = 3
    $reportDocument = $reportDocuments.Open($env:DESIGN_RENDER_INPUT_DOCX, $false, $true, $false)
    if (-not $reportDocument.ReadOnly) {
        throw 'Report did not open read-only.'
    }
    $reportDocument.Repaginate()
    $reportPageCount = $reportDocument.ComputeStatistics(2)
    $reportDocument.ExportAsFixedFormat($env:DESIGN_RENDER_OUTPUT_PDF, 17)
    [pscustomobject]@{
        converter = 'Microsoft Word isolated COM application';
        wordProcessId = $reportWordId;
        readOnly = $true;
        addToRecentFiles = $false;
        macrosDisabled = $true;
        pageCount = $reportPageCount;
        pdf = $env:DESIGN_RENDER_OUTPUT_PDF
    } | ConvertTo-Json -Compress
}
finally {
    if ($null -ne $reportDocument) {
        try { $reportDocument.Close(0) } catch {}
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($reportDocument)
    }
    if ($null -ne $reportDocuments) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($reportDocuments)
    }
    if ($null -ne $reportWord) {
        if ($ownsWordInstance) { try { $reportWord.Quit(0) } catch {} }
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($reportWord)
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_docx", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--canonical", type=Path, default=CANONICAL)
    parser.add_argument("--width", type=int, default=1547)
    parser.add_argument("--height", type=int, default=2200)
    parser.add_argument("--dpi", type=int)
    args = parser.parse_args()
    bundled_python = DEPENDENCIES / "python/python.exe"
    if Path(sys.executable).absolute() != bundled_python.absolute():
        raise RuntimeError(f"Use the workspace bundled Python: {bundled_python}")
    source = args.input_docx.absolute()
    canonical = args.canonical.absolute()
    output = args.output_dir.absolute()
    if not source.is_file() or not canonical.is_file():
        raise FileNotFoundError("Input DOCX and canonical renderer must both exist")
    if source.suffix.lower() != ".docx":
        raise ValueError("This report QA wrapper accepts a generated DOCX only")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use a new or empty QA directory; existing renders are preserved")
    poppler = DEPENDENCIES / "native/poppler/Library/bin"
    powershell = DEPENDENCIES / "native/powershell/pwsh.exe"
    if not (poppler / "pdftoppm.exe").is_file() or not powershell.is_file():
        raise FileNotFoundError("Workspace-bundled Poppler and PowerShell are required")
    output.mkdir(parents=True, exist_ok=True)
    temp_base = output / "renderer_temp"
    temp_base.mkdir()
    tempfile.tempdir = str(temp_base)
    os.environ["PATH"] = str(poppler) + os.pathsep + os.environ.get("PATH", "")
    before_hash = sha256(source.read_bytes()).hexdigest()
    module_spec = importlib.util.spec_from_file_location("canonical_report_renderer", canonical)
    if module_spec is None or module_spec.loader is None:
        raise RuntimeError("Could not load the packaged canonical renderer")
    renderer = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(renderer)

    def bundled_soffice_only() -> str:
        candidate = DEPENDENCIES / "native/libreoffice/program/soffice.exe"
        if candidate.is_file():
            return str(candidate)
        raise BundledLibreOfficeUnavailable(
            "Workspace bundle has no Windows LibreOffice; installed desktop LibreOffice fallback is disabled."
        )

    renderer._resolve_soffice = bundled_soffice_only
    canonical_args = [str(canonical), str(source), "--output_dir", str(output),
                      "--width", str(args.width), "--height", str(args.height), "--emit_pdf", "--verbose"]
    if args.dpi is not None:
        canonical_args += ["--dpi", str(args.dpi)]
    converter_runs = []
    initial_diagnostic = ""
    mode = "canonical bundled LibreOffice"

    def invoke_canonical(log_name: str) -> None:
        captured = io.StringIO()
        prior_argv = sys.argv
        try:
            sys.argv = canonical_args
            with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
                try:
                    renderer.main()
                except Exception:
                    traceback.print_exc()
                    raise
        finally:
            sys.argv = prior_argv
            (output / log_name).write_text(captured.getvalue(), encoding="utf-8")

    def word_convert(doc_path: str, user_profile: str, convert_tmp_dir: str,
                     stem: str, verbose: bool) -> tuple[str, str]:
        pdf_path = Path(convert_tmp_dir) / f"{stem}.pdf"
        child_env = os.environ.copy()
        child_env["DESIGN_RENDER_INPUT_DOCX"] = str(Path(doc_path).absolute())
        child_env["DESIGN_RENDER_OUTPUT_PDF"] = str(pdf_path.absolute())
        command = [str(powershell), "-NoProfile", "-NonInteractive", "-Command", WORD_EXPORT]
        proc = subprocess.run(command, env=child_env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=240, creationflags=subprocess.CREATE_NO_WINDOW)
        record = {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
        converter_runs.append(record)
        if proc.returncode != 0:
            raise RuntimeError("Isolated Word PDF export failed:\n" + proc.stdout + proc.stderr)
        if not pdf_path.is_file() or not pdf_path.read_bytes().startswith(b"%PDF-"):
            raise RuntimeError("Word export did not create a valid PDF")
        return str(pdf_path), json.dumps(record, ensure_ascii=False, indent=2)

    status = "FAIL"
    failure = ""
    try:
        try:
            invoke_canonical("canonical_initial.log")
        except BundledLibreOfficeUnavailable as exc:
            initial_diagnostic = str(exc)
            print("Canonical DOCX renderer diagnosed unavailable bundled Windows LibreOffice; using isolated read-only Word PDF export.", flush=True)
            mode = "canonical render_docx.py with isolated Word PDF adapter and bundled Poppler"
            renderer.convert_to_pdf = word_convert
            invoke_canonical("canonical_word_adapter.log")
        pages = sorted(output.glob("page-*.png"), key=lambda path: int(path.stem.split("-")[-1]))
        if not pages:
            raise RuntimeError("Canonical renderer returned no page PNGs")
        if [int(path.stem.split("-")[-1]) for path in pages] != list(range(1, len(pages) + 1)):
            raise RuntimeError("Rendered page sequence is incomplete")
        if before_hash != sha256(source.read_bytes()).hexdigest():
            raise RuntimeError("Read-only render changed the source DOCX")
        status = "PASS"
        print(f"Rendered {len(pages)} pages to {output}", flush=True)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        manifest = {
            "status": status, "mode": mode, "input_docx": str(source), "input_sha256": before_hash,
            "source_unchanged": before_hash == sha256(source.read_bytes()).hexdigest(),
            "canonical_renderer": str(canonical), "canonical_sha256": sha256(canonical.read_bytes()).hexdigest(),
            "canonical_argv": canonical_args, "python": sys.executable, "poppler": str(poppler),
            "initial_diagnostic": initial_diagnostic, "word_converter_runs": converter_runs,
            "page_count": len(list(output.glob("page-*.png"))), "failure": failure,
            "visual_inspection": "Pending human or Codex inspection of every rendered page; render PASS alone does not confirm layout quality.",
            "qa_intermediates": True,
        }
        (output / "render_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
