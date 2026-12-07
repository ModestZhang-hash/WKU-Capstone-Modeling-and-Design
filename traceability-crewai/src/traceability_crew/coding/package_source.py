"""Package the final Code Agent source and exact accepted Design inputs.

Call only after the working tooling/tests are frozen. Packaging compiles text;
it never imports generated application modules, calls the model or uses SQL.
"""
from __future__ import annotations

from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys

from .legacy_v3_contracts import DESIGN_VERSION


_ACCEPTED_HANDOFF_SHA256 = "5b6ff6c5dac96d8f4b9d0a1e7510d7a53906e8ed36b51eb9da1941d836601762"
_TEST_FILES = (
    "__init__.py", "fakes.py", "test_generated_app.py",
    "test_generated_storage.py", "test_sqlserver_static.py", "test_identifier_contracts.py",
    "test_pipeline_safety.py",
)
_PACKAGE_INIT = '''"""Standalone Code Agent package, prepared for portable delivery.

This packaging shim deliberately exports only local model configuration. The
original project initializer also imports historical smoke/requirement agents,
which are not dependencies of the delivered Code Agent.
"""
from .config import LocalLLMSettings

__all__ = ["LocalLLMSettings"]
'''


def _instructions() -> str:
    return fr'''# Reproducing the historical v3 Code Agent

This standalone source copy contains the Code Agent, the accepted
`{DESIGN_VERSION}` Design publication, and the selected offline verification
tests. The final generated application and its original model/author evidence
remain in the parent run's `application/` and `generation/` directories.
The model alone is not claimed to meet every requirement: original responses,
failed candidates, explicit author corrections, and independent checks are
separate evidence. A fresh stochastic generation is not promised to reproduce
the delivered reviewed source byte for byte.

The earlier generation pipeline used ordinary CrewAI 1.15.21 `Crew` objects,
whose default task-output handler performed SQLite initialization and task-log
read/write operations. This violated the project's prohibition on **all**
database operations. The historical result remains **FAILED_RECORDED**; a later
passing test or corrected generation does not erase it. Exact historical
operation counts and whether deletion occurred were not instrumented. See the
[framework boundary incident](../validation/framework_boundary_incident.json)
for the evidence, investigation limits and corrected-pipeline verification.
Application business database and SQL Server operations remain `NOT_RUN`.

The copied Design files retain their exact bytes and original provenance,
including historical absolute paths inside reports. The runner reads the local
copied publication and verifies its hashes; it does not follow those historical
upstream paths or invoke an old Design Agent. Historical Design workflows that
execute SQLite are excluded. The copied pipeline safety regression checks the
actual corrected Crew flow with database calls blocked; it does not execute SQL.
`tooling_manifest.json` records each copied source/input hash and the explicit
standalone package-initializer shim.

## Environment

Use Python 3.10–3.13 and an already prepared local Ollama instance with
`deepseek-r1:8b`. The existing transport accepts a localhost HTTP endpoint only.
Dependency installation and generation commands below are instructions for a
future run; packaging did not execute them or download anything.

From this `code_agent_source` directory, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:LOCAL_LLM_BASE_URL = 'http://localhost:11434'
$env:LOCAL_LLM_MODEL = 'ollama/deepseek-r1:8b'
```

The project pins the observed CrewAI, python-dotenv and pytest versions.
The PEP 517 setuptools build backend is resolved when installing; a full
transitive/platform dependency lock and fresh-environment installation were
not verified during this offline delivery. No SQL Server driver is needed for
the model generation and selected double-based checks.

## Generate a new offline candidate

The commands below use the **corrected** Code Agent. Before Crew construction,
`NoDatabaseCodeCrew` overrides CrewAI's private task-output-handler factory with
the list-only `NoDatabaseTaskOutputHandler`. `run_code_task` installs the
database audit guard before constructing that Crew and passes `memory=False`
and `cache=False`. The guard rejects SQLite connection events and imports of
real SQL drivers. Disabling memory/cache alone, or replacing the handler only
after ordinary `Crew()` construction, would not prevent the default SQLite
initialization. Keep this version-specific override and its regression when
changing the pinned CrewAI version. The corrected flow's tests/probe establish
its current behavior, not historical boundary compliance.

Use a fresh run under this standalone project's `artifacts/code/`:

```powershell
.\.venv\Scripts\python.exe -B -m traceability_crew.coding.legacy_v3_runner --design .\artifacts\design\{DESIGN_VERSION} --output .\artifacts\code\fresh_python_run
```

The Code Agent uses real CrewAI/local Ollama calls and retains prompts, native
requests/responses, model source, normalization, candidate checks and errors.
It creates Python source, schema-contract data and T-SQL script text. It does
not connect to SQL Server, execute DDL/DML, initialize data, launch SQL execution
or Test Agents, or send code to another Agent. Failed model drafts are marked
as failures requiring review; file generation is not functional acceptance.

For a targeted model repair, place concrete review diagnostics in a text file:

```powershell
.\.venv\Scripts\python.exe -B -m traceability_crew.coding.legacy_v3_runner --design .\artifacts\design\{DESIGN_VERSION} --output .\artifacts\code\fresh_python_run --modules values --diagnostics-file .\review_diagnostics.txt
```

An author correction, when needed, must use
`traceability_crew.coding.corrections.apply_author_correction` to retain the
before/after source, reason, actor and hashes. Do not relabel it model output.

## Inspect and verify without a model or database

First inspect generated source with the static checker; this does not import it:

```powershell
.\.venv\Scripts\python.exe -B -c "import json; from pathlib import Path; from traceability_crew.coding.validation import static_validate; print(json.dumps(static_validate(Path('artifacts/code/fresh_python_run/application/traceability_app')), indent=2))"
```

After static review passes, run only these five selected test modules. The
business repository is a plain Python dictionary double. The DB-API double
records statement strings and returns prepared rows; it never evaluates SQL.
The pipeline safety regression replaces model calls with explicit test doubles;
those calls are not real model-generation provenance and never contact Ollama.

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = (Resolve-Path '.\artifacts\code\fresh_python_run\application').Path + [IO.Path]::PathSeparator + (Resolve-Path '.\src').Path
.\.venv\Scripts\python.exe -B -m pytest tests/coding/test_generated_app.py tests/coding/test_generated_storage.py tests/coding/test_sqlserver_static.py tests/coding/test_identifier_contracts.py tests/coding/test_pipeline_safety.py -q -p no:cacheprovider --basetemp=artifacts/offline_pytest_temp
```

The tests validate the selected generated package and the copied accepted
Design. Passing is offline evidence, not SQL Server syntax execution, catalog
inspection, isolation/locking proof or completed Test Agent work. Any future
database connection, script execution, initialization and actual Agent handoff
remain outside this delivery stage and require the project owner's next scope.

The original `coding.offline` CLI also accepts a historical-preservation
snapshot. Such snapshots contain original absolute paths and are not portable
to another machine; use the selected tests above for portable verification.
'''


def copy_tooling(run_dir: Path, design_dir: Path) -> dict:
    """Write a self-contained, hash-checked source copy under one Code run.

    Existing source/history and the accepted Design are read only. No generated
    application source is changed. The caller should run this at final freeze.
    """
    project = Path(__file__).resolve().parents[3]
    run_dir, design_dir = Path(run_dir).resolve(), Path(design_dir).resolve()
    if not run_dir.is_relative_to((project / "artifacts/code").resolve()):
        raise ValueError("Tooling copies must stay inside the authorized code-artifact area")
    if design_dir.name != DESIGN_VERSION:
        raise ValueError("Only the accepted Design version can be packaged")
    if sha256((design_dir / "design_handoff.json").read_bytes()).hexdigest() != _ACCEPTED_HANDOFF_SHA256:
        raise ValueError("Accepted Design handoff fingerprint mismatch")
    destination = run_dir / "code_agent_source"
    if destination.resolve().is_relative_to(design_dir):
        raise ValueError("The source copy must not overwrite accepted Design")
    design_manifest_path = design_dir / "delivery_manifest.json"
    design_manifest = json.loads(design_manifest_path.read_text(encoding="utf-8"))
    design_paths = []
    for row in design_manifest["files"]:
        relative = Path(row["path"])
        source = (design_dir / relative).resolve()
        if relative.is_absolute() or not source.is_relative_to(design_dir):
            raise ValueError("Unsafe path in Design publication manifest")
        data = source.read_bytes()
        if sha256(data).hexdigest() != row["sha256"] or len(data) != row["bytes"]:
            raise ValueError("Design publication hash/size mismatch: " + row["path"])
        design_paths.append((source, relative))
    for name in ("delivery_manifest.json", "delivery_verification.json"):
        design_paths.append((design_dir / name, Path(name)))

    installed = {name: version(name) for name in ("crewai", "python-dotenv", "pytest")}
    if installed["crewai"] != "1.15.21":
        raise ValueError("The delivered Code Agent requires the verified CrewAI 1.15.21 environment")
    destination.mkdir(parents=True, exist_ok=True)
    files = []

    def store(relative: Path, data: bytes, origin: str, source: Path | None = None) -> None:
        target = destination / relative
        if not target.resolve().is_relative_to(destination.resolve()):
            raise ValueError("Packaging destination escapes source-copy root")
        if target.suffix == ".py":
            compile(data.decode("utf-8-sig"), str(relative), "exec")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        fingerprint = sha256(data).hexdigest()
        if sha256(target.read_bytes()).hexdigest() != fingerprint:
            raise ValueError("Copied file hash mismatch: " + relative.as_posix())
        record = {"path": relative.as_posix(), "sha256": fingerprint, "bytes": len(data), "origin": origin}
        if source is not None:
            record["source_path"] = source.relative_to(project).as_posix() if source.is_relative_to(project) else str(source)
            record["source_sha256"] = sha256(source.read_bytes()).hexdigest()
            if record["source_sha256"] != fingerprint:
                raise ValueError("Source changed during packaging: " + str(source))
        files.append(record)

    coding_sources = sorted((project / "src/traceability_crew/coding").glob("*.py"))
    exact_sources = coding_sources + [
        project / "src/traceability_crew/config.py",
        project / "src/traceability_crew/assignment3/__init__.py",
        project / "src/traceability_crew/assignment3/ollama_llm.py",
    ]
    for source in exact_sources:
        store(source.relative_to(project), source.read_bytes(), "Byte-exact current Code Agent/support source", source)
    for filename in _TEST_FILES:
        source = project / "tests/coding" / filename
        store(source.relative_to(project), source.read_bytes(), "Byte-exact selected offline check/double", source)
    for source, relative in design_paths:
        store(Path("artifacts/design") / DESIGN_VERSION / relative, source.read_bytes(),
              "Byte-exact accepted Design publication/input evidence", source)

    original_init = project / "src/traceability_crew/__init__.py"
    store(Path("src/traceability_crew/__init__.py"), _PACKAGE_INIT.encode("utf-8"),
          "Author-written portable initializer shim; historical smoke/requirements imports excluded")
    pyproject = f'''[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "traceability-code-agent-delivery"
version = "0.1.0"
description = "Audited local CrewAI/Ollama Code Agent with accepted Design and offline checks"
readme = "CODE_AGENT.md"
requires-python = ">=3.10,<3.14"
dependencies = ["crewai[litellm,tools]==1.15.21", "python-dotenv=={installed['python-dotenv']}"]

[project.optional-dependencies]
dev = ["pytest=={installed['pytest']}"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
addopts = "-ra"
testpaths = ["tests/coding"]
pythonpath = ["src"]
'''
    store(Path("pyproject.toml"), pyproject.encode("utf-8"), "Author-written standalone dependency/build metadata")
    store(Path("CODE_AGENT.md"), _instructions().encode("utf-8"), "Author-written reproduction and offline-boundary instructions")
    report = {
        "status": "PASS", "root": "code_agent_source",
        "coding_module_count": len(coding_sources),
        "accepted_design_manifest_file_count": len(design_manifest["files"]),
        "accepted_design_additional_files": ["delivery_manifest.json", "delivery_verification.json"],
        "offline_test_support_file_count": len(_TEST_FILES),
        "compiled_python_files": sum(row["path"].endswith(".py") for row in files),
        "copied_and_authored_files": len(files), "files": files,
        "standalone_initializer": {"origin": "Author-written packaging shim", "original_project_initializer_sha256": sha256(original_init.read_bytes()).hexdigest(), "reason": "Original imports historical .crew which is not a Code Agent dependency"},
        "observed_versions": installed | {"python": sys.version.split()[0]},
        "checks": {"byte_hashes": "PASS", "python_compile_only": "PASS", "fresh_dependency_install": "NOT_RUN", "model_generation": "NOT_RUN", "database_operations": "NOT_RUN"},
    }
    manifest_path = destination / "tooling_manifest.json"
    manifest_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report | {"manifest_path": str(manifest_path), "manifest_sha256": sha256(manifest_path.read_bytes()).hexdigest()}
