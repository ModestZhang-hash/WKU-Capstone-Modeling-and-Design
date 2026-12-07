# Traceability CrewAI

This project contains a local CrewAI deployment and a production Requirement Agent that processes the Instructor DOCX through a locally hosted Ollama DeepSeek model. Loading the configuration is offline and does not require a cloud API key.

## Deployment status

- Status: `PASS_CREWAI_DEPLOYMENT`
- Local model status: `PASS_LOCAL_REQUIREMENTS_GENERATION`
- Python: 3.13.14 (`D:\Python\Python31314\python.exe`)
- CrewAI: 1.15.21
- Dependency manager: uv 0.12.13
- Virtual environment: `.venv`
- Lock file: `uv.lock`
- Requirements-generation tests: 10 passed

The original deployment smoke Agent remains available for environment checks; formal generation uses the separate Requirement Agent under `src/traceability_crew/requirements`.

## Reproduce the environment

From PowerShell in this directory:

```powershell
$env:UV_CACHE_DIR = Join-Path $PWD '.uv-cache'
& 'C:\Users\WIN\.local\bin\uv.exe' sync --frozen --python 'D:\Python\Python31314\python.exe'
```

On another machine, install any supported Python `>=3.10,<3.14`, install uv from [Astral's official installer](https://docs.astral.sh/uv/getting-started/installation/), and run `uv sync --frozen` from the project directory. Do not install CrewAI globally.

## Verify the deployment

```powershell
$env:UV_CACHE_DIR = Join-Path $PWD '.uv-cache'
& 'C:\Users\WIN\.local\bin\uv.exe' run --no-sync pytest -v
& '.\.venv\Scripts\python.exe' -c "from importlib.metadata import version; print(version('crewai'))"
& '.\.venv\Scripts\python.exe' -c "from traceability_crew import create_crew; print(create_crew().process.value)"
& '.\.venv\Scripts\crewai.exe' --version
```

Expected core outputs are CrewAI `1.15.21` and process `sequential`. The live Ollama test is skipped when no local service or compatible DeepSeek model is available.

## Local DeepSeek connection

Copy `.env.example` to `.env` only when Ollama is ready. The defaults are:

```text
LOCAL_LLM_BASE_URL=http://localhost:11434
LOCAL_LLM_MODEL=ollama/deepseek-r1:8b
CREWAI_DISABLE_TELEMETRY=true
OTEL_SDK_DISABLED=true
```

The current formal generation run uses `deepseek-r1:8b`. To inspect the local service and run its smoke test, use:

```powershell
ollama list
& 'C:\Users\WIN\.local\bin\uv.exe' run --no-sync pytest tests/test_ollama_smoke.py -v
```

The test first inspects the local `/api/version`, `/api/tags`, and `/api/show` endpoints. It only runs `Crew.kickoff()` when a local DeepSeek model is found; it never switches to a cloud provider.

## DOCX structural audit

The project includes a deterministic, read-only DOCX audit foundation. It preserves paragraph and table order, recursively inventories nested tables, records canonical merged-cell geometry, keeps raw and normalized text separately, assigns stable structural source IDs, and reports unsupported OOXML features without interpreting document meaning.

Run the complete verified audit from PowerShell:

```powershell
& '.\.venv\Scripts\python.exe' -m traceability_crew.docx_audit.runner '..\framework\Traceability new model.docx' '.\artifacts\docx_audit\<run_id>' --run-tests
```

The command writes versioned JSON and JSONL artifacts under the selected run directory. It audits the source twice, compares deterministic manifests, and verifies the source SHA-256 before and after. It does not generate requirements or ask an LLM to interpret the document.

## Generate English requirements

From PowerShell in this directory, run:

```powershell
& '.\.venv\Scripts\python.exe' -B -m traceability_crew.requirements.runner `
  '..\framework\Traceability new model.docx' `
  '.\artifacts\docx_audit\20260915_phase0_phase1_r003\source_block_manifest.jsonl' `
  '.\artifacts\requirements_generation\<run_id>' `
  --character-budget 4000
```

The pipeline sends ordered semantic source batches to the local model, checkpoints every batch, preserves raw responses, resumes completed work, and produces English requirements plus a human-review queue. It does not use a cloud fallback.

See `CREWAI_DEPLOYMENT_REPORT.md` for exact environment and verification evidence.

## Unattended Papyrus diagram export

The Assignment 3 pipeline now writes an editable Papyrus project (`.uml`, `.notation`, `.di`, `.project`) from the Requirement Agent handoff. A local Eclipse `-application` extension starts the Papyrus 7.1 Workbench, invokes Papyrus's Export All Diagrams engine, writes class and use-case PNGs, then exits. This needs an already logged-in Windows graphical session for SWT rendering; no clicks or screenshot interpretation are involved. The ERD is generated separately by PlantUML.

Build the Java 21 extension with the JDK bundled in Papyrus:

```powershell
& '.\.venv\Scripts\python.exe' tools\build_papyrus_exporter.py '..\.codex_tmp\papyrus_desktop\Papyrus'
```

Run the complete DOCX-to-candidate-diagrams pipeline with a new output directory:

```powershell
& '.\.venv\Scripts\python.exe' -B -m traceability_crew.assignment3.full_runner `
  '..\framework\Traceability new model.docx' '.\artifacts\assignment3\my_native_run' `
  --guidance '.\artifacts\assignment3\20260926_r003\instructor_supplement_provenance.json' `
  --papyrus '..\.codex_tmp\papyrus_desktop\Papyrus' `
  --java '..\.codex_tmp\papyrus_desktop\Papyrus\plugins\org.eclipse.justj.openjdk.hotspot.jre.full.win32.x86_64_21.0.9.v20251105-0741\jre\bin\java.exe' `
  --plantuml '..\.codex_tmp\plantuml-1.2026.8.jar'
```

If an agent response needs format normalization or a local process fails, rerun the same command with `--resume`. Completed stages and saved raw agent responses are reused. The full run manifest and modeling tool log identify each stage, the agent handoff hash, native output hashes, and failures. The guidance file records a later user-reported instructor instruction separately from the DOCX. The resulting requirements and diagrams are candidates; human review and group evaluation remain separate work.
